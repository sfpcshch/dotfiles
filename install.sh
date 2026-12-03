#!/usr/bin/env bash
# ==============================================================================
# Dotfiles Installer & Bidirectional Sync
# Umbriel + Noctalia Shell + Minimal CachyOS Wayland Desktop
# ==============================================================================

set -euo pipefail

DOTFILES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
BACKUP_DIR="$CACHE_DIR/dotfiles-backup/$(date +%Y%m%d_%H%M%S)"

GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Single-source-of-truth manifest: "repo_relative_path:home_relative_path"
PLAIN_FILES=(
    "bin/noctalia-sync-folders.sh:.local/bin/noctalia-sync-folders.sh"
    "bin/wallpaper.sh:.local/bin/wallpaper.sh"
    "bin/xdg-terminal-exec:.local/bin/xdg-terminal-exec"
    "config/alacritty/alacritty.toml:.config/alacritty/alacritty.toml"
    "config/autostart/org.fcitx.Fcitx5.desktop:.config/autostart/org.fcitx.Fcitx5.desktop"
    "config/btop/btop.conf:.config/btop/btop.conf"
    "config/environment.d/10-desktop.conf:.config/environment.d/10-desktop.conf"
    "config/fcitx5/profile:.config/fcitx5/profile"
    "config/fcitx5/conf/classicui.conf:.config/fcitx5/conf/classicui.conf"
    "config/fish/config.fish:.config/fish/config.fish"
    "config/fontconfig/conf.d/10-ui-fonts.conf:.config/fontconfig/conf.d/10-ui-fonts.conf"
    "config/gtk-3.0/gtk.css:.config/gtk-3.0/gtk.css"
    "config/gtk-3.0/settings.ini:.config/gtk-3.0/settings.ini"
    "config/gtk-4.0/gtk.css:.config/gtk-4.0/gtk.css"
    "config/gtk-4.0/settings.ini:.config/gtk-4.0/settings.ini"
    "config/luciole/config.toml:.config/luciole/config.toml"
    "config/micro/settings.json:.config/micro/settings.json"
    "config/noctalia/config.toml:.config/noctalia/config.toml"
    "config/noctalia/templates/papirus-noctalia.env:.config/noctalia/templates/papirus-noctalia.env"
    "config/noctalia/templates/umbriel-noctalia.toml:.config/noctalia/templates/umbriel-noctalia.toml"
    "config/paru/paru.conf:.config/paru/paru.conf"
    "config/superfile/config.toml:.config/superfile/config.toml"
    "config/umbriel/config.toml:.config/umbriel/config.toml"
    "config/xdg-desktop-portal/portals.conf:.config/xdg-desktop-portal/portals.conf"
    "config/xdg-desktop-portal/umbriel-portals.conf:.config/xdg-desktop-portal/umbriel-portals.conf"
    "icons/default/index.theme:.icons/default/index.theme"
    "profile:.profile"
)

FCITX_STRIPPED_FILES=(
    "config/fcitx5/config:.config/fcitx5/config"
    "config/fcitx5/conf/lotus.conf:.config/fcitx5/conf/lotus.conf"
)

SPECIAL_FILES=(
    "config/fastfetch/config.jsonc:.config/fastfetch/config.jsonc"
    "config/starship.toml:.config/starship.toml"
    "config/qt6ct/qt6ct.conf:.config/qt6ct/qt6ct.conf"
    "config/mimeapps.list:.config/mimeapps.list"
)

print_banner() {
    echo -e "${BLUE}====================================================${NC}"
    echo -e "${GREEN}  CachyOS / Arch Linux Desktop Setup & Dotfiles     ${NC}"
    echo -e "${BLUE}  Umbriel + Noctalia + Starship + Windows-style Keys${NC}"
    echo -e "${BLUE}====================================================${NC}"
    echo ""
}

print_help() {
    print_banner
    echo -e "Usage:"
    echo -e "  ${GREEN}./install.sh${NC}              Deploy dotfiles configuration to the system"
    echo -e "  ${GREEN}./install.sh --no-pkg${NC}     Deploy configuration, skip package verification"
    echo -e "  ${GREEN}./install.sh --save${NC}       Save active configs from \$HOME into dotfiles repo"
    echo -e "  ${GREEN}./install.sh --help${NC}       Show this help message"
    echo ""
}

