import json
import shlex

from gi.repository import Gtk

from .. import ui
from ..core import distro
from ..util import log_activity, root, run, share_dir


def catalog():
    return json.loads((share_dir() / "apps.json").read_text(encoding="utf-8"))


def installed(pkgs):
    if not pkgs:
        return False
    if distro.family() == "arch":
        rc, out, _ = run(["pacman", "-Q", *pkgs], timeout=15)
        ok = {l.split()[0] for l in out.splitlines() if l.strip()}
    else:
        rc, out, _ = run(["dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev}\n", *pkgs], timeout=15)
        ok = {l.split()[0] for l in out.splitlines() if len(l.split()) > 1 and l.split()[1].startswith("ii")}
    return all(p in ok for p in pkgs)


def pkgs_of(a):
    return distro.pkg_name(a["packages"])


class Apps(ui.Page):
    title = "App Starter"
    subtitle = ("Install apps from your distribution's official repositories with one click (apt or pacman, "
                "verified by the distribution's signatures). No snaps, no downloads from other sites.")
    keywords = "install apps software steam vlc obs gimp libreoffice bundle"

    def build(self):
        self.cat = catalog()
        # only apps this Linux family can install from its official repositories
        self.cat["apps"] = [a for a in self.cat["apps"] if pkgs_of(a)]
        self.by_key = {a["key"]: a for a in self.cat["apps"]}
        self.cat["bundles"] = {k: [x for x in v if x in self.by_key] for k, v in self.cat["bundles"].items()}
        b = self.card("Bundles")
        self.bundle = ui.combo(list(self.cat["bundles"]))
        b.add(ui.hbox(self.bundle, ui.button("Tick bundle", self.tick_bundle),
                      ui.button("Install ticked", self.install_ticked, "rt-primary"),
                      ui.button("Clear ticks", lambda: [cb.set_active(False) for cb, *_ in self.rows.values()])))
        self.search = ui.entry(placeholder="Search apps...", width=24)
        self.search.connect("changed", lambda *_: self._filter())
        self.body.pack_start(self.search, False, False, 0)
        self.rows = {}
        cats = []
        for a in self.cat["apps"]:
            if a["category"] not in cats:
                cats.append(a["category"])
        for c in cats:
            card = self.card(c)
            for a in [x for x in self.cat["apps"] if x["category"] == c]:
                cb = Gtk.CheckButton()
                st = ui.label("", "rt-sub", wrap=False)
                btn = ui.button("Install", lambda a=a: self.install([a]))
                openb = ui.button("Open", lambda a=a: self.open(a))
                rm = ui.button("Remove", lambda a=a: self.remove_app(a), "rt-danger")
                row = ui.hbox(cb, ui.vbox(ui.label(a["name"], "rt-card-title", wrap=False),
                                          ui.label(a["desc"] + f"  ({' '.join(pkgs_of(a))})", "rt-muted"), spacing=2))
                for w in (rm, openb, btn, st):
                    row.pack_end(w, False, False, 0)
                card.add(row)
                self.rows[a["key"]] = (cb, st, btn, openb, rm, row, a)
        ui.bg(self._states, self._show_states)

    def _states(self):
        return {k: installed(pkgs_of(a)) for k, a in self.by_key.items()}

    def _show_states(self, st):
        if isinstance(st, tuple):
            return
        for k, inst in st.items():
            cb, lab, btn, openb, rm, row, a = self.rows[k]
            lab.set_text("Installed" if inst else "")
            btn.set_visible(not inst)
            openb.set_visible(inst and bool(a["run"]))
            rm.set_visible(inst)

    def _filter(self):
        q = self.search.get_text().lower()
        for cb, lab, btn, openb, rm, row, a in self.rows.values():
            row.set_visible(not q or q in f"{a['name']} {a['desc']} {a['category']}".lower())

    def tick_bundle(self):
        for k in self.cat["bundles"][self.bundle.get_active_text()]:
            self.rows[k][0].set_active(True)

    def install_ticked(self):
        apps = [r[6] for r in self.rows.values() if r[0].get_active()]
        if apps:
            self.install(apps)

    def install(self, apps):
        pk = [p for a in apps for p in pkgs_of(a)]
        if not ui.confirm(self.app, f"Install {len(apps)} app(s)?", ", ".join(a["name"] for a in apps) +
                          "\n\nFrom your distribution's official repositories. Needs an internet connection.", "Install"):
            return
        log_activity("Installing " + ", ".join(a["name"] for a in apps))
        self.run_root(root, "pkg-install", *pk, busy="Installing (this can take a few minutes)...",
                      then=lambda ok, m: ui.bg(self._states, self._show_states))

    def remove_app(self, a):
        if ui.confirm(self.app, f"Remove {a['name']}?", "Your files and settings stay.", "Remove"):
            self.run_root(root, "pkg-remove", *pkgs_of(a), then=lambda ok, m: ui.bg(self._states, self._show_states))

    def open(self, a):
        ok, msg = ui.launch(shlex.split(a["run"]))
        self.say(msg, ok)
