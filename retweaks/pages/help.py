from gi.repository import Gtk

from .. import ui
from ..util import data_dir, read_activity, settings

GUIDES = [
    ("Speed up this PC", "Tweaks page: load a preset (the Dashboard recommends one), review the ticks, Apply selected. "
                         "Undo everything puts back the exact original values."),
    ("Check that everything is healthy", "Health page: run the check; each problem has a Fix or Open button."),
    ("Free up disk space", "Storage page: Preview sizes, then Clean what you don't need."),
    ("Faster DNS", "Network page: run the DNS speed test, then pick the fastest server for your connection."),
    ("See FPS in games", "Benchmark page: install MangoHud, save the overlay, then add  mangohud %command%  to a "
                         "Steam game's launch options."),
    ("Crosshair", "Crosshair page: pick one, press Show (or F9). Works with borderless and windowed games."),
    ("Install apps", "App Starter: tick apps or a bundle, Install ticked. Everything comes from Ubuntu's archive."),
    ("Stop programs starting at sign-in", "Startup apps: untick the Starts box."),
    ("Game settings files", "Games page: pick the game, Preview, Apply. A backup is kept first."),
    ("Send a file to a friend", "File transfers: add files, upload, share the code."),
    ("Password prompts", "Changes to the system (services, kernel settings, installs) ask for your password once; "
                         "desktop settings don't."),
]
TIPS = [
    "Set your monitor to its real refresh rate (Display page). Many PCs sit at 60 Hz on a 144 Hz screen.",
    "Enable XMP / EXPO in the BIOS so RAM runs at its rated speed.",
    "Two RAM sticks (dual channel) can give a big FPS jump, especially with integrated graphics.",
    "NVIDIA cards: install the recommended driver from the Drivers page; the open-source nouveau driver is slow for games.",
    "Steam: enable Steam Play (Proton) in Settings > Compatibility to run Windows games.",
    "Cap FPS a few below your refresh rate for steadier frame times.",
    "Keep 15-20 % of your SSD free.",
    "Close browsers with video playing while gaming.",
    "gamemoderun %command% in Steam launch options lets GameMode tune the CPU while the game runs (install it from App Starter).",
    "Use a wired connection for online games when you can; Wi-Fi adds jitter.",
]


def welcome_tour(parent):
    steps = [
        ("Welcome to ReTweaks", "A real PC optimizer for CyberDeck OS: live readings, safe tweaks with exact undo, "
                                "game tools and everyday utilities."),
        ("How it works", "Every button does a real system action and shows the true result. Nothing is faked; "
                         "anything Linux can't report says Unavailable."),
        ("Temperature unit", None),
        ("Admin changes", "System changes ask for your password through the normal system prompt. Desktop changes "
                          "don't."),
        ("Done", "Start on the Dashboard, or open Tweaks to apply a preset."),
    ]
    i = [0]
    d = Gtk.Dialog(title="Welcome", transient_for=parent, modal=True)
    d.set_default_size(460, 220)
    box = d.get_content_area()
    box.set_spacing(10)
    box.set_margin_start(18)
    box.set_margin_end(18)
    box.set_margin_top(14)
    title = ui.label("", "rt-title")
    text = ui.label("", "rt-sub")
    unit = ui.combo(["°C", "°F"], 0 if settings().get("temp_unit") == "C" else 1,
                    lambda t: settings().set("temp_unit", "C" if t == "°C" else "F"))
    box.pack_start(title, False, False, 0)
    box.pack_start(text, False, False, 0)
    box.pack_start(unit, False, False, 0)
    back = d.add_button("Back", 1)
    nxt = d.add_button("Next", 2)
    d.add_button("Skip", Gtk.ResponseType.CANCEL)

    def show():
        t, body = steps[i[0]]
        title.set_text(t)
        text.set_text(body or "Show temperatures in Celsius or Fahrenheit (you can change it in Settings).")
        unit.set_visible(body is None)
        back.set_sensitive(i[0] > 0)
        nxt.set_label("Finish" if i[0] == len(steps) - 1 else "Next")
        nxt.grab_focus()
    d.set_default_response(2)
    nxt.set_can_default(True)
    nxt.grab_default()
    d.show_all()
    show()
    while True:
        r = d.run()
        if r == 2 and i[0] < len(steps) - 1:
            i[0] += 1
            show()
        elif r == 1 and i[0] > 0:
            i[0] -= 1
            show()
        else:
            break
    settings().set("welcome_done", True)
    d.destroy()


class Help(ui.Page):
    title = "Help and activity"
    subtitle = "How-to guides, tips, and a log of every change ReTweaks made."
    keywords = "help guide tips activity log history"

    def build(self):
        g = self.card("Guides")
        for t, body in GUIDES:
            g.add(ui.vbox(ui.label(t, "rt-card-title"), ui.label(body, "rt-sub"), spacing=2))
        t = self.card("Tips")
        t.add(ui.label("\n".join("• " + x for x in TIPS), "rt-sub"))
        c = self.card("Command line")
        c.add(ui.label("retweaks --list  ·  retweaks --preset <maxfps|esports|balanced|streamer|lowend|laptop|privacy|"
                       "clean|allsafe> [--undo]  ·  retweaks --undo-all  ·  retweaks --page <name>", "rt-sub",
                       selectable=True))
        a = self.card("Activity log", f"{data_dir()}/activity.log")
        self.log = ui.text_view(height=260)
        a.add(self.log)
        a.add(ui.hbox(ui.button("Refresh", self.refresh), ui.button("Copy", lambda: ui.copy_to_clipboard(
            ui.get_text(self.log))), ui.button("Save...", self.save), ui.button("Clear", self.clear, "rt-danger")))

    def shown(self):
        self.refresh()

    def refresh(self):
        ui.set_text(self.log, "\n".join(f"{t}  [{'ok' if s == 'OK' else '!!'}]  {m}" for t, s, m in read_activity())
                    or "Nothing yet.")

    def save(self):
        p = ui.choose_file(self.app, "Save activity log", save=True, name="retweaks-activity.txt")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(ui.get_text(self.log))

    def clear(self):
        if ui.confirm(self.app, "Clear the activity log?", "This only clears the log, not your changes.", "Clear"):
            (data_dir() / "activity.log").unlink(missing_ok=True)
            self.refresh()
