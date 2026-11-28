"""Small shared helpers: paths, settings, running commands, the root helper and the activity log."""

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

APP_ID = "retweaks"
VERSION = "1.1.0"
BRAND = "ReTweaks"
HELPER = "/usr/libexec/retweaks/retweaks-helper"


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    p = Path(base) / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    p = Path(base) / APP_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def share_dir():
    """Read-only app data (gallery, icons). Installed at /usr/share/retweaks; the repo copy when run from source."""
    here = Path(__file__).resolve().parent.parent / "data"
    if here.is_dir():
        return here
    return Path("/usr/share/retweaks")


def write_json_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


class Settings:
    """~/.config/retweaks/config.json. Unknown keys are kept; a damaged file is copied aside, never overwritten."""

    DEFAULTS = {
        "theme": "Super Black",
        "accent": "",
        "temp_unit": "C",
        "language": "en",
        "welcome_done": False,
        "crosshair_hotkey": "F9",
        "crosshair_current": None,
        "crosshair_on_start": False,
        "volume_lock_output": None,
        "volume_lock_input": None,
        "autoclicker": {},
        "custom_themes": {},
        "program_rules": [],
        "game_mode_auto": False,
        "start_page": "dashboard",
        "update_auto_check": True,
    }

    def __init__(self, path=None):
        self.path = Path(path) if path else config_dir() / "config.json"
        self.data = {}
        self._lock = threading.Lock()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data = raw
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            try:
                shutil.copy2(self.path, str(self.path) + time.strftime(".bad-%Y%m%d-%H%M%S"))
            except OSError:
                pass

    def get(self, key, default=None):
        if key in self.data:
            return self.data[key]
        if default is not None:
            return default
        return self.DEFAULTS.get(key)

    def set(self, key, value):
        with self._lock:
            self.data[key] = value
            write_json_atomic(self.path, self.data)


_settings = None


def settings():
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def run(cmd, timeout=30, input=None, env=None):
    """Runs a command (list). Returns (returncode, stdout, stderr). A missing program returns 127."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=input,
                           env=env)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} is not installed."
    except subprocess.TimeoutExpired:
        return 124, "", f"{cmd[0]} took longer than {timeout} s."


def have(prog):
    return shutil.which(prog) is not None


def read(path, default=None):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def root(action, *args, timeout=600):
    """Runs one whitelisted action of the root helper through pkexec (polkit asks for the password).
    Returns (ok, message)."""
    if os.geteuid() == 0:
        cmd = [HELPER, action, *map(str, args)]
    else:
        cmd = ["pkexec", HELPER, action, *map(str, args)]
    rc, out, err = run(cmd, timeout=timeout)
    if os.geteuid() != 0 and rc in (126, 127) and not out:
        return False, "Cancelled: administrator permission was not given."
    msg = (out.strip() or err.strip())
    if rc != 0:
        return False, msg or f"Failed (exit code {rc})."
    return True, msg or "Done."


def human_bytes(n):
    if n is None:
        return "Unavailable"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def fmt_temp(c):
    if c is None:
        return "Unavailable"
    if settings().get("temp_unit") == "F":
        return f"{c * 9 / 5 + 32:.0f} °F"
    return f"{c:.0f} °C"


# ---------------------------------------------------------------- activity log
_activity_lock = threading.Lock()


def log_activity(text, ok=True):
    """Appends one line to ~/.local/share/retweaks/activity.log (Help & activity page)."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{'OK' if ok else 'FAIL'}\t{text}\n"
    with _activity_lock:
        try:
            p = data_dir() / "activity.log"
            if p.exists() and p.stat().st_size > 512 * 1024:
                os.replace(p, p.with_suffix(".log.1"))
            with open(p, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass


def read_activity(limit=300):
    try:
        lines = (data_dir() / "activity.log").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines[-limit:][::-1]:
        parts = ln.split("\t", 2)
        if len(parts) == 3:
            out.append(parts)
    return out
