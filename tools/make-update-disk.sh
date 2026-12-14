#!/bin/bash
# Maakt voor de opstarttest een 'geïnstalleerde' schijf met een klaargezette update:
# het image zonder 'toram' (zoals na installeren), een opslagpartitie op 4 GiB met een
# testbestand, en in radio-os-update/ hetzelfde image als nieuwe versie + 'ready'.
#
#   sudo tools/make-update-disk.sh out/radio-os-amd64.iso vm/disk.img
set -euo pipefail

ISO=${1:?image}
OUT=${2:?schijf}
START=$((4 * 1024 * 1024 * 1024 / 512))   # gelijk aan RESERVE in radio-storage

patch_toram() {
    python3 - "$1" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
new = data.replace(b"usbcore.autosuspend=-1 toram", b"usbcore.autosuspend=-1      ")
assert len(new) == len(data) and new != data, "toram niet gevonden"
open(sys.argv[1], "wb").write(new)
PY
}

cp "$ISO" "$OUT"
patch_toram "$OUT"
truncate -s 12G "$OUT"
echo "start=$START, type=L" | sfdisk --append --no-reread --no-tell-kernel "$OUT" >/dev/null

loop=$(losetup --show -f -o $((START * 512)) "$OUT")
mnt=$(mktemp -d)
trap 'umount "$mnt" 2>/dev/null || true; losetup -d "$loop"; rmdir "$mnt"' EXIT
mkfs.ext4 -q -F -L persistence "$loop"
mount "$loop" "$mnt"
printf '/home union\n/etc/NetworkManager/system-connections union\n' > "$mnt/persistence.conf"
mkdir -p "$mnt/home/rw" "$mnt/radio-os-update"
echo "blijft bewaard" > "$mnt/home/rw/update-test.txt"
cp "$ISO" "$mnt/radio-os-update/radio-os.iso"
patch_toram "$mnt/radio-os-update/radio-os.iso"
touch "$mnt/radio-os-update/ready"
sync
echo "Schijf klaar: $OUT (opslagpartitie op sector $START)"
sfdisk -d "$OUT"
