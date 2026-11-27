"""Shared GTK widgets and helpers for every page."""

import threading
import traceback

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .util import log_activity  # noqa: E402


def bg(fn, done=None, *args):
    """Runs fn(*args) on a worker thread and done(result) on the GTK thread. Exceptions become
    ('error', text)."""
    def work():
        try:
            res = fn(*args)
        except Exception as e:                     # shown to the user, never hidden
            traceback.print_exc()
            res = ("error", f"{type(e).__name__}: {e}")
        if done:
            GLib.idle_add(lambda: (done(res), False)[1])
    threading.Thread(target=work, daemon=True).start()


def label(text="", cls=None, wrap=True, xalign=0.0, selectable=False, markup=False):
    lb = Gtk.Label()
    if markup:
        lb.set_markup(text)
    else:
        lb.set_text(text)
    lb.set_xalign(xalign)
    lb.set_line_wrap(wrap)
    if wrap:
        lb.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    lb.set_selectable(selectable)
    if cls:
        for c in cls.split():
            lb.get_style_context().add_class(c)
    return lb


def button(text, cb=None, cls=None, tooltip=None):
    b = Gtk.Button(label=text)
    if cb:
        b.connect("clicked", lambda *_: cb())
    if cls:
        for c in cls.split():
            b.get_style_context().add_class(c)
    if tooltip:
        b.set_tooltip_text(tooltip)
    return b


def hbox(*children, spacing=8, homogeneous=False):
    b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=spacing)
    b.set_homogeneous(homogeneous)
    for c in children:
        if c is not None:
            b.pack_start(c, False, False, 0)
    return b


def vbox(*children, spacing=8):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for c in children:
        if c is not None:
            b.pack_start(c, False, False, 0)
    return b


def combo(items, active=0, cb=None):
    c = Gtk.ComboBoxText()
    for it in items:
        c.append_text(str(it))
    if items:
        c.set_active(active if 0 <= active < len(items) else 0)
    if cb:
        c.connect("changed", lambda w: cb(w.get_active_text()))
    return c


def entry(text="", placeholder="", width=None):
    e = Gtk.Entry()
    e.set_text(text)
    e.set_placeholder_text(placeholder)
    if width:
        e.set_width_chars(width)
    return e


def spin(lo, hi, value, step=1, digits=0):
    s = Gtk.SpinButton.new_with_range(lo, hi, step)
    s.set_digits(digits)
    s.set_value(value)
    return s


class Card(Gtk.Box):
    def __init__(self, title=None, subtitle=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.get_style_context().add_class("rt-card")
        if title:
            self.pack_start(label(title, "rt-card-title"), False, False, 0)
        if subtitle:
            self.pack_start(label(subtitle, "rt-sub"), False, False, 0)

    def add(self, w, expand=False):
        if isinstance(w, Gtk.Button):
            w.set_halign(Gtk.Align.START)
        self.pack_start(w, expand, expand, 0)
        return w


class Page(Gtk.ScrolledWindow):
    """A page: title, subtitle, a status line and a vertical list of cards."""
    title = "Page"
    subtitle = ""
    keywords = ""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.body.set_margin_start(24)
        self.body.set_margin_end(24)
        self.body.set_margin_top(20)
        self.body.set_margin_bottom(24)
        self.add(self.body)
        head = Gtk.Box(spacing=12)
        ic = icon(getattr(self, "icon_name", ""), 26)
        if ic:
            head.pack_start(ic, False, False, 0)
        head.pack_start(label(self.title, "rt-title", wrap=False), False, False, 0)
        self.body.pack_start(head, False, False, 0)
        if self.subtitle:
            self.body.pack_start(label(self.subtitle, "rt-sub"), False, False, 0)
        self.status = label("", "rt-status", selectable=True)
        self.body.pack_start(self.status, False, False, 0)
        self._built = False

    def ensure_built(self):
        if not self._built:
            self._built = True
            self.build()
            self.show_all()
            self.status.set_visible(bool(self.status.get_text()))

    def build(self):
        pass

    def shown(self):
        """Called each time the page is opened."""

    def hidden(self):
        """Called when another page is opened."""

    def card(self, title=None, subtitle=None):
        c = Card(title, subtitle)
        self.body.pack_start(c, False, False, 0)
        return c

    def say(self, text, ok=True):
        self.status.set_text(text)
        ctx = self.status.get_style_context()
        ctx.remove_class("rt-bad")
        if not ok:
            ctx.add_class("rt-bad")
        self.status.set_visible(bool(text))
        if text and not text.endswith("...") and getattr(self.app, "current", None) is self:
            toast = getattr(self.app, "toast", None)
            if toast:
                toast(text, ok)

    def run_root(self, fn, *args, then=None, busy="Working..."):
        """Runs a (ok, msg) function in the background and shows the result."""
        self.say(busy)

        def done(res):
            if isinstance(res, tuple) and len(res) == 2 and res[0] == "error":
                ok, msg = False, res[1]
            else:
                ok, msg = res
            self.say(msg, ok)
            if then:
                then(ok, msg)
        bg(fn, done, *args)


_icon_cache = {}


def icon(name, size=18, color=None):
    """A ReTweaks line icon (data/icons/nav/<name>.png, white on transparent) tinted to the theme's text colour.
    Returns a Gtk.Image, or None when there's no such icon."""
    from .util import share_dir
    from . import theme
    path = share_dir() / "icons" / "nav" / f"{name}.png"
    if not name or not path.exists():
        return None
    color = color or theme.current.get("subtext", "#a3a3a3")
    scale = 2
    key = (name, size, color)
    if key not in _icon_cache:
        import io
        from PIL import Image
        from gi.repository import GdkPixbuf
        im = Image.open(path).convert("RGBA")
        alpha = im.getchannel("A").resize((size * scale, size * scale), Image.LANCZOS)
        rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        out = Image.new("RGBA", alpha.size, rgb + (0,))
        out.putalpha(alpha)
        buf = io.BytesIO()
        out.save(buf, "PNG")
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(buf.getvalue())
        loader.close()
        _icon_cache[key] = loader.get_pixbuf()
    from gi.repository import Gdk
    img = Gtk.Image()
    img.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(_icon_cache[key], scale, None))
    return img


