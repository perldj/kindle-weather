# Kindle weather dashboard

Turns a jailbroken Kindle Voyage into an always-on e-ink weather display.

![Example dashboard](https://perldj.github.io/kindle-weather/weather.png)

## How it works

```
GitHub Actions (every 30 min)          Kindle (every 30 min)
render.py: Open-Meteo forecast   --->  weather-dash/dash.sh: wake, Wi-Fi on,
  -> 1072x1448 grayscale PNG           download PNG, full e-ink redraw,
  -> gh-pages branch (GitHub Pages)    Wi-Fi off, deep sleep until next time
```

- **Server side** ([render.py](render.py), [render.yml](.github/workflows/render.yml)): fetches the forecast from [Open-Meteo](https://open-meteo.com) (free, no API key) and draws the dashboard at the Voyage's exact resolution in its 16 gray levels. The workflow publishes it to <https://perldj.github.io/kindle-weather/weather.png>. Nothing has to run at home.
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

## Reliable scheduling

GitHub's own `schedule` trigger is best effort: when GitHub is busy, runs are delayed or dropped, and a dropped run sends no notification. Two optional add-ons make it dependable:

1. **External trigger.** The `workflow_dispatch` API isn't affected by schedule delays, so let a free external scheduler such as [cron-job.org](https://cron-job.org) start the workflow.
   - Create a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) with access to only this repository and the repository permission **Actions: Read and write**.
   - Add a cron job at minutes 7 and 37 of every hour that sends:
     ```
     POST https://api.github.com/repos/perldj/kindle-weather/actions/workflows/render.yml/dispatches
     Authorization: Bearer <token>
     Accept: application/vnd.github+json
     X-GitHub-Api-Version: 2022-11-28

     {"ref":"main"}
     ```
     A successful call returns HTTP 204, and a new run appears under *Actions*.
2. **Missed-run alert.** Create a check at a ping monitor such as [Healthchecks.io](https://healthchecks.io) (period 30 minutes, grace 1 hour). Save its ping URL as the repository secret `HEALTHCHECK_URL` (*Settings → Secrets and variables → Actions → Secrets*, or `gh secret set HEALTHCHECK_URL`). Each successful run pings it, and the monitor emails you when the pings stop.

## Troubleshooting

- Logs are in `weather-dash/logs/` on the Kindle (`dash.log` and `test.log`).
- If the bottom-left corner says *No Wi-Fi* or *Update failed*, check Wi-Fi. The Voyage only uses 2.4 GHz networks. The dashboard retries every 5 minutes.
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