sync_fastfetch() {
    local mode="$1" src="$2" dst="$3"
    if [ "$mode" = "deploy" ] || [ ! -f "$dst" ] || ! command -v python3 >/dev/null 2>&1; then
        cp -a "$src" "$dst"
        return 0
    fi
    python3 - "$src" "$dst" <<'PY'
import json, sys
from pathlib import Path

live_data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
repo_path = Path(sys.argv[2])
repo_data = json.loads(repo_path.read_text(encoding="utf-8"))

if "color" in repo_data.get("logo", {}) and isinstance(live_data.get("logo"), dict):
    live_data["logo"]["color"] = repo_data["logo"]["color"]
if "color" in repo_data.get("display", {}) and isinstance(live_data.get("display"), dict):
    live_data["display"]["color"] = repo_data["display"]["color"]
if "color" in repo_data.get("display", {}).get("percent", {}) and isinstance(live_data.get("display", {}).get("percent"), dict):
    live_data["display"]["percent"]["color"] = repo_data["display"]["percent"]["color"]

repo_path.write_text(json.dumps(live_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PY
}

sync_starship() {
    local mode="$1" src="$2" dst="$3"
    if [ "$mode" = "deploy" ] || [ ! -f "$dst" ] || ! command -v python3 >/dev/null 2>&1; then
        cp -a "$src" "$dst"
        return 0
    fi
    python3 - "$src" "$dst" <<'PY'
import re, sys
from pathlib import Path

live_text = Path(sys.argv[1]).read_text(encoding="utf-8")
repo_path = Path(sys.argv[2])
repo_text = repo_path.read_text(encoding="utf-8")

pat = re.compile(r"# >>> NOCTALIA STARSHIP PALETTE >>>.*?# <<< NOCTALIA STARSHIP PALETTE <<<", re.DOTALL)
m_repo, m_live = pat.search(repo_text), pat.search(live_text)
if m_repo and m_live:
    repo_path.write_text(pat.sub(lambda _: m_repo.group(0), live_text, count=1), encoding="utf-8")
else:
    repo_path.write_text(live_text, encoding="utf-8")
PY
}

sync_qt6ct() {
    local mode="$1" src="$2" dst="$3"
    cp -a "$src" "$dst"
    if [ "$mode" = "deploy" ]; then
        sed -i "s|__HOME__|${HOME}|g" "$dst"
    else
        sed -i "s|^color_scheme_path=${HOME}/|color_scheme_path=__HOME__/|" "$dst"
    fi
}

sync_mimeapps() {
    local mode="$1" repo="$2" live="$3"
    if [ "$mode" = "deploy" ] && { [ ! -f "$live" ] || ! command -v python3 >/dev/null 2>&1; }; then
        cp -a "$repo" "$live"
        return 0
    fi
    if [ "$mode" = "save" ] && { [ ! -f "$repo" ] || ! command -v python3 >/dev/null 2>&1; }; then
        cp -a "$live" "$repo"
        return 0
    fi
    python3 - "$mode" "$repo" "$live" <<'PY'
import sys
from pathlib import Path

mode, repo_path, live_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])

def parse_ini(text: str):
    data, sec = {}, None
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

repo_text = repo_path.read_text(encoding="utf-8")
live_text = live_path.read_text(encoding="utf-8")

if mode == "save":
    live_data = parse_ini(live_text)
    out, sec = [], None
    for line in repo_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip()
            out.append(line)
        elif "=" in line and not s.startswith(("#", ";")) and sec is not None:
            k = line.split("=", 1)[0].strip()
            out.append(f"{k}={live_data[sec][k]}" if k in live_data.get(sec, {}) else line)
        else:
            out.append(line)
    repo_path.write_text("\n".join(out) + "\n", encoding="utf-8")
else:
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
    live_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}

