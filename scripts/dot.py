#!/usr/bin/env python3
"""Dotfiles installer, live reloader, diff checker, and zero-drift sync."""

import argparse
import difflib
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import tomllib
from datetime import date, datetime, time
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()


def _config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")


def _state_dir() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")


def _target_path(home_rel: str) -> Path:
    if home_rel.startswith(".config/"):
        return _config_dir() / home_rel.removeprefix(".config/")
    return HOME / home_rel


STATE_DIR = _state_dir()
BACKUP_ROOT = STATE_DIR / "dotfiles" / "backups"

class ManagedFile(NamedTuple):
    repo_rel: str
    home_rel: str
    strategy: str = "copy"
    executable: bool = False


MANAGED_FILES: tuple[ManagedFile, ...] = (
    ManagedFile("bin/power-idle", ".local/bin/power-idle", executable=True),
    ManagedFile("bin/wallpaper", ".local/bin/wallpaper", executable=True),
    ManagedFile("config/ghostty/config.ghostty", ".config/ghostty/config.ghostty"),
    ManagedFile("config/autostart/org.fcitx.Fcitx5.desktop", ".config/autostart/org.fcitx.Fcitx5.desktop"),
    ManagedFile("config/btop/btop.conf", ".config/btop/btop.conf"),
    ManagedFile("config/environment.d/10-desktop.conf", ".config/environment.d/10-desktop.conf"),
    ManagedFile("config/fcitx5/conf/classicui.conf", ".config/fcitx5/conf/classicui.conf"),
    ManagedFile("config/fish/config.fish", ".config/fish/config.fish"),
    ManagedFile("config/fontconfig/conf.d/10-ui-fonts.conf", ".config/fontconfig/conf.d/10-ui-fonts.conf"),
    ManagedFile("config/gtk-3.0/gtk.css", ".config/gtk-3.0/gtk.css"),
    ManagedFile("config/gtk-3.0/settings.ini", ".config/gtk-3.0/settings.ini"),
    ManagedFile("config/gtk-4.0/gtk.css", ".config/gtk-4.0/gtk.css"),
    ManagedFile("config/gtk-4.0/settings.ini", ".config/gtk-4.0/settings.ini"),
    ManagedFile("config/luciole/config.toml", ".config/luciole/config.toml"),
    ManagedFile("config/micro/settings.json", ".config/micro/settings.json"),
    ManagedFile("config/noctalia/config.toml", ".config/noctalia/config.toml"),
    ManagedFile("config/paru/paru.conf", ".config/paru/paru.conf"),
    ManagedFile("config/umbriel/config.toml", ".config/umbriel/config.toml"),
    ManagedFile("config/xdg-desktop-portal/umbriel-portals.conf", ".config/xdg-desktop-portal/umbriel-portals.conf"),
    ManagedFile("config/fcitx5/config", ".config/fcitx5/config", strategy="fcitx_stripped"),
    ManagedFile("config/fastfetch/config.jsonc", ".config/fastfetch/config.jsonc", strategy="fastfetch_jsonc"),
    ManagedFile("config/starship.toml", ".config/starship.toml", strategy="starship_palette"),
    ManagedFile("config/qt6ct/qt6ct.conf", ".config/qt6ct/qt6ct.conf", strategy="qt6ct_template"),
    ManagedFile("config/mimeapps.list", ".config/mimeapps.list", strategy="mimeapps_merge"),
)

PLAIN_FILES = [(m.repo_rel, m.home_rel) for m in MANAGED_FILES if m.strategy == "copy"]
FCITX_STRIPPED = [(m.repo_rel, m.home_rel) for m in MANAGED_FILES if m.strategy == "fcitx_stripped"]
EXECUTABLE_TARGETS = {m.home_rel for m in MANAGED_FILES if m.executable}
_MANAGED_BY_REPO = {m.repo_rel: m for m in MANAGED_FILES}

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
    ("monospace-font-name", "Adwaita Mono 10"),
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


_JSONC_TOKEN_RE = re.compile(
    r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/'
)
_JSONC_TRAILING_COMMA_RE = re.compile(
    r'("(?:\\.|[^"\\])*")|,(\s*[}\]])'
)


def _strip_jsonc(text: str) -> str:
    """Strip // and /* */ comments and trailing commas while preserving strings."""
    no_comments = _JSONC_TOKEN_RE.sub(
        lambda m: m.group(0) if m.group(0).startswith('"') else "",
        text,
    )
    return _JSONC_TRAILING_COMMA_RE.sub(
        lambda m: m.group(1) if m.group(1) is not None else m.group(2),
        no_comments,
    )


def _normalize_jsonc(text: str) -> str:
    return json.dumps(json.loads(_strip_jsonc(text)), indent=2, ensure_ascii=False) + "\n"


def transform_fastfetch_save(live_text: str, repo_text: str | None) -> str:
    if not repo_text:
        return live_text
    live_data = json.loads(_strip_jsonc(live_text))
    repo_data = json.loads(_strip_jsonc(repo_text))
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
    cfg_dir = re.escape(str(_config_dir()))
    home_cfg = re.escape(str(HOME / ".config"))
    return re.sub(rf"^color_scheme_path=(?:{cfg_dir}|{home_cfg})/", "color_scheme_path=__CONFIG_DIR__/", live_text, flags=re.M)


