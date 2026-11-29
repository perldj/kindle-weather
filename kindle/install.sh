#!/bin/bash
# Copy the weather dashboard onto a Kindle plugged into this Mac over USB.
# Usage: kindle/install.sh [/Volumes/Kindle]
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
KINDLE="${1:-/Volumes/Kindle}"
KD_URL="https://github.com/pascalw/kindle-dash/releases/download/v1.0.0-beta.4/kindle-dash-v1.0.0-beta.4.tgz"
KD_SHA256="3bdf2626dd94bc9636e54ae159f193379aea257a4c39f4b3a91d5f395fa76889"

if [ ! -d "$KINDLE/documents" ]; then
  echo "No Kindle found at $KINDLE. Plug it in (or pass its mount path)." >&2
  exit 1
fi

# 1. Helper programs from the kindle-dash release:
#    xh (modern HTTPS downloader) and next-wakeup (cron-style scheduler).
BIN="$HERE/weather-dash/bin"
if [ ! -f "$BIN/xh" ] || [ ! -f "$BIN/next-wakeup" ]; then
  echo "Downloading the kindle-dash helper programs..."
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  curl -fsSL -o "$tmp/kindle-dash.tgz" "$KD_URL"
  echo "$KD_SHA256  $tmp/kindle-dash.tgz" | shasum -a 256 -c - >/dev/null
  tar -xzf "$tmp/kindle-dash.tgz" -C "$tmp" ./xh ./next-wakeup
  mkdir -p "$BIN"
  cp "$tmp/xh" "$tmp/next-wakeup" "$BIN/"
fi

# 2. Copy everything over. COPYFILE_DISABLE plus the cleanup below stop macOS
#    leaving "._" metadata files, which the Kindle would list as broken books.
export COPYFILE_DISABLE=1
DEST="$KINDLE/weather-dash"
mkdir -p "$DEST/bin" "$DEST/logs"
cp "$HERE/weather-dash/dash.sh" "$HERE/weather-dash/NOTICE.txt" "$DEST/"
cp "$BIN/xh" "$BIN/next-wakeup" "$DEST/bin/"
if [ -f "$DEST/config.sh" ] && ! cmp -s "$HERE/weather-dash/config.sh" "$DEST/config.sh"; then
  echo "Kept the config.sh already on the Kindle (it differs from the repo copy)."
  echo "Delete Kindle/weather-dash/config.sh and run this again to replace it."
else
  cp "$HERE/weather-dash/config.sh" "$DEST/"
fi
# The Lambda address with its secret key, written by aws/deploy.py (kept out of git).
if [ -f "$HERE/weather-dash/config.local.sh" ]; then
  cp "$HERE/weather-dash/config.local.sh" "$DEST/"
fi
cp "$HERE/documents/Weather Dashboard.sh" "$HERE/documents/Weather Dashboard - Test.sh" "$KINDLE/documents/"

for f in "$DEST" "$KINDLE/documents/Weather Dashboard.sh" "$KINDLE/documents/Weather Dashboard - Test.sh"; do
  xattr -rc "$f" 2>/dev/null || true
done
find "$DEST" -name '._*' -delete
rm -f "$KINDLE/._weather-dash" "$KINDLE/documents/._Weather Dashboard.sh" "$KINDLE/documents/._Weather Dashboard - Test.sh"
sync

echo "Installed to $KINDLE. Eject the Kindle before unplugging it."
