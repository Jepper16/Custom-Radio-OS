#!/bin/bash
# Bouwt librespot (Spotify Connect-ontvanger) in een Debian-container en zet het programma in
# live/includes.chroot/usr/lib/radio-os/librespot, zodat build.sh het in het systeem opneemt.
# Gebouwd in dezelfde Debian-versie als het systeem, zodat de bibliotheken passen.
#
# Versie: de dev-tak van librespot plus twee nog niet opgenomen verbeteringen voor
# https://github.com/librespot-org/librespot/issues/1649 (Spotify weigert audiosleutels, librespot
# springt dan in seconden door de hele wachtrij):
#   #1844  sleutels rustig aanvragen en na een weigering even wachten
#   #1799  stoppen bij een geweigerde sleutel in plaats van door te springen
# Alle commits staan vast (hash), zodat er alleen deze code in komt.
#   LIBRESPOT_CACHE=<map>  hergebruik een eerder gebouwd programma (CI-cache)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="${DIST:-trixie}"
REPO=https://github.com/librespot-org/librespot
BASE=15e02e86c72d96dd39d548e3749f00abe39ffdde              # dev, 7 nov 2026
PATCHES="1844:c4925182f54d2e00e2b9ab022111e2f510e34d9b 1799:75df44938741f8283748a357720a5f7a47b94cdf"
TAG="dev-${BASE:0:8}-pr1844-pr1799-2"
FEATURES="pulseaudio-backend,with-libmdns,rustls-tls-webpki-roots"
OUT="$ROOT/live/includes.chroot/usr/lib/radio-os/librespot"
CACHE="${LIBRESPOT_CACHE:-$ROOT/build/librespot}"

if [ -x "$CACHE/librespot-$TAG" ]; then
    echo "librespot $TAG uit de cache"
else
    mkdir -p "$CACHE"
    docker run --rm -v "$CACHE":/out "debian:$DIST" bash -c '
        set -euo pipefail
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            ca-certificates curl git build-essential pkg-config libpulse-dev
        curl -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
        . "$HOME/.cargo/env"
        git clone -q '"$REPO"' /tmp/ls
        cd /tmp/ls
        git checkout -q '"$BASE"'
        git config user.name build; git config user.email build@localhost
        for p in '"$PATCHES"'; do
            nr=${p%%:*}; sha=${p#*:}
            git fetch -q origin "pull/$nr/head"
            [ "$(git rev-parse FETCH_HEAD)" = "$sha" ] || { echo "PR $nr is veranderd"; exit 1; }
            if ! git merge -q --no-edit "$sha"; then
                # alleen CHANGELOG.md botst; de code zelf voegt zonder conflict samen
                [ "$(git diff --name-only --diff-filter=U)" = "CHANGELOG.md" ] || exit 1
                git checkout --ours CHANGELOG.md && git add CHANGELOG.md && git commit -q --no-edit
            fi
        done
        # #1844 geeft AesKey een foutcode mee; #1799 controleert nog op de vorm zonder code
        sed -i -e "s/Some(AudioKeyError::AesKey)/Some(AudioKeyError::AesKey(_))/" \
            -e "s/Error::unavailable(AudioKeyError::AesKey);/Error::unavailable(AudioKeyError::AesKey(1));/" \
            playback/src/player.rs
        grep -q "Some(AudioKeyError::AesKey(_))" playback/src/player.rs
        cargo build --release --locked --no-default-features --features '"$FEATURES"'
        strip target/release/librespot
        install -m 755 target/release/librespot /out/librespot-'"$TAG"'
        chown '"$(id -u):$(id -g)"' /out/librespot-'"$TAG"'
    '
fi
install -m 755 "$CACHE/librespot-$TAG" "$OUT"
ls -l "$OUT"
