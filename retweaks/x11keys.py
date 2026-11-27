"""Global hotkeys on X11: XGrabKey on the root window (works while a game has focus), via python3-xlib.

Callbacks run on the GTK thread. Num Lock / Caps Lock combinations are grabbed too, so the key works
whatever the lock state.
"""

import threading

from gi.repository import GLib

try:
    from Xlib import X, XK, display as xdisplay
    from Xlib.error import BadAccess
except ImportError:            # python3-xlib missing
    X = None


class HotkeyListener:
    def __init__(self):
        self._dpy = None
        self._keys = {}          # keycode -> callback
        self._thread = None
        self._lock = threading.Lock()
        self.error = None if X else "python3-xlib isn't installed."

    def _ensure(self):
        if X is None:
            return False
        if self._dpy is None:
            try:
                self._dpy = xdisplay.Display()
            except Exception as e:
                self.error = f"Can't open the X display: {e}"
                return False
            self._root = self._dpy.screen().root
            self._thread = threading.Thread(target=self._loop, daemon=True, name="ReTweaksHotkeys")
            self._thread.start()
        return True

    def grab(self, keyname, callback):
        """Returns (ok, message)."""
        if not self._ensure():
            return False, self.error
        sym = XK.string_to_keysym(keyname)
        code = self._dpy.keysym_to_keycode(sym) if sym else 0
        if not code:
            return False, f"Unknown key {keyname}."
        with self._lock:
            self._keys[code] = callback
            errors = []

            def handler(err, *a):
                errors.append(err)
            for mod in (0, X.Mod2Mask, X.LockMask, X.Mod2Mask | X.LockMask):
                self._root.grab_key(code, mod, True, X.GrabModeAsync, X.GrabModeAsync, onerror=handler)
            self._dpy.sync()
        if errors:
            self.ungrab(keyname)
            return False, f"{keyname} is already used by another program or a desktop shortcut."
        return True, f"{keyname} is active."

    def ungrab(self, keyname):
        if self._dpy is None:
            return
        code = self._dpy.keysym_to_keycode(XK.string_to_keysym(keyname))
        with self._lock:
            self._keys.pop(code, None)
            for mod in (0, X.Mod2Mask, X.LockMask, X.Mod2Mask | X.LockMask):
                self._root.ungrab_key(code, mod)
            self._dpy.flush()

    def _loop(self):
        while True:
            try:
                ev = self._dpy.next_event()
            except Exception:
                return
            if ev.type == X.KeyPress:
                cb = self._keys.get(ev.detail)
                if cb:
                    GLib.idle_add(lambda cb=cb: (cb(), False)[1])


_listener = None


def listener():
    global _listener
    if _listener is None:
        _listener = HotkeyListener()
    return _listener
