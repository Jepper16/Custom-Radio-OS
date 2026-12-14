#!/bin/bash
# Probeer Radio OS uit in een virtuele machine (QEMU), als 'USB-stick' van 4 GB.
#
#   tools/run-in-qemu.sh out/radio-os-amd64.iso          # BIOS
#   FIRMWARE=uefi tools/run-in-qemu.sh out/radio-os-amd64.iso
#
# Voor de automatische test (CI): HEADLESS=<seconden> SHOT=<bestand.ppm>
# start zonder venster en maakt na het opgegeven aantal seconden een schermafdruk.
# EARLY=<seconden> EARLY_SHOT=<bestand.ppm> maakt daarnaast een vroege schermafdruk (opstartscherm).
# DISK=<image> start een kant-en-klare schijf als interne SATA-schijf in plaats van de ISO als stick.
set -euo pipefail

ISO="${1:-}"
FIRMWARE="${FIRMWARE:-bios}"
WORK="${WORK:-$(mktemp -d)}"

# shellcheck disable=SC2054  # komma's horen bij de QEMU-opties
if [ -n "${DISK:-}" ]; then
    STICK="$DISK"
    DEV=(-device ahci,id=ahci -device ide-hd,drive=stick,bus=ahci.0,bootindex=0)
else
    [ -n "$ISO" ] || { echo "Gebruik: $0 <radio-os.iso>" >&2; exit 1; }
    STICK="$WORK/stick.img"
    cp "$ISO" "$STICK"
    truncate -s 4G "$STICK"
    DEV=(-device usb-storage,drive=stick,bootindex=0)
fi

# shellcheck disable=SC2054  # komma's horen bij de QEMU-opties
ARGS=(-m 4096 -smp 2
      -drive if=none,id=stick,format=raw,file="$STICK"
      -device qemu-xhci "${DEV[@]}"
      -device usb-tablet
      -vga std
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
    python3 - "$MON" "${EARLY:-0}" "${EARLY_SHOT:-$WORK/early.ppm}" "$HEADLESS" "${SHOT:-$WORK/screen.ppm}" <<'PY'
import socket, sys, time
mon, early, early_shot, late, shot = sys.argv[1], float(sys.argv[2]), sys.argv[3], float(sys.argv[4]), sys.argv[5]
t0 = time.monotonic()
while True:
    try:
        s = socket.socket(socket.AF_UNIX); s.connect(mon); break
    except OSError:
        time.sleep(0.2)
for at, path in ([(early, early_shot)] if early else []) + [(late, shot)]:
    if path == shot:
        # zoals iemand die even een toets indrukt: haalt het klokscherm (na 5 min niets doen) weg
        time.sleep(max(0.0, at - 5 - (time.monotonic() - t0)))
        s.sendall(b"sendkey shift\n")
    time.sleep(max(0.0, at - (time.monotonic() - t0)))
    s.sendall(f"screendump {path}\n".encode()); time.sleep(2)
s.sendall(b"quit\n"); time.sleep(1)
PY
    wait "$QPID" || true
    echo "Schermafdruk: ${SHOT:-$WORK/screen.ppm}"
    echo "Partities op de virtuele schijf:"
    sfdisk -d "$STICK" || true
else
    exec qemu-system-x86_64 "${ARGS[@]}"
fi
