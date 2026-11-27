import json
import random
import threading
import time

from gi.repository import Gdk, GLib, Gtk

from .. import ui, x11keys
from ..core import funtools
from ..util import log_activity, settings

try:
    from Xlib import X, display as xdisplay
    from Xlib.ext import xtest
except ImportError:
    X = None

BUTTONS = {"Left": 1, "Middle": 2, "Right": 3}


class Clicker(ui.Page):
    title = "Auto clicker and mouse tests"
    subtitle = ("Clicks through the X server's XTest extension. F6 starts/stops, F8 is an emergency stop and Esc "
                "always stops while it runs.")
    keywords = "auto clicker cps polling rate reaction mouse test f6"

    def build(self):
        a = self.card("Auto clicker")
        self.mode = ui.combo(["Interval (ms)", "Clicks per second"], 0)
        self.interval = ui.spin(10, 3600000, 100)
        self.cps = ui.spin(0.1, 100, 10, 0.1, 1)
        self.button = ui.combo(list(BUTTONS))
        self.double = Gtk.CheckButton(label="Double click")
        self.cycles = ui.spin(0, 1000000, 0)
        self.limit = ui.spin(0, 86400, 0)
        self.delay = ui.spin(0, 60, 0)
        self.rand = ui.spin(0, 1000, 0)
        self.fixed = Gtk.CheckButton(label="Click at a fixed position")
        self.px, self.py = ui.spin(0, 16000, 0), ui.spin(0, 16000, 0)
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        for i, (lab, w) in enumerate([("Mode", self.mode), ("Interval (ms)", self.interval), ("Clicks/second", self.cps),
                                      ("Button", self.button), ("Stop after clicks (0 = never)", self.cycles),
                                      ("Stop after seconds (0 = never)", self.limit), ("Start delay (s)", self.delay),
                                      ("Random extra delay up to (ms)", self.rand)]):
            g.attach(ui.label(lab, "rt-sub"), (i % 2) * 2, i // 2, 1, 1)
            g.attach(w, (i % 2) * 2 + 1, i // 2, 1, 1)
        a.add(g)
        a.add(ui.hbox(self.double, self.fixed, ui.label("X", "rt-sub", wrap=False), self.px,
                      ui.label("Y", "rt-sub", wrap=False), self.py, ui.button("Pick position in 3 s", self.pick)))
        self.start_btn = ui.button("Start (F6)", self.toggle, "rt-primary")
        a.add(ui.hbox(self.start_btn, ui.button("Save settings...", self.save), ui.button("Load settings...", self.load)))
        self.state = ui.label("Stopped.", "rt-sub")
        a.add(self.state)
        self.stop_evt = threading.Event()
        self.running = False
        self._apply(settings().get("autoclicker") or {})
        from ..core import hotkeys
        if X is None:
            self.say("python3-xlib isn't installed, so the auto clicker can't click.", False)
        elif hotkeys.mode() == "hyprland":
            hotkeys.set_bind("clicker", "F6", "retweaks --clicker")
            hotkeys.set_bind("clickerstop", "F8", "retweaks --clicker-stop")
        elif hotkeys.mode() == "manual":
            self.say("Wayland: add shortcuts that run 'retweaks --clicker' (start/stop) and 'retweaks --clicker-stop'.")
        else:
            lst = x11keys.listener()
            ok1, m1 = lst.grab("F6", self.toggle)
            ok2, m2 = lst.grab("F8", self.stop)
            if not (ok1 and ok2):
                self.say(f"Hotkeys: {m1} {m2}", False)
        if hotkeys.mode() != "x11":
            a.add(ui.label("Wayland: clicks come from a virtual mouse (Linux uinput), so they reach every window. "
                           "Starting it asks for your password; it's removed as soon as clicking stops." +
                           ("" if hotkeys.mode() == "hyprland" else " Fixed positions need Hyprland."), "rt-sub"))

        m = self.card("Mouse tests")
        self.area = Gtk.EventBox()
        self.area.set_size_request(-1, 160)
        self.area_lbl = ui.label("Move the mouse quickly in circles here to measure the polling rate.\n"
                                 "Or start a CPS / reaction test and click here.", xalign=0.5)
        self.area.add(self.area_lbl)
        self.area.get_style_context().add_class("rt-card")
        self.area.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK)
        self.area.connect("realize", lambda w: w.get_window().set_event_compression(False))
        self.area.connect("motion-notify-event", self._motion)
        self.area.connect("button-press-event", self._click)
        m.add(self.area)
        self.cps_len = ui.combo(["5", "10"], 0)
        m.add(ui.hbox(ui.button("Start CPS test", self.cps_start), self.cps_len,
                      ui.button("Start reaction test", self.react_start)))
        self.test_lbl = ui.label("", "rt-sub")
        m.add(self.test_lbl)
        self.meter = funtools.PollingMeter()
        self.test = None
        self.react = None
        GLib.timeout_add(250, self._meter_tick)

    # ---- settings
    def _cfg(self):
        return {"version": 3, "mode": self.mode.get_active(), "interval_ms": self.interval.get_value_as_int(),
                "cps": self.cps.get_value(), "button": self.button.get_active_text(), "double": self.double.get_active(),
                "cycles": self.cycles.get_value_as_int(), "limit_s": self.limit.get_value_as_int(),
                "delay_s": self.delay.get_value_as_int(), "random_ms": self.rand.get_value_as_int(),
                "fixed": self.fixed.get_active(), "x": self.px.get_value_as_int(), "y": self.py.get_value_as_int()}

    def _apply(self, c):
        self.mode.set_active(c.get("mode", 0))
        self.interval.set_value(c.get("interval_ms", 100))
        self.cps.set_value(c.get("cps", 10))
        self.button.set_active(list(BUTTONS).index(c.get("button", "Left")) if c.get("button") in BUTTONS else 0)
        self.double.set_active(c.get("double", False))
        self.cycles.set_value(c.get("cycles", 0))
        self.limit.set_value(c.get("limit_s", 0))
        self.delay.set_value(c.get("delay_s", 0))
        self.rand.set_value(c.get("random_ms", 0))
        self.fixed.set_active(c.get("fixed", False))
        self.px.set_value(c.get("x", 0))
        self.py.set_value(c.get("y", 0))

    def save(self):
        p = ui.choose_file(self.app, "Save clicker settings", save=True, name="autoclicker.json")
        if p:
            with open(p, "w") as f:
                json.dump(self._cfg(), f, indent=2)
            self.say(f"Saved {p}")

    def load(self):
        p = ui.choose_file(self.app, "Load clicker settings", filters=[("JSON", ["*.json"])])
        if p:
            try:
                with open(p) as f:
                    self._apply(json.load(f))
                self.say("Loaded.")
            except (OSError, ValueError) as e:
                self.say(f"Couldn't read it: {e}", False)

    def pick(self):
        self.say("Move the mouse to the spot; reading it in 3 s...")

        def read():
            pos = ui.pointer_position()
            if pos is None:
                self.say("Couldn't read the pointer position.", False)
                return False
            x, y = pos
            self.px.set_value(x)
            self.py.set_value(y)
            self.fixed.set_active(True)
            self.say(f"Position {x}, {y}.")
            return False
        GLib.timeout_add(3000, read)

    # ---- clicking
    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self):
        from ..core import hotkeys
        if self.running or (X is None and hotkeys.mode() == "x11"):
            return
        c = self._cfg()
        settings().set("autoclicker", c)
        self.stop_evt.clear()
        self.running = True
        self.start_btn.set_label("Stop (F6)")
        from ..core import hotkeys
        if hotkeys.mode() == "x11":
            x11keys.listener().grab("Escape", self.stop)
        threading.Thread(target=self._run, args=(c,), daemon=True).start()
        log_activity("Auto clicker started")

    def stop(self):
        if self.running:
            self.stop_evt.set()

    def _run(self, c):
        from ..core import hotkeys
        try:
            dev = UinputClicker(c["button"]) if hotkeys.mode() != "x11" else XTestClicker(c["button"])
        except Exception as e:
            GLib.idle_add(self._stopped, f"Couldn't start clicking: {e}")
            return
        n, t0 = 0, time.monotonic()
        gap = c["interval_ms"] / 1000 if c["mode"] == 0 else 1 / max(c["cps"], 0.1)
        msg = "Stopped."
        if c["delay_s"] and self.stop_evt.wait(c["delay_s"]):
            msg = "Stopped before it started."
        else:
            nxt = time.monotonic()
            while not self.stop_evt.is_set():
                if c["fixed"] and (n == 0 or gap >= 0.1):
                    dev.move(c["x"], c["y"])
                if not dev.click(c["double"]):
                    msg = "The virtual mouse stopped."
                    break
                n += 1
                if c["cycles"] and n >= c["cycles"]:
                    msg = f"Done: {n} clicks."
                    break
                if c["limit_s"] and time.monotonic() - t0 >= c["limit_s"]:
                    msg = f"Time limit reached: {n} clicks."
                    break
                if n % 10 == 0:
                    GLib.idle_add(self.state.set_text, f"Clicking... {n} clicks")
                nxt += gap + random.uniform(0, c["random_ms"] / 1000)
                wait = nxt - time.monotonic()
                if wait > 0 and self.stop_evt.wait(wait):
                    break
                if wait < -1:
                    nxt = time.monotonic()
        dev.close()
        GLib.idle_add(self._stopped, f"{msg} ({n} clicks)" if "clicks" not in msg else msg)

    def _stopped(self, msg):
        self.running = False
        from ..core import hotkeys
        if hotkeys.mode() == "x11":
            x11keys.listener().ungrab("Escape")
        self.start_btn.set_label("Start (F6)")
        self.state.set_text(msg)
        log_activity(f"Auto clicker: {msg}")

    def quit(self):
        self.stop_evt.set()

    # ---- mouse tests
    def _motion(self, w, ev):
        self.meter.add(time.perf_counter())

    def _meter_tick(self):
        now = time.perf_counter()
        if self.meter.stale(now):
            pass
        cur, avg, mx = self.meter.current(), self.meter.average(), self.meter.maximum()
        if cur and not self.test and not self.react:
            self.area_lbl.set_text(f"Polling rate: {cur:.0f} Hz now · {avg:.0f} Hz average · {mx or 0:.0f} Hz max\n"
                                   "(as delivered by the X server)")
        if self.test:
            if self.test.finished(now):
                res = self.test.cps()
                best = settings().get("fun_cps_best")
                newb = funtools.is_new_best(res, best)
                if newb:
                    settings().set("fun_cps_best", res)
                self.test_lbl.set_text(f"{res:.1f} clicks per second" + (" · new best!" if newb else
                                                                         f" · best {best:.1f}" if best else ""))
                self.area_lbl.set_text("CPS test finished.")
                self.test = None
            elif self.test.start:
                self.area_lbl.set_text(f"{self.test.clicks} clicks · {self.test.elapsed(now):.1f} s")
        if self.react and self.react.tick(now):
            self.area_lbl.set_text("CLICK NOW!")
        return True

    def cps_start(self):
        self.react = None
        self.test = funtools.CpsTest(int(self.cps_len.get_active_text()))
        self.area_lbl.set_text("Click here as fast as you can. The timer starts on your first click.")

    def react_start(self):
        self.test = None
        self.react = funtools.ReactionTest()
        self.react.begin_try(time.perf_counter())
        self.area_lbl.set_text("Wait... click when it says CLICK NOW.")

    def _click(self, w, ev):
        now = time.perf_counter()
        if self.test:
            self.test.click(now)
        elif self.react:
            r = self.react.click(now)
            if r == "too_soon":
                self.area_lbl.set_text("Too soon! Wait for CLICK NOW.")
                self.react.begin_try(now)
            elif r == "shown":
                self.area_lbl.set_text(f"{self.react.last_ms:.0f} ms. Get ready for the next one...")
                self.react.begin_try(now)
            elif r == "done":
                avg = self.react.average_ms()
                best = settings().get("fun_reaction_best_ms")
                newb = funtools.is_new_best(avg, best, lower_is_better=True)
                if newb:
                    settings().set("fun_reaction_best_ms", avg)
                self.area_lbl.set_text(f"Average {avg:.0f} ms over 5 tries (best try {self.react.best_ms():.0f} ms)"
                                       + (" · new best!" if newb else ""))
                self.react = None


