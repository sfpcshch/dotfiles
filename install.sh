#!/usr/bin/env bash
# ==============================================================================
# Dotfiles Installer & Configuration Sync
# Umbriel + Noctalia Shell + Windows-style Desktop (Arch / CachyOS)
# ==============================================================================

set -euo pipefail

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
    echo -e "${BLUE}  Umbriel + Noctalia + Starship + Windows-style Keys${NC}"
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

    # Noctalia (config.toml, user theme templates)
    if [ -d "$HOME/.config/noctalia" ]; then
        mkdir -p "$DOTFILES_DIR/config/noctalia"
        [ -f "$HOME/.config/noctalia/config.toml" ] && cp -a "$HOME/.config/noctalia/config.toml" "$DOTFILES_DIR/config/noctalia/"
        if [ -d "$HOME/.config/noctalia/templates" ]; then
            mkdir -p "$DOTFILES_DIR/config/noctalia/templates"
            cp -a "$HOME/.config/noctalia/templates/"* "$DOTFILES_DIR/config/noctalia/templates/" 2>/dev/null || true
        fi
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

    # Environment.d (whitelist tracked files so machine-local overrides like 20-devel.conf stay untracked)
    if [ -d "$DOTFILES_DIR/config/environment.d" ] && [ -d "$HOME/.config/environment.d" ]; then
        for envf in "$DOTFILES_DIR/config/environment.d/"*.conf; do
            [ -f "$envf" ] || continue
            base="$(basename "$envf")"
            [ -f "$HOME/.config/environment.d/$base" ] && cp -a "$HOME/.config/environment.d/$base" "$DOTFILES_DIR/config/environment.d/"
        done
    fi

    # XDG Desktop Portal (only save portal configurations, not transient cache)
    if [ -d "$HOME/.config/xdg-desktop-portal" ]; then
        mkdir -p "$DOTFILES_DIR/config/xdg-desktop-portal"
        for p in "$HOME/.config/xdg-desktop-portal/"*; do
            [ -f "$p" ] || continue
            case "$(basename "$p")" in
                portals.conf|umbriel-portals.conf)
                    cp -a "$p" "$DOTFILES_DIR/config/xdg-desktop-portal/"
                    ;;
            esac
        done
    fi

    # Fastfetch (preserve repo fallback colors so Noctalia Monet updates never dirty Git)
    if [ -d "$HOME/.config/fastfetch" ]; then
        mkdir -p "$DOTFILES_DIR/config/fastfetch"
        for f in "$HOME/.config/fastfetch/"*; do
            [ -e "$f" ] || continue
            case "$(basename "$f")" in
                themes|*.bak) continue ;;
            esac
            if [ "$(basename "$f")" = "config.jsonc" ] && [ -f "$DOTFILES_DIR/config/fastfetch/config.jsonc" ] && command -v python3 >/dev/null 2>&1; then
                python3 - "$f" "$DOTFILES_DIR/config/fastfetch/config.jsonc" <<'PY'
import json, sys
from pathlib import Path

live_path, repo_path = Path(sys.argv[1]), Path(sys.argv[2])
live_data = json.loads(live_path.read_text(encoding="utf-8"))
repo_data = json.loads(repo_path.read_text(encoding="utf-8"))

if "color" in repo_data.get("logo", {}) and isinstance(live_data.get("logo"), dict):
    live_data["logo"]["color"] = repo_data["logo"]["color"]
if "color" in repo_data.get("display", {}) and isinstance(live_data.get("display"), dict):
    live_data["display"]["color"] = repo_data["display"]["color"]
if "color" in repo_data.get("display", {}).get("percent", {}) and isinstance(live_data.get("display", {}).get("percent"), dict):
    live_data["display"]["percent"]["color"] = repo_data["display"]["percent"]["color"]

