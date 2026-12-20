#!/usr/bin/env bash
# ==============================================================================
# Optional CachyOS System Provisioning (Root-level configuration)
# Core (default): Noctalia Greeter (greetd) + gnome-keyring PAM + Polkit sync,
#                 systemd-oomd, pacman CheckSpace
# Opt-in flags:   --boot-polish, --hardware, --network, --all
#                 --trim-paccache, --enable-ananicy, --enable-btrfs-scrub
# ==============================================================================

set -euo pipefail

BOOT_POLISH=false
HARDWARE_FIXES=false
NETWORK_SETUP=false
TRIM_PACCACHE=false
ENABLE_ANANICY=false
ENABLE_BTRFS_SCRUB=false

for arg in "$@"; do
    case "$arg" in
        --boot-polish)        BOOT_POLISH=true ;;
        --hardware)           HARDWARE_FIXES=true ;;
        --network)            NETWORK_SETUP=true ;;
        --all)                BOOT_POLISH=true; HARDWARE_FIXES=true; NETWORK_SETUP=true ;;
        --trim-paccache)      TRIM_PACCACHE=true ;;
        --enable-ananicy)     ENABLE_ANANICY=true ;;
        --enable-btrfs-scrub) ENABLE_BTRFS_SCRUB=true ;;
        --help|-h)
            echo "Usage: sudo bash $0 [--boot-polish] [--hardware] [--network] [--all] [--trim-paccache] [--enable-ananicy] [--enable-btrfs-scrub]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            echo "Usage: sudo bash $0 [--boot-polish] [--hardware] [--network] [--all] [--trim-paccache] [--enable-ananicy] [--enable-btrfs-scrub]" >&2
            exit 1
            ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run this script as root: sudo bash $0" >&2
    exit 1
fi

TARGET_USER="${SUDO_USER:-$(logname 2>/dev/null || true)}"
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
    echo "ERROR: Cannot determine non-root target user (run via sudo)." >&2
    exit 1
fi
echo "==> Target user: $TARGET_USER"

# 1. Noctalia Greeter (greetd) + gnome-keyring PAM + Polkit sync
echo "==> Installing noctalia-greeter, greetd, cachyos-recovery, and xorg-xwayland..."
pacman -S --needed --noconfirm noctalia-greeter greetd cachyos-recovery xorg-xwayland

if [ ! -x /usr/bin/noctalia-greeter-session ]; then
    echo "ERROR: /usr/bin/noctalia-greeter-session not found; aborting display manager setup." >&2
    exit 1
fi

echo "==> Configuring greetd for noctalia-greeter..."
install -d -m 755 /etc/greetd
[ -f /etc/greetd/config.toml ] && [ ! -f /etc/greetd/config.toml.bak.cachyos-setup ] && cp -a /etc/greetd/config.toml /etc/greetd/config.toml.bak.cachyos-setup

cat > /etc/greetd/config.toml <<'EOF'
[terminal]
vt = 1

[default_session]
command = "/usr/bin/noctalia-greeter-session"
user = "greeter"
EOF

systemd-tmpfiles --create noctalia-greeter.conf 2>/dev/null || true
noctalia-greeter-apply-appearance --setup-system

if [ -f /etc/pam.d/greetd ]; then
    [ ! -f /etc/pam.d/greetd.bak.cachyos-setup ] && cp -a /etc/pam.d/greetd /etc/pam.d/greetd.bak.cachyos-setup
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
systemctl enable greetd.service

# 2. cachyos-recovery & systemd-oomd
echo "==> Enabling systemd-oomd.service..."
systemctl enable --now systemd-oomd.service

# 3. Pacman CheckSpace (always) & optional boot polish (--boot-polish)
if [ -f /etc/pacman.conf ] && grep -q '^[[:space:]]*#CheckSpace' /etc/pacman.conf; then
    [ ! -f /etc/pacman.conf.bak.cachyos-setup ] && cp -a /etc/pacman.conf /etc/pacman.conf.bak.cachyos-setup
    echo "==> Enabling CheckSpace in /etc/pacman.conf..."
    sed -i -E 's/^[[:space:]]*#CheckSpace/CheckSpace/' /etc/pacman.conf
fi

if [ "$BOOT_POLISH" = true ]; then
    if [ -f /boot/limine.conf ]; then
        [ ! -f /boot/limine.conf.bak.cachyos-setup ] && cp -a /boot/limine.conf /boot/limine.conf.bak.cachyos-setup
        if grep -qE '^[[:space:]]*timeout:' /boot/limine.conf; then
            echo "==> Setting Limine boot timeout to 2s..."
            sed -i -E 's/^[[:space:]]*timeout:[[:space:]]*[0-9]+/timeout: 2/' /boot/limine.conf
        fi
    fi

    if [ -f /etc/limine-snapper-sync.conf ] && ! grep -q '^EXCLUDE_SNAPSHOT_ENTRIES=' /etc/limine-snapper-sync.conf; then
        echo "==> Adding Windows* exclusion to /etc/limine-snapper-sync.conf..."
        printf '\nEXCLUDE_SNAPSHOT_ENTRIES="Windows*, windows*"\n' >> /etc/limine-snapper-sync.conf
    fi
fi

