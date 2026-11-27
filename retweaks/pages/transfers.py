import threading
import time
from pathlib import Path

from gi.repository import GLib

from .. import ui
from ..core import file_transfers as FT
from ..util import log_activity


class Transfers(ui.Page):
    title = "File transfers"
    subtitle = ("Send files to anyone with a code. Files are zipped and encrypted with AES-256 on this PC before "
                "upload; only the encrypted data goes to the temporary host (litterbox.catbox.moe). Codes work with "
                "ReTweaks on Windows too. Max 1 GB.")
    keywords = "send receive share files code upload encrypted litterbox"

    def build(self):
        s = self.card("Send")
        self.paths = []
        self.sel = ui.label("Nothing selected.", "rt-sub")
        self.life = ui.combo(list(FT.LIFETIMES), 3)
        s.add(ui.hbox(ui.button("Add files...", self.add_files), ui.button("Add folder...", self.add_folder),
                      ui.button("Clear", self.clear)))
        s.add(self.sel)
        self.send_btn = ui.button("Upload and get code", self.send, "rt-primary")
        s.add(ui.hbox(ui.label("Keep online for", "rt-sub", wrap=False), self.life, self.send_btn,
                      ui.button("Cancel", lambda: self.cancel.set())))
        self.code_out = ui.entry(width=60)
        self.code_out.set_editable(False)
        s.add(ui.hbox(self.code_out, ui.button("Copy code", lambda: (ui.copy_to_clipboard(self.code_out.get_text()),
                                                                     self.say("Code copied.")))))
        r = self.card("Receive")
        self.code_in = ui.entry(placeholder="Paste a code (RTF1....)", width=60)
        r.add(ui.hbox(self.code_in, ui.button("Download...", self.receive, "rt-primary")))
        self.cancel = threading.Event()

    def _sel_text(self):
        self.sel.set_text("\n".join(self.paths) if self.paths else "Nothing selected.")

    def add_files(self):
        p = ui.choose_file(self.app, "Choose files", multiple=True)
        if p:
            self.paths += [x for x in p if x not in self.paths]
            self._sel_text()

    def add_folder(self):
        p = ui.choose_file(self.app, "Choose a folder", folder=True)
        if p and p not in self.paths:
            self.paths.append(p)
            self._sel_text()

    def clear(self):
        self.paths = []
        self._sel_text()

    def _prog(self, text):
        GLib.idle_add(self.say, text)

    def send(self):
        if not self.paths:
            self.say("Add files or a folder first.", False)
            return
        self.cancel.clear()
        self.send_btn.set_sensitive(False)
        life = FT.LIFETIMES[self.life.get_active_text()]

        def done(r):
            self.send_btn.set_sensitive(True)
            if isinstance(r, tuple):
                self.say(explain(r[1]), False)
                return
            self.code_out.set_text(r["code"])
            exp = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["expires"]))
            log_activity(f"Sent {len(self.paths)} item(s), {r['bytes'] / 1e6:.1f} MB")
            self.say(f"Uploaded {r['bytes'] / 1e6:.1f} MB. Share the code; it works until {exp}.")
        ui.bg(lambda: FT.send([Path(p) for p in self.paths], life, self.cancel, self._prog), done)

    def receive(self):
        code = self.code_in.get_text().strip()
        try:
            FT.parse_code(code)
        except FT.TransferError as e:
            self.say(str(e), False)
            return
        dest = ui.choose_file(self.app, "Save the received ZIP as", save=True, name="received.zip")
        if not dest:
            return
        self.cancel.clear()

        def done(r):
            if isinstance(r, tuple):
                self.say(explain(r[1]), False)
                return
            log_activity(f"Received transfer to {r}")
            self.say(f"Saved {r}. It's a ZIP: open it in the archive manager.")
        ui.bg(lambda: FT.receive(code, dest, self.cancel, self._prog), done)


def explain(err):
    """Turns a transfer error into a clear message. Network filters (school, work, parental controls, some
    antivirus) often block file-sharing sites; that shows up as HTTP 403/412 pages or failed secure connections."""
    msg = err.split(": ", 1)[-1]
    if any(x in err for x in ("HTTP 403", "HTTP 412", "SSL", "CERTIFICATE", "certificate", "timed out",
                              "Name or service not known", "Connection refused")):
        msg += (" The file host (litterbox.catbox.moe) couldn't be reached properly. This usually means this network "
                "blocks file-sharing sites, or the service is refusing uploads right now. Try another network later.")
    return msg
