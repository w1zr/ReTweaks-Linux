import json
import threading

from gi.repository import GLib, Gtk, Pango

from .. import ui
from ..core import ai, distro
from ..util import log_activity, root, settings


class AIPage(ui.Page):
    title = "AI assistant"
    subtitle = ("Ask about your PC in plain words. The AI runs on this PC through Ollama: your questions and PC "
                "facts never leave the computer. It gives advice only and can't change settings.")
    keywords = "ai assistant chat ollama llama local help ask question advice"

    def build(self):
        self.history = []          # [{role, content}] sent to the model
        self.cancel = threading.Event()
        self.busy = False

        st = self.card("Local AI engine")
        self.state = ui.label("Checking...", "rt-sub")
        st.add(self.state)
        self.install_btn = ui.button("Install Ollama", self.install)
        self.start_btn = ui.button("Start Ollama", self.start)
        st.add(ui.hbox(self.install_btn, self.start_btn))
        self.models_box = ui.vbox(spacing=6)
        st.add(self.models_box)

        m = self.card("Model")
        self.model = ui.combo([], cb=lambda name: settings().set("ai_model", name) if name else None)
        self.dl = ui.combo([f"{name}  -  {desc}" for _, name, desc in ai.MODELS])
        m.add(ui.hbox(ui.label("Use", "rt-sub", wrap=False), self.model,
                      ui.button("Delete", self.delete_model, "rt-danger")))
        m.add(ui.hbox(self.dl, ui.button("Download", self.download, "rt-primary"),
                      ui.button("Stop", lambda: self.cancel.set())))
        self.prog = Gtk.ProgressBar()
        self.prog.set_no_show_all(True)
        m.add(self.prog)
        m.add(ui.label("Models come from Ollama's library (ollama.com) and are saved in ~/.ollama. "
                       "The download is the only time the AI uses the internet.", "rt-muted"))

        c = self.card("Chat")
        self.chat_box = ui.vbox(spacing=10)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(320)
        sw.add(self.chat_box)
        self.chat_sw = sw
        c.add(sw)
        quick = Gtk.FlowBox()
        quick.set_selection_mode(Gtk.SelectionMode.NONE)
        quick.set_max_children_per_line(6)
        for name, q in ai.PROMPTS.items():
            quick.add(ui.button(name, lambda q=q: self.ask(q)))
        c.add(quick)
        self.entry = ui.entry(placeholder="Ask anything about your PC...", width=60)
        self.entry.connect("activate", lambda *_: self.ask(self.entry.get_text()))
        self.send_btn = ui.button("Send", lambda: self.ask(self.entry.get_text()), "rt-primary")
        row = ui.hbox(self.entry, self.send_btn, ui.button("Stop", lambda: self.cancel.set()))
        self.entry.set_hexpand(True)
        c.add(row)
        self.use_ctx = Gtk.CheckButton(label="Include my PC facts (hardware, live load, applied tweaks)")
        self.use_ctx.set_active(settings().get("ai_use_context", True) is not False)
        self.use_ctx.connect("toggled", lambda b: settings().set("ai_use_context", b.get_active()))
        c.add(ui.hbox(self.use_ctx, ui.button("View context", self.view_context), ui.button("Clear chat", self.clear),
                      ui.button("Retry", self.retry)))
        self.refresh()

    # ---- engine state
    def refresh(self):
        def work():
            return ai.installed(), ai.running(), ai.models() if ai.running() else []

        def done(r):
            if r[0] == "error":
                return
            inst, ver, models = r
            fam = distro.family()
            if not inst:
                if fam == "arch":
                    self.state.set_text("Ollama isn't installed. It's in Arch's official repository (package "
                                        "'ollama', about 30 MB plus the model you choose).")
                    self.install_btn.set_visible(True)
                else:
                    self.state.set_text("Ollama isn't installed, and Ubuntu's archive doesn't have it. Install it from "
                                        "Ollama's official site (ollama.com/download/linux), then press Check again.")
                    self.install_btn.set_label("Open ollama.com")
                    self.install_btn.set_visible(True)
                self.start_btn.set_label("Check again")
                self.start_btn.set_visible(True)
            elif not ver:
                self.state.set_text("Ollama is installed but not running. ReTweaks starts it for you while it's "
                                    "open (no background service).")
                self.install_btn.set_visible(False)
                self.start_btn.set_label("Start Ollama")
                self.start_btn.set_visible(True)
            else:
                self.state.set_text(f"Ollama {ver} is running on this PC. "
                                    f"{len(models)} model(s) installed.")
                self.install_btn.set_visible(False)
                self.start_btn.set_visible(False)
            self.model.remove_all()
            want = settings().get("ai_model") or ai.DEFAULT_MODEL
            for i, m in enumerate(models):
                self.model.append_text(m["name"])
                if m["name"] == want:
                    self.model.set_active(i)
            if models and self.model.get_active() < 0:
                self.model.set_active(0)
            if ver and not models:
                self.say("Download a model below to start chatting.")
        ui.bg(work, done)

    def shown(self):
        if self._built and not self.busy:
            if ai.installed() and not ai.running():
                self.start()
            else:
                self.refresh()

    def install(self):
        if distro.family() != "arch":
            ui.open_uri("https://ollama.com/download/linux")
            return
        if ui.confirm(self.app, "Install Ollama?", "Installs the 'ollama' package from Arch's official repository. "
                      "Nothing starts at boot; ReTweaks runs it only while you use the AI.", "Install"):
            self.run_root(root, "pkg-install", "ollama", busy="Installing Ollama...",
                          then=lambda ok, m: self.start() if ok else None)

    def start(self):
        if not ai.installed():
            self.refresh()
            return
        self.say("Starting Ollama...")
        ui.bg(ai.start_server, lambda r: (self.say(r[1], r[0]), self.refresh()))

    # ---- models
    def download(self):
        if not ai.running():
            self.say("Start Ollama first.", False)
            return
        name = ai.MODELS[self.dl.get_active()][0]
        self.cancel.clear()
        self.prog.show()
        self.prog.set_fraction(0)

        def prog(text, frac):
            def ui_update():
                self.prog.set_text(text)
                self.prog.set_show_text(True)
                if frac is not None:
                    self.prog.set_fraction(frac)
                else:
                    self.prog.pulse()
            GLib.idle_add(ui_update)

        def done(r):
            self.prog.hide()
            ok, msg = r if r[0] != "error" else (False, r[1])
            log_activity(f"AI model {name}: {msg}", ok)
            self.say(msg, ok)
            if ok:
                settings().set("ai_model", name)
            self.refresh()
        self.say(f"Downloading {name}...")
        ui.bg(ai.pull, done, name, prog, self.cancel)

    def delete_model(self):
        name = self.model.get_active_text()
        if name and ui.confirm(self.app, f"Delete {name}?", "Frees its disk space; you can download it again.",
                               "Delete"):
            ui.bg(ai.delete, lambda r: (self.say(r[1], r[0] is True), self.refresh()), name)

    # ---- chat
    def _bubble(self, who, text=""):
        lbl = ui.label(text, selectable=True)
        lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        box = Gtk.Box()
        box.get_style_context().add_class("rt-bubble-user" if who == "user" else "rt-bubble-ai")
        box.pack_start(lbl, True, True, 0)
        box.set_halign(Gtk.Align.END if who == "user" else Gtk.Align.START)
        lbl.set_max_width_chars(80)
        self.chat_box.pack_start(box, False, False, 0)
        box.show_all()
        self._scroll()
        return lbl

    def _scroll(self):
        def go():
            adj = self.chat_sw.get_vadjustment()
            adj.set_value(adj.get_upper())
            return False
        GLib.timeout_add(50, go)

    def ask(self, question, draft=False):
        """Sends a question. With draft=True the question is only put in the box (the 'AI help' buttons)."""
        question = (question or "").strip()
        if draft:
            self.entry.set_text(question)
            self.entry.grab_focus()
            return
        if not question or self.busy:
            return
        model = self.model.get_active_text()
        if not ai.running() or not model:
            self.say("Start Ollama and download a model first.", False)
            return
        self.entry.set_text("")
        self._bubble("user", question)
        reply = self._bubble("ai", "Thinking...")
        self.busy = True
        self.cancel.clear()
        self.send_btn.set_sensitive(False)
        use_ctx = self.use_ctx.get_active()
        first = [True]

        def token(t):
            def add():
                if first[0]:
                    reply.set_text("")
                    first[0] = False
                reply.set_text(reply.get_text() + t)
                self._scroll()
            GLib.idle_add(add)

        def work():
            content = question
            if use_ctx:
                content = ai.context_text(ai.context()) + "\n\nQuestion: " + question
            msgs = self.history + [{"role": "user", "content": content}]
            ok, text = ai.chat(model, msgs, token, self.cancel)
            return ok, text, content

        def done(r):
            self.busy = False
            self.send_btn.set_sensitive(True)
            if r[0] == "error":
                reply.set_text(r[1])
                return
            ok, text, content = r
            if not ok:
                reply.set_text(f"Error: {text}")
                self.say(text, False)
                return
            self.history += [{"role": "user", "content": content}, {"role": "assistant", "content": text}]
            self.history = self.history[-12:]
            self.last_question = question
            log_activity(f"AI question ({model})")
        ui.bg(work, done)

    def retry(self):
        q = getattr(self, "last_question", None)
        if q and len(self.history) >= 2:
            self.history = self.history[:-2]
            self.ask(q)

    def clear(self):
        self.history = []
        for ch in self.chat_box.get_children():
            self.chat_box.remove(ch)

    def view_context(self):
        def done(ctx):
            if isinstance(ctx, tuple):
                return
            d = Gtk.Dialog(title="What the AI sees", transient_for=self.app, modal=True)
            d.add_button("Close", Gtk.ResponseType.CLOSE)
            d.set_default_size(620, 480)
            tv = ui.text_view(json.dumps(ctx, indent=2), height=420)
            d.get_content_area().pack_start(ui.label("These facts are added to your question and sent to the "
                                                     "local model only (127.0.0.1).", "rt-sub"), False, False, 6)
            d.get_content_area().pack_start(tv, True, True, 0)
            d.show_all()
            d.run()
            d.destroy()
        ui.bg(ai.context, done)

    def quit(self):
        self.cancel.set()
        ai.stop_server()


def ask_ai(app, question):
    """'AI help' buttons on other pages: open the assistant with a draft question (never sends by itself)."""
    page = app.pages["ai"]
    app.show_page("ai")
    page.ask(question, draft=True)


def help_button(page, question):
    return ui.button("AI help", lambda: ask_ai(page.app, question),
                     tooltip="Opens the AI assistant with this question ready to send")
