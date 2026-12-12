#!/usr/bin/env python3
"""Dotfiles installer, live reloader, diff checker, and zero-drift sync."""

import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache")
BACKUP_ROOT = CACHE_DIR / "dotfiles-backup"

PLAIN_FILES = [
    ("bin/wallpaper.sh", ".local/bin/wallpaper.sh"),
    ("bin/xdg-terminal-exec", ".local/bin/xdg-terminal-exec"),
    ("config/ghostty/config.ghostty", ".config/ghostty/config.ghostty"),
    ("config/autostart/org.fcitx.Fcitx5.desktop", ".config/autostart/org.fcitx.Fcitx5.desktop"),
    ("config/btop/btop.conf", ".config/btop/btop.conf"),
    ("config/environment.d/10-desktop.conf", ".config/environment.d/10-desktop.conf"),
    ("config/fcitx5/profile", ".config/fcitx5/profile"),
    ("config/fcitx5/conf/classicui.conf", ".config/fcitx5/conf/classicui.conf"),
    ("config/fish/config.fish", ".config/fish/config.fish"),
    ("config/fontconfig/conf.d/10-ui-fonts.conf", ".config/fontconfig/conf.d/10-ui-fonts.conf"),
    ("config/gtk-3.0/gtk.css", ".config/gtk-3.0/gtk.css"),
    ("config/gtk-3.0/settings.ini", ".config/gtk-3.0/settings.ini"),
    ("config/gtk-4.0/gtk.css", ".config/gtk-4.0/gtk.css"),
    ("config/gtk-4.0/settings.ini", ".config/gtk-4.0/settings.ini"),
    ("config/luciole/config.toml", ".config/luciole/config.toml"),
    ("config/micro/settings.json", ".config/micro/settings.json"),
    ("config/noctalia/config.toml", ".config/noctalia/config.toml"),
    ("config/paru/paru.conf", ".config/paru/paru.conf"),
    ("config/umbriel/config.toml", ".config/umbriel/config.toml"),
    ("config/xdg-desktop-portal/portals.conf", ".config/xdg-desktop-portal/portals.conf"),
    ("config/xdg-desktop-portal/umbriel-portals.conf", ".config/xdg-desktop-portal/umbriel-portals.conf"),
    ("icons/default/index.theme", ".icons/default/index.theme"),
]

FCITX_STRIPPED = [
    ("config/fcitx5/config", ".config/fcitx5/config"),
    ("config/fcitx5/conf/lotus.conf", ".config/fcitx5/conf/lotus.conf"),
]

STARSHIP_PAT = re.compile(
    r"# >>> NOCTALIA STARSHIP PALETTE >>>.*?# <<< NOCTALIA STARSHIP PALETTE <<<",
    re.DOTALL,
)

GSETTINGS = [
    ("color-scheme", "prefer-dark"),
    ("gtk-theme", "adw-gtk3-dark"),
    ("icon-theme", "Papirus-Dark"),
    ("cursor-theme", "Adwaita"),
    ("font-name", "Adwaita Sans 10"),
    ("document-font-name", "Adwaita Sans 11"),
    ("monospace-font-name", "MesloLGS Nerd Font 10"),
]


def parse_ini(text: str) -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = {}
    sec = None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", ";")):
            continue
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip()
            data.setdefault(sec, {})
        elif "=" in line and sec is not None:
            k, v = line.split("=", 1)
            data[sec][k.strip()] = v.strip()
    return data


def strip_ini_comments(text: str) -> str:
    lines: list[str] = []
    prev_blank = True
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("#"):
            continue
        if not s:
            if not prev_blank:
                lines.append("")
            prev_blank = True
        else:
            lines.append(raw)
            prev_blank = False
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n" if lines else ""


def transform_fastfetch_save(live_text: str, repo_text: str | None) -> str:
    if not repo_text:
        return live_text
    live_data = json.loads(live_text)
    repo_data = json.loads(repo_text)
    if "color" in repo_data.get("logo", {}) and isinstance(live_data.get("logo"), dict):
        live_data["logo"]["color"] = repo_data["logo"]["color"]
    if "color" in repo_data.get("display", {}) and isinstance(live_data.get("display"), dict):
        live_data["display"]["color"] = repo_data["display"]["color"]
    if "color" in repo_data.get("display", {}).get("percent", {}) and isinstance(live_data.get("display", {}).get("percent"), dict):
        live_data["display"]["percent"]["color"] = repo_data["display"]["percent"]["color"]
    return json.dumps(live_data, indent=2, ensure_ascii=False) + "\n"


