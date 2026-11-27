# ReTweaks for Linux: port of RETWEAKS

ReTweaks for Linux is a port of RETWEAKS, the owner's Windows PC optimizer (`C:\pc_optimizer`, GPL-3.0-only),
to CyberDeck OS (Ubuntu 24.04 + XFCE). The Windows version was only read, never changed.

- **App:** Python 3 + GTK 3, using only packages from Ubuntu's archive (`packages.list`). There is no background
  service; anything that runs "while open" stops when ReTweaks closes.
- **System changes:** `/usr/libexec/retweaks/retweaks-helper` runs through `pkexec` (polkit action
  `org.cyberdeck.retweaks.helper`, password kept for 5 minutes). It only accepts a fixed list of actions. Each
  argument is checked against an allowlist: sysctl keys and values, systemd units, files it may write, and
  packages from `data/apps.json`. It never runs a shell.
- **Settings:** `~/.config/retweaks/config.json`. Tweak originals: `tweak_backups.json`. Logs:
  `~/.local/share/retweaks/activity.log`.
- **In CyberDeck OS:** built as the optional `retweaks` package by `arch/build-retweaks-pkg.sh` (CyberDeck repo); standalone: `packaging/arch/PKGBUILD`.
- **Copied unchanged or lightly adapted from RETWEAKS:** `core/crosshair.py`, `funtools.py`, `sensorlog.py`,
  `file_transfers.py`, `renderbench.py/.html`, `nettest.py` (ping via iputils), `game_presets.py` (Linux and Proton
  paths), the 11-game advice tables (`games_data.py`), theme colors, theme and crosshair share codes
  (`RET1-`, `RTX1-`, `.rtxhair`; all compatible with Windows), and the chip logo.

## Feature map

