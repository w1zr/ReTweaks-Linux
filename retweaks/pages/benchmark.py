import os
import shlex
import subprocess
import time

from gi.repository import GLib, Gtk

from .. import ui
from .ai import help_button
from ..core import bench, renderbench
from ..util import have, log_activity, root

DEMOS = ("glxgears", "vkcube")


def demo():
    """A small 3D program for trying the overlay. Wayland: vkcube (Vulkan, native Wayland; most Proton games use
    Vulkan too); X11: glxgears."""
    from ..core import distro
    if distro.session() == "wayland" and have("vkcube"):
        return "vkcube --wsi wayland"
    return "glxgears"


def webkit():
    """WebKit2 (WebKitGTK 4.1 for GTK 3) when installed, else None."""
    try:
        import gi
        gi.require_version("WebKit2", "4.1")
        from gi.repository import WebKit2
        return WebKit2
    except (ValueError, ImportError):
        return None


class BenchWindow(Gtk.Window):
    """Runs the WebGL benchmark page (served on 127.0.0.1 by renderbench.Session) and presses its Start button."""

    def __init__(self, parent, url):
        super().__init__(title="ReTweaks render benchmark")
        # WebKitGTK's DMA-BUF renderer breaks the Wayland connection on virtual GPUs and with NVIDIA's driver
        # ("Error 22 dispatching to Wayland display"); WebKit's own switch turns it off there.
        from ..core import system
        drivers = {g.get("driver") for g in system.gpus()}
        if drivers & {"vmwgfx", "virtio-pci", "virtio_gpu", "vboxvideo", "qxl", "bochs-drm", "nvidia"}:
            os.environ["WEBKIT_DISABLE_DMABUF_RENDERER"] = "1"
        W = webkit()
        self.set_transient_for(parent)
        self.set_default_size(1320, 860)
        st = W.Settings()
        st.set_enable_webgl(True)
        st.set_hardware_acceleration_policy(W.HardwareAccelerationPolicy.ALWAYS)
        self.view = W.WebView.new_with_settings(st)
        self.view.connect("load-changed", self._loaded)
        self.add(self.view)
        self.view.load_uri(url)

    def _loaded(self, view, event):
        if event == webkit().LoadEvent.FINISHED:
            GLib.timeout_add(800, lambda: (view.run_javascript(
                "document.getElementById('start').click()", None, None, None), False)[1])


