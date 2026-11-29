#!/usr/bin/env bash
# Regenerates macOS-inspired sharp-square SVG titlebar buttons for labwc
# using the active Noctalia colors written into ~/.config/labwc/themerc-override.
set -euo pipefail

OVERRIDES="${XDG_CONFIG_HOME:-$HOME/.config}/labwc/themerc-override"
THEME_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/themes/noctalia/openbox-3"

mkdir -p "$THEME_DIR"

python3 - "$OVERRIDES" "$THEME_DIR" <<'PY'
import re
import sys
from pathlib import Path

overrides_path = Path(sys.argv[1])
theme_dir = Path(sys.argv[2])

defaults = {
    "iconify_bg": "#c1c6dd",
    "max_bg": "#e2bbdc",
    "close_bg": "#ffb4ab",
    "inactive_bg": "#45464f",
    "iconify_fg": "#2a3042",
    "max_fg": "#422741",
    "close_fg": "#690005",
}

def extract(pattern: str, text: str, fallback: str) -> str:
    m = re.search(pattern, text, re.MULTILINE)
    if not m:
        return fallback
    val = m.group(1).strip()
    return val[:7] if re.fullmatch(r"#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", val) else fallback

text = overrides_path.read_text() if overrides_path.is_file() else ""

iconify_bg = extract(r"^window\.active\.button\.iconify\.unpressed\.image\.color:\s*(\S+)", text, defaults["iconify_bg"])
max_bg = extract(r"^window\.active\.button\.max\.unpressed\.image\.color:\s*(\S+)", text, defaults["max_bg"])
close_bg = extract(r"^window\.active\.button\.close\.unpressed\.image\.color:\s*(\S+)", text, defaults["close_bg"])
inactive_bg = extract(r"^window\.inactive\.button\.unpressed\.image\.color:\s*(\S+)", text, defaults["inactive_bg"])
iconify_fg = extract(r"^#\s*@btn\.iconify\.fg=(\S+)", text, defaults["iconify_fg"])
max_fg = extract(r"^#\s*@btn\.max\.fg=(\S+)", text, defaults["max_fg"])
close_fg = extract(r"^#\s*@btn\.close\.fg=(\S+)", text, defaults["close_fg"])

def svg_wrap(body: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="20" viewBox="0 0 24 20">\n'
        f"  {body}\n"
        "</svg>\n"
    )

def rect_base(color: str) -> str:
    return f'<rect x="6" y="4" width="12" height="12" fill="{color}" shape-rendering="crispEdges"/>'

hover_glyphs = {
    "iconify": lambda fg: f'<rect x="9" y="9" width="6" height="2" fill="{fg}" shape-rendering="crispEdges"/>',
    "max": lambda fg: (
        f'<g fill="{fg}" shape-rendering="crispEdges">'
        # Symmetric 4x4 outward corner triangles inside x=8..15, y=6..13 (exact 2px border on all 4 sides)
        f'<rect x="12" y="6" width="4" height="1"/><rect x="13" y="7" width="3" height="1"/>'
        f'<rect x="14" y="8" width="2" height="1"/><rect x="15" y="9" width="1" height="1"/>'
        f'<rect x="8" y="10" width="1" height="1"/><rect x="8" y="11" width="2" height="1"/>'
        f'<rect x="8" y="12" width="3" height="1"/><rect x="8" y="13" width="4" height="1"/>'
        f"</g>"
    ),
    "max_toggled": lambda fg: (
        f'<g fill="{fg}" shape-rendering="crispEdges">'
        # Symmetric 4x4 inward corner triangles inside x=8..15, y=6..13 (exact 2px border on all 4 sides)
        f'<rect x="12" y="6" width="1" height="1"/><rect x="12" y="7" width="2" height="1"/>'
        f'<rect x="12" y="8" width="3" height="1"/><rect x="12" y="9" width="4" height="1"/>'
        f'<rect x="8" y="10" width="4" height="1"/><rect x="9" y="11" width="3" height="1"/>'
        f'<rect x="10" y="12" width="2" height="1"/><rect x="11" y="13" width="1" height="1"/>'
        f"</g>"
    ),
    "close": lambda fg: (
        f'<path d="M9.25 7.25 L14.75 12.75 M14.75 7.25 L9.25 12.75" '
        f'stroke="{fg}" stroke-width="1.35" stroke-linecap="butt"/>'
    ),
}

buttons = {
    "iconify": (iconify_bg, iconify_fg),
    "max": (max_bg, max_fg),
    "max_toggled": (max_bg, max_fg),
    "close": (close_bg, close_fg),
}

for btn, (bg, fg) in buttons.items():
    (theme_dir / f"{btn}-active.svg").write_text(svg_wrap(rect_base(bg)))
    (theme_dir / f"{btn}-inactive.svg").write_text(svg_wrap(rect_base(inactive_bg)))
    hover_body = f"{rect_base(bg)}\n  {hover_glyphs[btn](fg)}"
    (theme_dir / f"{btn}_hover-active.svg").write_text(svg_wrap(hover_body))
    (theme_dir / f"{btn}_hover-inactive.svg").write_text(svg_wrap(hover_body))
PY
