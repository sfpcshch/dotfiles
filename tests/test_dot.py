#!/usr/bin/env python3
"""Unit tests for dot.py and power-idle (pure stdlib)."""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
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
        dot._prune_empty_dicts(state_cfg)
        dumped = dot.dump_toml(state_cfg)
        reparsed = tomllib.loads(dumped)
        self.assertEqual(reparsed, state_cfg)
        self.assertIn("wallpaper", reparsed)
        self.assertNotIn("widget", reparsed)
        self.assertIn("lockscreen_widgets", reparsed)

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
                    [str(ROOT / "bin/power-idle"), "--no-reload"],
                    env=env,
                    check=True,
                )
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o644)
                parsed = tomllib.loads(target.read_text(encoding="utf-8"))
                behaviors = parsed["idle"]["behavior"]
                if mode == "ac":
                    self.assertEqual(behaviors["lock"]["timeout"], 900.0)
                    self.assertEqual(behaviors["screen-off"]["action"], "screen_off")
                    self.assertTrue(behaviors["lock-and-suspend"]["enabled"])
                    self.assertEqual(behaviors["lock-and-suspend"]["timeout"], 5400.0)
                else:
                    self.assertEqual(behaviors["lock"]["timeout"], 300.0)
                    self.assertEqual(behaviors["screen-off"]["action"], "screen_off")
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
                "POWER_IDLE_RETRY_MARKER": str(td_path / "retry.marker"),
            }
            # Seed the file without calling powerprofilesctl.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle"), "--no-reload"],
                env=env,
                check=True,
            )
            self.assertFalse(log_file.exists())

            # Without --startup, unchanged file should be a complete no-op.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle")],
                env=env,
                check=True,
            )
            self.assertFalse(log_file.exists())

            # With --startup, unchanged file must still apply power-saver.
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle"), "--startup"],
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

            env_override = {
                "XDG_CONFIG_HOME": str(fake_home / ".config"),
                "XDG_STATE_HOME": str(fake_home / ".local/state"),
            }
            with (
                mock.patch.dict(os.environ, env_override),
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
                "POWER_IDLE_RETRY_MARKER": str(td_path / "retry.marker"),
            }
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle"), "--startup"],
                env=env,
                check=True,
            )
            self.assertEqual(log_file.read_text(encoding="utf-8").strip(), "set power-saver")

    def test_wallpaper_offline_boot_never_sync_downloads(self) -> None:
        wp_path = ROOT / "bin/wallpaper"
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
                mock.patch.object(wp, "run_quiet", return_value=""),
                mock.patch.object(wp.subprocess, "Popen") as mock_popen,
            ):
                wp.cycle_wallpaper("next", allow_sync_download=False)

            mock_dl.assert_not_called()
            mock_popen.assert_called_once()
            self.assertEqual(mock_popen.call_args.args[0][-1], "refill")

    def test_deploy_diff_restore_full_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "xdg_config"
            fake_state = td_path / "xdg_state"
            fake_backups = fake_state / "dotfiles" / "backups"
            fake_home.mkdir()
            fake_cfg.mkdir()
            fake_state.mkdir()

            # Pre-existing regular file
            pre_fish = fake_cfg / "fish" / "config.fish"
            pre_fish.parent.mkdir(parents=True)
            pre_fish.write_text("# original fish\n", encoding="utf-8")

            # Pre-existing symlink
            sym_target = td_path / "external-btop.conf"
            sym_target.write_text("# linked btop\n", encoding="utf-8")
            pre_btop = fake_cfg / "btop" / "btop.conf"
            pre_btop.parent.mkdir(parents=True)
            os.symlink(str(sym_target), pre_btop)

            # Unmanaged file that must survive untouched
            unmanaged = fake_cfg / "keep-me.conf"
            unmanaged.write_text("precious=1\n", encoding="utf-8")

            # Pre-existing Noctalia settings.toml in custom XDG_STATE_HOME
            state_file = fake_state / "noctalia" / "settings.toml"
            state_file.parent.mkdir(parents=True)
            orig_state = '[widget.tray]\npinned = ["OldApp"]\n'
            state_file.write_text(orig_state, encoding="utf-8")

            env_override = {
                "XDG_CONFIG_HOME": str(fake_cfg),
                "XDG_STATE_HOME": str(fake_state),
                "DBUS_SESSION_BUS_ADDRESS": "",
            }
            fake_which = lambda name: None if name in ("umbriel", "noctalia", "luciole", "update-desktop-database", "fc-cache", "gsettings", "systemctl", "busctl") else None
            with (
                mock.patch.dict(os.environ, env_override),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "BACKUP_ROOT", fake_backups),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
                mock.patch.object(dot.shutil, "which", side_effect=fake_which),
                mock.patch.object(dot.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)),
            ):
                self.assertEqual(dot.run_deploy(skip_pkg=True), 0)
                self.assertEqual(dot.run_diff(), 0)

                # User modifies one newly deployed file (originally absent)
                edited_ghostty = fake_cfg / "ghostty" / "config.ghostty"
                edited_ghostty.write_text("# user edited\n", encoding="utf-8")
                unmodified_micro = fake_cfg / "micro" / "settings.json"
                self.assertTrue(unmodified_micro.is_file())

                # Restore latest valid snapshot
                self.assertEqual(dot.run_restore("latest"), 0)

            self.assertEqual(pre_fish.read_text(encoding="utf-8"), "# original fish\n")
            self.assertTrue(pre_btop.is_symlink())
            self.assertEqual(os.readlink(pre_btop), str(sym_target))
            self.assertEqual(unmanaged.read_text(encoding="utf-8"), "precious=1\n")
            self.assertFalse(unmodified_micro.exists())
            self.assertEqual(edited_ghostty.read_text(encoding="utf-8"), "# user edited\n")
            self.assertEqual(state_file.read_text(encoding="utf-8"), orig_state)
            pre_restore_snaps = [p for p in fake_backups.iterdir() if p.name.startswith("pre-restore_")]
            self.assertEqual(len(pre_restore_snaps), 1)

    def test_restore_rejects_empty_and_incomplete_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_backups = td_path / "backups"
            empty_snap = fake_backups / "20261220_000001"
            empty_snap.mkdir(parents=True)
            incomplete_snap = fake_backups / "20261220_000002"
            incomplete_snap.mkdir(parents=True)
            (incomplete_snap / "manifest.json").write_text(
                '{"version": 1, "complete": false, "entries": {}}\n', encoding="utf-8"
            )
            with mock.patch.object(dot, "BACKUP_ROOT", fake_backups):
                self.assertEqual(dot.run_restore("20261220_000001"), 1)
                self.assertEqual(dot.run_restore("20261220_000002"), 1)
                self.assertEqual(dot.run_restore("latest"), 1)

    def test_diff_jsonc_symmetry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_root = td_path / "repo"
            fake_home = td_path / "home"
            fake_cfg = fake_home / ".config"
            fake_state = fake_home / ".local/state"
            jsonc = (
                "{\n"
                "  // comment preserved on disk\n"
                '  "logo": {"color": {"1": "#111111"},},\n'
                "}\n"
            )
            repo_ff = fake_root / "config/fastfetch/config.jsonc"
            live_ff = fake_cfg / "fastfetch/config.jsonc"
            repo_ff.parent.mkdir(parents=True)
            live_ff.parent.mkdir(parents=True)
            repo_ff.write_text(jsonc, encoding="utf-8")
            live_ff.write_text(jsonc, encoding="utf-8")
            pair = [("config/fastfetch/config.jsonc", ".config/fastfetch/config.jsonc")]
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "ROOT", fake_root),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "ALL_PAIRS", pair),
            ):
                self.assertEqual(dot.run_diff(), 0)

    def test_clean_noctalia_state_matches_shadow_diff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_cfg = td_path / "config"
            fake_state = td_path / "state"
            state_file = fake_state / "noctalia" / "settings.toml"
            state_file.parent.mkdir(parents=True)
            state_file.write_text(
                'config_version = 20\n\n'
                '[theme]\ncommunity_palette = "Oxocarbon"\n\n'
                '[lockscreen_widgets]\nenabled = false\n\n'
                '[widget.tray]\npinned = ["Fcitx", "StaleApp"]\n\n'
                '[wallpaper.last]\npath = "/tmp/w.jpg"\n',
                encoding="utf-8",
            )
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "HOME", td_path),
            ):
                before = {k for k, _, _ in dot.check_noctalia_shadows()}
                self.assertIn("theme.community_palette", before)
                self.assertNotIn("lockscreen_widgets", before)
                self.assertIn("widget.tray.pinned", before)
                dot.clean_noctalia_state()
                self.assertEqual(dot.check_noctalia_shadows(), [])
                cleaned = tomllib.loads(state_file.read_text(encoding="utf-8"))
                self.assertIn("wallpaper", cleaned)
                self.assertIn("lockscreen_widgets", cleaned)

    def test_pacman_t_error_not_misreported_as_installed(self) -> None:
        def fake_run(cmd, **kwargs):
            if cmd[0] == "pacman" and cmd[1] == "-T":
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="db lock error")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch.object(dot.subprocess, "run", side_effect=fake_run):
            self.assertFalse(dot.install_packages())

    def test_cli_rejects_conflicting_flags(self) -> None:
        with mock.patch.object(sys, "argv", ["dot.py", "--save", "--diff"]):
            with self.assertRaises(SystemExit) as ctx:
                dot.main()
            self.assertNotEqual(ctx.exception.code, 0)

    def test_wallpaper_failed_apply_rolls_back_pool_and_history(self) -> None:
        wp_path = ROOT / "bin/wallpaper"
        loader = importlib.machinery.SourceFileLoader("wallpaper_mod_rb", str(wp_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        wp = importlib.util.module_from_spec(spec)
        loader.exec_module(wp)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cache_dir = td_path / "cache"
            pool_dir = cache_dir / "pool"
            pool_dir.mkdir(parents=True)
            img1 = cache_dir / "wall1.jpg"
            img1.write_bytes(b"old")
            pool_img = pool_dir / "wall2.jpg"
            pool_img.write_bytes(b"new")
            history = cache_dir / "history.log"
            pos = cache_dir / "history.pos"
            history.write_text(f"{img1}\n", encoding="utf-8")
            pos.write_text("1\n", encoding="utf-8")

            with (
                mock.patch.object(wp, "CACHE_DIR", cache_dir),
                mock.patch.object(wp, "POOL_DIR", pool_dir),
                mock.patch.object(wp, "HISTORY_FILE", history),
                mock.patch.object(wp, "POS_FILE", pos),
                mock.patch.object(wp, "CYCLE_LOCK", td_path / "cycle.lock"),
                mock.patch.object(wp.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)),
                mock.patch.object(wp.subprocess, "Popen"),
            ):
                wp.cycle_wallpaper("next", allow_sync_download=False)

            self.assertTrue(pool_img.is_file())
            self.assertFalse((cache_dir / "wall2.jpg").exists())
            self.assertEqual(history.read_text(encoding="utf-8"), f"{img1}\n")
            self.assertEqual(pos.read_text(encoding="utf-8"), "1\n")

    def test_power_idle_returns_nonzero_and_retries_via_marker(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bin_dir = td_path / "bin"
            bin_dir.mkdir()
            log_file = td_path / "ppctl.log"
            marker = td_path / "retry.marker"
            target = td_path / "zz-power-idle.toml"

            ppctl_shim = bin_dir / "powerprofilesctl"
            ppctl_shim.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            ppctl_shim.chmod(0o755)

            env = {
                "PATH": str(bin_dir),
                "POWER_IDLE_FORCE_MODE": "battery",
                "POWER_IDLE_TARGET_PATH": str(target),
                "POWER_IDLE_RETRY_MARKER": str(marker),
            }
            fail_res = subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle")],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(fail_res.returncode, 1)
            self.assertTrue(marker.is_file())

            # Now powerprofilesctl succeeds; retry must run even though target file is unchanged.
            ppctl_shim.write_text(f"#!/bin/sh\necho \"$@\" >> '{log_file}'\n", encoding="utf-8")
            ppctl_shim.chmod(0o755)
            ok_res = subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle")],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok_res.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertEqual(log_file.read_text(encoding="utf-8").strip(), "set power-saver")

    def test_restore_latest_ignores_pre_restore_and_prunes_by_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            backups = td_path / "backups"
            backups.mkdir()
            fake_cfg = td_path / "config"
            fake_state = td_path / "state"
            target_file = fake_cfg / "ghostty" / "config.ghostty"
            target_file.parent.mkdir(parents=True)
            target_file.write_text("live\n", encoding="utf-8")

            def make_snap(name: str, content: str) -> Path:
                snap = backups / name
                f = snap / "files/.config/ghostty/config.ghostty"
                f.parent.mkdir(parents=True)
                f.write_text(content, encoding="utf-8")
                manifest = {
                    "version": 1,
                    "created_at": "2026-12-20T00:00:00",
                    "complete": True,
                    "entries": {
                        ".config/ghostty/config.ghostty": {
                            "state": "file",
                            "backup_rel": "files/.config/ghostty/config.ghostty",
                        }
                    },
                    "noctalia_state": {"state": "absent"},
                }
                (snap / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                return snap

            make_snap("20261220_100000_000001", "old-deploy\n")
            make_snap("20261220_120000_000001", "newest-deploy\n")
            make_snap("pre-restore_20261220_110000_000001", "old-pre\n")
            for i in range(4):
                make_snap(f"pre-restore_20261220_13000{i}_000001", f"pre-{i}\n")

            with (
                mock.patch.object(dot, "BACKUP_ROOT", backups),
                mock.patch.object(dot, "HOME", td_path),
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot.shutil, "which", return_value=None),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
            ):
                self.assertEqual(dot.run_restore("latest"), 0)
                self.assertEqual(target_file.read_text(encoding="utf-8"), "newest-deploy\n")
                remaining_regular = sorted(p.name for p in backups.iterdir() if p.is_dir() and not p.name.startswith("pre-restore_"))
                remaining_pre = sorted(p.name for p in backups.iterdir() if p.is_dir() and p.name.startswith("pre-restore_"))
                self.assertIn("20261220_120000_000001", remaining_regular)
                self.assertEqual(len(remaining_pre), 4)
                self.assertNotIn("pre-restore_20261220_110000_000001", remaining_pre)

    def test_snapshot_rejects_interrupted_v1_and_missing_payload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            backups = td_path / "backups"
            backups.mkdir()

            interrupted = backups / "20261220_150000_000001"
            (interrupted / "files/.config/fish").mkdir(parents=True)
            (interrupted / "files/.config/fish/config.fish").write_text("# partial\n", encoding="utf-8")

            missing_payload = backups / "20261220_150001_000001"
            missing_payload.mkdir()
            manifest = {
                "version": 1,
                "complete": True,
                "entries": {
                    ".config/ghostty/config.ghostty": {
                        "state": "file",
                        "backup_rel": "files/.config/ghostty/config.ghostty",
                    }
                },
            }
            (missing_payload / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            temp_dir = backups / ".tmp-20261220_150002_000001"
            temp_dir.mkdir()

            with mock.patch.object(dot, "BACKUP_ROOT", backups):
                self.assertEqual(dot._is_valid_snapshot(interrupted), (False, "incomplete v1"))
                self.assertEqual(dot._is_valid_snapshot(missing_payload), (False, "incomplete/missing payload"))
                self.assertEqual(dot._is_valid_snapshot(temp_dir), (False, "incomplete/temp"))
                self.assertEqual(dot.run_restore("latest"), 1)

    def test_wallpaper_ipc_failure_returns_nonzero(self) -> None:
        wp_path = ROOT / "bin/wallpaper"
        loader = importlib.machinery.SourceFileLoader("wallpaper_mod_fail", str(wp_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        wp = importlib.util.module_from_spec(spec)
        loader.exec_module(wp)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cache_dir = td_path / "cache"
            pool_dir = cache_dir / "pool"
            pool_dir.mkdir(parents=True)
            img1 = cache_dir / "wall1.jpg"
            img1.write_bytes(b"old")
            pool_img = pool_dir / "wall2.jpg"
            pool_img.write_bytes(b"new")
            (cache_dir / "history.log").write_text(f"{img1}\n", encoding="utf-8")
            (cache_dir / "history.pos").write_text("1\n", encoding="utf-8")

            with (
                mock.patch.object(wp, "CACHE_DIR", cache_dir),
                mock.patch.object(wp, "POOL_DIR", pool_dir),
                mock.patch.object(wp, "HISTORY_FILE", cache_dir / "history.log"),
                mock.patch.object(wp, "POS_FILE", cache_dir / "history.pos"),
                mock.patch.object(wp, "CYCLE_LOCK", td_path / "cycle.lock"),
                mock.patch.object(wp, "notify") as mock_notify,
                mock.patch.object(wp.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)),
                mock.patch.object(wp.subprocess, "Popen") as mock_popen,
            ):
                self.assertFalse(wp.cycle_wallpaper("next", allow_sync_download=True))
                mock_notify.assert_called_once()
                mock_popen.assert_not_called()

    def test_wallpaper_sync_download_yields_to_newer_navigation(self) -> None:
        wp_path = ROOT / "bin/wallpaper"
        loader = importlib.machinery.SourceFileLoader("wallpaper_mod_race", str(wp_path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        wp = importlib.util.module_from_spec(spec)
        loader.exec_module(wp)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cache_dir = td_path / "cache"
            pool_dir = cache_dir / "pool"
            pool_dir.mkdir(parents=True)
            img1 = cache_dir / "wall1.jpg"
            img2 = cache_dir / "wall2.jpg"
            img1.write_bytes(b"1")
            img2.write_bytes(b"2")
            history = cache_dir / "history.log"
            pos = cache_dir / "history.pos"
            history.write_text(f"{img1}\n{img2}\n", encoding="utf-8")
            pos.write_text("2\n", encoding="utf-8")

            def fake_download(target_dir: Path) -> Path:
                pos.write_text("1\n", encoding="utf-8")
                dl = target_dir / "wall3.jpg"
                dl.write_bytes(b"3")
                return dl

            with (
                mock.patch.object(wp, "CACHE_DIR", cache_dir),
                mock.patch.object(wp, "POOL_DIR", pool_dir),
                mock.patch.object(wp, "HISTORY_FILE", history),
                mock.patch.object(wp, "POS_FILE", pos),
                mock.patch.object(wp, "CYCLE_LOCK", td_path / "cycle.lock"),
                mock.patch.object(wp, "notify"),
                mock.patch.object(wp, "download_single_to", side_effect=fake_download),
                mock.patch.object(wp, "_apply_wallpaper_and_commit") as mock_apply,
            ):
                self.assertTrue(wp.cycle_wallpaper("next", allow_sync_download=True))
                mock_apply.assert_not_called()
                self.assertTrue((pool_dir / "wall3.jpg").is_file())
                self.assertFalse((cache_dir / "wall3.jpg").exists())
                self.assertEqual(pos.read_text(encoding="utf-8"), "1\n")

    def test_power_idle_retry_marker_separates_reload_and_profile(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bin_dir = td_path / "bin"
            bin_dir.mkdir()
            ppctl_log = td_path / "ppctl.log"
            noc_log = td_path / "noc.log"
            marker = td_path / "retry.marker"
            target = td_path / "zz-power-idle.toml"

            env = {
                "PATH": str(bin_dir),
                "POWER_IDLE_FORCE_MODE": "battery",
                "POWER_IDLE_TARGET_PATH": str(target),
                "POWER_IDLE_RETRY_MARKER": str(marker),
            }
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle"), "--no-reload"],
                env=env,
                check=True,
            )

            noc_shim = bin_dir / "noctalia"
            noc_shim.write_text(f"#!/bin/sh\necho \"$@\" >> '{noc_log}'\nexit 0\n", encoding="utf-8")
            noc_shim.chmod(0o755)
            ppctl_shim = bin_dir / "powerprofilesctl"
            ppctl_shim.write_text(f"#!/bin/sh\necho \"$@\" >> '{ppctl_log}'\nexit 0\n", encoding="utf-8")
            ppctl_shim.chmod(0o755)

            marker.write_text("reload\n", encoding="utf-8")
            res = subprocess.run(
                [sys.executable, "-B", str(ROOT / "bin/power-idle")],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0)
            self.assertFalse(marker.exists())
            self.assertIn("msg config-reload", noc_log.read_text(encoding="utf-8"))
            self.assertFalse(ppctl_log.exists())

    def test_qt6ct_respects_custom_xdg_config_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_cfg = td_path / "custom_xdg_config"
            fake_state = td_path / "custom_xdg_state"
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "HOME", td_path),
                mock.patch.object(dot, "BACKUP_ROOT", fake_state / "dotfiles" / "backups"),
                mock.patch.object(dot.shutil, "which", return_value=None),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
            ):
                self.assertEqual(dot.run_deploy(skip_pkg=True), 0)
                qt_live = (fake_cfg / "qt6ct" / "qt6ct.conf").read_text(encoding="utf-8")
                self.assertIn(f"color_scheme_path={fake_cfg}/qt6ct/colors/noctalia.conf", qt_live)
                saved = dot.transform_qt6ct_save(qt_live, None)
                self.assertIn("color_scheme_path=__CONFIG_DIR__/qt6ct/colors/noctalia.conf", saved)

    def test_deploy_reports_warning_when_aur_package_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_cfg = td_path / "config"
            fake_state = td_path / "state"

            def fake_which(name: str) -> str | None:
                return "/usr/bin/paru" if name == "paru" else None

            def fake_run(cmd, **kwargs):
                if cmd[0] == "pacman" and cmd[1] == "-T":
                    return subprocess.CompletedProcess(cmd, 1, stdout="fake-aur-pkg\n", stderr="")
                if cmd[0] == "pacman" and cmd[1] == "-Slq":
                    return subprocess.CompletedProcess(cmd, 0, stdout="umbriel\n", stderr="")
                if cmd[0] == "pacman" and cmd[1] == "-Si":
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
                if cmd[0] == "paru":
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="build failed")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "HOME", td_path),
                mock.patch.object(dot, "BACKUP_ROOT", fake_state / "dotfiles" / "backups"),
                mock.patch.object(dot.shutil, "which", side_effect=fake_which),
                mock.patch.object(dot.subprocess, "run", side_effect=fake_run),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = dot.run_deploy(skip_pkg=False)

            self.assertEqual(rc, 0)
            self.assertIn("INSTALLATION COMPLETED WITH WARNINGS", stderr_buf.getvalue())
            self.assertIn("fake-aur-pkg", stderr_buf.getvalue())
            self.assertNotIn("INSTALLATION COMPLETED SUCCESSFULLY", stdout_buf.getvalue())

    def test_snapshot_rejects_empty_entries_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            snap = Path(td) / "20261220_100000_000001"
            snap.mkdir()
            (snap / "manifest.json").write_text(
                json.dumps({"version": 1, "complete": True, "entries": {}}),
                encoding="utf-8",
            )
            valid, _ = dot._is_valid_snapshot(snap)
            self.assertFalse(valid)

    def test_prune_ignores_invalid_snapshots_when_enforcing_retention(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            backups = Path(td) / "backups"
            backups.mkdir()
            valid_old = backups / "20261220_090000_000001"
            payload = valid_old / "files/.config/ghostty/config.ghostty"
            payload.parent.mkdir(parents=True)
            payload.write_text("ok\n", encoding="utf-8")
            (valid_old / "manifest.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "complete": True,
                        "entries": {
                            ".config/ghostty/config.ghostty": {
                                "state": "file",
                                "backup_rel": "files/.config/ghostty/config.ghostty",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            for i in range(1, 5):
                bad = backups / f"20261220_10000{i}_000001"
                bad.mkdir()
                (bad / "manifest.json").write_text(
                    json.dumps({"version": 1, "complete": True, "entries": {}}),
                    encoding="utf-8",
                )

            with mock.patch.object(dot, "BACKUP_ROOT", backups):
                dot._prune_snapshots(keep=4)

            self.assertTrue(valid_old.is_dir())

    def test_noop_deploy_skips_snapshot_and_fccache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "xdg_config"
            fake_state = td_path / "xdg_state"
            fake_backups = fake_state / "dotfiles" / "backups"
            fake_home.mkdir()
            fake_cfg.mkdir()
            fake_state.mkdir()

            def fake_which(name: str) -> str | None:
                return "/usr/bin/fc-cache" if name == "fc-cache" else None

            called_cmds: list[list[str]] = []

            def fake_run(cmd, **kwargs):
                called_cmds.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state), "DBUS_SESSION_BUS_ADDRESS": ""}),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "BACKUP_ROOT", fake_backups),
                mock.patch.object(dot.shutil, "which", side_effect=fake_which),
                mock.patch.object(dot.subprocess, "run", side_effect=fake_run),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
            ):
                self.assertEqual(dot.run_deploy(skip_pkg=True), 0)
                first_snaps = sorted(p.name for p in fake_backups.iterdir() if p.is_dir())
                self.assertEqual(len(first_snaps), 1)
                self.assertIn(["fc-cache"], called_cmds)

                called_cmds.clear()
                stdout_buf = io.StringIO()
                with contextlib.redirect_stdout(stdout_buf):
                    self.assertEqual(dot.run_deploy(skip_pkg=True), 0)
                second_snaps = sorted(p.name for p in fake_backups.iterdir() if p.is_dir())
                self.assertEqual(second_snaps, first_snaps)
                self.assertNotIn(["fc-cache"], called_cmds)
                self.assertIn("skipping backup snapshot", stdout_buf.getvalue())

    def test_prune_preserves_oldest_regular_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            backups = Path(td) / "backups"
            backups.mkdir()
            names = [f"20261220_10000{i}_000001" for i in range(6)]
            for name in names:
                snap = backups / name
                payload = snap / "files/.config/ghostty/config.ghostty"
                payload.parent.mkdir(parents=True)
                payload.write_text("ok\n", encoding="utf-8")
                (snap / "manifest.json").write_text(
                    json.dumps(
                        {
                            "version": 1,
                            "complete": True,
                            "entries": {
                                ".config/ghostty/config.ghostty": {
                                    "state": "file",
                                    "backup_rel": "files/.config/ghostty/config.ghostty",
                                }
                            },
                        }
                    ),
                    encoding="utf-8",
                )

            with mock.patch.object(dot, "BACKUP_ROOT", backups):
                dot._prune_snapshots(keep=4)

            remaining = sorted(p.name for p in backups.iterdir() if p.is_dir())
            self.assertEqual(remaining, [names[0], names[2], names[3], names[4], names[5]])

    def test_diff_detects_non_executable_script(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "cfg"
            fake_state = td_path / "state"
            wp = fake_home / ".local/bin/wallpaper"
            wp.parent.mkdir(parents=True)
            shutil.copy2(ROOT / "bin/wallpaper", wp)
            wp.chmod(0o644)

            stdout_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "ALL_PAIRS", [("bin/wallpaper", ".local/bin/wallpaper")]),
                contextlib.redirect_stdout(stdout_buf),
            ):
                rc = dot.run_diff()
            self.assertEqual(rc, 1)
            self.assertIn("NON-EXECUTABLE LIVE: ~/.local/bin/wallpaper", stdout_buf.getvalue())

    def test_save_returns_nonzero_when_noctalia_shadows_exist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_root = td_path / "repo"
            fake_home = td_path / "home"
            fake_cfg = fake_home / ".config"
            fake_state = fake_home / ".local/state"
            (fake_root / "config/noctalia").mkdir(parents=True)
            (fake_root / "config/noctalia/config.toml").write_text("[widget.battery]\nshow_label = true\n", encoding="utf-8")
            (fake_cfg / "noctalia").mkdir(parents=True)
            (fake_cfg / "noctalia/config.toml").write_text("[widget.battery]\nshow_label = true\n", encoding="utf-8")
            (fake_state / "noctalia").mkdir(parents=True)
            (fake_state / "noctalia/settings.toml").write_text("[widget.battery]\nshow_label = false\n", encoding="utf-8")

            stderr_buf = io.StringIO()
            stdout_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "ROOT", fake_root),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "ALL_PAIRS", [("config/noctalia/config.toml", ".config/noctalia/config.toml")]),
                mock.patch.object(dot.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = dot.run_save()
                self.assertEqual(rc, 2)
                self.assertIn("unmerged", stderr_buf.getvalue())

                (fake_state / "noctalia/settings.toml").write_text("[wallpaper.last]\npath = \"/tmp/a.jpg\"\n", encoding="utf-8")
                rc_clean = dot.run_save()
                self.assertEqual(rc_clean, 0)

    def test_diff_detects_symlink_live_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "cfg"
            fake_state = td_path / "state"
            real_file = td_path / "real_ghostty"
            real_file.write_text((ROOT / "config/ghostty/config.ghostty").read_text(encoding="utf-8"), encoding="utf-8")
            sym_dst = fake_cfg / "ghostty" / "config.ghostty"
            sym_dst.parent.mkdir(parents=True)
            sym_dst.symlink_to(real_file)

            stdout_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "ALL_PAIRS", [("config/ghostty/config.ghostty", ".config/ghostty/config.ghostty")]),
                contextlib.redirect_stdout(stdout_buf),
            ):
                rc = dot.run_diff()
            self.assertEqual(rc, 1)
            self.assertIn("SYMLINK LIVE: ~/.config/ghostty/config.ghostty", stdout_buf.getvalue())

    def test_malformed_noctalia_settings_does_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_cfg = td_path / "cfg"
            fake_state = td_path / "state"
            settings = fake_state / "noctalia" / "settings.toml"
            settings.parent.mkdir(parents=True)
            settings.write_text("bad = [toml\n", encoding="utf-8")

            stderr_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state)}),
                contextlib.redirect_stderr(stderr_buf),
            ):
                shadows = dot.check_noctalia_shadows()
                self.assertEqual(len(shadows), 1)
                self.assertEqual(shadows[0][0], "<parse error>")
                dot.clean_noctalia_state()

            self.assertIn("Unable to parse", stderr_buf.getvalue())
            self.assertEqual(settings.read_text(encoding="utf-8"), "bad = [toml\n")

    def test_deploy_surfaces_integration_failure_as_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "cfg"
            fake_state = td_path / "state"

            def fake_run(cmd, **kwargs):
                if cmd and str(cmd[0]).endswith("power-idle"):
                    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state), "DBUS_SESSION_BUS_ADDRESS": ""}),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "BACKUP_ROOT", fake_state / "dotfiles" / "backups"),
                mock.patch.object(dot.shutil, "which", return_value=None),
                mock.patch.object(dot.subprocess, "run", side_effect=fake_run),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = dot.run_deploy(skip_pkg=True)

            self.assertEqual(rc, 0)
            self.assertIn("power-idle failed", stderr_buf.getvalue())
            self.assertIn("INSTALLATION COMPLETED WITH WARNINGS", stderr_buf.getvalue())
            self.assertNotIn("INSTALLATION COMPLETED SUCCESSFULLY", stdout_buf.getvalue())

    def test_deploy_warns_on_malformed_noctalia_settings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_home = td_path / "home"
            fake_cfg = td_path / "cfg"
            fake_state = td_path / "state"
            settings = fake_state / "noctalia" / "settings.toml"
            settings.parent.mkdir(parents=True)
            settings.write_text("bad = [toml\n", encoding="utf-8")

            stdout_buf = io.StringIO()
            stderr_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(fake_cfg), "XDG_STATE_HOME": str(fake_state), "DBUS_SESSION_BUS_ADDRESS": ""}),
                mock.patch.object(dot, "HOME", fake_home),
                mock.patch.object(dot, "BACKUP_ROOT", fake_state / "dotfiles" / "backups"),
                mock.patch.object(dot.shutil, "which", return_value=None),
                mock.patch.object(dot, "_validate_and_reload", return_value=True),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = dot.run_deploy(skip_pkg=True)

            self.assertEqual(rc, 0)
            self.assertIn("noctalia settings.toml parse error", stderr_buf.getvalue())
            self.assertIn("INSTALLATION COMPLETED WITH WARNINGS", stderr_buf.getvalue())
            self.assertNotIn("INSTALLATION COMPLETED SUCCESSFULLY", stdout_buf.getvalue())
            self.assertEqual(settings.read_text(encoding="utf-8"), "bad = [toml\n")