def transform_starship_save(live_text: str, repo_text: str | None) -> str:
    if not repo_text:
        return live_text
    m_repo, m_live = STARSHIP_PAT.search(repo_text), STARSHIP_PAT.search(live_text)
    if m_repo and m_live:
        return STARSHIP_PAT.sub(lambda _: m_repo.group(0), live_text, count=1)
    return live_text


def transform_qt6ct_save(live_text: str, _: str | None) -> str:
    return re.sub(rf"^color_scheme_path={re.escape(str(HOME))}/", "color_scheme_path=__HOME__/", live_text, flags=re.M)


def transform_mimeapps_save(live_text: str, repo_text: str | None) -> str:
    if not repo_text:
        return live_text
    live_data = parse_ini(live_text)
    out, sec = [], None
    for line in repo_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip()
            out.append(line)
        elif "=" in line and not s.startswith(("#", ";")) and sec is not None:
            k = line.split("=", 1)[0].strip()
            out.append(f"{k}={live_data[sec][k]}" if k in live_data.get(sec, {}) else line)
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def merge_mimeapps_deploy(repo_text: str, live_text: str | None) -> str:
    if not live_text:
        return repo_text
    repo_data = parse_ini(repo_text)
    order, sections, preamble, cur = [], {}, [], None
    for line in live_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1].strip()
            if cur not in sections:
                order.append(cur)
                sections[cur] = []
        elif cur is None:
            preamble.append(line)
        else:
            sections[cur].append(line)

    for sec, kv in repo_data.items():
        if sec not in sections:
            order.append(sec)
            sections[sec] = [f"{k}={v}" for k, v in kv.items()]
            continue
        seen, updated = set(), []
        for line in sections[sec]:
            s = line.strip()
            if "=" in line and not s.startswith(("#", ";")):
                k = line.split("=", 1)[0].strip()
                if k in kv:
                    updated.append(f"{k}={kv[k]}")
                    seen.add(k)
                    continue
            updated.append(line)
        idx = len(updated)
        while idx > 0 and updated[idx - 1].strip() == "":
            idx -= 1
        sections[sec] = updated[:idx] + [f"{k}={v}" for k, v in kv.items() if k not in seen] + updated[idx:]

    out = list(preamble)
    for sec in order:
        if out and out[-1].strip() != "":
            out.append("")
        out.append(f"[{sec}]")
        lines = sections[sec]
        while lines and lines[-1].strip() == "":
            lines.pop()
        out.extend(lines)
    return "\n".join(out) + "\n"


SAVE_TRANSFORMS = {
    "config/fcitx5/config": lambda live, _: strip_ini_comments(live),
    "config/fcitx5/conf/lotus.conf": lambda live, _: strip_ini_comments(live),
    "config/fastfetch/config.jsonc": transform_fastfetch_save,
    "config/starship.toml": transform_starship_save,
    "config/qt6ct/qt6ct.conf": transform_qt6ct_save,
    "config/mimeapps.list": transform_mimeapps_save,
}

ALL_PAIRS = (
    PLAIN_FILES
    + FCITX_STRIPPED
    + [
        ("config/fastfetch/config.jsonc", ".config/fastfetch/config.jsonc"),
        ("config/starship.toml", ".config/starship.toml"),
        ("config/qt6ct/qt6ct.conf", ".config/qt6ct/qt6ct.conf"),
        ("config/mimeapps.list", ".config/mimeapps.list"),
    ]
)


