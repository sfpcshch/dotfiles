#!/usr/bin/env bash
# ==============================================================================
# CachyOS System Setup & Upgrade Script (Root-level fixes)
# - Preserves shared desktop deps and removes cachyos-mango-noctalia + mangowm
# - Installs and configures noctalia-greeter (greetd) + cachyos-recovery
# - Enables systemd-oomd (CachyOS Nov 2026 default for swap/RAM protection)
# - Provisions /etc/chromium/policies/managed/noctalia-color.json for Thorium
# - Sets quiet Limine boot timeout and cleans resolved .pacnew/.pacsave files
# ==============================================================================

set -euo pipefail

REMOVE_SHELLY=false
REMOVE_LY=false
DOCKER_ONDEMAND=false
INSTALL_LAZYDOCKER=false
TRIM_PACCACHE=false
ENABLE_ANANICY=false
ENABLE_BTRFS_SCRUB=false
REMOVE_ZSH=false
REMOVE_LABWC=false

for arg in "$@"; do
    case "$arg" in
        --remove-shelly)
            REMOVE_SHELLY=true
            ;;
        --remove-ly)
            REMOVE_LY=true
            ;;
        --docker-ondemand)
            DOCKER_ONDEMAND=true
            ;;
        --install-lazydocker)
            INSTALL_LAZYDOCKER=true
            ;;
        --trim-paccache)
            TRIM_PACCACHE=true
            ;;
        --enable-ananicy)
            ENABLE_ANANICY=true
            ;;
        --enable-btrfs-scrub)
            ENABLE_BTRFS_SCRUB=true
            ;;
        --remove-zsh)
            REMOVE_ZSH=true
            ;;
        --remove-labwc)
            REMOVE_LABWC=true
            ;;
        --polish)
            REMOVE_LY=true
            DOCKER_ONDEMAND=true
            INSTALL_LAZYDOCKER=true
            ;;
        --help|-h)
            echo "Usage: sudo bash $0 [--polish] [--remove-ly] [--docker-ondemand] [--install-lazydocker] [--remove-shelly] [--trim-paccache] [--enable-ananicy] [--enable-btrfs-scrub] [--remove-zsh] [--remove-labwc]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            echo "Usage: sudo bash $0 [--polish] [--remove-ly] [--docker-ondemand] [--install-lazydocker] [--remove-shelly] [--trim-paccache] [--enable-ananicy] [--enable-btrfs-scrub] [--remove-zsh] [--remove-labwc]" >&2
            exit 1
            ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run this script as root: sudo bash $0" >&2
    exit 1
fi

TARGET_USER="${SUDO_USER:-tung}"
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6 || true)"
if [ -z "$TARGET_HOME" ] || [ ! -d "$TARGET_HOME" ]; then
    TARGET_HOME="/home/$TARGET_USER"
fi

echo "==> Target user: $TARGET_USER ($TARGET_HOME)"

# ------------------------------------------------------------------------------
# 1. Mark shared desktop packages explicit before removing cachyos-mango-noctalia
# ------------------------------------------------------------------------------
SHARED_PKGS=(
    adw-gtk-theme
    breeze-cursors
    gnome-keyring
    gpu-screen-recorder
    noctalia
    qt6ct
    umbriel
    wl-clipboard
    xorg-xwayland
    xdg-desktop-portal-gtk
    xdg-desktop-portal-umbriel
    xdg-desktop-portal-wlr
)

EXPLICIT_PKGS=()
for pkg in "${SHARED_PKGS[@]}"; do
    if pacman -Q "$pkg" >/dev/null 2>&1; then
        EXPLICIT_PKGS+=("$pkg")
    fi
done

if [ "${#EXPLICIT_PKGS[@]}" -gt 0 ]; then
    echo "==> Marking shared desktop packages as explicitly installed..."
    pacman -D --asexplicit "${EXPLICIT_PKGS[@]}" >/dev/null
fi

TO_REMOVE=()
for pkg in cachyos-mango-noctalia mangowm; do
    if pacman -Q "$pkg" >/dev/null 2>&1; then
        TO_REMOVE+=("$pkg")
    fi
done

