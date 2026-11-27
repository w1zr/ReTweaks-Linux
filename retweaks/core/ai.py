"""Local AI assistant through Ollama (https://ollama.com).

Everything stays on this PC: ReTweaks only talks to Ollama on 127.0.0.1, and Ollama runs the model locally.
The only internet traffic is the one-time model download from Ollama's library when the user asks for it.
The assistant gives advice only; it can't change any setting.
"""

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request

HOST = "http://127.0.0.1:11434"

# Small models that run on ordinary PCs. Sizes are Ollama's listed download sizes (checked when pulling).
MODELS = [
    ("llama3.2:3b", "Llama 3.2 3B", "about 2.0 GB · good answers, needs ~4 GB free RAM"),
    ("qwen2.5:3b", "Qwen 2.5 3B", "about 1.9 GB · good answers, needs ~4 GB free RAM"),
    ("gemma2:2b", "Gemma 2 2B", "about 1.6 GB · lighter"),
    ("llama3.2:1b", "Llama 3.2 1B", "about 1.3 GB · fastest, for low-end PCs"),
    ("qwen2.5:0.5b", "Qwen 2.5 0.5B", "about 0.4 GB · very fast, basic answers"),
    ("qwen2.5:7b", "Qwen 2.5 7B", "about 4.7 GB · best answers, needs ~8 GB free RAM"),
]
DEFAULT_MODEL = "llama3.2:3b"

SYSTEM_PROMPT = (
    "You are the ReTweaks assistant inside ReTweaks for Linux, a PC optimizer. Help the user understand and improve "
    "their PC: performance, gaming, temperatures, storage, drivers and Linux settings. Base your answers on the PC "
    "facts provided. Be specific and practical, use short steps. You can't change anything yourself; when a ReTweaks "
    "page can do it, name the page (Tweaks and presets, Health and recovery, Storage and cleanup, Drivers, Network and "
    "DNS, Display, Games, Benchmark and FPS). Never invent FPS gains or numbers you weren't given. If you aren't sure, "
    "say so. Don't recommend downloading unknown scripts or binaries.")

PROMPTS = {
    "Tuning help": "Look at my PC and tell me the 5 most useful things I can do to make it faster, in order.",
    "Low FPS help": "My games have low or stuttering FPS. Based on my PC, what are the likely causes and what should "
                    "I check or change first?",
    "Explain my PC": "Explain my PC's hardware in plain words: what's good, what's weak, and what to upgrade first.",
    "Free up space": "How can I free up disk space safely on this PC?",
}

_server = None


def installed():
    return shutil.which("ollama") is not None


def _req(path, data=None, timeout=5):
    req = urllib.request.Request(HOST + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if data is not None else "GET")
    return urllib.request.urlopen(req, timeout=timeout)


def running():
    try:
        with _req("/api/version", timeout=1.5) as r:
            return json.loads(r.read()).get("version")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def start_server():
    """Starts `ollama serve` as this user while ReTweaks needs it (no system service). Returns (ok, message)."""
    global _server
    if running():
        return True, "Ollama is running."
    if not installed():
        return False, "Ollama isn't installed."
    try:
        _server = subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env=dict(os.environ, OLLAMA_HOST="127.0.0.1:11434"), start_new_session=True)
    except OSError as e:
        return False, f"Couldn't start Ollama: {e.strerror}"
    for _ in range(40):
        time.sleep(0.25)
        if running():
            return True, "Ollama started (it stops when you close ReTweaks)."
    return False, "Ollama didn't start."


def stop_server():
    global _server
    if _server and _server.poll() is None:
        _server.terminate()
    _server = None


def models():
    """Installed models: [{name, size}]."""
    try:
        with _req("/api/tags", timeout=5) as r:
            return [{"name": m["name"], "size": m.get("size")} for m in json.loads(r.read()).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError):
        return []


def pull(model, progress=None, cancel=None):
    """Downloads a model from Ollama's library. progress(text, fraction or None)."""
    with _req("/api/pull", {"model": model, "name": model, "stream": True}, timeout=60) as r:
        for line in r:
            if cancel is not None and cancel.is_set():
                return False, "Download stopped."
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("error"):
                return False, ev["error"]
            total, done = ev.get("total"), ev.get("completed")
            if progress:
                frac = done / total if total and done else None
                txt = ev.get("status", "")
                if total:
                    txt += f" {done / 1e9 if done else 0:.2f} / {total / 1e9:.2f} GB"
                progress(txt, frac)
            if ev.get("status") == "success":
                return True, f"{model} is ready."
    return True, f"{model} is ready."


def delete(model):
    req = urllib.request.Request(HOST + "/api/delete", data=json.dumps({"model": model, "name": model}).encode(),
                                 headers={"Content-Type": "application/json"}, method="DELETE")
    with urllib.request.urlopen(req, timeout=30):
        pass
    return True, f"Deleted {model}."


def chat(model, messages, on_token, cancel=None):
    """Streams a reply. messages: [{role, content}] (system prompt added here). Returns (ok, full_text or error)."""
    body = {"model": model, "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + messages, "stream": True,
            "options": {"temperature": 0.4}}
    out = []
    try:
        with _req("/api/chat", body, timeout=600) as r:
            for line in r:
                if cancel is not None and cancel.is_set():
                    return True, "".join(out) + " [stopped]"
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("error"):
                    return False, ev["error"]
                tok = ev.get("message", {}).get("content", "")
                if tok:
                    out.append(tok)
                    on_token(tok)
                if ev.get("done"):
                    break
    except urllib.error.HTTPError as e:
        return False, f"Ollama answered {e.code}: {e.read().decode(errors='replace')[:200]}"
    except (urllib.error.URLError, OSError) as e:
        return False, f"Couldn't reach Ollama: {e}"
    return True, "".join(out)


def context():
    """The PC facts sent to the local model with the user's question (shown with 'View context')."""
    from . import system, tweaks
    from ..util import human_bytes
    r = system.full_report()
    live = system.Live()
    time.sleep(0.5)
    s = live.sample()
    ctx = {
        "os": r["os"]["name"], "kernel": r["os"]["kernel"], "desktop": f"{r['os']['desktop']} ({r['os']['session']})",
        "cpu": r["cpu"]["model"], "cores_threads": f"{r['cpu']['cores']}/{r['cpu']['threads']}",
        "cpu_governor": r["cpu"]["governor"] or "not available",
        "ram": human_bytes(r["memory"]["total"]), "ram_in_use_pct": round(100 * s["ram_used"] / s["ram_total"]),
        "swap": human_bytes(r["memory"]["swap_total"]),
        "gpus": [f"{g['name']} (driver {g['driver'] or '?'}, renderer {g['renderer'] or '?'})" for g in r["gpus"]],
        "disks": [f"{d['model'] or d['name']} {human_bytes(d['size'])} {d['kind']}" for d in r["disks"]],
        "root_disk_used_pct": round(100 * s["root_used"] / s["root_total"]),
        "monitors": [f"{m['width']}x{m['height']} @ {m['refresh']} Hz" for m in r["monitors"]],
        "cpu_load_pct": s["cpu"], "cpu_temp_c": s["cpu_temp"],
        "laptop_battery": bool(r["battery"]),
        "retweaks_tweaks_applied": [tweaks.BY_ID[i]["name"] for i in tweaks.changed_ids() if i in tweaks.BY_ID],
    }
    return ctx


def context_text(ctx):
    return "Facts about this PC (from ReTweaks):\n" + json.dumps(ctx, indent=1)
