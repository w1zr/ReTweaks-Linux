"""Startup apps: XDG autostart entries (the Linux equivalent of the Run keys / Startup folder)."""

import configparser
import os
import shlex
from pathlib import Path

from gi.repository import Gtk

from .. import ui
from ..util import log_activity, run

USER = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"
SYSTEM = [Path("/etc/xdg/autostart")]


def _read(path):
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
        return dict(cp["Desktop Entry"])
    except (configparser.Error, KeyError, OSError):
        return None


def _enabled(d):
    if d.get("Hidden", "false").lower() == "true":
        return False
    if d.get("X-GNOME-Autostart-enabled", "true").lower() == "false":
        return False
    only = d.get("OnlyShowIn")
    if only and "XFCE" not in only.split(";"):
        return False
    if "XFCE" in (d.get("NotShowIn") or "").split(";"):
        return False
    return True


def list_entries():
    """[{file, name, exec, source, enabled, user_override}] (user entries override system ones with the same name)."""
    seen = {}
    for base in SYSTEM:
        for f in sorted(base.glob("*.desktop")) if base.is_dir() else []:
            d = _read(f)
            if d is not None:
                seen[f.name] = {"file": f.name, "name": d.get("Name", f.stem), "exec": d.get("Exec", ""),
                                "source": "System", "enabled": _enabled(d), "user_override": False}
    for f in sorted(USER.glob("*.desktop")) if USER.is_dir() else []:
        d = _read(f)
        if d is None:
            continue
        e = seen.get(f.name, {"file": f.name, "source": "You"})
        e.update({"name": d.get("Name", e.get("name", f.stem)), "exec": d.get("Exec", e.get("exec", "")),
                  "enabled": _enabled(d), "user_override": True})
        seen[f.name] = e
    return sorted(seen.values(), key=lambda e: e["name"].lower())


def set_enabled(fname, enabled):
    """Disabling a system entry writes a user copy with Hidden=true (the XDG way); the original file is untouched."""
    USER.mkdir(parents=True, exist_ok=True)
    target = USER / fname
    if not target.exists():
        src = next((b / fname for b in SYSTEM if (b / fname).exists()), None)
        if src is None:
            return False, "Entry not found."
        target.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    lines = [l for l in target.read_text(encoding="utf-8").splitlines()
             if not l.startswith(("Hidden=", "X-GNOME-Autostart-enabled="))]
    i = lines.index("[Desktop Entry]") + 1 if "[Desktop Entry]" in lines else 0
    lines.insert(i, f"Hidden={'false' if enabled else 'true'}")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log_activity(f"Startup: {'enabled' if enabled else 'disabled'} {fname}")
    return True, f"{'Enabled' if enabled else 'Disabled'} {fname}."


def add_entry(name, command):
    USER.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-") or "app"
    p = USER / f"retweaks-{safe}.desktop"
    shlex.split(command)  # raises on unbalanced quotes
    p.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\nHidden=false\n", encoding="utf-8")
    log_activity(f"Startup: added {name}")
    return p


class Startup(ui.Page):
    title = "Startup apps"
    subtitle = ("Programs that start when you sign in (~/.config/autostart and /etc/xdg/autostart). Disabling a "
                "system entry only hides it for you; it can be turned back on.")
    keywords = "autostart login boot startup programs"

    def build(self):
        from ..core import distro
        if distro.compositor() == "hyprland":
            self.card().add(ui.label(
                "Hyprland only starts the programs its own config starts, so these XDG autostart entries don't run "
                "here (they do on XFCE and GNOME). On Hyprland, start programs from your config: on CyberDeck OS add "
                "them to ~/.config/hypr/user.lua.", "rt-warn"))
        self.filter = ui.entry(placeholder="Filter...", width=20)
        self.filter.connect("changed", lambda *_: self.refresh())
        self.body.pack_start(ui.hbox(ui.button("Refresh", self.refresh), ui.button("Add program...", self.add_entry_dialog),
                                     ui.button("Remove selected (own entries)", self.remove_entry), self.filter),
                             False, False, 0)
        sw, self.view, self.store = ui.make_list(["Name", "Command", "From", "Starts", "file"],
                                                 [str, str, str, bool, str])
        self.view.get_column(4).set_visible(False)
        self.view.get_column(3).get_cells()[0].connect("toggled", self._toggled)
        sw.set_min_content_height(380)
        self.card().add(sw, expand=True)
        c = self.card("Login services")
        c.add(ui.label("System services that start at boot are on the Tools page (Services report) and in the "
                       "Tweaks page's Services category.", "rt-sub"))
        self.refresh()

    def refresh(self):
        q = self.filter.get_text().lower()
        self.store.clear()
        for e in list_entries():
            if q and q not in f"{e['name']} {e['exec']}".lower():
                continue
            self.store.append([e["name"], e["exec"], e["source"], e["enabled"], e["file"]])

    def _toggled(self, cell, path):
        row = self.store[path]
        ok, msg = set_enabled(row[4], not row[3])
        self.say(msg, ok)
        self.refresh()

    def add_entry_dialog(self):
        name = ui.ask_text(self.app, "Add a startup program", "Name:")
        if not name:
            return
        cmd = ui.ask_text(self.app, "Add a startup program", "Command to run (for example: thunar ~/Downloads):")
        if not cmd:
            return
        try:
            p = add_entry(name.strip(), cmd.strip())
            self.say(f"Added {p.name}.")
        except ValueError as e:
            self.say(f"That command can't be read: {e}", False)
        self.refresh()

    def remove_entry(self):
        model, it = self.view.get_selection().get_selected()
        if not it:
            return
        f = model[it][4]
        p = USER / f
        if model[it][2] != "You" or not p.exists():
            self.say("Only entries you added can be removed; disable system entries instead.", False)
            return
        if ui.confirm(self.app, "Remove startup entry?", f"Delete {p}?", "Remove"):
            p.unlink()
            log_activity(f"Startup: removed {f}")
            self.say(f"Removed {f}.")
            self.refresh()