class Benchmark(ui.Page):
    title = "Benchmark and FPS"
    subtitle = ("Real measurements only: a CPU test, the 4D WebGL render test, and MangoHud for an in-game FPS "
                "overlay and FPS tests.")
    keywords = "benchmark score fps overlay mangohud frametime 1% low gpu test"

    def build(self):
        c = self.card("CPU benchmark", f"SHA-256 hashing for {bench.SECONDS} s on one thread, then on every thread. "
                                       "Higher is better.")
        self.cpu_btn = ui.button("Run CPU benchmark", self.run_cpu, "rt-primary")
        c.add(ui.hbox(self.cpu_btn, help_button(self, "My games have low or stuttering FPS. Based on my PC, what "
                                                      "should I check or change first?")))
        r = self.card("4D render benchmark", "WebGL at 1280x720 in ReTweaks' own window (WebKitGTK): 2 s warm-up "
                                             "and 20 s measured. Score = average FPS x 100.")
        self.engine_lbl = ui.label("", "rt-muted")
        r.add(ui.hbox(ui.button("Start render benchmark", self.run_render, "rt-primary"),
                      ui.button("Open in Firefox instead", lambda: self.run_render(firefox=True))))
        r.add(self.engine_lbl)
        self._engine_state()
        h = self.card("History")
        self.hist = ui.label("", "rt-sub", selectable=True)
        h.add(self.hist)
        self._history()

        m = self.card("FPS overlay (MangoHud)",
                      "MangoHud draws FPS and other readings inside Vulkan and OpenGL games. Steam: set a game's "
                      "launch options to  mangohud %command%  . Other games: run  mangohud <program>  .")
        self.mango_state = ui.label("", "rt-sub")
        m.add(self.mango_state)
        self.install_btn = ui.button("Install MangoHud", self.install_mango)
        m.add(self.install_btn)
        cur = bench.read_mango_conf() or {"fps", "frametime", "cpu_stats", "gpu_stats", "ram"}
        self.checks = {}
        grid = Gtk.Grid(column_spacing=14, row_spacing=4)
        for i, (k, name) in enumerate(bench.METRICS):
            cb = Gtk.CheckButton(label=name)
            cb.set_active(k in cur)
            self.checks[k] = cb
            grid.attach(cb, i % 4, i // 4, 1, 1)
        m.add(grid)
        self.pos = ui.combo(bench.POSITIONS)
        self.size = ui.spin(12, 48, 24)
        m.add(ui.hbox(ui.label("Position", "rt-sub", wrap=False), self.pos, ui.label("Text size", "rt-sub", wrap=False),
                      self.size, ui.button("Save overlay settings", self.save_conf),
                      ui.button(f"Try it ({demo()})", self.try_overlay)))

        t = self.card("FPS test", "Runs a program under MangoHud, logs every frame for the chosen time and "
                                  "reports average, 1 % low and 0.1 % low FPS.")
        self.cmd = ui.entry(demo(), "Program to test, e.g. a game command", 40)
        self.dur = ui.combo(["10", "30", "60", "120", "300"], 1)
        t.add(ui.hbox(self.cmd, ui.label("seconds", "rt-sub", wrap=False), self.dur,
                      ui.button("Start FPS test", self.fps_test, "rt-primary")))
        self.runs = ui.label("", "rt-sub", selectable=True)
        t.add(self.runs)
        self._mango_state()
        self._runs()

    def shown(self):
        self._mango_state()          # show_all() after building would re-show the Install button

    # ---- CPU
    def run_cpu(self):
        self.cpu_btn.set_sensitive(False)
        self.say(f"Running the CPU benchmark ({bench.SECONDS * 2} s)...")

        def done(r):
            self.cpu_btn.set_sensitive(True)
            if isinstance(r, tuple):
                self.say(r[1], False)
                return
            r["kind"] = "CPU"
            bench.add_history(r)
            log_activity(f"CPU benchmark: {r['single']} / {r['multi']} MB/s")
            self.say(f"CPU: {r['single']} MB/s on one thread, {r['multi']} MB/s on {r['threads']} threads.")
            self._history()
        ui.bg(bench.cpu_benchmark, done)

    # ---- WebGL
    def _engine_state(self):
        if webkit() is None:
            self.engine_lbl.set_text("The built-in browser engine (WebKitGTK) isn't installed: Start installs it once "
                                     "from your distribution (about 140 MB), or use Firefox.")
        else:
            self.engine_lbl.set_text("")

    def run_render(self, firefox=False):
        def cb(kind, data):
            GLib.idle_add(lambda: (self._render_done(kind, data), False)[1])
        if not firefox and webkit() is None:
            from ..core import distro
            pk = ["webkit2gtk-4.1"] if distro.family() == "arch" else ["gir1.2-webkit2-4.1"]
            if not ui.confirm(self.app, "Install WebKitGTK?", "The benchmark runs in ReTweaks' own window with "
                              f"WebKitGTK ({pk[0]}, about 140 MB, from your distribution). Install it now?", "Install"):
                return
            self.run_root(root, "pkg-install", *pk, busy="Installing WebKitGTK...",
                          then=lambda ok, m: (self._engine_state(), self.run_render() if ok and webkit() else None))
            return
        self.session = renderbench.Session(cb)
        if firefox:
            ok, msg = ui.launch(["firefox", "--new-window", self.session.url])
            self.say("Firefox opened: press Start there and keep the window in front." if ok else msg, ok)
            return
        self.bench_win = BenchWindow(self.app, self.session.url)
        self.bench_win.show_all()
        self.say("Benchmark running in its own window (22 s)...")

    def _render_done(self, kind, data):
        if kind == "benchmark":
            data.update(kind="Render", when=time.strftime("%Y-%m-%d %H:%M"))
            if getattr(self, "bench_win", None) is not None:
                # WebKit reports a masked GPU name ("Apple GPU") for privacy; use the one ReTweaks reads itself
                from ..core import system
                g = system.gpus()
                if g:
                    data["renderer"] = g[0]["renderer"] or g[0]["name"]
            bench.add_history(data)
            log_activity(f"Render benchmark: {data['score']}")
            self.say(f"Render score {data['score']:,} ({data['fps']:.1f} FPS, 1 % low {data['low_fps']:.1f}) on "
                     f"{data['renderer']}.")
            self._history()
        else:
            self.say("The render benchmark didn't send a result (closed or timed out).", False)
        w = getattr(self, "bench_win", None)
        if w is not None:
            GLib.timeout_add(2500, lambda: (w.destroy(), False)[1])
            self.bench_win = None

    def _history(self):
        lines = []
        for h in bench.load_history()[-10:][::-1]:
            if h.get("kind") == "CPU":
                lines.append(f"{h['when']}  CPU  {h['single']} MB/s single · {h['multi']} MB/s all threads")
            elif h.get("kind") == "Render":
                lines.append(f"{h['when']}  Render  score {h['score']:,} · {h['fps']:.1f} FPS · {h['renderer']}")
        self.hist.set_text("\n".join(lines) or "No runs yet.")

    # ---- MangoHud
    def _mango_state(self):
        ok = have("mangohud")
        self.mango_state.set_text("MangoHud is installed." if ok else "MangoHud isn't installed yet.")
        self.install_btn.set_visible(not ok)

    def install_mango(self):
        self.run_root(root, "pkg-install", "mangohud", "mesa-utils", "vulkan-tools", busy="Installing MangoHud...",
                      then=lambda ok, m: self._mango_state())

    def save_conf(self):
        p = bench.write_mango_conf([k for k, cb in self.checks.items() if cb.get_active()],
                                   self.pos.get_active_text(), self.size.get_value_as_int())
        log_activity("Saved MangoHud overlay settings")
        self.say(f"Saved {p}. Right Shift+F12 hides/shows the overlay in a game.")

    def try_overlay(self):
        if not have("mangohud") or not have(demo().split()[0]):
            self.say("Install MangoHud first.", False)
            return
        self.save_conf()
        ok, msg = ui.launch(["mangohud", *shlex.split(demo())])
        self.say(f"{demo()} started with the overlay; close its window when done." if ok else msg, ok)

    def fps_test(self):
        if not have("mangohud"):
            self.say("Install MangoHud first.", False)
            return
        try:
            argv = shlex.split(self.cmd.get_text())
        except ValueError as e:
            self.say(str(e), False)
            return
        if not argv:
            return
        secs = int(self.dur.get_active_text())
        bench.LOG_DIR.mkdir(parents=True, exist_ok=True)
        conf = (f"output_folder={bench.LOG_DIR},autostart_log=1,log_duration={secs},fps,frametime,"
                "log_interval=0")
        env = dict(os.environ, MANGOHUD="1", MANGOHUD_CONFIG=conf)
        start = time.time()
        try:
            proc = subprocess.Popen(["mangohud", *argv], env=env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.say(f"Couldn't start {argv[0]}: {e.strerror}", False)
            return
        self.say(f"Logging {secs} s of frames from {argv[0]}...")

        def wait():
            end = time.time() + secs + 4
            while time.time() < end and proc.poll() is None:
                time.sleep(0.5)
            if argv[0] in DEMOS and proc.poll() is None:      # demos run forever; games are left alone
                proc.terminate()
            for _ in range(10):
                f = bench.latest_log(start)
                if f:
                    return bench.parse_log(f)
                time.sleep(0.5)
            raise ValueError("MangoHud didn't record any frames. The program must use Vulkan or OpenGL, and "
                             "MangoHud must support your GPU driver (it skips virtual GPUs such as VMware/VirtualBox's).")

        def done(r):
            if isinstance(r, tuple):
                self.say(r[1], False)
                return
            r.update(program=argv[0], seconds=secs, when=time.strftime("%Y-%m-%d %H:%M"))
            bench.save_run(r)
            log_activity(f"FPS test {argv[0]}: {r['avg']:.1f} avg")
            self.say(f"{argv[0]}: {r['avg']:.1f} FPS average, 1 % low {r['low1']:.1f}, 0.1 % low {r['low01']:.1f} "
                     f"({r['frames']} frames).")
            self._runs()
        ui.bg(wait, done)

    def _runs(self):
        runs = bench.load_runs()[-8:][::-1]
        lines = [f"{r['when']}  {r['program']}  {r['avg']:.1f} avg · {r['low1']:.1f} 1% low · {r['low01']:.1f} "
                 f"0.1% low · slowest frame {r['slowest_ms']:.1f} ms" for r in runs]
        if len(runs) >= 2:
            d = runs[0]["avg"] - runs[1]["avg"]
            lines.append(f"Last two runs: {d:+.1f} FPS average ({100 * d / runs[1]['avg']:+.1f} %).")
        self.runs.set_text("\n".join(lines) or "No FPS tests yet.")
