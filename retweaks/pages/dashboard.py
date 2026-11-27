import time

import psutil
from gi.repository import GLib, Gtk

from .. import ui
from ..core import games_data, system, tweaks
from ..util import fmt_temp, human_bytes, settings


def greeting():
    h = time.localtime().tm_hour
    return "Good morning" if 5 <= h < 12 else "Good afternoon" if 12 <= h < 18 else "Good evening"


class Dashboard(ui.Page):
    title = "Dashboard"
    subtitle = "Live readings from this PC. Anything Linux can't report shows Unavailable."
    keywords = "home cpu ram gpu network disk live game mode"

    def build(self):
        self.live = system.Live()
        self.timer = None

        # ---- hero: greeting, this PC, live CPU banner
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.get_style_context().add_class("rt-hero")
        top = Gtk.Box(spacing=12)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.hello = ui.label(greeting(), "rt-hero-title", wrap=False)
        self.summary = ui.label("Reading this PC...", "rt-sub", selectable=True)
        words.pack_start(self.hello, False, False, 0)
        words.pack_start(self.summary, False, False, 0)
        top.pack_start(words, True, True, 0)
        self.gm_pill = ui.label("", "rt-pill", wrap=False)
        self.gm_pill.set_valign(Gtk.Align.START)
        top.pack_end(self.gm_pill, False, False, 0)
        hero.pack_start(top, False, False, 0)
        style = settings().get("banner_style") or "cores"
        self.banner = ui.Banner(style if style in ("cores", "wave") else "cores")
        hero.pack_start(self.banner, False, False, 0)
        self.banner.set_no_show_all(style == "off")
        self.cpu_line = ui.label("", "rt-muted", wrap=False)
        hero.pack_start(self.cpu_line, False, False, 0)
        self.body.pack_start(hero, False, False, 0)
        ui.bg(self._summary, lambda t: self.summary.set_text(t if isinstance(t, str) else ""))

        # ---- four rings with a sparkline each
        grid = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.body.pack_start(grid, False, False, 0)
        self.tiles = {}
        for i, (key, name) in enumerate([("cpu", "CPU"), ("ram", "Memory"), ("gpu", "GPU"), ("disk", "Disk (/)")]):
            c = ui.Card(name)
            ring = ui.Ring(118, 10)
            ring.set_halign(Gtk.Align.CENTER)
            small = ui.label("", "rt-muted", xalign=0.5)
            small.set_justify(Gtk.Justification.CENTER)
            g = ui.Graph(maximum=100, height=36)
            c.add(ring)
            c.add(small)
            c.add(g)
            grid.attach(c, i, 0, 1, 1)
            self.tiles[key] = (ring, small, g)

        io = Gtk.Grid(column_spacing=14, row_spacing=14, column_homogeneous=True)
        self.body.pack_start(io, False, False, 0)
        for i, (key, name) in enumerate([("net", "Network"), ("io", "Disk activity")]):
            c = ui.Card(name)
            big = ui.label("…", "rt-mid", wrap=False)
            small = ui.label("", "rt-muted")
            g = ui.Graph(maximum=0, height=44)
            c.add(ui.hbox(big, small, spacing=14))
            c.add(g)
            io.attach(c, i, 0, 1, 1)
            self.tiles[key] = (big, small, g)

        # ---- quick start tiles (same as the Windows Quick Start)
        q = self.card("Quick start")
        tiles = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        for i, (t, sub, ic, pid) in enumerate([
                ("Presets", "Tune this PC in one click", "tweaks", "tweaks"),
                ("Health Check", "Find and fix problems", "health", "health"),
                ("AI assistant", "Ask about this PC, offline", "ai", "ai"),
                ("App Starter", "Install apps safely", "apps", "apps"),
                ("Cleanup", "Free up disk space", "storage", "storage"),
                ("Drivers", "Check your drivers", "drivers", "drivers")]):
            tiles.attach(ui.tile(t, sub, ic, lambda p=pid: self.app.show_page(p)), i % 3, i // 3, 1, 1)
        q.add(tiles)

        act = self.card("Game Mode")
        self.gm_label = ui.label("", "rt-sub")
        act.add(self.gm_label)
        act.add(ui.button("Toggle Game Mode", self._game_mode, "rt-primary",
                          "CPU governor to performance while on; back to the previous governor when off."))
        self.reco = ui.label("", "rt-sub")
        act.add(self.reco)
        ui.bg(tweaks.recommend, lambda r: self.reco.set_text(
            f"Recommended preset: {tweaks.PRESETS[r[0]][0]} - {r[1]}" if isinstance(r, tuple) and r[0] != "error"
            else ""))
        self.games = ui.label("", "rt-sub")
        act.add(self.games)
        self._gm_state()

    def _summary(self):
        b, c, m = system.board_info(), system.cpu_info(), system.memory_info()
        g = system.gpus()
        parts = [" ".join(x for x in (b["vendor"], b["product"]) if x) or "Unknown system", c["model"] or "CPU",
                 ", ".join(x["renderer"] or x["name"] for x in g) or "GPU unavailable",
                 f"{human_bytes(m['total'])} RAM"]
        return "  ·  ".join(parts)

    def shown(self):
        self.hello.set_text(greeting())
        if self.timer is None:
            interval = int(settings().get("interval", 1) or 1)
            self.timer = GLib.timeout_add_seconds(interval, self._tick)
            self._tick()

    def hidden(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def _tick(self):
        ui.bg(self.live.sample, self._show)
        return True

    def _show(self, s):
        if isinstance(s, tuple):
            return
        self.banner.set(s["per_cpu"], s["cpu"])
        self.cpu_line.set_text(f"{len(s['per_cpu'])} threads · {s['cpu_mhz'] or 'Unavailable'} MHz · "
                               f"load average {s['load'][0]:.2f}")
        ring, sm, g = self.tiles["cpu"]
        ring.set(s["cpu"], f"{s['cpu']:.0f}%", "load")
        sm.set_text(f"{fmt_temp(s['cpu_temp'])}")
        g.push(s["cpu"])
        ring, sm, g = self.tiles["ram"]
        pct = 100 * s["ram_used"] / s["ram_total"]
        ring.set(pct, f"{pct:.0f}%", "in use")
        sm.set_text(f"{human_bytes(s['ram_used'])} of {human_bytes(s['ram_total'])}")
        g.push(pct)
        ring, sm, g = self.tiles["gpu"]
        gpu = s["gpu"]
        if gpu:
            ring.set(gpu["load"], f"{gpu['load']}%", "load")
            sm.set_text(f"VRAM {human_bytes(gpu['vram_used'])} of {human_bytes(gpu['vram_total'])}"
                        if gpu.get("vram_used") else gpu["source"])
            g.push(gpu["load"])
        else:
            ring.set(None, "N/A", "no load data")
            sm.set_text("This GPU driver doesn't report load")
            g.push(None)
        ring, sm, g = self.tiles["disk"]
        pct = 100 * s["root_used"] / s["root_total"]
        ring.set(pct, f"{pct:.0f}%", "used")
        sm.set_text(f"{human_bytes(s['root_total'] - s['root_used'])} free")
        g.push(pct)
        b, sm, g = self.tiles["net"]
        b.set_text(f"↓ {human_bytes(s['net_down'])}/s")
        sm.set_text(f"↑ {human_bytes(s['net_up'])}/s")
        g.push(s["net_down"])
        b, sm, g = self.tiles["io"]
        if s["disk_read"] is None:
            b.set_text("Unavailable")
        else:
            b.set_text(f"R {human_bytes(s['disk_read'])}/s")
            sm.set_text(f"W {human_bytes(s['disk_write'])}/s")
            g.push(s["disk_read"] + s["disk_write"])
        self.games.set_text(self._running_games())

    def _running_games(self):
        found = []
        try:
            names = []
            for p in psutil.process_iter(["name", "cmdline"]):
                names.append(((p.info["name"] or "") + " " + " ".join(p.info["cmdline"] or [])).lower())
            for game, d in games_data.GAMES.items():
                exe = d["exe"].lower().replace(".exe", "")
                if game.startswith("Minecraft"):
                    if any("minecraft" in n and "java" in n for n in names):
                        found.append(game)
                elif any(exe in n for n in names):
                    found.append(game)
        except Exception:
            pass
        return ("Game running: " + ", ".join(found)) if found else "No supported game is running."

    # ---- game mode: CPU governor performance, restored when turned off
    def _gm_state(self):
        cur = system.cpu_info()["governor"]
        on = settings().get("game_mode_prev_governor") is not None
        if cur is None:
            self.gm_label.set_text("Game Mode: unavailable here (no CPU frequency control, common in virtual "
                                   "machines).")
        else:
            self.gm_label.set_text(f"Game Mode: {'ON' if on else 'off'} · CPU governor now: {cur}")
        self.gm_pill.set_text("Game Mode ON" if on else ("Game Mode off" if cur else "Game Mode N/A"))

    def _game_mode(self):
        from ..util import root
        s = settings()
        prev = s.get("game_mode_prev_governor")
        cur = system.cpu_info()["governor"]
        if cur is None:
            self.say("Game Mode needs CPU frequency control, which this machine doesn't have.", False)
            return

        def work():
            if prev is None:
                ok, msg = root("governor", "performance", "runtime")
                if ok:
                    s.set("game_mode_prev_governor", cur)
                return ok, "Game Mode on. " + msg
            ok, msg = root("governor", prev, "runtime")
            if ok:
                s.set("game_mode_prev_governor", None)
            return ok, "Game Mode off. " + msg
        self.run_root(work, then=lambda ok, m: self._gm_state())
