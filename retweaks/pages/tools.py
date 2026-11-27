import shlex
import shutil

from .. import ui
from ..util import have, run

SHORTCUTS = [("CyberDeck Settings", ["cyberdeck-settings"]), ("Terminal", ["kitty"]), ("Files", ["nautilus"]),
             ("Task Manager", ["xfce4-taskmanager"]), ("Terminal", ["xfce4-terminal"]), ("Files", ["thunar"]),
             ("Text editor", ["mousepad"]), ("Settings", ["xfce4-settings-manager"]),
             ("Display", ["xfce4-display-settings"]), ("Power", ["xfce4-power-manager-settings"]),
             ("Sound", ["pavucontrol"]), ("Network connections", ["nm-connection-editor"]),
             ("Session and startup", ["xfce4-session-settings"]), ("Keyboard shortcuts", ["xfce4-keyboard-settings"]),
             ("Screenshot", ["xfce4-screenshooter"])]

REPORTS = {
    "Services": ["systemctl", "list-units", "--type=service", "--no-pager", "--no-legend"],
    "Services enabled at boot": ["systemctl", "list-unit-files", "--type=service", "--state=enabled", "--no-pager",
                                 "--no-legend"],
    "Scheduled tasks (timers)": ["systemctl", "list-timers", "--all", "--no-pager"],
    "Boot time": ["systemd-analyze", "blame", "--no-pager"],
    "Network profile": ["nmcli", "general", "status"],
    "Network diagnostics": None,
    "Recent errors (this boot)": ["journalctl", "-b", "-p", "err", "--no-pager", "-n", "200"],
}


def net_diag():
    out = []
    for title, cmd in (("Addresses", ["ip", "-brief", "address"]), ("Routes", ["ip", "route"]),
                       ("DNS", ["resolvectl", "status", "--no-pager"]), ("Connections", ["nmcli", "device", "status"])):
        rc, o, e = run(cmd, timeout=10)
        out.append(f"== {title} ==\n{o or e}")
    return "\n".join(out)


class Tools(ui.Page):
    title = "Run and system tools"
    subtitle = "Start any program, open the desktop's own tools, and read-only system reports."
    keywords = "run command task manager terminal services timers boot report diagnostics"

    def build(self):
        r = self.card("Run", "Starts a program directly (no shell), like the Run dialog.")
        self.cmd = ui.entry(placeholder="e.g. mousepad ~/notes.txt", width=50)
        self.cmd.connect("activate", lambda *_: self.run_cmd())
        r.add(ui.hbox(self.cmd, ui.button("Run", self.run_cmd, "rt-primary")))
        s = self.card("Desktop tools")
        from gi.repository import Gtk
        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_max_children_per_line(6)
        seen = set()
        for name, cmd in SHORTCUTS:
            if have(cmd[0]) and name not in seen:
                seen.add(name)
                fb.add(ui.button(name, lambda c=cmd: self.say(*reversed(ui.launch(c)))))
        s.add(fb)
        rp = self.card("Reports (read-only)")
        self.rep = ui.combo(list(REPORTS))
        rp.add(ui.hbox(self.rep, ui.button("Show", self.report), ui.button("Copy", lambda: ui.copy_to_clipboard(
            ui.get_text(self.out)))))
        self.out = ui.text_view(height=320)
        rp.add(self.out)

    def run_cmd(self):
        try:
            argv = shlex.split(self.cmd.get_text())
        except ValueError as e:
            self.say(str(e), False)
            return
        if not argv:
            return
        argv[1:] = [a.replace("~", str(__import__("pathlib").Path.home()), 1) if a.startswith("~") else a
                    for a in argv[1:]]
        if not shutil.which(argv[0]):
            self.say(f"{argv[0]} isn't installed or isn't a program.", False)
            return
        ok, msg = ui.launch(argv)
        self.say(msg, ok)

    def report(self):
        name = self.rep.get_active_text()
        cmd = REPORTS[name]

        def work():
            if cmd is None:
                return net_diag()
            rc, o, e = run(cmd, timeout=30)
            return o or e or "(empty)"
        ui.set_text(self.out, "Loading...")
        ui.bg(work, lambda t: ui.set_text(self.out, t if isinstance(t, str) else t[1]))
