"""Hardware detection and live readings from /proc, /sys and standard tools. Missing data is None, never guessed."""

import glob
import os
import platform
import re
import socket
import time
from pathlib import Path

import psutil

from ..util import read, run, have


# ---------------------------------------------------------------- static hardware
def os_info():
    rel = {}
    for line in (read("/etc/os-release", "") or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            rel[k] = v.strip('"')
    return {
        "name": rel.get("PRETTY_NAME") or "Linux",
        "kernel": platform.release(),
        "hostname": socket.gethostname(),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP", "Unavailable"),
        "session": os.environ.get("XDG_SESSION_TYPE", "Unavailable"),
        "uptime_s": time.time() - psutil.boot_time(),
    }


def cpu_info():
    model = None
    for line in (read("/proc/cpuinfo", "") or "").splitlines():
        if line.startswith("model name"):
            model = line.split(":", 1)[1].strip()
            break
    freq = psutil.cpu_freq()
    gov = read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    return {
        "model": model or platform.processor() or None,
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(logical=True),
        "max_mhz": round(freq.max) if freq and freq.max else None,
        "governor": gov,
        "arch": platform.machine(),
    }


def board_info():
    d = "/sys/class/dmi/id/"
    return {
        "vendor": read(d + "sys_vendor"),
        "product": read(d + "product_name"),
        "board": " ".join(x for x in (read(d + "board_vendor"), read(d + "board_name")) if x) or None,
        "bios": " ".join(x for x in (read(d + "bios_vendor"), read(d + "bios_version"), read(d + "bios_date")) if x)
        or None,
        "firmware": "UEFI" if os.path.isdir("/sys/firmware/efi") else "BIOS (legacy)",
    }


def memory_info():
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    zram = []
    for dev in glob.glob("/sys/block/zram*"):
        size = read(dev + "/disksize")
        if size and size != "0":
            zram.append({"name": os.path.basename(dev), "size": int(size),
                         "algorithm": re.sub(r".*\[(\w+)\].*", r"\1", read(dev + "/comp_algorithm", ""))})
    return {"total": vm.total, "swap_total": sw.total, "zram": zram}


def gpus():
    """GPU list from lspci, with the renderer and video memory from glxinfo when it's available."""
    out = []
    rc, txt, _ = run(["lspci", "-mm"], timeout=10)
    if rc == 0:
        for line in txt.splitlines():
            parts = re.findall(r'"([^"]*)"', line)
            if len(parts) >= 3 and re.search(r"VGA|3D|Display", parts[0]):
                out.append({"name": f"{parts[1]} {parts[2]}".strip(), "renderer": None, "vram": None,
                            "driver": None})
    for i, card in enumerate(sorted(glob.glob("/sys/class/drm/card[0-9]"))):
        drv = os.path.realpath(card + "/device/driver")
        vram = read(card + "/device/mem_info_vram_total")      # amdgpu only
        if i < len(out):
            out[i]["driver"] = os.path.basename(drv) if os.path.exists(drv) else None
            if vram:
                out[i]["vram"] = int(vram)
    if have("glxinfo"):
        rc, txt, _ = run(["glxinfo", "-B"], timeout=10)
        if rc == 0 and out:
            m = re.search(r"OpenGL renderer string:\s*(.+)", txt)
            v = re.search(r"Video memory:\s*(\d+)MB", txt)
            out[0]["renderer"] = m.group(1).strip() if m else None
            if v and not out[0]["vram"]:
                out[0]["vram"] = int(v.group(1)) * 1024 * 1024
    return out


def disks():
    out = []
    rc, txt, _ = run(["lsblk", "-J", "-b", "-d", "-o", "NAME,MODEL,SIZE,ROTA,TRAN,TYPE"], timeout=10)
    if rc == 0:
        import json
        for d in json.loads(txt).get("blockdevices", []):
            if d.get("type") != "disk" or d["name"].startswith(("zram", "loop", "sr")):
                continue
            kind = "HDD" if d.get("rota") in (True, "1", 1) else "SSD"
            if d["name"].startswith("nvme"):
                kind = "NVMe SSD"
            out.append({"name": d["name"], "model": (d.get("model") or "").strip() or None,
                        "size": int(d["size"]) if d.get("size") else None, "kind": kind,
                        "bus": d.get("tran")})
    return out


def monitors():
    out = []
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and have("hyprctl"):
        import json
        rc, txt, _ = run(["hyprctl", "-j", "monitors"], timeout=10)
        if rc == 0:
            for m in json.loads(txt):
                out.append({"output": m["name"], "primary": m.get("focused", False), "width": m["width"],
                            "height": m["height"], "refresh": round(m.get("refreshRate", 0), 2)})
            return out
    if not have("xrandr") or not os.environ.get("DISPLAY"):
        return out
    rc, txt, _ = run(["xrandr", "--query"], timeout=10)
    if rc != 0:
        return out
    cur = None
    for line in txt.splitlines():
        m = re.match(r"(\S+) connected( primary)? (?:(\d+)x(\d+)\+\d+\+\d+)?", line)
        if m:
            cur = {"output": m.group(1), "primary": bool(m.group(2)),
                   "width": int(m.group(3)) if m.group(3) else None,
                   "height": int(m.group(4)) if m.group(4) else None, "refresh": None}
            out.append(cur)
            continue
        if cur and line.startswith("   ") and "*" in line:
            r = re.search(r"([\d.]+)\*", line)
            if r:
                cur["refresh"] = float(r.group(1))
        elif not line.startswith(" "):
            cur = None
    return out


def audio_devices():
    cards = []
    for line in (read("/proc/asound/cards", "") or "").splitlines():
        m = re.match(r"\s*\d+\s+\[\S+\s*\]:\s*(.+)", line)
        if m:
            cards.append(m.group(1).strip())
    return cards


def network_adapters():
    out = []
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()
    for name, st in stats.items():
        if name == "lo":
            continue
        ip = next((a.address for a in addrs.get(name, []) if a.family == socket.AF_INET), None)
        kind = "Wi-Fi" if os.path.isdir(f"/sys/class/net/{name}/wireless") else "Wired"
        out.append({"name": name, "up": st.isup, "speed": st.speed or None, "ip": ip, "kind": kind})
    return out


def battery():
    b = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if not b:
        return None
    return {"percent": b.percent, "plugged": b.power_plugged}


def full_report():
    """Every static section in one dict (Hardware page and the report export)."""
    return {"os": os_info(), "cpu": cpu_info(), "board": board_info(), "memory": memory_info(), "gpus": gpus(),
            "disks": disks(), "monitors": monitors(), "audio": audio_devices(), "network": network_adapters(),
            "battery": battery()}


def report_text(r):
    from ..util import human_bytes
    L = [f"ReTweaks hardware report - {time.strftime('%Y-%m-%d %H:%M')}", ""]
    o = r["os"]
    L += [f"OS: {o['name']}", f"Kernel: {o['kernel']}", f"Desktop: {o['desktop']} ({o['session']})", ""]
    c = r["cpu"]
    L += [f"CPU: {c['model']}", f"Cores/threads: {c['cores']}/{c['threads']}", f"Max clock: {c['max_mhz']} MHz",
          f"Governor: {c['governor']}", ""]
    b = r["board"]
    L += [f"System: {b['vendor']} {b['product']}", f"Board: {b['board']}", f"BIOS: {b['bios']}",
          f"Firmware: {b['firmware']}", ""]
    m = r["memory"]
    L += [f"RAM: {human_bytes(m['total'])}", f"Swap: {human_bytes(m['swap_total'])}"]
    for z in m["zram"]:
        L.append(f"zram: {z['name']} {human_bytes(z['size'])} ({z['algorithm']})")
    L.append("")
    for g in r["gpus"]:
        L.append(f"GPU: {g['name']} | renderer {g['renderer'] or 'Unavailable'} | VRAM "
                 f"{human_bytes(g['vram']) if g['vram'] else 'Unavailable'} | driver {g['driver'] or 'Unavailable'}")
    for d in r["disks"]:
        L.append(f"Disk: {d['name']} {d['model'] or ''} {human_bytes(d['size'])} {d['kind']}")
    for mo in r["monitors"]:
        L.append(f"Monitor: {mo['output']} {mo['width']}x{mo['height']} @ {mo['refresh']} Hz")
    for a in r["audio"]:
        L.append(f"Audio: {a}")
    for n in r["network"]:
        L.append(f"Network: {n['name']} ({n['kind']}) {'up' if n['up'] else 'down'} {n['ip'] or ''}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- live readings
class Live:
    """Live CPU/RAM/disk/network/GPU readings. Call sample() about once a second."""

    def __init__(self):
        self._net = psutil.net_io_counters()
        self._disk = psutil.disk_io_counters()
        self._t = time.monotonic()
        psutil.cpu_percent()
        psutil.cpu_percent(percpu=True)

    def sample(self):
        now = time.monotonic()
        dt = max(now - self._t, 1e-3)
        self._t = now
        net = psutil.net_io_counters()
        disk = psutil.disk_io_counters()
        s = {
            "cpu": psutil.cpu_percent(),
            "per_cpu": psutil.cpu_percent(percpu=True),
            "cpu_mhz": round(psutil.cpu_freq().current) if psutil.cpu_freq() else None,
            "ram_used": psutil.virtual_memory().total - psutil.virtual_memory().available,
            "ram_total": psutil.virtual_memory().total,
            "swap_used": psutil.swap_memory().used,
            "net_down": (net.bytes_recv - self._net.bytes_recv) / dt,
            "net_up": (net.bytes_sent - self._net.bytes_sent) / dt,
            "disk_read": (disk.read_bytes - self._disk.read_bytes) / dt if disk and self._disk else None,
            "disk_write": (disk.write_bytes - self._disk.write_bytes) / dt if disk and self._disk else None,
            "gpu": gpu_live(),
            "cpu_temp": cpu_temp(),
            "load": os.getloadavg(),
        }
        self._net, self._disk = net, disk
        root = psutil.disk_usage("/")
        s["root_used"], s["root_total"] = root.used, root.total
        return s


def gpu_live():
    """GPU load/VRAM where the kernel driver reports it (amdgpu: gpu_busy_percent; NVIDIA: nvidia-smi).
    Intel and virtual GPUs don't expose load here, so the result is None."""
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]/device")):
        busy = read(card + "/gpu_busy_percent")
        if busy is not None and busy.isdigit():
            used = read(card + "/mem_info_vram_used")
            total = read(card + "/mem_info_vram_total")
            return {"load": int(busy), "vram_used": int(used) if used else None,
                    "vram_total": int(total) if total else None, "source": "amdgpu"}
    if have("nvidia-smi"):
        rc, out, _ = run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                          "--format=csv,noheader,nounits"], timeout=5)
        if rc == 0 and out.strip():
            p = [x.strip() for x in out.splitlines()[0].split(",")]
            try:
                return {"load": int(p[0]), "vram_used": int(p[1]) * 1048576, "vram_total": int(p[2]) * 1048576,
                        "temp": int(p[3]), "source": "nvidia-smi"}
            except (ValueError, IndexError):
                pass
    return None


