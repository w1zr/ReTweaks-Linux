#!/bin/sh
# Install ReTweaks system-wide (used by CyberDeck OS's image build; run as root).
#   sh install.sh [DESTDIR]
set -eu
SRC=$(cd "$(dirname "$0")" && pwd)
D=${1:-}
install -d "$D/usr/bin" "$D/usr/lib/retweaks" "$D/usr/share/retweaks" "$D/usr/libexec/retweaks"
cp -r "$SRC/retweaks" "$D/usr/lib/retweaks/"
find "$D/usr/lib/retweaks" -name '__pycache__' -prune -exec rm -rf {} +
install -m 0755 "$SRC/bin/retweaks" "$D/usr/bin/retweaks"
install -m 0755 "$SRC/libexec/retweaks-helper" "$D/usr/libexec/retweaks/retweaks-helper"
install -m 0644 "$SRC/data/apps.json" "$SRC/data/crosshair-gallery.json" "$D/usr/share/retweaks/"
install -d "$D/usr/share/retweaks/icons"
install -m 0644 "$SRC/data/icons/retweaks.svg" "$SRC/data/icons/logo-chip.svg" "$D/usr/share/retweaks/icons/"
install -d "$D/usr/share/retweaks/icons/nav"
install -m 0644 "$SRC"/data/icons/nav/*.png "$D/usr/share/retweaks/icons/nav/"
install -D -m 0644 "$SRC/data/icons/retweaks.svg" "$D/usr/share/icons/hicolor/scalable/apps/retweaks.svg"
install -D -m 0644 "$SRC/data/retweaks.desktop" "$D/usr/share/applications/retweaks.desktop"
install -D -m 0644 "$SRC/data/polkit/org.cyberdeck.retweaks.policy" \
    "$D/usr/share/polkit-1/actions/org.cyberdeck.retweaks.policy"
install -D -m 0644 "$SRC/LICENSE" "$D/usr/share/doc/retweaks/copyright"
# QA scripts for CyberDeck testing (tests/QA checklist): small, run only by hand.
install -d "$D/usr/share/retweaks/tests"
install -m 0644 "$SRC"/tests/*.py "$D/usr/share/retweaks/tests/"
python3 -m compileall -q ${D:+-s "$D" -p /} "$D/usr/lib/retweaks" >/dev/null 2>&1 || true
