import os

from gi.repository import Gtk

from .. import ui
from ..core import game_presets as GP
from ..core import games_data
from ..util import log_activity


class Games(ui.Page):
    title = "Games"
    subtitle = "Settings advice for 11 games, and safe editing of a game's own settings file."
    keywords = "game profiles config file minecraft apex rocket league cs2 valorant settings options.txt"

    def build(self):
        a = self.card("Game profiles", "Recommended in-game settings. These are the same on Linux and Windows.")
        self.game = ui.combo(list(games_data.GAMES), 0, lambda *_: self.show_game())
        self.tier = ui.combo(["Low", "Medium", "High"], 1, lambda *_: self.show_game())
        a.add(ui.hbox(self.game, self.tier, ui.button("Copy settings", self.copy)))
        self.tier_info = ui.label("", "rt-sub")
        a.add(self.tier_info)
        self.table = ui.label("", selectable=True)
        a.add(self.table)
        self.show_game()

        c = self.card("Config files", "Changes only keys that already exist in the file, shows a preview first, "
                                      "refuses while the game runs, and keeps backups (the original forever plus the "
                                      "10 newest).")
        self.cg = ui.combo([g.name for g in GP.GAMES] + ["Choose your own file..."], 0, lambda *_: self.load_cfg())
        self.ctier = ui.combo(["Low", "High", "Ultra", "Ultra Performance", "Custom (lines below)"], 0)
        c.add(ui.hbox(self.cg, self.ctier, ui.button("Preview", self.preview), ui.button("Apply", self.apply_cfg,
                                                                                          "rt-primary")))
        self.lock = Gtk.CheckButton(label="Lock the file (read-only) so the game can't overwrite it")
        self.lock.connect("toggled", self.toggle_lock)
        c.add(self.lock)
        self.cfg_info = ui.label("", "rt-sub", selectable=True)
        c.add(self.cfg_info)
        self.prev = ui.text_view(height=160)
        c.add(self.prev)
        self.backups = ui.combo([])
        c.add(ui.hbox(ui.label("Backups", "rt-sub", wrap=False), self.backups,
                      ui.button("Restore backup", self.restore)))
        self.path = None
        self.custom_fmt = None
        self.load_cfg()

    # ---- profiles
    def show_game(self):
        g = games_data.GAMES[self.game.get_active_text()]
        t = self.tier.get_active()
        self.tier_info.set_text(games_data.PRESET_INFO[self.tier.get_active_text()])
        lines = [f"{s[0]}: {s[1 + t]}" for s in g["settings"]]
        if g.get("tips"):
            lines += [""] + ["Tip: " + x for x in g["tips"]]
        self.table.set_text("\n".join(lines))

    def copy(self):
        ui.copy_to_clipboard(f"{self.game.get_active_text()} ({self.tier.get_active_text()})\n" + self.table.get_text())
        self.say("Settings copied.")

    # ---- config files
    def _game(self):
        i = self.cg.get_active()
        return GP.GAMES[i] if i < len(GP.GAMES) else None

    def _fmt(self):
        g = self._game()
        return g.fmt if g else self.custom_fmt

    def _gid(self):
        g = self._game()
        return g.id if g else "custom"

    def load_cfg(self):
        g = self._game()
        self.path = None
        if g is None:
            p = ui.choose_file(self.app, "Choose a game settings file")
            if not p:
                return
            try:
                text, _ = GP.read_text(p)
                self.custom_fmt = GP.detect_format(text)
            except Exception as e:
                self.say(f"Can't read that file: {e}", False)
                return
            self.path = p
            note = f"Format detected: {self.custom_fmt}. Type key = value lines in the box below, then Preview / Apply."
        else:
            files = g.find_files()
            self.path = files[0] if files else None
            note = g.note or ""
            if not self.path:
                note = ("Settings file not found. Start the game once so it creates it. Looked in: " +
                        "; ".join(os.path.expanduser(c) for c in g.candidates) + "\n" + note)
        self.cfg_info.set_text((f"File: {self.path}\n" if self.path else "") + note)
        self.lock.handler_block_by_func(self.toggle_lock)
        self.lock.set_active(bool(self.path) and GP.is_read_only(self.path))
        self.lock.set_sensitive(bool(self.path) and (g is None or g.lockable))
        self.lock.handler_unblock_by_func(self.toggle_lock)
        self._backups()

    def _changes(self):
        g = self._game()
        tier = self.ctier.get_active_text()
        if g is None or tier == "Custom (lines below)":
            ch = {}
            for line in ui.get_text(self.prev).splitlines():
                for sep in ("=", ":"):
                    if sep in line and not line.lstrip().startswith(("#", ";", "[")):
                        k, v = line.split(sep, 1)
                        ch[k.strip()] = v.strip()
                        break
            if not ch:
                return None, "Type the settings to change in the box as key = value lines, then Apply."
            return ch, None
        return g.presets.get(tier, {}), None

    def preview(self):
        if not self.path:
            self.say("No settings file selected.", False)
            return
        ch, err = self._changes()
        if err:
            self.say(err, False)
            return
        try:
            rows, missing = GP.preview(self.path, self._fmt(), ch)
        except Exception as e:
            self.say(str(e), False)
            return
        lines = [f"{k}: {old} -> {new}" for k, old, new in rows]
        if missing:
            lines.append("Not in this file (left alone): " + ", ".join(missing))
        self.say(f"{sum(1 for _, o, n in rows if str(o) != str(n))} setting(s) would change.")
        base = self.cfg_info.get_text().split("\n\nPreview:")[0]
        self.cfg_info.set_text(base + "\n\nPreview:\n" + "\n".join(lines))

    def apply_cfg(self):
        if not self.path:
            self.say("No settings file selected.", False)
            return
        ch, err = self._changes()
        if err:
            self.say(err, False)
            return
        if not ui.confirm(self.app, "Change the game's settings file?", f"{self.path}\nA backup is made first."):
            return
        try:
            ok, msg, _applied, _skipped = GP.apply_changes(self._gid(), self.path, self._fmt(), ch)
        except Exception as e:
            ok, msg = False, str(e)
        log_activity(f"Game file {self.path}: {msg}", ok)
        self.say(msg, ok)
        self._backups()

    def toggle_lock(self, cb):
        if self.path:
            try:
                GP.set_read_only(self.path, cb.get_active())
                self.say("File locked (read-only)." if cb.get_active() else "File unlocked.")
            except OSError as e:
                self.say(str(e), False)

    def _backups(self):
        self.backups.remove_all()
        self._blist = GP.list_backups(self._gid())
        for b in self._blist:
            self.backups.append_text(b["when"])
        if self._blist:
            self.backups.set_active(0)

    def restore(self):
        i = self.backups.get_active()
        if i < 0:
            return
        ok, msg = GP.restore_backup(self._gid(), self._blist[i])
        log_activity(f"Game backup restore: {msg}", ok)
        self.say(msg, ok)
        self._backups()
