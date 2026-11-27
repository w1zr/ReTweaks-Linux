"""Audio mixer through pactl (PipeWire's PulseAudio interface) and the volume lock."""

import json

from gi.repository import GLib, Gtk

from .. import ui
from ..util import have, log_activity, run, settings


def pactl_json(kind):
    rc, out, _ = run(["pactl", "-f", "json", "list", kind], timeout=10)
    try:
        return json.loads(out) if rc == 0 else []
    except ValueError:
        return []


def default(kind):
    rc, out, _ = run(["pactl", f"get-default-{kind}"], timeout=5)
    return out.strip()


def vol_pct(obj):
    v = obj.get("volume") or {}
    vals = [int(str(c.get("value_percent", "0")).rstrip("%")) for c in v.values()]
    return round(sum(vals) / len(vals)) if vals else 0


class Audio(ui.Page):
    title = "Audio mixer and volume lock"
    subtitle = "Speakers, microphones and per-app volume. Volume lock holds a level even if a program changes it."
    keywords = "sound volume mixer microphone speaker default lock mute app"

    def build(self):
        if not have("pactl"):
            self.say("pactl (pulseaudio-utils) isn't installed.", False)
            return
        self.out_card = self.card("Output (speakers / headphones)")
        self.in_card = self.card("Input (microphone)")
        self.apps_card = self.card("Apps playing sound")
        self.widgets = {}
        for kind, card in (("sink", self.out_card), ("source", self.in_card)):
            combo = ui.combo([])
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
            scale.set_size_request(320, -1)
            scale.add_mark(100, Gtk.PositionType.BOTTOM, None)
            mute = Gtk.CheckButton(label="Mute")
            lock = Gtk.CheckButton(label="Lock volume at this level")
            card.add(ui.hbox(combo, ui.button("Use as default", lambda k=kind: self.set_default(k))))
            card.add(ui.hbox(scale, mute, lock))
            scale.connect("value-changed", lambda s, k=kind: self.set_volume(k, int(s.get_value())))
            mute.connect("toggled", lambda b, k=kind: self.set_mute(k, b.get_active()))
            lock.connect("toggled", lambda b, k=kind: self.set_lock(k, b.get_active()))
            combo.connect("changed", lambda c, k=kind: self.show_dev(k))
            self.widgets[kind] = {"combo": combo, "scale": scale, "mute": mute, "lock": lock, "devs": []}
        self.apps_box = ui.vbox(spacing=6)
        self.apps_card.add(self.apps_box)
        self.apps_card.add(ui.button("Open full mixer (pavucontrol)", lambda: ui.launch(["pavucontrol"])))
        self._busy = False
        self.reload()
        GLib.timeout_add(500, self._lock_tick)
        GLib.timeout_add_seconds(3, lambda: (self.reload_apps(), True)[1])

    def reload(self):
        self._busy = True
        for kind, plural in (("sink", "sinks"), ("source", "sources")):
            w = self.widgets[kind]
            devs = [d for d in pactl_json(plural) if not (kind == "source" and d.get("monitor_source") == "" and
                                                            ".monitor" in d.get("name", ""))]
            devs = [d for d in devs if not d.get("name", "").endswith(".monitor")]
            w["devs"] = devs
            w["combo"].remove_all()
            dflt = default(kind)
            for i, d in enumerate(devs):
                w["combo"].append_text(d.get("description") or d["name"])
                if d["name"] == dflt:
                    w["combo"].set_active(i)
            if devs and w["combo"].get_active() < 0:
                w["combo"].set_active(0)
            lock = settings().get(f"volume_lock_{'output' if kind == 'sink' else 'input'}")
            w["lock"].set_active(lock is not None)
            self.show_dev(kind)
        self._busy = False
        self.reload_apps()

    def _dev(self, kind):
        w = self.widgets[kind]
        i = w["combo"].get_active()
        return w["devs"][i] if 0 <= i < len(w["devs"]) else None

    def show_dev(self, kind):
        d = self._dev(kind)
        if not d:
            return
        busy, self._busy = self._busy, True
        self.widgets[kind]["scale"].set_value(vol_pct(d))
        self.widgets[kind]["mute"].set_active(bool(d.get("mute")))
        self._busy = busy

    def set_default(self, kind):
        d = self._dev(kind)
        if d:
            rc, _, err = run(["pactl", f"set-default-{kind}", d["name"]])
            log_activity(f"Default {kind}: {d.get('description')}", rc == 0)
            self.say(f"{d.get('description')} is now the default." if rc == 0 else err, rc == 0)

    def set_volume(self, kind, pct):
        if self._busy:
            return
        d = self._dev(kind)
        if d:
            run(["pactl", f"set-{kind}-volume", d["name"], f"{pct}%"])
            key = f"volume_lock_{'output' if kind == 'sink' else 'input'}"
            if settings().get(key) is not None:
                settings().set(key, pct)

    def set_mute(self, kind, m):
        if not self._busy and self._dev(kind):
            run(["pactl", f"set-{kind}-mute", self._dev(kind)["name"], "1" if m else "0"])

    def set_lock(self, kind, on):
        if self._busy:
            return
        key = f"volume_lock_{'output' if kind == 'sink' else 'input'}"
        settings().set(key, int(self.widgets[kind]["scale"].get_value()) if on else None)
        log_activity(f"Volume lock {kind}: {'on' if on else 'off'}")
        self.say(f"Volume lock {'on at ' + str(int(self.widgets[kind]['scale'].get_value())) + ' %' if on else 'off'}.")

    def _lock_tick(self):
        """Every 0.5 s: hold the default device at the locked level (never touches mute)."""
        for kind, key in (("sink", "volume_lock_output"), ("source", "volume_lock_input")):
            want = settings().get(key)
            if want is None:
                continue
            rc, out, _ = run(["pactl", f"get-{kind}-volume", f"@DEFAULT_{kind.upper()}@"], timeout=3)
            vals = [int(x.rstrip("%")) for x in out.split() if x.endswith("%")]
            if vals and any(abs(v - want) > 0 for v in vals):
                run(["pactl", f"set-{kind}-volume", f"@DEFAULT_{kind.upper()}@", f"{want}%"], timeout=3)
        return True

    def reload_apps(self):
        for ch in self.apps_box.get_children():
            self.apps_box.remove(ch)
        streams = pactl_json("sink-inputs")
        if not streams:
            self.apps_box.pack_start(ui.label("No app is playing sound right now.", "rt-sub"), False, False, 0)
        for s in streams:
            props = s.get("properties", {})
            name = props.get("application.name") or props.get("media.name") or f"Stream {s['index']}"
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
            sc.set_size_request(260, -1)
            sc.set_value(vol_pct(s))
            sc.connect("value-changed", lambda w, i=s["index"]: run(["pactl", "set-sink-input-volume", str(i),
                                                                     f"{int(w.get_value())}%"]))
            mb = Gtk.CheckButton(label="Mute")
            mb.set_active(bool(s.get("mute")))
            mb.connect("toggled", lambda b, i=s["index"]: run(["pactl", "set-sink-input-mute", str(i),
                                                               "1" if b.get_active() else "0"]))
            self.apps_box.pack_start(ui.hbox(ui.label(name, wrap=False), sc, mb), False, False, 0)
        self.apps_box.show_all()
