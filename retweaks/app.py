"""ReTweaks for Linux: main window (sidebar with sections, search, page stack)."""

import importlib
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import theme, ui  # noqa: E402
from .util import BRAND, VERSION, settings, share_dir  # noqa: E402

# (section, [(page id, module, class)])
SECTIONS = [
    ("MONITOR", [("dashboard", "dashboard", "Dashboard"), ("hardware", "hardware", "Hardware"),
                 ("temps", "temps", "Temperatures"), ("display", "display", "Display"),
                 ("health", "health", "Health"), ("benchmark", "benchmark", "Benchmark"),
                 ("snapshots", "snapshots", "Snapshots")]),
    ("OPTIMIZE", [("tweaks", "tweaks", "Tweaks"), ("games", "games", "Games"), ("rules", "rules", "Rules"),
                  ("crosshair", "crosshair", "CrosshairPage"), ("clicker", "clicker", "Clicker"),
                  ("network", "network", "Network"), ("drivers", "drivers", "Drivers")]),
    ("TOOLS", [("ai", "ai", "AIPage"), ("storage", "storage", "Storage"), ("transfers", "transfers", "Transfers"),
               ("appearance", "appearance", "Appearance"), ("apps", "apps", "Apps"),
               ("startup", "startup", "Startup"), ("tools", "tools", "Tools"), ("daily", "daily", "Daily"),
               ("audio", "audio", "Audio"), ("planning", "planning", "Planning")]),
    ("APP", [("settings", "settings", "SettingsPage"), ("help", "help", "Help")]),
]


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="ReTweaks")
        self.app = app
        self.set_default_size(1180, 760)
        self.set_size_request(900, 560)
        try:
            self.set_icon_name("retweaks")
        except Exception:
            pass
        self.pages = {}
        self.current = None

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.add(root)

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        side.get_style_context().add_class("rt-sidebar")
        side.set_size_request(232, -1)
        root.pack_start(side, False, False, 0)

        head = Gtk.Box(spacing=12)
        head.set_margin_start(20)
        head.set_margin_top(18)
        head.set_margin_bottom(12)
        logo = share_dir() / "icons" / "retweaks.svg"
        if not logo.exists():
            logo = share_dir() / "icons" / "logo-chip.svg"
        try:
            head.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(str(logo), 38, 38)),
                            False, False, 0)
        except GLib.Error:
            pass
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        words.set_valign(Gtk.Align.CENTER)
        words.pack_start(ui.label(BRAND, "rt-brand", wrap=False), False, False, 0)
        words.pack_start(ui.label("FOR LINUX", "rt-brand-sub", wrap=False), False, False, 0)
        head.pack_start(words, False, False, 0)
        side.pack_start(head, False, False, 0)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Search (Ctrl+K)")
        self.search.set_margin_start(12)
        self.search.set_margin_end(12)
        self.search.set_margin_bottom(4)
        self.search.connect("search-changed", self._filter)
        side.pack_start(self.search, False, False, 0)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side.pack_start(sw, True, True, 0)
        self.nav = Gtk.ListBox()
        self.nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav.connect("row-selected", self._selected)
        self.nav.set_header_func(self._header)
        sw.add(self.nav)
        side.pack_start(ui.label(f"v{VERSION}", "rt-muted", xalign=0.5), False, False, 8)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(160)
        overlay = Gtk.Overlay()
        overlay.add(self.stack)
        self.toast_rev = Gtk.Revealer()
        self.toast_rev.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self.toast_rev.set_transition_duration(180)
        self.toast_rev.set_halign(Gtk.Align.END)
        self.toast_rev.set_valign(Gtk.Align.END)
        self.toast_lbl = ui.label("", "rt-toast")
        self.toast_lbl.set_max_width_chars(60)
        self.toast_rev.add(self.toast_lbl)
        overlay.add_overlay(self.toast_rev)
        overlay.set_overlay_pass_through(self.toast_rev, True)
        self._toast_timer = None
        root.pack_start(overlay, True, True, 0)

        self.rows = {}
        for section, pages in SECTIONS:
            for pid, mod, cls in pages:
                m = importlib.import_module(f".pages.{mod}", __package__)
                C = getattr(m, cls)
                C.icon_name = pid
                page = C(self)
                self.pages[pid] = page
                self.stack.add_named(page, pid)
                row = Gtk.ListBoxRow()
                row.pid, row.section = pid, section
                row.search_text = f"{page.title} {page.subtitle} {page.keywords}".lower()
                box = Gtk.Box(spacing=12)
                row.icon_box = Gtk.Box()
                box.pack_start(row.icon_box, False, False, 0)
                box.pack_start(ui.label(page.title, wrap=False), False, False, 0)
                row.add(box)
                self.nav.add(row)
                self.rows[pid] = row

        self.refresh_icons()
        accel = Gtk.AccelGroup()
        self.add_accel_group(accel)
        key, mod = Gtk.accelerator_parse("<Control>k")
        accel.connect(key, mod, 0, lambda *a: (self.search.grab_focus(), True)[1])
        self.connect("delete-event", self._closing)

    def refresh_icons(self):
        """(Re)tints the sidebar icons after a theme change."""
        for pid, row in self.rows.items():
            for ch in row.icon_box.get_children():
                row.icon_box.remove(ch)
            ic = ui.icon(pid, 18)
            if ic:
                row.icon_box.pack_start(ic, False, False, 0)
            row.icon_box.show_all()

    def toast(self, text, ok=True):
        """A short message in the bottom-right corner; errors stay longer."""
        ctx = self.toast_lbl.get_style_context()
        (ctx.remove_class if ok else ctx.add_class)("rt-toast-bad")
        self.toast_lbl.set_text(text if len(text) < 400 else text[:400] + "...")
        self.toast_rev.set_reveal_child(True)
        if self._toast_timer:
            GLib.source_remove(self._toast_timer)
        self._toast_timer = GLib.timeout_add(4500 if ok else 9000, self._hide_toast)

    def _hide_toast(self):
        self.toast_rev.set_reveal_child(False)
        self._toast_timer = None
        return False

    def _header(self, row, before):
        if before is None or before.section != row.section:
            row.set_header(ui.label(row.section, "rt-group", wrap=False))
        else:
            row.set_header(None)

    def _filter(self, entry):
        q = entry.get_text().strip().lower()
        first = None
        for pid, row in self.rows.items():
            vis = not q or all(w in row.search_text for w in q.split())
            row.set_visible(vis)
            if vis and first is None:
                first = row
        if q and first is not None:
            self.nav.select_row(first)

    def _selected(self, lb, row):
        if row is not None:
            self.show_page(row.pid)

    def show_page(self, pid):
        page = self.pages[pid]
        if self.current and self.current is not page:
            self.current.hidden()
        page.ensure_built()
        self.stack.set_visible_child(page)
        self.current = page
        page.shown()
        if self.nav.get_selected_row() is not self.rows[pid]:
            self.nav.select_row(self.rows[pid])

    def _closing(self, *a):
        for p in self.pages.values():
            if not p._built:
                continue
            try:
                p.hidden()
                getattr(p, "quit", lambda: None)()
            except Exception:
                pass
        return False


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="org.cyberdeck.ReTweaks", flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.win = None
        self.start_page = None

    def do_command_line(self, cl):
        args = cl.get_arguments()[1:]
        if "--crosshair" in args:
            # `retweaks --crosshair` toggles the overlay in the running copy (used for Wayland key bindings).
            if self.win is None:
                self.activate()
            page = self.win.pages["crosshair"]
            page.ensure_built()
            page.toggle()
            return 0
        if "--clicker" in args or "--clicker-stop" in args:
            if self.win is None:
                self.activate()
            page = self.win.pages["clicker"]
            page.ensure_built()
            page.stop() if "--clicker-stop" in args else page.toggle()
            return 0
        if "--page" in args:
            i = args.index("--page")
            if i + 1 < len(args):
                self.start_page = args[i + 1]
        self.activate()
        return 0

    def do_activate(self):
        if self.win is None:
            s = settings()
            theme.apply(s.get("theme"), s.get("custom_themes"), s.get("accent"))
            self.win = Window(self)
            self.win.show_all()
            start = self.start_page or s.get("start_page") or "dashboard"
            self.win.show_page(start if start in self.win.pages else "dashboard")
            # Pages with background duties (F9 crosshair hotkey, program rules, volume lock) start with the app.
            bgpages = ["crosshair", "rules"]
            if s.get("volume_lock_output") is not None or s.get("volume_lock_input") is not None:
                bgpages.append("audio")
            for pid in bgpages:
                GLib.idle_add(lambda p=pid: (self.win.pages[p].ensure_built(), False)[1])
            GLib.timeout_add_seconds(8, self._auto_update_check)
            if not s.get("welcome_done"):
                from .pages.help import welcome_tour
                GLib.idle_add(lambda: (welcome_tour(self.win), False)[1])
        else:
            if self.start_page and self.start_page in self.win.pages:
                self.win.show_page(self.start_page)
            self.win.present()
        self.start_page = None


    def _auto_update_check(self):
        """Once a day (Settings > Updates can turn it off): ask GitHub for a newer release and say so in a toast."""
        from .core import distro, updater
        if not updater.due():
            return False

        def work():
            try:
                return updater.check()
            except Exception:                      # offline is normal; Settings > Check now shows the error
                return None

        def done(r):
            if r and r[0] and self.win:
                self.win.toast(f"{r[1]} Open Settings > Updates to install it.")
                page = self.win.pages["settings"]
                page.ensure_built()
                page.release = r[0]
                page.upd_info.set_text(page._last_check_text() + "\n" + r[1])
                page.upd_install_btn.set_sensitive(bool(r[0]["package"]) and distro.family() == "arch")
        ui.bg(work, done)
        return False


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if len(argv) > 1 and argv[1] in ("--list", "--preset", "--undo-all", "--help", "-h", "--version"):
        from . import cli
        return cli.main(argv[1:])
    return App().run(argv)
