"""Drives the real ReTweaks window through its own button handlers, step by step, for screenshot-based QA.

    python3 gui_drive.py [step ...]

Each step prints 'STEP name' and a PASS/FAIL line; the window title shows the current step so screenshots
can be matched to it.
"""
import os
import subprocess
from pathlib import Path
import sys
import time

sys.path.insert(0, "/usr/lib/retweaks")
os.environ.setdefault("NO_AT_BRIDGE", "1")
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402
from Xlib import X, XK, display  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

from retweaks import app as A, theme  # noqa: E402
from retweaks.util import settings  # noqa: E402

settings().set("welcome_done", True)
RES = []
_D = []


def xd():
    """The X connection, opened only by steps that need it (XWayland may be absent on Wayland)."""
    if not _D:
        _D.append(display.Display())
    return _D[0]


def say(name, ok, detail=""):
    RES.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" - {detail}" if detail else ""), flush=True)


def key(name):
    D = xd()
    kc = D.keysym_to_keycode(XK.string_to_keysym(name))
    xtest.fake_input(D, X.KeyPress, kc)
    xtest.fake_input(D, X.KeyRelease, kc)
    D.sync()


def click(x, y):
    D = xd()
    xtest.fake_input(D, X.MotionNotify, x=x, y=y)
    xtest.fake_input(D, X.ButtonPress, 1)
    xtest.fake_input(D, X.ButtonRelease, 1)
    D.sync()


def sh(*c):
    return subprocess.run(c, capture_output=True, text=True).stdout.strip()


def wait(sec):
    end = time.time() + sec
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.03)


def until(cond, sec):
    end = time.time() + sec
    while time.time() < end:
        wait(0.3)
        if cond():
            return True
    return False


application = A.App()
application.register(None)
theme.apply(settings().get("theme"), settings().get("custom_themes"), settings().get("accent"))
win = A.Window(application)
win.maximize()
win.show_all()
wait(1)


def go(pid):
    win.set_title(f"ReTweaks - TEST {pid}")
    print(f"STEP {pid}", flush=True)
    win.show_page(pid)
    wait(2)
    return win.pages[pid]


def s_dashboard():
    p = go("dashboard")
    wait(3)
    ring = p.tiles["cpu"][0]
    say("dashboard shows live CPU", ring.value is not None and ring.text.endswith("%"), ring.text)


def wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY")) and os.environ.get("GDK_BACKEND") != "x11"


def s_crosshair():
    p = go("crosshair")
    if wayland():
        p.toggle()
        wait(1.5)
        layers = sh("hyprctl", "layers")
        say("crosshair overlay is a layer-shell overlay surface", "retweaks-crosshair" in layers,
            "found in hyprctl layers" if "retweaks-crosshair" in layers else "not in hyprctl layers")
        print("SHOT crosshair-on", flush=True)
        wait(4)
        p.toggle()
        wait(1)
        say("crosshair hides again", "retweaks-crosshair" not in sh("hyprctl", "layers"))
        binds = sh("hyprctl", "binds")
        say("F9 bound in Hyprland", "F9" in binds)
        return
    p.toggle()
    wait(1.5)
    shown = p.overlay is not None and p.overlay.get_visible()
    say("crosshair overlay shows", shown, "composited" if win.get_screen().is_composited() else "NOT composited")
    print("SHOT crosshair-on", flush=True)
    wait(4)
    key("F9")
    hid = until(lambda: not p.overlay.get_visible(), 3)
    key("F9")
    back = until(lambda: p.overlay.get_visible(), 3)
    say("F9 hides and shows the crosshair", hid and back)
    # click-through: a click on the overlay's centre must reach the window below
    p.overlay.hide()
    p.toggle_btn.set_label("Show crosshair")


