"""Global hotkeys on every session.

X11 (and X11 games under XWayland): the key is grabbed from the X server while ReTweaks runs (x11keys.py).
Hyprland: Wayland apps can't grab keys, so ReTweaks adds a key binding to the user's Hyprland config that runs
`retweaks --crosshair` / `retweaks --clicker ...` (handled by the running copy) and reloads Hyprland.
  - Lua config (~/.config/hypr/user.lua, as on CyberDeck OS): hl.bind("F9", hl.dsp.exec_cmd("..."))
  - classic config (~/.config/hypr/hyprland.conf): bind = , F9, exec, ...
The lines sit between "ReTweaks" marker comments and are replaced or removed only there.
Other Wayland desktops: the user adds the shortcut in their desktop settings (the message says which command).
"""

import os
import re
from pathlib import Path

from . import distro
from ..util import run

HYPR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "hypr"
START, END = "ReTweaks hotkeys (managed by ReTweaks) start", "ReTweaks hotkeys end"


def mode():
    if distro.session() == "x11" or not os.environ.get("WAYLAND_DISPLAY"):
        return "x11"
    if distro.compositor() == "hyprland":
        return "hyprland"
    return "manual"


def _hypr_file():
    lua = HYPR / "user.lua"
    if lua.exists() or (HYPR / "hyprland.lua").exists():
        return lua, "lua"
    return HYPR / "hyprland.conf", "conf"


def _read_binds():
    """{name: (key, command)} currently written by ReTweaks."""
    f, kind = _hypr_file()
    try:
        txt = f.read_text(encoding="utf-8")
    except OSError:
        return {}
    m = re.search(re.escape(START) + r"(.*?)" + re.escape(END), txt, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        n = re.search(r"\[(\w+)\]", line)
        if kind == "lua":
            b = re.search(r'hl\.bind\("([^"]+)", hl\.dsp\.exec_cmd\("([^"]+)"\)\)', line)
        else:
            b = re.search(r"bind = , *([^,]+), *exec, *(.+?)\s*#", line)
        if n and b:
            out[n.group(1)] = (b.group(1).strip(), b.group(2).strip())
    return out


def _write_binds(binds):
    f, kind = _hypr_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        txt = f.read_text(encoding="utf-8")
    except OSError:
        txt = ""
    c = "--" if kind == "lua" else "#"
    txt = re.sub(r"\n?" + re.escape(c + " " + START) + r".*?" + re.escape(c + " " + END) + r"\n?", "\n", txt,
                 flags=re.S).rstrip("\n")
    if binds:
        lines = [f"{c} {START}"]
        for name, (key, cmd) in sorted(binds.items()):
            if kind == "lua":
                lines.append(f'hl.bind("{key}", hl.dsp.exec_cmd("{cmd}"))  -- [{name}]')
            else:
                lines.append(f"bind = , {key}, exec, {cmd}  # [{name}]")
        lines.append(f"{c} {END}")
        txt = (txt + "\n\n" if txt else "") + "\n".join(lines)
    f.write_text(txt + "\n", encoding="utf-8")
    rc, _, err = run(["hyprctl", "reload", "config-only"], timeout=10)
    return rc == 0, err.strip()


def set_bind(name, key, command):
    """Adds or replaces the Hyprland binding `name`. Returns (ok, message)."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", key) or not re.fullmatch(r"[a-z0-9 -]+", command):
        return False, "Invalid key or command."
    binds = _read_binds()
    f, _ = _hypr_file()
    if binds.get(name) == (key, command):
        return True, f"{key} is set in Hyprland ({f.name})."
    binds[name] = (key, command)
    ok, err = _write_binds(binds)
    return ok, (f"{key} is set in Hyprland ({f.name})." if ok else f"Saved in {f}, but Hyprland didn't reload: {err}")


def remove_bind(name):
    binds = _read_binds()
    if binds.pop(name, None) is not None:
        _write_binds(binds)


def bound_key(name):
    b = _read_binds().get(name)
    return b[0] if b else None
