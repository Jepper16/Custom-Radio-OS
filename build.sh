#!/bin/bash
# Bouwt de opstartbare Radio OS-image (out/radio-os-amd64.iso).
#
# Vereist: root op Debian (of in een Debian-container, zie tools/build-in-docker.sh)
# met de pakketten: live-build debootstrap xorriso squashfs-tools isolinux
# syslinux-common grub-efi-amd64-bin grub-pc-bin mtools dosfstools cpio
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
DIST="${DIST:-trixie}"
MIRROR="${MIRROR:-http://deb.debian.org/debian/}"
BUILD="${BUILD_DIR:-$ROOT/build}"
OUT="$ROOT/out"

if [ "$(id -u)" -ne 0 ]; then
    echo "build.sh moet als root draaien (live-build heeft root nodig)." >&2
    exit 1
fi

echo "==> Radio OS bouwen ($DIST) in $BUILD"
if [ -d "$BUILD" ]; then
    (cd "$BUILD" && lb clean --purge >/dev/null 2>&1) || true
    rm -rf "$BUILD"
fi
mkdir -p "$BUILD" "$OUT"
cd "$BUILD"

BOOT_OPTS="boot=live persistence quiet loglevel=3 systemd.show_status=false rd.udev.log_level=3"
BOOT_OPTS="$BOOT_OPTS vt.global_cursor_default=0 consoleblank=0 hostname=radio splash"
# Sommige USB-sticks reageren niet meer zodra Linux de USB-controller overneemt
# ('device descriptor read/64, error -110'); de oude herkenningsmethode en geen
# USB-energiebesparing lossen dat op veel laptops op.
BOOT_OPTS="$BOOT_OPTS usbcore.old_scheme_first=1 usbcore.autosuspend=-1"
# Het hele systeem bij het opstarten naar het werkgeheugen kopiëren: daarna wordt
# er niet meer van de stick gelezen (sneller, en geen vastlopers bij haperende USB).
# live-boot slaat dit zelf over als er te weinig geheugen is. Bij installeren en bijwerken
# haalt radio-storage 'toram' weg (zelfde lengte), want van een interne schijf is het niet nodig.
# Let op: radio-storage zoekt naar precies "usbcore.autosuspend=-1 toram".
BOOT_OPTS="$BOOT_OPTS toram"

lb config \
    --mode debian \
    --distribution "$DIST" \
    --architectures amd64 \
    --linux-flavours amd64 \
    --archive-areas "main contrib non-free non-free-firmware" \
    --mirror-bootstrap "$MIRROR" \
    --mirror-chroot "$MIRROR" \
    --mirror-binary "$MIRROR" \
    --security true \
    --updates true \
    --apt-recommends false \
    --firmware-chroot true \
    --firmware-binary false \
    --binary-images iso-hybrid \
    --uefi-secure-boot enable \
    --debian-installer none \
    --memtest none \
    --zsync false \
    --bootappend-live "$BOOT_OPTS" \
    --iso-application "Radio OS" \
    --iso-publisher "Radio OS" \
    --iso-volume "RADIO-OS"

# live-config niet gebruiken: dat maakt een standaardgebruiker met sudo aan.
echo "live-boot" > config/package-lists/live.list.chroot

# Onze configuratie erin kopiëren
cp "$ROOT"/live/package-lists/*.list.chroot config/package-lists/
mkdir -p config/hooks/normal
cp "$ROOT"/live/hooks/normal/*.hook.chroot config/hooks/normal/
if [ -e /usr/lib/live/build/chroot_includes_after_packages ]; then
    INC=config/includes.chroot_after_packages
else
    INC=config/includes.chroot
fi
mkdir -p "$INC"
cp -a "$ROOT"/live/includes.chroot/. "$INC"/
mkdir -p "$INC/usr/lib/radio-os/app"
cp -a "$ROOT"/app/radio.py "$ROOT"/app/radio_os "$INC/usr/lib/radio-os/app/"
cp "$ROOT"/VERSION "$INC/usr/lib/radio-os/app/radio_os/VERSION"
find "$INC/usr/lib/radio-os/app" -name '__pycache__' -prune -exec rm -rf {} +

# Opstartmenu verbergen: direct doorstarten naar de radio.
cp -a /usr/share/live/build/bootloaders config/
find config/bootloaders -type f -name '*.cfg' -exec sed -i -E \
    -e 's/^([[:space:]]*)timeout[[:space:]]+[0-9]+/\1timeout 1/' \
    -e 's/^([[:space:]]*)prompt[[:space:]]+1/\1prompt 0/' \
    -e '/^[[:space:]]*(insmod[[:space:]]+)?play([[:space:]]|$)/d' {} +
# GRUB speelt standaard een toontje bij het opstarten (twee piepjes); dat moet eruit zijn.
if grep -rqE '^[[:space:]]*play[[:space:]]' config/bootloaders; then
    echo "FOUT: opstarttoon staat nog in de GRUB-configuratie" >&2
    exit 1
fi
find config/bootloaders -type f -name 'grub.cfg' -exec sh -c \
    'printf "\nset timeout=0\nset timeout_style=hidden\n" >> "$1"' _ {} \;

lb build 2>&1 | tee "$OUT/build.log"

ISO="$(find "$BUILD" -maxdepth 1 -name '*.iso' | head -n1)"
if [ -z "$ISO" ]; then
    echo "Bouwen mislukt: geen ISO gevonden. Zie $OUT/build.log" >&2
    exit 1
fi
mv "$ISO" "$OUT/radio-os-amd64.iso"
(cd "$OUT" && sha256sum radio-os-amd64.iso > radio-os-amd64.iso.sha256)
echo "==> Klaar: $OUT/radio-os-amd64.iso ($(du -h "$OUT/radio-os-amd64.iso" | cut -f1))"
