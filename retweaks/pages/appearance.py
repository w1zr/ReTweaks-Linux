import os
import re
import shutil
from pathlib import Path

from gi.repository import GdkPixbuf, Gtk

from .. import ui
from ..util import data_dir, log_activity, run, settings

FIT = {"Fill (zoom)": 5, "Fit (scaled)": 4, "Stretch": 3, "Center": 1, "Tile": 2, "Span all monitors": 6}
GRADIENTS = {"Ocean glow": ("#0b1f3a", "#1a8fbf"), "Purple dusk": ("#1a0b2e", "#7b3fa0"),
             "Forest light": ("#0c2416", "#3f8f5a"), "Carbon": ("#0a0a0a", "#2b2b2b"),
             "Ember horizon": ("#1a0a05", "#d0571b"), "Midnight blue": ("#05070f", "#1c2d5a")}


def backdrop_props():
    rc, out, _ = run(["xfconf-query", "-c", "xfce4-desktop", "-l"], timeout=5)
    return [p for p in out.split() if re.search(r"/workspace\d+/last-image$", p)] if rc == 0 else []


def monitors_props():
    rc, out, _ = run(["xfconf-query", "-c", "xfce4-desktop", "-l"], timeout=5)
    mons = set(re.findall(r"(/backdrop/screen0/monitor[^/]+)/workspace\d+/", out)) if rc == 0 else set()
    return sorted(mons)


def cyberdeck():
    """CyberDeck OS on Hyprland: wallpapers are set with cyberdeck-wallpaper (saved and shown at sign-in)."""
    import shutil
    from ..core import distro
    return distro.session() == "wayland" and shutil.which("cyberdeck-wallpaper") is not None


def current_wallpaper():
    if cyberdeck():
        try:
            saved = (Path.home() / ".config" / "cyberdeck" / "wallpaper").read_text().strip()
        except OSError:
            saved = ""
        # nothing chosen yet: cyberdeck-wallpaper shows its default picture
        default = "/usr/share/backgrounds/cyberdeck/still-lake.png"
        return saved or (default if os.path.exists(default) else None)
    props = backdrop_props()
    if not props:
        return None
    rc, out, _ = run(["xfconf-query", "-c", "xfce4-desktop", "-p", props[0]], timeout=5)
    return out.strip() or None


def set_wallpaper(path, style):
    """Sets the picture on every monitor and workspace xfdesktop knows (and workspace0 of each monitor).
    On CyberDeck's Hyprland desktop it uses cyberdeck-wallpaper (fills the screen; also used at sign-in)."""
    if cyberdeck():
        rc, _, err = run(["cyberdeck-wallpaper", path], timeout=60)
        log_activity(f"Wallpaper set: {path}", rc == 0)
        return rc == 0, "Wallpaper set." if rc == 0 else (err.strip() or "cyberdeck-wallpaper failed.")
    props = set(backdrop_props())
    for m in monitors_props():
        props.add(f"{m}/workspace0/last-image")
    if not props:
        props = {"/backdrop/screen0/monitor0/workspace0/last-image"}
    for p in props:
        base = p.rsplit("/", 1)[0]
        run(["xfconf-query", "-c", "xfce4-desktop", "-p", p, "-n", "-t", "string", "-s", path], timeout=5)
        run(["xfconf-query", "-c", "xfce4-desktop", "-p", base + "/image-style", "-n", "-t", "int", "-s", str(style)],
            timeout=5)
    log_activity(f"Wallpaper set: {path}")
    return True, f"Wallpaper set on {len(props)} desktop(s)."


