#!/usr/bin/env bash
# ==============================================================================
# Dotfiles Installer & Configuration Sync
# Labwc + Noctalia Shell + Windows-style Desktop + Fcitx5 (Arch / CachyOS)
# ==============================================================================

set -e

DOTFILES_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}"
BACKUP_DIR="$CACHE_DIR/dotfiles-backup/$(date +%Y%m%d_%H%M%S)"

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

print_banner() {
    echo -e "${BLUE}====================================================${NC}"
    echo -e "${GREEN}  CachyOS / Arch Linux Desktop Setup & Dotfiles     ${NC}"
    echo -e "${BLUE}  Labwc + Noctalia + Starship + Windows-style Keys  ${NC}"
    echo -e "${BLUE}====================================================${NC}"
    echo ""
}

print_help() {
    print_banner
    echo -e "Usage:"
    echo -e "  ${GREEN}./install.sh${NC}              Deploy dotfiles configuration to the system"
    echo -e "  ${GREEN}./install.sh --no-pkg${NC}     Deploy configuration, skip package verification"
    echo -e "  ${GREEN}./install.sh --save${NC}       Save active configs from ~/.config into dotfiles repo"
    echo -e "  ${GREEN}./install.sh --help${NC}       Show this help message"
    echo ""
}

# 1. Parse Arguments
INSTALL_PACKAGES=true
SAVE_MODE=false

for arg in "$@"; do
    case $arg in
        --no-pkg|--no-packages)
            INSTALL_PACKAGES=false
            ;;
        --save|-s)
            SAVE_MODE=true
            ;;
        --help|-h)
            print_help
            exit 0
            ;;
        *)
            echo -e "${RED}Invalid option:${NC} $arg"
            print_help
            exit 1
            ;;
    esac
done

print_banner

