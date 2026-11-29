#!/bin/sh
# Weather dashboard for a jailbroken Kindle Voyage.
#
# Takes over the screen, then loops forever: turn Wi-Fi on, download the
# dashboard PNG, draw it with a full e-ink refresh, then deep-sleep until the
# next scheduled refresh (the clock chip's alarm wakes the Kindle up again).
#
# Started by the "Weather Dashboard" item in the Kindle library. To get the
# normal Kindle back, hold the power button for about 30 seconds until it
# restarts; the dashboard does not start again by itself.
#
# Based on kindle-dash by Pascal Widdershoven (MIT) and the Kindle Voyage
# sleep/wake approach of kindle-voyage-weather by Cameron McKay (MIT).

DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$DIR/logs/dash.log"
PNG=/tmp/weather-dash.png
export PATH="/var/local/kmc/bin:/mnt/us/libkh/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

# Defaults; config.sh overrides them.
IMAGE_URLS=""
REFRESH_SCHEDULE="22,52 * * * *"
TIMEZONE="Australia/Adelaide"
POWER_MODE="sleep"
FULL_REFRESH=1
LOW_BATTERY_PERCENT=20
RETRY_MINUTES=5
WIFI_TIMEOUT=60
# shellcheck source=config.sh
[ -f "$DIR/config.sh" ] && . "$DIR/config.sh"

mkdir -p "$DIR/logs"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >>"$LOG"; }

rotate_log() {
  if [ -f "$LOG" ] && [ "$(wc -c <"$LOG")" -gt 262144 ]; then
    mv -f "$LOG" "$LOG.1"
  fi
}

# ---------------------------------------------------------------- screen

FBINK="${FBINK:-}" # can be preset (used for testing off-device)
for f in /var/local/kmc/bin/fbink /mnt/us/libkh/bin/fbink /usr/bin/fbink /mnt/us/usbnet/bin/fbink; do
  if [ -z "$FBINK" ] && [ -x "$f" ]; then
    FBINK="$f"
  fi
done

show_image() {
  if [ -n "$FBINK" ]; then
    # Clear to white with a flash first: removes e-ink ghosting from the last image.
    [ "$FULL_REFRESH" = 1 ] && "$FBINK" -q -k -f -W GC16 -w >/dev/null 2>&1
    "$FBINK" -q -g file="$1",w=-2,h=-2 -f -W GC16 >/dev/null 2>&1 && return 0
    log "fbink could not draw the image, trying eips"
  fi
  [ "$FULL_REFRESH" = 1 ] && eips -c >/dev/null 2>&1
  eips -f -g "$1" >/dev/null 2>&1
}

# One short line in the bottom-left corner (the image leaves that space blank).
show_status() {
  log "Status: $*"
  [ -n "$FBINK" ] && "$FBINK" -q -S 3 -x 2 -y -1 "$*" >/dev/null 2>&1
}

show_message() {
  log "$*"
  if [ -n "$FBINK" ]; then
    "$FBINK" -q -c -m -M "$*" >/dev/null 2>&1
  else
    eips -c >/dev/null 2>&1
    eips 2 20 "$*" >/dev/null 2>&1
  fi
}

# ---------------------------------------------------------------- Wi-Fi

wifi_on() { lipc-set-prop com.lab126.cmd wirelessEnable 1 >/dev/null 2>&1; }
wifi_off() { lipc-set-prop com.lab126.cmd wirelessEnable 0 >/dev/null 2>&1; }
wifi_state() { lipc-get-prop com.lab126.wifid cmState 2>/dev/null; }

