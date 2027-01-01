#!/bin/sh
# Zeichnet kopf*.png, teilen.png und laden*.png neu, mit Chromium. Archivo und Inter müssen installiert sein.
# Aufruf: bilder/quelle/zeichne.sh
set -e
cd "$(dirname "$0")"
chrom=$(command -v chromium || command -v google-chrome)
bild() {  # Anker, Ziel, Breite, Höhe
  "$chrom" --headless --disable-gpu --hide-scrollbars --force-device-scale-factor=2 --default-background-color=00000000 \
    --virtual-time-budget=2000 --window-size="$3,$4" --screenshot="$PWD/../$2" "file://$PWD/kopf.html#$1" 2>/dev/null
}
bild kopf-de kopf.png 1200 600
bild kopf-en kopf-en.png 1200 600
bild teilen-en teilen.png 1200 600
bild knopf-de laden.png 340 60
bild knopf-en laden-en.png 300 60
