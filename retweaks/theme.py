"""Theme tokens (same names and colors as RETWEAKS on Windows) turned into GTK CSS."""

import base64
import json
import re

from gi.repository import Gdk, Gtk

FULL_THEMES = {
    "Super Black": {"bg": "#000000", "sidebar": "#000000", "card": "#0a0a0a", "card_hover": "#141414",
                    "input": "#101010", "border": "#1f1f1f", "text": "#f2f2f2", "subtext": "#a3a3a3",
                    "muted": "#6b6b6b", "good": "#3fb950", "warn": "#d29922", "bad": "#f85149",
                    "accent": "#a3a3a3"},
    "Galaxy": {"bg": "#0c0a1d", "sidebar": "#100d24", "card": "#171334", "card_hover": "#1e1940",
               "input": "#1d1840", "border": "#2b2452", "text": "#eeebff", "subtext": "#aaa4d8",
               "muted": "#726c9f", "good": "#4ade80", "warn": "#fbbf24", "bad": "#f87171",
               "accent": "#8b5cf6"},
    "Ocean": {"bg": "#0a1220", "sidebar": "#0d1628", "card": "#111d33", "card_hover": "#16243d",
              "input": "#15233d", "border": "#1f3050", "text": "#e6f0ff", "subtext": "#9db2cf",
              "muted": "#647a99", "good": "#34d399", "warn": "#fbbf24", "bad": "#f87171",
              "accent": "#22d3ee"},
    "Ember": {"bg": "#120e0c", "sidebar": "#17120f", "card": "#1e1814", "card_hover": "#261f1a",
              "input": "#251d18", "border": "#352820", "text": "#f5ece6", "subtext": "#c2ad9f",
              "muted": "#857266", "good": "#4ade80", "warn": "#facc15", "bad": "#f87171",
              "accent": "#f97316"},
    "Forest": {"bg": "#0b120f", "sidebar": "#0e1713", "card": "#131e19", "card_hover": "#18261f",
               "input": "#17251f", "border": "#22342b", "text": "#e7f3ec", "subtext": "#a1b9ad",
               "muted": "#677d72", "good": "#4ade80", "warn": "#fbbf24", "bad": "#f87171",
               "accent": "#10b981"},
    "Light": {"bg": "#f4f5f7", "sidebar": "#eceef1", "card": "#ffffff", "card_hover": "#f0f2f5",
              "input": "#e9ecf0", "border": "#d6dae0", "text": "#16181c", "subtext": "#4b5260",
              "muted": "#7a8190", "good": "#15803d", "warn": "#a16207", "bad": "#b91c1c",
              "accent": "#4b5563", "light": True},
}
BASE = {"bg": "#0f1115", "sidebar": "#13161b", "card": "#171a20", "card_hover": "#1c2027", "input": "#1b1f26",
        "border": "#262b33", "text": "#e8eaed", "subtext": "#9aa0a6", "muted": "#6b717a", "good": "#3fb950",
        "warn": "#d29922", "bad": "#f85149"}
ACCENTS = {"Midnight": "#8b95a5", "Pink": "#e91e63", "Blue": "#3b82f6", "Purple": "#a855f7", "Red": "#ef4444",
           "Green": "#22c55e", "Cyan": "#06b6d4"}
THEMES = {name: {**BASE, "accent": a} for name, a in ACCENTS.items()}


def _six(bg, side, card, hover, line, accent):
    return {**BASE, "bg": bg, "sidebar": side, "card": card, "card_hover": hover, "input": hover, "border": line,
            "accent": accent}


# Windows ReTweaks' other full themes (appearance.THEMES: bg, sidebar, panel, panel2, line, accent)
THEMES.update({"Graphite": _six("#09090b", "#101012", "#151518", "#222226", "#303035", "#eeeef0"),
               "Silver": _six("#1b1d20", "#212428", "#292d32", "#343a40", "#474f57", "#c1cbd3"),
               "Blackout": _six("#000000", "#030303", "#070707", "#101010", "#202020", "#f5f5f5")})
THEMES.update(FULL_THEMES)

EDITABLE = [("bg", "Background"), ("sidebar", "Sidebar"), ("card", "Cards"), ("border", "Borders"),
            ("text", "Text"), ("subtext", "Secondary text"), ("accent", "Accent"),
            ("good", "Good"), ("warn", "Warning"), ("bad", "Error")]
SHARE_PREFIX = "RET1-"
OLD_PREFIXES = ("RYT1-",)
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

_provider = None
current = dict(FULL_THEMES["Super Black"])


