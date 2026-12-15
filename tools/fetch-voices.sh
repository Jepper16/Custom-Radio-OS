#!/bin/bash
# Haalt Piper (neurale tekst-naar-spraak, draait op de radio zelf) en de Nederlandse stemmen voor de
# AI-radio op en zet ze in live/includes.chroot/usr/lib/radio-os/{piper,voices}, zodat build.sh ze
# meeneemt. Alles wordt gecontroleerd met een vaste sha256.
#   VOICES_CACHE=<map>  hergebruik eerder gedownloade bestanden (CI-cache)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CACHE="${VOICES_CACHE:-$ROOT/build/voices}"
DEST="$ROOT/live/includes.chroot/usr/lib/radio-os"
HF=https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/nl

# naam | adres | sha256
FILES="
piper_linux_x86_64.tar.gz|https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz|a50cb45f355b7af1f6d758c1b360717877ba0a398cc8cbe6d2a7a3a26e225992
nl_NL-ronnie-medium.onnx|$HF/nl_NL/ronnie/medium/nl_NL-ronnie-medium.onnx|ac9aba346d2088ed1ddea646a843ef97dc8e1514cc75e969c90a0c843bb5cbf5
nl_NL-ronnie-medium.onnx.json|$HF/nl_NL/ronnie/medium/nl_NL-ronnie-medium.onnx.json|4329a4deb198d119b7f7364173e388afb8efec9eca10e849f9394aa1a92bb7bc
nl_BE-nathalie-medium.onnx|$HF/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx|49cf48023861f9fd42e13a8632f068fee67d1ce244a6ee38f29595afbf0a6be4
nl_BE-nathalie-medium.onnx.json|$HF/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json|4704af2736022e910a3f32672480d5530dd39da5c2bcc079f315f604166ff0de
"

mkdir -p "$CACHE"
for line in $FILES; do
    IFS='|' read -r name url sum <<< "$line"
    f="$CACHE/$name"
    if ! echo "$sum  $f" | sha256sum -c --quiet 2>/dev/null; then
        echo "downloaden: $name"
        curl -fsSL --retry 3 -o "$f.tmp" "$url"
        echo "$sum  $f.tmp" | sha256sum -c --quiet || { echo "controle mislukt: $name"; exit 1; }
        mv "$f.tmp" "$f"
    fi
done

rm -rf "$DEST/piper" "$DEST/voices"
mkdir -p "$DEST/voices"
tar -xzf "$CACHE/piper_linux_x86_64.tar.gz" -C "$DEST"
cp "$CACHE"/*.onnx "$CACHE"/*.onnx.json "$DEST/voices/"
echo "Piper en stemmen klaar:"
ls -l "$DEST/piper/piper" "$DEST/voices"
