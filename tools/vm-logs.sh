#!/bin/bash
# Leest na een opstarttest de logboeken van de opslagpartitie op de virtuele stick en
# toont ze als meldingen in GitHub Actions.  Gebruik: tools/vm-logs.sh <stick.img> <naam>
set -u
IMG=$1
NAME=$2
MNT=/mnt/stick
HOME_RW=$MNT/home/rw/radio/.cache/radio-os

start=$(sfdisk -d "$IMG" | awk -F'[=,]' '/type=83/{gsub(/ /,"",$2); print $2}')
[ -n "$start" ] || { echo "geen opslagpartitie"; exit 0; }
sudo mkdir -p "$MNT"
# de VM is hard uitgezet: journal niet afspelen (noload), anders weigert de read-only mount
sudo mount -t ext4 -o loop,ro,noload,offset=$((start * 512)) "$IMG" "$MNT" || {
  echo "::warning title=Logboeken::kon opslagpartitie niet koppelen (start=$start)"; exit 0; }
trap 'sudo umount "$MNT"' EXIT

{
  echo "== session.log"; sudo tail -n 60 "$HOME_RW/session.log" 2>&1
  echo "== radio.log"; sudo tail -n 20 "$HOME_RW/radio.log" 2>&1
  echo "== aanraakscherm"; sudo grep -hE 'invoer:|aanraking' "$HOME_RW/radio.log" 2>&1
  echo "== stem"; sudo grep -h "stem-zelftest" "$HOME_RW/session.log" 2>&1
  echo "== spotify"; sudo grep -hiE 'spotify|librespot' "$HOME_RW/radio.log" 2>&1
  sudo tail -n 15 "$HOME_RW/spotify.log" 2>&1
  echo "== journal"
  sudo grep -iE 'radio|cage|wlr|getty|login|session|python|pygame|sdl|polkit|traceback|error|fail' \
    "$MNT/home/rw/.radio-os-log/journal.txt" 2>&1 | grep -v 'radio-os-log' | tail -n 80
  if sudo test -f "$HOME_RW/screen.png"; then
    sudo cp "$HOME_RW/screen.png" "screen-intern-$NAME.png"
    sudo chmod 644 "screen-intern-$NAME.png"
    echo "== schermafdruk binnen cage (grim)"
    python3 tools/check-screenshot.py "screen-intern-$NAME.png" | sed -n '1p;$p'
  fi
} > logs.txt 2>&1
cat logs.txt

# per onderdeel een aparte melding (lange meldingen worden afgekapt)
awk '/^== /{f=sprintf("part%02d.txt", ++n)} {print > f}' logs.txt
for part in part*.txt; do
  msg=$(sed -e 's/%/%25/g' -e 's/\r//g' "$part" | cut -c1-200 | tail -n 30 | awk '{printf "%s%%0A", $0}')
  echo "::warning title=Logboeken ($NAME) $(head -n1 "$part")::${msg}"
done
rm -f part*.txt
