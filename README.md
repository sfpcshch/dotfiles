# CachyOS Linux Dotfiles

A Wayland desktop configuration featuring **Labwc**, **Noctalia Shell**

---

## 🚀 Quick Start

Run this one-liner in your terminal to clone and install:

```bash
git clone https://github.com/sfpcshch/dotfiles.git ~/dotfiles && cd ~/dotfiles && ./install.sh
```

### Installation Options

* **Deploy configurations only (skip package manager checks):**
  ```bash
  ./install.sh --no-pkg
  ```

* **Save running system configs back into the repository:**
  ```bash
  ./install.sh --save
  ```

* **Apply root-level CachyOS system hardening (Noctalia Greeter, `systemd-oomd`, `cachyos-recovery`, Thorium policy sync, MangoWM cleanup):**
  ```bash
  sudo bash scripts/cachyos-system-setup.sh
  ```

---

## ⌨️ Keybindings

### 1. Window Management & Multitasking

| Shortcut | Action |
| :--- | :--- |
| `Win` / `Win + Space` | Toggle Start Menu & App Launcher |
| `Win + Tab` / `Alt + Tab` | Switch windows with thumbnail preview |
| `Shift + Alt + Tab` | Switch to previous window |
| `Win + Q` / `Alt + F4` | Close active window |
| `Win + F` | Toggle true fullscreen |
| `Win + P` | Pin active window (Toggle Always On Top) |
| `Win + D` | Minimize all windows / Show Desktop |
| `Win + Arrows` | Snap window to half or 4 corners (native Labwc) |
| `Win + Shift + Left / Right` | Move active window to other display / monitor |

### 2. Applications & Tools

| Shortcut | Action |
| :--- | :--- |
| `Win + B` | Launch Web Browser (Thorium) |
| `Win + E` | Open File Manager (Dolphin) |
| `Win + Enter` / `Win + T` / `Ctrl + Alt + T` | Open Terminal (Alacritty) |
| `Win + .` (Period) | Emoji Picker |
| `Ctrl + Shift + Esc` | Open Process Manager (btop) |
| `Win + Shift + S` / `Print` | Interactive region screenshot (Snipping Tool) |
| `Shift + Print` | Fullscreen screenshot |

### 3. System & Shell (Noctalia)

| Shortcut | Action |
| :--- | :--- |
| `Win + S` | Quick Audio & Sound Output switcher |
| `Win + R` | Reload Compositor & Desktop Shell live |
| `Win + C` | Toggle Caffeine (Keep screen awake) |
| `Win + I` | Toggle System Settings & Theme configuration |
| `Win + A` | Quick Settings & Control Center (Wi-Fi, Bluetooth) |
| `Win + N` | Notification Center |
| `Win + Shift + N` | Wi-Fi Captive Portal Login |
| `Win + V` | Clipboard History Manager |
| `Win + L` | Lock screen |
| `Win + X` | Power & Session Menu (Shutdown, Reboot, Logout) |
| `Win + W` / `Win + Shift + W` | Next / Previous Wallpaper (Wallhaven automated cycling) |
| `Win + Ctrl + W` | Open current wallpaper source on Wallhaven |

### 4. Function & Media Keys

| Key | Action |
| :--- | :--- |
| `Fn + Brightness Up/Down` | Adjust screen brightness with Noctalia OSD |
| `Fn + Volume Up/Down/Mute` | Adjust speaker volume with Noctalia OSD |
| `Fn + Mic Mute` | Toggle microphone mute |
| `Fn + Play / Next / Prev` | Control active media playback |

---

## 🛠️ Management & Handy Commands

```bash
# Reload Labwc compositor configuration live:
labwc --reconfigure

# Toggle Dark / Light theme mode:
noctalia msg theme-mode-toggle

# Cycle to the next wallpaper:
wallpaper-cycle.sh next

# Open settings:
noctalia msg settings-toggle
```

