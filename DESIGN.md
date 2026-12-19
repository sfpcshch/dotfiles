# Design Decisions

Settled choices for this desktop so future edits and reviews do not re-litigate them.

## 1. Visual Language
- **Sharp-square `0px` shell & window geometry:** `corner_radius = 0`, `gap = 0`, `border_width = 1`, Noctalia/Luciole `corner_radius_scale = 0.0`, `btop` `rounded_corners = false`. Native GTK/Qt/Electron internals are left untouched (no fragile CSS hacks).
- **Unified frosted glass:** `bar.default`, `notification`, and `osd` use `background_opacity = 0.50` with compositor blur; Ghostty uses `0.70` with blur; shell panels use `transparency_mode = "glass"`.
- **Dynamic Monet palette on boot:** `wallpaper.sh boot` advances to the next wallpaper from the local pool/cache (never blocking boot synchronously if offline) and refreshes Noctalia's `m3-tonal-spot` palette. Wallhaven defaults to `categories = 100` and `purity = "111" if api_key else "110"` (overridable via `WALLHAVEN_PURITY`).

## 2. Bar Geometry & Widgets
- **`thickness = 24`, `padding = 4`:** At `scale = 1.25`, `24 × 1.25 = 30.0` exact physical pixels (no subpixel seam glitch). Launcher (`1.3`) and taskbar (`1.35`) icon scales stay readable on the slim bar.
- **Workspaces widget:** `start = [ "Spacer", "workspaces" ]` with `style = "regular"`, `hide_when_empty = false`, `show_labels = false`, `capsule_radius = 0`, `pill_scale = 0.35`, `active_pill_size = 2.4`, `inactive_pill_size = 0.7`, and Monet-neutral colors (`focused_color = "secondary"`, `occupied_color = "on_surface_variant"`, `empty_color = "outline_variant"`). Event-driven, zero polling overhead.
- **Intentional pins:** `cachyos-pi` is kept pinned on the taskbar because it is used regularly; `notification.max_visible = 5` and `history_retention_hours = 72` remain as configured.
- **CSD titlebar rule:** Only true CSD apps (`AyuGram`, `Thorium`, `Chromium`, `Chrome`, `antigravity-app`) disable Umbriel's SSD titlebar. Never add `equibop` — it runs with `frameless: false` and relies on Umbriel's SSD controls.

## 3. Window Management & Keybinds
- **Stacking-first hybrid:** Stacking is the default layout; `Win + \` toggles `scrolling` on demand.
- **Windows-style arrow bindings:** `Win + Left/Right` snap left/right, `Win + Up` maximize, `Win + Down` minimize; directional focus lives on `Win + Alt + Arrows`, and `Win + Alt + BackSpace` clears the snap region.
- **Close vs force-kill:** `Mod+Q` / `Alt+F4` close normally; `Mod+Shift+Q` force-kills (`Shift` is an intentional safeguard).

## 4. Terminal & Shell
- **Ghostty:** `window-padding-x = 6`, `window-padding-y = 4`, `window-padding-balance = true`, `background-opacity = 0.70`, `copy-on-select = clipboard` (frequent copy/paste workflow), `confirm-close-surface = false`.
- **Fish:** Interactive-only aliases (`cat="bat --style=plain"`, `top="btop"`, `htop="btop"`, `bcat="bat"`). Scripts are unaffected.

## 5. Typography
- **UI & generic monospace:** `Adwaita Sans` (`sans-serif`/`system-ui`) and `Adwaita Mono` (`monospace` in fontconfig, `qt6ct` `fixed`, GSettings `monospace-font-name`).
- **Terminal:** `MesloLGS Nerd Font` `12pt` strictly for Ghostty (Nerd Font glyphs for Starship/CLI).

## 6. Privacy & Power Policy
- **No lockscreen DND:** Notifications remain visible on the lockscreen by preference (`lockscreen.dnd` stays default `false`).
- **AC vs Battery idle (`power-idle.sh`):** AC locks at `15m` (`900s`/`905s`) and suspends at `90m` (`5400s`; use `Win + C` Caffeine for longer unattended tasks); Battery locks at `5m` (`300s`/`305s`) and suspends at `15m` (`900s`). Power profile switches `AC → balanced` and `Battery → power-saver` on startup and charger change.

## 7. Architecture & Portability
- **Single-file stdlib manager (`scripts/dot.py`):** No `chezmoi` or multi-module split. Snapshots live in `~/.local/state/dotfiles/backups` with `./install.sh --restore` (`latest`, `list`, or snapshot name).
- **Per-machine display outputs:** Tracked `config/umbriel/config.toml` includes optional `local.toml`; machine-specific monitor scales (e.g. `[output.eDP-1] scale = 1.25`) live in untracked `~/.config/umbriel/local.toml`.
- **`fastfetch` width slices:** `{name~4,18}` (CPU) and `{name~8,19}` (GPU) are kept intentionally — removing them pushes lines past 80 columns on default Ghostty windows and breaks alignment with the 21-character section frame.
- **No outdated Wayland utilities:** `wlr-randr` is intentionally excluded.
