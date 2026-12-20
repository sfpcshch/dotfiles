#!/usr/bin/env python3
"""Unified Wallhaven wallpaper manager for Noctalia & Umbriel."""

import fcntl
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "auto-wallpapers"
POOL_DIR = CACHE_DIR / "pool"
HISTORY_FILE = CACHE_DIR / "history.log"
POS_FILE = CACHE_DIR / "history.pos"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
FETCH_LOCK = RUNTIME_DIR / "wallpaper-fetch.lock"
CYCLE_LOCK = RUNTIME_DIR / "wallpaper-cycle.lock"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def run_quiet(cmd: list[str], capture: bool = False) -> str:
    res = subprocess.run(cmd, stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
    return res.stdout.strip() if capture and res.returncode == 0 else ""


def notify(title: str, body: str, icon: str = "", timeout_ms: int = 0) -> None:
    cmd = ["notify-send"]
    if icon:
        cmd += ["-a", "Noctalia", "-i", icon]
    cmd += [title, body]
    if timeout_ms > 0:
        cmd += ["-t", str(timeout_ms)]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def list_images(directory: Path) -> list[Path]:
    return [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]


def write_atomic(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def download_single_to(target_dir: Path) -> Path | None:
    import json
    import urllib.request

    api_key = os.environ.get("WALLHAVEN_API_KEY", "")
    purity = os.environ.get("WALLHAVEN_PURITY") or ("111" if api_key else "110")
    api_param = f"&apikey={api_key}" if api_key else ""
    categories = os.environ.get("WALLHAVEN_CATEGORIES", "100")
    headers = {"User-Agent": "Mozilla/5.0"}

    for _ in range(3):
        page = random.randint(1, 15)
        api_url = (
            f"https://wallhaven.cc/api/v1/search?sorting=toplist&topRange=1y"
            f"&atleast=1600x900&ratios=16x9,16x10,21x9&categories={categories}"
            f"&purity={purity}&page={page}{api_param}"
        )
        try:
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            time.sleep(0.5)
            continue

        candidates = [
            item["path"]
            for item in data.get("data", [])
            if item.get("favorites", 0) >= 100
            and item.get("file_size", 0) <= 20971520
            and isinstance(item.get("path"), str)
            and not (CACHE_DIR / Path(item["path"]).name).exists()
            and not (POOL_DIR / Path(item["path"]).name).exists()
        ]
        if candidates:
            img_url = random.choice(candidates)
            dest = target_dir / Path(img_url).name
            tmp_dest = target_dir / f"{dest.name}.tmp.{os.getpid()}"
            try:
                req = urllib.request.Request(img_url, headers=headers)
                with urllib.request.urlopen(req, timeout=25) as resp:
                    payload = resp.read()
                if payload:
                    tmp_dest.write_bytes(payload)
                    tmp_dest.replace(dest)
                    return dest
            except Exception:
                tmp_dest.unlink(missing_ok=True)
        time.sleep(0.5)
    return None


def cleanup_cache() -> None:
    max_files = int(os.environ.get("WALLHAVEN_MAX_FILES", "30"))
    all_imgs = list_images(CACHE_DIR)
    if len(all_imgs) <= max_files:
        return

    current_img = run_quiet(["noctalia", "msg", "wallpaper-get"], capture=True)
    with CYCLE_LOCK.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        to_remove = len(all_imgs) - max_files
        removed_set: set[str] = set()
        for old_file in sorted(all_imgs, key=lambda p: p.stat().st_mtime):
            if len(removed_set) >= to_remove:
                break
            if str(old_file) == current_img:
                continue
            old_file.unlink(missing_ok=True)
            removed_set.add(str(old_file))

        if removed_set and HISTORY_FILE.exists():
            kept = [l for l in HISTORY_FILE.read_text(encoding="utf-8").splitlines() if l and l not in removed_set]
            write_atomic(HISTORY_FILE, ("\n".join(kept) + "\n") if kept else "")
            if current_img in kept:
                write_atomic(POS_FILE, f"{kept.index(current_img) + 1}\n")


def cmd_refill() -> None:
    with FETCH_LOCK.open("a+", encoding="utf-8") as lock_fh:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while len(list_images(POOL_DIR)) < 5:
            if not download_single_to(POOL_DIR):
                time.sleep(2)
                break
            time.sleep(0.5)
        cleanup_cache()


def _apply_wallpaper_and_commit(
    target: Path,
    lines: list[str],
    new_pos: int | None,
    append_history: Path | None,
    promoted_from_pool: Path | None,
) -> bool:
    res = subprocess.run(
        ["noctalia", "msg", "wallpaper-set", str(target)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if res.returncode == 0:
        if append_history is not None:
            updated = list(lines)
            updated.append(str(append_history))
            write_atomic(HISTORY_FILE, "\n".join(updated) + "\n")
            write_atomic(POS_FILE, f"{len(updated)}\n")
        elif new_pos is not None:
            write_atomic(POS_FILE, f"{new_pos}\n")
        return True
    if promoted_from_pool is not None and target.is_file():
        target.rename(promoted_from_pool)
    return False


def _choose_local_fallback(lines: list[str]) -> tuple[Path | None, int | None, Path | None]:
    current_img = run_quiet(["noctalia", "msg", "wallpaper-get"], capture=True)
    if current_img and Path(current_img).is_file():
        return None, None, None
    existing = list_images(CACHE_DIR)
    if not existing:
        return None, None, None
    chosen = random.choice(existing)
    chosen_str = str(chosen)
    if chosen_str in lines:
        return chosen, lines.index(chosen_str) + 1, None
    return chosen, None, chosen


def cycle_wallpaper(action: str, allow_sync_download: bool = True) -> None:
    need_refill = False

    with CYCLE_LOCK.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)

        if not HISTORY_FILE.exists() or HISTORY_FILE.stat().st_size == 0:
            imgs = sorted(list_images(CACHE_DIR), key=lambda p: p.stat().st_mtime)
            init_lines = [str(p) for p in imgs]
            write_atomic(HISTORY_FILE, ("\n".join(init_lines) + "\n") if init_lines else "")
            if init_lines:
                current_img = run_quiet(["noctalia", "msg", "wallpaper-get"], capture=True)
                pos = init_lines.index(current_img) + 1 if current_img in init_lines else len(init_lines)
            else:
                pos = 0
            write_atomic(POS_FILE, f"{pos}\n")

        lines = [l for l in HISTORY_FILE.read_text(encoding="utf-8").splitlines() if l]
        total = len(lines)
        raw_pos = POS_FILE.read_text(encoding="utf-8").strip() if POS_FILE.exists() else ""
        pos = int(raw_pos) if raw_pos.isdigit() and int(raw_pos) >= 1 else total
        if total > 0 and pos > total:
            pos = total

        target: Path | None = None
        new_pos: int | None = None
        append_history: Path | None = None
        promoted_from_pool: Path | None = None

        if action == "prev":
            for idx in range(pos - 1, 0, -1):
                candidate = Path(lines[idx - 1])
                if candidate.is_file():
                    new_pos = idx
                    target = candidate
                    break
            if not target:
                notify("Wallpaper", "Already at the oldest wallpaper.")

        elif action == "next":
            for idx in range(pos + 1, total + 1):
                candidate = Path(lines[idx - 1])
                if candidate.is_file():
                    new_pos = idx
                    target = candidate
                    break

            if not target:
                pool_files = sorted(list_images(POOL_DIR))
                if pool_files:
                    promoted_from_pool = pool_files[0]
                    dest = CACHE_DIR / promoted_from_pool.name
                    promoted_from_pool.rename(dest)
                    target = dest
                    append_history = dest
                    need_refill = True
                elif not allow_sync_download:
                    target, new_pos, append_history = _choose_local_fallback(lines)
                    need_refill = True
                else:
                    notify("Wallhaven", "Downloading new wallpaper...", icon="preferences-desktop-wallpaper", timeout_ms=2500)
                    fcntl.flock(lock_fh, fcntl.LOCK_UN)
                    dest = download_single_to(CACHE_DIR)
                    fcntl.flock(lock_fh, fcntl.LOCK_EX)
                    # Reload history/pos in case another command ran during network download.
                    lines = (
                        [l for l in HISTORY_FILE.read_text(encoding="utf-8").splitlines() if l]
                        if HISTORY_FILE.exists()
                        else []
                    )
                    if dest and dest.is_file():
                        target = dest
                        append_history = dest
                        need_refill = True
                    else:
                        target, new_pos, append_history = _choose_local_fallback(lines)
                        if target is None:
                            notify("Wallhaven", "Wallhaven unreachable — keeping current wallpaper.")

        if target is not None:
            _apply_wallpaper_and_commit(target, lines, new_pos, append_history, promoted_from_pool)

    if need_refill:
        subprocess.Popen([str(Path(__file__).resolve()), "refill"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def cmd_boot() -> None:
    uid = os.getuid()
    display = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    sock = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}") / f"noctalia-{display}.sock"
    for _ in range(30):
        if sock.is_socket() and subprocess.run(["noctalia", "msg", "status"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(0.1)
    time.sleep(1)
    cycle_wallpaper("next", allow_sync_download=False)


def cmd_info() -> None:
    current_img = run_quiet(["noctalia", "msg", "wallpaper-get"], capture=True)
    m = re.search(r"wallhaven-([a-zA-Z0-9]+)", Path(current_img).name)
    if m:
        subprocess.Popen(["xdg-open", f"https://wallhaven.cc/w/{m.group(1)}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        notify("Wallpaper Source", "No online source found for this wallpaper.")


def main() -> int:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    POOL_DIR.mkdir(parents=True, exist_ok=True)

    cmd = sys.argv[1] if len(sys.argv) > 1 else "boot"
    if cmd == "boot":
        cmd_boot()
    elif cmd in ("next", "prev"):
        cycle_wallpaper(cmd)
    elif cmd == "info":
        cmd_info()
    elif cmd == "refill":
        cmd_refill()
    elif cmd == "download-one":
        dest = download_single_to(CACHE_DIR)
        if dest:
            print(dest)
    else:
        print(f"Usage: {Path(sys.argv[0]).name} [boot|next|prev|info|refill|download-one]", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