class XTestClicker:
    """X11 sessions: clicks through the X server's XTest extension."""

    def __init__(self, button):
        if X is None:
            raise RuntimeError("python-xlib isn't installed")
        self.d = xdisplay.Display()
        self.btn = BUTTONS[button]

    def move(self, x, y):
        xtest.fake_input(self.d, X.MotionNotify, x=x, y=y)

    def click(self, double):
        for _ in range(2 if double else 1):
            xtest.fake_input(self.d, X.ButtonPress, self.btn)
            xtest.fake_input(self.d, X.ButtonRelease, self.btn)
        self.d.sync()
        return True

    def close(self):
        self.d.close()


class UinputClicker:
    """Wayland: a kernel virtual mouse made by the root helper (pkexec). It clicks when told over stdin and is
    removed when stdin closes. The pointer is moved through Hyprland when a fixed position is set."""

    def __init__(self, button):
        import os
        import subprocess
        from ..util import HELPER
        cmd = [HELPER, "uinput-click", button.lower()]
        if os.geteuid() != 0:
            cmd = ["pkexec"] + cmd
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, bufsize=1)
        line = self.p.stdout.readline().strip()
        if line != "ready":
            err = (self.p.stderr.read() or "").strip()
            self.p.wait(timeout=5)
            raise RuntimeError(err or "administrator permission was not given")

    def move(self, x, y):
        import os
        import subprocess
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            subprocess.run(["hyprctl", "dispatch", f"hl.dsp.cursor.move({{ x = {int(x)}, y = {int(y)} }})"],
                           capture_output=True, timeout=5)

    def click(self, double):
        try:
            self.p.stdin.write("d\n" if double else "c\n")
            self.p.stdin.flush()
            return True
        except (BrokenPipeError, OSError):
            return False

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()
