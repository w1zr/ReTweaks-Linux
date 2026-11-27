"""CPU benchmark, benchmark history and MangoHud FPS logs."""

import csv
import glob
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..util import config_dir, write_json_atomic

CPU_TEST = "sha256-1mb-v1"
SECONDS = 8


def _worker(seconds):
    block = os.urandom(1 << 20)
    end = time.perf_counter() + seconds
    n = 0
    while time.perf_counter() < end:
        hashlib.sha256(block).digest()
        n += 1
    return n


def cpu_benchmark(seconds=SECONDS):
    """Single-thread and all-thread SHA-256 throughput (MB/s). Real measured work, nothing estimated.
    hashlib releases the GIL for large buffers, so threads run truly in parallel (no extra processes)."""
    single = _worker(seconds) / seconds
    threads = os.cpu_count() or 1
    with ThreadPoolExecutor(threads) as ex:
        multi = sum(ex.map(_worker, [seconds] * threads)) / seconds
    return {"test": CPU_TEST, "single": round(single), "multi": round(multi), "threads": threads,
            "when": time.strftime("%Y-%m-%d %H:%M")}


def history_path():
    return config_dir() / "benchmarks.json"


def load_history():
    try:
        d = json.loads(history_path().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def add_history(entry):
    h = load_history()
    h.append(entry)
    write_json_atomic(history_path(), h[-50:])


# ---------------------------------------------------------------- MangoHud
MANGO_CONF = Path.home() / ".config" / "MangoHud" / "MangoHud.conf"
LOG_DIR = config_dir() / "fps_logs"
METRICS = [("fps", "FPS"), ("frametime", "Frame time"), ("frame_timing", "Frame time graph"),
           ("cpu_stats", "CPU load"), ("cpu_temp", "CPU temperature"), ("cpu_mhz", "CPU clock"),
           ("gpu_stats", "GPU load"), ("gpu_temp", "GPU temperature"), ("gpu_core_clock", "GPU clock"),
           ("gpu_power", "GPU power"), ("vram", "VRAM"), ("ram", "RAM"), ("gpu_name", "GPU name"),
           ("engine_version", "Graphics API"), ("time", "Clock"), ("fps_limit", "FPS limit")]
POSITIONS = ["top-left", "top-right", "bottom-left", "bottom-right", "top-center"]


def write_mango_conf(enabled, position="top-left", font_size=24, alpha=0.5):
    MANGO_CONF.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Written by ReTweaks (Benchmark page). Delete this file to go back to MangoHud's defaults.",
             "legacy_layout=false", f"position={position}", f"font_size={int(font_size)}",
             f"background_alpha={alpha}", "toggle_hud=Shift_R+F12", f"output_folder={LOG_DIR}",
             "toggle_logging=Shift_L+F2"]
    lines += [k for k in enabled]
    MANGO_CONF.write_text("\n".join(lines) + "\n")
    return MANGO_CONF


def read_mango_conf():
    try:
        txt = MANGO_CONF.read_text().splitlines()
    except OSError:
        return None
    return {l.split("=")[0].strip() for l in txt if l and not l.startswith("#")}


def latest_log(after=0):
    files = [f for f in glob.glob(str(LOG_DIR / "*.csv")) if not f.endswith("_summary.csv")
             and os.path.getmtime(f) >= after]
    return max(files, key=os.path.getmtime) if files else None


def parse_log(path):
    """Frame times from a MangoHud CSV log -> avg, 1 % low, 0.1 % low, fastest/slowest frame."""
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        rows = list(csv.reader(f))
    hi = next((i for i, r in enumerate(rows) if r and r[0].strip() == "fps"), None)
    if hi is None:
        raise ValueError("No frame data in that log.")
    col = rows[hi].index("frametime")
    ft = []
    for r in rows[hi + 1:]:
        try:
            v = float(r[col])
            if v > 0:
                ft.append(v)
        except (ValueError, IndexError):
            pass
    if len(ft) < 10:
        raise ValueError("The log has too few frames.")
    ft.sort(reverse=True)

    def low(pct):
        k = max(1, int(len(ft) * pct))
        return 1000 / (sum(ft[:k]) / k)
    return {"frames": len(ft), "avg": 1000 / (sum(ft) / len(ft)), "low1": low(0.01), "low01": low(0.001),
            "slowest_ms": ft[0], "fastest_ms": ft[-1], "file": os.path.basename(path)}


def fps_runs_path():
    return config_dir() / "fps_runs.json"


def load_runs():
    try:
        d = json.loads(fps_runs_path().read_text())
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def save_run(r):
    runs = load_runs()
    runs.append(r)
    write_json_atomic(fps_runs_path(), runs[-50:])