def make_gradient(name, w=2560, h=1440):
    from PIL import Image
    a, b = GRADIENTS[name]
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    small = Image.new("RGB", (1, 256))
    for y in range(256):
        t = y / 255
        small.putpixel((0, y), tuple(round(ca[i] + (cb[i] - ca[i]) * t) for i in range(3)))
    img = small.resize((w, h), Image.BICUBIC)
    out = data_dir() / "wallpapers" / (name.lower().replace(" ", "-") + ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return str(out)


def themes(kind):
    """Installed GTK themes ('gtk'), xfwm4 themes ('xfwm') or icon themes ('icons')."""
    dirs = [Path("/usr/share/themes"), Path.home() / ".themes", Path.home() / ".local/share/themes"]
    if kind == "icons":
        dirs = [Path("/usr/share/icons"), Path.home() / ".icons", Path.home() / ".local/share/icons"]
    out = set()
    for d in dirs:
        for t in d.glob("*") if d.is_dir() else []:
            if kind == "gtk" and (t / "gtk-3.0").is_dir():
                out.add(t.name)
            elif kind == "xfwm" and (t / "xfwm4").is_dir():
                out.add(t.name)
            elif kind == "icons" and (t / "index.theme").exists() and t.name not in ("default", "hicolor", "locolor"):
                if any((t / x).is_dir() for x in ("apps", "scalable", "48x48", "64x64", "16x16")):
                    out.add(t.name)
    return sorted(out)


def xf(channel, prop):
    rc, out, _ = run(["xfconf-query", "-c", channel, "-p", prop], timeout=5)
    return out.strip() if rc == 0 else ""


class Appearance(ui.Page):
    title = "Backgrounds and appearance"
    subtitle = "Desktop wallpaper, built-in gradients and the desktop's themes (XFCE settings, nothing else changed)."
    keywords = "wallpaper background theme icons dark light gradient desktop"

    def build(self):
        w = self.card("Wallpaper")
        self.preview = Gtk.Image()
        w.add(self.preview)
        self.cur = ui.label("", "rt-sub", selectable=True)
        w.add(self.cur)
        self.fit = ui.combo(list(FIT))
        w.add(ui.hbox(ui.button("Choose picture...", self.choose, "rt-primary"), ui.label("Fit", "rt-sub", wrap=False),
                      self.fit, ui.button("Restore previous", self.restore)))
        g = self.card("Gradient presets")
        row = Gtk.FlowBox()
        row.set_selection_mode(Gtk.SelectionMode.NONE)
        row.set_max_children_per_line(6)
        for name in GRADIENTS:
            row.add(ui.button(name, lambda n=name: self.gradient(n)))
        g.add(row)
        f = self.card("Favorites")
        self.favs = ui.combo([])
        f.add(ui.hbox(self.favs, ui.button("Use", self.use_fav), ui.button("Add current", self.add_fav),
                      ui.button("Remove", self.del_fav)))
        from ..core import distro
        if distro.session() == "wayland":
            self.fit.set_sensitive(not cyberdeck())
            if not cyberdeck() and distro.compositor() != "xfce":
                self.say("This Wayland desktop sets its wallpaper itself; ReTweaks can set it on XFCE and on "
                         "CyberDeck OS.", False)
            note = self.card("Desktop themes")
            note.add(ui.label("On Hyprland the look (colours, GTK and icon themes) comes from the desktop: on CyberDeck "
                              "OS use CyberDeck Settings > Appearance.", "rt-sub"))
            if shutil.which("cyberdeck-settings"):
                note.add(ui.button("Open CyberDeck Settings", lambda: ui.launch(["cyberdeck-settings"])))
            self.refresh()
            return
        t = self.card("Desktop themes")
        self.gtk = ui.combo(themes("gtk"))
        self.wm = ui.combo(themes("xfwm"))
        self.icons = ui.combo(themes("icons"))
        for combo, val in ((self.gtk, xf("xsettings", "/Net/ThemeName")), (self.wm, xf("xfwm4", "/general/theme")),
                           (self.icons, xf("xsettings", "/Net/IconThemeName"))):
            items = [r[0] for r in combo.get_model()]
            if val in items:
                combo.set_active(items.index(val))
        grid = ui.grid_rows([])
        for i, (lab, wdg) in enumerate([("Apps (GTK)", self.gtk), ("Window borders", self.wm), ("Icons", self.icons)]):
            grid.attach(ui.label(lab, "rt-sub"), 0, i, 1, 1)
            grid.attach(wdg, 1, i, 1, 1)
        t.add(grid)
        t.add(ui.button("Apply themes", self.apply_themes))
        self.refresh()

    def refresh(self):
        p = current_wallpaper()
        self.cur.set_text(f"Current: {p or 'Unavailable'}")
        try:
            self.preview.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(p, 320, 180, True) if p and
                                         os.path.exists(p) else None)
        except Exception:
            self.preview.clear()
        favs = settings().get("wallpaper_favorites") or []
        self.favs.remove_all()
        for x in favs:
            self.favs.append_text(x)
        if favs:
            self.favs.set_active(0)

    def _set(self, path):
        prev = current_wallpaper()
        if prev and prev != path:
            settings().set("wallpaper_previous", prev)
        ok, msg = set_wallpaper(path, FIT[self.fit.get_active_text()])
        self.say(msg, ok)
        self.refresh()

    def choose(self):
        p = ui.choose_file(self.app, "Choose a picture", filters=[("Pictures", ["*.png", "*.jpg", "*.jpeg", "*.webp",
                                                                                 "*.bmp", "*.svg", "*.gif"])])
        if p:
            self._set(p)

    def gradient(self, name):
        self._set(make_gradient(name))

    def restore(self):
        p = settings().get("wallpaper_previous")
        if not p or not os.path.exists(p):
            self.say("No earlier wallpaper saved.", False)
            return
        self._set(p)

    def add_fav(self):
        p = current_wallpaper()
        favs = settings().get("wallpaper_favorites") or []
        if p and p not in favs:
            settings().set("wallpaper_favorites", favs + [p])
        self.refresh()

    def use_fav(self):
        if self.favs.get_active_text():
            self._set(self.favs.get_active_text())

    def del_fav(self):
        p = self.favs.get_active_text()
        settings().set("wallpaper_favorites", [x for x in settings().get("wallpaper_favorites") or [] if x != p])
        self.refresh()

    def apply_themes(self):
        for ch, prop, combo in (("xsettings", "/Net/ThemeName", self.gtk), ("xfwm4", "/general/theme", self.wm),
                                ("xsettings", "/Net/IconThemeName", self.icons)):
            v = combo.get_active_text()
            if v:
                run(["xfconf-query", "-c", ch, "-p", prop, "-s", v], timeout=5)
        log_activity("Desktop themes changed")
        self.say("Themes applied.")
