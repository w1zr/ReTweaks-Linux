# ReTweaks for Linux: test results

> CyberOS was called CyberDeck OS until 2026-12-02. The VirtualBox VM names and the OCR text read in older tests keep the old name.

**Test machine:** VirtualBox VM "CyberDeck OS ReTweaks Test" (2 CPU, 4 GB, BIOS, NAT), CyberOS 0.1 live
session built from branch `retweaks-linux`. Tested 2026-11-18 by reading screenshots of the VM.

**How it was tested:**

- `tests/vm_check.py` covers the backend. It does each real action, reads the result back from the system, and
  undoes it.
- `tests/gui_drive.py` covers the GUI. It drives the real ReTweaks window through its own button handlers.
- `tests/smoke_pages.py` opens every page and was also run in the build chroot under WSLg.

The checks run in the live ISO. Later fixes were installed over it in the same VM, then the ISO was rebuilt with
all of them.

## CyberOS 0.3 (Arch + Hyprland 0.57), 2026-11-27

Tested in the shared VM "CyberDeck OS" (live ISO, Hyprland on Wayland, 7.7 GB RAM). The `retweaks` package was
built with `arch/build-retweaks-pkg.sh` in Arch's official container and installed with `pacman -U`. It pulled 13 new
packages from Arch's repositories and upgraded nothing already installed.

| Area | Result |
|---|---|
| Package | Installs with pacman; menu entry, icon, polkit action and 27 sidebar icons in place |
| Every page | All 26 pages open with no errors (smoke test) |
| Backend (vm_check) | 36/37. Passed: hardware, live readings, Health Check (11), 8 tweaks with exact undo through pkexec, one-shots, autostart, storage, crosshair codes, files and gallery, audio volume, Minecraft config with backup/restore, CPU benchmark (1832 / 10773 MB/s), PDF and SHA-256, priority rules (lower, and raise as admin), App Starter install/remove of htop through pacman, helper refusing a package outside the list |
| GUI (gui_drive) | Passed: dashboard; crosshair as a layer-shell overlay (visible in `hyprctl layers`), hidden again, F9 bound in Hyprland; Display reads 25 Hyprland modes and sets a mode through `hyprctl eval`; volume lock holds 55 %; colour picker via `hyprctl cursorpos` + grim; keep-awake inhibitor; theme switch; Health page; presets; 15 s snapshot and CSV log; hardware export TXT/JSON/CSV; startup toggle; Minecraft through the Games page; Drivers' Arch advice; welcome tour with the keyboard; every page |
| OCR | Tesseract installed from Arch's repository by ReTweaks; read "CyberDeck 2026" back |
| Local AI | Ollama installed from Arch's repository and started as the user (0.40.18); qwen2.5:0.5b downloaded; asked "how much RAM does my PC have", answered "7.7 GB of RAM" from the PC facts; context snapshot with 17 facts |

### Follow-up fixes, tested in a separate VM (2026-11-27)

The shared VM froze in its graphics driver, so the follow-up tests ran in "CyberDeck OS ReTweaks Test" (CyberOS
0.3 live ISO, 4 CPU, 6 GB, VMSVGA with 3D on).

| Area | Result |
|---|---|
| Every page | All pages open with no errors |
| Backend | 43/45 at first. The wallpaper failure was fixed (it now treats CyberOS's default picture as the current wallpaper) and the wallpaper check passed on rerun. The other failure is File Transfers, below. Passed: DNS to 8.8.8.8 and back to automatic through NetworkManager, DNS speed and ping tests, App Starter install/remove, all tweaks with undo |
| Auto clicker on Wayland | Clicks come from a uinput virtual mouse made by the root helper. It fed the CPS test at 13.0 CPS. A plain Wayland window received the clicks, and Hyprland lists the device as a pointer |
| Render benchmark | Runs in ReTweaks' own window with WebKitGTK (installed on request from Arch's repository); score 2,452 came back. WebKit's DMA-BUF renderer is turned off on virtual GPUs and NVIDIA, where it breaks the Wayland connection |
| GUI steps | 20/21 on the first run; the clicker (a test-positioning bug, fixed) passed on rerun |

### GitHub updater (2026-11-28)

Tested in "CyberDeck OS ReTweaks Test" with a test build of the updater marked as version 1.0.9, against the real
v1.1.0 release on GitHub.

| Check | Result |
|---|---|
| Settings > Updates > Check now | "ReTweaks 1.1.0 is available (you have 1.0.9)"; Install button turned on; release notes shown |
| Check when ReTweaks starts | Toast "ReTweaks 1.1.0 is available ... Open Settings > Updates"; with the setting off, no check is due |
| Install (root helper `self-update 1.1.0`) | Downloaded from GitHub, sha256 `00aad451...` matched SHA256SUMS, pacman went from 1.0.9-1 to 1.1.0-1, temporary folder removed |
| Refusals | Bad version argument refused; a version that isn't the newest release refused; a download with one byte changed refused with "Checksum mismatch", and nothing was installed |

| Published v1.2.0 | From the 1.0.9 test build: the check found 1.2.0; `self-update 1.2.0` installed it (sha256 `8777cee7...` matched the release); after that the check says "ReTweaks 1.2.0 is the newest version" |

Not tested: the password prompt itself (pkexec; the helper was run as root directly, as in the other helper tests),
and the update on Debian/Ubuntu (it only links to the releases page there).

**Not verified on Arch, and why:**
- **File Transfers:** from this network, litterbox.catbox.moe returns a 403/412 block page, and other file hosts fail
  the TLS handshake (`SEC_E_INVALID_TOKEN`). A week earlier the same upload worked. Something on this network is
  filtering file-sharing sites. The app now explains this when it happens.
