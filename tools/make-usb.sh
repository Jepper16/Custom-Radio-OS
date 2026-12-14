#!/bin/bash
# Schrijft Radio OS naar een USB-stick (Linux). ALLES op de stick wordt gewist.
#
#   sudo tools/make-usb.sh out/radio-os-amd64.iso /dev/sdX
#
# Bij de eerste start maakt Radio OS zelf een opslagpartitie in de vrije
# ruimte van de stick (voor wifi-wachtwoorden en zenders) en herstart één keer.
set -euo pipefail

ISO="${1:-}"
DEV="${2:-}"
if [ -z "$ISO" ] || [ -z "$DEV" ]; then
    echo "Gebruik: sudo $0 <radio-os.iso> /dev/sdX" >&2
    echo; lsblk -d -o NAME,SIZE,TRAN,MODEL | grep -E 'usb|NAME' || true
    exit 1
fi
[ "$(id -u)" -eq 0 ] || { echo "Draai dit met sudo." >&2; exit 1; }
[ -f "$ISO" ] || { echo "ISO niet gevonden: $ISO" >&2; exit 1; }
[ -b "$DEV" ] || { echo "Geen schijf: $DEV" >&2; exit 1; }
[ "$(lsblk -dno TYPE "$DEV")" = "disk" ] || { echo "$DEV is geen hele schijf (gebruik bijv. /dev/sdb, niet /dev/sdb1)" >&2; exit 1; }
if [ "$(lsblk -dno TRAN "$DEV")" != "usb" ]; then
    echo "Let op: $DEV lijkt geen USB-stick te zijn!"
fi

lsblk -o NAME,SIZE,MODEL,MOUNTPOINT "$DEV"
read -r -p "ALLES op $DEV wordt gewist. Typ JA om door te gaan: " answer
[ "$answer" = "JA" ] || { echo "Afgebroken."; exit 1; }

for part in $(lsblk -lnpo NAME "$DEV" | tail -n +2); do
    umount "$part" 2>/dev/null || true
done
wipefs -a -f "$DEV" >/dev/null
dd if="$ISO" of="$DEV" bs=4M status=progress conv=fsync
sync
echo "Klaar. Steek de stick in het apparaat en start ervan op."
