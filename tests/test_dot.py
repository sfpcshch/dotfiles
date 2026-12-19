#!/usr/bin/env python3
"""Unit tests for dot.py and power-idle.sh (pure stdlib)."""

import importlib.machinery
import importlib.util
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import dot  # noqa: E402


class TestDotfiles(unittest.TestCase):
    def test_write_atomic_mode_0644(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.conf"
            dot.write_atomic(p, "hello=world\n")
            self.assertEqual(p.read_text(encoding="utf-8"), "hello=world\n")
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)

    def test_transform_mimeapps_save_preserves_new_and_strips_userapp(self) -> None:
        repo_text = (
            "[Added Associations]\n"
            "image/png=com.interversehq.qView.desktop;\n\n"
            "[Default Applications]\n"
            "image/png=com.interversehq.qView.desktop\n"
            "text/plain=micro.desktop\n"
        )
        live_text = (
            "[Added Associations]\n"
            "image/png=com.interversehq.qView.desktop;\n"
            "x-scheme-handler/tg=userapp-AyuGram Desktop-VXOTZ3.desktop;\n\n"
            "[Default Applications]\n"
            "image/png=com.interversehq.qView.desktop\n"
            "text/plain=gedit.desktop\n"
            "application/zip=ark.desktop\n"
            "x-scheme-handler/tg=userapp-AyuGram Desktop-VXOTZ3.desktop\n\n"
            "[Extra Section]\n"
            "foo/bar=custom.desktop\n"
        )
        saved = dot.transform_mimeapps_save(live_text, repo_text)
        self.assertIn("text/plain=gedit.desktop", saved)
        self.assertIn("application/zip=ark.desktop", saved)
        self.assertIn("[Extra Section]\nfoo/bar=custom.desktop", saved)
        self.assertNotIn("userapp-AyuGram Desktop", saved)

    def test_mimeapps_deploy_save_roundtrip(self) -> None:
        repo_text = (ROOT / "config/mimeapps.list").read_text(encoding="utf-8")
        deployed = dot.merge_mimeapps_deploy(repo_text, None)
        resaved = dot.transform_mimeapps_save(deployed, repo_text)
        self.assertEqual(dot.parse_ini(resaved), dot.parse_ini(repo_text))

    def test_noctalia_shadow_detection_and_toml_roundtrip(self) -> None:
        repo_cfg = tomllib.loads((ROOT / "config/noctalia/config.toml").read_text(encoding="utf-8"))
        state_cfg = {
            "config_version": 20,
            "theme": {
                "mode": "dark",
                "source": "wallpaper",
                "community_palette": "Oxocarbon",
            },
            "widget": {
                "tray": {
                    "pinned": ["Antigravity", "Fcitx", "ChatGPT"],
                }
            },
            "lockscreen_widgets": {
                "enabled": False,
                "widget_order": ["lockscreen-login-box@eDP-1"],
            },
            "wallpaper": {
                "default": {"path": "/tmp/custom.jpg"},
                "last": {"path": "/tmp/custom.jpg"},
            },
        }
        diffs = dot.find_noctalia_shadow_diffs(repo_cfg, state_cfg)
        diff_keys = {k for k, _, _ in diffs}
        self.assertIn("widget.tray.pinned", diff_keys)
        self.assertFalse(any(k.startswith("wallpaper.") for k in diff_keys))

        for path in dot.collect_leaf_paths(repo_cfg):
            dot._delete_leaf_path(state_cfg, path)
        del state_cfg["theme"]["community_palette"]
        del state_cfg["lockscreen_widgets"]
        dot._prune_empty_dicts(state_cfg)
        dumped = dot.dump_toml(state_cfg)
        reparsed = tomllib.loads(dumped)
        self.assertEqual(reparsed, state_cfg)
        self.assertIn("wallpaper", reparsed)
        self.assertNotIn("widget", reparsed)
        self.assertNotIn("lockscreen_widgets", reparsed)

    def test_power_idle_ac_and_battery_profiles(self) -> None:
        has_noctalia = shutil.which("noctalia") is not None
        with tempfile.TemporaryDirectory() as td:
            for mode in ("ac", "battery"):
                target = Path(td) / f"power-{mode}.toml"
                env = dict(
                    os.environ,
                    POWER_IDLE_FORCE_MODE=mode,
                    POWER_IDLE_TARGET_PATH=str(target),
                )
                subprocess.run(
                    [str(ROOT / "bin/power-idle.sh"), "--no-reload"],
                    env=env,
                    check=True,
                )
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
                parsed = tomllib.loads(target.read_text(encoding="utf-8"))
                behaviors = parsed["idle"]["behavior"]
                if mode == "ac":
                    self.assertEqual(behaviors["lock"]["timeout"], 900.0)
                    self.assertTrue(behaviors["lock-and-suspend"]["enabled"])
                    self.assertEqual(behaviors["lock-and-suspend"]["timeout"], 5400.0)
                else:
                    self.assertEqual(behaviors["lock"]["timeout"], 300.0)
                    self.assertTrue(behaviors["lock-and-suspend"]["enabled"])
                if has_noctalia:
                    res = subprocess.run(
                        ["noctalia", "config", "validate", str(target)],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_split_repo_and_aur_classification(self) -> None:
        def fake_run(cmd, **kwargs):
            if cmd == ["pacman", "-Slq"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="umbriel\nnoctalia\n")
            if cmd == ["pacman", "-Si", "virtual-pkg"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="")
            return subprocess.CompletedProcess(cmd, 1, stdout="")

        with mock.patch.object(dot.subprocess, "run", side_effect=fake_run):
            repo, aur = dot._split_repo_and_aur(["umbriel", "virtual-pkg", "aur-only"])
        self.assertEqual(repo, ["umbriel", "virtual-pkg"])
        self.assertEqual(aur, ["aur-only"])

    def test_power_idle_startup_applies_profile_when_unchanged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bin_dir = td_path / "bin"
            bin_dir.mkdir()
            log_file = td_path / "ppctl.log"
            shim = bin_dir / "powerprofilesctl"
            shim.write_text(f"#!/bin/sh\necho \"$@\" >> '{log_file}'\n", encoding="utf-8")
            shim.chmod(0o755)

            target = td_path / "zz-power-idle.toml"
            env = {
                "PATH": str(bin_dir),
                "POWER_IDLE_FORCE_MODE": "battery",
                "POWER_IDLE_TARGET_PATH": str(target),
            }
            # Seed the file without calling powerprofilesctl.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle.sh"), "--no-reload"],
                env=env,
                check=True,
            )
            self.assertFalse(log_file.exists())

            # Without --startup, unchanged file should be a complete no-op.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle.sh")],
                env=env,
                check=True,
            )
            self.assertFalse(log_file.exists())

            # With --startup, unchanged file must still apply power-saver.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle.sh"), "--startup"],
                env=env,
                check=True,
            )
            self.assertEqual(log_file.read_text(encoding="utf-8").strip(), "set power-saver")

    def test_transform_mimeapps_save_removes_deleted_keys(self) -> None:
        repo_text = (
            "[Default Applications]\n"
            "text/plain=micro.desktop\n"
            "image/png=qview.desktop\n"
            "x-scheme-handler/tg=ayugram.desktop\n\n"
            "[Removed Section]\n"
            "foo/bar=old.desktop\n"
        )
        live_text = (
            "[Default Applications]\n"
            "text/plain=micro.desktop\n"
            "x-scheme-handler/tg=userapp-AyuGram-ABC123.desktop\n"
        )
        saved = dot.transform_mimeapps_save(live_text, repo_text)
        self.assertIn("text/plain=micro.desktop", saved)
        self.assertNotIn("image/png=", saved)
        self.assertIn("x-scheme-handler/tg=ayugram.desktop", saved)
        self.assertNotIn("userapp-AyuGram", saved)
        self.assertNotIn("[Removed Section]", saved)

    def test_dump_toml_nested_array_of_tables(self) -> None:
        data = {
            "items": [
                {"name": "a", "nested": {"x": 1, "y": "ok"}},
                {},
            ],
            "inline": {"k": "v"},
        }
        dumped = dot.dump_toml(data)
        self.assertIn("[items.nested]", dumped)
        self.assertEqual(tomllib.loads(dumped), data)

    def test_transform_fastfetch_save_jsonc(self) -> None:
        repo_text = (
            "{\n"
            '  // repo comment\n'
            '  "$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",\n'
            '  "logo": {"color": {"1": "#111111"},},\n'
            "}\n"
        )
        live_text = (
            "{\n"
            "  /* block comment */\n"
            '  "$schema": "https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json",\n'
            '  "logo": {"color": {"1": "#222222"},},\n'
            '  "modules": ["os",],\n'
            "}\n"
        )
        saved = dot.transform_fastfetch_save(live_text, repo_text)
        self.assertIn('"1": "#111111"', saved)
        self.assertIn("https://github.com/fastfetch-cli/fastfetch/raw/dev/doc/json_schema.json", saved)

    def test_run_restore_latest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_backups = td_path / "backups"
            snap_old = fake_backups / "20261201_010101"
            snap_new = fake_backups / "20261220_010101"
            (snap_old / ".config/demo").mkdir(parents=True)
            (snap_new / ".config/demo").mkdir(parents=True)
            (snap_old / ".config/demo/app.conf").write_text("old\n", encoding="utf-8")
            (snap_new / ".config/demo/app.conf").write_text("latest\n", encoding="utf-8")
            live_file = fake_home / ".config/demo/app.conf"
            live_file.parent.mkdir(parents=True)
            live_file.write_text("modified\n", encoding="utf-8")

            with (
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "BACKUP_ROOT", fake_backups),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
            ):
                rc = dot.run_restore("latest")
            self.assertEqual(rc, 0)
            self.assertEqual(live_file.read_text(encoding="utf-8"), "latest\n")

    def test_power_idle_fallback_when_noctalia_power_set_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bin_dir = td_path / "bin"
            bin_dir.mkdir()
            log_file = td_path / "ppctl.log"

            noctalia_shim = bin_dir / "noctalia"
            noctalia_shim.write_text(
                "#!/bin/sh\n"
                'if [ "$2" = "status" ]; then exit 0; fi\n'
                'if [ "$2" = "power-set" ]; then exit 1; fi\n'
                "exit 0\n",
                encoding="utf-8",
            )
            noctalia_shim.chmod(0o755)

            ppctl_shim = bin_dir / "powerprofilesctl"
            ppctl_shim.write_text(f"#!/bin/sh\necho \"$@\" >> '{log_file}'\n", encoding="utf-8")
            ppctl_shim.chmod(0o755)

            target = td_path / "zz-power-idle.toml"
            env = {
                "PATH": str(bin_dir),
                "POWER_IDLE_FORCE_MODE": "battery",
                "POWER_IDLE_TARGET_PATH": str(target),
            }
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle.sh"), "--startup"],
                env=env,
                check=True,
            )
            self.assertEqual(log_file.read_text(encoding="utf-8").strip(), "set power-saver")

    def test_wallpaper_offline_boot_never_sync_downloads(self) -> None:
        wp_path = ROOT / "bin/wallpaper.sh"
        loader = importlib.machinery.SourceFileLoader("wallpaper_mod", str(wp_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        wp = importlib.util.module_from_spec(spec)
        loader.exec_module(wp)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cache_dir = td_path / "cache"
            pool_dir = cache_dir / "pool"
            pool_dir.mkdir(parents=True)
            with (
                mock.patch.object(wp, "CACHE_DIR", cache_dir),
                mock.patch.object(wp, "POOL_DIR", pool_dir),
                mock.patch.object(wp, "HISTORY_FILE", cache_dir / "history.log"),
                mock.patch.object(wp, "POS_FILE", cache_dir / "history.pos"),
                mock.patch.object(wp, "CYCLE_LOCK", td_path / "cycle.lock"),
                mock.patch.object(wp, "download_single_to") as mock_dl,
                mock.patch.object(wp.subprocess, "Popen") as mock_popen,
            ):
                wp.cycle_wallpaper("next", allow_sync_download=False)

            mock_dl.assert_not_called()
            mock_popen.assert_called_once()
            self.assertEqual(mock_popen.call_args.args[0][-1], "refill")


if __name__ == "__main__":
    unittest.main()
