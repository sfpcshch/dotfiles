# Repository Guidelines & Technical Invariants

This repository is the single source of truth for a personal CachyOS Wayland desktop (**Umbriel** + **Noctalia Shell** + **Luciole**). It deploys **one way** from repo to `$HOME` via `./install.sh` (`scripts/dot.py`).

These rules lock **technical invariants and rolling-update durability only** — aesthetic and UX choices remain open to iteration.

## Ownership & Untracked Files
- Managed configs deploy through `MANAGED_FILES` in `scripts/dot.py` (`./install.sh`, `--diff`, `--save`, `--restore`).
- Keep machine-local overrides untracked:
  - `~/.config/umbriel/local.toml` (monitor outputs/scale, e.g. `[output.eDP-1]`)
  - `~/.config/environment.d/20-local.conf` (GPU/hardware env vars, e.g. `GSK_RENDERER=gl`)
- Noctalia templates generate dynamic palette files (`umbriel/noctalia.toml`, `ghostty`, `gtk`, `qt6ct`, etc.); do not commit generated outputs.
- Fcitx5 is configured as a framework only; install/select the Vietnamese IME engine per machine.

## Technical Invariants (Do Not Break)
1. **Umbriel include order:** `[include.optional]` (`local.toml`, `noctalia.toml`) loads *before* `config/umbriel/config.toml`. Keep keys in `local.toml` disjoint from `config.toml` so main defaults do not silently override local settings.
2. **Equibop titlebar:** Never add `equibop` to Umbriel's `title_bar = "off"` rule; it relies on SSD window controls.
3. **Subpixel bar seam:** At display scale `1.25`, keep `bar.default.thickness` in `config/noctalia/config.toml` a multiple of `4px` to avoid `1px` maximized seams.
4. **Noctalia shadow detection:** Keep `theme.mode = "dark"` in `config/noctalia/config.toml` so `dot.py` detects GUI shadow overrides in `~/.local/state/noctalia/settings.toml`.
5. **Hardware & tooling boundaries:**
   - Primary laptop touchpad is physically broken — do not add `[input.touchpad]` or `touchpad.toml`.
   - Keep `GSK_RENDERER=gl` and `[output.*]` out of tracked configs.
   - Never hardcode resolution filters in `bin/wallpaper`.
   - Do not add `wlr-randr`.
6. **Thorium flags durability:** Keep `config/thorium-flags.conf` limited to stable upstream flags (`--ozone-platform-hint=auto`, `--password-store=gnome-libsecret`). Never add volatile internal Chromium GPU flags without verifying the RTX 3050 Ti stays `suspended`.
7. **Anti-bloat:** Keep `scripts/dot.py` to its 4 core modes (deploy, `--diff`, `--save`, `--restore`). Do not add custom Noctalia state `migrations/`, `flock`/log/notify wrappers, or split `config/umbriel/config.toml` into multi-file include chains. Prefer native upstream defaults and validators.
8. **Shell & Git rules:**
   - Default interactive shell is `fish`; provide Fish-valid commands.
   - Never force-move existing git tags (e.g., `v1.0.0`).
   - Always pass `.githooks/pre-commit` (never use `--no-verify`).

## Mandatory Verification Gate
Before finishing any repo edit, run:

```fish
python3 -B -m unittest discover -s tests -v
./install.sh --no-pkg; and ./install.sh --diff
```
