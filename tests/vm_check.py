"""End-to-end checks of ReTweaks' real actions, run inside a CyberDeck OS session (X + network).

    python3 /usr/share/retweaks/tests/vm_check.py [section ...]

Every check does the real action, reads the result back from the system, and undoes it.
Prints one PASS/FAIL line per check and a summary. Admin checks use pkexec like the app does.
"""
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, "/usr/lib/retweaks")
os.environ.setdefault("NO_AT_BRIDGE", "1")

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(f"{'PASS' if cond else 'FAIL'} {name}" + (f" - {detail}" if detail else ""), flush=True)


def guard(name, fn):
    try:
        fn()
    except Exception as e:
        check(name, False, f"{type(e).__name__}: {e}")


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


# ---------------------------------------------------------------- sections
def monitor():
    from retweaks.core import system
    r = system.full_report()
    check("hardware report", r["cpu"]["model"] and r["memory"]["total"] > 0 and r["disks"] and r["gpus"],
          f"{r['cpu']['model']} | {r['gpus'][0]['name'] if r['gpus'] else '-'} | {len(r['disks'])} disk(s)")
    check("monitors via xrandr", r["monitors"], str(r["monitors"][:1]))
    lv = system.Live()
    time.sleep(1)
    s = lv.sample()
    check("live sample", 0 <= s["cpu"] <= 100 and s["ram_used"] > 0, f"cpu {s['cpu']}% ram {s['ram_used'] >> 20} MB")
    check("report text", "Kernel:" in system.report_text(r))
    from retweaks.pages.health import checks
    res = checks()
    check("health check runs 11 checks", len(res) == 11, "; ".join(f"{n}={l}" for n, l, _, _ in res))


def tweaks():
    from retweaks.core import tweaks as T
    for tid in ("dirty_ratio", "max_map_count", "bbr", "shadows_off", "show_hidden", "recent_files", "journal_cap",
                "coredump"):
        t = T.BY_ID[tid]
        before, _ = T.state(t)
        if before == "unavailable":
            check(f"tweak {tid}", False, "unavailable")
            continue
        ok, msg = T.apply(t)
        on, _ = T.state(t)
        ok2, msg2 = T.undo(t)
        after, _ = T.state(t)
        check(f"tweak {tid} apply+undo", ok and on == "on" and ok2 and after == before,
              f"{before}->{on}->{after} {'' if ok else msg}{'' if ok2 else msg2}")
    sysctl = sh("sysctl", "-n", "vm.dirty_ratio")
    check("sysctl back to original", not Path("/etc/sysctl.d/98-retweaks.conf").exists(), f"vm.dirty_ratio={sysctl}")
    for tid in ("flush_dns", "apt_clean", "thumbnails"):
        ok, msg = T.apply(T.BY_ID[tid])
        check(f"one-shot {tid}", ok, msg)
    out = sh("retweaks", "--list")
    check("command line --list", "dirty_ratio" in out and "Presets:" in out)


def startup():
    from retweaks.pages import startup as S
    es = S.list_entries()
    sysent = next((e for e in es if e["source"] == "System" and e["enabled"]), None)
    check("autostart entries listed", es, f"{len(es)} entries")
    if sysent:
        S.set_enabled(sysent["file"], False)
        off = next(e for e in S.list_entries() if e["file"] == sysent["file"])["enabled"]
        S.set_enabled(sysent["file"], True)
        on = next(e for e in S.list_entries() if e["file"] == sysent["file"])["enabled"]
        check("disable/enable system autostart entry", off is False and on is True, sysent["file"])
    p = S.add_entry("RT test", "true")
    check("add own startup entry", p.exists())
    p.unlink()