repo_path.write_text(json.dumps(live_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
PY
            else
                cp -a "$f" "$DOTFILES_DIR/config/fastfetch/"
            fi
        done
    fi

    # Starship Prompt (preserve repo fallback Monet palette block so wallpaper changes never dirty Git)
    if [ -f "$HOME/.config/starship.toml" ]; then
        if [ -f "$DOTFILES_DIR/config/starship.toml" ] && command -v python3 >/dev/null 2>&1; then
            python3 - "$HOME/.config/starship.toml" "$DOTFILES_DIR/config/starship.toml" <<'PY'
import re, sys
from pathlib import Path

live_text = Path(sys.argv[1]).read_text(encoding="utf-8")
repo_path = Path(sys.argv[2])
repo_text = repo_path.read_text(encoding="utf-8")

pat = re.compile(r"# >>> NOCTALIA STARSHIP PALETTE >>>.*?# <<< NOCTALIA STARSHIP PALETTE <<<", re.DOTALL)
m_repo = pat.search(repo_text)
m_live = pat.search(live_text)
if m_repo and m_live:
    merged = pat.sub(lambda _: m_repo.group(0), live_text, count=1)
    repo_path.write_text(merged, encoding="utf-8")
else:
    repo_path.write_text(live_text, encoding="utf-8")
PY
        else
            cp -a "$HOME/.config/starship.toml" "$DOTFILES_DIR/config/starship.toml"
        fi
    fi

    # Qt6ct, Btop, Micro settings
    if [ -f "$HOME/.config/qt6ct/qt6ct.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/qt6ct"
        cp -a "$HOME/.config/qt6ct/qt6ct.conf" "$DOTFILES_DIR/config/qt6ct/qt6ct.conf"
        sed -i "s|^color_scheme_path=${HOME}/|color_scheme_path=__HOME__/|" "$DOTFILES_DIR/config/qt6ct/qt6ct.conf"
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

    # Paru (auto-clean AUR build artifacts) & Mimeapps
    if [ -f "$HOME/.config/paru/paru.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/paru"
        cp -a "$HOME/.config/paru/paru.conf" "$DOTFILES_DIR/config/paru/"
    fi
    if [ -f "$HOME/.config/mimeapps.list" ] && [ -f "$DOTFILES_DIR/config/mimeapps.list" ] && command -v python3 >/dev/null 2>&1; then
        python3 - "$HOME/.config/mimeapps.list" "$DOTFILES_DIR/config/mimeapps.list" <<'PY'
import sys
from pathlib import Path

live_path, repo_path = Path(sys.argv[1]), Path(sys.argv[2])

def parse_ini(text: str):
    data = {}
    sec = None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(";"):
            continue
        if s.startswith("[") and s.endswith("]"):
            sec = s[1:-1].strip()
            data.setdefault(sec, {})
        elif "=" in line and sec is not None:
            k, v = line.split("=", 1)
            data[sec][k.strip()] = v.strip()
    return data

live_data = parse_ini(live_path.read_text(encoding="utf-8"))
out_lines = []
sec = None
for line in repo_path.read_text(encoding="utf-8").splitlines():
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        sec = s[1:-1].strip()
        out_lines.append(line)
    elif "=" in line and not s.startswith(("#", ";")) and sec is not None:
        k, _ = line.split("=", 1)
        k_s = k.strip()
        if sec in live_data and k_s in live_data[sec]:
            out_lines.append(f"{k_s}={live_data[sec][k_s]}")
        else:
            out_lines.append(line)
    else:
        out_lines.append(line)

repo_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
PY
    elif [ -f "$HOME/.config/mimeapps.list" ]; then
        cp -a "$HOME/.config/mimeapps.list" "$DOTFILES_DIR/config/mimeapps.list"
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

    # Personal user scripts in ~/.local/bin
    if [ -d "$HOME/.local/bin" ]; then
        mkdir -p "$DOTFILES_DIR/bin"
        for s in "$HOME/.local/bin/"*.sh "$HOME/.local/bin/xdg-terminal-exec"; do
            [ -f "$s" ] && cp -a "$s" "$DOTFILES_DIR/bin/"
        done
    fi

    # ~/.icons/default/index.theme & Fontconfig
    if [ -f "$HOME/.icons/default/index.theme" ]; then
        mkdir -p "$DOTFILES_DIR/icons/default"
        cp -a "$HOME/.icons/default/index.theme" "$DOTFILES_DIR/icons/default/index.theme"
    fi
    if [ -f "$HOME/.config/fontconfig/conf.d/10-ui-fonts.conf" ]; then
        mkdir -p "$DOTFILES_DIR/config/fontconfig/conf.d"
        cp -a "$HOME/.config/fontconfig/conf.d/10-ui-fonts.conf" "$DOTFILES_DIR/config/fontconfig/conf.d/10-ui-fonts.conf"
    fi

    # ~/.profile
    if [ -f "$HOME/.profile" ]; then
        cp -a "$HOME/.profile" "$DOTFILES_DIR/profile"
    fi

    # Applications & Autostart (.desktop files) - Whitelist to prevent directory pollution
    if [ -d "$DOTFILES_DIR/applications" ] && [ -d "$HOME/.local/share/applications" ]; then
        for app in "$DOTFILES_DIR/applications/"*.desktop; do
            [ -f "$app" ] || continue
            base="$(basename "$app")"
            [ -f "$HOME/.local/share/applications/$base" ] && cp -a "$HOME/.local/share/applications/$base" "$DOTFILES_DIR/applications/"
        done
    fi
    if [ -d "$DOTFILES_DIR/config/autostart" ] && [ -d "$HOME/.config/autostart" ]; then
        for app in "$DOTFILES_DIR/config/autostart/"*.desktop; do
            [ -f "$app" ] || continue
            base="$(basename "$app")"
            [ -f "$HOME/.config/autostart/$base" ] && cp -a "$HOME/.config/autostart/$base" "$DOTFILES_DIR/config/autostart/"
        done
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
                REPO_MISSING=()
                AUR_MISSING=()
                for p in "${MISSING_PKGS[@]}"; do
                    if pacman -Si "$p" >/dev/null 2>&1; then
                        REPO_MISSING+=("$p")
                    else
                        AUR_MISSING+=("$p")
                    fi
                done
                if [ ${#REPO_MISSING[@]} -gt 0 ]; then
                    sudo pacman -S --needed --noconfirm "${REPO_MISSING[@]}"
                fi
                if [ ${#AUR_MISSING[@]} -gt 0 ]; then
                    echo -e "${YELLOW}Note:${NC} Install AUR packages manually with paru/yay: ${AUR_MISSING[*]}"
                fi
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
backup_if_exists "$HOME/.config/autostart"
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
backup_if_exists "$HOME/.config/mimeapps.list"
backup_if_exists "$HOME/.config/luciole/config.toml"
backup_if_exists "$HOME/.config/umbriel/config.toml"
backup_if_exists "$HOME/.config/superfile"
backup_if_exists "$HOME/.config/fontconfig"
backup_if_exists "$HOME/.icons/default"
backup_if_exists "$HOME/.profile"

# 4. Deploy Directories & Configurations
echo -e "${BLUE}==>${NC} Deploying configuration files..."

mkdir -p "$HOME/.config/alacritty"
mkdir -p "$HOME/.config/autostart"
mkdir -p "$HOME/.config/fcitx5"
mkdir -p "$HOME/.config/noctalia"
mkdir -p "$HOME/.config/gtk-3.0"
mkdir -p "$HOME/.config/gtk-4.0"
mkdir -p "$HOME/.config/environment.d"
mkdir -p "$HOME/.config/xdg-desktop-portal"
mkdir -p "$HOME/.config/fastfetch"
mkdir -p "$HOME/.config/fish"
mkdir -p "$HOME/.config/qt6ct"
mkdir -p "$HOME/.config/btop"
mkdir -p "$HOME/.config/micro"
mkdir -p "$HOME/.config/paru"
mkdir -p "$HOME/.config/luciole"
mkdir -p "$HOME/.config/umbriel"
mkdir -p "$HOME/.config/superfile/theme"
mkdir -p "$HOME/.config/fontconfig/conf.d"
mkdir -p "$HOME/.icons/default"
mkdir -p "$HOME/.local/bin"
mkdir -p "$HOME/.local/share/applications"

# Copy configs
if [ -d "$DOTFILES_DIR/config/alacritty" ]; then
    for f in "$DOTFILES_DIR/config/alacritty/"*; do
        [ -e "$f" ] || continue
        [ "$(basename "$f")" = "themes" ] && continue
        cp -a "$f" "$HOME/.config/alacritty/"
    done
fi
cp -a "$DOTFILES_DIR/config/noctalia/"* "$HOME/.config/noctalia/"
[ -d "$DOTFILES_DIR/config/autostart" ] && cp -a "$DOTFILES_DIR/config/autostart/"* "$HOME/.config/autostart/" 2>/dev/null || true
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
[ -f "$DOTFILES_DIR/config/qt6ct/qt6ct.conf" ] && {
    cp -a "$DOTFILES_DIR/config/qt6ct/qt6ct.conf" "$HOME/.config/qt6ct/qt6ct.conf"
    sed -i "s|__HOME__|${HOME}|g" "$HOME/.config/qt6ct/qt6ct.conf"
}
[ -f "$DOTFILES_DIR/config/btop/btop.conf" ] && cp -a "$DOTFILES_DIR/config/btop/btop.conf" "$HOME/.config/btop/btop.conf"
[ -f "$DOTFILES_DIR/config/micro/settings.json" ] && cp -a "$DOTFILES_DIR/config/micro/settings.json" "$HOME/.config/micro/settings.json"
[ -f "$DOTFILES_DIR/config/paru/paru.conf" ] && cp -a "$DOTFILES_DIR/config/paru/paru.conf" "$HOME/.config/paru/paru.conf"
if [ -f "$DOTFILES_DIR/config/mimeapps.list" ]; then
    if [ -f "$HOME/.config/mimeapps.list" ] && command -v python3 >/dev/null 2>&1; then
        python3 - "$DOTFILES_DIR/config/mimeapps.list" "$HOME/.config/mimeapps.list" <<'PY'
import sys
from pathlib import Path

repo_path, live_path = Path(sys.argv[1]), Path(sys.argv[2])

def parse_ini(text: str):
    data = {}
    sec = None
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

repo_data = parse_ini(repo_path.read_text(encoding="utf-8"))
live_lines = live_path.read_text(encoding="utf-8").splitlines()

# Rebuild preserving live lines/local handlers while updating/inserting repo keys per section
sections_order = []
sections_lines = {}
cur = None
preamble = []
for line in live_lines:
    s = line.strip()
    if s.startswith("[") and s.endswith("]"):
        cur = s[1:-1].strip()
        if cur not in sections_lines:
            sections_order.append(cur)
            sections_lines[cur] = []
    elif cur is None:
        preamble.append(line)
    else:
        sections_lines[cur].append(line)

for sec, kv in repo_data.items():
    if sec not in sections_lines:
        sections_order.append(sec)
        sections_lines[sec] = [f"{k}={v}" for k, v in kv.items()]
        continue
    seen = set()
    updated = []
    for line in sections_lines[sec]:
        s = line.strip()
        if "=" in line and not s.startswith(("#", ";")):
            k, _ = line.split("=", 1)
            k_s = k.strip()
            if k_s in kv:
                updated.append(f"{k_s}={kv[k_s]}")
                seen.add(k_s)
                continue
        updated.append(line)
    # Insert missing keys right before trailing blank lines of the section
    insert_at = len(updated)
    while insert_at > 0 and updated[insert_at - 1].strip() == "":
        insert_at -= 1
    missing = [f"{k}={v}" for k, v in kv.items() if k not in seen]
    sections_lines[sec] = updated[:insert_at] + missing + updated[insert_at:]

out = list(preamble)
for i, sec in enumerate(sections_order):
    if out and out[-1].strip() != "":
        out.append("")
    out.append(f"[{sec}]")
    lines = sections_lines[sec]
    while lines and lines[-1].strip() == "":
        lines.pop()
    out.extend(lines)

live_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
    else
        cp -a "$DOTFILES_DIR/config/mimeapps.list" "$HOME/.config/mimeapps.list"
    fi
fi
[ -f "$DOTFILES_DIR/config/luciole/config.toml" ] && cp -a "$DOTFILES_DIR/config/luciole/config.toml" "$HOME/.config/luciole/config.toml"
[ -f "$DOTFILES_DIR/config/umbriel/config.toml" ] && cp -a "$DOTFILES_DIR/config/umbriel/config.toml" "$HOME/.config/umbriel/config.toml"
[ -f "$DOTFILES_DIR/config/superfile/config.toml" ] && cp -a "$DOTFILES_DIR/config/superfile/config.toml" "$HOME/.config/superfile/config.toml"
[ -f "$DOTFILES_DIR/config/superfile/hotkeys.toml" ] && cp -a "$DOTFILES_DIR/config/superfile/hotkeys.toml" "$HOME/.config/superfile/hotkeys.toml"
[ -d "$DOTFILES_DIR/config/fontconfig/conf.d" ] && cp -a "$DOTFILES_DIR/config/fontconfig/conf.d/"* "$HOME/.config/fontconfig/conf.d/" 2>/dev/null || true
[ -f "$DOTFILES_DIR/icons/default/index.theme" ] && cp -a "$DOTFILES_DIR/icons/default/index.theme" "$HOME/.icons/default/index.theme"
cp -a "$DOTFILES_DIR/bin/"* "$HOME/.local/bin/"
cp -a "$DOTFILES_DIR/applications/"* "$HOME/.local/share/applications/" 2>/dev/null || true
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

# Deploy ~/.profile (Login shell / display manager environment)
if [ -f "$DOTFILES_DIR/profile" ]; then
    cp -a "$DOTFILES_DIR/profile" "$HOME/.profile"
fi

# Ensure executable permissions
chmod +x "$HOME/.local/bin/"*.sh "$HOME/.local/bin/xdg-terminal-exec" 2>/dev/null || true

# 5. Ensure ~/.local/bin is in PATH (Idempotent)
if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
    echo -e "${YELLOW}==>${NC} Adding ~/.local/bin to PATH variable..."
    [ -f "$HOME/.bashrc" ] && ! grep -q '\.local/bin' "$HOME/.bashrc" 2>/dev/null && echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
    [ -f "$HOME/.zshrc" ] && ! grep -q '\.local/bin' "$HOME/.zshrc" 2>/dev/null && echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
    [ -f "$HOME/.config/fish/config.fish" ] && ! grep -q '\.local/bin' "$HOME/.config/fish/config.fish" 2>/dev/null && echo 'fish_add_path -a $HOME/.local/bin' >> "$HOME/.config/fish/config.fish"
fi

# Update fontconfig cache and apply GTK / icon / cursor / font dconf defaults
if command -v fc-cache >/dev/null 2>&1; then
    fc-cache >/dev/null 2>&1 || true
fi

if command -v gsettings >/dev/null 2>&1 && [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
    gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface gtk-theme 'adw-gtk3-dark' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Noctalia' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface cursor-theme 'breeze_cursors' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface font-name 'Adwaita Sans 10' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface document-font-name 'Adwaita Sans 11' 2>/dev/null || true
    gsettings set org.gnome.desktop.interface monospace-font-name 'MesloLGS Nerd Font 10' 2>/dev/null || true
fi

# Enable user update-checker timer if cachy-update / arch-update is installed
if command -v systemctl >/dev/null 2>&1 && systemctl --user list-unit-files arch-update.timer >/dev/null 2>&1; then
    systemctl --user enable arch-update.timer 2>/dev/null || true
fi

# 6. Live Reconfigure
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
echo -e "• Windows-style shortcuts (Win+D, Win+E, Win+A, etc.): Ready."
echo -e "• Natural touchpad gestures: Configured."
echo -e "• Starship Monet prompt + Papirus-Noctalia icons: Ready."
echo -e "• Automated Wallhaven wallpaper cycling (Win+W): Installed."
echo ""
echo -e "${YELLOW}Next step (requires sudo):${NC} Run the CachyOS system setup script to configure"
echo -e "noctalia-greeter, systemd-oomd, cachyos-recovery, and hardware/network hardening:"
echo -e "  ${GREEN}sudo bash \"$DOTFILES_DIR/scripts/cachyos-system-setup.sh\"${NC}"
echo ""
echo -e "Configuration backup saved at: ${YELLOW}$BACKUP_DIR${NC}"
