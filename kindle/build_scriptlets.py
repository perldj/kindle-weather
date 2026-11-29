#!/usr/bin/env python3
"""Generate the Kindle library entries ("scriptlets") with cover art.

A jailbroken Kindle lists every .sh file in its documents folder as a book;
tapping it runs the script. This writes two of them into kindle/documents/:
  Weather Dashboard.sh         starts the dashboard
  Weather Dashboard - Test.sh  checks Wi-Fi, download and tools, shows results
Run it again after editing the script bodies below.
"""
import base64
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import render  # noqa: E402  (reuses the dashboard's icons and fonts)


def cover(title: str, subtitle: str, icon: str) -> str:
    c = render.Canvas(360, 480)
    c.icon(icon, 60, 50, 240)
    c.text(180, 370, title, 48, bold=True, anchor="ms")
    c.text(180, 420, subtitle, 30, fill=render.DARK, anchor="ms")
    buf = io.BytesIO()
    c.finish().save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


START = """#!/bin/sh
# Name: Weather Dashboard
# Author: kindle-weather
# Icon: {icon}
# DontUseFBInk

# Starts the weather dashboard in the background and returns immediately.
# To get the normal Kindle back: hold the power button ~30 s until it restarts.
DIR=/mnt/us/weather-dash
mkdir -p "$DIR/logs"
if command -v setsid >/dev/null 2>&1; then
  setsid sh "$DIR/dash.sh" >>"$DIR/logs/dash.log" 2>&1 </dev/null &
else
  nohup sh "$DIR/dash.sh" >>"$DIR/logs/dash.log" 2>&1 </dev/null &
fi
"""

TEST = """#!/bin/sh
# Name: Weather Dashboard - Test
# Author: kindle-weather
# Icon: {icon}

# Checks everything the dashboard needs and prints the results on screen
# (and to weather-dash/logs/test.log). Safe to run any time.
DIR=/mnt/us/weather-dash
OUT="$DIR/logs/test.log"
mkdir -p "$DIR/logs"
[ -f "$DIR/config.sh" ] && . "$DIR/config.sh"
problems=0
say() {{ echo "$*"; echo "$*" >>"$OUT"; }}
bad() {{ say "PROBLEM: $*"; problems=$((problems + 1)); }}

echo "=== $(date) ===" >>"$OUT"
say "Weather dashboard self-test"
say ""

[ -f "$DIR/dash.sh" ] || bad "weather-dash folder is missing - copy it again"

year=$(date -u +%Y)
say "Clock: $(date -u '+%Y-%m-%d %H:%M') UTC"
[ "$year" -ge 2025 ] || bad "the Kindle's clock is wrong (breaks HTTPS) - connect to Wi-Fi and restart it"

state=$(lipc-get-prop com.lab126.wifid cmState 2>/dev/null)
say "Wi-Fi: ${{state:-unknown}}"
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
  hour=${{t%??}}
  minute=${{t#"$hour"}}
  if [ "$minute" -ge 30 ]; then slot="${{hour}}30"; else slot="${{hour}}00"; fi
  got=""
  for url in $IMAGE_URLS; do
    case "$url" in
      */weather.png) tries="${{url%weather.png}}slots/$slot.png $url" ;;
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
"""


def main() -> None:
    out = HERE / "documents"
    out.mkdir(exist_ok=True)
    files = {
        "Weather Dashboard.sh": START.format(icon=cover("Weather", "Tap to start", "partly-day")),
        "Weather Dashboard - Test.sh": TEST.format(icon=cover("Weather", "Self-test", "cloudy")),
    }
    for name, body in files.items():
        (out / name).write_text(body, newline="\n")
        print(f"wrote {out / name} ({len(body)} bytes)")


if __name__ == "__main__":
    main()
