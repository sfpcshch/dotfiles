# CachyOS Linux Dotfiles

A sharp-square (`0px`), minimal CachyOS Wayland desktop configuration powered by **Umbriel**, **Noctalia Shell**, and **Luciole**.

![Desktop Showcase](assets/desktop.webp)

| Split Workflow (`btop` + `Luciole`) | Noctalia App Launcher |
| :---: | :---: |
| ![Split Workflow](assets/workflow.webp) | ![Noctalia Launcher](assets/launcher.webp) |
| **Noctalia Settings (Frosted Glass)** | **Noctalia Control Center** |
| ![Noctalia Settings](assets/settings.webp) | ![Control Center](assets/control-center.webp) |

---

## 🚀 Quick Start

Run this one-liner in your terminal (`fish` / POSIX shell compatible; requires `git` and `python`, plus `paru` for AUR packages on non-CachyOS Arch) to clone and install:

```fish
git clone https://github.com/sfpcshch/dotfiles.git ~/dotfiles && cd ~/dotfiles && ./install.sh
```

### Installation Options

* **Deploy configurations only (skip package manager checks):**
  ```fish
  ./install.sh --no-pkg
  ```

* **Preview normalized differences between `$HOME` and `~/dotfiles` (including script executable bits and Noctalia `settings.toml` shadow overrides; exits `1` on drift):**
  ```fish
  ./install.sh --diff
  ```

* **Save running system configs back into the repository (merges new `mimeapps.list` associations while filtering ephemeral `userapp-*` entries; warns and exits `2` when unmerged Noctalia GUI shadow overrides remain in `settings.toml`):**
  ```fish
  ./install.sh --save
  ```

* **Restore managed files from a backup snapshot in `~/.local/state/dotfiles/backups` (no-op deploys skip snapshots, the oldest valid regular baseline snapshot is preserved alongside the 4 newest, manifest v1 snapshots roll back created/modified/symlinked files and auto-save a `pre-restore_` safety snapshot first; does not undo system packages or `/etc` provisioning):**
  ```fish
  ./install.sh --restore
  ./install.sh --restore list
  ```

* **Optional CachyOS system provisioning (run separately only if wanted; opt-in modules like `--boot-polish`, `--hardware`, `--network` are documented in `--help`):**
  ```fish
  sudo bash scripts/cachyos-system-setup.sh --help
  ```

### Post-Install Notes
1. **Monitor scale (optional):** Put machine-specific outputs in untracked `~/.config/umbriel/local.toml` (e.g. `[output.eDP-1]` with `scale = 1.25`).
2. **Hardware env overrides (optional):** Put GPU/hardware env vars in untracked `~/.config/environment.d/20-local.conf` (e.g. `GSK_RENDERER=gl` on hybrid NVIDIA laptops).
3. **Vietnamese input (engine-agnostic):** This repo configures Fcitx5 as a framework only — install and select your preferred Vietnamese input engine separately.
4. **Personal PWAs:** Browser PWAs (such as Zalo) are machine-local and must be reinstalled separately.

---

## ⌨️ Keybindings (Umbriel)

Press **`Win + /`** anytime to open Umbriel's built-in live searchable full cheatsheet (`umbriel msg cheatsheet-toggle`).

### Quick Cheatsheet — Stacking & Daily Essentials

#### 1. Stacking & Universal Window Management