sync_stripped_ini() {
    local mode="$1" src="$2" dst="$3"
    if [ "$mode" = "deploy" ]; then
        cp -a "$src" "$dst"
    elif command -v python3 >/dev/null 2>&1; then
        python3 - "$src" "$dst" <<'PY'
import sys
from pathlib import Path

lines = []
prev_blank = True
for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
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
Path(sys.argv[2]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
    else
        cp -a "$src" "$dst"
    fi
}

install_packages() {
    local dist_id="unknown" dist_like="unknown"
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        dist_id="$ID"
        dist_like="${ID_LIKE:-$ID}"
    fi
    echo -e "${BLUE}==>${NC} Detected operating system: ${GREEN}${NAME:-$dist_id}${NC}"

    if [[ "$dist_id" != "cachyos" && "$dist_id" != "arch" && ! "$dist_like" =~ "arch" ]]; then
        echo -e "${YELLOW}==> Non-Arch system ($dist_id). Refer to $DOTFILES_DIR/packages/cachyos-packages.txt.${NC}"
        return 0
    fi

    echo -e "${BLUE}==>${NC} Verifying package dependencies..."
    local pkgs=() missing=()
    while IFS= read -r pkg || [ -n "$pkg" ]; do
        [[ "$pkg" =~ ^#.* || -z "$pkg" ]] && continue
        pkgs+=("$pkg")
    done < "$DOTFILES_DIR/packages/cachyos-packages.txt"

    if [ ${#pkgs[@]} -gt 0 ]; then
        mapfile -t missing < <(pacman -T "${pkgs[@]}" 2>/dev/null || true)
    fi

    if [ ${#missing[@]} -eq 0 ]; then
        echo -e "${GREEN}✓ All required software packages are installed!${NC}"
        return 0
    fi

    echo -e "${YELLOW}Packages to install:${NC} ${missing[*]}"
    if command -v paru >/dev/null 2>&1; then
        paru -S --needed --noconfirm "${missing[@]}"
    elif command -v yay >/dev/null 2>&1; then
        yay -S --needed --noconfirm "${missing[@]}"
    else
        local repo_missing=() aur_missing=()
        for p in "${missing[@]}"; do
            if pacman -Si "$p" >/dev/null 2>&1; then
                repo_missing+=("$p")
            else
                aur_missing+=("$p")
            fi
        done
        [ ${#repo_missing[@]} -gt 0 ] && sudo pacman -S --needed --noconfirm "${repo_missing[@]}"
        [ ${#aur_missing[@]} -gt 0 ] && echo -e "${YELLOW}Note:${NC} Install AUR packages manually: ${aur_missing[*]}"
    fi
}

INSTALL_PACKAGES=true
SAVE_MODE=false

for arg in "$@"; do
    case "$arg" in
        --no-pkg|--no-packages) INSTALL_PACKAGES=false ;;
        --save|-s)              SAVE_MODE=true ;;
        --help|-h)              print_help; exit 0 ;;
        *)
            echo -e "${RED}Invalid option:${NC} $arg"
            print_help
            exit 1
            ;;
    esac
done

print_banner

if [ "$SAVE_MODE" = true ]; then
    echo -e "${BLUE}==>${NC} Saving active configurations into dotfiles repository..."
    for entry in "${PLAIN_FILES[@]}"; do
        repo_rel="${entry%%:*}" home_rel="${entry#*:}"
        if [ -f "$HOME/$home_rel" ]; then
            mkdir -p "$(dirname "$DOTFILES_DIR/$repo_rel")"
            cp -a "$HOME/$home_rel" "$DOTFILES_DIR/$repo_rel"
        fi
    done
    for entry in "${FCITX_STRIPPED_FILES[@]}"; do
        repo_rel="${entry%%:*}" home_rel="${entry#*:}"
        if [ -f "$HOME/$home_rel" ]; then
            mkdir -p "$(dirname "$DOTFILES_DIR/$repo_rel")"
            sync_stripped_ini save "$HOME/$home_rel" "$DOTFILES_DIR/$repo_rel"
        fi
    done
    [ -f "$HOME/.config/fastfetch/config.jsonc" ] && sync_fastfetch save "$HOME/.config/fastfetch/config.jsonc" "$DOTFILES_DIR/config/fastfetch/config.jsonc"
    [ -f "$HOME/.config/starship.toml" ] && sync_starship save "$HOME/.config/starship.toml" "$DOTFILES_DIR/config/starship.toml"
    [ -f "$HOME/.config/qt6ct/qt6ct.conf" ] && sync_qt6ct save "$HOME/.config/qt6ct/qt6ct.conf" "$DOTFILES_DIR/config/qt6ct/qt6ct.conf"
    [ -f "$HOME/.config/mimeapps.list" ] && sync_mimeapps save "$DOTFILES_DIR/config/mimeapps.list" "$HOME/.config/mimeapps.list"

    echo -e "${GREEN}✓ Dotfiles repository updated!${NC}"
    echo ""
    git -C "$DOTFILES_DIR" status --short
    exit 0
fi

[ "$INSTALL_PACKAGES" = true ] && install_packages

echo ""
echo -e "${BLUE}==>${NC} Backing up existing configurations to: ${YELLOW}$BACKUP_DIR${NC}"
mkdir -p "$BACKUP_DIR"
find "$CACHE_DIR/dotfiles-backup" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort -r | tail -n +4 | xargs rm -rf 2>/dev/null || true

for entry in "${PLAIN_FILES[@]}" "${FCITX_STRIPPED_FILES[@]}" "${SPECIAL_FILES[@]}"; do
    home_rel="${entry#*:}"
    if [ -e "$HOME/$home_rel" ]; then
        mkdir -p "$(dirname "$BACKUP_DIR/$home_rel")"
        cp -a "$HOME/$home_rel" "$BACKUP_DIR/$home_rel"
    fi
done

echo -e "${BLUE}==>${NC} Deploying configuration files..."
for entry in "${PLAIN_FILES[@]}"; do
    repo_rel="${entry%%:*}" home_rel="${entry#*:}"
    if [ -f "$DOTFILES_DIR/$repo_rel" ]; then
        mkdir -p "$(dirname "$HOME/$home_rel")"
        cp -a "$DOTFILES_DIR/$repo_rel" "$HOME/$home_rel"
    fi
done
for entry in "${FCITX_STRIPPED_FILES[@]}"; do
    repo_rel="${entry%%:*}" home_rel="${entry#*:}"
    if [ -f "$DOTFILES_DIR/$repo_rel" ]; then
        mkdir -p "$(dirname "$HOME/$home_rel")"
        sync_stripped_ini deploy "$DOTFILES_DIR/$repo_rel" "$HOME/$home_rel"
    fi
done

mkdir -p "$HOME/.config/fastfetch" "$HOME/.config/qt6ct" "$HOME/.config/superfile/theme"
sync_fastfetch deploy "$DOTFILES_DIR/config/fastfetch/config.jsonc" "$HOME/.config/fastfetch/config.jsonc"
sync_starship deploy "$DOTFILES_DIR/config/starship.toml" "$HOME/.config/starship.toml"
sync_qt6ct deploy "$DOTFILES_DIR/config/qt6ct/qt6ct.conf" "$HOME/.config/qt6ct/qt6ct.conf"
sync_mimeapps deploy "$DOTFILES_DIR/config/mimeapps.list" "$HOME/.config/mimeapps.list"

chmod +x "$HOME/.local/bin/noctalia-sync-folders.sh" "$HOME/.local/bin/wallpaper.sh" "$HOME/.local/bin/xdg-terminal-exec"

# Clean retired legacy user files superseded by consolidated dotfiles
rm -f "$HOME/.config/environment.d/"{10-path,30-session,gtk,im,qt}.conf \
      "$HOME/.local/bin/wallpaper-"{auto,cycle,info}.sh
if [ -f "$HOME/.local/share/applications/arch-update.desktop" ] \
   && grep -qxF 'Exec=alacritty -e arch-update' "$HOME/.local/share/applications/arch-update.desktop"; then
    rm -f "$HOME/.local/share/applications/arch-update.desktop"
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

# Ensure ~/.local/bin is in PATH on fresh systems
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]] && [ -f "$HOME/.config/fish/config.fish" ]; then
    grep -q '\.local/bin' "$HOME/.config/fish/config.fish" || echo 'fish_add_path -p "$HOME/.local/bin"' >> "$HOME/.config/fish/config.fish"
fi

command -v fc-cache >/dev/null 2>&1 && fc-cache >/dev/null 2>&1 || true

if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Noctalia' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface cursor-theme 'Adwaita' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface font-name 'Adwaita Sans 10' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface document-font-name 'Adwaita Sans 11' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface monospace-font-name 'MesloLGS Nerd Font 10' 2>/dev/null || true
fi

if command -v systemctl >/dev/null 2>&1 && systemctl --user list-unit-files arch-update.timer >/dev/null 2>&1; then
    systemctl --user enable arch-update.timer 2>/dev/null || true
fi

echo -e "${BLUE}==>${NC} Validating and reloading configuration..."
if command -v noctalia >/dev/null 2>&1; then
    noctalia config validate >/dev/null 2>&1 && echo -e "${GREEN}✓ Noctalia configuration is valid!${NC}"
    noctalia msg templates-apply >/dev/null 2>&1 || true
fi

if [ -n "${UMBRIEL_SOCKET:-}" ] && command -v umbriel >/dev/null 2>&1; then
    umbriel msg config-reload 2>/dev/null || true
    echo -e "${GREEN}✓ Umbriel configuration reloaded successfully!${NC}"
fi

echo ""
echo -e "${GREEN}====================================================${NC}"
echo -e "${GREEN}✓ INSTALLATION COMPLETED SUCCESSFULLY!              ${NC}"
echo -e "${GREEN}====================================================${NC}"
echo -e "• Sharp 0px Umbriel + Noctalia theme: Active."
echo -e "• Windows-style shortcuts & natural touchpad gestures: Ready."
echo -e "• Starship + Fastfetch Monet rice & Papirus-Noctalia icons: Ready."
echo -e "• Wallhaven wallpaper cycling (Win+W): Ready."
echo ""
echo -e "${YELLOW}Next step (requires sudo):${NC} sudo bash \"$DOTFILES_DIR/scripts/cachyos-system-setup.sh\""
echo -e "Backup saved at: ${YELLOW}$BACKUP_DIR${NC}"
