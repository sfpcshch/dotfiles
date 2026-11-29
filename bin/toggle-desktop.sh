#!/bin/sh
# Minimize all floating windows to show Desktop (or restore)
# Uses native Umbriel IPC when running under Umbriel; falls back to wtype on labwc
if [ -n "${UMBRIEL_SOCKET:-}" ] && command -v umbriel >/dev/null 2>&1; then
    exec umbriel msg workspace-toggle-show-desktop
elif command -v wtype >/dev/null 2>&1; then
    exec wtype -M logo -k d -m logo
fi
