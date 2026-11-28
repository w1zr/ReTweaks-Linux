import time
from pathlib import Path

from gi.repository import Gtk

from .. import theme, ui
from ..core import distro, updater
from ..util import BRAND, VERSION, config_dir, log_activity, root, settings

AUTOSTART = Path.home() / ".config" / "autostart" / "retweaks.desktop"


class SettingsPage(ui.Page):
    title = "Settings"
    subtitle = f"Settings are saved in {config_dir()}/config.json."
    keywords = "settings theme accent colour language start login celsius about"

    def build(self):
        s = settings()
        a = self.card("Appearance")
        names = list(theme.THEMES) + list(s.get("custom_themes") or {})
        self.theme = ui.combo(names, names.index(s.get("theme")) if s.get("theme") in names else 0,
                              lambda t: self.set_theme(t))
        self.accent = ui.entry(s.get("accent") or "", "#RRGGBB (empty = theme's own)", 14)
        a.add(ui.hbox(ui.label("Theme", "rt-sub", wrap=False), self.theme, ui.label("Accent", "rt-sub", wrap=False),
                      self.accent, ui.button("Apply accent", self.set_accent)))

        m = self.card("Theme maker", "Build a theme from 10 colours. Share it with a RET1- code.")
        self.colors = {}
        g = Gtk.Grid(column_spacing=10, row_spacing=6)
        base = theme.current
        for i, (k, lab) in enumerate(theme.EDITABLE):
            b = Gtk.ColorButton()
            rgba = Gdk_rgba(base.get(k, "#000000"))
            b.set_rgba(rgba)
            self.colors[k] = b
            g.attach(ui.label(lab, "rt-sub"), (i % 5) * 2, i // 5, 1, 1)
            g.attach(b, (i % 5) * 2 + 1, i // 5, 1, 1)
        m.add(g)
        self.tname = ui.entry("", "Theme name", 20)
        self.code = ui.entry("", "RET1-...", 50)
        m.add(ui.hbox(self.tname, ui.button("Save theme", self.save_theme), ui.button("Delete theme", self.del_theme)))
        m.add(ui.hbox(self.code, ui.button("Import code", self.import_code), ui.button("Copy code of this theme",
                                                                                       self.export_code)))

        b = self.card("Behaviour")
        self.unit = ui.combo(["°C", "°F"], 0 if s.get("temp_unit") == "C" else 1,
                             lambda t: s.set("temp_unit", "C" if t == "°C" else "F"))
        self.interval = ui.combo(["1", "2", "5"], ["1", "2", "5"].index(str(s.get("interval", 1) or 1)),
                                 lambda t: s.set("interval", int(t)))
        pages = list(self.app.pages)
        self.start = ui.combo([self.app.pages[p].title for p in pages],
                              pages.index(s.get("start_page")) if s.get("start_page") in pages else 0,
                              lambda t: s.set("start_page", pages[self.start.get_active()]))
        styles = [("cores", "CPU cores live"), ("wave", "Load wave"), ("off", "Off")]
        cur = s.get("banner_style") or "cores"
        self.banner = ui.combo([n for _, n in styles], [k for k, _ in styles].index(cur) if cur in dict(styles) else 0,
                               lambda t: s.set("banner_style", dict((n, k) for k, n in styles)[t]))
        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        for i, (lab, w) in enumerate([("Temperature unit", self.unit), ("Dashboard refresh (s)", self.interval),
                                      ("Open on", self.start), ("Dashboard banner", self.banner)]):
            grid.attach(ui.label(lab, "rt-sub"), 0, i, 1, 1)
            grid.attach(w, 1, i, 1, 1)
        b.add(grid)
        self.login = Gtk.CheckButton(label="Start ReTweaks when I sign in")
        self.login.set_active(AUTOSTART.exists())
        self.login.connect("toggled", self.toggle_login)
        if distro.compositor() != "hyprland":     # Hyprland doesn't run XDG autostart entries
            b.add(self.login)
        b.add(ui.button("Show the welcome tour again", lambda: __import__(
            "retweaks.pages.help", fromlist=["welcome_tour"]).welcome_tour(self.app)))

        u = self.card("Updates", "New versions come from github.com/w1zr/ReTweaks-Linux/releases.")
        self.auto_upd = Gtk.CheckButton(label="Check for updates automatically (once a day, when ReTweaks starts)")
        self.auto_upd.set_active(s.get("update_auto_check") is not False)
        self.auto_upd.connect("toggled", lambda b: s.set("update_auto_check", b.get_active()))
        u.add(self.auto_upd)
        self.upd_check_btn = ui.button("Check now", self.check_update, "rt-primary")
        self.upd_install_btn = ui.button("Install update (admin)", self.install_update)
        self.upd_install_btn.set_sensitive(False)
        u.add(ui.hbox(self.upd_check_btn, self.upd_install_btn,
                      ui.button("Open releases page", lambda: ui.open_uri(updater.RELEASES))))
        self.upd_info = ui.label(self._last_check_text(), "rt-sub", selectable=True)
        u.add(self.upd_info)
        self.release = None

        ab = self.card("About")
        ab.add(ui.label(f"{BRAND} {VERSION} for CyberDeck OS. Linux port of RETWEAKS (GPL-3.0-only).\n"
                        "Real functionality only: every control does a real system action and shows the true result.",
                        "rt-sub"))
        ab.add(ui.hbox(ui.button("Report a problem", lambda: ui.open_uri("https://github.com/w1zr/ReTweaks/issues")),
                       ui.button("Open settings folder", lambda: ui.open_folder(str(config_dir())))))

    # ---- updates
    def _last_check_text(self):
        t = settings().get("update_last_check")
        return f"You have {VERSION}. " + (f"Last check: {time.strftime('%Y-%m-%d %H:%M', time.localtime(t))}."
                                          if t else "Not checked yet.")

    def check_update(self, then=None):
        self.upd_check_btn.set_sensitive(False)
        self.say("Checking GitHub for a new version...")

        def work():
            try:
                return updater.check()
            except Exception as e:                 # network errors are shown, not hidden
                return ("error", updater.error_text(e))

        def done(r):
            self.upd_check_btn.set_sensitive(True)
            if r[0] == "error":
                self.say(r[1], False)
                self.upd_info.set_text(self._last_check_text() + " " + r[1])
                return
            self.release, msg = r
            self.say(msg)
            text = self._last_check_text() + "\n" + msg
            if self.release:
                notes = self.release["notes"]
                text += "\n\n" + (notes[:1500] + ("..." if len(notes) > 1500 else "") if notes else "")
                if distro.family() != "arch":
                    text += "\nOn this system, download it from the releases page (automatic install is for Arch)."
                elif not self.release["package"]:
                    text += "\nThis release has no Arch package yet; use the releases page."
            self.upd_info.set_text(text.strip())
            self.upd_install_btn.set_sensitive(bool(self.release and self.release["package"]
                                                    and distro.family() == "arch"))
            if then:
                then(self.release)
        ui.bg(work, done)

    def install_update(self):
        rel = self.release
        if not rel or not ui.confirm(self.app, f"Install ReTweaks {rel['version']}?",
                                     f"Downloads {rel['package']} from GitHub, checks it against the release's "
                                     "SHA256SUMS and installs it with pacman. Restart ReTweaks afterwards.",
                                     "Install"):
            return
        self.upd_install_btn.set_sensitive(False)

        def then(ok, msg):
            log_activity(f"Update to {rel['version']}: {msg.splitlines()[0] if msg else ''}", ok)
            self.upd_info.set_text(msg)
            self.upd_install_btn.set_sensitive(not ok)
            if ok:
                self.app.toast(f"ReTweaks {rel['version']} installed. Restart ReTweaks to use it.")
        self.run_root(root, "self-update", rel["version"], then=then, busy=f"Installing ReTweaks {rel['version']}...")

    def set_theme(self, name):
        s = settings()
        s.set("theme", name)
        theme.apply(name, s.get("custom_themes"), s.get("accent"))
        getattr(self.app, "refresh_icons", lambda: None)()
        self.app.queue_draw()
        log_activity(f"Theme: {name}")

    def set_accent(self):
        v = self.accent.get_text().strip()
        if v and not theme.HEX.match(v):
            self.say("Use a colour like #3b82f6.", False)
            return
        settings().set("accent", v)
        self.set_theme(settings().get("theme"))
        self.say("Accent applied.")

    def _colors(self):
        out = {}
        for k, b in self.colors.items():
            r = b.get_rgba()
            out[k] = "#%02x%02x%02x" % (int(r.red * 255), int(r.green * 255), int(r.blue * 255))
        return out

    def save_theme(self, name=None, colors=None):
        name = (name or self.tname.get_text()).strip()[:30]
        if not name or name in theme.THEMES:
            self.say("Give it a new name (built-in theme names can't be reused).", False)
            return
        ct = dict(settings().get("custom_themes") or {})
        ct[name] = colors or self._colors()
        settings().set("custom_themes", ct)
        self.theme.append_text(name)
        self.theme.set_active(len(self.theme.get_model()) - 1)
        self.say(f"Theme '{name}' saved.")

    def del_theme(self):
        name = self.theme.get_active_text()
        ct = dict(settings().get("custom_themes") or {})
        if name not in ct:
            self.say("Only your own themes can be deleted.", False)
            return
        del ct[name]
        settings().set("custom_themes", ct)
        self.theme.remove(self.theme.get_active())
        self.theme.set_active(0)

    def import_code(self):
        try:
            name, colors = theme.from_code(self.code.get_text())
        except ValueError as e:
            self.say(str(e), False)
            return
        if name in theme.THEMES or name in (settings().get("custom_themes") or {}):
            name = name[:26] + " (2)"
        self.save_theme(name, colors)

    def export_code(self):
        name = self.theme.get_active_text()
        self.code.set_text(theme.share_code(name, theme.current))
        ui.copy_to_clipboard(self.code.get_text())
        self.say("Code copied.")

    def toggle_login(self, b):
        if b.get_active():
            AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
            AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=ReTweaks\nExec=retweaks\nIcon=retweaks\n"
                                 "X-GNOME-Autostart-enabled=true\n")
        else:
            AUTOSTART.unlink(missing_ok=True)
        log_activity(f"Start at sign-in: {'on' if b.get_active() else 'off'}")


def Gdk_rgba(hexcolor):
    from gi.repository import Gdk
    r = Gdk.RGBA()
    r.parse(hexcolor)
    return r
