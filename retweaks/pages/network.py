import ipaddress

from gi.repository import GLib

from .. import ui
from ..core import nettest
from ..util import human_bytes, log_activity, root, run, settings

PRESETS = {"Cloudflare": ("1.1.1.1 1.0.0.1", "2606:4700:4700::1111 2606:4700:4700::1001"),
           "Google": ("8.8.8.8 8.8.4.4", "2001:4860:4860::8888 2001:4860:4860::8844"),
           "Quad9": ("9.9.9.9 149.112.112.112", "2620:fe::fe 2620:fe::9")}


def connections():
    rc, out, _ = run(["nmcli", "-t", "-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active"], timeout=10)
    res = []
    for line in out.splitlines() if rc == 0 else []:
        parts = line.replace("\\:", "\0").split(":")
        parts = [p.replace("\0", ":") for p in parts]
        if len(parts) >= 4 and parts[2] not in ("loopback", "bridge") and parts[3]:
            res.append({"name": parts[0], "uuid": parts[1], "type": parts[2], "device": parts[3]})
    return res


def conn_dns(c):
    rc, out, _ = run(["nmcli", "-g", "ipv4.dns,ipv4.ignore-auto-dns,ipv6.dns,ipv6.ignore-auto-dns", "connection",
                      "show", c["uuid"]], timeout=10)
    rc2, cur, _ = run(["nmcli", "-g", "IP4.DNS,IP6.DNS", "device", "show", c["device"]], timeout=10)
    lines = out.splitlines() + ["", "", "", ""]
    return {"v4": lines[0].replace(",", " "), "v4_ignore": lines[1], "v6": lines[2].replace(",", " "),
            "v6_ignore": lines[3],
            "in_use": " ".join(x for x in cur.replace("\\:", ":").replace("|", " ").split() if x)}


def set_dns(c, v4, v6):
    """v4/v6: space-separated servers, or '' for automatic (DHCP)."""
    args = ["nmcli", "connection", "modify", c["uuid"], "ipv4.dns", v4,
            "ipv4.ignore-auto-dns", "yes" if v4 else "no", "ipv6.dns", v6, "ipv6.ignore-auto-dns", "yes" if v6 else "no"]
    rc, _, err = run(args, timeout=30)
    if rc != 0:
        return False, err.strip() or "nmcli failed."
    rc, _, err = run(["nmcli", "device", "reapply", c["device"]], timeout=30)
    if rc != 0:
        run(["nmcli", "connection", "up", c["uuid"]], timeout=60)
    root_ok, _ = True, ""
    return True, f"{c['name']}: DNS set to {v4 or 'automatic (from the router)'}."


