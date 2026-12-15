#!/bin/bash
# Bouwt librespot (Spotify Connect-ontvanger) in een Debian-container en zet het programma in
# live/includes.chroot/usr/lib/radio-os/librespot, zodat build.sh het in het systeem opneemt.
# Gebouwd in dezelfde Debian-versie als het systeem, zodat de bibliotheken passen.
#   LIBRESPOT_CACHE=<map>  hergebruik een eerder gebouwd programma (CI-cache)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="${DIST:-trixie}"
VERSION="${LIBRESPOT_VERSION:-0.8.0}"
FEATURES="pulseaudio-backend,with-libmdns,rustls-tls-webpki-roots"
OUT="$ROOT/live/includes.chroot/usr/lib/radio-os/librespot"
CACHE="${LIBRESPOT_CACHE:-$ROOT/build/librespot}"

if [ -x "$CACHE/librespot-$VERSION" ]; then
    echo "librespot $VERSION uit de cache"
else
    mkdir -p "$CACHE"
    docker run --rm -v "$CACHE":/out "debian:$DIST" bash -c '
        set -e
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            ca-certificates curl build-essential pkg-config libpulse-dev
        curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
        . "$HOME/.cargo/env"
        cargo install librespot --version '"$VERSION"' --locked --root /tmp/ls \
            --no-default-features --features '"$FEATURES"'
        strip /tmp/ls/bin/librespot
        install -m 755 /tmp/ls/bin/librespot /out/librespot-'"$VERSION"'
        chown '"$(id -u):$(id -g)"' /out/librespot-'"$VERSION"'
    '
fi
install -m 755 "$CACHE/librespot-$VERSION" "$OUT"
ls -l "$OUT"
