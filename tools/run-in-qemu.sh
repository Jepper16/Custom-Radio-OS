#!/bin/bash
# Probeer Radio OS uit in een virtuele machine (QEMU), als 'USB-stick' van 4 GB.
#
#   tools/run-in-qemu.sh out/radio-os-amd64.iso          # BIOS
#   FIRMWARE=uefi tools/run-in-qemu.sh out/radio-os-amd64.iso
#
# Voor de automatische test (CI): HEADLESS=<seconden> SHOT=<bestand.ppm>
# start zonder venster en maakt na het opgegeven aantal seconden een schermafdruk.
set -euo pipefail

ISO="${1:?Gebruik: $0 <radio-os.iso>}"
FIRMWARE="${FIRMWARE:-bios}"
WORK="${WORK:-$(mktemp -d)}"
STICK="$WORK/stick.img"

cp "$ISO" "$STICK"
truncate -s 4G "$STICK"

# shellcheck disable=SC2054  # komma's horen bij de QEMU-opties
ARGS=(-m 2048 -smp 2
      -drive if=none,id=stick,format=raw,file="$STICK"
      -device qemu-xhci -device usb-storage,drive=stick,bootindex=0
      -device usb-tablet
      -device virtio-vga
      -nic user,model=virtio-net-pci
      -audiodev none,id=snd -device intel-hda -device hda-duplex,audiodev=snd)
[ -w /dev/kvm ] && ARGS+=(-enable-kvm -cpu host)
if [ "$FIRMWARE" = "uefi" ]; then
    for f in /usr/share/ovmf/OVMF.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/qemu/OVMF.fd; do
        if [ -f "$f" ]; then ARGS+=(-bios "$f"); break; fi
    done
fi

if [ -n "${HEADLESS:-}" ]; then
    MON="$WORK/monitor.sock"
    qemu-system-x86_64 "${ARGS[@]}" -display none -monitor unix:"$MON",server,nowait &
    QPID=$!
    sleep "$HEADLESS"
    python3 - "$MON" "${SHOT:-$WORK/screen.ppm}" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(0.5)
s.sendall(f"screendump {sys.argv[2]}\n".encode()); time.sleep(2); s.sendall(b"quit\n"); time.sleep(1)
PY
    wait "$QPID" || true
    echo "Schermafdruk: ${SHOT:-$WORK/screen.ppm}"
    echo "Partities op de virtuele stick:"
    sfdisk -d "$STICK" || true
else
    exec qemu-system-x86_64 "${ARGS[@]}"
fi
