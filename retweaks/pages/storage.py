import fnmatch
import os
import shutil
import threading
import time
from pathlib import Path

import psutil
from gi.repository import Gtk

from .. import ui
from ..util import human_bytes, log_activity, root, run, settings

HOME = Path.home()
CLEAN_TARGETS = [  # (name, path, description) - only the user's own files
    ("Thumbnails", HOME / ".cache" / "thumbnails", "Picture previews, rebuilt when needed."),
    ("App caches", HOME / ".cache", "Everything in ~/.cache (apps rebuild it). Close apps first."),
    ("Trash", HOME / ".local" / "share" / "Trash", "Files you deleted in Thunar."),
    ("Your temp files", Path("/tmp"), "Files you own in /tmp older than one day."),
]


def size_of(path, cancel=None, only_mine_older=None):
    total, n = 0, 0
    me = os.getuid()
    for dp, dn, fn in os.walk(path, onerror=lambda e: None):
        if cancel and cancel.is_set():
            break
        for f in fn:
            try:
                st = os.lstat(os.path.join(dp, f))
            except OSError:
                continue
            if only_mine_older is not None and (st.st_uid != me or time.time() - st.st_mtime < only_mine_older):
                continue
            total += st.st_size
            n += 1
    return total, n


def clean(path, tmp=False):
    freed = 0
    if tmp:
        me = os.getuid()
        for dp, dn, fn in os.walk(path, onerror=lambda e: None):
            for f in fn:
                p = os.path.join(dp, f)
                try:
                    st = os.lstat(p)
                    if st.st_uid == me and time.time() - st.st_mtime > 86400:
                        os.unlink(p)
                        freed += st.st_size
                except OSError:
                    pass
        return freed
    before, _ = size_of(path)
    for child in Path(path).iterdir() if Path(path).exists() else []:
        try:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink()
        except OSError:
            pass
    after, _ = size_of(path)
    return before - after