def _mix(a, b, t):
    a, b = a.lstrip("#"), b.lstrip("#")
    ca = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
    cb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


def palette(name, custom=None, accent=""):
    custom = custom or {}
    if name in custom:
        p = complete(custom[name])
    else:
        p = dict(THEMES.get(name) or THEMES["Super Black"])
    if accent and HEX.match(accent):
        p["accent"] = accent.lower()
    return p


def complete(colors):
    """Fills the derived colors of a theme-maker theme from its 10 editable ones."""
    p = {k: colors[k] for k, _ in EDITABLE}
    light = int(p["bg"][1:3], 16) + int(p["bg"][3:5], 16) + int(p["bg"][5:7], 16) > 382
    p["card_hover"] = _mix(p["card"], p["text"], 0.05)
    p["input"] = _mix(p["card"], p["text"], 0.04)
    p["muted"] = _mix(p["subtext"], p["bg"], 0.35)
    p["light"] = light
    return p


def share_code(name, colors):
    raw = json.dumps({"name": name, "colors": {k: colors[k] for k, _ in EDITABLE}}).encode()
    return SHARE_PREFIX + base64.urlsafe_b64encode(raw).decode()


def from_code(code):
    code = code.strip()
    for pre in (SHARE_PREFIX,) + OLD_PREFIXES:
        if code.startswith(pre):
            body = code[len(pre):]
            break
    else:
        raise ValueError("A theme code starts with RET1-.")
    try:
        data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        name = " ".join(str(data["name"]).split())[:30]
        colors = {k: str(data["colors"][k]).lower() for k, _ in EDITABLE}
    except Exception:
        raise ValueError("That theme code couldn't be read.")
    if not name or not all(HEX.match(v) for v in colors.values()):
        raise ValueError("That theme code has invalid colors.")
    return name, colors


