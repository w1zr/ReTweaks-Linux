from .. import ui
from ..core import system
from ..util import human_bytes

SITES = [("3D PC Builder", "https://www.buildcores.com/", "Plan a build in 3D (BuildCores website)."),
         ("Bottleneck calculator", "https://pc-builds.com/bottleneck-calculator/",
          "Check how well a CPU and GPU pair up (pc-builds.com website).")]


class Planning(ui.Page):
    title = "PC planning"
    subtitle = "Upgrade planning websites open in Firefox. Your current parts are listed so you can copy them."
    keywords = "pc builder bottleneck upgrade planning parts"

    def build(self):
        for name, url, desc in SITES:
            c = self.card(name, desc)
            c.add(ui.button("Open in Firefox", lambda u=url: ui.open_uri(u)))
        c = self.card("This PC's parts")
        self.parts = ui.label("Reading...", selectable=True)
        c.add(self.parts)
        c.add(ui.button("Copy parts list", lambda: (ui.copy_to_clipboard(self.parts.get_text()),
                                                   self.say("Copied."))))

        def work():
            cpu, g, m, b = system.cpu_info(), system.gpus(), system.memory_info(), system.board_info()
            return "\n".join([f"CPU: {cpu['model']}"] + [f"GPU: {x['name']}" for x in g] +
                             [f"RAM: {human_bytes(m['total'])}", f"Motherboard: {b['board'] or 'Unavailable'}"] +
                             [f"Disk: {d['model'] or d['name']} {human_bytes(d['size'])} {d['kind']}"
                              for d in system.disks()])
        ui.bg(work, lambda t: self.parts.set_text(t if isinstance(t, str) else t[1]))
