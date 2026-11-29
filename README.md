# Kindle weather dashboard

Turns a jailbroken Kindle Voyage into an always-on e-ink weather display.

![Example dashboard](https://perldj.github.io/kindle-weather/weather.png)

## How it works

```
GitHub Actions (~every 30 min)              Kindle (every 30 min)
render.py: Open-Meteo forecast       --->   weather-dash/dash.sh: wake, Wi-Fi on,
  -> weather.png (latest)                   download this half hour's image,
  -> slots/: one image per half hour        full e-ink redraw, Wi-Fi off,
     for the next 24 hours                  deep sleep until next time
  -> gh-pages branch (GitHub Pages)
```

- **Server side** ([render.py](render.py), [render.yml](.github/workflows/render.yml)): fetches the forecast from [Open-Meteo](https://open-meteo.com) (free, no API key) and draws the dashboard at the Voyage's exact resolution in its 16 gray levels. Nothing has to run at home.
- **Why the slots:** GitHub delays or skips scheduled runs when it's busy, sometimes for hours. So each run also pre-renders one image per half hour for the next 24 hours (`slots/YYYYMMDD-HHMM.png`, named by the slot's start in UTC), and the Kindle downloads the one for the current half hour. The screen stays right even when runs are far apart, and the footer's *Updated* time shows how old the forecast is. If there's no image for the current half hour, the Kindle uses <https://perldj.github.io/kindle-weather/weather.png>.
- **Kindle side** ([kindle/](kindle/)): a shell loop that takes over the screen, fetches the image on a cron schedule, draws it with FBInk, and suspends to RAM between refreshes, using the clock chip's alarm to wake up.

## Setup

1. **Jailbreak the Kindle** (firmware 5.13.6 → [WinterBreak2](https://kindlemodding.org/jailbreaking/WinterBreak2/)). Copy the `winterbreak2` folder to the Kindle, eject, connect to Wi-Fi, open the Experimental Browser, go to the WinterBreak2 page, and tap *Jailbreak*. The Kindle restarts when it's done.
2. **Install the dashboard files** with the Kindle plugged in: `kindle/install.sh`. Then eject the Kindle.
3. On the Kindle, open **Weather Dashboard - Test** in the library. It checks Wi-Fi, the download, and the tools.
4. Open **Weather Dashboard**. The Kindle interface goes away and the weather appears.

**To get the normal Kindle back**, hold the power button for about 30 seconds until it restarts. The dashboard doesn't start again by itself.

## Configuration

**Location and units** are GitHub Actions variables (*Settings → Secrets and variables → Actions → Variables*). All are optional:

| Variable | Default | Notes |
|---|---|---|
| `LATITUDE`, `LONGITUDE` | Adelaide CBD | decimal degrees |
| `PLACE_NAME` | `Adelaide` | shown in the header |
| `TIMEZONE` | `Australia/Adelaide` | IANA name |
| `UNITS` | `metric` | or `imperial` |
| `CLOCK` | `12h` | or `24h` |
| `ROTATE` | `0` | `180` if the Kindle hangs upside down |

After changing a variable, run the workflow (*Actions → Render weather image → Run workflow*) or wait up to 30 minutes.

**Refresh schedule and power** are set in `weather-dash/config.sh` on the Kindle: `REFRESH_SCHEDULE`, `POWER_MODE` (`sleep` or `awake`), and others. Edit it over USB, then restart the dashboard.

## Troubleshooting

- Logs are in `weather-dash/logs/` on the Kindle (`dash.log` and `test.log`).
- If the bottom-left corner says *No Wi-Fi - retrying* or *Download failed*, check Wi-Fi. The Voyage only uses 2.4 GHz networks. The dashboard retries every 5 minutes.
- If the footer's *Updated* time is many hours old, GitHub hasn't run the workflow in that time. Start a run by hand under *Actions → Render weather image → Run workflow*.
- If the Kindle stops waking up on its own, set `POWER_MODE="awake"` in `config.sh` and keep it on a charger.

## Local development

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python render.py --out weather.png        # live data
.venv/bin/python render.py --icons --out icons.png  # icon sheet
.venv/bin/python kindle/build_scriptlets.py         # regenerate the library entries
```

## Credits

- Kindle loop adapted from [kindle-dash](https://github.com/pascalw/kindle-dash) (MIT), which also supplies the `xh` and `next-wakeup` binaries.
- Voyage sleep/wake and Wi-Fi handling follow [kindle-voyage-weather](https://github.com/cdmckay/kindle-voyage-weather) (MIT).
- Jailbreak and scriptlets by [KindleModding](https://kindlemodding.org). Weather data from [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
- Font: [Inter](https://github.com/rsms/inter) (SIL OFL 1.1, see [fonts/OFL.txt](fonts/OFL.txt)).