def s_display():
    p = go("display")
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and wayland():
        from retweaks.pages.display import hypr_query, hypr_set
        outs, err = hypr_query()
        o = outs[0]
        say("Hyprland monitors and modes read", len(o["modes"]) > 1, f"{o['output']} {o['current']} @ {o['refresh']} Hz, "
            f"{len(o['modes'])} modes")
        # re-apply the current mode through hyprctl eval (no visible change for others using this VM)
        ok, err = hypr_set(o, o["current"][0], o["current"][1], o["refresh"])
        after, _ = hypr_query()
        say("set a mode through hyprctl eval", ok and after[0]["current"] == o["current"], err)
        return
    from retweaks.pages.display import query
    outs, _ = query()
    o = outs[0]
    before = sh("xrandr")
    mid = {}
    # the Keep dialog runs its own loop, so read xrandr from a timer inside it
    GLib.timeout_add(4000, lambda: (mid.update(x=sh("xrandr")), print("SHOT display-keep-dialog", flush=True),
                                    False)[2])
    GLib.timeout_add(500, lambda: (p.trial(o, ["--mode", f"{o['native'][0]}x{o['native'][1]}", "--scale-from",
                                              "1024x800"], persist=True), False)[1])
    wait(4.5)
    geo = [l for l in mid.get("x", "").splitlines() if " connected" in l]
    say("stretched resolution applied (desktop 1024x800 on native mode)", geo and "1024x800+" in geo[0],
        geo[0] if geo else "no reading")
    wait(15)  # no answer -> must revert by itself
    after = sh("xrandr")
    say("auto-revert after 15 s", [l for l in after.splitlines() if "current" in l][0] ==
        [l for l in before.splitlines() if "current" in l][0], [l for l in after.splitlines() if "current" in l][0])
    wait(1)
    # Keep path: answer the dialog with Keep -> stays stretched and is re-applied at sign-in
    from retweaks.pages.display import AUTOSTART

    def press_keep():
        for w in Gtk.Window.list_toplevels():
            if isinstance(w, Gtk.MessageDialog) and w.get_visible():
                w.response(Gtk.ResponseType.OK)
        return False
    GLib.timeout_add(3000, press_keep)
    GLib.timeout_add(500, lambda: (p.trial(o, ["--mode", f"{o['native'][0]}x{o['native'][1]}", "--scale-from",
                                              "1024x800"], persist=True), False)[1])
    wait(5)
    kept = sh("xrandr")
    say("Keep keeps the stretched mode and saves it for sign-in",
        "current 1024 x 800" in kept and AUTOSTART.exists(), [l for l in kept.splitlines() if "current" in l][0])
    GLib.timeout_add(3000, press_keep)
    GLib.timeout_add(500, lambda: (p.trial(o, ["--mode", f"{o['native'][0]}x{o['native'][1]}", "--scale", "1x1"],
                                           native=True), False)[1])
    wait(5)
    nat = sh("xrandr")
    say("Back to native", "current 1280 x 800" in nat and not AUTOSTART.exists(),
        [l for l in nat.splitlines() if "current" in l][0])


def s_bench():
    p = go("benchmark")
    from retweaks.util import have
    if not have("mangohud"):
        p.install_mango()
        until(lambda: have("mangohud") and "MangoHud" in p.status.get_text(), 600)
    say("MangoHud installed from the archive", have("mangohud"), p.status.get_text()[:80])
    from retweaks.pages.benchmark import demo
    p.cmd.set_text(demo())
    p.dur.set_active(0)
    p.fps_test()
    wait(5)
    print("SHOT fps-test-running", flush=True)
    ok = until(lambda: "FPS average" in p.status.get_text() or "didn't" in p.status.get_text(), 40)
    say("FPS test with MangoHud log", ok and "FPS average" in p.status.get_text(), p.status.get_text())
    p.run_cpu()
    until(lambda: "MB/s" in p.status.get_text(), 40)
    say("CPU benchmark button", "MB/s" in p.status.get_text(), p.status.get_text())


def s_clicker():
    p = go("clicker")
    if wayland() and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        # put the pointer over the CPS area through Hyprland, then click there with the uinput virtual mouse
        import json
        p.cps_start()
        adj = p.get_vadjustment()                   # the mouse-test area is near the bottom of the page
        adj.set_value(adj.get_upper())
        wait(1.5)
        aw = next((c for c in json.loads(sh("hyprctl", "-j", "clients") or "[]") if c.get("pid") == os.getpid()), {})
        sh("hyprctl", "dispatch", f"hl.dsp.focus({{ window = \"pid:{os.getpid()}\" }})")
        wait(1)
        ax, ay = p.area.translate_coordinates(win, 0, 0)
        a = p.area.get_allocation()
        gx, gy = aw.get("at", [0, 0])[0] + ax + a.width // 2, aw.get("at", [0, 0])[1] + ay + a.height // 2
        p._apply({"mode": 1, "cps": 20, "button": "Left", "cycles": 40, "fixed": True, "x": gx, "y": gy})
        p.start()
        until(lambda: not p.running, 30)
        until(lambda: p.test is None, 10)
        say("auto clicker (uinput, Wayland) -> CPS test", "clicks per second" in p.test_lbl.get_text(),
            p.test_lbl.get_text() + " | " + p.state.get_text())
        return
    p.cps_start()
    wait(1)
    a = p.area.get_allocation()
    _, x, y = p.area.get_window().get_origin()
    cx, cy = x + a.width // 2, y + a.height // 2
    p._apply({"mode": 1, "cps": 20, "button": "Left", "cycles": 40, "fixed": True, "x": cx, "y": cy})
    p.start()
    until(lambda: not p.running, 10)
    until(lambda: p.test is None, 8)
    say("auto clicker -> CPS test", "clicks per second" in p.test_lbl.get_text(), p.test_lbl.get_text()
        + (" (X11 client via XWayland)" if os.environ.get("GDK_BACKEND") == "x11" else ""))
    print("SHOT clicker", flush=True)


