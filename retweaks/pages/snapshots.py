import time
from pathlib import Path

from gi.repository import GLib

from .. import ui
from ..core import sensorlog, system
from ..util import fmt_temp, human_bytes, log_activity


def default_log_path():
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "ReTweaks logs" / time.strftime("sensors_%Y-%m-%d_%H%M.csv")


class Snapshots(ui.Page):
    title = "Snapshots and sensor log"
    subtitle = "Record averages over a period, or log every reading to a CSV file for spreadsheets."
    keywords = "snapshot record log csv sensors average"

    def build(self):
        c = self.card("Record snapshot", "Samples once a second, then shows the averages. Kept in memory only.")
        self.length = ui.combo(["15", "30", "60", "120"], 1)
        self.rec_btn = ui.button("Record", self.record, "rt-primary")
        c.add(ui.hbox(ui.label("Seconds", "rt-sub", wrap=False), self.length, self.rec_btn))
        self.snap = ui.label("", selectable=True)
        c.add(self.snap)
        lg = self.card("Log sensors to CSV", "One row per second: CPU, per-thread load, RAM, GPU, disk, network and "
                                             "temperatures. Missing values stay empty, never 0.")
        self.log_btn = ui.button("Start logging", self.toggle_log, "rt-primary")
        lg.add(self.log_btn)
        self.log_info = ui.label("", "rt-sub", selectable=True)
        lg.add(self.log_info)
        self.logger = None
        self.timer = None
        self.live = system.Live()

    def record(self):
        n = int(self.length.get_active_text())
        self.rec_btn.set_sensitive(False)
        self.say(f"Recording {n} s...")

        def work():
            live, samples = system.Live(), []
            for _ in range(n):
                time.sleep(1)
                samples.append(live.sample())
            return samples

        def done(s):
            self.rec_btn.set_sensitive(True)
            if isinstance(s, tuple):
                self.say(s[1], False)
                return

            def avg(key, f=lambda v: v):
                vals = [f(x) for x in s if x.get(key) is not None and f(x) is not None]
                return sum(vals) / len(vals) if vals else None
            cpu = avg("cpu", lambda x: x["cpu"])
            mhz = avg("cpu_mhz", lambda x: x["cpu_mhz"])
            temp = avg("cpu_temp", lambda x: x["cpu_temp"])
            gpu = avg("gpu", lambda x: x["gpu"]["load"] if x["gpu"] else None)
            ram = avg("ram_used", lambda x: x["ram_used"])
            peak = max(x["cpu"] for x in s)
            self.snap.set_text(
                f"{time.strftime('%H:%M')} · {n} s\nCPU load {cpu:.0f} % (peak {peak:.0f} %)\n"
                f"CPU clock {f'{mhz:.0f} MHz' if mhz else 'Unavailable'}\nCPU temperature {fmt_temp(temp)}\n"
                f"GPU load {f'{gpu:.0f} %' if gpu is not None else 'Unavailable'}\nRAM in use {human_bytes(ram)}")
            self.say("Snapshot recorded.")
        ui.bg(work, done)

    def toggle_log(self):
        if self.logger and self.logger.active:
            GLib.source_remove(self.timer)
            self.logger.stop()
            log_activity(f"Sensor log saved: {self.logger.path} ({self.logger.rows} rows)")
            self.log_info.set_text(f"Saved {self.logger.rows} rows to {self.logger.path}")
            self.log_btn.set_label("Start logging")
            self.logger = None
            return
        self.logger = sensorlog.SensorLogger(default_log_path())
        try:
            self.logger.start()
        except OSError as e:
            self.say(f"Couldn't create the log: {e.strerror}", False)
            return
        self.log_btn.set_label("Stop logging")
        self.timer = GLib.timeout_add_seconds(1, self._log_tick)

    def _log_tick(self):
        def work():
            s = self.live.sample()
            s.pop("load", None)
            for t in system.hwmon():
                if t["kind"] == "temp":
                    s[f"temp_{t['chip']}_{t['label']}"] = t["value"]
                else:
                    s[f"fan_{t['chip']}_{t['label']}"] = t["value"]
            return s

        def done(s):
            if self.logger and not isinstance(s, tuple):
                self.logger.write(s)
                self.log_info.set_text(f"Logging to {self.logger.path} · {self.logger.rows} rows")
        ui.bg(work, done)
        return True

    def quit(self):
        if self.logger and self.logger.active:
            self.logger.stop()
