#!/usr/bin/env python3
"""Unit tests for dot.py and power-idle.sh (pure stdlib)."""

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


if __name__ == "__main__":
    unittest.main()
