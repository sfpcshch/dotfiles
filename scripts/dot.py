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
import tempfile
import tomllib
from datetime import date, datetime, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
BACKUP_ROOT = STATE_DIR / "dotfiles" / "backups"

PLAIN_FILES = [
    ("bin/power-idle.sh", ".local/bin/power-idle.sh"),
    ("bin/wallpaper.sh", ".local/bin/wallpaper.sh"),
    ("bin/xdg-terminal-exec", ".local/bin/xdg-terminal-exec"),
    ("config/ghostty/config.ghostty", ".config/ghostty/config.ghostty"),
    ("config/autostart/org.fcitx.Fcitx5.desktop", ".config/autostart/org.fcitx.Fcitx5.desktop"),
    ("config/btop/btop.conf", ".config/btop/btop.conf"),
    ("config/environment.d/10-desktop.conf", ".config/environment.d/10-desktop.conf"),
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
    ("config/xdg-desktop-portal/umbriel-portals.conf", ".config/xdg-desktop-portal/umbriel-portals.conf"),
    ("icons/default/index.theme", ".icons/default/index.theme"),
]

FCITX_STRIPPED = [
    ("config/fcitx5/config", ".config/fcitx5/config"),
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
    return re.sub(rf"^color_scheme_path={re.escape(str(HOME))}/", "color_scheme_path=__HOME__/", live_text, flags=re.M)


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


SAVE_TRANSFORMS = {
    "config/fcitx5/config": lambda live, _: strip_ini_comments(live),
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
        else:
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
            write_atomic(repo, transform(live_text, repo_text))
            shutil.copystat(live, repo, follow_symlinks=True)
        else:
            copy_atomic(live, repo)

    shadows = check_noctalia_shadows()
    if shadows:
        print("WARNING: Noctalia GUI overrides in ~/.local/state/noctalia/settings.toml shadow repo values:")
        for path, repo_val, state_val in shadows:
            print(f"  - {path}: repo={repo_val!r} vs settings.toml={state_val!r}")
        print("Update config/noctalia/config.toml if intended, or run ./install.sh --no-pkg to clear shadow overrides.")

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
    for path, repo_val, state_val in check_noctalia_shadows():
        diffs += 1
        print(f"SHADOW OVERRIDE (~/.local/state/noctalia/settings.toml): {path} repo={repo_val!r} live={state_val!r}")
    if diffs == 0:
        print("✓ Zero drift between dotfiles and active system.")
        return 0
    return 1


NOCTALIA_DYNAMIC_TOP_KEYS = {"wallpaper"}
_BARE_TOML_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _noctalia_state_path() -> Path:
    state_dir = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
    return state_dir / "noctalia" / "settings.toml"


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
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
    idle_override = config_home / "noctalia" / "zz-power-idle.toml"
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
    return find_noctalia_shadow_diffs(repo_cfg, state_cfg)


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

    if "lockscreen_widgets" not in repo_cfg and isinstance(state_cfg.get("lockscreen_widgets"), dict):
        if state_cfg["lockscreen_widgets"].get("enabled") is False:
            del state_cfg["lockscreen_widgets"]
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


def run_restore(target: str) -> int:
    snapshots = (
        sorted([p for p in BACKUP_ROOT.iterdir() if p.is_dir()], reverse=True)
        if BACKUP_ROOT.is_dir()
        else []
    )
    if target == "list":
        if not snapshots:
            print(f"No backup snapshots found in {BACKUP_ROOT}")
            return 0
        print(f"Available backups in {BACKUP_ROOT}:")
        for snap in snapshots:
            print(f"  - {snap.name}")
        return 0

    if not snapshots:
        print(f"ERROR: No backup snapshots found in {BACKUP_ROOT}", file=sys.stderr)
        return 1

    if target == "latest":
        backup_dir = snapshots[0]
    else:
        backup_dir = BACKUP_ROOT / target
        if not backup_dir.is_dir():
            print(f"ERROR: Backup snapshot not found: {backup_dir}", file=sys.stderr)
            return 1

    print(f"==> Restoring configs from: {backup_dir}")
    restored = 0
    for src in sorted(backup_dir.rglob("*")):
        if not src.is_file():
            continue
        rel = src.relative_to(backup_dir)
        copy_atomic(src, HOME / rel)
        restored += 1

    for script in ("power-idle.sh", "wallpaper.sh", "xdg-terminal-exec"):
        p = HOME / ".local/bin" / script
        if p.exists():
            p.chmod(p.stat().st_mode | 0o111)

    print(f"==> Restored {restored} file(s). Validating and reloading live desktop...")
    if not _validate_and_reload():
        print("\n✗ RESTORE COMPLETED WITH ERRORS.", file=sys.stderr)
        return 1

    print("\n✓ RESTORE COMPLETED SUCCESSFULLY!")
    return 0


def run_deploy(skip_pkg: bool) -> int:
    if not skip_pkg:
        install_packages()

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

    state_src = _noctalia_state_path()
    if state_src.is_file():
        state_dst = backup_dir / ".local/state/noctalia/settings.toml"
        state_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(state_src, state_dst)

    print("==> Deploying configuration files...")
    for repo_rel, home_rel in PLAIN_FILES + FCITX_STRIPPED + [
        ("config/fastfetch/config.jsonc", ".config/fastfetch/config.jsonc"),
        ("config/starship.toml", ".config/starship.toml"),
    ]:
        src, dst = ROOT / repo_rel, HOME / home_rel
        if src.is_file():
            copy_atomic(src, dst)

    qt_src, qt_dst = ROOT / "config/qt6ct/qt6ct.conf", HOME / ".config/qt6ct/qt6ct.conf"
    if qt_src.is_file():
        write_atomic(qt_dst, qt_src.read_text(encoding="utf-8").replace("__HOME__", str(HOME)))

    mime_src, mime_dst = ROOT / "config/mimeapps.list", HOME / ".config/mimeapps.list"
    if mime_src.is_file():
        live_mime = mime_dst.read_text(encoding="utf-8") if mime_dst.is_file() else None
        write_atomic(mime_dst, merge_mimeapps_deploy(mime_src.read_text(encoding="utf-8"), live_mime))

    for script in ("power-idle.sh", "wallpaper.sh", "xdg-terminal-exec"):
        p = HOME / ".local/bin" / script
        if p.exists():
            p.chmod(p.stat().st_mode | 0o111)

    clean_noctalia_state()

    power_idle_bin = HOME / ".local/bin/power-idle.sh"
    if power_idle_bin.is_file():
        subprocess.run([str(power_idle_bin), "--no-reload"], check=False)

    if shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", str(HOME / ".local/share/applications")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if shutil.which("fc-cache"):
        subprocess.run(["fc-cache"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if shutil.which("gsettings") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        for key, val in GSETTINGS:
            subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", key, val], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "enable", "arch-update.timer"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    if shutil.which("busctl"):
        subprocess.run(
            ["busctl", "--user", "call", "org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1", "ReloadAddonConfig", "s", "classicui"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    print("==> Validating and reloading live desktop...")
    if not _validate_and_reload():
        print(f"\n✗ INSTALLATION COMPLETED WITH ERRORS. Backup available at: {backup_dir}", file=sys.stderr)
        return 1

    print("\n✓ INSTALLATION COMPLETED SUCCESSFULLY!")
    print(f"Next step (requires sudo): sudo bash \"{ROOT}/scripts/cachyos-system-setup.sh\"")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Umbriel + Noctalia CachyOS dotfiles manager")
    parser.add_argument("--no-pkg", "--no-packages", action="store_true", help="Skip package verification/installation")
    parser.add_argument("-s", "--save", action="store_true", help="Save active $HOME configs back into dotfiles")
    parser.add_argument("-d", "--diff", action="store_true", help="Show normalized diff between $HOME and dotfiles")
    parser.add_argument(
        "--restore",
        nargs="?",
        const="latest",
        default=None,
        metavar="SNAPSHOT",
        help="Restore configs from a backup snapshot (default: latest; use 'list' to list)",
    )
    args = parser.parse_args()

    if args.restore is not None:
        return run_restore(args.restore)
    if args.save:
        return run_save()
    if args.diff:
        return run_diff()
    return run_deploy(skip_pkg=args.no_pkg)


if __name__ == "__main__":
    raise SystemExit(main())
