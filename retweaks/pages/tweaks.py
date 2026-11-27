from gi.repository import Gtk

from .. import ui
from .ai import help_button
from ..core import tweaks as T


class Tweaks(ui.Page):
    title = "Tweaks and presets"
    subtitle = ("Each row shows the real current state. The original value is saved before the first change, "
                "so Undo puts back exactly what was there. Admin changes ask for your password once.")
    keywords = "tweak preset optimize max fps esports undo sysctl services governor privacy"

    def build(self):
        pc = self.card("Presets", "A preset only ticks its tweaks below. Untick or add, then Apply selected.")
        self.preset = ui.combo([name for name, _ in T.PRESETS.values()])
        pc.add(ui.hbox(self.preset, ui.button("Load preset", self.load_preset), ui.button("Select Safe only",
                                                                                          self.safe_only),
                       ui.button("Clear selection", lambda: self._select(set()))))
        self.reco = ui.label("", "rt-sub")
        pc.add(self.reco)
        ui.bg(T.recommend, lambda r: self.reco.set_text(f"Recommended for this PC: {T.PRESETS[r[0]][0]} - {r[1]}")
              if r[0] != "error" else None)
        self.search = ui.entry(placeholder="Search tweaks...", width=28)
        self.search.connect("changed", lambda *_: self._filter())
        self.body.pack_start(ui.hbox(ui.button("Apply selected", self.apply_selected, "rt-primary"),
                                     ui.button("Undo selected", self.undo_selected),
                                     ui.button("Undo everything", self.undo_all, "rt-danger"),
                                     ui.button("Refresh state", self.refresh), self.search,
                                     help_button(self, "Which ReTweaks tweaks and preset make sense for my PC, and "
                                                       "which should I avoid?")), False, False, 0)
        self.rows = {}
        for cat in T.CATEGORIES:
            c = self.card(cat)
            for t in [t for t in T.TWEAKS if t["cat"] == cat]:
                cb = Gtk.CheckButton()
                state = ui.label("…", "rt-sub", wrap=False)
                state.set_size_request(110, -1)
                name = ui.label(f"{t['name']}  ·  {t['risk']}" + ("  ·  one-time" if t["kind"] == "oneshot" else ""),
                                "rt-card-title", wrap=False)
                desc = ui.label(t["desc"], "rt-muted")
                row = ui.hbox(cb, ui.vbox(name, desc, spacing=2), spacing=10)
                row.pack_end(state, False, False, 0)
                c.add(row)
                self.rows[t["id"]] = (cb, state, row, t)
        self.refresh()

    def refresh(self):
        self.say("Reading current state...")

        def work():
            return {tid: T.state(t) for tid, (_, _, _, t) in self.rows.items()}

        def done(states):
            if isinstance(states, tuple):
                self.say(states[1], False)
                return
            changed = set(T.changed_ids())
            for tid, (st, why) in states.items():
                cb, lb, row, t = self.rows[tid]
                text = {"on": "On", "off": "Off", "action": "Action", "unavailable": "Unavailable"}[st]
                if tid in changed and st == "on":
                    text += " (by ReTweaks)"
                lb.set_text(text)
                lb.set_tooltip_text(why or None)
                ctx = lb.get_style_context()
                for c in ("rt-good", "rt-muted"):
                    ctx.remove_class(c)
                ctx.add_class("rt-good" if st == "on" else "rt-muted" if st == "unavailable" else "rt-sub")
                cb.set_sensitive(st != "unavailable")
            self.say("")
        ui.bg(work, done)

    def _filter(self):
        q = self.search.get_text().lower()
        for cb, lb, row, t in self.rows.values():
            row.set_visible(not q or q in f"{t['name']} {t['desc']} {t['cat']}".lower())

    def _select(self, ids):
        for tid, (cb, *_rest) in self.rows.items():
            cb.set_active(tid in ids and cb.get_sensitive())

    def load_preset(self):
        key = list(T.PRESETS)[self.preset.get_active()]
        self._select(set(T.PRESETS[key][1]))
        self.say(f"{T.PRESETS[key][0]}: {len(T.PRESETS[key][1])} tweaks ticked. Review, then Apply selected.")

    def safe_only(self):
        for cb, lb, row, t in self.rows.values():
            if t["risk"] != "Safe":
                cb.set_active(False)

    def _selected(self):
        return [t for cb, lb, row, t in self.rows.values() if cb.get_active()]

    def apply_selected(self):
        sel = self._selected()
        if not sel:
            self.say("Tick some tweaks first.", False)
            return
        if not ui.confirm(self.app, f"Apply {len(sel)} tweak(s)?", "\n".join("• " + t["name"] for t in sel), "Apply"):
            return
        self.run_root(lambda: self._many(T.apply, sel), busy="Applying...", then=lambda ok, m: self.refresh())

    def undo_selected(self):
        sel = [t for t in self._selected() if t["kind"] != "oneshot"]
        if sel:
            self.run_root(lambda: self._many(T.undo, sel), busy="Undoing...", then=lambda ok, m: self.refresh())

    def undo_all(self):
        ids = T.changed_ids()
        if not ids:
            self.say("ReTweaks hasn't changed anything that can be undone.")
            return
        if ui.confirm(self.app, "Undo everything?", f"Puts back the original values of {len(ids)} tweak(s).",
                      "Undo everything"):
            self.run_root(lambda: self._summ(T.undo_everything()), then=lambda ok, m: self.refresh())

    def _many(self, fn, sel):
        return self._summ([fn(t) for t in sel])

    @staticmethod
    def _summ(res):
        bad = [m for ok, m in res if not ok]
        good = [m for ok, m in res if ok]
        return (not bad), f"{len(good)} done." + ("  Problems: " + " | ".join(bad) if bad else "")
