#!/bin/bash
# Snelle schermtest zonder ISO: draait de radio-app in cage (headless) met de pakketten van
# Debian 13 en controleert met grim of hij echt iets op het scherm zet.
# Gebruik (in een debian:trixie-container, als root):  tools/screen-test.sh [uitvoermap]
set -u
OUT=${1:-/tmp/screen-test}
SRC=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$OUT" && chmod 755 "$OUT"

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends cage grim python3 python3-pygame python3-pil \
  fonts-dejavu-core mpv libgl1-mesa-dri libegl-mesa0 libgles2 >/dev/null 2>&1
dpkg-query -W -f '${Package} ${Version}\n' cage libsdl2-2.0-0 libdecor-0-0 python3-pygame libwlroots-0.18 \
  libwlroots-0.19 2>/dev/null > "$OUT/versions.txt"

useradd -m tester 2>/dev/null || true
run_variant() {
  local name=$1 env=$2
  local dir="$OUT/$name" rt="/tmp/rt-$name"
  rm -rf "$rt" && mkdir -p "$dir" "$rt" && chown tester "$rt" "$dir" && chmod 700 "$rt"
  su tester -s /bin/bash -c "
    export XDG_RUNTIME_DIR=$rt XDG_CACHE_HOME=$dir/cache XDG_CONFIG_HOME=$dir/config
    export WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 SDL_VIDEODRIVER=wayland
    export PYGAME_HIDE_SUPPORT_PROMPT=1 RADIO_NO_INSTALLER=1 $env
    timeout 40 cage -- python3 $SRC/app/radio.py > $dir/cage.log 2>&1 &
    sleep 28
    WAYLAND_DISPLAY=wayland-0 grim $dir/grim.png 2>> $dir/cage.log
    wait
  "
  {
    echo "== $name ($env)"
    python3 "$SRC/tools/check-screenshot.py" "$dir/grim.png" 2>&1 | grep -E "scherm|RESULTAAT" | sed 's/^/grim: /'
    [ -f "$dir/cache/radio-os/app.png" ] &&
      python3 "$SRC/tools/check-screenshot.py" "$dir/cache/radio-os/app.png" 2>&1 | grep -E "RESULTAAT" | sed 's/^/app.png: /'
    grep -v "avx2\|^$" "$dir/cage.log" | tail -8
    cut -c25- "$dir/cache/radio-os/radio.log" 2>/dev/null | tail -6
    head -30 "$dir/cache/radio-os/hang.txt" 2>/dev/null
  } >> "$OUT/summary.txt"
}

: > "$OUT/summary.txt"
cat "$OUT/versions.txt" >> "$OUT/summary.txt"
run_variant radio ""
cat "$OUT/summary.txt"
grep -q "^grim: RESULTAAT: radio-app zichtbaar" "$OUT/summary.txt"
