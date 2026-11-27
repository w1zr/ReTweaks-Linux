import re

from .. import ui
from ..core import distro
from ..util import have, log_activity, root, run

VENDORS = {"NVIDIA": "https://www.nvidia.com/en-us/drivers/unix/", "AMD": "https://www.amd.com/en/support/linux-drivers",
           "Intel": "https://www.intel.com/content/www/us/en/support/articles/000005520/graphics.html"}


def devices():
    """lspci -k: every PCI device with the kernel driver in use."""
    res, cur = [], None
    rc, txt, _ = run(["lspci", "-k"], timeout=15)
    for line in txt.splitlines():
        if line and not line[0].isspace():
            m = re.match(r"\S+ ([^:]+): (.+)", line)
            if m:
                cur = {"kind": m.group(1), "name": m.group(2), "driver": None, "modules": None}
                res.append(cur)
        elif cur and "Kernel driver in use:" in line:
            cur["driver"] = line.split(":", 1)[1].strip()
        elif cur and "Kernel modules:" in line:
            cur["modules"] = line.split(":", 1)[1].strip()
    return res


class Drivers(ui.Page):
    title = "Drivers"
    subtitle = ("On Linux most drivers come with the kernel. This page shows which driver each device uses and "
                "shows what your GPU needs: on Ubuntu the drivers ubuntu-drivers recommends, on Arch the ArchWiki advice.")
    keywords = "driver nvidia amd intel gpu wifi firmware kernel ubuntu-drivers"

    def build(self):
        self.body.pack_start(ui.hbox(ui.button("Scan devices", self.scan),
                                     ui.button("Find recommended drivers", self.recommend, "rt-primary")),
                             False, False, 0)
        sw, _, self.store = ui.make_list(["Device", "Type", "Driver in use"])
        sw.set_min_content_height(300)
        self.card("Devices").add(sw)
        r = self.card("Recommended drivers")
        self.rec = ui.label("Press 'Find recommended drivers'.", "rt-sub", selectable=True)
        r.add(self.rec)
        self.install_btn = ui.button("Install recommended drivers", self.install)
        self.install_btn.set_sensitive(False)
        r.add(self.install_btn)
        v = self.card("Vendor driver pages")
        v.add(ui.hbox(*[ui.button(n, lambda u=u: ui.open_uri(u)) for n, u in VENDORS.items()]))
        self.scan()

    def scan(self):
        def done(devs):
            if isinstance(devs, tuple):
                self.say(devs[1], False)
                return
            self.store.clear()
            missing = 0
            for d in devs:
                self.store.append([d["name"], d["kind"], d["driver"] or "None"])
                missing += d["driver"] is None
            self.say(f"{len(devs)} devices; {missing} without a driver in use (often normal for bridges/unused parts).")
        ui.bg(devices, done)

    def recommend(self):
        if distro.family() == "arch":
            ui.bg(arch_advice, lambda r: self.rec.set_text(r if isinstance(r, str) else r[1]))
            self.install_btn.set_sensitive(False)
            return

        def work():
            if not have("ubuntu-drivers"):
                ok, msg = root("pkg-install", "ubuntu-drivers-common")
                if not ok:
                    return ("error", "ubuntu-drivers isn't installed and couldn't be installed: " + msg)
            rc, out, err = run(["ubuntu-drivers", "list"], timeout=120)
            return out.strip() if rc == 0 else ("error", err.strip() or "ubuntu-drivers failed.")

        def done(r):
            if isinstance(r, tuple):
                self.rec.set_text(r[1])
                return
            self.rec.set_text(("Ubuntu offers these drivers for this PC:\n" + r) if r else
                              "No extra drivers are needed: everything uses the drivers built into the kernel.")
            self.install_btn.set_sensitive(bool(r))
        self.rec.set_text("Checking...")
        ui.bg(work, done)

    def install(self):
        if ui.confirm(self.app, "Install recommended drivers?", "Runs 'ubuntu-drivers install' (packages from the "
                      "Ubuntu archive). Restart afterwards."):
            log_activity("Installing recommended drivers")
            self.run_root(root, "drivers-install", busy="Installing drivers...")


def arch_advice():
    """Arch has no driver installer; give the official ArchWiki advice for the GPUs that are present."""
    devs = devices()
    gpus = [d for d in devs if re.search(r"VGA|3D|Display", d["kind"])]
    lines = []
    for g in gpus:
        n, drv = g["name"], g["driver"] or "none"
        if "NVIDIA" in n.upper():
            lines.append(f"{n}: driver in use '{drv}'. For gaming install the NVIDIA driver from Arch's repositories: "
                         "'nvidia-open' for RTX 20 series and newer (with linux-headers if you use another kernel). "
                         "See wiki.archlinux.org/title/NVIDIA before installing; it needs a restart.")
        elif re.search(r"AMD|ATI|Radeon", n, re.I):
            lines.append(f"{n}: driver in use '{drv}'. AMD cards are fully supported by the kernel (amdgpu) and Mesa: "
                         "nothing extra is needed. For Vulkan games make sure 'vulkan-radeon' is installed.")
        elif "Intel" in n:
            lines.append(f"{n}: driver in use '{drv}'. Intel graphics work with the kernel and Mesa; for Vulkan games "
                         "install 'vulkan-intel'.")
        else:
            lines.append(f"{n}: driver in use '{drv}'.")
    lines.append("ReTweaks doesn't install GPU drivers on Arch automatically: a wrong driver can stop the desktop "
                 "from starting.")
    return (chr(10) * 2).join(lines)