# ==============================================================================
# SAVE MODE: Save running system configs back into Git repository
# ==============================================================================
if [ "$SAVE_MODE" = true ]; then
    echo -e "${BLUE}==>${NC} Saving active configurations into dotfiles repository..."

    # Labwc (skip themerc-override & noctalia.conf as they are auto-generated from wallpaper)
    if [ -d "$HOME/.config/labwc" ]; then
        mkdir -p "$DOTFILES_DIR/config/labwc"
        for f in "$HOME/.config/labwc/"*; do
            [ -f "$f" ] || continue
            case "$(basename "$f")" in
                themerc-override|noctalia.conf) continue ;;
            esac
            cp -a "$f" "$DOTFILES_DIR/config/labwc/"
        done
    fi

    # Noctalia (config.toml, user theme templates)
    if [ -d "$HOME/.config/noctalia" ]; then
        mkdir -p "$DOTFILES_DIR/config/noctalia"
        [ -f "$HOME/.config/noctalia/config.toml" ] && cp -a "$HOME/.config/noctalia/config.toml" "$DOTFILES_DIR/config/noctalia/"
        if [ -d "$HOME/.config/noctalia/templates" ]; then
            mkdir -p "$DOTFILES_DIR/config/noctalia/templates"
            cp -a "$HOME/.config/noctalia/templates/"* "$DOTFILES_DIR/config/noctalia/templates/" 2>/dev/null || true
        fi
    fi

    # Noctalia Community Templates (save custom templates & sync cache)
    state_templates="$HOME/.local/state/noctalia/community-templates"
    if [ -d "$state_templates" ]; then
        for t in telegram starship; do
            if [ -d "$state_templates/$t" ]; then
                mkdir -p "$DOTFILES_DIR/community-templates/$t"
                cp -a "$state_templates/$t/"* "$DOTFILES_DIR/community-templates/$t/" 2>/dev/null || true
                [ -f "$state_templates/$t/.noctalia-cache.json" ] && cp -a "$state_templates/$t/.noctalia-cache.json" "$DOTFILES_DIR/community-templates/$t/"
            fi
        done
    fi

    # GTK 3.0 & GTK 4.0 (save gtk.css and settings.ini; exclude generated noctalia.css)
    for g in gtk-3.0 gtk-4.0; do
        if [ -d "$HOME/.config/$g" ]; then
            mkdir -p "$DOTFILES_DIR/config/$g"
            for f in "$HOME/.config/$g/"*; do
                [ -f "$f" ] || continue
                case "$(basename "$f")" in
                    noctalia.css|noctalia-extensions.css) continue ;;
                esac
                cp -a "$f" "$DOTFILES_DIR/config/$g/"
            done
        fi
    done

    # Fcitx5 (exclude machine-specific cached_layouts)
    if [ -d "$HOME/.config/fcitx5" ]; then
        mkdir -p "$DOTFILES_DIR/config/fcitx5"
        cp -a "$HOME/.config/fcitx5/"* "$DOTFILES_DIR/config/fcitx5/" 2>/dev/null || true
        rm -f "$DOTFILES_DIR/config/fcitx5/conf/cached_layouts"
    fi

    # Alacritty
    if [ -d "$HOME/.config/alacritty" ]; then
        mkdir -p "$DOTFILES_DIR/config/alacritty"
        for f in "$HOME/.config/alacritty/"*; do
            [ -e "$f" ] || continue
            case "$(basename "$f")" in
                themes|*.bak) continue ;;
            esac
            cp -a "$f" "$DOTFILES_DIR/config/alacritty/"
        done
    fi

    # Environment.d
    if [ -d "$HOME/.config/environment.d" ]; then
        mkdir -p "$DOTFILES_DIR/config/environment.d"
        cp -a "$HOME/.config/environment.d/"* "$DOTFILES_DIR/config/environment.d/" 2>/dev/null || true
    fi

    # XDG Desktop Portal (only save portal configurations, not transient cache)
    if [ -d "$HOME/.config/xdg-desktop-portal" ]; then
        mkdir -p "$DOTFILES_DIR/config/xdg-desktop-portal"
        for p in "$HOME/.config/xdg-desktop-portal/"*; do
            [ -f "$p" ] || continue
            case "$(basename "$p")" in
                portals.conf|labwc-portals.conf|umbriel-portals.conf)
                    cp -a "$p" "$DOTFILES_DIR/config/xdg-desktop-portal/"
                    ;;
            esac
        done
    fi

    # Fastfetch
    if [ -d "$HOME/.config/fastfetch" ]; then
        mkdir -p "$DOTFILES_DIR/config/fastfetch"
        for f in "$HOME/.config/fastfetch/"*; do
            [ -e "$f" ] || continue
            case "$(basename "$f")" in
                themes|*.bak) continue ;;
            esac
            cp -a "$f" "$DOTFILES_DIR/config/fastfetch/"
        done
    fi

    # Starship Prompt
    if [ -f "$HOME/.config/starship.toml" ]; then
        cp -a "$HOME/.config/starship.toml" "$DOTFILES_DIR/config/starship.toml"
    fi

    # Qt6ct, Btop, Micro settings
    if [ -f "$HOME/.config/qt6ct/qt6ct.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/qt6ct"
        cp -a "$HOME/.config/qt6ct/qt6ct.conf" "$DOTFILES_DIR/config/qt6ct/"
    fi
    if [ -f "$HOME/.config/btop/btop.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/btop"
        cp -a "$HOME/.config/btop/btop.conf" "$DOTFILES_DIR/config/btop/"
    fi
    if [ -f "$HOME/.config/micro/settings.json" ]; then
        mkdir -p "$DOTFILES_DIR/config/micro"
        cp -a "$HOME/.config/micro/settings.json" "$DOTFILES_DIR/config/micro/"
    fi

    # Fish Shell
    if [ -d "$HOME/.config/fish" ]; then
        mkdir -p "$DOTFILES_DIR/config/fish"
        [ -f "$HOME/.config/fish/config.fish" ] && cp -a "$HOME/.config/fish/config.fish" "$DOTFILES_DIR/config/fish/"
    fi

    # Paru (auto-clean AUR build artifacts)
    if [ -f "$HOME/.config/paru/paru.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/paru"
        cp -a "$HOME/.config/paru/paru.conf" "$DOTFILES_DIR/config/paru/"
    fi

    # Luciole (save user config.toml only; colors.toml is auto-generated by Noctalia)
    if [ -f "$HOME/.config/luciole/config.toml" ]; then
        mkdir -p "$DOTFILES_DIR/config/luciole"
        cp -a "$HOME/.config/luciole/config.toml" "$DOTFILES_DIR/config/luciole/"
    fi

    # Umbriel (save user config.toml only; noctalia.toml is auto-generated by Noctalia)
    if [ -f "$HOME/.config/umbriel/config.toml" ]; then
        mkdir -p "$DOTFILES_DIR/config/umbriel"
        cp -a "$HOME/.config/umbriel/config.toml" "$DOTFILES_DIR/config/umbriel/"
    fi

    # Superfile (save config.toml & hotkeys.toml; theme/noctalia.toml is auto-generated)
    if [ -d "$HOME/.config/superfile" ]; then
        mkdir -p "$DOTFILES_DIR/config/superfile"
        [ -f "$HOME/.config/superfile/config.toml" ] && cp -a "$HOME/.config/superfile/config.toml" "$DOTFILES_DIR/config/superfile/"
        [ -f "$HOME/.config/superfile/hotkeys.toml" ] && cp -a "$HOME/.config/superfile/hotkeys.toml" "$DOTFILES_DIR/config/superfile/"
    fi

    # mpv (save user mpv.conf only; noctalia.conf is auto-generated by Noctalia)
    if [ -f "$HOME/.config/mpv/mpv.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/mpv"
        cp -a "$HOME/.config/mpv/mpv.conf" "$DOTFILES_DIR/config/mpv/"
    fi

    # Personal user scripts in ~/.local/bin
    if [ -d "$HOME/.local/bin" ]; then
        mkdir -p "$DOTFILES_DIR/bin"
        for s in "$HOME/.local/bin/"*.sh "$HOME/.local/bin/xdg-terminal-exec" "$HOME/.local/bin/captive-portal-agent"; do
            [ -f "$s" ] && cp -a "$s" "$DOTFILES_DIR/bin/"
        done
    fi

    # ~/.profile
    if [ -f "$HOME/.profile" ]; then
        cp -a "$HOME/.profile" "$DOTFILES_DIR/profile"
    fi

    # Applications (.desktop files) - Whitelist to prevent directory pollution
    if [ -d "$DOTFILES_DIR/applications" ] && [ -d "$HOME/.local/share/applications" ]; then
        for app in "$DOTFILES_DIR/applications/"*.desktop; do
            [ -f "$app" ] || continue
            base="$(basename "$app")"
            [ -f "$HOME/.local/share/applications/$base" ] && cp -a "$HOME/.local/share/applications/$base" "$DOTFILES_DIR/applications/"
        done
    fi

    # Openbox-3 Noctalia Window Theme
    if [ -d "$HOME/.local/share/themes/noctalia" ]; then
        mkdir -p "$DOTFILES_DIR/themes/noctalia"
        cp -a "$HOME/.local/share/themes/noctalia/"* "$DOTFILES_DIR/themes/noctalia/" 2>/dev/null || true
    fi

    echo -e "${GREEN}✓ Dotfiles repository successfully updated!${NC}"
    echo ""
    echo -e "${BLUE}==>${NC} Git working tree status:"
    git -C "$DOTFILES_DIR" status --short
    echo ""
    echo -e "${YELLOW}Hint:${NC} Review changes with 'git diff', then commit and push:"
    echo -e "  cd ~/dotfiles && git diff"
    echo -e "  git commit -am 'update config' && git push"
    exit 0
fi

# ==============================================================================
# INSTALL MODE: Deploy configuration files to system
# ==============================================================================

# 2. Package Installation (Arch / CachyOS)
if [ "$INSTALL_PACKAGES" = true ]; then
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        DISTRO_ID="$ID"
        DISTRO_LIKE="${ID_LIKE:-$ID}"
    else
        DISTRO_ID="unknown"
        DISTRO_LIKE="unknown"
    fi

    echo -e "${BLUE}==>${NC} Detected operating system: ${GREEN}${NAME:-$DISTRO_ID}${NC}"

    if [[ "$DISTRO_ID" == "cachyos" || "$DISTRO_ID" == "arch" || "$DISTRO_LIKE" =~ "arch" ]]; then
        echo -e "${BLUE}==>${NC} Verifying package dependencies for Arch / CachyOS..."

        PKGS=()
        while IFS= read -r pkg || [ -n "$pkg" ]; do
            [[ "$pkg" =~ ^#.* ]] && continue
            [[ -z "$pkg" ]] && continue
            PKGS+=("$pkg")
        done < "$DOTFILES_DIR/packages/cachyos-packages.txt"

        MISSING_PKGS=()
        if [ ${#PKGS[@]} -gt 0 ]; then
            mapfile -t MISSING_PKGS < <(pacman -T "${PKGS[@]}" 2>/dev/null || true)
        fi

        if [ ${#MISSING_PKGS[@]} -gt 0 ]; then
            echo -e "${YELLOW}Packages to install:${NC} ${MISSING_PKGS[*]}"
            if command -v paru >/dev/null 2>&1; then
                paru -S --needed --noconfirm "${MISSING_PKGS[@]}"
            elif command -v yay >/dev/null 2>&1; then
                yay -S --needed --noconfirm "${MISSING_PKGS[@]}"
            else
                sudo pacman -S --needed --noconfirm "${MISSING_PKGS[@]}"
            fi
        else
            echo -e "${GREEN}✓ All required software packages are installed!${NC}"
        fi
    else
        echo -e "${YELLOW}==> Running on ($DISTRO_ID).${NC}"
        echo -e "    Please refer to $DOTFILES_DIR/packages/cachyos-packages.txt for equivalent packages."
    fi
fi

# 3. Backup Existing Configs safely to cache
echo ""
echo -e "${BLUE}==>${NC} Backing up existing configurations to: ${YELLOW}$BACKUP_DIR${NC}"
mkdir -p "$BACKUP_DIR"

# Keep only the 3 most recent backups to prevent disk buildup
find "$CACHE_DIR/dotfiles-backup" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | sort -r | tail -n +4 | xargs rm -rf 2>/dev/null || true

backup_if_exists() {
    local target="$1"
    if [ -e "$target" ]; then
        local rel_path="${target#$HOME/}"
        local dest="$BACKUP_DIR/$rel_path"
        mkdir -p "$(dirname "$dest")"
        cp -a "$target" "$dest"
    fi
}

backup_if_exists "$HOME/.config/alacritty"
backup_if_exists "$HOME/.config/labwc"
backup_if_exists "$HOME/.config/noctalia"
backup_if_exists "$HOME/.config/gtk-3.0"
backup_if_exists "$HOME/.config/gtk-4.0"
backup_if_exists "$HOME/.config/environment.d"
backup_if_exists "$HOME/.config/xdg-desktop-portal"
backup_if_exists "$HOME/.config/fcitx5"
backup_if_exists "$HOME/.config/fastfetch"
backup_if_exists "$HOME/.config/starship.toml"
backup_if_exists "$HOME/.config/fish/config.fish"
backup_if_exists "$HOME/.config/qt6ct/qt6ct.conf"
backup_if_exists "$HOME/.config/btop/btop.conf"
backup_if_exists "$HOME/.config/micro/settings.json"
backup_if_exists "$HOME/.config/paru/paru.conf"
backup_if_exists "$HOME/.config/luciole/config.toml"
backup_if_exists "$HOME/.config/umbriel/config.toml"
backup_if_exists "$HOME/.config/superfile"
backup_if_exists "$HOME/.config/mpv/mpv.conf"
backup_if_exists "$HOME/.local/share/themes/noctalia"
backup_if_exists "$HOME/.profile"

# 4. Deploy Directories & Configurations
echo -e "${BLUE}==>${NC} Deploying configuration files..."

mkdir -p "$HOME/.config/alacritty"
mkdir -p "$HOME/.config/labwc"
mkdir -p "$HOME/.config/noctalia"
mkdir -p "$HOME/.config/gtk-3.0"
mkdir -p "$HOME/.config/gtk-4.0"
mkdir -p "$HOME/.config/environment.d"
mkdir -p "$HOME/.config/xdg-desktop-portal"
mkdir -p "$HOME/.config/fastfetch"
mkdir -p "$HOME/.config/fish"
mkdir -p "$HOME/.config/fish/conf.d"
mkdir -p "$HOME/.config/qt6ct"
mkdir -p "$HOME/.config/btop"
mkdir -p "$HOME/.config/micro"
mkdir -p "$HOME/.config/paru"
mkdir -p "$HOME/.config/luciole"
mkdir -p "$HOME/.config/umbriel"
mkdir -p "$HOME/.config/superfile/theme"
mkdir -p "$HOME/.config/mpv"
mkdir -p "$HOME/.local/bin"
mkdir -p "$HOME/.local/share/themes"
mkdir -p "$HOME/.local/share/applications"

# Copy configs
if [ -d "$DOTFILES_DIR/config/alacritty" ]; then
    for f in "$DOTFILES_DIR/config/alacritty/"*; do
        [ -e "$f" ] || continue
        [ "$(basename "$f")" = "themes" ] && continue
        cp -a "$f" "$HOME/.config/alacritty/"
    done
fi
cp -a "$DOTFILES_DIR/config/labwc/"* "$HOME/.config/labwc/"
cp -a "$DOTFILES_DIR/config/noctalia/"* "$HOME/.config/noctalia/"
for g in gtk-3.0 gtk-4.0; do
    if [ -d "$DOTFILES_DIR/config/$g" ]; then
        mkdir -p "$HOME/.config/$g"
        cp -a "$DOTFILES_DIR/config/$g/"* "$HOME/.config/$g/" 2>/dev/null || true
    fi
done
cp -a "$DOTFILES_DIR/config/environment.d/"* "$HOME/.config/environment.d/"
cp -a "$DOTFILES_DIR/config/fcitx5/"* "$HOME/.config/fcitx5/"
cp -a "$DOTFILES_DIR/config/xdg-desktop-portal/"* "$HOME/.config/xdg-desktop-portal/" 2>/dev/null || true
[ -d "$DOTFILES_DIR/config/fastfetch" ] && cp -a "$DOTFILES_DIR/config/fastfetch/"* "$HOME/.config/fastfetch/" 2>/dev/null || true
[ -f "$DOTFILES_DIR/config/starship.toml" ] && cp -a "$DOTFILES_DIR/config/starship.toml" "$HOME/.config/starship.toml"
[ -f "$DOTFILES_DIR/config/fish/config.fish" ] && cp -a "$DOTFILES_DIR/config/fish/config.fish" "$HOME/.config/fish/config.fish"
[ -f "$DOTFILES_DIR/config/qt6ct/qt6ct.conf" ] && cp -a "$DOTFILES_DIR/config/qt6ct/qt6ct.conf" "$HOME/.config/qt6ct/qt6ct.conf"
[ -f "$DOTFILES_DIR/config/btop/btop.conf" ] && cp -a "$DOTFILES_DIR/config/btop/btop.conf" "$HOME/.config/btop/btop.conf"
[ -f "$DOTFILES_DIR/config/micro/settings.json" ] && cp -a "$DOTFILES_DIR/config/micro/settings.json" "$HOME/.config/micro/settings.json"
[ -f "$DOTFILES_DIR/config/paru/paru.conf" ] && cp -a "$DOTFILES_DIR/config/paru/paru.conf" "$HOME/.config/paru/paru.conf"
[ -f "$DOTFILES_DIR/config/luciole/config.toml" ] && cp -a "$DOTFILES_DIR/config/luciole/config.toml" "$HOME/.config/luciole/config.toml"
[ -f "$DOTFILES_DIR/config/umbriel/config.toml" ] && cp -a "$DOTFILES_DIR/config/umbriel/config.toml" "$HOME/.config/umbriel/config.toml"
[ -f "$DOTFILES_DIR/config/superfile/config.toml" ] && cp -a "$DOTFILES_DIR/config/superfile/config.toml" "$HOME/.config/superfile/config.toml"
[ -f "$DOTFILES_DIR/config/superfile/hotkeys.toml" ] && cp -a "$DOTFILES_DIR/config/superfile/hotkeys.toml" "$HOME/.config/superfile/hotkeys.toml"
[ -f "$DOTFILES_DIR/config/mpv/mpv.conf" ] && cp -a "$DOTFILES_DIR/config/mpv/mpv.conf" "$HOME/.config/mpv/mpv.conf"
cp -a "$DOTFILES_DIR/themes/noctalia" "$HOME/.local/share/themes/"
cp -a "$DOTFILES_DIR/bin/"* "$HOME/.local/bin/"
if [ -x "$HOME/.local/bin/captive-portal-agent" ]; then
    ln -sfn "$HOME/.local/bin/captive-portal-agent" "$HOME/.local/bin/portal"
    ln -sfn "$HOME/.local/bin/captive-portal-agent" "$HOME/.local/bin/wifi-login"
fi
cp -a "$DOTFILES_DIR/applications/"* "$HOME/.local/share/applications/" 2>/dev/null || true
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

# Deploy Noctalia community templates optimizations & sync metadata
if [ -d "$DOTFILES_DIR/community-templates" ]; then
    mkdir -p "$HOME/.local/state/noctalia/community-templates"
    for t in "$DOTFILES_DIR/community-templates/"*; do
        [ -d "$t" ] || continue
        base="$(basename "$t")"
        mkdir -p "$HOME/.local/state/noctalia/community-templates/$base"
        cp -a "$t/"* "$HOME/.local/state/noctalia/community-templates/$base/" 2>/dev/null || true
        [ -f "$t/.noctalia-cache.json" ] && cp -a "$t/.noctalia-cache.json" "$HOME/.local/state/noctalia/community-templates/$base/"
    done
fi

# Deploy ~/.profile (Login shell / display manager environment)
if [ -f "$DOTFILES_DIR/profile" ]; then
    cp -a "$DOTFILES_DIR/profile" "$HOME/.profile"
fi

# Ensure executable permissions
chmod +x "$HOME/.local/bin/"*.sh "$HOME/.local/bin/captive-portal-agent" 2>/dev/null || true
chmod +x "$HOME/.config/labwc/autostart" 2>/dev/null || true

# 5. Ensure ~/.local/bin is in PATH (Idempotent)
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    echo -e "${YELLOW}==>${NC} Adding ~/.local/bin to PATH variable..."
    [ -f "$HOME/.bashrc" ] && ! grep -q '\.local/bin' "$HOME/.bashrc" 2>/dev/null && echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
    [ -f "$HOME/.zshrc" ] && ! grep -q '\.local/bin' "$HOME/.zshrc" 2>/dev/null && echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
    [ -f "$HOME/.config/fish/config.fish" ] && ! grep -q '\.local/bin' "$HOME/.config/fish/config.fish" 2>/dev/null && echo 'fish_add_path -a $HOME/.local/bin' >> "$HOME/.config/fish/config.fish"
fi

# Apply GTK / icon / cursor dconf defaults when a D-Bus session is available
if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Noctalia' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface cursor-theme 'breeze_cursors' 2>/dev/null || true
fi

# Enable user update-checker timer if cachy-update / arch-update is installed
if command -v systemctl >/dev/null 2>&1 && systemctl --user list-unit-files arch-update.timer >/dev/null 2>&1; then
    systemctl --user enable arch-update.timer 2>/dev/null || true
fi

# 6. Live Reconfigure
echo -e "${BLUE}==>${NC} Validating and reloading configuration..."
if command -v noctalia >/dev/null 2>&1; then
    noctalia config validate >/dev/null 2>&1 && echo -e "${GREEN}✓ Noctalia configuration is valid!${NC}"
fi

if [ -n "${UMBRIEL_SOCKET:-}" ] && command -v umbriel >/dev/null 2>&1; then
    umbriel msg config-reload 2>/dev/null || true
    echo -e "${GREEN}✓ Umbriel configuration reloaded successfully!${NC}"
elif [ -n "$WAYLAND_DISPLAY" ] && command -v labwc >/dev/null 2>&1; then
    labwc --reconfigure 2>/dev/null || true
    echo -e "${GREEN}✓ Labwc configuration reloaded successfully!${NC}"
fi

echo ""
echo -e "${GREEN}====================================================${NC}"
echo -e "${GREEN}✓ INSTALLATION COMPLETED SUCCESSFULLY!              ${NC}"
echo -e "${GREEN}====================================================${NC}"
echo -e "• Sharp titlebar theme: Active."
echo -e "• Windows-style shortcuts (Win+D, Win+E, Win+A, etc.): Ready."
echo -e "• Natural touchpad gestures: Configured."
echo -e "• Starship Powerline prompt with Noctalia palette: Ready."
echo -e "• Automated Wallhaven wallpaper cycling (Win+W): Installed."
echo ""
echo -e "${YELLOW}Next step (requires sudo):${NC} Run the CachyOS system setup script to configure"
echo -e "noctalia-greeter, systemd-oomd, cachyos-recovery, and Thorium policy sync:"
echo -e "  ${GREEN}sudo bash \"$DOTFILES_DIR/scripts/cachyos-system-setup.sh\"${NC}"
echo ""
echo -e "Configuration backup saved at: ${YELLOW}$BACKUP_DIR${NC}"