# ---------------------------------------------------------------- temperatures and fans
def hwmon():
    """Every temperature and fan the kernel's hwmon drivers report: [{chip, label, kind, value, ...}]."""
    out = []
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        chip = read(h + "/name") or os.path.basename(h)
        for f in sorted(glob.glob(h + "/temp*_input")):
            v = read(f)
            if not v or not v.lstrip("-").isdigit():
                continue
            base = f[:-6]
            crit = read(base + "_crit")
            out.append({"chip": chip, "label": read(base + "_label") or os.path.basename(base), "kind": "temp",
                        "value": int(v) / 1000, "crit": int(crit) / 1000 if crit and crit.isdigit() else None})
        for f in sorted(glob.glob(h + "/fan*_input")):
            v = read(f)
            if v is None or not v.isdigit():
                continue
            base = f[:-6]
            n = re.search(r"fan(\d+)", base).group(1)
            pwm = h + f"/pwm{n}"
            out.append({"chip": chip, "label": read(base + "_label") or f"Fan {n}", "kind": "fan",
                        "value": int(v), "pwm_path": pwm if os.path.exists(pwm) else None,
                        "pwm": int(read(pwm)) if os.path.exists(pwm) and (read(pwm) or "").isdigit() else None,
                        "hwmon": h})
    for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        v = read(z + "/temp")
        if v and v.lstrip("-").isdigit() and int(v) > 0:
            out.append({"chip": "thermal", "label": read(z + "/type") or os.path.basename(z), "kind": "temp",
                        "value": int(v) / 1000, "crit": None})
    return out


def cpu_temp():
    best = None
    for s in hwmon():
        if s["kind"] != "temp":
            continue
        if s["chip"] in ("coretemp", "k10temp", "zenpower", "cpu_thermal") or s["label"].startswith(
                ("Package", "Tctl", "Tdie", "x86_pkg_temp")):
            if s["label"].startswith(("Package", "Tctl", "Tdie", "x86_pkg_temp")):
                return s["value"]
            best = s["value"] if best is None else max(best, s["value"])
    return best