def write_atomic(path: Path, text: str, mode: int = 0o644) -> None:
    """Write text atomically to path using a temp file in the same directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def copy_atomic(src: Path, dst: Path) -> None:
    """Copy src to dst atomically while preserving file metadata."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", dir=dst.parent)
    os.close(fd)
    try:
        shutil.copy2(src, tmp_name)
        os.replace(tmp_name, dst)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _symlink_atomic(link_target: str, dst: Path) -> None:
    """Create or replace a symlink atomically."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst.parent / f".{dst.name}.{os.getpid()}.{secrets.token_hex(6)}"
    try:
        os.symlink(link_target, tmp_path)
        os.replace(tmp_path, dst)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _is_ephemeral_mime_val(val: str) -> bool:
    """Return True if any desktop entry in val is a machine-local userapp-* file."""
    return any(part.strip().startswith("userapp-") for part in val.split(";") if part.strip())


def transform_mimeapps_save(live_text: str, repo_text: str | None) -> str:
    live_data = parse_ini(live_text)
    if not repo_text:
        out_new: list[str] = []
        for sec, kv in live_data.items():
            kept = [(k, v) for k, v in kv.items() if not _is_ephemeral_mime_val(v)]
            if not kept:
                continue
            if out_new:
                out_new.append("")
            out_new.append(f"[{sec}]")
            out_new.extend(f"{k}={v}" for k, v in kept)
        return "\n".join(out_new) + "\n" if out_new else ""

    repo_lines = repo_text.splitlines()
    order: list[str] = []
    sections: dict[str, list[str]] = {}
    preamble: list[str] = []
    cur: str | None = None
    for line in repo_lines:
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

    for sec in order:
        live_kv = live_data.get(sec, {})
        seen: set[str] = set()
        updated: list[str] = []
        for line in sections[sec]:
            s = line.strip()
            if "=" in line and not s.startswith(("#", ";")):
                k = line.split("=", 1)[0].strip()
                seen.add(k)
                if k not in live_kv:
                    continue
                if _is_ephemeral_mime_val(live_kv[k]):
                    updated.append(line)
                    continue
                updated.append(f"{k}={live_kv[k]}")
                continue
            updated.append(line)
        new_entries = [
            f"{k}={v}"
            for k, v in live_kv.items()
            if k not in seen and not _is_ephemeral_mime_val(v)
        ]
        if new_entries:
            idx = len(updated)
            while idx > 0 and updated[idx - 1].strip() == "":
                idx -= 1
            sections[sec] = updated[:idx] + new_entries + updated[idx:]
        else:
            sections[sec] = updated

    for sec, live_kv in live_data.items():
        if sec in sections:
            continue
        kept = [f"{k}={v}" for k, v in live_kv.items() if not _is_ephemeral_mime_val(v)]
        if kept:
            order.append(sec)
            sections[sec] = kept

    out = list(preamble)
    for sec in order:
        lines = list(sections[sec])
        while lines and lines[-1].strip() == "":
            lines.pop()
        has_content = any(l.strip() and not l.strip().startswith(("#", ";")) for l in lines)
        if not has_content and sec not in live_data:
            continue
        if out and out[-1].strip() != "":
            out.append("")
        out.append(f"[{sec}]")
        out.extend(lines)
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


_STRATEGY_SAVE_TRANSFORMS = {
    "fcitx_stripped": lambda live, _: strip_ini_comments(live),
    "fastfetch_jsonc": transform_fastfetch_save,
    "starship_palette": transform_starship_save,
    "qt6ct_template": transform_qt6ct_save,
    "mimeapps_merge": transform_mimeapps_save,
}

SAVE_TRANSFORMS = {
    m.repo_rel: _STRATEGY_SAVE_TRANSFORMS[m.strategy]
    for m in MANAGED_FILES
    if m.strategy in _STRATEGY_SAVE_TRANSFORMS
}

ALL_PAIRS = [(m.repo_rel, m.home_rel) for m in MANAGED_FILES]


def _split_repo_and_aur(missing: list[str]) -> tuple[list[str], list[str]]:
    res = subprocess.run(["pacman", "-Slq"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    sync_pkgs = set(res.stdout.splitlines()) if res.returncode == 0 else set()
    repo, aur = [], []
    for p in missing:
        if p in sync_pkgs or subprocess.run(["pacman", "-Si", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            repo.append(p)
        else:
            aur.append(p)
    return repo, aur


def install_packages(warnings: list[str] | None = None) -> bool:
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
        return True

    pkgs = [
        l.strip()
        for l in (ROOT / "packages" / "cachyos-packages.txt").read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    res = subprocess.run(["pacman", "-T", *pkgs], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    missing = [p for p in res.stdout.splitlines() if p.strip()]
    if res.returncode == 0 and not missing:
        print("✓ All required software packages are installed!")
        return True
    if res.returncode != 0 and not missing:
        err = res.stderr.strip() or f"exit {res.returncode}"
        print(f"ERROR: pacman -T failed ({err})", file=sys.stderr)
        return False

    repo, aur = _split_repo_and_aur(missing)
    if repo:
        print("==> Installing official repository packages:", " ".join(repo))
        subprocess.run(["sudo", "pacman", "-S", "--needed", "--noconfirm", *repo], check=True)
    if aur:
        helper = next((h for h in ("paru", "yay") if shutil.which(h)), None)
        if helper:
            print("==> Installing AUR packages (best-effort):", " ".join(aur))
            failed_aur: list[str] = []
            for pkg in aur:
                if subprocess.run([helper, "-S", "--needed", "--noconfirm", pkg], check=False).returncode != 0:
                    failed_aur.append(pkg)
            if failed_aur:
                print(
                    f"WARNING: Failed to install AUR package(s): {' '.join(failed_aur)} (continuing config deployment)",
                    file=sys.stderr,
                )
                if warnings is not None:
                    warnings.append(f"failed AUR package(s): {' '.join(failed_aur)}")
        else:
            print("Note: Install AUR packages manually:", " ".join(aur))
            if warnings is not None:
                warnings.append(f"missing AUR helper for: {' '.join(aur)}")
    return True


def run_save() -> int:
    print("==> Saving active configurations into dotfiles repository...")
    for repo_rel, home_rel in ALL_PAIRS:
        live = _target_path(home_rel)
        repo = ROOT / repo_rel
        if not live.is_file():
            continue
        repo.parent.mkdir(parents=True, exist_ok=True)
        transform = SAVE_TRANSFORMS.get(repo_rel)
        if transform:
            live_text = live.read_text(encoding="utf-8")
            repo_text = repo.read_text(encoding="utf-8") if repo.is_file() else None
            write_atomic(repo, transform(live_text, repo_text))
            shutil.copystat(live, repo, follow_symlinks=True)
        else:
            copy_atomic(live, repo)

    shadows = check_noctalia_shadows()
    if shadows:
        print("WARNING: Noctalia GUI overrides in settings.toml shadow or will be cleaned by deploy:")
        for path, repo_val, state_val in shadows:
            print(f"  - {path}: repo={repo_val!r} vs settings.toml={state_val!r}")
        print(
            "These overrides were NOT merged into config/noctalia/config.toml and will be cleared on next deploy.\n"
            "Update config/noctalia/config.toml if intended, or run ./install.sh --no-pkg to clear shadow overrides."
        )
        print("⚠ Dotfiles repository updated, but Noctalia GUI shadow overrides remain unmerged.", file=sys.stderr)
        subprocess.run(["git", "-C", str(ROOT), "status", "--short"], check=False)
        return 2

    print("✓ Dotfiles repository updated!")
    subprocess.run(["git", "-C", str(ROOT), "status", "--short"], check=False)
    return 0


def _compare_pair_texts(repo_rel: str, repo_text: str, live_text: str) -> tuple[str, str]:
    """Return normalized (repo_text, live_text) suitable for diff and no-op checks."""
    transform = SAVE_TRANSFORMS.get(repo_rel)
    norm_live = transform(live_text, repo_text if repo_text else None) if transform else live_text
    norm_repo = (
        _normalize_jsonc(repo_text)
        if repo_rel == "config/fastfetch/config.jsonc" and repo_text
        else repo_text
    )
    return norm_repo, norm_live


def _plan_managed_changes() -> tuple[dict[str, str], list[tuple[str, object, object]]]:
    """Inspect managed files and Noctalia state without mutating disk.

    Returns (file_actions_by_home_rel, noctalia_shadow_diffs) where each action is
    one of: 'create', 'update', 'chmod', 'unchanged'.
    """
    actions: dict[str, str] = {}
    for repo_rel, home_rel in ALL_PAIRS:
        src = ROOT / repo_rel
        dst = _target_path(home_rel)
        if not src.is_file():
            actions[home_rel] = "unchanged"
            continue
        if dst.is_symlink() or not dst.is_file():
            actions[home_rel] = "update" if dst.is_symlink() else "create"
            continue
        repo_text = src.read_text(encoding="utf-8")
        live_text = dst.read_text(encoding="utf-8")
        meta = _MANAGED_BY_REPO.get(repo_rel)
        strategy = meta.strategy if meta is not None else "copy"
        if strategy == "qt6ct_template":
            rendered = repo_text.replace("__CONFIG_DIR__", str(_config_dir())).replace("__HOME__", str(HOME))
            changed = live_text != rendered
        elif strategy == "mimeapps_merge":
            merged = merge_mimeapps_deploy(repo_text, live_text)
            changed = live_text != merged
        else:
            norm_repo, norm_live = _compare_pair_texts(repo_rel, repo_text, live_text)
            changed = norm_live != norm_repo
        if changed:
            actions[home_rel] = "update"
        elif home_rel in EXECUTABLE_TARGETS and (dst.stat().st_mode & 0o111) == 0:
            actions[home_rel] = "chmod"
        else:
            actions[home_rel] = "unchanged"
    shadows = check_noctalia_shadows()
    return actions, shadows


def run_diff() -> int:
    diffs = 0
    for repo_rel, home_rel in ALL_PAIRS:
        live = _target_path(home_rel)
        repo = ROOT / repo_rel
        repo_text = repo.read_text(encoding="utf-8") if repo.is_file() else ""
        if not live.is_file():
            print(f"MISSING LIVE: ~/{home_rel}")
            diffs += 1
            continue
        live_text = live.read_text(encoding="utf-8")
        compare_repo, norm_live = _compare_pair_texts(repo_rel, repo_text if repo.is_file() else "", live_text)
        if norm_live != compare_repo:
            diffs += 1
            sys.stdout.writelines(
                difflib.unified_diff(
                    compare_repo.splitlines(keepends=True),
                    norm_live.splitlines(keepends=True),
                    fromfile=f"dotfiles/{repo_rel}",
                    tofile=f"~/{home_rel} (normalized)",
                )
            )
        if home_rel in EXECUTABLE_TARGETS and (live.stat().st_mode & 0o111) == 0:
            print(f"NON-EXECUTABLE LIVE: ~/{home_rel}")
            diffs += 1
    for path, repo_val, state_val in check_noctalia_shadows():
        diffs += 1
        print(f"SHADOW OVERRIDE ({_noctalia_state_path()}): {path} repo={repo_val!r} live={state_val!r}")
    if diffs == 0:
        print("✓ Managed configuration files match the repository.")
        return 0
    return 1


NOCTALIA_DYNAMIC_TOP_KEYS = {"wallpaper"}
_BARE_TOML_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _noctalia_state_path() -> Path:
    return _state_dir() / "noctalia" / "settings.toml"


def _format_toml_key(key: str) -> str:
    return key if _BARE_TOML_KEY_RE.match(key) else json.dumps(key, ensure_ascii=False)


def _format_toml_value(val: object) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        return repr(val)
    if isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, (datetime, date, time)):
        return val.isoformat()
    if isinstance(val, list):
        return "[" + ", ".join(_format_toml_value(item) for item in val) + "]"
    if isinstance(val, dict):
        return (
            "{"
            + ", ".join(
                f"{_format_toml_key(k)} = {_format_toml_value(v)}"
                for k, v in sorted(val.items())
            )
            + "}"
        )
    raise TypeError(f"Unsupported TOML scalar/array value: {type(val).__name__}")


def _is_array_of_tables(val: object) -> bool:
    return isinstance(val, list) and len(val) > 0 and all(isinstance(item, dict) for item in val)


def _emit_toml_table(
    out: list[str],
    table: dict[str, object],
    prefix: tuple[str, ...],
    emit_header: bool = True,
) -> None:
    scalars: list[tuple[str, object]] = []
    subtables: list[tuple[str, dict[str, object]]] = []
    array_tables: list[tuple[str, list[dict[str, object]]]] = []

    for k in sorted(table.keys()):
        v = table[k]
        if isinstance(v, dict):
            subtables.append((k, v))
        elif _is_array_of_tables(v):
            array_tables.append((k, v))
        else:
            scalars.append((k, v))

    if emit_header and prefix and (scalars or (not subtables and not array_tables)):
        if out and out[-1] != "":
            out.append("")
        out.append("[" + ".".join(_format_toml_key(p) for p in prefix) + "]")

    for k, v in scalars:
        out.append(f"{_format_toml_key(k)} = {_format_toml_value(v)}")

    for k, sub in subtables:
        _emit_toml_table(out, sub, prefix + (k,))

    for k, items in array_tables:
        arr_prefix = prefix + (k,)
        header = "[[" + ".".join(_format_toml_key(p) for p in arr_prefix) + "]]"
        for item in items:
            if out and out[-1] != "":
                out.append("")
            out.append(header)
            _emit_toml_table(out, item, arr_prefix, emit_header=False)


def dump_toml(data: dict[str, object]) -> str:
    """Serialize a Python dict (from tomllib) back to TOML using only stdlib."""
    out: list[str] = []
    _emit_toml_table(out, data, ())
    rendered = "\n".join(out).strip() + "\n" if out else ""
    if tomllib.loads(rendered) != data:
        raise ValueError("TOML round-trip verification failed")
    return rendered


def collect_leaf_paths(data: dict[str, object], prefix: tuple[str, ...] = ()) -> dict[tuple[str, ...], object]:
    """Flatten nested dict keys into leaf path -> value, skipping dynamic top-level keys."""
    leaves: dict[tuple[str, ...], object] = {}
    for k, v in data.items():
        if not prefix and k in NOCTALIA_DYNAMIC_TOP_KEYS:
            continue
        path = prefix + (k,)
        if isinstance(v, dict):
            leaves.update(collect_leaf_paths(v, path))
        else:
            leaves[path] = v
    return leaves


def find_noctalia_shadow_diffs(repo_cfg: dict[str, object], state_cfg: dict[str, object]) -> list[tuple[str, object, object]]:
    """Return (dotted_path, repo_val, state_val) where settings.toml overrides config.toml."""
    repo_leaves = collect_leaf_paths(repo_cfg)
    state_leaves = collect_leaf_paths(state_cfg)
    diffs: list[tuple[str, object, object]] = []
    for path in sorted(repo_leaves.keys()):
        if path in state_leaves and state_leaves[path] != repo_leaves[path]:
            diffs.append((".".join(path), repo_leaves[path], state_leaves[path]))
    return diffs


def _managed_noctalia_cfg() -> dict[str, object]:
    repo_path = ROOT / "config/noctalia/config.toml"
    cfg = tomllib.loads(repo_path.read_text(encoding="utf-8")) if repo_path.is_file() else {}
    idle_override = _config_dir() / "noctalia" / "zz-power-idle.toml"
    if idle_override.is_file():
        idle_data = tomllib.loads(idle_override.read_text(encoding="utf-8"))
        if isinstance(idle_data.get("idle"), dict):
            cfg["idle"] = idle_data["idle"]
    return cfg


def check_noctalia_shadows() -> list[tuple[str, object, object]]:
    state_path = _noctalia_state_path()
    if not (ROOT / "config/noctalia/config.toml").is_file() or not state_path.is_file():
        return []
    repo_cfg = _managed_noctalia_cfg()
    state_cfg = tomllib.loads(state_path.read_text(encoding="utf-8"))
    diffs = find_noctalia_shadow_diffs(repo_cfg, state_cfg)
    if "idle" in state_cfg and not any(k == "idle" or k.startswith("idle.") for k, _, _ in diffs):
        diffs.append(("idle", "<managed by power-idle>", state_cfg["idle"]))
    if isinstance(repo_cfg.get("theme"), dict) and repo_cfg["theme"].get("source") == "wallpaper":
        if isinstance(state_cfg.get("theme"), dict) and "community_palette" in state_cfg["theme"]:
            diffs.append(("theme.community_palette", None, state_cfg["theme"]["community_palette"]))
    return diffs


def _prune_empty_dicts(d: dict[str, object]) -> None:
    for k in list(d.keys()):
        v = d[k]
        if isinstance(v, dict):
            _prune_empty_dicts(v)
            if not v:
                del d[k]


def _delete_leaf_path(d: dict[str, object], path: tuple[str, ...]) -> bool:
    cur: object = d
    for part in path[:-1]:
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    if isinstance(cur, dict) and path[-1] in cur:
        del cur[path[-1]]
        return True
    return False


def clean_noctalia_state() -> None:
    """Strip repo-managed keys and stale GUI junk from Noctalia settings.toml."""
    repo_path = ROOT / "config/noctalia/config.toml"
    settings_path = _noctalia_state_path()
    if not repo_path.is_file() or not settings_path.is_file():
        return

    repo_cfg = _managed_noctalia_cfg()
    original_text = settings_path.read_text(encoding="utf-8")
    state_cfg = tomllib.loads(original_text)

    changed = False
    for path in collect_leaf_paths(repo_cfg):
        if _delete_leaf_path(state_cfg, path):
            changed = True

    if "idle" in state_cfg:
        del state_cfg["idle"]
        changed = True

    if isinstance(repo_cfg.get("theme"), dict) and repo_cfg["theme"].get("source") == "wallpaper":
        if isinstance(state_cfg.get("theme"), dict) and "community_palette" in state_cfg["theme"]:
            del state_cfg["theme"]["community_palette"]
            changed = True

    if not changed:
        return

    _prune_empty_dicts(state_cfg)
    new_text = dump_toml(state_cfg)
    if new_text != original_text:
        write_atomic(settings_path, new_text)


def _run_checked(cmd: list[str], label: str) -> bool:
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        print(f"ERROR: {label} failed (exit {res.returncode}):", file=sys.stderr)
        if res.stdout.strip():
            print(res.stdout.strip(), file=sys.stderr)
        return False
    return True


def _validate_and_reload() -> bool:
    had_error = False
    if shutil.which("noctalia"):
        if _run_checked(["noctalia", "config", "validate"], "noctalia post-deploy validation"):
            print("✓ Noctalia configuration is valid!")
            if subprocess.run(["noctalia", "msg", "status"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
                if not _run_checked(["noctalia", "msg", "config-reload"], "noctalia config-reload"):
                    had_error = True
                elif not _run_checked(["noctalia", "msg", "templates-apply"], "noctalia templates-apply"):
                    had_error = True
        else:
            had_error = True

    if shutil.which("umbriel"):
        if _run_checked(["umbriel", "config", "validate"], "umbriel post-deploy validation"):
            if os.environ.get("UMBRIEL_SOCKET"):
                if _run_checked(["umbriel", "msg", "config-reload"], "umbriel config-reload"):
                    print("✓ Umbriel configuration reloaded successfully!")
                else:
                    had_error = True
        else:
            had_error = True

    return not had_error


def _snapshot_entry(src: Path, backup_dir: Path, backup_rel: str) -> dict[str, object]:
    if src.is_symlink():
        return {"state": "symlink", "link_target": os.readlink(src)}
    if src.is_file():
        dst = backup_dir / backup_rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return {"state": "file", "backup_rel": backup_rel}
    return {"state": "absent"}


def _snapshot_sort_key(snap: Path) -> str:
    return snap.name.removeprefix("pre-restore_")


def _is_temp_snapshot(snap: Path) -> bool:
    return snap.name.startswith(".tmp-")


def _create_snapshot(prefix: str = "") -> tuple[Path, dict[str, object]]:
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    snap_name = f"{prefix}{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
    backup_dir = BACKUP_ROOT / snap_name
    tmp_dir = BACKUP_ROOT / f".tmp-{snap_name}"
    tmp_dir.mkdir(parents=False, exist_ok=False)
    try:
        entries: dict[str, object] = {}
        for _, home_rel in ALL_PAIRS:
            entries[home_rel] = _snapshot_entry(_target_path(home_rel), tmp_dir, f"files/{home_rel}")

        noctalia_state = _snapshot_entry(_noctalia_state_path(), tmp_dir, "state/noctalia/settings.toml")
        manifest: dict[str, object] = {
            "version": 1,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "complete": True,
            "entries": entries,
            "noctalia_state": noctalia_state,
        }
        write_atomic(tmp_dir / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        tmp_dir.rename(backup_dir)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return backup_dir, manifest


def _has_required_payload(snap: Path, entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    state = entry.get("state")
    if state == "file":
        backup_rel = entry.get("backup_rel")
        return isinstance(backup_rel, str) and (snap / backup_rel).is_file()
    if state == "symlink":
        return isinstance(entry.get("link_target"), str)
    return state == "absent"


def _is_valid_snapshot(snap: Path) -> tuple[bool, str]:
    if _is_temp_snapshot(snap):
        return False, "incomplete/temp"
    manifest_path = snap / "manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return False, "incomplete/invalid"
        if not (
            isinstance(data, dict)
            and data.get("version") == 1
            and data.get("complete") is True
            and isinstance(data.get("entries"), dict)
            and len(data["entries"]) > 0
        ):
            return False, "incomplete/invalid"
        for entry in data["entries"].values():
            if not _has_required_payload(snap, entry):
                return False, "incomplete/missing payload"
        noctalia_state = data.get("noctalia_state")
        if noctalia_state is not None and not _has_required_payload(snap, noctalia_state):
            return False, "incomplete/missing payload"
        return True, "manifest v1"
    if (snap / "files").is_dir() or (snap / "state").is_dir():
        return False, "incomplete v1"
    has_file = any(p.is_file() for p in snap.rglob("*"))
    return (True, "legacy") if has_file else (False, "incomplete/invalid")


def _prune_snapshots(keep: int = 4, protect: set[Path] | None = None) -> None:
    if not BACKUP_ROOT.is_dir():
        return
    protected = {p.resolve() for p in (protect or set())}
    regular: list[Path] = []
    pre_restore: list[Path] = []
    for p in BACKUP_ROOT.iterdir():
        if not p.is_dir():
            continue
        if _is_temp_snapshot(p):
            if p.resolve() not in protected:
                shutil.rmtree(p, ignore_errors=True)
        elif not _is_valid_snapshot(p)[0]:
            continue
        elif p.name.startswith("pre-restore_"):
            pre_restore.append(p)
        else:
            regular.append(p)
    regular.sort(key=_snapshot_sort_key, reverse=True)
    regular_keep: set[Path] = {p.resolve() for p in regular[:keep]}
    if len(regular) > keep:
        # Preserve the oldest valid regular snapshot as a baseline.
        regular_keep.add(regular[-1].resolve())
    for stale in regular:
        resolved = stale.resolve()
        if resolved in regular_keep or resolved in protected:
            continue
        shutil.rmtree(stale, ignore_errors=True)

    pre_restore.sort(key=_snapshot_sort_key, reverse=True)
    for stale in pre_restore[keep:]:
        if stale.resolve() in protected:
            continue
        shutil.rmtree(stale, ignore_errors=True)


def _restore_entry(backup_dir: Path, entry: dict[str, object], dst: Path) -> str:
    state = entry.get("state")
    if state == "file":
        backup_rel = entry.get("backup_rel")
        if not isinstance(backup_rel, str):
            print(f"ERROR: Invalid backup_rel for {dst}", file=sys.stderr)
            return "failed"
        src = backup_dir / backup_rel
        if not src.is_file():
            print(f"ERROR: Missing backup file for {dst}: {src}", file=sys.stderr)
            return "failed"
        copy_atomic(src, dst)
        return "restored"
    if state == "symlink":
        link_target = entry.get("link_target")
        if not isinstance(link_target, str):
            print(f"ERROR: Invalid link_target for {dst}", file=sys.stderr)
            return "failed"
        _symlink_atomic(link_target, dst)
        return "restored"
    if state == "absent":
        if dst.exists() or dst.is_symlink():
            deployed_sha = entry.get("deployed_sha256")
            if (
                isinstance(deployed_sha, str)
                and dst.is_file()
                and not dst.is_symlink()
                and _sha256(dst) == deployed_sha
            ):
                dst.unlink()
                return "restored"
            print(f"NOTE: Preserving modified/untracked file: {dst}")
        return "skipped"
    print(f"ERROR: Unknown snapshot entry state {state!r} for {dst}", file=sys.stderr)
    return "failed"


def run_restore(target: str) -> int:
    snapshots = (
        sorted(
            [p for p in BACKUP_ROOT.iterdir() if p.is_dir() and not _is_temp_snapshot(p)],
            key=_snapshot_sort_key,
            reverse=True,
        )
        if BACKUP_ROOT.is_dir()
        else []
    )
    if target == "list":
        if not snapshots:
            print(f"No backup snapshots found in {BACKUP_ROOT}")
            return 0
        print(f"Available backups in {BACKUP_ROOT}:")
        for snap in snapshots:
            _, kind = _is_valid_snapshot(snap)
            print(f"  - {snap.name} ({kind})")
        return 0

    if not snapshots:
        print(f"ERROR: No backup snapshots found in {BACKUP_ROOT}", file=sys.stderr)
        return 1

    if target == "latest":
        regular = [s for s in snapshots if not s.name.startswith("pre-restore_")]
        pre_snaps = [s for s in snapshots if s.name.startswith("pre-restore_")]
        chosen: tuple[Path, str] | None = None
        for snap in regular + pre_snaps:
            valid, kind = _is_valid_snapshot(snap)
            if valid:
                chosen = (snap, kind)
                break
        if chosen is None:
            print(f"ERROR: No valid backup snapshots found in {BACKUP_ROOT}", file=sys.stderr)
            return 1
        backup_dir, kind = chosen
    else:
        backup_dir = BACKUP_ROOT / target
        if not backup_dir.is_dir():
            print(f"ERROR: Backup snapshot not found: {backup_dir}", file=sys.stderr)
            return 1
        valid, kind = _is_valid_snapshot(backup_dir)
        if not valid:
            print(f"ERROR: Backup snapshot is incomplete or invalid: {backup_dir}", file=sys.stderr)
            return 1

    pre_dir, _ = _create_snapshot(prefix="pre-restore_")
    _prune_snapshots(keep=4, protect={pre_dir, backup_dir})
    print(f"==> Saved pre-restore safety snapshot to: {pre_dir}")
    print(f"==> Restoring configs from: {backup_dir} ({kind})")

    restored = 0
    failed = 0
    if kind == "manifest v1":
        manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
        entries = manifest.get("entries", {})
        if isinstance(entries, dict):
            for home_rel, entry in sorted(entries.items()):
                if isinstance(entry, dict):
                    status = _restore_entry(backup_dir, entry, _target_path(home_rel))
                    if status == "restored":
                        restored += 1
                    elif status == "failed":
                        failed += 1
        noctalia_state = manifest.get("noctalia_state")
        if isinstance(noctalia_state, dict):
            status = _restore_entry(backup_dir, noctalia_state, _noctalia_state_path())
            if status == "restored":
                restored += 1
            elif status == "failed":
                failed += 1
    else:
        for src in sorted(backup_dir.rglob("*")):
            if not src.is_file():
                continue
            rel_str = src.relative_to(backup_dir).as_posix()
            dst = _noctalia_state_path() if rel_str == ".local/state/noctalia/settings.toml" else _target_path(rel_str)
            copy_atomic(src, dst)
            restored += 1

    for script in ("power-idle", "wallpaper"):
        p = HOME / ".local/bin" / script
        if p.exists() and not p.is_symlink():
            p.chmod(p.stat().st_mode | 0o111)

    power_idle_bin = HOME / ".local/bin/power-idle"
    if power_idle_bin.is_file():
        subprocess.run([str(power_idle_bin), "--no-reload"], check=False)

    print(f"==> Restored/reverted {restored} file(s), failed {failed}. Validating and reloading live desktop...")
    reloaded = _validate_and_reload()
    if failed > 0 or not reloaded:
        print(f"\n✗ PARTIAL RESTORE OR RELOAD ERRORS (failed={failed}). Pre-restore snapshot: {pre_dir}", file=sys.stderr)
        return 1

    print("\n✓ RESTORE COMPLETED SUCCESSFULLY!")
    return 0


def _missing_packages() -> list[str] | None:
    """Return missing package names from packages/cachyos-packages.txt, or None if unavailable."""
    pkg_file = ROOT / "packages" / "cachyos-packages.txt"
    if not pkg_file.is_file() or not shutil.which("pacman"):
        return None
    pkgs = [
        l.strip()
        for l in pkg_file.read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    res = subprocess.run(["pacman", "-T", *pkgs], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    missing = [p for p in res.stdout.splitlines() if p.strip()]
    if res.returncode != 0 and not missing:
        return None
    return missing


def _noctalia_state_needs_clean() -> bool:
    repo_path = ROOT / "config/noctalia/config.toml"
    settings_path = _noctalia_state_path()
    if not repo_path.is_file() or not settings_path.is_file():
        return False
    repo_cfg = _managed_noctalia_cfg()
    original_text = settings_path.read_text(encoding="utf-8")
    state_cfg = tomllib.loads(original_text)
    changed = False
    for path in collect_leaf_paths(repo_cfg):
        if _delete_leaf_path(state_cfg, path):
            changed = True
    if "idle" in state_cfg:
        del state_cfg["idle"]
        changed = True
    if isinstance(repo_cfg.get("theme"), dict) and repo_cfg["theme"].get("source") == "wallpaper":
        if isinstance(state_cfg.get("theme"), dict) and "community_palette" in state_cfg["theme"]:
            del state_cfg["theme"]["community_palette"]
            changed = True
    if not changed:
        return False
    _prune_empty_dicts(state_cfg)
    return dump_toml(state_cfg) != original_text


def run_plan(skip_pkg: bool) -> int:
    actions, shadows = _plan_managed_changes()
    to_create = sorted(h for h, a in actions.items() if a == "create")
    to_update = sorted(h for h, a in actions.items() if a == "update")
    to_chmod = sorted(h for h, a in actions.items() if a == "chmod")
    unchanged = sum(1 for a in actions.values() if a == "unchanged")
    state_needs_clean = _noctalia_state_needs_clean()

    print("==> Deployment plan (dry-run):")
    print(f"  Files to create:          {len(to_create)}")
    for h in to_create:
        print(f"    + ~/{h}")
    print(f"  Files to update:          {len(to_update)}")
    for h in to_update:
        print(f"    ~ ~/{h}")
    print(f"  Files to fix +x:          {len(to_chmod)}")
    for h in to_chmod:
        print(f"    ! ~/{h}")
    print(f"  Files unchanged:          {unchanged}")
    print(f"  Noctalia state cleanup:   {'yes' if state_needs_clean else 'no'}")
    print(f"  GUI overrides to clear:   {len(shadows)}")
    for path, repo_val, state_val in shadows:
        print(f"    - {path}: repo={repo_val!r} vs settings.toml={state_val!r}")

    if not skip_pkg:
        missing = _missing_packages()
        if missing is None:
            print("  Packages to install:      (skipped / pacman unavailable)")
        else:
            print(f"  Packages to install:      {len(missing)}")
            for p in missing:
                print(f"    + {p}")
    else:
        print("  Packages to install:      (skipped via --no-pkg)")

    fontconfig_changed = actions.get(".config/fontconfig/conf.d/10-ui-fonts.conf") in ("create", "update")
    hooks = ["power-idle --no-reload"]
    if fontconfig_changed:
        hooks.append("fc-cache")
    if shutil.which("gsettings") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        hooks.append(f"gsettings ({len(GSETTINGS)} keys)")
    if shutil.which("systemctl"):
        hooks.append("systemctl --user enable arch-update.timer")
    if shutil.which("busctl"):
        hooks.append("fcitx5 classicui reload")
    print("  Post-deploy hooks:        " + ", ".join(hooks))
    will_snapshot = bool(to_create or to_update or to_chmod or state_needs_clean)
    print(f"  Snapshot backup:          {'yes' if will_snapshot else 'no (no-op)'}")
    print("\nNo changes have been applied.")
    return 0


def _read_fcitx_default_im() -> str | None:
    profile = _config_dir() / "fcitx5" / "profile"
    if not profile.is_file():
        return None
    for line in profile.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("DefaultIM="):
            val = s.split("=", 1)[1].strip()
            return val or None
    return None


def run_doctor() -> int:
    ok_count = 0
    warn_count = 0
    err_count = 0

    def report(level: str, msg: str) -> None:
        nonlocal ok_count, warn_count, err_count
        if level == "ok":
            ok_count += 1
            print(f"  ✓ {msg}")
        elif level == "warn":
            warn_count += 1
            print(f"  ⚠ {msg}")
        else:
            err_count += 1
            print(f"  ✗ {msg}")

    print("Desktop")
    for binary in ("umbriel", "noctalia", "luciole", "ghostty"):
        if shutil.which(binary):
            report("ok", f"{binary} installed")
        else:
            report("err", f"{binary} missing from PATH")

    for name, cmd in (
        ("umbriel", ["umbriel", "config", "validate"]),
        ("noctalia", ["noctalia", "config", "validate"]),
        ("luciole", ["luciole", "config", "validate", str(_config_dir() / "luciole" / "config.toml")]),
    ):
        if shutil.which(name):
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if res.returncode == 0:
                report("ok", f"{name} config valid")
            else:
                detail = res.stdout.strip().splitlines()[0] if res.stdout.strip() else f"exit {res.returncode}"
                report("err", f"{name} config invalid ({detail})")

    if shutil.which("noctalia"):
        res = subprocess.run(["noctalia", "msg", "status"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode == 0:
            report("ok", "noctalia shell running")
        else:
            report("warn", "noctalia shell not running")

    print("\nManaged Configs")
    actions, shadows = _plan_managed_changes()
    drifted = sorted(h for h, a in actions.items() if a in ("create", "update"))
    non_exec = sorted(h for h, a in actions.items() if a == "chmod")
    if not drifted and not non_exec:
        report("ok", "all managed files match repository and permissions")
    else:
        for h in drifted:
            report("warn", f"drift ({actions[h]}): ~/{h}")
        for h in non_exec:
            report("err", f"missing executable bit: ~/{h}")
    if shadows:
        for path, repo_val, state_val in shadows:
            report("warn", f"Noctalia GUI shadow override: {path} (repo={repo_val!r}, live={state_val!r})")
    else:
        report("ok", "no Noctalia GUI shadow overrides")

    print("\nTheme Palettes")
    cfg_dir = _config_dir()
    for label, rel in (
        ("Umbriel palette", "umbriel/noctalia.toml"),
        ("GTK3 palette", "gtk-3.0/noctalia.css"),
        ("GTK4 palette", "gtk-4.0/noctalia.css"),
        ("Qt6 palette", "qt6ct/colors/noctalia.conf"),
    ):
        if (cfg_dir / rel).is_file():
            report("ok", f"{label} present (~/.config/{rel})")
        else:
            report("warn", f"{label} missing (~/.config/{rel})")

    print("\nSession & Local Setup")
    login_shell = os.environ.get("SHELL", "")
    if shutil.which("getent"):
        user = os.environ.get("USER") or Path.home().name
        res = subprocess.run(["getent", "passwd", user], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        if res.returncode == 0 and ":" in res.stdout:
            login_shell = res.stdout.strip().rsplit(":", 1)[-1]
    if login_shell.endswith("/fish"):
        report("ok", f"login shell is fish ({login_shell})")
    else:
        report("warn", f"login shell is {login_shell or 'unknown'} (expected fish)")

    if shutil.which("systemctl"):
        res = subprocess.run(
            ["systemctl", "is-active", "power-profiles-daemon"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if res.returncode == 0:
            report("ok", "power-profiles-daemon active")
        else:
            report("warn", "power-profiles-daemon not active")

    if shutil.which("pgrep"):
        if subprocess.run(["pgrep", "-x", "fcitx5"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            report("ok", "fcitx5 running")
        else:
            report("warn", "fcitx5 not running")
    im = _read_fcitx_default_im()
    if im:
        report("ok", f"Fcitx5 DefaultIM configured: {im}")
    else:
        report("warn", "no DefaultIM configured in ~/.config/fcitx5/profile")

    if (cfg_dir / "umbriel" / "local.toml").is_file():
        report("ok", "machine-local Umbriel override present (~/.config/umbriel/local.toml)")
    else:
        report("warn", "no ~/.config/umbriel/local.toml (optional per-machine display scale)")

    for app in ("thorium-browser", "mpv"):
        if shutil.which(app):
            report("ok", f"{app} installed")
        else:
            report("warn", f"{app} not found in PATH")

    print(f"\nSummary: {ok_count} ok, {warn_count} warning(s), {err_count} error(s)")
    return 1 if err_count > 0 else 0


def run_deploy(skip_pkg: bool) -> int:
    warnings: list[str] = []
    if not skip_pkg and not install_packages(warnings=warnings):
        return 1

    print("==> Pre-validating repository configurations...")
    if shutil.which("umbriel"):
        if not _run_checked(
            ["umbriel", "config", "validate", "-c", str(ROOT / "config/umbriel/config.toml")],
            "umbriel pre-validation",
        ):
            return 1
    if shutil.which("noctalia"):
        if not _run_checked(
            ["noctalia", "config", "validate", str(ROOT / "config/noctalia/config.toml")],
            "noctalia pre-validation",
        ):
            return 1
    if shutil.which("luciole"):
        if not _run_checked(
            ["luciole", "config", "validate", str(ROOT / "config/luciole/config.toml")],
            "luciole pre-validation",
        ):
            return 1

    actions, _ = _plan_managed_changes()
    state_needs_clean = _noctalia_state_needs_clean()
    has_file_changes = any(a != "unchanged" for a in actions.values())
    fontconfig_changed = actions.get(".config/fontconfig/conf.d/10-ui-fonts.conf") in ("create", "update")

    backup_dir: Path | None = None
    manifest: dict[str, object] | None = None
    if has_file_changes or state_needs_clean:
        backup_dir, manifest = _create_snapshot()
        print(f"==> Backing up existing configs to: {backup_dir}")
    else:
        print("==> No managed file changes; skipping backup snapshot.")

    print("==> Deploying configuration files...")
    for m in MANAGED_FILES:
        action = actions.get(m.home_rel, "unchanged")
        src, dst = ROOT / m.repo_rel, _target_path(m.home_rel)
        if not src.is_file():
            continue
        if action in ("create", "update"):
            if m.strategy == "qt6ct_template":
                qt_text = src.read_text(encoding="utf-8").replace("__CONFIG_DIR__", str(_config_dir())).replace("__HOME__", str(HOME))
                write_atomic(dst, qt_text)
            elif m.strategy == "mimeapps_merge":
                live_mime = dst.read_text(encoding="utf-8") if dst.is_file() else None
                write_atomic(dst, merge_mimeapps_deploy(src.read_text(encoding="utf-8"), live_mime))
            else:
                copy_atomic(src, dst)
        if m.executable and dst.exists() and not dst.is_symlink():
            if action in ("create", "update", "chmod") or (dst.stat().st_mode & 0o111) == 0:
                dst.chmod(dst.stat().st_mode | 0o111)

    if backup_dir is not None and manifest is not None:
        entries = manifest.get("entries")
        if isinstance(entries, dict):
            for home_rel, entry in entries.items():
                if isinstance(entry, dict) and entry.get("state") == "absent":
                    dst = _target_path(home_rel)
                    if dst.is_file() and not dst.is_symlink():
                        entry["deployed_sha256"] = _sha256(dst)
        write_atomic(backup_dir / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        _prune_snapshots(keep=4, protect={backup_dir})

    clean_noctalia_state()

    power_idle_bin = HOME / ".local/bin/power-idle"
    if power_idle_bin.is_file():
        res = subprocess.run([str(power_idle_bin), "--no-reload"], check=False)
        if res.returncode != 0:
            warnings.append("power-idle failed")

    if fontconfig_changed and shutil.which("fc-cache"):
        res = subprocess.run(["fc-cache"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if res.returncode != 0:
            warnings.append("fc-cache failed")

    if shutil.which("gsettings") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        for key, val in GSETTINGS:
            res = subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.interface", key, val],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if res.returncode != 0:
                warnings.append(f"gsettings failed ({key})")

    if shutil.which("systemctl"):
        res = subprocess.run(
            ["systemctl", "--user", "enable", "arch-update.timer"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if res.returncode != 0:
            warnings.append("arch-update.timer enable failed")

    if shutil.which("busctl"):
        res = subprocess.run(
            ["busctl", "--user", "call", "org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1", "ReloadAddonConfig", "s", "classicui"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout).strip()
            if "ServiceUnknown" not in err and "NameHasNoOwner" not in err:
                warnings.append("fcitx5 reload failed")

    print("==> Validating and reloading live desktop...")
    if not _validate_and_reload():
        backup_note = f" Backup available at: {backup_dir}" if backup_dir is not None else ""
        print(f"\n✗ INSTALLATION COMPLETED WITH ERRORS.{backup_note}", file=sys.stderr)
        return 1

    # Refresh deployed hashes after templates-apply so generated theme updates are tracked accurately.
    if backup_dir is not None and manifest is not None:
        entries = manifest.get("entries")
        if isinstance(entries, dict):
            for home_rel, entry in entries.items():
                if isinstance(entry, dict) and entry.get("state") == "absent":
                    dst = _target_path(home_rel)
                    if dst.is_file() and not dst.is_symlink():
                        entry["deployed_sha256"] = _sha256(dst)
            write_atomic(backup_dir / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    if warnings:
        print(
            f"\n⚠ INSTALLATION COMPLETED WITH WARNINGS ({'; '.join(warnings)})",
            file=sys.stderr,
        )
    else:
        print("\n✓ INSTALLATION COMPLETED SUCCESSFULLY!")
    print(f'Optional system provisioning (review flags before running): sudo bash "{ROOT}/scripts/cachyos-system-setup.sh" --help')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Umbriel + Noctalia CachyOS dotfiles manager")
    parser.add_argument("--no-pkg", "--no-packages", action="store_true", help="Skip package verification/installation")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-p", "--plan", action="store_true", help="Show a read-only deployment plan without making changes")
    group.add_argument("--doctor", action="store_true", help="Run a read-only health check of desktop, configs, and session")
    group.add_argument("-s", "--save", action="store_true", help="Save active $HOME configs back into dotfiles")
    group.add_argument("-d", "--diff", action="store_true", help="Show normalized diff between $HOME and dotfiles")
    group.add_argument(
        "--restore",
        nargs="?",
        const="latest",
        default=None,
        metavar="SNAPSHOT",
        help="Restore managed files from a backup snapshot (default: latest; use 'list' to list)",
    )
    args = parser.parse_args()

    if args.no_pkg and (args.save or args.diff or args.doctor or args.restore is not None):
        parser.error("--no-pkg only applies to deploy and --plan modes")
    if args.restore is not None:
        return run_restore(args.restore)
    if args.doctor:
        return run_doctor()
    if args.plan:
        return run_plan(skip_pkg=args.no_pkg)
    if args.save:
        return run_save()
    if args.diff:
        return run_diff()
    return run_deploy(skip_pkg=args.no_pkg)


if __name__ == "__main__":
    raise SystemExit(main())
