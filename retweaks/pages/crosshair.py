import io
import json

import cairo
import gi
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from .. import ui, x11keys
from ..core import crosshair as C
from ..core import distro
from ..util import log_activity, settings, share_dir


def pixbuf(c, scale=1):
    im = C.render(c)
    if scale != 1:
        from PIL import Image
        im = im.resize((im.width * scale, im.height * scale), Image.NEAREST)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(buf.getvalue())
    loader.close()
    return loader.get_pixbuf()


def layer_shell():
    """GtkLayerShell (Wayland overlay surfaces) when this is a Wayland session and the library is installed."""
    if distro.session() != "wayland":
        return None
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
        return GtkLayerShell if GtkLayerShell.is_supported() else None
    except (ValueError, ImportError, AttributeError):
        return None


class Overlay(Gtk.Window):
    """A click-through, always-on-top transparent window with the crosshair in the middle of a monitor.
    X11: a popup window (needs the compositor for transparency). Wayland: a layer-shell overlay surface
    (works on Hyprland, Sway and other wlroots compositors)."""

    def __init__(self):
        self.ls = layer_shell()
        super().__init__(type=Gtk.WindowType.TOPLEVEL if self.ls else Gtk.WindowType.POPUP)
        self.set_app_paintable(True)
        vis = self.get_screen().get_rgba_visual()
        if vis:
            self.set_visual(vis)
        if self.ls:
            L = self.ls
            L.init_for_window(self)
            L.set_layer(self, L.Layer.OVERLAY)
            L.set_namespace(self, "retweaks-crosshair")
            L.set_exclusive_zone(self, -1)
            if hasattr(L, "set_keyboard_mode"):
                L.set_keyboard_mode(self, L.KeyboardMode.NONE)
            else:
                L.set_keyboard_interactivity(self, False)
            L.set_anchor(self, L.Edge.TOP, True)
            L.set_anchor(self, L.Edge.LEFT, True)
        else:
            self.set_keep_above(True)
            self.set_accept_focus(False)
            self.set_skip_taskbar_hint(True)
            self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        self.connect("draw", self._draw)
        self.connect("realize", lambda w: w.input_shape_combine_region(cairo.Region()))
        self.pb = None

    def show_design(self, c, monitor=0, dx=0, dy=0):
        self.pb = pixbuf(c)
        w, h = self.pb.get_width(), self.pb.get_height()
        disp = Gdk.Display.get_default()
        mon = disp.get_monitor(min(monitor, disp.get_n_monitors() - 1))
        g = mon.get_geometry()
        self.set_opacity(c.get("opacity", 100) / 100)
        self.set_size_request(w, h)
        self.resize(w, h)
        if self.ls:
            self.ls.set_monitor(self, mon)
            self.ls.set_margin(self, self.ls.Edge.LEFT, max(0, (g.width - w) // 2 + dx))
            self.ls.set_margin(self, self.ls.Edge.TOP, max(0, (g.height - h) // 2 + dy))
        else:
            self.move(g.x + (g.width - w) // 2 + dx, g.y + (g.height - h) // 2 + dy)
        self.show_all()
        if self.get_window():
            self.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
        self.queue_draw()

    def _draw(self, w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self.pb:
            Gdk.cairo_set_source_pixbuf(cr, self.pb, 0, 0)
            cr.paint()


class CrosshairPage(ui.Page):
    title = "Crosshair overlay"
    subtitle = ("A crosshair drawn above everything, click-through, never injected into a game. Works with "
                "borderless/windowed games; exclusive fullscreen games may draw over it.")
    keywords = "crosshair overlay aim hotkey f9 share code rtxhair gallery"

    def build(self):
        self.store = C.Store()
        self.overlay = None
        cur = settings().get("crosshair_current")
        try:
            self.cur = C.validate(cur) if cur else dict(C.ALL_BUILTIN[0])
        except C.CrosshairError:
            self.cur = dict(C.ALL_BUILTIN[0])

        top = self.card()
        self.preview = Gtk.Image()
        self.preview.set_size_request(160, 160)
        self.name = ui.label("", "rt-card-title")
        self.toggle_btn = ui.button("Show crosshair", self.toggle, "rt-primary")
        keys = C.hotkey_names()
        hk = settings().get("crosshair_hotkey") or "F9"
        self.hotkey = ui.combo(keys, keys.index(hk) if hk in keys else 8, lambda k: self.set_hotkey(k))
        disp = Gdk.Display.get_default()
        self.monitor = ui.combo([f"Monitor {i + 1}" for i in range(disp.get_n_monitors())])
        self.dx, self.dy = ui.spin(-500, 500, 0), ui.spin(-500, 500, 0)
        self.on_start = Gtk.CheckButton(label="Show when ReTweaks opens")
        self.on_start.set_active(bool(settings().get("crosshair_on_start")))
        self.on_start.connect("toggled", lambda b: settings().set("crosshair_on_start", b.get_active()))
        self.hk_state = ui.label("", "rt-sub")
        top.add(ui.hbox(self.preview, ui.vbox(self.name, ui.hbox(self.toggle_btn, ui.label("Hotkey", "rt-sub",
                                                                                            wrap=False), self.hotkey),
                                              ui.hbox(self.monitor, ui.label("Offset X", "rt-sub", wrap=False), self.dx,
                                                      ui.label("Y", "rt-sub", wrap=False), self.dy),
                                              self.on_start, self.hk_state), spacing=18))

        lib = self.card("Built-in and saved crosshairs")
        self.lib = Gtk.FlowBox()
        self.lib.set_max_children_per_line(10)
        self.lib.set_selection_mode(Gtk.SelectionMode.NONE)
        lib.add(self.lib)
        lib.add(ui.hbox(ui.button("Save current to My crosshairs", self.save_current),
                        ui.button("Delete from My crosshairs", self.delete_saved),
                        ui.button("Load online gallery", self.gallery)))

        ed = self.card("Editor")
        self.w = {}
        self.style = ui.combo(list(C.STYLES.values()))
        self.style.connect("changed", lambda *_: self.from_editor())
        self.color = Gtk.ColorButton()
        self.color.connect("color-set", lambda *_: self.from_editor())
        g = Gtk.Grid(column_spacing=12, row_spacing=6)
        g.attach(ui.label("Style", "rt-sub"), 0, 0, 1, 1)
        g.attach(self.style, 1, 0, 1, 1)
        g.attach(ui.label("Colour", "rt-sub"), 2, 0, 1, 1)
        g.attach(self.color, 3, 0, 1, 1)
        for i, key in enumerate(["size", "thickness", "gap", "opacity", "dot_size", "rotation", "outline_thickness"]):
            lo, hi, _ = C.RANGES[key]
            s = ui.spin(lo, hi, lo)
            s.connect("value-changed", lambda *_: self.from_editor())
            self.w[key] = s
            g.attach(ui.label(key.replace("_", " ").capitalize(), "rt-sub"), (i % 2) * 2, 1 + i // 2, 1, 1)
            g.attach(s, (i % 2) * 2 + 1, 1 + i // 2, 1, 1)
        for i, key in enumerate(["outline", "center_dot"]):
            cb = Gtk.CheckButton(label=key.replace("_", " ").capitalize())
            cb.connect("toggled", lambda *_: self.from_editor())
            self.w[key] = cb
            g.attach(cb, i * 2, 6, 2, 1)
        ed.add(g)
        ed.add(ui.hbox(ui.button("Use PNG image...", self.use_png), ui.button("Rename", self.rename)))

        sh = self.card("Share")
        self.code = ui.entry(placeholder="RTX1-...", width=50)
        sh.add(ui.hbox(self.code, ui.button("Copy code", self.copy_code), ui.button("Import code", self.import_code)))
        sh.add(ui.hbox(ui.button("Export .rtxhair file", self.export_file),
                       ui.button("Import .rtxhair file", self.import_file)))
        self._loading = False
        self.fill_library()
        self.set_current(self.cur)
        self.set_hotkey(self.hotkey.get_active_text())
        if settings().get("crosshair_on_start"):
            GLib.idle_add(lambda: (self.toggle(), False)[1])

    # ---- library
    def fill_library(self, extra=None):
        for ch in self.lib.get_children():
            self.lib.remove(ch)
        for c in (extra or []) + self.store.items + C.ALL_BUILTIN:
            b = Gtk.Button()
            b.set_image(Gtk.Image.new_from_pixbuf(pixbuf(c)))
            b.set_tooltip_text(c["name"])
            b.connect("clicked", lambda _b, c=c: self.set_current(c))
            self.lib.add(b)
        self.lib.show_all()

    def set_current(self, c):
        self.cur = C.validate(c)
        settings().set("crosshair_current", self.cur)
        self._loading = True
        self.name.set_text(self.cur["name"])
        self.preview.set_from_pixbuf(pixbuf(self.cur, 3 if max(C.render(self.cur).size) < 50 else 1))
        self.style.set_active(list(C.STYLES).index(self.cur["style"]))
        rgba = Gdk.RGBA()
        rgba.parse(self.cur["color"])
        self.color.set_rgba(rgba)
        for k, w in self.w.items():
            if isinstance(w, Gtk.CheckButton):
                w.set_active(bool(self.cur[k]))
            else:
                w.set_value(self.cur[k])
        self._loading = False
        try:
            self.code.set_text(C.to_code(self.cur))
        except C.CrosshairError as e:
            self.code.set_text("")
            self.say(str(e), False)
        if self.overlay and self.overlay.get_visible():
            self._show_overlay()

    def from_editor(self):
        if self._loading:
            return
        c = dict(self.cur)
        c["style"] = list(C.STYLES)[self.style.get_active()]
        r = self.color.get_rgba()
        c["color"] = "#%02x%02x%02x" % (int(r.red * 255), int(r.green * 255), int(r.blue * 255))
        for k, w in self.w.items():
            c[k] = w.get_active() if isinstance(w, Gtk.CheckButton) else w.get_value_as_int()
        if c["style"] == "image" and not c.get("image"):
            self.say("Pick a PNG with 'Use PNG image' first.", False)
            return
        self.set_current(c)

    # ---- overlay
    def _show_overlay(self):
        if self.overlay is None:
            self.overlay = Overlay()
        self.overlay.show_design(self.cur, self.monitor.get_active(), self.dx.get_value_as_int(),
                                 self.dy.get_value_as_int())

    def toggle(self):
        if self.overlay and self.overlay.get_visible():
            self.overlay.hide()
            self.toggle_btn.set_label("Show crosshair")
        else:
            screen = Gdk.Screen.get_default()
            if distro.session() == "wayland" and not layer_shell():
                self.say("This Wayland desktop needs gtk-layer-shell for overlays (install gtk-layer-shell / "
                         "gir1.2-gtklayershell-0.1).", False)
                return
            if not screen.is_composited():
                self.say("Window compositing is off (Tweaks: 'Turn off window effects'), so the overlay can't be "
                         "transparent. Turn compositing back on.", False)
            self._show_overlay()
            self.toggle_btn.set_label("Hide crosshair")
            log_activity(f"Crosshair shown: {self.cur['name']}")

    def set_hotkey(self, key):
        from ..core import hotkeys
        m = hotkeys.mode()
        if m == "hyprland":
            ok, msg = hotkeys.set_bind("crosshair", key, "retweaks --crosshair")
        elif m == "manual":
            ok, msg = True, (f"Wayland apps can't grab keys. Add a shortcut for {key} in your desktop's keyboard "
                             "settings that runs:  retweaks --crosshair")
        else:
            old = settings().get("crosshair_hotkey") or "F9"
            lst = x11keys.listener()
            lst.ungrab(old)
            ok, msg = lst.grab(key, self.toggle)
        if ok:
            settings().set("crosshair_hotkey", key)
        self.hk_state.set_text(f"Hotkey: {msg}" if ok else msg)

    def quit(self):
        if self.overlay:
            self.overlay.destroy()

    # ---- saved, share, gallery
    def save_current(self):
        c = self.store.add(self.cur)
        self.fill_library()
        self.say(f"Saved as {c['name']}.")

    def delete_saved(self):
        for i, c in enumerate(self.store.items):
            if c == self.cur:
                self.store.delete(i)
                self.fill_library()
                self.say("Deleted.")
                return
        self.say("The current crosshair isn't one of your saved ones.", False)

    def rename(self):
        n = ui.ask_text(self.app, "Rename crosshair", "Name:", self.cur["name"])
        if n:
            self.set_current(dict(self.cur, name=n))

    def use_png(self):
        p = ui.choose_file(self.app, "Choose a PNG (max 128x128, 48 KB)", filters=[("PNG", ["*.png"])])
        if p:
            try:
                self.set_current(dict(self.cur, style="image", image=C.image_from_png_file(p)))
            except C.CrosshairError as e:
                self.say(str(e), False)

    def copy_code(self):
        ui.copy_to_clipboard(self.code.get_text())
        self.say("Code copied.")

    def import_code(self):
        try:
            self.set_current(C.from_code(self.code.get_text().strip()))
            self.say("Crosshair imported.")
        except C.CrosshairError as e:
            self.say(str(e), False)

    def export_file(self):
        p = ui.choose_file(self.app, "Export crosshair", save=True, name=f"{self.cur['name']}.rtxhair")
        if p:
            C.export_file(self.cur, p)
            self.say(f"Saved {p}")

    def import_file(self):
        p = ui.choose_file(self.app, "Import crosshair", filters=[("Crosshair", ["*.rtxhair", "*.json"])])
        if p:
            try:
                self.set_current(C.import_file(p))
            except C.CrosshairError as e:
                self.say(str(e), False)

    def gallery(self):
        self.say("Loading the gallery...")

        def done(r):
            if isinstance(r, tuple):
                self.say(r[1], False)
                return
            if not r["entries"]:
                try:
                    data = json.loads((share_dir() / "crosshair-gallery.json").read_text())
                    entries, _ = C.parse_gallery(data)
                    r["message"] += f" Showing the {len(entries)} designs shipped with ReTweaks."
                    r["entries"] = entries
                except Exception:
                    pass
            self.fill_library([e["crosshair"] for e in r["entries"]])
            self.say(r["message"], r["status"] == "ok")
        ui.bg(C.fetch_gallery, done)