| RETWEAKS (Windows) | ReTweaks for Linux | How |
|---|---|---|
| **Dashboard** | | |
| Live cards for CPU, RAM, GPU, disk and network; 60-point graphs | Ported | psutil, `/sys` (amdgpu load), `nvidia-smi`; GPU load shows "Unavailable" where the driver can't report it |
| Banner: CPU cores live | Ported | per-thread bars |
| Other banner styles | Not ported | wave, circuit, galaxy: decoration only |
| Quick Start tiles | Ported | |
| Toggle Game Mode | Ported | CPU governor → performance, and back to the previous one |
| Game detection | Ported | process names, including Proton |
| Preset recommendation | Ported | same rule: laptop / ≤8 GB RAM or no dedicated GPU / MAX FPS |
| **Hardware**: scan, Rescan, Export (TXT/JSON/CSV), Copy, Filter | Ported | `/proc`, `/sys/class/dmi`, lspci, glxinfo, lsblk, xrandr; no serials, MACs or user names |
| **Temperatures**: tiles, °C/°F | Ported | kernel hwmon + thermal zones + `nvidia-smi` |
| Fan speeds | Ported (read-only) | hwmon `fan*_input` |
| **Display** | | |
| Current/native mode, max Hz, "Set max Hz" with 15 s Keep/Revert | Ported | xrandr |
| Whole-desktop stretched resolution with 15 s Keep, Back to native | Ported | `xrandr --scale-from`, re-applied at sign-in by an autostart entry |
| GPU driver info | Ported | kernel driver + OpenGL version |
| **Health Check**: 10 checks + Fix buttons | Ported | Linux equivalents: autostart count, caches, CPU governor, SMART (UDisks2), free space, `reboot-required`, apt updates, game mode, refresh rate, RAM; plus failed services |
| Backups & Fixes | Ported | `sfc /verifyonly` → `dpkg --verify`; DISM → package repair; Export/Import tweak profile |
| **Benchmark & FPS** | | |
| 4D WebGL render benchmark + history | Ported | same page in Firefox, result posted back over localhost |
| CPU benchmark | New | SHA-256 throughput, single and all threads |
| FPS overlay | Ported | MangoHud (Ubuntu archive, installed on demand); 16 readings, position and size |
| FPS test (avg, 1 % and 0.1 % lows, compare runs) | Ported | MangoHud frame logs |
| **Snapshots**: snapshot averages; sensor CSV log | Ported | |
| **Tweaks & presets** | | |
| Preset → tick → review → Apply selected; Select Safe only; Clear; search | Ported | |
| Exact undo, Undo everything; command line `--list`, `--preset KEY [--undo]` | Ported | |
| Tweak content | Ported (Linux content) | 31 Linux tweaks: CPU governor, writeback, compositor and shadows, max_map_count, NMI watchdog, split-lock, BBR, TCP Fast Open, DNS flush, recent files, motd-news, crash dumps and reporting, Thunar hidden files, Num Lock, services (Bluetooth, printing, Avahi, ModemManager, man-db, apt timers), journal cap and trim, apt clean, autoremove, thumbnails, TRIM, package repair |
| 12 presets | 9 presets | MAX FPS, ESPORTS, BALANCED, STREAMER, LOW-END, LAPTOP, PRIVACY, CLEAN & REPAIR, ALL SAFE |
| **Games** | | |
| Game profiles: 11 games, Low/Medium/High, Copy settings | Ported | |
| Config files: preview, only existing keys, refuses while the game runs, backups (original + 10), read-only lock, Custom, your own file | Ported | Minecraft Java (`~/.minecraft`), Apex and Rocket League (Steam Proton paths), any file you choose |
| **Program rules** | | |
| CPU priority | Ported | nice; raising priority asks for the password |
| Background calming | Ported | lowers priority |
| Auto game mode while a program runs | Ported | |
| **Crosshair** | | |
| 33 built-ins, editor (12 styles incl. PNG), My crosshairs, gallery, `RTX1-` codes, `.rtxhair` files | Ported | |
| F9 hotkey (or another key), monitor choice, offset, show on start | Ported | X11 key grab; click-through RGBA window (needs the compositor) |
| **Auto clicker** | | |
| Interval/CPS, button, double, cycles, time limit, delay, random, fixed position + pick, F6/F8/Esc, Save/Load | Ported | XTest |
| **Mouse tests**: polling rate, CPS, reaction time, bests | Ported | |
| **Network & DNS** | | |
| DNS per connection: Cloudflare, Google, Quad9, Automatic, Restore previous, Custom IPv4/IPv6 | Ported | NetworkManager (nmcli) |
| DNS speed test | Ported | |
| Ping test (jitter, loss) | Ported | |
| Live traffic | Ported | |
| **Drivers** | | |
| Device scan | Ported | `lspci -k` |
| Recommended drivers + install | Ported | `ubuntu-drivers` |
| Vendor driver pages | Ported | |
| **Storage** | | |
| Drives, file browser (Up, Home, path, open, copy path) | Ported | |
| Cleanup with preview | Ported | thumbnails, `~/.cache`, Trash, your old `/tmp` files, apt cache, journal |
| Disk usage breakdown (top level, 25 folders, 50 files, cancel) | Ported | |
| Find files (1000 max, hidden) | Ported | |
| **File Transfers**: AES-256-GCM, litterbox, 1/12/24/72 h, `RTF1` codes | Ported | same code; works with the Windows app |
| **Backgrounds** | | |
| Wallpaper picture, 6 gradient presets, fit modes, Restore, Favorites | Ported | xfconf `xfce4-desktop` |
| Appearance | Ported | GTK, window and icon themes |
| **App Starter**: catalogue, categories, bundles, install / open / remove | Ported | 68 apps from the Ubuntu archive (apt); 7 bundles |
| **Startup apps**: list, enable/disable with undo, add, remove | Ported | XDG autostart |
| **Run + Advanced reports + tool launchers** | Ported | services, boot-enabled services, timers, boot time, network, recent errors |
| **Daily Tools** | | |
| Keep on top; Keep awake | Ported | systemd-inhibit + xset |
| Image to text (OCR) | Ported | Tesseract, installed on demand |
| Image converter / resizer; Images to PDF | Ported | Pillow |
| Text toolbox; SHA-256 + compare; colour picker (screen / image) | Ported | |
| **Audio mixer**: devices, volume, mute, default, per-app volume | Ported | pactl on PipeWire |
| Volume lock (0.5 s) | Ported | |
| **PC planning**: 3D builder, Bottleneck | Ported as links | the sites open in Firefox; this PC's parts list to copy |
| **Settings** | | |
| 13 themes, accent, theme maker + `RET1-` codes | Ported | |
| °C/°F, refresh interval, Open on, start at sign-in, replay tour | Ported | |
| **Welcome tour, Help guides, Tips, Activity log, Ctrl+K search** | Ported | tips rewritten for Linux |
| **Single instance** | Ported | GtkApplication over D-Bus |