wait_for_wifi() {
  i=0
  while [ "$i" -lt "$WIFI_TIMEOUT" ]; do
    if wifi_state | grep -q CONNECTED; then
      log "Wi-Fi connected after ${i}s"
      return 0
    fi
    # Escalate gently if the connection doesn't come back by itself.
    case "$i" in
      3) wpa_cli -i wlan0 reassociate >/dev/null 2>&1 ;;
      15)
        wpa_cli -i wlan0 disconnect >/dev/null 2>&1
        sleep 1
        wpa_cli -i wlan0 reconnect >/dev/null 2>&1
        ;;
      30)
        lipc-set-prop com.lab126.wifid enable 0 >/dev/null 2>&1
        sleep 2
        lipc-set-prop com.lab126.wifid enable 1 >/dev/null 2>&1
        ;;
    esac
    sleep 1
    i=$((i + 1))
  done
  log "Wi-Fi not connected after ${WIFI_TIMEOUT}s (state: $(wifi_state))"
  return 1
}

# ---------------------------------------------------------------- download

XH="$DIR/bin/xh"
NEXT_WAKEUP="$DIR/bin/next-wakeup"

# The helper programs normally run straight from the USB storage; if that
# storage doesn't allow running programs, run copies from RAM instead.
prepare_bins() {
  if ! "$XH" --version >/dev/null 2>&1; then
    mkdir -p /tmp/weather-dash-bin
    cp -f "$DIR/bin/xh" "$DIR/bin/next-wakeup" /tmp/weather-dash-bin/ 2>/dev/null
    chmod 755 /tmp/weather-dash-bin/* 2>/dev/null
    XH=/tmp/weather-dash-bin/xh
    NEXT_WAKEUP=/tmp/weather-dash-bin/next-wakeup
  fi
  if ! "$XH" --version >/dev/null 2>&1; then
    log "xh cannot run; falling back to the Kindle's own curl"
    XH=""
  fi
}

valid_png() {
  [ -f "$1" ] && [ "$(wc -c <"$1")" -gt 2000 ] && [ "$(head -c 4 "$1" | tail -c 3)" = "PNG" ]
}

# The server pre-renders an image for every half hour of the next 24 hours,
# named by the slot's start in UTC: slots/YYYYMMDD-HHMM.png (HHMM = ..00 or ..30).
slot_name() {
  t=$(date -u +%Y%m%d-%H%M)
  hour=${t%??}
  minute=${t#"$hour"}
  if [ "$minute" -ge 30 ]; then echo "${hour}30"; else echo "${hour}00"; fi
}

# Download $1 into $PNG, trying up to $2 times. Returns 0 on a valid PNG.
fetch_url() {
  attempt=1
  while :; do
    rm -f "$PNG.part"
    if [ -n "$XH" ]; then
      "$XH" -q -I -d -F --timeout 30 -o "$PNG.part" get "$1" >>"$LOG" 2>&1
    else
      curl -fsSL --max-time 60 -o "$PNG.part" "$1" >>"$LOG" 2>&1
    fi
    rc=$?
    if valid_png "$PNG.part"; then
      mv -f "$PNG.part" "$PNG"
      log "Downloaded $(($(wc -c <"$PNG"))) bytes from $1"
      return 0
    fi
    log "Download attempt $attempt from $1 failed (exit $rc)"
    # xh exits 4 and curl -f exits 22 on HTTP 4xx (e.g. not found): retrying won't help.
    if [ "$rc" = 4 ] || [ "$rc" = 22 ] || [ "$attempt" -ge "$2" ]; then
      rm -f "$PNG.part"
      return 1
    fi
    attempt=$((attempt + 1))
    sleep 5
  done
}

fetch_image() {
  slot=$(slot_name)
  for url in $IMAGE_URLS; do
    case "$url" in
      */weather.png) fetch_url "${url%weather.png}slots/$slot.png" 1 && return 0 ;;
    esac
    # No image for this half hour (the server hasn't run for a day): use the latest one.
    fetch_url "$url" 3 && return 0
  done
  return 1
}

# ---------------------------------------------------------------- power

battery_level() {
  b=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)
  case "$b" in
    '' | *[!0-9]*) b=$(gasgauge-info -c 2>/dev/null | tr -dc '0-9') ;;
  esac
  echo "$b"
}