# 4. Optional hardware-gated fixes (--hardware)
if [ "$HARDWARE_FIXES" = true ]; then
    if systemctl list-unit-files nvidia-suspend.service >/dev/null 2>&1; then
        echo "==> Enabling NVIDIA suspend/hibernate/resume oneshot hooks..."
        systemctl enable nvidia-suspend.service nvidia-hibernate.service nvidia-resume.service
    fi

    if command -v lspci >/dev/null 2>&1 && lspci -nn | grep -qi '10ec:8852'; then
        echo "==> Applying Realtek RTL8852AE (rtw89) ASPM/LPS fix in /etc/modprobe.d/rtw89.conf..."
        cat <<'EOF' > /etc/modprobe.d/rtw89.conf
options rtw89_core disable_ps_mode=y
options rtw89_pci disable_aspm_l1=y disable_aspm_l1ss=y disable_clkreq=y
EOF
    fi
fi

# 5. Optional network & firewall provisioning (--network)
if [ "$NETWORK_SETUP" = true ]; then
    echo "==> Ensuring /etc/sysctl.d/99-bbr.conf (BBR + FQ + tcp_mtu_probing=1)..."
    cat <<'EOF' > /etc/sysctl.d/99-bbr.conf
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
net.ipv4.tcp_mtu_probing=1
EOF
    sysctl --system >/dev/null 2>&1 || true

    if command -v iwctl >/dev/null 2>&1 || [ -x /usr/lib/iwd/iwd ]; then
        echo "==> Configuring NetworkManager + iwd Set-and-Forget Wi-Fi..."
        install -d -m 755 /etc/NetworkManager/conf.d /etc/iwd
        [ -f /etc/NetworkManager/conf.d/wifi-backend.conf ] && [ ! -f /etc/NetworkManager/conf.d/wifi-backend.conf.bak.cachyos-setup ] && cp -a /etc/NetworkManager/conf.d/wifi-backend.conf /etc/NetworkManager/conf.d/wifi-backend.conf.bak.cachyos-setup
        cat <<'EOF' > /etc/NetworkManager/conf.d/wifi-backend.conf
[main]
iwd-config-path=auto

[device]
wifi.backend=iwd

[connection]
wifi.powersave=2
EOF
        [ -f /etc/iwd/main.conf ] && [ ! -f /etc/iwd/main.conf.bak.cachyos-setup ] && cp -a /etc/iwd/main.conf /etc/iwd/main.conf.bak.cachyos-setup
        cat <<'EOF' > /etc/iwd/main.conf
[General]
ControlPortOverNL80211=true

[Rank]
BandModifier5GHz=2.0
EOF
        systemctl disable wpa_supplicant.service 2>/dev/null || true
        systemctl enable iwd.service
    fi

    if [ -f /etc/ufw/before.rules ] && ! grep -qF -- '-A ufw-before-input -p igmp -d 224.0.0.1 -j DROP' /etc/ufw/before.rules; then
        [ ! -f /etc/ufw/before.rules.bak.cachyos-setup ] && cp -a /etc/ufw/before.rules /etc/ufw/before.rules.bak.cachyos-setup
        echo "==> Silencing repetitive UFW IGMP 224.0.0.1 log spam in /etc/ufw/before.rules..."
        python3 - <<'PY'
from pathlib import Path

p = Path('/etc/ufw/before.rules')
text = p.read_text()
rule = '# silently drop router IGMP all-hosts multicast queries to prevent journal spam\n-A ufw-before-input -p igmp -d 224.0.0.1 -j DROP\n\nCOMMIT'
filter_idx = text.find('*filter')
if filter_idx != -1:
    commit_idx = text.find('\nCOMMIT', filter_idx)
    if commit_idx != -1:
        text = text[:commit_idx] + '\n' + rule + text[commit_idx + len('\nCOMMIT'):]
        p.write_text(text)
PY
        if command -v ufw >/dev/null 2>&1 && systemctl is-active --quiet ufw.service; then
            ufw reload >/dev/null || true
        fi
    fi
fi

# 6. Optional maintenance
if [ "$TRIM_PACCACHE" = true ]; then
    echo "==> Trimming pacman cache (-k2 / -ruk0)..."
    if [ -f /etc/conf.d/pacman-contrib ]; then
        if grep -q '^PACCACHE_ARGS=' /etc/conf.d/pacman-contrib; then
            sed -i -E 's/^PACCACHE_ARGS=.*/PACCACHE_ARGS="-k2"/' /etc/conf.d/pacman-contrib
        else
            printf '\nPACCACHE_ARGS="-k2"\n' >> /etc/conf.d/pacman-contrib
        fi
    fi
    command -v paccache >/dev/null 2>&1 && { paccache -rk2 || true; paccache -ruk0 || true; }
fi

if [ "$ENABLE_ANANICY" = true ] && systemctl list-unit-files ananicy-cpp.service >/dev/null 2>&1; then
    echo "==> Enabling ananicy-cpp.service..."
    systemctl enable --now ananicy-cpp.service
fi

if [ "$ENABLE_BTRFS_SCRUB" = true ] && systemctl list-unit-files 'btrfs-scrub@.timer' >/dev/null 2>&1; then
    echo "==> Enabling monthly btrfs-scrub@-.timer..."
    systemctl enable --now btrfs-scrub@-.timer
fi

echo ""
echo "=== Remaining .pacnew/.pacsave files in /etc ==="
find /etc -name '*.pacnew' -o -name '*.pacsave' 2>/dev/null | sort || true

echo ""
echo "Done! Reboot to activate noctalia-greeter and cachyos-recovery, then run: noctalia msg greeter-sync"
