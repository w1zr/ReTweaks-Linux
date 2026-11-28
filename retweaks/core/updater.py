"""Update check against the ReTweaks-Linux releases on GitHub.

The check itself only reads public release data (https://api.github.com, no account, nothing sent but the
request). Installing runs the root helper's 'self-update' action, which downloads the release package again
as root, checks it against the release's SHA256SUMS and installs it with pacman.
"""
import json
import re
import time
import urllib.error
import urllib.request

from ..util import VERSION, settings

REPO = "w1zr/ReTweaks-Linux"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
DAY = 24 * 3600


def parse(v):
    """'v1.2.0' -> (1, 2, 0). Anything else -> None."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def latest(timeout=10):
    """The newest published release: {'version', 'name', 'notes', 'url', 'package'} (package may be None)."""
    req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                               "User-Agent": f"ReTweaks/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    tag = data.get("tag_name", "")
    if not parse(tag):
        raise ValueError(f"The newest release has an unexpected tag: {tag!r}")
    ver = tag.lstrip("v")
    pkg = None
    for a in data.get("assets") or []:
        if re.fullmatch(rf"retweaks-{re.escape(ver)}-\d+-any\.pkg\.tar\.zst", a.get("name", "")):
            pkg = a["name"]
    return {"version": ver, "name": data.get("name") or tag, "notes": (data.get("body") or "").strip(),
            "url": data.get("html_url") or RELEASES, "package": pkg}


def check(timeout=10):
    """Returns (release or None if up to date, message). Raises on network errors."""
    rel = latest(timeout)
    settings().set("update_last_check", int(time.time()))
    if parse(rel["version"]) > parse(VERSION):
        return rel, f"ReTweaks {rel['version']} is available (you have {VERSION})."
    return None, f"ReTweaks {VERSION} is the newest version."


def due():
    """True when automatic checks are on and the last one was more than a day ago."""
    s = settings()
    if s.get("update_auto_check") is False:
        return False
    return time.time() - (s.get("update_last_check") or 0) > DAY


def error_text(e):
    if isinstance(e, urllib.error.HTTPError):
        return f"GitHub answered {e.code} {e.reason}."
    if isinstance(e, urllib.error.URLError):
        return f"Couldn't reach GitHub: {e.reason}."
    return f"{type(e).__name__}: {e}"