if [ "${#TO_REMOVE[@]}" -gt 0 ]; then
    echo "==> Removing MangoWM packages: ${TO_REMOVE[*]}"
    pacman -Rns --noconfirm "${TO_REMOVE[@]}"
else
    echo "==> MangoWM packages already removed."
fi

# ------------------------------------------------------------------------------
# 2. Install noctalia-greeter, greetd, cachyos-recovery, and xorg-xwayland
# ------------------------------------------------------------------------------
echo "==> Installing noctalia-greeter, greetd, cachyos-recovery, and xorg-xwayland..."
pacman -S --needed --noconfirm noctalia-greeter greetd cachyos-recovery xorg-xwayland

if [ ! -x /usr/bin/noctalia-greeter-session ]; then
    echo "ERROR: /usr/bin/noctalia-greeter-session not found; aborting display manager switch." >&2
    exit 1
fi

echo "==> Configuring greetd for noctalia-greeter..."
install -d -m 755 /etc/greetd
if [ -f /etc/greetd/config.toml ] && [ ! -f /etc/greetd/config.toml.bak.cachyos-setup ]; then
    cp -a /etc/greetd/config.toml /etc/greetd/config.toml.bak.cachyos-setup
fi

cat > /etc/greetd/config.toml <<'EOF'
[terminal]
vt = 1

[default_session]
command = "/usr/bin/noctalia-greeter-session"
user = "greeter"
EOF

systemd-tmpfiles --create noctalia-greeter.conf 2>/dev/null || true
noctalia-greeter-apply-appearance --setup-system

# Enable gnome-keyring auto-unlock on greetd login (matches /etc/pam.d/ly)
if [ -f /etc/pam.d/greetd ]; then
    if [ ! -f /etc/pam.d/greetd.bak.cachyos-setup ]; then
        cp -a /etc/pam.d/greetd /etc/pam.d/greetd.bak.cachyos-setup
    fi
    python3 - <<'PY'
from pathlib import Path

p = Path('/etc/pam.d/greetd')
lines = p.read_text().splitlines()
has_auth = any('pam_gnome_keyring.so' in l and l.lstrip().startswith(('-auth', 'auth')) for l in lines)
has_sess = any('pam_gnome_keyring.so' in l and l.lstrip().startswith(('-session', 'session')) for l in lines)

if not (has_auth and has_sess):
    out = []
    for l in lines:
        out.append(l)
        stripped = l.split()
        if not has_auth and len(stripped) >= 3 and stripped[0] == 'auth' and stripped[2] == 'system-local-login':
            out.append('-auth      optional     pam_gnome_keyring.so')
            has_auth = True
        elif not has_sess and len(stripped) >= 3 and stripped[0] == 'session' and stripped[2] == 'system-local-login':
            out.append('-session   optional     pam_gnome_keyring.so auto_start')
            has_sess = True
    if not has_auth:
        out.append('-auth      optional     pam_gnome_keyring.so')
    if not has_sess:
        out.append('-session   optional     pam_gnome_keyring.so auto_start')
    p.write_text('\n'.join(out) + '\n')
PY
fi

# Allow active local session user to run noctalia-greeter appearance sync without password prompt
echo "==> Installing Polkit rule for passwordless noctalia-greeter appearance sync..."
install -d -m 755 -o root -g root /etc/polkit-1/rules.d
cat > /etc/polkit-1/rules.d/49-noctalia-greeter-sync.rules <<EOF
polkit.addRule(function (action, subject) {
  var allowedUsers = ["$TARGET_USER"];

  if (
    action.id == "org.noctalia.greeter.sync-appearance" &&
    action.lookup("program") == "/usr/bin/noctalia-greeter-apply-appearance" &&
    action.lookup("user") == "root" &&
    subject.local &&
    subject.active &&
    allowedUsers.indexOf(subject.user) >= 0
  ) {
    return polkit.Result.YES;
  }
});
EOF
chmod 0644 /etc/polkit-1/rules.d/49-noctalia-greeter-sync.rules

# Never use --now here so the active graphical session isn't terminated mid-script
systemctl disable ly@tty2.service 2>/dev/null || true
systemctl enable greetd.service

