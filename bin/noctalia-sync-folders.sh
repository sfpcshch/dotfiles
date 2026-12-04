#!/usr/bin/env python3
"""Syncs Monet palette colors from Noctalia to ~/.local/share/icons/Papirus-Noctalia."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKIP_VARIANTS = (
    "adwaita", "black", "blue", "bluegrey", "breeze", "brown", "carmine",
    "cyan", "darkcyan", "deeporange", "green", "grey", "indigo", "magenta",
    "nordic", "orange", "palebrown", "paleorange", "pink", "red", "teal",
    "violet", "white", "yaru", "yellow", "custom",
)
COLOR_RE = re.compile(r"#(?:5294e2|4877b1|1d344f)", re.IGNORECASE)
KV_RE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:"([^"]*)"|\x27([^\x27]*)\x27|(\S+))\s*$')
INDEX_THEME = (
    "[Icon Theme]\n"
    "Name=Papirus-Noctalia\n"
    "Comment=Monet-tinted folder overlays inheriting Papirus-Dark\n"
    "Inherits=Papirus-Dark\n"
    "Directories=scalable/places\n\n"
    "[scalable/places]\n"
    "Size=48\n"
    "MinSize=16\n"
    "MaxSize=256\n"
    "Type=Scalable\n"
    "Context=Places\n"
)


def main() -> int:
    cache_dir = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    data_dir = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    env_file = cache_dir / "noctalia" / "papirus-noctalia.env"
    icon_src = Path("/usr/share/icons/Papirus-Dark/48x48/places")
    icon_dir = data_dir / "icons" / "Papirus-Noctalia"
    places_dir = icon_dir / "scalable" / "places"

    if not env_file.is_file() or not icon_src.is_dir():
        return 0

    env_vals = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        if m := KV_RE.match(line):
            env_vals[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)

    for key in ("PRIMARY", "BACK", "GLYPH"):
        val = env_vals.get(key, "")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", val):
            sys.exit(f"missing or invalid {key} in {env_file}")

    mapping = {
        "#5294e2": env_vals["PRIMARY"][:7].lower(),
        "#4877b1": env_vals["BACK"][:7].lower(),
        "#1d344f": env_vals["GLYPH"][:7].lower(),
    }

    places_dir.mkdir(parents=True, exist_ok=True)
    index_path = icon_dir / "index.theme"
    if not index_path.exists() or index_path.read_text(encoding="utf-8") != INDEX_THEME:
        index_path.write_text(INDEX_THEME, encoding="utf-8")

    written = set()
    for entry in sorted(icon_src.iterdir()):
        name = entry.name
        if not name.endswith(".svg"):
            continue
        if any(f"-{c}-" in name or name.endswith(f"-{c}.svg") for c in SKIP_VARIANTS):
            continue
        try:
            text = entry.read_text(encoding="utf-8")
        except OSError:
            continue
        lower = text.lower()
        if "#5294e2" not in lower and "#4877b1" not in lower:
            continue
        tinted = COLOR_RE.sub(lambda m: mapping[m.group(0).lower()], text)
        out = places_dir / name
        if not out.exists() or out.read_text(encoding="utf-8") != tinted:
            out.write_text(tinted, encoding="utf-8")
        written.add(name)

    for stale in places_dir.glob("*.svg"):
        if stale.name not in written:
            stale.unlink(missing_ok=True)

    if shutil.which("gtk-update-icon-cache"):
        subprocess.run(["gtk-update-icon-cache", "-f", "-q", str(icon_dir)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
