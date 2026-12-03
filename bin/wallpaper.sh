#!/usr/bin/env bash
# Unified Wallhaven wallpaper manager for Noctalia & Umbriel.
# Usage: wallpaper.sh [boot|next|prev|info|refill|download-one]

set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/auto-wallpapers"
POOL_DIR="$CACHE_DIR/pool"
HISTORY_FILE="$CACHE_DIR/history.log"
POS_FILE="$CACHE_DIR/history.pos"
FETCH_LOCK="${XDG_RUNTIME_DIR:-/tmp}/wallpaper-fetch.lock"
CYCLE_LOCK="${XDG_RUNTIME_DIR:-/tmp}/wallpaper-cycle.lock"

mkdir -p "$CACHE_DIR" "$POOL_DIR"

API_KEY="${WALLHAVEN_API_KEY:-}"
if [ -n "$API_KEY" ]; then
    PURITY="111"
    API_PARAM="&apikey=$API_KEY"
else
    PURITY="110"
    API_PARAM=""
fi

# Category filter: 100 = General only (exclude anime & people)
CATEGORIES="${WALLHAVEN_CATEGORIES:-100}"

download_single_to() {
    local target_dir="$1"
    local max_attempts=3

    for ((attempt = 1; attempt <= max_attempts; attempt++)); do
        local page=$((RANDOM % 15 + 1))
        local api_url="https://wallhaven.cc/api/v1/search?sorting=toplist&topRange=1y&atleast=1600x900&ratios=16x9,16x10,21x9&categories=${CATEGORIES}&purity=${PURITY}&page=${page}${API_PARAM}"
        local response all_paths

        response=$(curl -s -f --max-time 8 "$api_url" || true)
        [ -n "$response" ] || { sleep 0.5; continue; }

        all_paths=$(printf '%s' "$response" | jq -r '.data[] | select(.favorites >= 100 and .file_size <= 20971520) | .path' 2>/dev/null || true)
        [ -n "$all_paths" ] || { sleep 0.5; continue; }

        local candidates=()
        while IFS= read -r url; do
            [ -z "$url" ] || [ "$url" = "null" ] && continue
            local name="${url##*/}"
            if [ ! -f "$CACHE_DIR/$name" ] && [ ! -f "$POOL_DIR/$name" ]; then
                candidates+=("$url")
            fi
        done <<< "$all_paths"

        if [ ${#candidates[@]} -gt 0 ]; then
            local chosen_idx=$((RANDOM % ${#candidates[@]}))
            local img_url="${candidates[$chosen_idx]}"
            local img_name="${img_url##*/}"
            local dest="$target_dir/$img_name"
            local tmp_dest="${dest}.tmp.$$"

            if curl -s -f --max-time 25 -o "$tmp_dest" "$img_url" && [ -s "$tmp_dest" ]; then
                mv "$tmp_dest" "$dest"
                printf '%s\n' "$dest"
                return 0
            fi
            rm -f "$tmp_dest"
        fi
        sleep 0.5
    done
    return 1
}

cleanup_cache() {
    local max_files="${WALLHAVEN_MAX_FILES:-30}"

    shopt -s nullglob
    local all_imgs=("$CACHE_DIR"/*.jpg "$CACHE_DIR"/*.png)
    shopt -u nullglob
    local count=${#all_imgs[@]}
    [ "$count" -le "$max_files" ] && return 0

    local current_img
    current_img=$(noctalia msg wallpaper-get 2>/dev/null || true)

    exec 201>"$CYCLE_LOCK"
    flock 201

    local to_remove=$((count - max_files))
    local removed=0
    local removed_files=()

    while IFS= read -r old_file; do
        [ "$removed" -ge "$to_remove" ] && break
        [ -z "$old_file" ] && continue
        [ "$old_file" = "$current_img" ] && continue
        rm -f "$old_file"
        removed_files+=("$old_file")
        removed=$((removed + 1))
    done < <(find "$CACHE_DIR" -maxdepth 1 -type f \( -iname "*.jpg" -o -iname "*.png" \) -printf "%T@ %p\n" 2>/dev/null | sort -n | cut -d' ' -f2- || true)

    if [ ${#removed_files[@]} -gt 0 ] && [ -f "$HISTORY_FILE" ]; then
        local tmp_pat tmp_hist
        tmp_pat=$(mktemp "${HISTORY_FILE}.pat.XXXXXX")
        tmp_hist=$(mktemp "${HISTORY_FILE}.tmp.XXXXXX")
        printf '%s\n' "${removed_files[@]}" > "$tmp_pat"
        grep -vxFf "$tmp_pat" "$HISTORY_FILE" > "$tmp_hist" || true
        mv -f "$tmp_hist" "$HISTORY_FILE"
        rm -f "$tmp_pat"
    fi

    if [ -f "$HISTORY_FILE" ] && [ -n "$current_img" ]; then
        local new_pos tmp_pos
        new_pos=$(grep -nxF "$current_img" "$HISTORY_FILE" | cut -d: -f1 | head -n 1 || true)
        if [ -n "$new_pos" ]; then
            tmp_pos=$(mktemp "${POS_FILE}.tmp.XXXXXX")
            printf '%s\n' "$new_pos" > "$tmp_pos"
            mv -f "$tmp_pos" "$POS_FILE"
        fi
    fi

    flock -u 201 2>/dev/null || true
    exec 201>&-
}

refill_pool() {
    (
        flock -n 200 || exit 0
        local target_count=5

        while true; do
            shopt -s nullglob
            local pool_files=("$POOL_DIR"/*.jpg "$POOL_DIR"/*.png)
            shopt -u nullglob
            [ "${#pool_files[@]}" -ge "$target_count" ] && break

            if ! download_single_to "$POOL_DIR" >/dev/null 2>&1; then
                sleep 2
                break
            fi
            sleep 0.5
        done

        cleanup_cache
    ) 200>"$FETCH_LOCK"
}

cycle_wallpaper() {
    local action="$1"

    exec 201>"$CYCLE_LOCK"
    flock 201 || exit 1

    if [ ! -s "$HISTORY_FILE" ]; then
        find "$CACHE_DIR" -maxdepth 1 -type f \( -iname "*.jpg" -o -iname "*.png" \) -printf "%T@ %p\n" 2>/dev/null \
            | sort -n | cut -d' ' -f2- > "$HISTORY_FILE" || true

        local init_total
        init_total=$(wc -l < "$HISTORY_FILE" 2>/dev/null || echo 0)
        if [ "$init_total" -gt 0 ]; then
            local current_img cur_line=""
            current_img=$(noctalia msg wallpaper-get 2>/dev/null || true)
            if [ -n "$current_img" ]; then
                cur_line=$(grep -nxF "$current_img" "$HISTORY_FILE" | cut -d: -f1 | head -n 1 || true)
            fi
            echo "${cur_line:-$init_total}" > "$POS_FILE"
        else
            echo "0" > "$POS_FILE"
        fi
    fi

    local total pos=""
    total=$(wc -l < "$HISTORY_FILE" 2>/dev/null || echo 0)
    read -r pos < "$POS_FILE" 2>/dev/null || pos=""
    if ! [[ "$pos" =~ ^[0-9]+$ ]] || [ "$pos" -lt 1 ]; then
        pos="$total"
    fi
    if [ "$pos" -gt "$total" ] && [ "$total" -gt 0 ]; then
        pos="$total"
    fi

    local target_wallpaper="" need_refill=false new_pos target_img

    if [ "$action" = "prev" ]; then
        new_pos=$((pos - 1))
        while [ "$new_pos" -ge 1 ]; do
            target_img=$(sed -n "${new_pos}p" "$HISTORY_FILE" || true)
            if [ -n "$target_img" ] && [ -f "$target_img" ]; then
                echo "$new_pos" > "$POS_FILE"
                target_wallpaper="$target_img"
                break
            fi
            new_pos=$((new_pos - 1))
        done
        if [ -z "$target_wallpaper" ]; then
            notify-send "Wallpaper" "Already at the oldest wallpaper." >/dev/null 2>&1 || true
        fi
    elif [ "$action" = "next" ]; then
        if [ "$pos" -lt "$total" ]; then
            new_pos=$((pos + 1))
            while [ "$new_pos" -le "$total" ]; do
                target_img=$(sed -n "${new_pos}p" "$HISTORY_FILE" || true)
                if [ -n "$target_img" ] && [ -f "$target_img" ]; then
                    echo "$new_pos" > "$POS_FILE"
                    target_wallpaper="$target_img"
                    break
                fi
                new_pos=$((new_pos + 1))
            done
        fi

        if [ -z "$target_wallpaper" ]; then
            shopt -s nullglob
            local pool_files=("$POOL_DIR"/*.jpg "$POOL_DIR"/*.png)
            shopt -u nullglob

            if [ ${#pool_files[@]} -gt 0 ]; then
                local new_img="${pool_files[0]}"
                local dest="$CACHE_DIR/${new_img##*/}"
                mv "$new_img" "$dest"
                echo "$dest" >> "$HISTORY_FILE"
                echo "$((total + 1))" > "$POS_FILE"
                target_wallpaper="$dest"
                need_refill=true
            else
                notify-send -a "Noctalia" -i preferences-desktop-wallpaper "Wallhaven" "Downloading new wallpaper..." -t 2500 >/dev/null 2>&1 || true
                local dest=""
                dest=$(download_single_to "$CACHE_DIR" 201>&- || true)
                if [ -n "$dest" ] && [ -f "$dest" ]; then
                    echo "$dest" >> "$HISTORY_FILE"
                    echo "$((total + 1))" > "$POS_FILE"
                    target_wallpaper="$dest"
                    need_refill=true
                else
                    local fallback_img=""
                    fallback_img=$(find "$CACHE_DIR" -maxdepth 1 -type f \( -iname "*.jpg" -o -iname "*.png" \) 2>/dev/null | shuf -n 1 || true)
                    [ -n "$fallback_img" ] && [ -f "$fallback_img" ] && target_wallpaper="$fallback_img"
                fi
            fi
        fi
    fi

    flock -u 201 2>/dev/null || true
    exec 201>&-

    if [ -n "$target_wallpaper" ]; then
        noctalia msg wallpaper-set "$target_wallpaper" >/dev/null 2>&1 || true
    fi

    if [ "$need_refill" = true ]; then
        "$0" refill >/dev/null 2>&1 &
    fi
}

cmd_boot() {
    local sock="${XDG_RUNTIME_DIR:-/run/user/$UID}/noctalia-${WAYLAND_DISPLAY:-wayland-0}.sock"
    for ((i = 1; i <= 30; i++)); do
        if [ -S "$sock" ] && noctalia msg status >/dev/null 2>&1; then
            break
        fi
        sleep 0.1
    done

    # Allow Noctalia's initial layer-shell surface to fully map before cycling
    sleep 1
    cycle_wallpaper next
}

cmd_info() {
    local current_img basename_img
    current_img=$(noctalia msg wallpaper-get 2>/dev/null || true)
    basename_img="${current_img##*/}"

    if [[ "$basename_img" =~ wallhaven-([a-zA-Z0-9]+) ]]; then
        xdg-open "https://wallhaven.cc/w/${BASH_REMATCH[1]}" >/dev/null 2>&1 &
    else
        notify-send "Wallpaper Source" "No online source found for this wallpaper." >/dev/null 2>&1 || true
    fi
}

case "${1:-boot}" in
    boot)         cmd_boot ;;
    next|prev)    cycle_wallpaper "$1" ;;
    info)         cmd_info ;;
    refill)       refill_pool ;;
    download-one) download_single_to "$CACHE_DIR" ;;
    *)
        echo "Usage: $(basename "$0") [boot|next|prev|info|refill|download-one]" >&2
        exit 1
        ;;
esac