# Harden ly as a safety fallback if ever re-enabled
if [ -f /etc/ly/config.ini ]; then
    if grep -q '^[[:space:]]*allow_empty_password' /etc/ly/config.ini; then
        sed -i -E 's/^[[:space:]]*allow_empty_password[[:space:]]*=.*/allow_empty_password = false/' /etc/ly/config.ini
    else
        printf '\nallow_empty_password = false\n' >> /etc/ly/config.ini
    fi
fi

# ------------------------------------------------------------------------------
# 3. Enable systemd-oomd (CachyOS 261123 default for swap/RAM protection)
# ------------------------------------------------------------------------------
echo "==> Enabling systemd-oomd.service..."
systemctl enable --now systemd-oomd.service

# ------------------------------------------------------------------------------
# 4. Provision Thorium managed policy file writable by TARGET_USER
# ------------------------------------------------------------------------------
echo "==> Provisioning /etc/chromium/policies/managed/noctalia-color.json..."
install -d -m 755 -o root -g root /etc/chromium /etc/chromium/policies /etc/chromium/policies/managed
POLICY_FILE="/etc/chromium/policies/managed/noctalia-color.json"
CACHE_THEME="$TARGET_HOME/.cache/noctalia/thorium-color.json"

if [ -f "$CACHE_THEME" ]; then
    cp -f "$CACHE_THEME" "$POLICY_FILE"
elif [ ! -f "$POLICY_FILE" ]; then
    printf '{}\n' > "$POLICY_FILE"
fi
chown "$TARGET_USER:$TARGET_USER" "$POLICY_FILE"
chmod 0644 "$POLICY_FILE"

# ------------------------------------------------------------------------------
# 5. Quiet Limine boot timeout & clean safe .pacnew/.pacsave leftovers
# ------------------------------------------------------------------------------
if [ -f /boot/limine.conf ]; then
    if [ ! -f /boot/limine.conf.bak.cachyos-setup ]; then
        cp -a /boot/limine.conf /boot/limine.conf.bak.cachyos-setup
    fi
    if grep -qE '^[[:space:]]*timeout:' /boot/limine.conf; then
        echo "==> Setting Limine boot timeout to 2s..."
        sed -i -E 's/^[[:space:]]*timeout:[[:space:]]*[0-9]+/timeout: 2/' /boot/limine.conf
    fi
fi

if [ -f /etc/limine-snapper-sync.conf ]; then
    if ! grep -q '^EXCLUDE_SNAPSHOT_ENTRIES=' /etc/limine-snapper-sync.conf; then
        echo "==> Adding Windows* exclusion to /etc/limine-snapper-sync.conf..."
        printf '\nEXCLUDE_SNAPSHOT_ENTRIES="Windows*, windows*"\n' >> /etc/limine-snapper-sync.conf
    fi
    rm -f /etc/limine-snapper-sync.conf.pacnew
fi

rm -f /etc/resolv.conf.pacnew /etc/plymouth/plymouthd.conf.pacsave

# ------------------------------------------------------------------------------
# 5b. Zero-cons system hardening (sleep hooks, CheckSpace, UFW multicast log)
# ------------------------------------------------------------------------------
# Enable NVIDIA sleep hooks (Type=oneshot, 0 MB RAM while running; required when NVreg_PreserveVideoMemoryAllocations=1)
if systemctl list-unit-files nvidia-suspend.service >/dev/null 2>&1; then
    echo "==> Enabling NVIDIA suspend/hibernate/resume oneshot hooks..."
    systemctl enable nvidia-suspend.service nvidia-hibernate.service nvidia-resume.service
fi

# Enable CheckSpace in /etc/pacman.conf & remove resolved .pacnew
if [ -f /etc/pacman.conf ]; then
    if grep -q '^[[:space:]]*#CheckSpace' /etc/pacman.conf; then
        [ ! -f /etc/pacman.conf.bak.cachyos-setup ] && cp -a /etc/pacman.conf /etc/pacman.conf.bak.cachyos-setup
        echo "==> Enabling CheckSpace in /etc/pacman.conf..."
        sed -i -E 's/^[[:space:]]*#CheckSpace/CheckSpace/' /etc/pacman.conf
    fi
    if grep -q '^[[:space:]]*CheckSpace' /etc/pacman.conf && [ -f /etc/pacman.conf.pacnew ]; then
        rm -f /etc/pacman.conf.pacnew
    fi