class Network(ui.Page):
    title = "Network and DNS"
    subtitle = "DNS per connection through NetworkManager, a DNS speed test, a ping test and live traffic."
    keywords = "dns cloudflare google quad9 ping latency jitter network speed test adapter"

    def build(self):
        c = self.card("DNS servers")
        self.conns = connections()
        self.conn = ui.combo([f"{x['name']} ({x['device']})" for x in self.conns] or ["No active connection"],
                             0, lambda *_: self.show_dns())
        c.add(self.conn)
        self.dns_lbl = ui.label("", "rt-sub", selectable=True)
        c.add(self.dns_lbl)
        row = ui.hbox(*[ui.button(n, lambda n=n: self.use(*PRESETS[n], label=n)) for n in PRESETS])
        row.pack_start(ui.button("Automatic (DHCP)", lambda: self.use("", "", label="Automatic")), False, False, 0)
        row.pack_start(ui.button("Restore previous", self.restore), False, False, 0)
        c.add(row)
        self.custom4 = ui.entry(placeholder="Custom IPv4, e.g. 1.1.1.1 8.8.8.8", width=30)
        self.custom6 = ui.entry(placeholder="Custom IPv6 (optional)", width=30)
        c.add(ui.hbox(self.custom4, self.custom6, ui.button("Use custom", self.custom),
                      ui.button("Flush DNS cache", lambda: self.run_root(root, "flush-dns"))))
        self.show_dns()

        t = self.card("DNS speed test", nettest.DNS_METHOD.format(n=20))
        self.dns_btn = ui.button("Run DNS speed test", self.dns_test, "rt-primary")
        t.add(self.dns_btn)
        sw, _, self.dns_store = ui.make_list(["Server", "Popular avg", "Uncached avg", "Best", "Worst", "Failed"])
        sw.set_min_content_height(130)
        t.add(sw)

        p = self.card("Ping test", nettest.PING_METHOD.format(count=20, target="1.1.1.1", interval=0.25))
        self.target = ui.combo(nettest.PING_TARGETS)
        self.ping_btn = ui.button("Run ping test", self.ping, "rt-primary")
        p.add(ui.hbox(self.target, self.ping_btn))
        self.ping_lbl = ui.label("", selectable=True)
        p.add(self.ping_lbl)

        lv = self.card("Live traffic")
        self.traffic = ui.label("", "rt-sub")
        lv.add(self.traffic)
        self.graph = ui.Graph(maximum=0)
        lv.add(self.graph)
        import psutil
        self._last = psutil.net_io_counters()
        self.timer = None

    def shown(self):
        if self.timer is None:
            self.timer = GLib.timeout_add_seconds(1, self._tick)

    def hidden(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None

    def _tick(self):
        import psutil
        n = psutil.net_io_counters()
        d, u = n.bytes_recv - self._last.bytes_recv, n.bytes_sent - self._last.bytes_sent
        self._last = n
        self.traffic.set_text(f"↓ {human_bytes(d)}/s   ↑ {human_bytes(u)}/s")
        self.graph.push(d)
        return True

    def _cur(self):
        i = self.conn.get_active()
        return self.conns[i] if 0 <= i < len(self.conns) else None

    def show_dns(self):
        c = self._cur()
        if not c:
            self.dns_lbl.set_text("No active network connection.")
            return
        d = conn_dns(c)
        mode = "set by you" if d["v4_ignore"] == "yes" else "automatic (from the router)"
        self.dns_lbl.set_text(f"In use now: {d['in_use'] or 'Unavailable'}\nConnection setting: {d['v4'] or '-'} "
                              f"({mode})")

    def use(self, v4, v6, label=""):
        c = self._cur()
        if not c:
            return
        d = conn_dns(c)
        prev = settings().get("dns_previous") or {}
        prev[c["uuid"]] = {"v4": d["v4"] if d["v4_ignore"] == "yes" else "",
                           "v6": d["v6"] if d["v6_ignore"] == "yes" else ""}
        settings().set("dns_previous", prev)

        def done(res):
            ok, msg = res if res[0] != "error" else (False, res[1])
            log_activity(msg, ok)
            self.say(msg, ok)
            self.show_dns()
        ui.bg(set_dns, done, c, v4, v6)

    def restore(self):
        c = self._cur()
        p = (settings().get("dns_previous") or {}).get(c["uuid"]) if c else None
        if not p:
            self.say("There's no earlier DNS setting saved for this connection.", False)
            return
        self.use(p["v4"], p["v6"])

    def custom(self):
        try:
            v4 = [str(ipaddress.IPv4Address(x)) for x in self.custom4.get_text().split()]
            v6 = [str(ipaddress.IPv6Address(x)) for x in self.custom6.get_text().split()]
        except ValueError as e:
            self.say(f"Not a valid address: {e}", False)
            return
        if not v4:
            self.say("Type at least one IPv4 address.", False)
            return
        self.use(" ".join(v4), " ".join(v6))

    def dns_test(self):
        self.dns_btn.set_sensitive(False)
        servers = list(nettest.PRESET_SERVERS)
        c = self._cur()
        if c:
            cur = conn_dns(c)["in_use"].split()
            if cur and cur[0] not in [s[1] for s in servers]:
                try:
                    ipaddress.IPv4Address(cur[0])
                    servers.insert(0, ("Current", cur[0]))
                except ValueError:
                    pass

        def prog(done, total):
            GLib.idle_add(self.say, f"Testing... {done}/{total}")

        def fin(res):
            self.dns_btn.set_sensitive(True)
            if isinstance(res, tuple):
                self.say(res[1], False)
                return
            self.dns_store.clear()
            f = lambda v: f"{v:.1f} ms" if v is not None else "-"
            for r in res:
                both = [r["popular"], r["uncached"]]
                self.dns_store.append([f"{r['label']} ({r['ip']})", f(r["popular"]["avg"]), f(r["uncached"]["avg"]),
                                       f(min((b["best"] for b in both if b["best"] is not None), default=None)),
                                       f(max((b["worst"] for b in both if b["worst"] is not None), default=None)),
                                       str(sum(b["failed"] for b in both))])
            self.say("DNS speed test finished.")
        ui.bg(nettest.dns_speed_test, fin, servers, 2, prog)

    def ping(self):
        self.ping_btn.set_sensitive(False)
        tgt = self.target.get_active_text()

        def fin(r):
            self.ping_btn.set_sensitive(True)
            if isinstance(r, tuple) or "error" in r:
                self.ping_lbl.set_text(r[1] if isinstance(r, tuple) else r["error"])
                return
            f = lambda v: f"{v:.1f} ms" if v is not None else "-"
            self.ping_lbl.set_text(f"{tgt}: average {f(r['avg'])} · best {f(r['best'])} · worst {f(r['worst'])} · "
                                   f"jitter {f(r['jitter'])} · loss {r['loss_pct']:.0f} %")
            log_activity(f"Ping {tgt}: {f(r['avg'])}")
        self.ping_lbl.set_text("Pinging...")
        ui.bg(nettest.ping_test, fin, tgt)
