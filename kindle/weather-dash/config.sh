# Weather dashboard settings.
# To change them: plug the Kindle into your computer and edit
# Kindle/weather-dash/config.sh, then restart the dashboard.

# Where to download the dashboard image from (tried in order).
IMAGE_URLS="https://perldj.github.io/kindle-weather/weather.png https://raw.githubusercontent.com/perldj/kindle-weather/gh-pages/weather.png"

# When to refresh, in cron format (minute hour day month weekday), in TIMEZONE.
# The image is rebuilt online at about :07 and :37, so refresh a little after.
REFRESH_SCHEDULE="22,52 * * * *"
TIMEZONE="Australia/Adelaide"

# sleep: deep sleep with Wi-Fi off between refreshes (best for battery; fine on a charger too)
# awake: stay awake with Wi-Fi on (use this if deep sleep misbehaves; keep it plugged in)
POWER_MODE="sleep"

# 1 = flash the screen white before each redraw (cleanest image), 0 = don't.
FULL_REFRESH=1

# Show a warning in the bottom-left corner at or below this battery level.
LOW_BATTERY_PERCENT=20

# If an update fails (e.g. no Wi-Fi), try again after this many minutes.
RETRY_MINUTES=5
