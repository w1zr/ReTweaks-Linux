import base64
import hashlib
import json
import os
import subprocess
import urllib.parse
from pathlib import Path

from gi.repository import Gdk, GdkPixbuf, Gtk

from .. import ui
from ..core import distro
from ..util import have, log_activity, root, run

IMG_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "BMP": "bmp", "ICO": "ico"}


class Daily(ui.Page):
    title = "Daily tools"
    subtitle = "Small everyday helpers. Everything runs on this PC; nothing is uploaded."
    keywords = "keep awake on top ocr image to text convert resize pdf text sha256 checksum color picker"

    def build(self):
        k = self.card("Window and power")
        self.top = Gtk.CheckButton(label="Keep ReTweaks on top of other windows")
        self.top.connect("toggled", lambda b: self.app.set_keep_above(b.get_active()))
        self.awake = Gtk.CheckButton(label="Keep the PC awake (no screen blanking or sleep) while ReTweaks is open")
        self.awake.connect("toggled", self.keep_awake)
        if distro.session() != "wayland":       # Wayland compositors decide stacking themselves
            k.add(self.top)
        k.add(self.awake)
        self.inhibit = None

        o = self.card("Image to text (OCR)", "Reads text from a picture with Tesseract (English).")
        o.add(ui.hbox(ui.button("Choose picture...", self.ocr), ui.button("Install Tesseract", self.install_ocr)))
        self.ocr_out = ui.text_view(height=120, mono=False)
        o.add(self.ocr_out)

        c = self.card("Image converter and resizer")
        self.fmt = ui.combo(list(IMG_FORMATS))
        self.maxw = ui.spin(0, 10000, 0)
        c.add(ui.hbox(ui.label("To", "rt-sub", wrap=False), self.fmt, ui.label("Max width (0 = keep)", "rt-sub",
                                                                               wrap=False), self.maxw,
                      ui.button("Choose images and convert...", self.convert)))
        p = self.card("Images to PDF", "Up to 50 images, one per page, in the order you pick them.")
        p.add(ui.button("Choose images...", self.to_pdf))

        t = self.card("Text toolbox")
        self.text = ui.text_view(height=140)
        t.add(self.text)
        ops = [("Trim", lambda s: "\n".join(l.strip() for l in s.splitlines())),
               ("Remove blank lines", lambda s: "\n".join(l for l in s.splitlines() if l.strip())),
               ("Remove duplicates", lambda s: "\n".join(dict.fromkeys(s.splitlines()))),
               ("Sort", lambda s: "\n".join(sorted(s.splitlines(), key=str.lower))),
               ("UPPER", str.upper), ("lower", str.lower),
               ("Format JSON", lambda s: json.dumps(json.loads(s), indent=2, ensure_ascii=False)),
               ("URL encode", lambda s: urllib.parse.quote(s)), ("URL decode", urllib.parse.unquote),
               ("Base64 encode", lambda s: base64.b64encode(s.encode()).decode()),
               ("Base64 decode", lambda s: base64.b64decode(s.encode()).decode("utf-8", "replace"))]
        fb = Gtk.FlowBox()
        fb.set_selection_mode(Gtk.SelectionMode.NONE)
        fb.set_max_children_per_line(6)
        for name, fn in ops:
            fb.add(ui.button(name, lambda fn=fn, name=name: self.text_op(fn, name)))
        t.add(fb)

        h = self.card("SHA-256 checksum")
        self.expect = ui.entry(placeholder="Expected checksum (optional)", width=66)
        h.add(ui.hbox(ui.button("Choose file...", self.sha), self.expect))
        self.sha_out = ui.label("", selectable=True)
        h.add(self.sha_out)

        cp = self.card("Colour picker")
        self.swatch = Gtk.DrawingArea()
        self.swatch.set_size_request(40, 40)
        self.color = (0, 0, 0)
        self.swatch.connect("draw", lambda w, cr: (cr.set_source_rgb(*[v / 255 for v in self.color]), cr.paint()))
        self.col_lbl = ui.label("", selectable=True)
        cp.add(ui.hbox(ui.button("Pick from screen in 3 s", self.pick_screen),
                       ui.button("Pick from image...", self.pick_image), self.swatch, self.col_lbl))

    # ---- keep awake: systemd-inhibit + xset while ticked
    def keep_awake(self, b):
        if b.get_active():
            self.inhibit = subprocess.Popen(["systemd-inhibit", "--what=idle:sleep", "--who=ReTweaks",
                                             "--why=Keep awake (Daily tools)", "sleep", "infinity"])
            if distro.session() != "wayland":     # X11 screen blanking; on Wayland the inhibitor is enough
                run(["xset", "s", "off", "-dpms"], timeout=5)
            log_activity("Keep awake on")
        else:
            if self.inhibit:
                self.inhibit.terminate()
                self.inhibit = None
            if distro.session() != "wayland":
                run(["xset", "s", "on", "+dpms"], timeout=5)
            log_activity("Keep awake off")

    def quit(self):
        if self.inhibit:
            self.inhibit.terminate()
            if distro.session() != "wayland":
                run(["xset", "s", "on", "+dpms"], timeout=5)

    # ---- OCR
    def install_ocr(self):
        self.run_root(root, "pkg-install", *(["tesseract", "tesseract-data-eng"] if distro.family() == "arch" else ["tesseract-ocr", "tesseract-ocr-eng"]), busy="Installing Tesseract...")

    def ocr(self):
        if not have("tesseract"):
            self.say("Install Tesseract first (button next to it).", False)
            return
        p = ui.choose_file(self.app, "Choose a picture")
        if not p:
            return

        def done(r):
            rc, out, err = r if r[0] != "error" else (1, "", r[1])
            ui.set_text(self.ocr_out, out.strip() if rc == 0 else err)
            self.say("Text read." if rc == 0 else "Tesseract couldn't read that picture.", rc == 0)
        ui.bg(lambda: run(["tesseract", p, "-", "-l", "eng"], timeout=120), done)

    # ---- images
    def convert(self):
        files = ui.choose_file(self.app, "Choose images", multiple=True)
        if not files:
            return
        from PIL import Image
        fmt = self.fmt.get_active_text()
        ext = IMG_FORMATS[fmt]
        mw = self.maxw.get_value_as_int()
        done = []
        for f in files:
            try:
                im = Image.open(f)
                if mw and im.width > mw:
                    im = im.resize((mw, round(im.height * mw / im.width)), Image.LANCZOS)
                if fmt in ("JPEG", "BMP") and im.mode in ("RGBA", "P", "LA"):
                    im = im.convert("RGB")
                out = Path(f).with_suffix("." + ext)
                if out == Path(f):
                    out = Path(f).with_name(Path(f).stem + "-converted." + ext)
                if fmt == "ICO":
                    im.save(out, sizes=[(s, s) for s in (16, 32, 48, 64, 128, 256) if s <= max(im.size)])
                else:
                    im.save(out)
                done.append(out.name)
            except Exception as e:
                self.say(f"{Path(f).name}: {e}", False)
                return
        log_activity(f"Converted {len(done)} image(s) to {fmt}")
        self.say(f"Saved next to the originals: {', '.join(done)}")

    def to_pdf(self):
        files = ui.choose_file(self.app, "Choose images", multiple=True)
        if not files:
            return
        if len(files) > 50:
            self.say("Choose at most 50 images.", False)
            return
        out = ui.choose_file(self.app, "Save PDF as", save=True, name="images.pdf")
        if not out:
            return
        from PIL import Image
        try:
            pages = [Image.open(f).convert("RGB") for f in files]
            pages[0].save(out, save_all=True, append_images=pages[1:])
            log_activity(f"PDF with {len(pages)} page(s): {out}")
            self.say(f"Saved {out} ({len(pages)} pages).")
        except Exception as e:
            self.say(str(e), False)

    # ---- text
    def text_op(self, fn, name):
        try:
            ui.set_text(self.text, fn(ui.get_text(self.text)))
            self.say(f"{name} done.")
        except Exception as e:
            self.say(f"{name}: {e}", False)

    # ---- checksum
    def sha(self):
        p = ui.choose_file(self.app, "Choose a file")
        if not p:
            return

        def work():
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            return h.hexdigest()

        def done(d):
            if isinstance(d, tuple):
                self.sha_out.set_text(d[1])
                return
            exp = self.expect.get_text().strip().lower()
            verdict = "" if not exp else ("  ✔ matches" if exp == d else "  ✖ does NOT match")
            self.sha_out.set_text(f"{os.path.basename(p)}\n{d}{verdict}")
        self.sha_out.set_text("Calculating...")
        ui.bg(work, done)

    # ---- colour picker
    def _set_color(self, rgb):
        self.color = rgb
        self.swatch.queue_draw()
        hx = "#%02x%02x%02x" % rgb
        self.col_lbl.set_text(f"{hx}   rgb{rgb}")
        ui.copy_to_clipboard(hx)
        self.say(f"{hx} copied.")

    def pick_screen(self):
        from gi.repository import GLib
        self.say("Point at the colour; reading it in 3 s...")

        def read():
            pos = ui.pointer_position()
            if pos is None:
                self.say("Couldn't read the pointer position.", False)
                return False
            x, y = pos
            if distro.session() == "wayland":
                # Wayland: read the screen pixel with grim (screenshot tool), the only way an app may see it
                import tempfile
                f = tempfile.mktemp(suffix=".png")
                rc, _, err = run(["grim", "-g", f"{x},{y} 1x1", f], timeout=10)
                if rc != 0:
                    self.say("Reading the screen on Wayland needs 'grim'." if rc == 127 else err.strip(), False)
                    return False
                from PIL import Image
                px = Image.open(f).convert("RGB").getpixel((0, 0))
                os.unlink(f)
            else:
                pb = Gdk.pixbuf_get_from_window(Gdk.get_default_root_window(), x, y, 1, 1)
                px = pb.get_pixels()
            self._set_color((px[0], px[1], px[2]))
            return False
        GLib.timeout_add(3000, read)

    def pick_image(self):
        p = ui.choose_file(self.app, "Choose an image")
        if not p:
            return
        d = Gtk.Dialog(title="Click a colour", transient_for=self.app, modal=True)
        pb = GdkPixbuf.Pixbuf.new_from_file(p)
        scale = min(1.0, 900 / pb.get_width(), 600 / pb.get_height())
        shown = pb.scale_simple(max(1, int(pb.get_width() * scale)), max(1, int(pb.get_height() * scale)),
                                GdkPixbuf.InterpType.BILINEAR)
        eb = Gtk.EventBox()
        eb.add(Gtk.Image.new_from_pixbuf(shown))

        def click(w, ev):
            x, y = min(int(ev.x / scale), pb.get_width() - 1), min(int(ev.y / scale), pb.get_height() - 1)
            sub = pb.new_subpixbuf(x, y, 1, 1).copy()
            px = sub.get_pixels()
            self._set_color((px[0], px[1], px[2]))
            d.response(Gtk.ResponseType.OK)
        eb.connect("button-press-event", click)
        d.get_content_area().add(eb)
        d.show_all()
        d.run()
        d.destroy()
