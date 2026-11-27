from gi.repository import GLib, Gtk

from .. import ui
from ..core import system
from ..util import fmt_temp, settings


class Temperatures(ui.Page):
    title = "Temperatures and fans"
    subtitle = ("Every temperature and fan the kernel's sensor drivers (hwmon) report, refreshed every 2 s. "
                "Values outside 0-160 °C are ignored.")
    keywords = "sensors temp fan rpm cooling hwmon celsius fahrenheit"

    def build(self):
        unit = ui.combo(["°C", "°F"], 0 if settings().get("temp_unit") == "C" else 1,
                        lambda t: (settings().set("temp_unit", "C" if t == "°C" else "F"), self._tick()))
        self.body.pack_start(ui.hbox(ui.label("Unit", "rt-sub", wrap=False), unit), False, False, 0)
        self.grid = Gtk.FlowBox()
        self.grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.grid.set_max_children_per_line(4)
        self.grid.set_column_spacing(12)
        self.grid.set_row_spacing(12)
        self.body.pack_start(self.grid, False, False, 0)
        self.fans = self.card("Fans")
        self.fan_box = ui.vbox(spacing=4)
        self.fans.add(self.fan_box)
        c = self.card("No readings?")
        c.add(ui.label("Virtual machines usually have no sensors. On real PCs most CPUs work out of the box "
                       "(coretemp, k10temp); some motherboard fan chips need an extra kernel module. "
                       "NVIDIA GPU temperatures need the NVIDIA driver (nvidia-smi).", "rt-sub"))
        self.timer = None

    def shown(self):
        if self.timer is None:
            self.timer = GLib.timeout_add_seconds(2, self._tick)
            self._tick()

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None

    def _tick(self):
        ui.bg(lambda: (system.hwmon(), system.gpu_live()), self._show)
        return True

    def _show(self, res):
        if not isinstance(res, tuple) or res[0] == "error":
            return
        sensors, gpu = res
        for ch in self.grid.get_children():
            self.grid.remove(ch)
        temps = [s for s in sensors if s["kind"] == "temp" and 0 < s["value"] <= 160]
        if gpu and gpu.get("temp") is not None:
            temps.append({"chip": "nvidia-smi", "label": "GPU", "value": gpu["temp"], "crit": None})
        if not temps:
            self.grid.add(ui.label("No temperature sensors found on this machine.", "rt-sub"))
        for s in temps:
            c = ui.Card()
            c.set_size_request(200, -1)
            c.add(ui.label(f"{s['label']}", "rt-card-title", wrap=False))
            cls = "rt-big"
            if s.get("crit") and s["value"] >= s["crit"] - 10:
                cls += " rt-bad"
            elif s["value"] >= 85:
                cls += " rt-warn"
            c.add(ui.label(fmt_temp(s["value"]), cls, wrap=False))
            c.add(ui.label(s["chip"] + (f" · critical {fmt_temp(s['crit'])}" if s.get("crit") else ""), "rt-muted"))
            self.grid.add(c)
        for ch in self.fan_box.get_children():
            self.fan_box.remove(ch)
        fans = [s for s in sensors if s["kind"] == "fan"]
        if not fans:
            self.fan_box.pack_start(ui.label("No fan speed sensors found.", "rt-sub"), False, False, 0)
        for f in fans:
            pwm = f" · PWM {round(f['pwm'] * 100 / 255)} %" if f.get("pwm") is not None else ""
            self.fan_box.pack_start(ui.label(f"{f['chip']} {f['label']}: {f['value']} RPM{pwm}"), False, False, 0)
        self.grid.show_all()
        self.fan_box.show_all()
