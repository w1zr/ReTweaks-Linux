"""Linux tweaks with real state, exact undo and presets.

Every tweak reads the current state from the system. Before the first change the original value is saved in
~/.config/retweaks/tweak_backups.json, and Undo puts exactly that back. Root changes go through the helper
(pkexec); desktop changes use xfconf-query as the user.
"""

import json
import os
import re
import shutil
from pathlib import Path

from ..util import config_dir, log_activity, read, root, run, write_json_atomic

BACKUP = "tweak_backups.json"
CATEGORIES = ["Performance", "Gaming", "Network", "Privacy", "Interface", "Services", "Maintenance"]


def _x(channel, prop, typ, value):
    return {"channel": channel, "prop": prop, "type": typ, "value": value}


# kind: sysctl | unit | xfconf | governor | file | gtk | oneshot
TWEAKS = [
    # ---- Performance
    dict(id="cpu_performance", name="CPU governor: performance", cat="Performance", risk="Medium",
         kind="governor", value="performance",
         desc="Keeps the CPU at its highest clock instead of scaling down when idle. More heat and power use. "
              "Kept after restart (/etc/tmpfiles.d/retweaks-governor.conf)."),
    dict(id="dirty_ratio", name="Smoother disk writes", cat="Performance", risk="Safe", kind="sysctl",
         keys={"vm.dirty_background_ratio": "5", "vm.dirty_ratio": "10"},
         desc="Writes cached data to disk sooner and in smaller batches, so big copies cause fewer stalls."),
    dict(id="compositor_off", name="Turn off window effects (compositor)", cat="Performance", risk="Safe",
         kind="xfconf", props=[_x("xfwm4", "/general/use_compositing", "bool", "false")],
         desc="Stops xfwm4 compositing (shadows, transparency). Frees GPU time on weak graphics. "
              "The crosshair overlay needs the compositor, so it won't show while this is on."),
    dict(id="shadows_off", name="No window and menu shadows", cat="Performance", risk="Safe", kind="xfconf",
         props=[_x("xfwm4", "/general/show_frame_shadow", "bool", "false"),
                _x("xfwm4", "/general/show_popup_shadow", "bool", "false")],
         desc="Removes drop shadows under windows and menus (less drawing work)."),
    dict(id="vfs_cache", name="Keep folder lookups cached", cat="Performance", risk="Safe", kind="sysctl",
         keys={"vm.vfs_cache_pressure": "50"},
         desc="The kernel keeps file and folder lookups in memory longer (snappier file browsing)."),
    # ---- Gaming
    dict(id="max_map_count", name="Raise memory map limit for games", cat="Gaming", risk="Safe", kind="sysctl",
         keys={"vm.max_map_count": "2147483642"},
         desc="Some games (and Proton titles) crash when they hit the default memory map limit. This uses the "
              "same value as SteamOS."),
    dict(id="nmi_watchdog", name="Turn off the NMI watchdog", cat="Gaming", risk="Safe", kind="sysctl",
         keys={"kernel.nmi_watchdog": "0"},
         desc="Stops a periodic kernel lockup check. Saves a little CPU time and power."),
    dict(id="split_lock", name="No split-lock slowdown", cat="Gaming", risk="Medium", kind="sysctl",
         keys={"kernel.split_lock_mitigate": "0"},
         desc="Recent kernels deliberately slow programs that use split locks; some Windows games under Proton "
              "do. Only on CPUs that report split locks."),
    dict(id="autogroup", name="Group tasks for responsiveness", cat="Gaming", risk="Safe", kind="sysctl",
         keys={"kernel.sched_autogroup_enabled": "1"},
         desc="The scheduler shares CPU time per session, so a big background job can't starve your game."),
    # ---- Network
    dict(id="bbr", name="BBR congestion control", cat="Network", risk="Safe", kind="sysctl",
         keys={"net.core.default_qdisc": "fq", "net.ipv4.tcp_congestion_control": "bbr"},
         desc="Google's BBR TCP algorithm with the fq queue: steadier speeds and lower delay on busy links."),
    dict(id="tcp_fastopen", name="TCP Fast Open", cat="Network", risk="Safe", kind="sysctl",
         keys={"net.ipv4.tcp_fastopen": "3"},
         desc="Saves one round trip when reconnecting to servers that support it."),
    dict(id="flush_dns", name="Flush the DNS cache", cat="Network", risk="Safe", kind="oneshot",
         action=["flush-dns"], desc="Clears systemd-resolved's cache (fixes stale website addresses)."),
    # ---- Privacy
    dict(id="recent_files", name="Don't remember recent files", cat="Privacy", risk="Safe", kind="gtk",
         key="gtk-recent-files-enabled", value="false",
         desc="Apps stop recording the files you open (GTK recent files list)."),
    dict(id="motd_news", name="No Ubuntu news in the terminal", cat="Privacy", risk="Safe", kind="file",
         file="motd-news-off", units=["motd-news.timer"],
         desc="Stops the daily download of Canonical's message-of-the-day news."),
    dict(id="coredump", name="Don't keep crash dumps", cat="Privacy", risk="Safe", kind="file",
         file="coredump-off", desc="Crashed programs' memory isn't saved to disk (it can contain private data)."),
    dict(id="apport", name="Turn off crash reporting", cat="Privacy", risk="Safe", kind="unit",
         units=["apport.service", "whoopsie.service", "kerneloops.service"],
         desc="Stops Ubuntu's crash report services where they're installed."),
    # ---- Interface
    dict(id="show_hidden", name="Show hidden files in Thunar", cat="Interface", risk="Safe", kind="xfconf",
         props=[_x("thunar", "/last-show-hidden", "bool", "true")], desc="Shows dotfiles and hidden folders."),
    dict(id="numlock", name="Num Lock on at login", cat="Interface", risk="Safe", kind="xfconf",
         props=[_x("keyboards", "/Default/RestoreNumlock", "bool", "true"),
                _x("keyboards", "/Default/Numlock", "bool", "true")],
         desc="Turns Num Lock on when you sign in."),
    dict(id="no_animations", name="Faster window switching", cat="Interface", risk="Safe", kind="xfconf",
         props=[_x("xfwm4", "/general/box_move", "bool", "false"),
                _x("xfwm4", "/general/zoom_desktop", "bool", "false")],
         desc="Keeps full window contents while moving and turns off desktop zoom on Alt+scroll."),
    # ---- Services
    dict(id="bluetooth_off", name="Turn off Bluetooth service", cat="Services", risk="Medium", kind="unit",
         units=["bluetooth.service"], desc="Only if you don't use Bluetooth devices."),
    dict(id="printing_off", name="Turn off printing services", cat="Services", risk="Medium", kind="unit",
         units=["cups.service", "cups-browsed.service"], desc="Only if you never print."),
    dict(id="avahi_off", name="Turn off network discovery (Avahi)", cat="Services", risk="Medium", kind="unit",
         units=["avahi-daemon.service", "avahi-daemon.socket"],
         desc="Stops .local name discovery and printer/share browsing on the network."),
    dict(id="modem_off", name="Turn off ModemManager", cat="Services", risk="Safe", kind="unit",
         units=["ModemManager.service"], desc="Only needed for mobile broadband modems."),
    dict(id="mandb_timer", name="Stop daily manual-page indexing", cat="Services", risk="Safe", kind="unit",
         units=["man-db.timer"], desc="Stops a daily background job that rebuilds the man page index."),
    dict(id="apt_timers", name="No automatic update checks", cat="Services", risk="Advanced", kind="unit",
         units=["apt-daily.timer", "apt-daily-upgrade.timer"],
         desc="Stops background package downloads. You must check for updates yourself (Health page)."),
    # ---- Maintenance
    dict(id="journal_cap", name="Limit the system log to 200 MB", cat="Maintenance", risk="Safe", kind="file",
         file="journal-cap", desc="Keeps journald from using up to 4 GB of disk."),
    dict(id="journal_vacuum", name="Trim the system log now", cat="Maintenance", risk="Safe", kind="oneshot",
         action=["journal-vacuum"], desc="Deletes old journal files down to 100 MB."),
    dict(id="apt_clean", name="Clean the package cache", cat="Maintenance", risk="Safe", kind="oneshot",
         action=["pkg-clean"], desc="Deletes cached package downloads (apt: all; pacman: versions no longer installed)."),
    dict(id="autoremove", name="Remove unused packages", cat="Maintenance", risk="Medium", kind="oneshot",
         action=["pkg-autoremove"], desc="Removes packages nothing needs any more (apt autoremove / pacman orphans)."),
    dict(id="thumbnails", name="Clear thumbnail cache", cat="Maintenance", risk="Safe", kind="oneshot",
         user_action="thumbnails", desc="Deletes ~/.cache/thumbnails (rebuilt when needed)."),
    dict(id="fstrim", name="TRIM SSDs now", cat="Maintenance", risk="Safe", kind="oneshot", action=["fstrim"],
         desc="Tells SSDs which blocks are free (fstrim -av). Does nothing on hard drives."),
    dict(id="pkg_repair", name="Repair packages", cat="Maintenance", risk="Safe", kind="oneshot",
         action=["pkg-repair"], desc="Checks the package database and finishes interrupted installs (dpkg/apt; pacman -Dk on Arch)."),
]
BY_ID = {t["id"]: t for t in TWEAKS}

