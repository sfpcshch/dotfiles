#!/usr/bin/env bash
# Syncs Monet palette colors from Noctalia (~/.cache/noctalia/papirus-noctalia.env)
# to ~/.local/share/icons/Papirus-Noctalia (inherits Papirus-Dark, tints folder SVGs).

set -euo pipefail

ENV_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/noctalia/papirus-noctalia.env"
[ -f "$ENV_FILE" ] || exit 0

ICON_SRC="/usr/share/icons/Papirus-Dark/48x48/places"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/Papirus-Noctalia"
PLACES_DIR="$ICON_DIR/scalable/places"

[ -d "$ICON_SRC" ] || exit 0

export ENV_FILE ICON_SRC ICON_DIR PLACES_DIR

python3 - <<'PY'
import os
import re
import sys
from pathlib import Path

env_file = Path(os.environ["ENV_FILE"])
icon_src = Path(os.environ["ICON_SRC"])
icon_dir = Path(os.environ["ICON_DIR"])
places_dir = Path(os.environ["PLACES_DIR"])

env_vals = {}
for line in env_file.read_text(encoding="utf-8").splitlines():
    m = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:"([^"]*)"|\x27([^\x27]*)\x27|(\S+))\s*$', line)
    if m:
        env_vals[m.group(1)] = next(g for g in m.groups()[1:] if g is not None)

for key in ("PRIMARY", "BACK", "GLYPH"):
    val = env_vals.get(key, "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", val):
        sys.exit(f"missing or invalid {key} in {env_file}")

primary = env_vals["PRIMARY"][:7].lower()
back = env_vals["BACK"][:7].lower()
glyph = env_vals["GLYPH"][:7].lower()

places_dir.mkdir(parents=True, exist_ok=True)
index_theme = icon_dir / "index.theme"
expected_index = (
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
if not index_theme.exists() or index_theme.read_text() != expected_index:
    index_theme.write_text(expected_index)

skip_variants = (
    "adwaita", "black", "blue", "bluegrey", "breeze", "brown", "carmine",
    "cyan", "darkcyan", "deeporange", "green", "grey", "indigo", "magenta",
    "nordic", "orange", "palebrown", "paleorange", "pink", "red", "teal",
    "violet", "white", "yaru", "yellow", "custom",
)

color_re = re.compile(r"#(?:5294e2|4877b1|1d344f)", re.IGNORECASE)
mapping = {
    "#5294e2": primary,
    "#4877b1": back,
    "#1d344f": glyph,
}

written = set()
for entry in sorted(icon_src.iterdir()):
    name = entry.name
    if not name.endswith(".svg"):
        continue
    if any(f"-{c}-" in name or name.endswith(f"-{c}.svg") for c in skip_variants):
        continue
    try:
        text = entry.read_text(encoding="utf-8")
    except OSError:
        continue
    if "#5294e2" not in text.lower() and "#4877b1" not in text.lower():
        continue
    tinted = color_re.sub(lambda m: mapping[m.group(0).lower()], text)
    out = places_dir / name
    if not out.exists() or out.read_text(encoding="utf-8") != tinted:
        out.write_text(tinted, encoding="utf-8")
    written.add(name)

for stale in places_dir.glob("*.svg"):
    if stale.name not in written:
        stale.unlink(missing_ok=True)
PY

if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d "$ICON_DIR" ]; then
    gtk-update-icon-cache -f -q "$ICON_DIR" 2>/dev/null || true
fi