- **MangoHud FPS test:** MangoHud 0.8.4 skips the VM's virtual GPU ("vmwgfx is unsupported") and never starts its
  log, for OpenGL and for Vulkan (`vkcube`). With OpenGL on Wayland it also crashes in its EGL hook. The same FPS test
  passed with MangoHud 0.6.9 on Ubuntu. It needs a real GPU to verify.
- **Game Mode / CPU governor, sensors and GPU load:** the VM has none of these.
- **CyberOS 0.3 itself:** Hyprland never accepts connections on its XWayland socket, so X11 apps can't start.
  Reported to the CyberOS session. ReTweaks doesn't need XWayland on Hyprland: hotkeys are Hyprland bindings, and
  the clicker uses uinput.

## Ubuntu 24.04 + XFCE (ReTweaks 1.0), 2026-11-18

## Passed in the VM

| Area | Checks |
|---|---|
| Install | ISO build installs ReTweaks with no errors. The app is found in the app menu with its icon, opens from the menu, and shows the welcome tour on first run (keyboard works) |
| Monitor | Hardware report (CPU, GPU, disk, monitor). Live readings. Health Check (11 checks). Hardware export as TXT, JSON and CSV. 15 s snapshot. Sensor CSV log |
| Tweaks | Apply, state readback and exact undo for writeback, max_map_count, BBR, shadows, Thunar hidden files, recent files, journal cap, core dumps. `/etc/sysctl.d/98-retweaks.conf` is removed after undo. One-shots: flush DNS, apt clean, thumbnails, journal trim, TRIM, package repair, autoremove. `dpkg --verify`. Presets tick their tweaks. `retweaks --list` |
| Admin prompts | With the live session's polkit grant disabled (as on an installed system), the ReTweaks password prompt appears. Cancel → "Cancelled: administrator permission was not given." The password works, and isn't asked again for 5 minutes. The helper refuses packages that aren't in the list |
| Display | Stretched resolution 1024x800 on the 1280x800 panel. Auto-revert after 15 s with no answer. Keep keeps it and saves it for sign-in. Back to native removes that |
| Benchmark | CPU benchmark (2479 / 4884 MB/s). MangoHud installed from the archive and its overlay drawn in glxgears. FPS test: 153.4 FPS average, 1 % low 43.7, 0.1 % low 38.1 |
| Games | Finds `~/.minecraft/options.txt`. Applies Low (only existing keys, backup first) from the API and from the page. Restores the original backup |
| Startup | Lists 11 autostart entries. Disables and re-enables a system entry from the API and from the page. Adds and removes your own entry |
| Network | DNS to 8.8.8.8 and back to automatic (read back from NetworkManager). DNS speed test (20.7 ms). Ping test (34.8 ms, 0 % loss) |
| Storage | Cache size measured. Cleanup runs |
| Crosshair | Overlay shows on top (composited) and F9 hides/shows it. Share code and `.rtxhair` round trips. Online gallery loads (33 designs) |
| Auto clicker / mouse | XTest clicks reach a real window. Auto clicker → CPS test reads 13.2 CPS. F9 global key grab |
| Rules | Lower priority (no password); raise priority (admin) |
| Transfers | Encrypted upload to litterbox and download; contents match |
| Audio | Devices listed; volume set and read back; volume lock holds 55 % when another program changes it |
| Daily tools | Keep awake (systemd-inhibit), keep on top, OCR read "CyberDeck 2026" (Tesseract installed on demand), image to WEBP, images to PDF, SHA-256 |
| Appearance | Gradient wallpaper set on the desktop and restored. Theme switch |
| Drivers | `ubuntu-drivers` installed on demand. Recommendation shown (open-vm-tools-desktop in the VM) |
| Every page | All 25 pages open with no errors |

## Bugs found in the VM and fixed

1. **CPU benchmark started extra copies of the program.** It used multiprocessing "spawn", which re-runs the main
   module. It now uses threads; hashlib releases the GIL, so all cores still work. `__main__.py` is also guarded.
2. **Closing the app could error on pages that were never opened.** Fixed.
3. **The welcome tour ignored Enter.** Next is now the default, focused button.
4. **IPv6 DNS addresses showed nmcli's `\:` escaping.** Fixed.
5. **The Install MangoHud button showed after MangoHud was installed.** Fixed.
6. **The resolution list defaulted to the largest mode.** It now defaults to the current mode.
7. **Buttons inside cards stretched to full width.** Fixed.

## Not verified in the VM (and why)

| Feature | Reason |
|---|---|
| 4D render benchmark result | Firefox opens the benchmark page, but on first start Firefox asks the user to accept its Terms of Use. Accepting is the owner's decision, so the test stopped there. Same page and local result bridge as the Windows version |
| CPU governor tweak, Game Mode, auto Game Mode | VirtualBox has no CPU frequency control, so ReTweaks correctly shows "Unavailable". The working path needs a real PC |
| Temperatures and fan speeds | The VM has no sensors; the page correctly says so. Needs a real PC |
| GPU load | The VM's GPU driver (vmwgfx/llvmpipe) doesn't report load; shown as Unavailable. AMD (`gpu_busy_percent`) and NVIDIA (`nvidia-smi`) need real hardware |
| Install updates, Install recommended drivers | They use the same tested helper and apt path. They weren't run, because they'd upgrade or install drivers in the test VM for a long time |
| Bluetooth, printing, Avahi, ModemManager, man-db, apport/motd tweaks | Those services aren't installed in CyberOS, so the tweaks correctly show "Not installed on this system" |
| Installed (not live) system | Admin prompts were tested by turning off the live grant. A full Calamares install wasn't done for this app |
