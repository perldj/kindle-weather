#!/bin/sh
# Name: Weather Dashboard - Test
# Author: kindle-weather
# Icon: data:image/png;base64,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

# Checks everything the dashboard needs and prints the results on screen
# (and to weather-dash/logs/test.log). Safe to run any time.
DIR=/mnt/us/weather-dash
OUT="$DIR/logs/test.log"
mkdir -p "$DIR/logs"
[ -f "$DIR/config.sh" ] && . "$DIR/config.sh"
problems=0
say() { echo "$*"; echo "$*" >>"$OUT"; }
bad() { say "PROBLEM: $*"; problems=$((problems + 1)); }

echo "=== $(date) ===" >>"$OUT"
say "Weather dashboard self-test"
say ""

[ -f "$DIR/dash.sh" ] || bad "weather-dash folder is missing - copy it again"

year=$(date -u +%Y)
say "Clock: $(date -u '+%Y-%m-%d %H:%M') UTC"
[ "$year" -ge 2025 ] || bad "the Kindle's clock is wrong (breaks HTTPS) - connect to Wi-Fi and restart it"

state=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
say "Wi-Fi: ${state:-unknown}"
echo "$state" | grep -q CONNECTED || bad "Wi-Fi is not connected - connect, then test again"
say "Battery: $(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)%"

# The helper programs: run from USB storage, or from RAM if that's not allowed.
BIN="$DIR/bin"
if ! "$BIN/xh" --version >/dev/null 2>&1; then
  mkdir -p /tmp/weather-dash-bin
  cp -f "$DIR/bin/xh" "$DIR/bin/next-wakeup" /tmp/weather-dash-bin/ 2>/dev/null
  chmod 755 /tmp/weather-dash-bin/* 2>/dev/null
  BIN=/tmp/weather-dash-bin
fi
if "$BIN/xh" --version >/dev/null 2>&1; then
  say "Downloader: OK"
  # Same choice as dash.sh: this half hour's image (UTC-named slot), else the latest.
  t=$(date -u +%Y%m%d-%H%M)
  hour=${t%??}
  minute=${t#"$hour"}
  if [ "$minute" -ge 30 ]; then slot="${hour}30"; else slot="${hour}00"; fi
  got=""
  for url in $IMAGE_URLS; do
    case "$url" in
      */weather.png) tries="${url%weather.png}slots/$slot.png $url" ;;
      *) tries="$url" ;;
    esac
    for u in $tries; do
      rm -f /tmp/wd-test.png
      if "$BIN/xh" -q -I -d -F --timeout 30 -o /tmp/wd-test.png get "$u" >>"$OUT" 2>&1 && [ -s /tmp/wd-test.png ]; then
        got="$u"
        break 2
      fi
      echo "failed: $u" >>"$OUT"
    done
  done
  case "$got" in
    */slots/*) say "Weather image: OK (this half hour)" ;;
    "") bad "could not download the weather image" ;;
    *) say "Weather image: OK (latest only, none for this half hour)" ;;
  esac
else
  bad "the downloader (bin/xh) can't run"
fi

secs=$("$BIN/next-wakeup" --schedule="$REFRESH_SCHEDULE" --timezone="$TIMEZONE" 2>>"$OUT")
case "$secs" in
  '' | *[!0-9]*) bad "the scheduler (bin/next-wakeup) can't run - will refresh every 30 min" ;;
  *) say "Scheduler: OK (next refresh in $((secs / 60)) min)" ;;
esac

if [ -x /var/local/kmc/bin/fbink ] || [ -x /mnt/us/libkh/bin/fbink ]; then
  say "Screen tool: OK"
else
  say "Screen tool: FBInk not found, will use eips"
fi
if [ -e /dev/rtc1 ] && command -v rtcwake >/dev/null 2>&1; then
  say "Wake alarm: OK"
else
  bad "no wake alarm - set POWER_MODE=awake in config.sh"
fi

say ""
if [ "$problems" -eq 0 ]; then
  say "All good! Open 'Weather Dashboard' to start."
else
  say "$problems problem(s). Details: weather-dash/logs/test.log"
fi
say "(This screen closes in 60 seconds.)"
sleep 60