## Added in 1.1 (Arch + Hyprland, new look, AI)

| Feature | How |
|---|---|
| Arch Linux | Every package action uses pacman on Arch and apt on Debian/Ubuntu. App Starter uses per-distro names checked against Arch's official repositories, adding Discord, OpenRGB and Ollama on Arch. Drivers gives ArchWiki advice: nothing is installed automatically, because a wrong GPU driver can stop the desktop from starting. |
| Hyprland / Wayland | **Crosshair:** a gtk-layer-shell overlay. **Auto clicker:** uinput virtual mouse. **Render benchmark:** in its own WebKitGTK window. **Hotkeys (F9, F6/F8):** Hyprland bindings in a marked block of `~/.config/hypr/user.lua` that run `retweaks --crosshair` / `--clicker`. **Display:** modes read and set through `hyprctl eval`, with the same 15 s Keep/Revert. **Wallpaper:** set through cyberdeck-wallpaper. **Colour and position pickers:** `hyprctl cursorpos` + `grim`. |
| AI assistant | Runs locally through Ollama on 127.0.0.1, which ReTweaks starts as the user only while it's needed. Models are downloaded on request; your questions and PC facts never leave the PC. View context, quick prompts, Retry, and AI help buttons on Health, Tweaks, Benchmark and Hardware. |
| Look | Icon sidebar (ReTweaks' own line icons), dashboard with a live per-thread banner, ring gauges and Quick start tiles, toasts, the Graphite/Silver/Blackout themes, and the banner style setting. |

## Wayland limits (honest notes in the app)

| Feature | On Hyprland/Wayland |
|---|---|
| Auto clicker | Clicks come from a kernel virtual mouse (uinput) made by the root helper, so they reach every window. Starting it asks for the password. Fixed positions need Hyprland. |
| Stretched resolution | Not possible: Hyprland only scales evenly. Normal mode changes last until you sign out. |
| Startup apps, Start at sign-in | Hyprland doesn't run XDG autostart entries; the page says so and points to `user.lua`. The sign-in option is hidden. |
| Window effects and Thunar tweaks | These are xfconf settings, so they apply to the XFCE Lite session, not Hyprland. |
| Desktop themes | Set in CyberDeck Settings; Appearance has a button that opens it. |
| Other Wayland desktops | Hotkeys must be added in the desktop's own shortcut settings; the page shows the command. |

## Not ported, and why

| Feature | Why there's no honest Linux version here |
|---|---|
| Windows Activation page | Windows-only, and the owner's rule says not to work on it. |
| PC Value Checker, and Gemini as the AI engine | They need the owner's private Gemini keys and web search, which can't go in a public image. The AI assistant itself is ported with a local model instead (see below). |
| Built-in browser (WebView2) | CyberDeck already ships Firefox, and the rule is one app per job. ReTweaks opens links in Firefox. |
| CTT library, Customize, registry-based tweaks | Their content is Windows registry, AppX and service changes. The Linux tweaks above replace them; there's nothing to translate one-for-one. |
| RGB lighting inside ReTweaks | ReTweaks doesn't drive RGB itself. On Arch, App Starter installs OpenRGB from the official repository; Ubuntu 24.04's archive doesn't have it. |
| Fan control and fan curves | Writable fan PWM depends on the motherboard's sensor chip and kernel module. It can't be tested in the VM, and writing to fans untested is unsafe. Fan speeds are shown read-only. |
| Restore points | Linux has no built-in equivalent. Every ReTweaks tweak has exact undo instead; Timeshift is offered in App Starter. |
| Windows Update drivers, NVIDIA/AMD/Intel installer downloads | Replaced by `ubuntu-drivers` from the archive. |
| Lively, Windhawk, TranslucentTB | Windows-only programs. |
| GPU preference and fullscreen optimizations per program | Windows registry features with no XFCE equivalent. |
| Discord status | Discord isn't in Ubuntu's archive, so it can't be installed or tested here. |
| Self-updater (GitHub .exe) | On CyberDeck, ReTweaks updates with the OS image. |
| Languages (es, fr, de, pt-BR) | The translation files are keyed to the Windows app's 3,946 English strings. The Linux pages use different text, so reusing them would give a half-translated app. Not done in this version. |
| Animated startup screen, tray icon, Discord "Get Now" button | Cosmetic shell parts. The window opens directly. |
