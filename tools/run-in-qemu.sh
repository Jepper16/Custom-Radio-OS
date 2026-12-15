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
# De VM heeft een virtueel aanraakscherm; in de automatische test wordt daar 75 s voor de laatste
# schermafdruk één keer op getikt (rechtsboven, op de klok), zodat de app dat in zijn logboek zet.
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
      -device virtio-multitouch-pci
      -vga std
      -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:${WEB_PORT:-8080}-:80"
      -audiodev none,id=snd -device intel-hda -device hda-duplex,audiodev=snd)
[ -w /dev/kvm ] && ARGS+=(-enable-kvm -cpu host)
if [ "$FIRMWARE" = "uefi" ]; then
    for f in /usr/share/ovmf/OVMF.fd /usr/share/OVMF/OVMF_CODE.fd /usr/share/qemu/OVMF.fd; do
        if [ -f "$f" ]; then ARGS+=(-bios "$f"); break; fi
    done
fi

if [ -n "${HEADLESS:-}" ]; then
    MON="$WORK/monitor.sock"
    QMP="$WORK/qmp.sock"
    qemu-system-x86_64 "${ARGS[@]}" -display none -monitor unix:"$MON",server,nowait \
        -qmp unix:"$QMP",server,nowait &
    QPID=$!
    python3 - "$MON" "${EARLY:-0}" "${EARLY_SHOT:-$WORK/early.ppm}" "$HEADLESS" "${SHOT:-$WORK/screen.ppm}" \
        "$QMP" <<'PY'
import json, os, socket, sys, time
mon, early, early_shot, late, shot = sys.argv[1], float(sys.argv[2]), sys.argv[3], float(sys.argv[4]), sys.argv[5]
t0 = time.monotonic()


def connect(path):
    while True:
        try:
            c = socket.socket(socket.AF_UNIX); c.connect(path); return c
        except OSError:
            time.sleep(0.2)


s = connect(mon)
q = connect(sys.argv[6]); qf = q.makefile()
qf.readline()


def qmp(cmd, **args):
    q.sendall((json.dumps({"execute": cmd, "arguments": args} if args else {"execute": cmd}) + "\n").encode())
    while True:
        r = json.loads(qf.readline())
        if "return" in r or "error" in r:
            return r


def touch(x, y):
    """Eén tik op het virtuele aanraakscherm; x en y als fractie van het scherm."""
    def mt(kind, axis="x", value=0):
        # loslaten = tracking-id -1 (QEMU geeft het getal ongewijzigd door aan het aanraakscherm)
        tid = -1 if kind == "end" else 1
        return {"type": "mtt", "data": {"type": kind, "slot": 0, "tracking-id": tid, "axis": axis, "value": value}}
    r1 = qmp("input-send-event", events=[mt("begin"), mt("data", "x", int(x * 32767)),
                                         mt("data", "y", int(y * 32767)),
                                         {"type": "btn", "data": {"down": True, "button": "touch"}}])
    time.sleep(0.15)
    r2 = qmp("input-send-event", events=[mt("end"), {"type": "btn", "data": {"down": False, "button": "touch"}}])
    print("aanraking verstuurd:", r1, r2, flush=True)


def web_check(port):
    """De webpagina voor de telefoon: bereikbaar, en zonder koppeling geen toegang tot de radio."""
    import urllib.error
    import urllib.request
    base = f"http://127.0.0.1:{port}"
    try:
        page = urllib.request.urlopen(base + "/", timeout=10).read().decode("utf-8", "replace")
        try:
            urllib.request.urlopen(base + "/api/state", timeout=10)
            locked = False
        except urllib.error.HTTPError as exc:
            locked = exc.code == 401
        ok = "Radio OS" in page and locked
        print("webpagina", "ok" if ok else "FOUT", f"(pagina {len(page)} tekens, beveiligd={locked})", flush=True)
    except Exception as exc:  # noqa: BLE001
        print("webpagina FOUT:", exc, flush=True)


qmp("qmp_capabilities")
for at, path in ([(early, early_shot)] if early else []) + [(late, shot)]:
    if path == shot:
        # ruim een minuut voor het einde: Linux schrijft het logboek pas na zo'n 30 s naar de schijf
        time.sleep(max(0.0, at - 75 - (time.monotonic() - t0)))
        touch(0.97, 0.03)
        web_check(int(os.environ.get("WEB_PORT", "8080")))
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
