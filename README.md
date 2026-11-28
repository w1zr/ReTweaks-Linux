# ReTweaks for Linux

A PC optimizer for Linux: live readings, tweaks with exact undo, game tools, a crosshair overlay, an auto
clicker, cleanup, App Starter, and a local AI assistant. It's the Linux version of
[ReTweaks for Windows](https://github.com/w1zr/ReTweaks), with its own code for Linux.

> **Tested mainly on Arch Linux** (Hyprland on Wayland, and the XFCE session) as part of
> [CyberDeck OS](https://github.com/w1zr/CyberDeck-OS). Version 1.0 was also tested on Ubuntu 24.04 + XFCE.
> Other distributions and desktops may work but aren't tested yet. Package actions support pacman (Arch) and apt
> (Debian/Ubuntu) only.

**License:** GPL-3.0-only.

## Install

**Arch Linux:** download `retweaks-*.pkg.tar.zst` from [Releases](https://github.com/w1zr/ReTweaks-Linux/releases),
check it against `SHA256SUMS`, then:

```sh
sudo pacman -U retweaks-*-any.pkg.tar.zst
```

Or build it yourself (needs `git` and `base-devel`):

```sh
sudo pacman -S --needed git base-devel
git clone https://github.com/w1zr/ReTweaks-Linux
cd ReTweaks-Linux/packaging/arch
makepkg -si
```

**No git?** Use `curl` (part of every Arch install). Download the ready package, check it and install it:

```sh
cd ~/Downloads
curl -LO https://github.com/w1zr/ReTweaks-Linux/releases/download/v1.2.0/retweaks-1.2.0-1-any.pkg.tar.zst
curl -LO https://github.com/w1zr/ReTweaks-Linux/releases/download/v1.2.0/SHA256SUMS
sha256sum -c SHA256SUMS
sudo pacman -U retweaks-1.2.0-1-any.pkg.tar.zst
```

Or build it from the source archive without git (needs `base-devel`):

```sh
sudo pacman -S --needed base-devel
curl -L https://github.com/w1zr/ReTweaks-Linux/archive/refs/heads/main.tar.gz | tar xz
cd ReTweaks-Linux-main/packaging/arch
makepkg -si
```

**Debian / Ubuntu (not tested for this version):** install the dependencies in `packages.list` with apt, then run
`sudo sh install.sh`.

Start it from your app menu ("ReTweaks") or with `retweaks`.

### Updates

ReTweaks checks this repository's [Releases](https://github.com/w1zr/ReTweaks-Linux/releases) once a day when it
starts and shows a message when a newer version is out. You can turn this off, or check by hand, in
**Settings > Updates**. The check only reads public release data from api.github.com; nothing about your PC is sent.

On Arch, **Install update** asks for your password and then the root helper:
1. looks up the newest release itself,
2. downloads the package from this repository's release page,
3. checks it against the release's `SHA256SUMS` and that it is the `retweaks` package,
4. installs it with `pacman -U`.

A damaged or changed download is refused and nothing is installed. The checksum comes from the same release, so it
protects against broken or altered downloads, not against someone who controls this GitHub repository. On other
distributions, the app links to the releases page instead.

## What it does

| Area | Features |
|---|---|
| Monitor | Dashboard (live CPU threads, rings for CPU/RAM/GPU/disk, network, disk activity), hardware report with export, temperatures and fans, display modes (stretched resolution on X11), Health Check with fixes, CPU and WebGL benchmarks, MangoHud FPS overlay and FPS test, snapshots and a sensor CSV log |
| Optimize | 31 Linux tweaks with exact undo and 9 presets, game settings advice and safe config-file editing (Minecraft, Proton games), program priority rules and Game Mode, crosshair overlay (F9), auto clicker and mouse tests, DNS per connection with speed and ping tests, driver advice |
| Tools | Local AI assistant, storage cleanup and disk usage, encrypted file transfers, wallpaper, App Starter (apps from your distribution's official repositories), startup apps, run and system reports, daily tools (OCR, image converter, images to PDF, text tools, SHA-256, colour picker), audio mixer with volume lock |

## Privacy and safety

- **The AI runs on your PC.** The assistant uses [Ollama](https://ollama.com) on 127.0.0.1. Your questions and your
  PC's facts (hardware, load, applied tweaks; see "View context") never leave the computer. Only the model download
  you choose uses the internet. The AI gives advice only; it can't change anything.
- **System changes ask for your password.** They go through a small root helper (`pkexec`) that accepts a fixed
  list of actions. Every change records the original value so Undo can restore it.
- **File transfers** are encrypted (AES-256-GCM) on your PC before upload to a temporary host
  (litterbox.catbox.moe). Some networks block file-sharing sites; the app says so when that happens.
- **No background service** is installed. Anything that runs "while open" (rules, volume lock, Ollama) stops when
  ReTweaks closes.

## Wayland notes

On Hyprland:
- The crosshair is a layer-shell overlay.
- Hotkeys are added as Hyprland key bindings.
- The auto clicker uses a kernel virtual mouse (uinput), so it needs your password once per start.

Two things need X11: stretched resolution, and the XFCE-only tweaks.

See `PORTING.md` for every feature and its Linux equivalent, and `TEST-RESULTS.md` for what has been tested where.

## Development

Run from a checkout with `PYTHONPATH=. python3 -m retweaks`. The command line has `retweaks --list`,
`retweaks --preset KEY [--undo]`, `retweaks --undo-all` and `retweaks --page NAME`.

Tests live in `tests/`:
- `smoke_pages.py` opens every page.
- `vm_check.py` does real actions and undoes them.
- `gui_drive.py` drives the window.

They're meant for a test machine or VM.