class Ring(Gtk.DrawingArea):
    """A circular gauge (0-100) with the value in the middle."""

    def __init__(self, size=120, thickness=10):
        super().__init__()
        self.value, self.text, self.sub = None, "", ""
        self.thickness = thickness
        self.set_size_request(size, size)
        self.connect("draw", self._draw)

    def set(self, value, text, sub=""):
        self.value, self.text, self.sub = value, text, sub
        self.queue_draw()

    def _draw(self, w, cr):
        import math
        from . import theme
        a = w.get_allocation()
        r = min(a.width, a.height) / 2 - self.thickness / 2 - 2
        cx, cy = a.width / 2, a.height / 2
        cr.set_line_width(self.thickness)
        cr.set_line_cap(1)
        cr.set_source_rgba(*theme.rgb(theme.current["input"]))
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        if self.value is not None:
            v = max(0.0, min(100.0, self.value)) / 100
            col = theme.current["accent"]
            if self.value >= 90:
                col = theme.current["bad"]
            elif self.value >= 75:
                col = theme.current["warn"]
            cr.set_source_rgba(*theme.rgb(col))
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * max(v, 0.005))
            cr.stroke()
        cr.select_font_face("Sans", 0, 1)
        cr.set_font_size(r * 0.42)
        ext = cr.text_extents(self.text)
        cr.set_source_rgba(*theme.rgb(theme.current["text"]))
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy + (ext.height / 2 if not self.sub else ext.height * 0.25))
        cr.show_text(self.text)
        if self.sub:
            cr.select_font_face("Sans", 0, 0)
            cr.set_font_size(r * 0.2)
            ext = cr.text_extents(self.sub)
            cr.set_source_rgba(*theme.rgb(theme.current["subtext"]))
            cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy + r * 0.45)
            cr.show_text(self.sub)


class Banner(Gtk.DrawingArea):
    """Dashboard banner (Windows setting banner_style): 'cores' = one bar per CPU thread with its live load,
    'wave' = a moving line of total CPU load, 'off' = hidden. Redrawn only when new readings arrive."""

    def __init__(self, style="cores", height=96):
        super().__init__()
        self.style = style
        self.values = []
        self.history = []
        self.set_size_request(-1, height)
        self.connect("draw", self._draw)

    def set(self, per_cpu, total):
        self.values = per_cpu
        self.history = (self.history + [total])[-90:]
        self.queue_draw()

    def _draw(self, w, cr):
        import cairo
        from . import theme
        a = w.get_allocation()
        W, H = a.width, a.height
        acc = theme.rgb(theme.current["accent"])
        if self.style == "wave":
            if len(self.history) < 2:
                return
            step = W / 89
            x0 = W - step * (len(self.history) - 1)
            g = cairo.LinearGradient(0, 0, 0, H)
            g.add_color_stop_rgba(0, acc[0], acc[1], acc[2], 0.35)
            g.add_color_stop_rgba(1, acc[0], acc[1], acc[2], 0.0)
            cr.move_to(x0, H)
            for i, v in enumerate(self.history):
                cr.line_to(x0 + i * step, H - (v / 100) * (H - 8) - 4)
            cr.line_to(W, H)
            cr.close_path()
            cr.set_source(g)
            cr.fill()
            cr.set_source_rgba(acc[0], acc[1], acc[2], 0.95)
            cr.set_line_width(2)
            for i, v in enumerate(self.history):
                (cr.move_to if i == 0 else cr.line_to)(x0 + i * step, H - (v / 100) * (H - 8) - 4)
            cr.stroke()
            return
        n = len(self.values)
        if not n:
            return
        gap = 4
        bw = max(3, (W - gap * (n - 1)) / n)
        for i, v in enumerate(self.values):
            x = i * (bw + gap)
            cr.set_source_rgba(*theme.rgb(theme.current["input"]))
            _round_rect(cr, x, 0, bw, H, min(6, bw / 2))
            cr.fill()
            h = max(3, H * min(v, 100) / 100)
            g = cairo.LinearGradient(0, H - h, 0, H)
            g.add_color_stop_rgba(0, acc[0], acc[1], acc[2], 0.95)
            g.add_color_stop_rgba(1, acc[0], acc[1], acc[2], 0.25)
            cr.set_source(g)
            _round_rect(cr, x, H - h, bw, h, min(6, bw / 2))
            cr.fill()


