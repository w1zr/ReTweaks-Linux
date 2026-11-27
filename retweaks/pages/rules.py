import os

import psutil
from gi.repository import GLib

from .. import ui
from ..core import system
from ..util import log_activity, root, settings

PRIORITIES = {"High (-10)": -10, "Above normal (-5)": -5, "Normal (0)": 0, "Below normal (10)": 10, "Idle (19)": 19}
PROTECTED = {"systemd", "Xorg", "xfwm4", "xfce4-panel", "xfce4-session", "pipewire", "wireplumber",
             "pipewire-pulse", "dbus-daemon", "lightdm", "NetworkManager", "retweaks", "python3"}


def _procs(name):
    out = []
    for p in psutil.process_iter(["pid", "name", "uids", "cmdline"]):
        try:
            if p.info["name"] == name and p.info["uids"].real == os.getuid():
                out.append(p)
        except (psutil.Error, AttributeError):
            pass
    return out


def apply_rule(rule):
    """Sets the nice value of every running copy. Lowering priority needs no password; raising it does."""
    n = PRIORITIES.get(rule["priority"], 0)
    done = 0
    for p in _procs(rule["name"]):
        try:
            if p.nice() == n:
                continue
            if n >= p.nice():
                p.nice(n)
            else:
                ok, msg = root("renice", p.pid, n)
                if not ok:
                    return False, msg
            done += 1
        except psutil.Error as e:
            return False, str(e)
    return True, f"{rule['name']}: {done} process(es) set to {rule['priority']}."


class Rules(ui.Page):
    title = "Program rules and game mode"
    subtitle = ("CPU priority per program, background calming, and automatic Game Mode while a chosen game runs. "
                "Rules are applied while ReTweaks is open (no background service is installed).")
    keywords = "priority nice renice program rules calm background game mode auto"

    def build(self):
        c = self.card("Rules")
        sw, self.view, self.store = ui.make_list(["Program (process name)", "Priority", "Auto Game Mode"],
                                                 [str, str, bool])
        sw.set_min_content_height(160)
        c.add(sw)
        running = sorted({p.info["name"] for p in psutil.process_iter(["name", "uids"])
                          if p.info["uids"] and p.info["uids"].real == os.getuid() and p.info["name"]
                          and p.info["name"] not in PROTECTED})
        self.prog = ui.combo(running)
        self.prog_entry = self.prog
        self.prio = ui.combo(list(PRIORITIES), 1)
        from gi.repository import Gtk
        self.auto = Gtk.CheckButton(label="Game Mode while it runs")
        c.add(ui.hbox(self.prog, self.prio, self.auto, ui.button("Add rule", self.add_rule),
                      ui.button("Remove selected", self.remove_rule), ui.button("Apply now", self.apply_all, "rt-primary")))
        c.add(ui.label("Programs started by you only. System processes are never changed. Raising priority above "
                       "Normal asks for your password.", "rt-muted"))
        self.state = ui.label("", "rt-sub")
        c.add(self.state)
        self.reload()
        self.timer = GLib.timeout_add_seconds(3, self._watch)
        self.gm_on_for = None

    def rules(self):
        return list(settings().get("program_rules") or [])

    def reload(self):
        self.store.clear()
        for r in self.rules():
            self.store.append([r["name"], r["priority"], bool(r.get("auto_game_mode"))])

    def add_rule(self):
        name = self.prog.get_active_text()
        if not name:
            return
        rules = [r for r in self.rules() if r["name"] != name]
        rules.append({"name": name, "priority": self.prio.get_active_text(), "auto_game_mode": self.auto.get_active()})
        settings().set("program_rules", rules)
        log_activity(f"Program rule: {name} -> {self.prio.get_active_text()}")
        self.reload()
        self.say(f"Rule saved for {name}.")

    def remove_rule(self):
        model, it = self.view.get_selection().get_selected()
        if it:
            name = model[it][0]
            settings().set("program_rules", [r for r in self.rules() if r["name"] != name])
            self.reload()

    def apply_all(self):
        def work():
            res = [apply_rule(r) for r in self.rules()]
            bad = [m for ok, m in res if not ok]
            return not bad, " ".join(m for _, m in res) or "No rules yet."
        self.run_root(work)

    def _watch(self):
        """Every 3 s: re-apply lowering rules to new processes, and switch Game Mode for auto rules."""
        rules = self.rules()
        for r in rules:
            if PRIORITIES.get(r["priority"], 0) >= 0:
                for p in _procs(r["name"]):
                    try:
                        if p.nice() < PRIORITIES[r["priority"]]:
                            p.nice(PRIORITIES[r["priority"]])
                    except psutil.Error:
                        pass
        auto = [r["name"] for r in rules if r.get("auto_game_mode")]
        running = next((n for n in auto if _procs(n)), None)
        s = settings()
        if running and self.gm_on_for is None and s.get("game_mode_prev_governor") is None:
            gov = system.cpu_info()["governor"]
            if gov:
                ok, msg = root("governor", "performance", "runtime")
                if ok:
                    s.set("game_mode_prev_governor", gov)
                    self.gm_on_for = running
                    log_activity(f"Auto Game Mode on for {running}")
            else:
                self.state.set_text(f"{running} is running, but Game Mode is unavailable here (no cpufreq).")
        elif not running and self.gm_on_for:
            prev = s.get("game_mode_prev_governor")
            if prev:
                root("governor", prev, "runtime")
                s.set("game_mode_prev_governor", None)
            log_activity(f"Auto Game Mode off ({self.gm_on_for} closed)")
            self.gm_on_for = None
        if self.gm_on_for:
            self.state.set_text(f"Game Mode is on because {self.gm_on_for} is running.")
        return True