def network():
    from retweaks.core import nettest
    from retweaks.pages import network as N
    cs = N.connections()
    check("active connection", cs, str(cs[:1]))
    if cs:
        c = cs[0]
        before = N.conn_dns(c)
        ok, msg = N.set_dns(c, "8.8.8.8 8.8.4.4", "")
        time.sleep(3)
        mid = N.conn_dns(c)
        ok2, msg2 = N.set_dns(c, before["v4"] if before["v4_ignore"] == "yes" else "", "")
        time.sleep(3)
        after = N.conn_dns(c)
        check("set DNS to Google and back", ok and "8.8.8.8" in mid["in_use"] and ok2 and
              "8.8.8.8" not in after["in_use"], f"in use: {mid['in_use']} -> {after['in_use']} {msg if not ok else ''}")
    r = nettest.dns_speed_test([("Cloudflare", "1.1.1.1")], rounds=1)
    check("DNS speed test", r[0]["popular"]["avg"] is not None, f"{r[0]['popular']['avg']:.1f} ms"
          if r[0]["popular"]["avg"] else "")
    p = nettest.ping_test("1.1.1.1", count=5)
    check("ping test", "error" not in p and p["avg"] is not None, str({k: p.get(k) for k in ("avg", "loss_pct")}))


def storage():
    from retweaks.pages import storage as St
    d = Path(tempfile.mkdtemp(dir=Path.home() / ".cache"))
    (d / "x.bin").write_bytes(os.urandom(4096))
    size, n = St.size_of(Path.home() / ".cache")
    check("cache size measured", size >= 4096, f"{size} bytes, {n} files")
    freed = St.clean(Path.home() / ".cache" / "thumbnails")
    check("clean runs", freed >= 0)
    import shutil
    shutil.rmtree(d)


def crosshair():
    from retweaks.core import crosshair as C
    c = C.ALL_BUILTIN[3]
    code = C.to_code(c)
    check("crosshair share code roundtrip", C.from_code(code) == C.validate(c), code[:20])
    p = Path(tempfile.mktemp(suffix=".rtxhair"))
    C.export_file(c, p)
    check("crosshair file roundtrip", C.import_file(p)["name"] == c["name"])
    g = C.fetch_gallery()
    check("crosshair gallery", g["entries"], g["message"])


def transfers():
    from retweaks.core import file_transfers as FT
    d = Path(tempfile.mkdtemp())
    f = d / "hello.txt"
    f.write_text("ReTweaks transfer test " + str(time.time()))
    r = FT.send([f], "1h")
    out = d / "got.zip"
    FT.receive(r["code"], out)
    import zipfile
    with zipfile.ZipFile(out) as z:
        got = z.read("hello.txt").decode()
    check("file transfer send+receive", got == f.read_text(), r["code"][:24] + "...")


def audio():
    from retweaks.pages import audio as A
    sinks = A.pactl_json("sinks")
    check("audio devices", sinks, ", ".join(s.get("description", "") for s in sinks))
    if sinks:
        name = A.default("sink")
        old = A.vol_pct(next(s for s in sinks if s["name"] == name))
        sh("pactl", "set-sink-volume", name, "37%")
        now = A.vol_pct(next(s for s in A.pactl_json("sinks") if s["name"] == name))
        sh("pactl", "set-sink-volume", name, f"{old}%")
        check("set volume", now == 37, f"{old}% -> {now}% -> back")


def games():
    from retweaks.core import game_presets as GP
    opt = Path.home() / ".minecraft" / "options.txt"
    existed = opt.exists()
    opt.parent.mkdir(exist_ok=True)
    if not existed:
        opt.write_text("version:3465\nrenderDistance:12\nenableVsync:true\nao:true\nparticles:0\n")
    g = GP.BY_ID["minecraft_java"]
    check("finds Minecraft options.txt", g.find_files() == [str(opt)])
    rows, missing = GP.preview(str(opt), g.fmt, g.presets["Low"])
    ok, msg, applied, skipped = GP.apply_changes(g.id, str(opt), g.fmt, g.presets["Low"])
    txt = opt.read_text()
    check("apply Low preset", ok and "renderDistance:6" in txt and "enableVsync:false" in txt, msg)
    b = GP.list_backups(g.id)
    orig = next(x for x in b if x["pinned"])
    ok2, msg2 = GP.restore_backup(g.id, orig)
    check("restore original backup", ok2 and "renderDistance:12" in opt.read_text(), msg2)
    if not existed:
        import shutil
        shutil.rmtree(opt.parent)