def css(p):
    light = p.get("light")
    on_accent = "#ffffff" if light else _mix(p["bg"], "#000000", 0.2)
    glow = _mix(p["accent"], p["card"], 0.82)
    side_sel = _mix(p["accent"], p["sidebar"], 0.86)
    hover_border = _mix(p["border"], p["accent"], 0.35)
    return f"""
    * {{ font-family: "Inter", "Noto Sans", "Cantarell", "DejaVu Sans", sans-serif; }}
    window, .rt-bg {{ background-color: {p['bg']}; color: {p['text']}; }}
    .rt-sidebar {{ background-color: {p['sidebar']}; border-right: 1px solid {p['border']}; }}
    .rt-sidebar list {{ background-color: transparent; }}
    .rt-sidebar row {{ border-radius: 10px; margin: 1px 10px; padding: 7px 10px; color: {p['subtext']};
        transition: background-color 120ms ease, color 120ms ease; }}
    .rt-sidebar row:hover {{ background-color: {p['card_hover']}; color: {p['text']}; }}
    .rt-sidebar row:selected {{ background-color: {side_sel}; color: {p['text']};
        box-shadow: inset 3px 0 0 {p['accent']}; }}
    .rt-sidebar row:selected label {{ font-weight: 600; }}
    .rt-group {{ color: {p['muted']}; font-size: 8pt; font-weight: 700; margin: 14px 22px 4px 22px; }}
    .rt-brand {{ font-size: 16pt; font-weight: 800; color: {p['text']}; }}
    .rt-brand-sub {{ font-size: 8pt; color: {p['muted']}; font-weight: 700; }}
    .rt-title {{ font-size: 21pt; font-weight: 800; color: {p['text']}; }}
    .rt-sub {{ color: {p['subtext']}; }}
    .rt-muted {{ color: {p['muted']}; font-size: 9pt; }}
    .rt-card {{ background-color: {p['card']}; border: 1px solid {p['border']}; border-radius: 16px; padding: 16px 18px;
        transition: border-color 150ms ease; }}
    .rt-card:hover {{ border-color: {hover_border}; }}
    .rt-card-title {{ font-weight: 700; font-size: 11pt; color: {p['text']}; }}
    .rt-hero {{ border-radius: 18px; border: 1px solid {p['border']};
        background-image: linear-gradient(120deg, {glow}, {p['card']} 55%, {p['card']}); padding: 18px 22px; }}
    .rt-hero-title {{ font-size: 18pt; font-weight: 800; color: {p['text']}; }}
    .rt-big {{ font-size: 22pt; font-weight: 800; color: {p['text']}; }}
    .rt-mid {{ font-size: 13pt; font-weight: 700; color: {p['text']}; }}
    .rt-pill {{ background-color: {p['input']}; border-radius: 999px; padding: 2px 10px; font-size: 9pt; color: {p['subtext']}; }}
    .rt-good {{ color: {p['good']}; }} .rt-warn {{ color: {p['warn']}; }} .rt-bad {{ color: {p['bad']}; }}
    .rt-accent {{ color: {p['accent']}; }}
    button {{ background-image: none; background-color: {p['input']}; color: {p['text']};
        border: 1px solid {p['border']}; border-radius: 10px; padding: 6px 14px; box-shadow: none; text-shadow: none;
        transition: background-color 120ms ease, border-color 120ms ease; }}
    button:hover {{ background-color: {p['card_hover']}; border-color: {_mix(p['border'], p['accent'], 0.6)}; }}
    button:active {{ background-color: {p['border']}; }}
    button:disabled {{ color: {p['muted']}; opacity: 0.6; }}
    button.rt-primary {{ background-image: linear-gradient(180deg, {_mix(p['accent'], '#ffffff', 0.12)}, {p['accent']});
        color: {on_accent}; border-color: {p['accent']}; font-weight: 700; }}
    button.rt-primary:hover {{ background-image: linear-gradient(180deg, {_mix(p['accent'], '#ffffff', 0.25)}, {p['accent']}); }}
    button.rt-danger {{ color: {p['bad']}; }}
    button.rt-tile {{ border-radius: 14px; padding: 14px; background-color: {p['card']}; }}
    button.rt-tile:hover {{ background-color: {p['card_hover']}; border-color: {p['accent']}; }}
    entry, spinbutton, combobox button, textview text, textview {{ background-color: {p['input']}; color: {p['text']};
        border-color: {p['border']}; border-radius: 10px; }}
    entry {{ border: 1px solid {p['border']}; padding: 6px 10px; background-image: none; }}
    entry:focus {{ border-color: {p['accent']}; box-shadow: 0 0 0 2px {glow}; }}
    progressbar trough {{ background-color: {p['input']}; border: none; border-radius: 6px; min-height: 8px; }}
    progressbar progress {{ background-image: linear-gradient(90deg, {_mix(p['accent'], p['card'], 0.3)}, {p['accent']});
        border: none; border-radius: 6px; min-height: 8px; }}
    scale trough {{ background-color: {p['input']}; border-radius: 6px; min-height: 6px; }}
    scale highlight {{ background-color: {p['accent']}; border-radius: 6px; }}
    scale slider {{ background-color: {p['text']}; border-radius: 999px; min-width: 16px; min-height: 16px; }}
    switch {{ background-color: {p['input']}; border-color: {p['border']}; border-radius: 999px; }}
    switch:checked {{ background-color: {p['accent']}; }}
    treeview, treeview.view {{ background-color: {p['card']}; color: {p['text']}; }}
    treeview:selected {{ background-color: {side_sel}; color: {p['text']}; }}
    treeview header button {{ background-color: {p['card']}; color: {p['subtext']}; border-radius: 0; border-width: 0 0 1px 0; }}
    scrolledwindow, viewport {{ background-color: transparent; border: none; }}
    scrollbar slider {{ background-color: {p['border']}; border-radius: 999px; min-width: 6px; min-height: 6px; }}
    list, row {{ background-color: transparent; }}
    .rt-status {{ color: {p['subtext']}; font-size: 9pt; }}
    .rt-toast {{ background-color: {p['card_hover']}; color: {p['text']}; border: 1px solid {p['border']};
        border-left: 3px solid {p['accent']}; border-radius: 12px; padding: 10px 16px; margin: 18px;
        box-shadow: 0 6px 24px rgba(0,0,0,0.45); }}
    .rt-toast-bad {{ border-left-color: {p['bad']}; }}
    tooltip {{ background-color: {p['card']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 8px; }}
    .rt-bubble-user {{ background-color: {side_sel}; border-radius: 14px; padding: 10px 14px; }}
    .rt-bubble-ai {{ background-color: {p['card']}; border: 1px solid {p['border']}; border-radius: 14px; padding: 10px 14px; }}
    """


def apply(name, custom=None, accent=""):
    global _provider, current
    current = palette(name, custom, accent)
    screen = Gdk.Screen.get_default()
    if _provider is not None:
        Gtk.StyleContext.remove_provider_for_screen(screen, _provider)
    _provider = Gtk.CssProvider()
    _provider.load_from_data(css(current).encode())
    Gtk.StyleContext.add_provider_for_screen(screen, _provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", not current.get("light"))


def rgb(hexcolor, alpha=1.0):
    h = hexcolor.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, alpha)
