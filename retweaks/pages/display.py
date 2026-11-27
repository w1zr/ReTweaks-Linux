import os
import re
import shlex
from pathlib import Path

from gi.repository import GLib, Gtk

from .. import ui
from ..core import system
from ..util import have, log_activity, run

AUTOSTART = Path.home() / ".config" / "autostart" / "retweaks-display.desktop"


def query():
    """[{output, primary, current (w,h), refresh, native (w,h), modes {(w,h): [rates]}, transform}]"""
    rc, txt, err = run(["xrandr", "--verbose"], timeout=10)
    if rc != 0:
        return None, err.strip() or "xrandr failed."
    outs, cur, mode = [], None, None
    for line in txt.splitlines():
        m = re.match(r"(\S+) connected( primary)? (?:(\d+)x(\d+)\+\d+\+\d+)?", line)
        if m:
            cur = {"output": m.group(1), "primary": bool(m.group(2)), "fb": (int(m.group(3)), int(m.group(4)))
                   if m.group(3) else None, "modes": {}, "native": None, "current": None, "refresh": None,
                   "scaled": False}
            outs.append(cur)
            continue
        if re.match(r"\S+ disconnected", line):
            cur = None
            continue
        if cur is None:
            continue
        mm = re.match(r"\s+(\d+)x(\d+)(i?) \(0x[0-9a-f]+\)\s+[\d.]+MHz(.*)", line)
        if mm:
            mode = (int(mm.group(1)), int(mm.group(2)))
            flags = mm.group(4)
            cur["modes"].setdefault(mode, [])
            cur["_last"] = (mode, "*current" in flags, "+preferred" in flags)
            if "+preferred" in flags and cur["native"] is None:
                cur["native"] = mode
            continue
        vm = re.match(r"\s+v:.*clock\s+([\d.]+)Hz", line)
        if vm and "_last" in cur:
            mode, is_cur, _ = cur["_last"]
            hz = round(float(vm.group(1)), 2)
            cur["modes"][mode].append(hz)
            if is_cur:
                cur["current"], cur["refresh"] = mode, hz
            continue
        tm = re.match(r"\s+Transform:\s+([\d.]+)\s+[\d.]+\s+[\d.]+", line)
        if tm and float(tm.group(1)) != 1.0:
            cur["scaled"] = True
    for o in outs:
        o.pop("_last", None)
        if o["native"] is None and o["modes"]:
            o["native"] = max(o["modes"], key=lambda m: m[0] * m[1])
    return outs, ""


def hypr_query():
    """Same structure as query(), from `hyprctl -j monitors` (Hyprland / Wayland)."""
    import json
    rc, txt, err = run(["hyprctl", "-j", "monitors"], timeout=10)
    if rc != 0:
        return None, err.strip() or "hyprctl failed."
    outs = []
    for m in json.loads(txt):
        modes = {}
        for s_ in m.get("availableModes", []):
            mm = re.match(r"(\d+)x(\d+)@([\d.]+)Hz", s_)
            if mm:
                modes.setdefault((int(mm.group(1)), int(mm.group(2))), []).append(round(float(mm.group(3)), 2))
        cur = (m["width"], m["height"])
        av = m.get("availableModes") or []
        native = None
        if av:
            mm = re.match(r"(\d+)x(\d+)", av[0])
            native = (int(mm.group(1)), int(mm.group(2)))
        outs.append({"output": m["name"], "primary": m.get("focused", False), "fb": cur, "modes": modes,
                     "native": native, "current": cur, "refresh": round(m.get("refreshRate", 0), 2), "scaled": False,
                     "scale": m.get("scale", 1), "hypr": True})
    return outs, ""


def hypr_set(o, w, h, rate):
    """Changes a monitor's mode for this session through Hyprland's Lua API (hyprctl eval)."""
    lua = (f'hl.monitor({{ output = "{o["output"]}", mode = "{w}x{h}@{rate}", position = "auto", '
           f'scale = {o.get("scale", 1)} }})')
    rc, out, err = run(["hyprctl", "eval", lua], timeout=15)
    if rc != 0 or (out.strip() and out.strip() != "ok"):
        return False, (err or out).strip() or "Hyprland refused that mode."
    return True, ""