| Shortcut | Action |
| :--- | :--- |
| `Win` / `Win + Space` | Toggle Noctalia App Launcher |
| `Win + Tab` / `Alt + Tab` / `Alt + Shift + Tab` | Window Spread Overview (all open windows + workspace strip) / Noctalia Window Switcher (forward/reverse) |
| `Win + Left/Right` | Snap window to left / right half |
| `Win + Up` / `Win + Down` | Toggle maximize to screen edges (0px border) / minimize window |
| `Win + Shift + Arrows` | Move window to edge (`left/right/up/down`) |
| `Win + Alt + Arrows` / `Win + Alt + BackSpace` | Focus window in direction (`left/right/up/down`) / clear snap region |
| `Win + Ctrl + Shift + Left/Right` | Move active window to adjacent monitor |
| `Win + M` / `Win + Shift + M` | Maximize to screen edges (0px border) / maximize within layout (column) |
| `Win + F` / `Win + P` | Toggle fullscreen / always-on-top pin |
| `Win + H` / `Win + Shift + H` | Minimize window / restore last minimized window |
| `Win + BackSpace` | Center floating window |
| `Win + D` | Toggle Show Desktop (minimize/restore floating windows) |
| `Win + Q` / `Alt + F4` / `Win + Shift + Q` | Close window / force kill hung client |
| `Win + Shift + Esc` | Toggle shortcut inhibitor (pass keys to VMs/remote desktop) |
| `Win + ~` / `Win + Shift + Space` | Toggle Scratchpad / move window to or from Scratchpad |
| `Win + 1..5` / `Win + Shift + 1..5` | Switch workspace (`1..5`, back-and-forth) / move window |
| `Win + 0` / `Win + Ctrl + Left/Right/Wheel` | Jump to previous workspace / cycle adjacent workspace |
| `Win + \` | Toggle `stacking ↔ scrolling` layout |

#### 2. Applications & Tools

| Shortcut | Action |
| :--- | :--- |
| `Win + B` | Launch Web Browser (Thorium) |
| `Win + E` | Open File Manager (Luciole) |
| `Win + Enter` / `Ctrl + Alt + T` | Open Terminal (Ghostty) |
| `Win + .` (Period) | Emoji Picker |
| `Ctrl + Shift + Esc` | Open Process Manager (btop) |
| `Win + Shift + S` / `Print` | Interactive region screenshot |
| `Alt + Print` | Focused window screenshot |
| `Win + Shift + A` / `Shift + Print` | Screenshot annotation / Fullscreen screenshot |

#### 3. System & Shell (Noctalia)

| Shortcut | Action |
| :--- | :--- |
| `Win + S` | Quick Audio & Sound Output switcher |
| `Win + Shift + R` | Reload Umbriel & Noctalia Shell live |
| `Win + C` | Toggle Caffeine (Keep screen awake) |
| `Win + I` | Toggle System Settings & Theme configuration |
| `Win + Shift + P` | Cycle power profiles (`performance` / `balanced` / `power-saver`) |
| `Win + Shift + C` | Screen color picker (copy hex value) |
| `Win + Alt + N` | Toggle Night Light schedule |
| `Win + A` | Quick Settings & Control Center |
| `Win + N` | Notification Center |
| `Win + V` | Clipboard History Manager |
| `Win + L` | Lock screen |
| `Win + X` | Power & Session Menu (Shutdown, Reboot, Logout) |
| `Win + W` / `Win + Shift + W` | Next / Previous Wallpaper (Wallhaven automated cycling) |
| `Win + Ctrl + W` | Open current wallpaper source on Wallhaven |
| `Win + /` | Toggle live Keybind Cheatsheet (full searchable reference) |

#### 4. Function & Media Keys

| Key | Action |
| :--- | :--- |
| `Fn + Brightness Up/Down` | Adjust screen brightness with Noctalia OSD |
| `Fn + Volume Up/Down/Mute` | Adjust speaker volume with Noctalia OSD |
| `Fn + Mic Mute` | Toggle microphone mute |
| `Fn + Play / Next / Prev` | Control active media playback |

<details>
<summary><strong>Full Reference — Advanced Scrolling, Dwindle & Master Layout Controls</strong></summary>

| Shortcut | Action |
| :--- | :--- |
| `Win + Shift + \` | Toggle `dwindle ↔ master` layout |
| `Win + Wheel` | Focus left/right window |
| `Win + Middle Click` | Pan `scrolling` layout by mouse |
| `Win + T` | Toggle floating / tiled |
| `Win + R` / `Win + -` / `Win + =` | Cycle width presets (`1/3`, `1/2`, `2/3`) / adjust extent (`±5%`) |
| `Win + [` / `Win + ]` | Consume or expel window across columns |
| `Win + G` / `Win + Alt + [` / `Win + Alt + ]` | Toggle tabbed column group / switch tabs |
| `Win + J` | Toggle split direction (`dwindle`) |
| `Win + Shift + BackSpace` | Center column in viewport (`scrolling`) |

</details>

---

## 🛠️ Management & Handy Commands

```fish
# Validate Umbriel configuration:
umbriel config validate