def _round_rect(cr, x, y, w, h, r):
    import math
    r = max(0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def tile(title, sub, icon_name, cb):
    """A big clickable tile with an icon, a title and one line of text."""
    b = Gtk.Button()
    b.get_style_context().add_class("rt-tile")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    ic = icon(icon_name, 22)
    if ic:
        ic.set_halign(Gtk.Align.START)
        box.pack_start(ic, False, False, 0)
    box.pack_start(label(title, "rt-card-title", wrap=False), False, False, 0)
    box.pack_start(label(sub, "rt-muted"), False, False, 0)
    b.add(box)
    b.connect("clicked", lambda *_: cb())
    return b


def grid_rows(rows, cols=2):
    """Label/value grid. rows = [(name, value_text)]. Returns the grid."""
    g = Gtk.Grid(column_spacing=18, row_spacing=6)
    for i, (k, v) in enumerate(rows):
        g.attach(label(k, "rt-sub", wrap=False), 0, i, 1, 1)
        g.attach(label(str(v), selectable=True), 1, i, 1, 1)
    return g


def confirm(parent, title, text, ok_label="Continue"):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.NONE, text=title)
    d.format_secondary_text(text)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    d.add_button(ok_label, Gtk.ResponseType.OK)
    d.set_default_response(Gtk.ResponseType.CANCEL)
    r = d.run()
    d.destroy()
    return r == Gtk.ResponseType.OK


def info(parent, title, text):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.INFO,
                          buttons=Gtk.ButtonsType.OK, text=title)
    d.format_secondary_text(text)
    d.run()
    d.destroy()


def ask_text(parent, title, text, initial=""):
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          buttons=Gtk.ButtonsType.OK_CANCEL, text=title)
    d.format_secondary_text(text)
    e = Gtk.Entry()
    e.set_text(initial)
    e.set_activates_default(True)
    d.get_message_area().pack_start(e, False, False, 0)
    d.set_default_response(Gtk.ResponseType.OK)
    d.show_all()
    r = d.run()
    val = e.get_text()
    d.destroy()
    return val if r == Gtk.ResponseType.OK else None


def choose_file(parent, title, save=False, folder=False, multiple=False, name=None, filters=None):
    action = (Gtk.FileChooserAction.SELECT_FOLDER if folder else
              Gtk.FileChooserAction.SAVE if save else Gtk.FileChooserAction.OPEN)
    d = Gtk.FileChooserDialog(title=title, transient_for=parent, action=action)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    d.add_button("Save" if save else "Open", Gtk.ResponseType.OK)
    d.set_select_multiple(multiple)
    if save:
        d.set_do_overwrite_confirmation(True)
        if name:
            d.set_current_name(name)
    for fname, patterns in (filters or []):
        f = Gtk.FileFilter()
        f.set_name(fname)
        for p in patterns:
            f.add_pattern(p)
        d.add_filter(f)
    r = d.run()
    res = (d.get_filenames() if multiple else d.get_filename()) if r == Gtk.ResponseType.OK else None
    d.destroy()
    return res


def text_view(text="", editable=False, mono=True, height=200):
    tv = Gtk.TextView()
    tv.set_editable(editable)
    tv.set_cursor_visible(editable)
    tv.set_monospace(mono)
    tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    tv.get_buffer().set_text(text)
    sw = Gtk.ScrolledWindow()
    sw.set_min_content_height(height)
    sw.add(tv)
    sw.textview = tv
    return sw