def stretch_choices(native):
    w, h = native
    out = []
    for cw in (1720, 1680, 1650, 1600, 1440, 1280):
        if cw < w and h == 1080:
            out.append((cw, 1080))
    four3 = (round(h * 4 / 3) // 2 * 2, h)
    if four3[0] < w and four3 not in out:
        out.append(four3)
    for cw, ch in ((1280, 960), (1024, 768), (800, 600)):
        if cw < w and ch <= h and (cw, ch) not in out:
            out.append((cw, ch))
    return out


class Display(ui.Page):
    title = "Display"
    subtitle = ("Resolution, refresh rate and stretched resolution through xrandr. Every change is tried first "
                "and goes back by itself after 15 seconds unless you press Keep.")
    keywords = "monitor refresh hz resolution stretched 4:3 xrandr gpu driver"

    def build(self):
        self.body.pack_start(ui.hbox(ui.button("Refresh", self.refresh),
                                     ui.button("Open display settings", self.open_settings)),
                             False, False, 0)
        self.box = ui.vbox(spacing=14)
        self.body.pack_start(self.box, False, False, 0)
        self.drv = self.card("Graphics driver")
        self.drv_label = ui.label("", "rt-sub", selectable=True)
        self.drv.add(self.drv_label)
        self.refresh()

    def open_settings(self):
        for cmd in (["xfce4-display-settings"], ["cyberdeck-settings"], ["nwg-displays"], ["gnome-control-center", "display"]):
            if have(cmd[0]):
                ok, msg = ui.launch(cmd)
                self.say(msg, ok)
                return
        self.say("No display settings app was found.", False)

    def refresh(self):
        from ..core import distro
        if distro.compositor() == "hyprland":
            ui.bg(lambda: (hypr_query(), system.gpus(), run(["glxinfo", "-B"], timeout=10)), self._show)
            return
        if distro.session() == "wayland":
            self.say("On this Wayland desktop, change the resolution in its own display settings (ReTweaks can "
                     "read and change modes on X11 desktops and on Hyprland).", False)
            return
        if not have("xrandr") or not os.environ.get("DISPLAY"):
            self.say("xrandr or an X display isn't available.", False)
            return
        ui.bg(lambda: (query(), system.gpus(), run(["glxinfo", "-B"], timeout=10)), self._show)

    def _show(self, res):
        if res[0] == "error":
            self.say(res[1], False)
            return
        (outs, err), gpus, glx = res
        for ch in self.box.get_children():
            self.box.remove(ch)
        if outs is None:
            self.say(err, False)
            return
        for o in outs:
            self.box.pack_start(self._card(o), False, False, 0)
        self.box.show_all()
        rc, txt, _ = glx
        ver = re.search(r"OpenGL version string:\s*(.+)", txt or "")
        lines = [f"{g['name']}: kernel driver {g['driver'] or 'Unavailable'}" for g in gpus]
        if ver:
            lines.append("OpenGL: " + ver.group(1).strip())
        self.drv_label.set_text("\n".join(lines) or "Unavailable")

    def _card(self, o):
        cur = o["current"]
        native = o["native"]
        c = ui.Card(o["output"] + (" (primary)" if o["primary"] else ""))
        rates = o["modes"].get(cur, []) if cur else []
        mx = max(rates) if rates else None
        rows = [("Current mode", f"{cur[0]}x{cur[1]} @ {o['refresh']} Hz" if cur else "Off"),
                ("Desktop size", f"{o['fb'][0]}x{o['fb'][1]}" + ("  (stretched)" if o["scaled"] else "")
                 if o["fb"] else "Unavailable"),
                ("Native mode", f"{native[0]}x{native[1]}" if native else "Unavailable"),
                ("Highest refresh at this resolution", f"{mx} Hz" if mx else "Unavailable")]
        c.add(ui.grid_rows(rows))
        if cur and mx and o["refresh"] and mx - o["refresh"] > 0.5:
            c.add(ui.label(f"This monitor can run at {mx} Hz but is set to {o['refresh']} Hz.", "rt-warn"))
        row = ui.hbox()
        if cur and mx:
            row.pack_start(ui.button(f"Set {mx} Hz", lambda: self.trial(o, ["--mode", f"{cur[0]}x{cur[1]}",
                                                                              "--rate", str(mx)],
                                                                         hypr=(cur[0], cur[1], mx))),
                           False, False, 0)
        modes = sorted(o["modes"], key=lambda m: -m[0] * m[1])
        res_combo = ui.combo([f"{w}x{h}" for (w, h) in modes], modes.index(cur) if cur in modes else 0)
        row.pack_start(res_combo, False, False, 0)
        def set_res():
            w, h = map(int, res_combo.get_active_text().split("x"))
            self.trial(o, ["--mode", res_combo.get_active_text(), "--scale", "1x1"],
                       hypr=(w, h, max(o["modes"].get((w, h), [60]))))
        row.pack_start(ui.button("Set resolution", set_res), False, False, 0)
        c.add(row)
        if o.get("hypr"):
            c.add(ui.label("Hyprland: changes last until you sign out. To keep one, set it in your Hyprland config "
                           "(CyberDeck: ~/.config/hypr/user.lua, hl.monitor). Stretched resolution needs X11: Hyprland "
                           "only scales evenly.", "rt-muted"))
        elif native:
            ch = stretch_choices(native)
            c.add(ui.label("Stretched resolution: the whole desktop is drawn at a narrower size and stretched to "
                           "fill the screen (like 4:3 stretched in competitive games).", "rt-sub"))
            st = ui.combo([f"{w}x{h}" for w, h in ch])
            c.add(ui.hbox(st, ui.button("Try stretched", lambda: self.trial(
                o, ["--mode", f"{native[0]}x{native[1]}", "--scale-from", st.get_active_text()], persist=True)),
                ui.button("Back to native", lambda: self.trial(
                    o, ["--mode", f"{native[0]}x{native[1]}", "--scale", "1x1"], native=True))))
        return c

    def trial(self, o, args, persist=False, native=False, hypr=None):
        if o.get("hypr"):
            return self.hypr_trial(o, *hypr)
        prev = ["--mode", f"{o['current'][0]}x{o['current'][1]}"] if o["current"] else ["--auto"]
        if o["refresh"]:
            prev += ["--rate", str(o["refresh"])]
        prev += ["--scale-from", f"{o['fb'][0]}x{o['fb'][1]}"] if o["scaled"] and o["fb"] else ["--scale", "1x1"]
        cmd = ["xrandr", "--output", o["output"], *args]
        rc, _, err = run(cmd, timeout=15)
        if rc != 0:
            self.say(f"The monitor refused that mode: {err.strip()}", False)
            return
        if self._keep_dialog():
            log_activity("Display: " + " ".join(args))
            if native:
                AUTOSTART.unlink(missing_ok=True)
                self.say("Back to the native resolution.")
            elif persist:
                AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
                AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=ReTweaks stretched resolution\n"
                                     f"Exec=sh -c 'sleep 3; {shlex.join(cmd)}'\nX-GNOME-Autostart-enabled=true\n"
                                     "NoDisplay=true\n")
                self.say("Kept. It's applied again each time you sign in (Back to native removes that).")
            else:
                self.say("Kept.")
        else:
            run(["xrandr", "--output", o["output"], *prev], timeout=15)
            self.say("Not kept: the previous mode is back.")
        GLib.timeout_add(800, lambda: (self.refresh(), False)[1])

    def hypr_trial(self, o, w, h, rate):
        ok, err = hypr_set(o, w, h, rate)
        if not ok:
            self.say(f"Hyprland refused that mode: {err}", False)
            return
        if self._keep_dialog():
            log_activity(f"Display (Hyprland): {o['output']} {w}x{h}@{rate}")
            self.say("Kept for this session.")
        else:
            hypr_set(o, o["current"][0], o["current"][1], o["refresh"])
            self.say("Not kept: the previous mode is back.")
        GLib.timeout_add(800, lambda: (self.refresh(), False)[1])

    def _keep_dialog(self):
        d = Gtk.MessageDialog(transient_for=self.app, modal=True, message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.NONE, text="Keep this display mode?")
        d.add_button("Revert", Gtk.ResponseType.CANCEL)
        d.add_button("Keep", Gtk.ResponseType.OK)
        left = [15]
        d.format_secondary_text(f"Going back in {left[0]} s.")

        def tick():
            left[0] -= 1
            if left[0] <= 0:
                d.response(Gtk.ResponseType.CANCEL)
                return False
            d.format_secondary_text(f"Going back in {left[0]} s.")
            return True
        t = GLib.timeout_add_seconds(1, tick)
        r = d.run()
        if left[0] > 0:
            GLib.source_remove(t)
        d.destroy()
        return r == Gtk.ResponseType.OK