# Toggle the live keybind cheatsheet:
umbriel msg cheatsheet-toggle

# Toggle Dark / Light theme mode:
noctalia msg theme-mode-toggle

# Cycle to the next wallpaper:
wallpaper next

# Open Noctalia settings:
noctalia msg settings-toggle

# Run dotfile unit tests:
python3 -B -m unittest discover -s tests -v

# Enable local pre-commit validation hook (runs config validators + unit tests):
git config core.hooksPath .githooks
```

### Behavior Notes

* **Boot wallpaper & Monet palette:** `wallpaper boot` automatically advances to the next wallpaper on login/boot using the local pool/cache (without blocking boot if offline) and refreshes the Noctalia Monet palette.
* **AC vs Battery power & idle policy:** `power-idle` generates `~/.config/noctalia/zz-power-idle.toml` via Noctalia's `started` (`--startup`) and battery hooks — on **AC** it locks and turns off the screen after 15 minutes (`900s`/`905s`) and suspends at 90 minutes (`5400s`; use `Win + C` Caffeine for longer unattended runs); on **Battery** it locks at 5 minutes (`300s`), turns off the screen at `305s`, and suspends at 15 minutes (`900s`). It also switches UPower power profile (`AC → balanced`, `Battery → power-saver`) on boot (`--startup`) and charger plug/unplug without overriding manual `Win + Shift + P` selections while staying on the same power source.
* **Bluetooth state persistence:** Turning Bluetooth off in Noctalia triggers `rfkill block bluetooth`, letting `systemd-rfkill` remember the disabled state across reboots; enabling it in Noctalia unblocks automatically without `sudo`.
* **Per-machine local overrides (untracked):** `~/.config/umbriel/local.toml` and `~/.config/environment.d/20-local.conf` (see Post-Install Notes above).
* **Native frosted glass:** Noctalia shell panels, bar/OSD (`0.50`), detached tray drawer (`0.60`), notifications (`0.70`), Settings (`settings_window_translucent = true`), Lockscreen (`blurred_desktop = true`), Luciole (`0.78`), and Ghostty (`0.78`) all use native compositor blur with `0px` sharp corners.
* **Shell defaults:** `config/fish/config.fish` sources `/usr/share/cachyos-fish-config/cachyos-config.fish` when present, so distro shell updates still apply cleanly.
* **Technical gotchas (aesthetic/UX settings remain open to experiment):** Keep `equibop` out of Umbriel's `title_bar = "off"` rule (it relies on SSD controls); at `scale = 1.25`, keep bar `thickness` a multiple of `4px` to avoid 1px subpixel seams; `wlr-randr` is intentionally unused; `config/thorium-flags.conf` provides native Wayland + keyring flags for Thorium. See [AGENTS.md](AGENTS.md) for the full list of technical invariants.

### Configuration Ownership

| Area | Owner | Tracked in Git? | Notes |
| :--- | :--- | :--- | :--- |
| Keybinds, layouts, window/layer rules | `config/umbriel/config.toml` | Yes | Per-machine outputs go in `~/.config/umbriel/local.toml` |
| Bar, panels, taskbar, theme source | `config/noctalia/config.toml` | Yes | GUI overrides in `~/.local/state/noctalia/settings.toml` are warned by `--diff` |
| Display scale & GPU env workarounds | `~/.config/umbriel/local.toml`, `20-local.conf` | No | Untracked machine-local overrides |
| Dynamic Monet palette files | Noctalia templates | No | Generated into app configs (`umbriel/noctalia.toml`, `ghostty`, `gtk`, `qt6ct`, etc.) |
| AC/Battery idle policy | `bin/power-idle` | Script only | Generates `~/.config/noctalia/zz-power-idle.toml` |
| Wallpaper & history | `bin/wallpaper` + `~/.cache/auto-wallpapers` | Script only | Current wallpaper is runtime state |
| Fcitx5 IME engine | User-installed engine | No | Repo manages Fcitx5 framework only |
| OS provisioning (`greetd`, BBR, `rtw89`) | `scripts/cachyos-system-setup.sh` | Script only | Opt-in root flags; never auto-run by `install.sh` |
