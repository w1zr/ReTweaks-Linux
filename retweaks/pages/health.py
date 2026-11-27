import glob
import json
import os
import re
import time
from pathlib import Path

import shutil

import psutil

from .. import ui
from .ai import help_button
from ..core import system, tweaks
from ..util import human_bytes, log_activity, read, root, run, write_json_atomic


def _dir_size(path):
    total = 0
    for dp, dn, fn in os.walk(path, onerror=lambda e: None):
        for f in fn:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total


def _udisks_failing():
    """SMART 'failing' flags from UDisks2 over D-Bus (no root needed). None = can't tell."""
    rc, out, _ = run(["gdbus", "call", "--system", "--dest", "org.freedesktop.UDisks2", "--object-path",
                      "/org/freedesktop/UDisks2", "--method", "org.freedesktop.DBus.ObjectManager.GetManagedObjects"],
                     timeout=10)
    if rc != 0:
        return None
    smart = re.findall(r"'SmartSupported': <(true|false)>.*?'SmartFailing': <(true|false)>", out, re.S)
    if not smart:
        return None
    supported = [f for s, f in smart if s == "true"]
    if not supported:
        return None
    return sum(1 for f in supported if f == "true"), len(supported)


def checks():
    """10 read-only checks, like the Windows Health Check. Each: (name, level good|warn|bad|info, text, fix)."""
    out = []
    # 1 startup apps
    from .startup import list_entries
    n = sum(1 for e in list_entries() if e["enabled"])
    out.append(("Startup apps", "warn" if n > 12 else "good", f"{n} programs start when you sign in.", "startup"))
    # 2 caches
    size = _dir_size(Path.home() / ".cache") + _dir_size("/var/cache/apt/archives")
    lvl = "bad" if size >= 10 * 2 ** 30 else "warn" if size >= 2 ** 30 else "good"
    out.append(("Caches and temp files", lvl, f"{human_bytes(size)} in ~/.cache and the package cache.", "storage"))
    # 3 power / governor
    gov = system.cpu_info()["governor"]
    if gov is None:
        out.append(("CPU power mode", "info", "No CPU frequency control here (normal in virtual machines).", None))
    else:
        laptop = bool(system.battery())
        lvl = "warn" if gov == "powersave" and not laptop and "performance" in (
            read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors") or "") and \
            read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_driver") != "intel_pstate" else "good"
        out.append(("CPU power mode", lvl, f"Governor: {gov}.", "governor" if lvl == "warn" else None))
    # 4 disk health
    sm = _udisks_failing()
    if sm is None:
        out.append(("Disk health", "info", "No disk here reports SMART health (virtual disks don't).", None))
    else:
        bad, total = sm
        out.append(("Disk health", "bad" if bad else "good",
                    f"{bad} of {total} disks report SMART failure." if bad else f"All {total} SMART disks OK.", None))
    # 5 free space
    du = psutil.disk_usage("/")
    free = 100 * du.free / du.total
    out.append(("Free space on /", "bad" if free < 5 else "warn" if free < 15 else "good",
                f"{free:.0f} % free ({human_bytes(du.free)}).", "storage" if free < 15 else None))
    # 6 pending restart (Ubuntu: reboot-required file; Arch: the running kernel's modules were replaced)
    import platform
    rr = os.path.exists("/var/run/reboot-required") or (
        os.path.isdir("/usr/lib/modules") and not os.path.isdir(f"/usr/lib/modules/{platform.release()}"))
    pk = (read("/var/run/reboot-required.pkgs") or "").split()
    out.append(("Pending restart", "warn" if rr else "good",
                ("A restart is needed to finish updates" + (f" ({', '.join(pk[:4])})" if pk else "") + ".")
                if rr else "No restart needed.", None))
    # 7 updates
    stamps = [p for p in ("/var/lib/apt/periodic/update-success-stamp", "/var/lib/apt/lists/partial")
              if os.path.exists(p)]
    from ..core import distro
    age, n_up = None, None
    if distro.family() == "arch":
        lists = glob.glob("/var/lib/pacman/sync/*.db")
        if lists:
            age = (time.time() - max(os.path.getmtime(p) for p in lists)) / 86400
        if shutil.which("checkupdates"):          # pacman-contrib: checks without touching the real database
            rc, txt, _ = run(["checkupdates"], timeout=120)
            if rc in (0, 2):
                n_up, age = len([l for l in txt.splitlines() if l.strip()]), 0
        else:
            rc, txt, _ = run(["pacman", "-Qu"], timeout=60)
            n_up = len([l for l in txt.splitlines() if l.strip()])
    else:
        lists = glob.glob("/var/lib/apt/lists/*_InRelease")
        if lists:
            age = (time.time() - max(os.path.getmtime(p) for p in lists)) / 86400
        rc, txt, _ = run(["apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade"], timeout=60)
        n_up = len(re.findall(r"(?m)^Inst ", txt)) if rc == 0 else None
    if age is None:
        out.append(("Updates", "warn", "The package lists have never been downloaded.", "updates"))
    else:
        lvl = "warn" if age > 14 or (n_up or 0) > 0 else "good"
        out.append(("Updates", lvl, f"Last checked {age:.0f} day(s) ago; {n_up if n_up is not None else '?'} "
                                    "update(s) waiting.", "updates" if lvl == "warn" else None))
    # 8 game mode (info)
    from ..util import settings
    out.append(("Game Mode", "info", "On (CPU governor performance)." if settings().get("game_mode_prev_governor")
                else "Off. Turn it on from the Dashboard while gaming.", None))
    # 9 refresh rate
    try:
        from .display import hypr_query, query
        from ..core import distro
        outs, _ = hypr_query() if distro.compositor() == "hyprland" else query()
        low = [o for o in outs or [] if o["current"] and o["modes"].get(o["current"]) and
               max(o["modes"][o["current"]]) - (o["refresh"] or 0) > 0.5]
        out.append(("Refresh rate", "warn" if low else "good",
                    ", ".join(f"{o['output']} runs at {o['refresh']} Hz, can do {max(o['modes'][o['current']])} Hz"
                              for o in low) or "Every monitor runs at its highest refresh rate.",
                    "display" if low else None))
    except Exception:
        out.append(("Refresh rate", "info", "Couldn't read the monitors.", None))
    # 10 RAM
    vm = psutil.virtual_memory()
    out.append(("Memory in use", "bad" if vm.percent >= 95 else "warn" if vm.percent >= 85 else "good",
                f"{vm.percent:.0f} % in use.", None))
    # extra Linux check: failed services
    rc, txt, _ = run(["systemctl", "--failed", "--no-legend", "--plain"], timeout=10)
    failed = [l.split()[0] for l in txt.splitlines() if l.strip()]
    out.append(("Failed services", "warn" if failed else "good",
                ("Failed: " + ", ".join(failed)) if failed else "No failed system services.", None))
    return out