fi

# Silence repetitive UFW IGMP 224.0.0.1 router multicast log spam (keeps DROP posture, 0 security reduction)
if [ -f /etc/ufw/before.rules ]; then
    if ! grep -qF -- '-A ufw-before-input -p igmp -d 224.0.0.1 -j DROP' /etc/ufw/before.rules; then
        [ ! -f /etc/ufw/before.rules.bak.cachyos-setup ] && cp -a /etc/ufw/before.rules /etc/ufw/before.rules.bak.cachyos-setup
        echo "==> Silencing repetitive UFW IGMP 224.0.0.1 log spam in /etc/ufw/before.rules..."
        python3 - <<'PY'
from pathlib import Path

p = Path('/etc/ufw/before.rules')
text = p.read_text()
rule = '# silently drop router IGMP all-hosts multicast queries to prevent journal spam\n-A ufw-before-input -p igmp -d 224.0.0.1 -j DROP\n\nCOMMIT'
if '\nCOMMIT' in text:
    idx = text.rfind('\nCOMMIT')
    text = text[:idx] + '\n' + rule + text[idx + len('\nCOMMIT'):]
    p.write_text(text)
PY
        if command -v ufw >/dev/null 2>&1 && systemctl is-active --quiet ufw.service; then
            ufw reload >/dev/null || true
        fi
    fi
fi

# Persist TCP BBR + FQ + automatic Path MTU discovery (prevents stalls on campus/VPN networks with MTU < 1500)
echo "==> Ensuring /etc/sysctl.d/99-bbr.conf (BBR + FQ + tcp_mtu_probing=1)..."
cat <<'EOF' > /etc/sysctl.d/99-bbr.conf
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
net.ipv4.tcp_mtu_probing=1
EOF
sysctl --system >/dev/null 2>&1 || true

# Hardware-gated Realtek RTL8852AE (rtw89) stability fix (disables FW LPS & PCIe ASPM stalls on HP/AMD laptops)
if command -v lspci >/dev/null 2>&1 && lspci -nn | grep -qi '10ec:8852'; then
    echo "==> Applying Realtek RTL8852AE (rtw89) ASPM/LPS fix in /etc/modprobe.d/rtw89.conf..."
    cat <<'EOF' > /etc/modprobe.d/rtw89.conf
options rtw89_core disable_ps_mode=y
options rtw89_pci disable_aspm_l1=y disable_aspm_l1ss=y disable_clkreq=y
EOF
fi

# Set-and-forget Wi-Fi (NetworkManager + iwd backend: strong 5 GHz preference & powersave=2)
if command -v iwctl >/dev/null 2>&1 || [ -x /usr/lib/iwd/iwd ]; then
    echo "==> Configuring NetworkManager + iwd Set-and-Forget Wi-Fi..."
    install -d -m 755 /etc/NetworkManager/conf.d /etc/iwd
    cat <<'EOF' > /etc/NetworkManager/conf.d/wifi-backend.conf
[main]
iwd-config-path=auto

[device]
wifi.backend=iwd

[connection]
wifi.powersave=2
EOF
    cat <<'EOF' > /etc/iwd/main.conf
[General]
ControlPortOverNL80211=true

[Rank]
BandModifier5GHz=2.0
EOF
    systemctl disable wpa_supplicant.service 2>/dev/null || true
    systemctl enable iwd.service
fi

# ------------------------------------------------------------------------------
# 6. Optional 10/10 polish & legacy cleanup
# ------------------------------------------------------------------------------
if [ "$REMOVE_LY" = true ] && pacman -Q ly >/dev/null 2>&1; then
    if systemctl is-enabled greetd.service >/dev/null 2>&1 && pacman -Q noctalia-greeter >/dev/null 2>&1; then
        echo "==> Removing legacy ly display manager..."
        pacman -Rns --noconfirm ly
    else
        echo "==> Skipping ly removal: greetd/noctalia-greeter not confirmed enabled."
    fi