PRESETS = {
    "maxfps": ("MAX FPS", ["cpu_performance", "dirty_ratio", "shadows_off", "max_map_count", "nmi_watchdog",
                           "split_lock", "autogroup", "bbr", "tcp_fastopen", "mandb_timer", "thumbnails"]),
    "esports": ("ESPORTS EXTREME", ["cpu_performance", "dirty_ratio", "shadows_off", "compositor_off",
                                    "max_map_count", "nmi_watchdog", "split_lock", "autogroup", "bbr",
                                    "tcp_fastopen", "flush_dns", "mandb_timer", "bluetooth_off", "avahi_off",
                                    "modem_off", "thumbnails"]),
    "balanced": ("BALANCED", ["dirty_ratio", "max_map_count", "autogroup", "bbr", "tcp_fastopen",
                              "recent_files", "motd_news", "mandb_timer", "journal_cap", "thumbnails",
                              "show_hidden"]),
    "streamer": ("STREAMER / CREATOR", ["cpu_performance", "dirty_ratio", "max_map_count", "autogroup", "bbr",
                                        "tcp_fastopen", "mandb_timer", "journal_cap", "thumbnails"]),
    "lowend": ("LOW-END / OLD PC", ["compositor_off", "shadows_off", "vfs_cache", "dirty_ratio", "autogroup",
                                    "mandb_timer", "modem_off", "avahi_off", "printing_off", "journal_cap",
                                    "motd_news", "thumbnails", "apt_clean"]),
    "laptop": ("LAPTOP / BATTERY", ["nmi_watchdog", "shadows_off", "mandb_timer", "modem_off", "journal_cap",
                                    "recent_files", "motd_news", "thumbnails"]),
    "privacy": ("PRIVACY LOCKDOWN", ["recent_files", "motd_news", "coredump", "apport"]),
    "clean": ("CLEAN & REPAIR", ["flush_dns", "journal_vacuum", "apt_clean", "thumbnails", "pkg_repair"]),
    "allsafe": ("ALL SAFE", [t["id"] for t in TWEAKS if t["risk"] == "Safe" and t["kind"] != "oneshot"]),
}