seconds_until_next() {
  s=$("$NEXT_WAKEUP" --schedule="$REFRESH_SCHEDULE" --timezone="$TIMEZONE" 2>>"$LOG")
  case "$s" in
    '' | *[!0-9]*) s=1800 ;; # scheduler unavailable: every 30 minutes
  esac
  echo "$s"
}

RTC_DEV=/dev/rtc1 # the Voyage's wake-capable clock
[ -e "$RTC_DEV" ] || RTC_DEV=/dev/rtc0

# Suspend to RAM until `$1` seconds from now. If suspending fails or the
# Kindle wakes early (e.g. the power button), go back to sleep; after a few
# failed tries, just wait awake so the dashboard keeps updating regardless.
deep_sleep() {
  target=$(($(date +%s) + $1))
  tries=0
  while :; do
    remaining=$((target - $(date +%s)))
    if [ "$remaining" -le 30 ]; then
      [ "$remaining" -gt 0 ] && sleep "$remaining"
      return 0
    fi
    if [ "$tries" -ge 3 ] || ! rtcwake -d "$RTC_DEV" -m no -s "$remaining" >/dev/null 2>&1; then
      log "Deep sleep unavailable, waiting ${remaining}s awake"
      sleep "$remaining"
      return 0
    fi
    tries=$((tries + 1))
    sync
    t0=$(date +%s)
    echo mem >/sys/power/state 2>/dev/null
    log "Resumed after $(($(date +%s) - t0))s of ${remaining}s planned"
  done
}

# ---------------------------------------------------------------- main

take_over_screen() {
  # We were launched from the Kindle UI; don't die when it shuts down.
  trap '' TERM HUP
  # Stop the UI (but not powerd/wifid, which we still need).
  for job in lab126_gui otaupd phd tmd x todo mcsd; do
    stop "$job" >/dev/null 2>&1
  done
  sleep 2
  lipc-set-prop com.lab126.powerd preventScreenSaver 1 >/dev/null 2>&1
  echo powersave >/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null
  touch /mnt/us/WIFI_NO_NET_PROBE # skip Amazon's connectivity check
}

# Returns 0 if the screen shows fresh weather.
refresh() {
  ok=1
  problem=""
  wifi_on
  if ! wait_for_wifi; then
    problem="No Wi-Fi - retrying"
  elif ! fetch_image; then
    problem="Download failed"
  else
    show_image "$PNG"
    log "Screen updated"
    ok=0
  fi
  # Keep status lines to 21 characters or fewer, or they run into the image's footer text.
  status="$problem"
  level=$(battery_level)
  if [ -n "$level" ]; then
    log "Battery ${level}%"
    charging=$(lipc-get-prop com.lab126.powerd isCharging 2>/dev/null)
    if [ -z "$status" ] && [ "$level" -le "$LOW_BATTERY_PERCENT" ] && [ "$charging" != 1 ]; then
      status="Low battery ${level}%"
    fi
  fi
  [ -n "$status" ] && show_status "$status"
  [ "$POWER_MODE" = sleep ] && wifi_off
  return "$ok"
}

main() {
  rotate_log
  log "=== Starting (power mode: $POWER_MODE, schedule: '$REFRESH_SCHEDULE' $TIMEZONE)"
  if [ -z "$IMAGE_URLS" ]; then
    show_message "Weather dashboard: IMAGE_URLS is not set in config.sh"
    exit 1
  fi
  prepare_bins
  take_over_screen
  show_message "Starting weather dashboard..."
  while :; do
    rotate_log
    if refresh; then
      wait=$(seconds_until_next)
    else
      wait=$(seconds_until_next)
      retry=$((RETRY_MINUTES * 60))
      [ "$wait" -gt "$retry" ] && wait=$retry
    fi
    log "Next refresh in ${wait}s"
    if [ "$POWER_MODE" = sleep ]; then
      deep_sleep "$wait"
    else
      sleep "$wait"
    fi
  done
}

main