fi

if [ "$DOCKER_ONDEMAND" = true ] && systemctl list-unit-files docker.socket >/dev/null 2>&1; then
    echo "==> Switching Docker to on-demand socket activation (prevents CVAT from eating RAM at boot)..."
    systemctl disable docker.service 2>/dev/null || true
    systemctl enable docker.socket
fi

if [ "$INSTALL_LAZYDOCKER" = true ]; then
    echo "==> Installing lazydocker (lightweight terminal UI for Docker)..."
    pacman -S --needed --noconfirm lazydocker
fi

if [ "$REMOVE_SHELLY" = true ] && pacman -Q shelly >/dev/null 2>&1; then
    echo "==> Removing shelly..."
    pacman -Rns --noconfirm shelly
fi

if [ "$TRIM_PACCACHE" = true ]; then
    echo "==> Trimming pacman cache to keep 2 recent versions (-k2) and 0 uninstalled (-uk0)..."
    if [ -f /etc/conf.d/pacman-contrib ]; then
        if grep -q '^PACCACHE_ARGS=' /etc/conf.d/pacman-contrib; then
            sed -i -E 's/^PACCACHE_ARGS=.*/PACCACHE_ARGS="-k2"/' /etc/conf.d/pacman-contrib
        else
            printf '\nPACCACHE_ARGS="-k2"\n' >> /etc/conf.d/pacman-contrib
        fi
    fi
    if command -v paccache >/dev/null 2>&1; then
        paccache -rk2 || true
        paccache -ruk0 || true
    fi
fi

if [ "$ENABLE_ANANICY" = true ] && systemctl list-unit-files ananicy-cpp.service >/dev/null 2>&1; then
    echo "==> Enabling ananicy-cpp.service..."
    systemctl enable --now ananicy-cpp.service
fi

if [ "$ENABLE_BTRFS_SCRUB" = true ] && systemctl list-unit-files 'btrfs-scrub@.timer' >/dev/null 2>&1; then
    echo "==> Enabling monthly btrfs-scrub@-.timer..."
    systemctl enable --now btrfs-scrub@-.timer
fi

if [ "$REMOVE_ZSH" = true ]; then
    ZSH_TO_REMOVE=()
    for pkg in cachyos-zsh-config oh-my-zsh-git zsh-autosuggestions zsh-completions zsh-history-substring-search zsh-syntax-highlighting zsh-theme-powerlevel10k zsh; do
        if pacman -Q "$pkg" >/dev/null 2>&1; then
            ZSH_TO_REMOVE+=("$pkg")
        fi
    done
    if [ "${#ZSH_TO_REMOVE[@]}" -gt 0 ]; then
        echo "==> Removing unused Zsh stack: ${ZSH_TO_REMOVE[*]}"
        pacman -Rns --noconfirm "${ZSH_TO_REMOVE[@]}"
    fi
fi

if [ "$REMOVE_LABWC" = true ] && pacman -Q labwc >/dev/null 2>&1; then
    if pacman -Q umbriel >/dev/null 2>&1 && [ -f /usr/share/wayland-sessions/umbriel.desktop ]; then
        echo "==> Removing legacy labwc compositor..."
        pacman -Rns --noconfirm labwc
    else
        echo "==> Skipping labwc removal: umbriel session not verified installed."
    fi
fi

# ------------------------------------------------------------------------------
# 7. Summary & remaining manual pacnew files
# ------------------------------------------------------------------------------
echo ""
echo "=== Remaining .pacnew/.pacsave files in /etc (left untouched for manual review) ==="
find /etc -name '*.pacnew' -o -name '*.pacsave' 2>/dev/null | sort || true

echo ""
echo "Done! Next steps as normal user ($TARGET_USER):"
echo "  1. Reboot (or restart Noctalia) to activate noctalia-greeter and cachyos-recovery."
echo "  2. Once the new session starts, run: noctalia msg greeter-sync"
echo "     (Noctalia only detects newly installed noctalia-greeter on startup.)"