class TestRepoConfigValidation(unittest.TestCase):
    def test_umbriel_repo_config_validates(self) -> None:
        if shutil.which("umbriel") is None:
            self.skipTest("umbriel binary not installed")
        res = subprocess.run(
            ["umbriel", "config", "validate", "-c", str(ROOT / "config/umbriel/config.toml")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_noctalia_repo_and_power_idle_configs_validate(self) -> None:
        if shutil.which("noctalia") is None:
            self.skipTest("noctalia binary not installed")
        repo_res = subprocess.run(
            ["noctalia", "config", "validate", str(ROOT / "config/noctalia/config.toml")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.assertEqual(repo_res.returncode, 0, repo_res.stdout)

        with tempfile.TemporaryDirectory() as td:
            for mode in ("ac", "battery"):
                target = Path(td) / f"power-{mode}.toml"
                env = dict(
                    os.environ,
                    POWER_IDLE_FORCE_MODE=mode,
                    POWER_IDLE_TARGET_PATH=str(target),
                )
                subprocess.run(
                    [str(ROOT / "bin/power-idle"), "--no-reload"],
                    env=env,
                    check=True,
                )
                res = subprocess.run(
                    ["noctalia", "config", "validate", str(target)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"{mode}: {res.stdout}")

    def test_luciole_repo_config_validates(self) -> None:
        if shutil.which("luciole") is None:
            self.skipTest("luciole binary not installed")
        res = subprocess.run(
            ["luciole", "config", "validate", str(ROOT / "config/luciole/config.toml")],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_ghostty_repo_config_validates_in_clean_xdg(self) -> None:
        if shutil.which("ghostty") is None:
            self.skipTest("ghostty binary not installed")
        self.assertTrue(dot.validate_ghostty_config(ROOT / "config/ghostty/config.ghostty"))
        with tempfile.TemporaryDirectory() as td:
            bad_cfg = Path(td) / "bad.ghostty"
            bad_cfg.write_text("not-a-real-key = 123\n", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(dot.validate_ghostty_config(bad_cfg))

    def test_shell_and_structured_configs_parse(self) -> None:
        if shutil.which("fish") is not None:
            res = subprocess.run(
                ["fish", "-n", str(ROOT / "config/fish/config.fish")],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout)

        if shutil.which("bash") is not None:
            res = subprocess.run(
                [
                    "bash",
                    "-n",
                    str(ROOT / "install.sh"),
                    str(ROOT / "scripts/cachyos-system-setup.sh"),
                    str(ROOT / ".githooks/pre-commit"),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout)

        tomllib.loads((ROOT / "config/starship.toml").read_text(encoding="utf-8"))
        json.loads((ROOT / "config/micro/settings.json").read_text(encoding="utf-8"))
        dot._normalize_jsonc((ROOT / "config/fastfetch/config.jsonc").read_text(encoding="utf-8"))

        thorium_lines = [
            line.strip()
            for line in (ROOT / "config/thorium-flags.conf").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertTrue(thorium_lines, "config/thorium-flags.conf should define at least one flag")
        for line in thorium_lines:
            self.assertNotEqual(line, "--")
            self.assertTrue(line.startswith("--"), f"Invalid thorium flag line: {line!r}")


if __name__ == "__main__":
    unittest.main()
