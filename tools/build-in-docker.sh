#!/bin/bash
# Bouwt Radio OS in een Debian-container. Werkt op elke Linux-pc met Docker
# (en op Windows via WSL2 + Docker Desktop).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="${DIST:-trixie}"
docker run --rm --privileged \
    -e DIST="$DIST" \
    -v "$ROOT":/src -w /src \
    "debian:$DIST" bash -c '
        set -e
        apt-get update
        DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
            live-build debootstrap xorriso squashfs-tools isolinux syslinux-common \
            grub-efi-amd64-bin grub-pc-bin mtools dosfstools cpio ca-certificates
        BUILD_DIR=/tmp/radio-build ./build.sh
        chown -R '"$(id -u):$(id -g)"' out
    '