# ---------------------------------------------------------------- backups
def _backups():
    try:
        return json.loads((config_dir() / BACKUP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_backups(b):
    write_json_atomic(config_dir() / BACKUP, b)


# ---------------------------------------------------------------- readers
def _sysctl(key):
    return read("/proc/sys/" + key.replace(".", "/"))


def _xf_get(channel, prop):
    rc, out, _ = run(["xfconf-query", "-c", channel, "-p", prop], timeout=5)
    return out.strip() if rc == 0 else None


def _xf_set(channel, prop, typ, value):
    rc, _, err = run(["xfconf-query", "-c", channel, "-p", prop, "-n", "-t", typ, "-s", value], timeout=5)
    if rc != 0:
        rc, _, err = run(["xfconf-query", "-c", channel, "-p", prop, "-s", value], timeout=5)
    return rc == 0, err.strip()


def _xf_reset(channel, prop):
    run(["xfconf-query", "-c", channel, "-p", prop, "-r"], timeout=5)


def _unit_state(unit):
    rc, out, _ = run(["systemctl", "is-enabled", unit], timeout=5)
    s = out.strip()
    if not s or "No such file" in s or rc == 4 or s == "not-found":
        return None
    return s


def _governors():
    cur = read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    avail = (read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors") or "").split()
    return cur, avail


def _gtk_ini():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "gtk-3.0" / "settings.ini"


def _gtk_get(key):
    try:
        for line in _gtk_ini().read_text().splitlines():
            if line.split("=")[0].strip() == key:
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return None


def _gtk_set(key, value):
    p = _gtk_ini()
    lines = p.read_text().splitlines() if p.exists() else []
    lines = [l for l in lines if l.split("=")[0].strip() != key]
    if value is not None:
        if "[Settings]" not in lines:
            lines.insert(0, "[Settings]")
        lines.insert(lines.index("[Settings]") + 1, f"{key}={value}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")


FILE_PATHS = {"journal-cap": "/etc/systemd/journald.conf.d/98-retweaks.conf",
              "coredump-off": "/etc/systemd/coredump.conf.d/98-retweaks.conf",
              "motd-news-off": "/etc/default/motd-news"}


def state(t):
    """'on' | 'off' | 'unavailable' (with a reason) for a tweak. One-shots return 'action'."""
    k = t["kind"]
    if k == "oneshot":
        if t.get("action") == ["fstrim"] and not shutil.which("fstrim"):
            return "unavailable", "fstrim isn't installed."
        return "action", ""
    if k == "sysctl":
        vals = {key: _sysctl(key) for key in t["keys"]}
        if any(v is None for v in vals.values()):
            return "unavailable", "This kernel doesn't have that setting."
        return ("on" if all(vals[key] == want for key, want in t["keys"].items()) else "off"), ""
    if k == "xfconf":
        if not shutil.which("xfconf-query"):
            return "unavailable", "xfconf isn't available."
        return ("on" if all(_xf_get(p["channel"], p["prop"]) == p["value"] for p in t["props"]) else "off"), ""
    if k == "unit":
        st = [s for s in (_unit_state(u) for u in t["units"]) if s is not None]
        if not st:
            return "unavailable", "Not installed on this system."
        return ("on" if all(s in ("disabled", "masked") for s in st) else "off"), ""
    if k == "governor":
        cur, avail = _governors()
        if not cur:
            return "unavailable", "No CPU frequency control on this machine (common in virtual machines)."
        if t["value"] not in avail:
            return "unavailable", f"The '{t['value']}' governor isn't offered by this CPU driver."
        return ("on" if cur == t["value"] else "off"), ""
    if k == "gtk":
        return ("on" if _gtk_get(t["key"]) == t["value"] else "off"), ""
    if k == "file":
        path = FILE_PATHS[t["file"]]
        if t["file"] == "motd-news-off":
            txt = read(path)
            if txt is None:
                return "unavailable", "motd-news isn't installed."
            return ("on" if re.search(r"(?m)^ENABLED=0", txt) else "off"), ""
        return ("on" if os.path.exists(path) else "off"), ""
    return "unavailable", "Unknown tweak."


# ---------------------------------------------------------------- apply / undo
def apply(t):
    """Applies one tweak. Returns (ok, message)."""
    st, why = state(t)
    if st == "unavailable":
        return False, f"{t['name']}: unavailable. {why}"
    if st == "on":
        return True, f"{t['name']}: already on."
    k, b = t["kind"], _backups()
    msgs = []
    if k == "oneshot":
        if t.get("user_action") == "thumbnails":
            p = Path.home() / ".cache" / "thumbnails"
            size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0
            shutil.rmtree(p, ignore_errors=True)
            ok, msg = True, f"Thumbnail cache cleared ({size / 1048576:.1f} MB)."
        else:
            ok, msg = root(*t["action"])
        log_activity(f"{t['name']}: {msg}", ok)
        return ok, msg
    orig = {}
    if k == "sysctl":
        for key, want in t["keys"].items():
            orig[key] = _sysctl(key)
            ok, msg = root("sysctl-set", key, want)
            if not ok:
                return _fail(t, msg)
            msgs.append(msg)
    elif k == "xfconf":
        for p in t["props"]:
            orig[p["channel"] + p["prop"]] = _xf_get(p["channel"], p["prop"])
            ok, msg = _xf_set(p["channel"], p["prop"], p["type"], p["value"])
            if not ok:
                return _fail(t, msg or "xfconf-query failed.")
    elif k == "unit":
        for u in t["units"]:
            s = _unit_state(u)
            if s is None or s in ("disabled", "masked", "static"):
                continue
            orig[u] = s
            ok, msg = root("unit-disable", u)
            if not ok:
                return _fail(t, msg)
            msgs.append(msg)
    elif k == "governor":
        orig["governor"] = _governors()[0]
        ok, msg = root("governor", t["value"], "persist")
        if not ok:
            return _fail(t, msg)
        msgs.append(msg)
    elif k == "gtk":
        orig[t["key"]] = _gtk_get(t["key"])
        _gtk_set(t["key"], t["value"])
    elif k == "file":
        ok, msg = root("file", t["file"], "on")
        if not ok:
            return _fail(t, msg)
        msgs.append(msg)
        for u in t.get("units", []):
            if _unit_state(u) == "enabled":
                orig[u] = "enabled"
                root("unit-disable", u)
    if t["id"] not in b:                     # keep the very first original
        b[t["id"]] = orig
        _save_backups(b)
    log_activity(f"Applied {t['name']}")
    return True, f"{t['name']}: on." + (" " + "; ".join(msgs) if msgs else "")


def _fail(t, msg):
    log_activity(f"{t['name']}: {msg}", False)
    return False, f"{t['name']}: {msg}"


def undo(t):
    """Puts back the exact values saved before the first change."""
    if t["kind"] == "oneshot":
        return False, f"{t['name']} is a one-time action; there's nothing to undo."
    b = _backups()
    orig = b.get(t["id"])
    if orig is None:
        st, _ = state(t)
        if st != "on":
            return True, f"{t['name']}: nothing to undo."
        orig = {}
    k = t["kind"]
    if k == "sysctl":
        for key in t["keys"]:
            ok, msg = root("sysctl-unset", key, *([orig[key]] if orig.get(key) else []))
            if not ok:
                return _fail(t, msg)
    elif k == "xfconf":
        for p in t["props"]:
            o = orig.get(p["channel"] + p["prop"])
            if o is None:
                _xf_reset(p["channel"], p["prop"])
            else:
                _xf_set(p["channel"], p["prop"], p["type"], o)
    elif k == "unit":
        for u, s in orig.items():
            if s == "enabled":
                ok, msg = root("unit-enable", u)
                if not ok:
                    return _fail(t, msg)
    elif k == "governor":
        g = orig.get("governor")
        ok, msg = root("governor", g or _governors()[1][0], "clear")
        if not ok:
            return _fail(t, msg)
    elif k == "gtk":
        _gtk_set(t["key"], orig.get(t["key"]))
    elif k == "file":
        ok, msg = root("file", t["file"], "off")
        if not ok:
            return _fail(t, msg)
        for u, s in orig.items():
            if s == "enabled":
                root("unit-enable", u)
    b.pop(t["id"], None)
    _save_backups(b)
    log_activity(f"Undid {t['name']}")
    return True, f"{t['name']}: back to the original value."


def changed_ids():
    return list(_backups())


def undo_everything():
    out = []
    for tid in changed_ids():
        if tid in BY_ID:
            out.append(undo(BY_ID[tid]))
    return out


def preset_preview(key):
    """[(tweak, state)] for a preset, so the user sees what would actually change."""
    return [(BY_ID[i], state(BY_ID[i])) for i in PRESETS[key][1]]


def recommend():
    """Same rule as RETWEAKS on Windows: laptop -> Laptop; <= 8 GB RAM or no dedicated GPU -> Low-end; else MAX FPS."""
    import psutil
    from . import system
    chassis = read("/sys/class/dmi/id/chassis_type") or ""
    laptop = chassis in ("8", "9", "10", "14", "31", "32") or bool(system.battery())
    ram_gb = psutil.virtual_memory().total / 2 ** 30
    gpus = " ".join(g["name"] for g in system.gpus())
    discrete = bool(re.search(r"NVIDIA|GeForce|Radeon RX|Radeon Pro|Arc A", gpus))
    if laptop:
        return "laptop", "Laptop detected: this keeps battery and heat sane."
    if ram_gb <= 8.5 or not discrete:
        return "lowend", "Limited RAM or no dedicated GPU: the Low-end preset frees the most resources."
    return "maxfps", "Desktop with a dedicated GPU: MAX FPS gives you the most."
