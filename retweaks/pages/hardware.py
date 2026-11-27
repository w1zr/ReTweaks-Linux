import csv
import io
import json

from gi.repository import Gtk

from .. import ui
from .ai import help_button
from ..core import system
from ..util import human_bytes, log_activity


class Hardware(ui.Page):
    title = "Hardware"
    subtitle = "What's inside this PC, read from the kernel (/proc, /sys), lspci, lsblk, glxinfo and xrandr."
    keywords = "specs cpu gpu ram motherboard bios disk monitor report export"

    def build(self):
        bar = ui.hbox(ui.button("Rescan", self.scan), ui.button("Export report", self.export),
                      ui.button("Copy to clipboard", self.copy),
                      help_button(self, "Explain my PC's hardware in plain words and what to upgrade first."))
        self.filter = ui.entry(placeholder="Filter...", width=24)
        self.filter.connect("changed", lambda *_: self.render())
        bar.pack_end(self.filter, False, False, 0)
        self.body.pack_start(bar, False, False, 0)
        self.box = ui.vbox(spacing=14)
        self.body.pack_start(self.box, False, False, 0)
        c = self.card("Where the data comes from")
        c.add(ui.label("CPU: /proc/cpuinfo and cpufreq. Board and BIOS: /sys/class/dmi. GPU: lspci, the DRM "
                       "driver in /sys and glxinfo. Disks: lsblk. Monitors: xrandr. Live load: psutil. Serial "
                       "numbers, MAC addresses and user names are never collected.", "rt-sub"))
        self.report = None
        self.scan()

    def scan(self):
        self.say("Scanning...")
        ui.bg(system.full_report, self._done)

    def _done(self, r):
        if isinstance(r, tuple):
            self.say(r[1], False)
            return
        self.report = r
        self.say("")
        self.render()

    def sections(self):
        r = self.report
        o, c, b, m = r["os"], r["cpu"], r["board"], r["memory"]
        up = int(o["uptime_s"])
        secs = [
            ("System", [("OS", o["name"]), ("Kernel", o["kernel"]), ("Desktop", f"{o['desktop']} ({o['session']})"),
                        ("Computer name", o["hostname"]), ("Up for", f"{up // 3600} h {up % 3600 // 60} min")]),
            ("Processor", [("Model", c["model"] or "Unavailable"), ("Cores / threads", f"{c['cores']} / {c['threads']}"),
                           ("Max clock", f"{c['max_mhz']} MHz" if c["max_mhz"] else "Unavailable"),
                           ("Governor", c["governor"] or "Unavailable (no cpufreq)"), ("Architecture", c["arch"])]),
            ("Motherboard and firmware", [("Maker / model", " ".join(x for x in (b["vendor"], b["product"]) if x)
                                           or "Unavailable"), ("Board", b["board"] or "Unavailable"),
                                          ("BIOS", b["bios"] or "Unavailable"), ("Boot mode", b["firmware"])]),
            ("Memory", [("Installed", human_bytes(m["total"])), ("Swap", human_bytes(m["swap_total"]))] +
             [(f"zram ({z['name']})", f"{human_bytes(z['size'])}, {z['algorithm']}") for z in m["zram"]]),
        ]
        for i, g in enumerate(r["gpus"] or [None]):
            if g is None:
                secs.append(("Graphics", [("GPU", "Unavailable")]))
                continue
            secs.append((f"Graphics {i + 1}", [("GPU", g["name"]), ("Renderer", g["renderer"] or "Unavailable"),
                                               ("Video memory", human_bytes(g["vram"]) if g["vram"] else "Unavailable"),
                                               ("Kernel driver", g["driver"] or "Unavailable")]))
        secs.append(("Storage", [(d["name"], f"{d['model'] or 'Unknown model'} · {human_bytes(d['size'])} · {d['kind']}"
                                  + (f" · {d['bus']}" if d["bus"] else "")) for d in r["disks"]]
                     or [("Disks", "Unavailable")]))
        secs.append(("Monitors", [(mo["output"] + (" (primary)" if mo["primary"] else ""),
                                   f"{mo['width']}x{mo['height']} @ {mo['refresh'] or '?'} Hz") for mo in r["monitors"]]
                     or [("Monitors", "Unavailable")]))
        secs.append(("Audio", [(f"Card {i + 1}", a) for i, a in enumerate(r["audio"])] or [("Audio", "No sound card")]))
        secs.append(("Network", [(n["name"], f"{n['kind']} · {'connected' if n['up'] else 'down'}"
                                  + (f" · {n['speed']} Mb/s" if n["speed"] else "")) for n in r["network"]]))
        if r["battery"]:
            secs.append(("Battery", [("Charge", f"{r['battery']['percent']:.0f} %"),
                                     ("Plugged in", "Yes" if r["battery"]["plugged"] else "No")]))
        return secs

    def render(self):
        for ch in self.box.get_children():
            self.box.remove(ch)
        if not self.report:
            return
        q = self.filter.get_text().strip().lower()
        for name, rows in self.sections():
            if q:
                rows = [rw for rw in rows if q in f"{name} {rw[0]} {rw[1]}".lower()]
                if not rows:
                    continue
            c = ui.Card(name)
            c.add(ui.grid_rows(rows))
            self.box.pack_start(c, False, False, 0)
        self.box.show_all()

    def _text(self):
        return system.report_text(self.report)

    def copy(self):
        if self.report:
            ui.copy_to_clipboard(self._text())
            self.say("Report copied to the clipboard.")

    def export(self):
        if not self.report:
            return
        path = ui.choose_file(self.app, "Export hardware report", save=True, name="retweaks-hardware.txt",
                              filters=[("Text (.txt)", ["*.txt"]), ("JSON (.json)", ["*.json"]), ("CSV (.csv)", ["*.csv"])])
        if not path:
            return
        try:
            if path.endswith(".json"):
                data = json.dumps(self.report, indent=2, default=str)
            elif path.endswith(".csv"):
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["Section", "Item", "Value"])
                for name, rows in self.sections():
                    for k, v in rows:
                        w.writerow([name, k, v])
                data = buf.getvalue()
            else:
                data = self._text()
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            log_activity(f"Exported hardware report to {path}")
            self.say(f"Saved {path}")
        except OSError as e:
            self.say(f"Couldn't save: {e.strerror}", False)
