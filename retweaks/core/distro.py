"""Which Linux family and session this is: Debian/Ubuntu (apt) or Arch (pacman); X11 or Wayland (Hyprland etc.)."""

import os
import shutil


def os_release():
    out = {}
    try:
        for line in open("/etc/os-release", encoding="utf-8"):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                out[k] = v.strip('"')
    except OSError:
        pass
    return out


def family():
    """'arch', 'debian' or 'other'."""
    r = os_release()
    ids = {r.get("ID", "")} | set(r.get("ID_LIKE", "").split())
    if "arch" in ids or shutil.which("pacman"):
        return "arch"
    if ids & {"debian", "ubuntu"} or shutil.which("apt-get"):
        return "debian"
    return "other"


def session():
    """'wayland' or 'x11'."""
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return "wayland"
    return "x11"


def compositor():
    """'hyprland', 'xfce', 'other'."""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if "XFCE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
        return "xfce"
    return "other"


def pkg_name(names):
    """Picks the package name for this family from {'debian': ..., 'arch': ...} or a plain list."""
    if isinstance(names, dict):
        return names.get(family()) or []
    return names