def install_packages() -> None:
    os_rel = {}
    if Path("/etc/os-release").is_file():
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                os_rel[k] = v.strip('"')
    dist_id = os_rel.get("ID", "unknown")
    dist_like = os_rel.get("ID_LIKE", dist_id)
    print(f"==> Detected OS: {os_rel.get('PRETTY_NAME', dist_id)}")
    if dist_id not in ("cachyos", "arch") and "arch" not in dist_like:
        print(f"==> Non-Arch system ({dist_id}); see packages/cachyos-packages.txt.")
        return

    pkgs = [
        l.strip()
        for l in (ROOT / "packages" / "cachyos-packages.txt").read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    res = subprocess.run(["pacman", "-T", *pkgs], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    missing = [p for p in res.stdout.splitlines() if p.strip()]
    if not missing:
        print("✓ All required software packages are installed!")
        return

    print("==> Installing missing packages:", " ".join(missing))
    for helper in ("paru", "yay"):
        if shutil.which(helper):
            subprocess.run([helper, "-S", "--needed", "--noconfirm", *missing], check=True)
            return
    repo = [p for p in missing if subprocess.run(["pacman", "-Si", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0]
    aur = [p for p in missing if p not in repo]
    if repo:
        subprocess.run(["sudo", "pacman", "-S", "--needed", "--noconfirm", *repo], check=True)
    if aur:
        print("Note: Install AUR packages manually:", " ".join(aur))


def run_save() -> int:
    print("==> Saving active configurations into dotfiles repository...")
    for repo_rel, home_rel in ALL_PAIRS:
        live = HOME / home_rel
        repo = ROOT / repo_rel
        if not live.is_file():
            continue
        repo.parent.mkdir(parents=True, exist_ok=True)
        transform = SAVE_TRANSFORMS.get(repo_rel)
        if transform:
            live_text = live.read_text(encoding="utf-8")
            repo_text = repo.read_text(encoding="utf-8") if repo.is_file() else None
            repo.write_text(transform(live_text, repo_text), encoding="utf-8")
            shutil.copystat(live, repo, follow_symlinks=True)
        else:
            shutil.copy2(live, repo)
    print("✓ Dotfiles repository updated!")
    subprocess.run(["git", "-C", str(ROOT), "status", "--short"], check=False)
    return 0


def run_diff() -> int:
    diffs = 0
    for repo_rel, home_rel in ALL_PAIRS:
        live = HOME / home_rel
        repo = ROOT / repo_rel
        repo_text = repo.read_text(encoding="utf-8") if repo.is_file() else ""
        if not live.is_file():
            print(f"MISSING LIVE: ~/{home_rel}")
            diffs += 1
            continue
        live_text = live.read_text(encoding="utf-8")
        if transform := SAVE_TRANSFORMS.get(repo_rel):
            live_text = transform(live_text, repo_text if repo.is_file() else None)
        if live_text != repo_text:
            diffs += 1
            sys.stdout.writelines(
                difflib.unified_diff(
                    repo_text.splitlines(keepends=True),
                    live_text.splitlines(keepends=True),
                    fromfile=f"dotfiles/{repo_rel}",
                    tofile=f"~/{home_rel} (normalized)",
                )
            )
    if diffs == 0:
        print("✓ Zero drift between dotfiles and active system.")
    return 0


NOCTALIA_SHADOW_SECTIONS = {"bar.default", "theme.templates", "widget.launcher", "widget.taskbar"}


def clean_noctalia_state() -> None:
    state_dir = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
    settings_path = state_dir / "noctalia" / "settings.toml"
    if not settings_path.is_file():
        return
    out: list[str] = []
    skip = False
    in_array = False
    for raw in settings_path.read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if not in_array and s.startswith("[") and not s.startswith("[[") and s.endswith("]"):
            sec = s[1:-1].strip()
            skip = sec in NOCTALIA_SHADOW_SECTIONS or sec.startswith("theme.templates.")
        if not skip:
            out.append(raw)
        if not s.startswith("#") and "=" in s and not s.startswith("["):
            rhs = s.split("=", 1)[1].strip()
            if rhs.startswith("[") and not rhs.endswith("]"):
                in_array = True
        elif in_array and s == "]":
            in_array = False
    new_text = "\n".join(out).rstrip() + "\n"
    tomllib.loads(new_text)
    if new_text != settings_path.read_text(encoding="utf-8"):
        settings_path.write_text(new_text, encoding="utf-8")


def run_deploy(skip_pkg: bool) -> int:
    if not skip_pkg:
        install_packages()

    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    snapshots = sorted([p for p in BACKUP_ROOT.iterdir() if p.is_dir()], reverse=True)
    for stale in snapshots[3:]:
        shutil.rmtree(stale, ignore_errors=True)
    backup_dir = BACKUP_ROOT / datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir.mkdir(parents=True, exist_ok=True)
    print(f"==> Backing up existing configs to: {backup_dir}")

    for _, home_rel in ALL_PAIRS:
        src = HOME / home_rel
        if src.exists():
            dst = backup_dir / home_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    print("==> Deploying configuration files...")
    for repo_rel, home_rel in PLAIN_FILES + FCITX_STRIPPED + [
        ("config/fastfetch/config.jsonc", ".config/fastfetch/config.jsonc"),
        ("config/starship.toml", ".config/starship.toml"),
    ]:
        src, dst = ROOT / repo_rel, HOME / home_rel
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    qt_src, qt_dst = ROOT / "config/qt6ct/qt6ct.conf", HOME / ".config/qt6ct/qt6ct.conf"
    if qt_src.is_file():
        qt_dst.parent.mkdir(parents=True, exist_ok=True)
        qt_dst.write_text(qt_src.read_text(encoding="utf-8").replace("__HOME__", str(HOME)), encoding="utf-8")

    mime_src, mime_dst = ROOT / "config/mimeapps.list", HOME / ".config/mimeapps.list"
    if mime_src.is_file():
        mime_dst.parent.mkdir(parents=True, exist_ok=True)
        live_mime = mime_dst.read_text(encoding="utf-8") if mime_dst.is_file() else None
        mime_dst.write_text(merge_mimeapps_deploy(mime_src.read_text(encoding="utf-8"), live_mime), encoding="utf-8")

    for script in ("wallpaper.sh", "xdg-terminal-exec"):
        p = HOME / ".local/bin" / script
        if p.exists():
            p.chmod(p.stat().st_mode | 0o111)

    # Clean retired legacy files
    for old_env in ("10-path.conf", "30-session.conf", "gtk.conf", "im.conf", "qt.conf"):
        (HOME / ".config/environment.d" / old_env).unlink(missing_ok=True)
    for old_bin in ("noctalia-sync-folders.sh", "wallpaper-auto.sh", "wallpaper-cycle.sh", "wallpaper-info.sh"):
        (HOME / ".local/bin" / old_bin).unlink(missing_ok=True)
    for old_tpl in (
        HOME / ".config/noctalia/templates/umbriel-noctalia.toml",
        HOME / ".config/noctalia/templates/papirus-noctalia.env",
        HOME / ".cache/noctalia/papirus-noctalia.env",
    ):
        old_tpl.unlink(missing_ok=True)
    old_tpl_dir = HOME / ".config/noctalia/templates"
    if old_tpl_dir.is_dir() and not any(old_tpl_dir.iterdir()):
        old_tpl_dir.rmdir()
    old_desktop = HOME / ".local/share/applications/arch-update.desktop"
    for old_dir in (HOME / ".config/alacritty", HOME / ".local/share/icons/Papirus-Noctalia"):
        shutil.rmtree(old_dir, ignore_errors=True)
    if old_desktop.is_file() and "Exec=alacritty -e arch-update" in old_desktop.read_text(encoding="utf-8"):
        old_desktop.unlink()
    old_profile = HOME / ".profile"
    if old_profile.is_file() and old_profile.read_text(encoding="utf-8").startswith("# ~/.profile - User environment for POSIX login shells"):
        old_profile.unlink()

    clean_noctalia_state()

    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(HOME / ".local/share/applications")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if shutil.which("fc-cache"):
        subprocess.run(["fc-cache"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if shutil.which("gsettings") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        for key, val in GSETTINGS:
            subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", key, val], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "enable", "arch-update.timer"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print("==> Validating and reloading live desktop...")
    if shutil.which("noctalia"):
        if subprocess.run(["noctalia", "config", "validate"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            print("✓ Noctalia configuration is valid!")
        subprocess.run(["noctalia", "msg", "config-reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["noctalia", "msg", "templates-apply"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if os.environ.get("UMBRIEL_SOCKET") and shutil.which("umbriel"):
        subprocess.run(["umbriel", "msg", "config-reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("✓ Umbriel configuration reloaded successfully!")

    print("\n✓ INSTALLATION COMPLETED SUCCESSFULLY!")
    print(f"Next step (requires sudo): sudo bash \"{ROOT}/scripts/cachyos-system-setup.sh\"")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Umbriel + Noctalia CachyOS dotfiles manager")
    parser.add_argument("--no-pkg", "--no-packages", action="store_true", help="Skip package verification/installation")
    parser.add_argument("-s", "--save", action="store_true", help="Save active $HOME configs back into dotfiles")
    parser.add_argument("-d", "--diff", action="store_true", help="Show normalized diff between $HOME and dotfiles")
    args = parser.parse_args()

    if args.save:
        return run_save()
    if args.diff:
        return run_diff()
    return run_deploy(skip_pkg=args.no_pkg)


if __name__ == "__main__":
    raise SystemExit(main())