def s_audio():
    p = go("audio")
    w = p.widgets["sink"]
    w["scale"].set_value(55)
    w["lock"].set_active(True)
    wait(1)
    sh("pactl", "set-sink-volume", "@DEFAULT_SINK@", "20%")
    wait(1.5)
    v = sh("pactl", "get-sink-volume", "@DEFAULT_SINK@")
    say("volume lock holds 55 %", "55%" in v, v.split("/")[1].strip() if "/" in v else v)
    w["lock"].set_active(False)


def s_daily():
    p = go("daily")
    if wayland() and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        p._set_color = lambda rgb: RES.append(("colour picker (hyprctl cursorpos + grim)", True)) or print(
            f"PASS colour picker (hyprctl cursorpos + grim) - {rgb}", flush=True)
        p.pick_screen()
        wait(4)
    p.awake.set_active(True)
    wait(1.5)
    inh = sh("systemd-inhibit", "--list", "--no-pager")
    p.awake.set_active(False)
    wait(1)
    say("keep awake inhibitor", "ReTweaks" in inh)
    p.top.set_active(True)
    wait(0.5)
    p.top.set_active(False)


def s_theme():
    p = go("settings")
    p.set_theme("Ocean")
    wait(1.5)
    print("SHOT theme-ocean", flush=True)
    say("theme switch", settings().get("theme") == "Ocean")
    p.set_theme("Super Black")


def s_health():
    p = go("health")
    until(lambda: "checks OK" in p.status.get_text(), 30)
    print("SHOT health", flush=True)
    say("health page", "checks OK" in p.status.get_text(), p.status.get_text())


def s_tweaks():
    p = go("tweaks")
    until(lambda: p.status.get_text() == "", 20)
    p.preset.set_active(list(__import__("retweaks.core.tweaks", fromlist=["PRESETS"]).PRESETS).index("balanced"))
    p.load_preset()
    wait(1)
    ticked = [t["id"] for cb, lb, row, t in p.rows.values() if cb.get_active()]
    say("preset ticks its tweaks", "bbr" in ticked and "show_hidden" in ticked, f"{len(ticked)} ticked")
    print("SHOT tweaks-preset", flush=True)


def s_pages():
    for pid in win.pages:
        go(pid)
    say("every page opens", True)


def _pick(path):
    """Answers the next file chooser with `path` (the real dialog is tested by hand)."""
    from retweaks import ui
    ui.choose_file = lambda *a, **k: path


def s_snapshots():
    p = go("snapshots")
    p.length.set_active(0)
    p.record()
    ok = until(lambda: "Snapshot recorded" in p.status.get_text(), 30)
    say("record 15 s snapshot", ok, p.snap.get_text().replace(chr(10), " | "))
    p.toggle_log()
    wait(4)
    p.toggle_log()
    path = p.logger.path if p.logger else None
    txt = p.log_info.get_text()
    import csv as _csv
    f = txt.split(" to ", 1)[1].split(" (")[0] if "Saved" in txt else ""
    rows = list(_csv.reader(open(f, encoding="utf-8-sig"))) if f else []
    say("sensor CSV log", len(rows) >= 3 and rows[0][0] == "timestamp", f"{f} {len(rows) - 1} rows")


def s_hwexport():
    p = go("hardware")
    until(lambda: p.report is not None, 20)
    for ext in ("txt", "json", "csv"):
        _pick(f"/tmp/hw.{ext}")
        p.export()
        say(f"hardware export .{ext}", Path(f"/tmp/hw.{ext}").stat().st_size > 200)


def s_drivers():
    p = go("drivers")
    p.recommend()
    ok = until(lambda: p.rec.get_text() not in ("Checking...", "Press 'Find recommended drivers'."), 400)
    say("ubuntu-drivers recommendation", ok and "isn't installed" not in p.rec.get_text(), p.rec.get_text()[:90])


def s_ocr():
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 160), "white")
    font = ImageFont.truetype(sh("fc-match", "-f", "%{file}", "sans:bold"), 64)
    ImageDraw.Draw(img).text((20, 40), "CyberDeck 2026", fill="black", font=font)
    img.save("/tmp/ocr.png")
    p = go("daily")
    from retweaks.util import have
    if not have("tesseract"):
        p.install_ocr()
        until(lambda: have("tesseract"), 400)
    _pick("/tmp/ocr.png")
    p.ocr()
    from retweaks import ui
    ok = until(lambda: "CyberDeck" in ui.get_text(p.ocr_out), 60)
    say("image to text (Tesseract)", ok, ui.get_text(p.ocr_out).strip()[:40])
    _pick(["/tmp/ocr.png"])
    p.fmt.set_active(2)
    p.convert()
    say("image converter to WEBP", Path("/tmp/ocr.webp").exists())