def set_text(sw, text):
    sw.textview.get_buffer().set_text(text)


def get_text(sw):
    b = sw.textview.get_buffer()
    return b.get_text(b.get_start_iter(), b.get_end_iter(), True)


def pointer_position():
    """(x, y) of the mouse pointer in screen coordinates, or None (Wayland apps can only see it over their own
    windows, so on Hyprland it's asked from the compositor)."""
    import os
    import subprocess
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        try:
            out = subprocess.run(["hyprctl", "cursorpos"], capture_output=True, text=True, timeout=5).stdout
            x, y = [int(float(v)) for v in out.replace(" ", "").split(",")[:2]]
            return x, y
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    from gi.repository import Gdk
    _, x, y = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()[:3]
    return x, y


def open_folder(path):
    """Opens a folder (or the folder of a file) in the default file manager."""
    import os
    return open_uri(Path_uri(path if os.path.isdir(path) else os.path.dirname(path)))


def Path_uri(p):
    from pathlib import Path
    return Path(p).resolve().as_uri()


def copy_to_clipboard(text):
    from gi.repository import Gdk
    cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    cb.set_text(text, -1)
    cb.store()


def open_uri(uri):
    import subprocess
    try:
        subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def launch(cmd):
    import subprocess
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        log_activity(f"Opened {cmd[0]}")
        return True, f"Opened {cmd[0]}."
    except OSError as e:
        return False, f"Couldn't open {cmd[0]}: {e.strerror}"


class Graph(Gtk.DrawingArea):
    """A small live line graph (last 60 values, 0..max)."""

    def __init__(self, maximum=100.0, height=60, points=60):
        super().__init__()
        self.values = []
        self.maximum = maximum
        self.points = points
        self.set_size_request(-1, height)
        self.connect("draw", self._draw)

    def push(self, v):
        self.values.append(v)
        self.values = self.values[-self.points:]
        self.queue_draw()

    def _draw(self, w, cr):
        from . import theme
        a = w.get_allocation()
        W, H = a.width, a.height
        cr.set_source_rgba(*theme.rgb(theme.current["input"]))
        cr.rectangle(0, 0, W, H)
        cr.fill()
        vals = [v for v in self.values if v is not None]
        if len(self.values) < 2 or not vals:
            return
        mx = self.maximum or max(vals) or 1
        mx = max(mx, max(vals))
        step = W / (self.points - 1)
        x0 = W - step * (len(self.values) - 1)
        cr.set_source_rgba(*theme.rgb(theme.current["accent"]))
        cr.set_line_width(1.6)
        first = True
        for i, v in enumerate(self.values):
            if v is None:
                first = True
                continue
            x, y = x0 + i * step, H - (v / mx) * (H - 4) - 2
            if first:
                cr.move_to(x, y)
                first = False
            else:
                cr.line_to(x, y)
        cr.stroke()


class Bars(Gtk.DrawingArea):
    """Per-thread CPU load bars (the Dashboard banner 'CPU cores live' style)."""

    def __init__(self, height=70):
        super().__init__()
        self.values = []
        self.set_size_request(-1, height)
        self.connect("draw", self._draw)

    def set(self, values):
        self.values = values
        self.queue_draw()

    def _draw(self, w, cr):
        from . import theme
        a = w.get_allocation()
        n = len(self.values)
        if not n:
            return
        gap = 3
        bw = max(2, (a.width - gap * (n - 1)) / n)
        for i, v in enumerate(self.values):
            x = i * (bw + gap)
            cr.set_source_rgba(*theme.rgb(theme.current["input"]))
            cr.rectangle(x, 0, bw, a.height)
            cr.fill()
            h = a.height * min(v, 100) / 100
            cr.set_source_rgba(*theme.rgb(theme.current["accent"], 0.35 + 0.65 * v / 100))
            cr.rectangle(x, a.height - h, bw, h)
            cr.fill()


def make_list(columns, types=None):
    """A TreeView backed by a ListStore of strings. Returns (scrolled, view, store)."""
    types = types or [str] * len(columns)
    store = Gtk.ListStore(*types)
    view = Gtk.TreeView(model=store)
    for i, name in enumerate(columns):
        if types[i] is bool:
            r = Gtk.CellRendererToggle()
            col = Gtk.TreeViewColumn(name, r, active=i)
        else:
            r = Gtk.CellRendererText()
            r.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(name, r, text=i)
            col.set_resizable(True)
            col.set_sort_column_id(i)
            col.set_expand(i == 0)
        view.append_column(col)
    sw = Gtk.ScrolledWindow()
    sw.set_min_content_height(220)
    sw.add(view)
    return sw, view, store