def apps():
    from retweaks.util import root
    # a small catalogue app that isn't installed yet, so removing it afterwards leaves the system as it was
    pkg = next((p for p in ("htop", "btop", "mpv") if subprocess.run(["sh", "-c", f"command -v {p}"]).returncode),
               None)
    if pkg is None:
        check("App Starter install/remove", False, "htop, btop and mpv are all installed already; nothing to test")
    else:
        ok, msg = root("pkg-install", pkg)
        inst = subprocess.run(["sh", "-c", f"command -v {pkg}"]).returncode == 0
        check(f"App Starter install ({pkg})", ok and inst, msg[-80:])
        ok, msg = root("pkg-remove", pkg)
        check(f"App Starter remove ({pkg})", ok, msg[-60:])
    ok, msg = root("pkg-install", "bash-completion-not-in-list")
    check("helper refuses packages outside the list", not ok, msg[-60:])


def bench():
    from retweaks.core import bench as B
    r = B.cpu_benchmark(2)
    check("CPU benchmark", r["single"] > 0 and r["multi"] >= r["single"], f"{r['single']} / {r['multi']} MB/s")


def appearance():
    from retweaks.pages import appearance as Ap
    before = Ap.current_wallpaper()
    p = Ap.make_gradient("Ocean glow", 640, 360)
    Ap.set_wallpaper(p, 5)
    now = Ap.current_wallpaper()
    if before:
        Ap.set_wallpaper(before, 5)
    check("set wallpaper and restore", now == p and Ap.current_wallpaper() == before, f"{now}")


def daily():
    from PIL import Image
    d = Path(tempfile.mkdtemp())
    Image.new("RGB", (64, 64), (200, 10, 10)).save(d / "a.png")
    Image.open(d / "a.png").convert("RGB").save(d / "a.pdf", save_all=True)
    check("images to PDF", (d / "a.pdf").read_bytes().startswith(b"%PDF"))
    h = hashlib.sha256((d / "a.png").read_bytes()).hexdigest()
    check("sha256", len(h) == 64)


def rules():
    import psutil
    from retweaks.pages import rules as R
    p = subprocess.Popen(["sleep", "30"])
    ok, msg = R.apply_rule({"name": "sleep", "priority": "Below normal (10)"})
    check("program rule lowers priority", ok and psutil.Process(p.pid).nice() == 10, msg)
    ok, msg = R.apply_rule({"name": "sleep", "priority": "Above normal (-5)"})
    check("program rule raises priority (admin)", ok and psutil.Process(p.pid).nice() == -5, msg)
    p.kill()


def x11():
    """Global hotkey + XTest clicks into a real window."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from Xlib import X, XK, display
    from Xlib.ext import xtest
    from retweaks import x11keys
    hits = []
    ok, msg = x11keys.listener().grab("F9", lambda: hits.append("F9"))
    w = Gtk.Window(title="rt-click-target")
    w.set_default_size(300, 200)
    w.move(100, 100)
    clicks = []
    w.connect("button-press-event", lambda *a: clicks.append(1))
    w.add_events(4)  # BUTTON_PRESS_MASK
    w.show_all()
    d = display.Display()

    def act():
        kc = d.keysym_to_keycode(XK.string_to_keysym("F9"))
        xtest.fake_input(d, X.KeyPress, kc)
        xtest.fake_input(d, X.KeyRelease, kc)
        xtest.fake_input(d, X.MotionNotify, x=250, y=200)
        for _ in range(5):
            xtest.fake_input(d, X.ButtonPress, 1)
            xtest.fake_input(d, X.ButtonRelease, 1)
        d.sync()
        GLib.timeout_add(1500, Gtk.main_quit)
        return False
    GLib.timeout_add(1500, act)
    Gtk.main()
    check("global hotkey F9 (X grab)", ok and hits, msg)
    check("XTest clicks reach a window", len(clicks) >= 5, f"{len(clicks)} clicks")


SECTIONS = {"monitor": monitor, "tweaks": tweaks, "startup": startup, "network": network, "storage": storage,
            "crosshair": crosshair, "transfers": transfers, "audio": audio, "games": games, "apps": apps,
            "bench": bench, "appearance": appearance, "daily": daily, "rules": rules, "x11": x11}

if __name__ == "__main__":
    want = sys.argv[1:] or list(SECTIONS)
    for s in want:
        guard(s, SECTIONS[s])
    bad = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} passed" + (". FAILED: " + ", ".join(bad) if bad else ""))