def s_startup_page():
    p = go("startup")
    row = next(r for r in p.store if r[2] == "System" and r[3])
    name = row[4]
    p._toggled(None, str(row.path))
    off = next(r for r in p.store if r[4] == name)[3]
    p._toggled(None, str(next(r for r in p.store if r[4] == name).path))
    on = next(r for r in p.store if r[4] == name)[3]
    say("startup page toggle", off is False and on is True, name)


def s_games_page():
    opt = Path.home() / ".minecraft" / "options.txt"
    opt.parent.mkdir(exist_ok=True)
    opt.write_text(chr(10).join(["version:3465", "renderDistance:12", "enableVsync:true", "ao:true", ""]))
    p = go("games")
    p.cg.set_active(0)
    wait(1)
    p.ctier.set_active(0)
    p.preview()
    from retweaks import ui
    ui.confirm = lambda *a, **k: True
    p.apply_cfg()
    say("games page apply Low to Minecraft", "renderDistance:6" in opt.read_text(), p.status.get_text())



def s_render():
    from retweaks import ui as rui
    rui.confirm = lambda *a, **k: True
    p = go("benchmark")
    p.run_render()
    print("RENDER: press Start in Firefox", flush=True)
    ok = until(lambda: "Render score" in p.status.get_text(), 900)
    say("4D render benchmark result comes back", ok, p.status.get_text())


def s_tour():
    from retweaks.pages.help import welcome_tour
    settings().set("welcome_done", False)
    GLib.timeout_add(1500, lambda: (key("Return"), key("Return"), False)[2])
    GLib.timeout_add(3000, lambda: (key("Return"), key("Return"), key("Return"), False)[3])
    welcome_tour(win)
    say("welcome tour works with the keyboard", settings().get("welcome_done") is True)


def s_ai():
    """Local AI: install Ollama (Arch repo), start it as the user, download a small model, ask with PC facts."""
    from retweaks.core import ai
    from retweaks import ui as rui
    rui.confirm = lambda *a, **k: True
    p = go("ai")
    if not ai.installed():
        p.install()
        until(lambda: ai.installed(), 600)
    say("Ollama installed from the distribution's repository", ai.installed())
    until(lambda: ai.running(), 30)
    say("Ollama runs as this user (started by ReTweaks)", bool(ai.running()), str(ai.running()))
    idx = [m[0] for m in ai.MODELS].index("qwen2.5:0.5b")
    p.dl.set_active(idx)
    p.download()
    until(lambda: any(m["name"].startswith("qwen2.5:0.5b") for m in ai.models()) and not p.prog.get_visible(), 900)
    say("model downloaded", any(m["name"].startswith("qwen2.5:0.5b") for m in ai.models()), p.status.get_text())
    p.refresh()
    wait(2)
    names = [r[0] for r in p.model.get_model()]
    if "qwen2.5:0.5b" in names:
        p.model.set_active(names.index("qwen2.5:0.5b"))
    p.use_ctx.set_active(True)
    p.ask("In one sentence: how much RAM does my PC have and is it enough for gaming?")
    print("SHOT ai-answering", flush=True)
    ok = until(lambda: not p.busy, 300)
    reply = p.history[-1]["content"] if p.history else ""
    say("AI answers with the PC facts", ok and len(reply) > 10, reply[:140].replace(chr(10), " "))
    ctx = ai.context()
    say("context snapshot (what the AI sees)", "ram" in ctx and "cpu" in ctx, f"{len(ctx)} facts")
    print("SHOT ai-answer", flush=True)
    wait(3)


STEPS = {"dashboard": s_dashboard, "crosshair": s_crosshair, "display": s_display, "bench": s_bench,
         "clicker": s_clicker, "audio": s_audio, "daily": s_daily, "theme": s_theme, "health": s_health,
         "tweaks": s_tweaks, "pages": s_pages, "snapshots": s_snapshots, "hwexport": s_hwexport,
         "drivers": s_drivers, "ocr": s_ocr, "startup": s_startup_page, "games": s_games_page, "render": s_render, "tour": s_tour, "ai": s_ai}

for s in (sys.argv[1:] or list(STEPS)):
    try:
        STEPS[s]()
    except Exception as e:
        import traceback
        traceback.print_exc()
        say(s, False, f"{type(e).__name__}: {e}")
bad = [n for n, ok in RES if not ok]
print(f"\nGUI {len(RES) - len(bad)}/{len(RES)} passed" + (". FAILED: " + ", ".join(bad) if bad else ""), flush=True)
for p in win.pages.values():
    if p._built:
        getattr(p, "quit", lambda: None)()
