#!/usr/bin/env bash
# Syncs Monet palette colors from Noctalia (~/.cache/noctalia/papirus-noctalia.env)
# to:
#   1) ~/.local/share/icons/Papirus-Noctalia (inherits Papirus-Dark, tints folder SVGs)
#   2) ~/.config/qView/qView.conf (matches canvas background to Monet surface)

set -euo pipefail

ENV_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/noctalia/papirus-noctalia.env"
[ -f "$ENV_FILE" ] || exit 0

# shellcheck disable=SC1090
source "$ENV_FILE"
: "${PRIMARY:?missing PRIMARY}"
: "${BACK:?missing BACK}"
: "${GLYPH:?missing GLYPH}"
: "${SURFACE:?missing SURFACE}"

ICON_SRC="/usr/share/icons/Papirus-Dark/48x48/places"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/Papirus-Noctalia"
PLACES_DIR="$ICON_DIR/scalable/places"
QVIEW_CONF="${XDG_CONFIG_HOME:-$HOME/.config}/qView/qView.conf"

export ICON_SRC ICON_DIR PLACES_DIR QVIEW_CONF PRIMARY BACK GLYPH SURFACE

python3 - <<'PY'
import os
import re
from pathlib import Path

icon_src = Path(os.environ["ICON_SRC"])
icon_dir = Path(os.environ["ICON_DIR"])
places_dir = Path(os.environ["PLACES_DIR"])
qview_conf = Path(os.environ["QVIEW_CONF"])

primary = os.environ["PRIMARY"].lower()
back = os.environ["BACK"].lower()
glyph = os.environ["GLYPH"].lower()
surface = os.environ["SURFACE"].lower()

# 1. Generate Papirus-Noctalia folder SVG overrides
if icon_src.is_dir():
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

# 2. Update qView canvas background safely without touching [General] or [recents]
if qview_conf.is_file():
    lines = qview_conf.read_text(encoding="utf-8").splitlines()
    out_lines = []
    in_options = False
    found_options = False
    set_enabled = False
    set_bgcolor = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_options:
                if not set_enabled:
                    out_lines.append("bgcolorenabled=true")
                    set_enabled = True
                if not set_bgcolor:
                    out_lines.append(f"bgcolor={surface}")
                    set_bgcolor = True
            in_options = stripped.lower() == "[options]"
            if in_options:
                found_options = True
            out_lines.append(line)
            continue

        if in_options:
            if stripped.startswith("bgcolorenabled="):
                out_lines.append("bgcolorenabled=true")
                set_enabled = True
                continue
            if stripped.startswith("bgcolor="):
                out_lines.append(f"bgcolor={surface}")
                set_bgcolor = True
                continue

        out_lines.append(line)

    if in_options:
        if not set_enabled:
            out_lines.append("bgcolorenabled=true")
        if not set_bgcolor:
            out_lines.append(f"bgcolor={surface}")
    elif not found_options:
        if out_lines and out_lines[-1] != "":
            out_lines.append("")
        out_lines.extend(["[options]", "bgcolorenabled=true", f"bgcolor={surface}"])

    new_content = "\n".join(out_lines) + "\n"
    if qview_conf.read_text(encoding="utf-8") != new_content:
        qview_conf.write_text(new_content, encoding="utf-8")
PY

if command -v gtk-update-icon-cache >/dev/null 2>&1 && [ -d "$ICON_DIR" ]; then
    gtk-update-icon-cache -f -q "$ICON_DIR" 2>/dev/null || true
fi