class Storage(ui.Page):
    title = "Storage and cleanup"
    subtitle = "Drives, a file browser, safe cleanup with a preview first, a disk usage breakdown and file search."
    keywords = "disk space cleanup cache trash temp large files find storage explorer"

    def build(self):
        d = self.card("Drives")
        sw, _, self.drives = ui.make_list(["Mount point", "Device", "Type", "Used", "Free", "Size", "Use %"])
        sw.set_min_content_height(120)
        d.add(sw)
        d.add(ui.hbox(ui.button("Refresh", self.load_drives),
                      ui.button("Show partitions", self.lsblk)))
        self.lsblk_out = ui.label("", "rt-sub", selectable=True)
        d.add(self.lsblk_out)
        self.load_drives()

        b = self.card("File browser")
        self.path = ui.entry(str(HOME), width=50)
        self.path.connect("activate", lambda *_: self.browse(self.path.get_text()))
        b.add(ui.hbox(ui.button("Up", lambda: self.browse(str(Path(self.path.get_text()).parent))),
                      ui.button("Home", lambda: self.browse(str(HOME))), self.path, ui.button("Go", lambda: self.browse(
                          self.path.get_text()))))
        sw, self.fview, self.files = ui.make_list(["Name", "Type", "Size", "Modified"])
        self.fview.connect("row-activated", self._open_row)
        b.add(sw)
        b.add(ui.hbox(ui.button("Show in file manager", lambda: ui.open_folder(self._selected_path())),
                      ui.button("Copy path", lambda: (ui.copy_to_clipboard(self._selected_path()),
                                                      self.say("Path copied.")))))
        self.browse(str(HOME))

        c = self.card("Cleanup", "Preview first; nothing is deleted until you press Clean.")
        self.clean_rows = {}
        for name, path, desc in CLEAN_TARGETS:
            lbl = ui.label("…", "rt-sub", wrap=False)
            btn = ui.button("Clean", lambda n=name, p=path: self.clean(n, p))
            row = ui.hbox(ui.vbox(ui.label(name, "rt-card-title"), ui.label(f"{path} · {desc}", "rt-muted"), spacing=2))
            row.pack_end(btn, False, False, 0)
            row.pack_end(lbl, False, False, 0)
            c.add(row)
            self.clean_rows[name] = lbl
        c.add(ui.hbox(ui.button("Preview sizes", self.preview, "rt-primary"),
                      ui.button("Clean package cache (admin)", lambda: self.run_root(root, "pkg-clean")),
                      ui.button("Trim system log to 100 MB (admin)", lambda: self.run_root(root, "journal-vacuum"))))

        u = self.card("Disk usage breakdown")
        self.scan_path = ui.entry(str(HOME), width=40)
        self.scan_btn = ui.button("Scan", self.scan, "rt-primary")
        u.add(ui.hbox(self.scan_path, self.scan_btn, ui.button("Cancel", lambda: self.cancel.set())))
        self.usage = ui.text_view(height=220)
        u.add(self.usage)
        self.cancel = threading.Event()

        f = self.card("Find files")
        self.pattern = ui.entry(placeholder="Name or pattern, e.g. *.iso", width=30)
        self.hidden_cb = Gtk.CheckButton(label="Include hidden")
        self.hidden_cb.set_active(bool(settings().get("storage_show_hidden")))
        f.add(ui.hbox(self.pattern, self.hidden_cb, ui.button("Find in folder above", self.find)))
        self.found = ui.text_view(height=160)
        f.add(self.found)

    # ---- drives
    def load_drives(self):
        self.drives.clear()
        for p in psutil.disk_partitions(all=False):
            if p.mountpoint.startswith(("/snap", "/boot/efi")) or p.fstype in ("squashfs", "iso9660"):
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except OSError:
                continue
            self.drives.append([p.mountpoint, p.device, p.fstype, human_bytes(u.used), human_bytes(u.free),
                                human_bytes(u.total), f"{u.percent:.0f} %"])

    def lsblk(self):
        rc, out, err = run(["lsblk", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS,MODEL"], timeout=10)
        self.lsblk_out.set_text(out if rc == 0 else err)

    # ---- browser
    def browse(self, path):
        p = Path(os.path.expanduser(path))
        if not p.is_dir():
            self.say(f"{p} isn't a folder.", False)
            return
        self.path.set_text(str(p))
        self.files.clear()
        show_hidden = self.hidden_cb.get_active() if hasattr(self, "hidden_cb") else False
        try:
            entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
        except OSError as e:
            self.say(f"Can't open {p}: {e.strerror}", False)
            return
        for e in entries:
            if e.name.startswith(".") and not show_hidden:
                continue
            try:
                st = e.lstat()
            except OSError:
                continue
            self.files.append([e.name, "Folder" if e.is_dir() else (e.suffix[1:].upper() or "File"),
                               "" if e.is_dir() else human_bytes(st.st_size),
                               time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))])

    def _selected_path(self):
        model, it = self.fview.get_selection().get_selected()
        base = self.path.get_text()
        return os.path.join(base, model[it][0]) if it else base

    def _open_row(self, view, path, col):
        p = os.path.join(self.path.get_text(), self.files[path][0])
        if os.path.isdir(p):
            self.browse(p)
        else:
            ui.open_uri(Path(p).as_uri())

    # ---- cleanup
    def preview(self):
        def work():
            out = {}
            for name, path, _ in CLEAN_TARGETS:
                out[name] = size_of(path, only_mine_older=86400 if name == "Your temp files" else None)
            return out

        def done(r):
            if isinstance(r, tuple):
                self.say(r[1], False)
                return
            for name, (size, n) in r.items():
                self.clean_rows[name].set_text(f"{human_bytes(size)} · {n} files")
            self.say("Preview ready.")
        self.say("Measuring...")
        ui.bg(work, done)

    def clean(self, name, path):
        if not ui.confirm(self.app, f"Clean {name}?", f"Deletes the contents of {path}"
                          + (" (only your files older than a day)" if name == "Your temp files" else "") + ".",
                          "Clean"):
            return

        def done(freed):
            if isinstance(freed, tuple):
                self.say(freed[1], False)
                return
            log_activity(f"Cleaned {name}: {human_bytes(freed)}")
            self.say(f"{name}: {human_bytes(freed)} freed.")
            self.clean_rows[name].set_text("cleaned")
        ui.bg(clean, done, path, name == "Your temp files")

    # ---- usage
    def scan(self):
        root_path = Path(os.path.expanduser(self.scan_path.get_text()))
        self.cancel.clear()
        self.scan_btn.set_sensitive(False)
        self.say(f"Scanning {root_path}...")

        def work():
            top, dirs, files = {}, {}, []
            for dp, dn, fn in os.walk(root_path, onerror=lambda e: None):
                if self.cancel.is_set():
                    break
                dn[:] = [d for d in dn if not os.path.islink(os.path.join(dp, d))]
                rel = Path(dp).relative_to(root_path)
                first = rel.parts[0] if rel.parts else "(files here)"
                for f in fn:
                    fp = os.path.join(dp, f)
                    try:
                        s = os.lstat(fp).st_size
                    except OSError:
                        continue
                    top[first] = top.get(first, 0) + s
                    dirs[dp] = dirs.get(dp, 0) + s
                    files.append((s, fp))
            files.sort(reverse=True)
            return top, sorted(dirs.items(), key=lambda x: -x[1])[:25], files[:50]

        def done(r):
            self.scan_btn.set_sensitive(True)
            if isinstance(r[0], str):
                self.say(r[1], False)
                return
            top, dirs, files = r
            L = ["Top level:"] + [f"  {human_bytes(s):>10}  {n}" for n, s in sorted(top.items(), key=lambda x: -x[1])]
            L += ["", "25 largest folders (files directly inside):"] + [f"  {human_bytes(s):>10}  {p}" for p, s in dirs]
            L += ["", "50 largest files:"] + [f"  {human_bytes(s):>10}  {p}" for s, p in files]
            ui.set_text(self.usage, "\n".join(L))
            self.say("Cancelled (partial results)." if self.cancel.is_set() else "Scan finished.")
        ui.bg(work, done)

    def find(self):
        pat = self.pattern.get_text().strip()
        if not pat:
            return
        if "*" not in pat and "?" not in pat:
            pat = f"*{pat}*"
        base = self.path.get_text()
        hidden = self.hidden_cb.get_active()
        settings().set("storage_show_hidden", hidden)

        def work():
            res = []
            for dp, dn, fn in os.walk(base, onerror=lambda e: None):
                if not hidden:
                    dn[:] = [d for d in dn if not d.startswith(".")]
                for n in dn + fn:
                    if (hidden or not n.startswith(".")) and fnmatch.fnmatch(n.lower(), pat.lower()):
                        res.append(os.path.join(dp, n))
                        if len(res) >= 1000:
                            return res
            return res

        def done(r):
            if isinstance(r, tuple):
                return
            ui.set_text(self.found, "\n".join(r) or "Nothing found.")
            self.say(f"{len(r)} result(s)" + (" (stopped at 1000)" if len(r) >= 1000 else "") + f" in {base}.")
        ui.bg(work, done)