class Health(ui.Page):
    title = "Health and recovery"
    subtitle = "Read-only checks first; nothing changes until you press a Fix button."
    keywords = "health check fix updates repair restore verify backup export import"

    def build(self):
        self.body.pack_start(ui.hbox(ui.button("Run Health Check", self.run_checks, "rt-primary"), help_button(
            self, "Explain my Health Check results and tell me what to fix first.")), False, False, 0)
        self.box = ui.vbox(spacing=6)
        self.card("Results").add(self.box)
        c = self.card("Backups and fixes",
                      "Linux has no Windows-style restore points. Every ReTweaks tweak keeps its original value "
                      "and can be undone on the Tweaks page.")
        c.add(ui.hbox(ui.button("Install updates", self.updates),
                      ui.button("Verify system files", self.verify,
                                tooltip="Compares installed files with their packages (dpkg --verify / pacman -Qkk)"),
                      ui.button("Repair packages", lambda: self.run_root(root, "pkg-repair"))))
        c.add(ui.hbox(ui.button("Export tweak profile", self.export_profile),
                      ui.button("Import tweak profile", self.import_profile)))
        self.out = ui.text_view(height=140)
        c.add(self.out)
        self.run_checks()

    def run_checks(self):
        self.say("Checking...")
        ui.bg(checks, self._show)

    def _show(self, res):
        for ch in self.box.get_children():
            self.box.remove(ch)
        if isinstance(res, tuple):
            self.say(res[1], False)
            return
        good = sum(1 for r in res if r[1] in ("good", "info"))
        self.say(f"{good} of {len(res)} checks OK.")
        for name, lvl, text, fix in res:
            mark = {"good": "✔", "warn": "!", "bad": "✖", "info": "•"}[lvl]
            row = ui.hbox(ui.label(mark, f"rt-{lvl if lvl != 'info' else 'sub'}", wrap=False),
                          ui.label(name, "rt-card-title", wrap=False), ui.label(text, "rt-sub"))
            if fix == "governor":
                row.pack_end(ui.button("Switch to performance",
                                       lambda: self.run_root(tweaks.apply, tweaks.BY_ID["cpu_performance"])),
                             False, False, 0)
            elif fix == "updates":
                row.pack_end(ui.button("Install updates", self.updates), False, False, 0)
            elif fix:
                row.pack_end(ui.button("Open", lambda f=fix: self.app.show_page(f)), False, False, 0)
            self.box.pack_start(row, False, False, 0)
        self.box.show_all()

    def updates(self):
        if ui.confirm(self.app, "Install updates?", "Downloads and installs all available updates from the Ubuntu "
                      "archive. This can take a while."):
            self.run_root(root, "pkg-upgrade", busy="Installing updates...", then=lambda ok, m: self.run_checks())

    def verify(self):
        self.say("Verifying installed files (this takes a minute)...")

        def done(res):
            ok, msg = res if res[0] != "error" else (False, res[1])
            ui.set_text(self.out, msg)
            self.say(msg.splitlines()[0] if msg else "", ok)
        ui.bg(root, done, "pkg-verify")

    def export_profile(self):
        path = ui.choose_file(self.app, "Export tweak profile", save=True, name="retweaks-profile.json")
        if path:
            write_json_atomic(path, {"format": "retweaks-linux-profile", "version": 1,
                                     "tweaks": tweaks.changed_ids()})
            log_activity(f"Exported tweak profile {path}")
            self.say(f"Saved {len(tweaks.changed_ids())} applied tweak(s) to {path}.")

    def import_profile(self):
        path = ui.choose_file(self.app, "Import tweak profile", filters=[("ReTweaks profile", ["*.json"])])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text())
            ids = [i for i in data["tweaks"] if i in tweaks.BY_ID]
        except (OSError, ValueError, KeyError, TypeError):
            self.say("That file isn't a ReTweaks profile.", False)
            return
        if ui.confirm(self.app, "Apply this profile?", f"{len(ids)} tweak(s): " +
                      ", ".join(tweaks.BY_ID[i]["name"] for i in ids)):
            self.run_root(lambda: _apply_many(ids))


def _apply_many(ids):
    res = [tweaks.apply(tweaks.BY_ID[i]) for i in ids]
    bad = [m for ok, m in res if not ok]
    return (not bad), f"{len(res) - len(bad)} applied." + (" Problems: " + " | ".join(bad) if bad else "")
