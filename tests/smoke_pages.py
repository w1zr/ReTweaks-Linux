"""Opens every ReTweaks page in a real GTK window and reports any exception (run inside an X session).

    python3 tests/smoke_pages.py        (uses the installed /usr/lib/retweaks, or the repo copy via PYTHONPATH)
"""
import os
import sys
import time
import traceback

errors = []
_orig = sys.excepthook


def hook(t, v, tb):
    errors.append("".join(traceback.format_exception(t, v, tb)))
    _orig(t, v, tb)


sys.excepthook = hook

sys.path.insert(0, "/usr/lib/retweaks")
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from retweaks import app as A  # noqa: E402
from retweaks.util import settings  # noqa: E402

settings().set("welcome_done", True)


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.02)


application = A.App()
application.register(None)
from retweaks import theme  # noqa: E402

theme.apply("Super Black")
win = A.Window(application)
win.resize(1366, 768)
win.show_all()
pump(0.5)
for section, pages in A.SECTIONS:
    for pid, _, _ in pages:
        n = len(errors)
        try:
            win.show_page(pid)
        except Exception:
            errors.append(f"[{pid}] " + traceback.format_exc())
        pump(2.5)
        status = win.pages[pid].status.get_text()
        shots = os.environ.get("RT_SHOTS")
        if shots:
            from gi.repository import Gdk
            gw = win.get_window()
            pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height())
            if pb:
                pb.savev(f"{shots}/{pid}.png", "png", [], [])
        print(f"{pid:<12} {'ERROR' if len(errors) > n else 'ok':<6} {status[:110]}")
for p in win.pages.values():
    if p._built:
        p.hidden()
        getattr(p, "quit", lambda: None)()
print("\n".join(errors) if errors else "NO ERRORS")
sys.exit(1 if errors else 0)
