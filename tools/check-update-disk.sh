#!/bin/bash
# Controleert na de opstarttest 'bijwerken' of de klaargezette update is uitgevoerd en
# de opslagpartitie (instellingen) bewaard is.  Gebruik: sudo tools/check-update-disk.sh <schijf.img>
set -u
IMG=${1:?schijf}
START=$((4 * 1024 * 1024 * 1024 / 512))
MNT=$(mktemp -d)
fails=0
bad() { echo "FOUT: $*"; fails=$((fails + 1)); }

sfdisk -d "$IMG"
sfdisk -d "$IMG" | grep -q "start= *$START, .*type=83" || bad "opslagpartitie staat niet meer in de partitietabel"
sfdisk -d "$IMG" | grep -q "type=ef" || bad "EFI-partitie van het nieuwe image ontbreekt"
if head -c $((START * 512)) "$IMG" | grep -qa "autosuspend=-1 toram"; then
    bad "'toram' staat nog in de opstartopties"
fi

mount -t ext4 -o loop,ro,noload,offset=$((START * 512)) "$IMG" "$MNT" || { bad "opslagpartitie niet te koppelen"; exit 1; }
trap 'umount "$MNT"; rmdir "$MNT"' EXIT
echo "== radio-os-update/"
ls -la "$MNT/radio-os-update" 2>&1
echo "== log"
cat "$MNT/radio-os-update/log" 2>&1
grep -q "ok=1" "$MNT/radio-os-update/log" 2>/dev/null || bad "update niet (geslaagd) uitgevoerd"
[ -e "$MNT/radio-os-update/ready" ] && bad "'ready' is niet opgeruimd"
[ -e "$MNT/radio-os-update/radio-os.iso" ] && bad "het update-image is niet opgeruimd"
[ "$(cat "$MNT/home/rw/update-test.txt" 2>/dev/null)" = "blijft bewaard" ] || bad "testbestand op de opslagpartitie is weg"
grep -q "/var/lib/bluetooth" "$MNT/persistence.conf" || bad "persistence.conf niet bijgewerkt (eerste start na update niet gelukt?)"

if [ "$fails" -gt 0 ]; then
    echo "::error title=Opstarttest bijwerken::$fails controle(s) mislukt"
    exit 1
fi
echo "Bijwerken gelukt, instellingen bewaard."
