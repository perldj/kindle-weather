# Kindle weather dashboard

Turns a jailbroken Kindle Voyage into an always-on e-ink weather display.

![Example dashboard](docs/example.png)

## How it works

```
Kindle (every 30 min)                        AWS Lambda (on request)
weather-dash/dash.sh: wake, Wi-Fi on,  --->  render.py: fetch the Open-Meteo forecast,
GET <function URL>?key=<secret>        <---  draw a 1072x1448 grayscale PNG, return it
full e-ink redraw, Wi-Fi off, deep sleep
```

- **Renderer** ([render.py](render.py)): fetches the forecast from [Open-Meteo](https://open-meteo.com) (free, no API key) and draws the dashboard at the Voyage's exact resolution in its 16 gray levels. It runs as an AWS Lambda function behind a public function URL. Each request draws a fresh image, so there's no schedule to miss. Requests without the secret key get HTTP 403.
- **Kindle** ([kindle/](kindle/)): a shell loop that takes over the screen, downloads the image on a cron schedule, draws it with FBInk, and suspends to RAM between refreshes. The clock chip's alarm wakes it up. If a download fails, the last image stays on screen, a note appears in the bottom-left corner, and it retries in 5 minutes.

## Setup

1. **Jailbreak the Kindle** (firmware 5.13.6 → [WinterBreak2](https://kindlemodding.org/jailbreaking/WinterBreak2/)). Copy the `winterbreak2` folder to the Kindle, eject it, connect to Wi-Fi, open the Experimental Browser, go to the WinterBreak2 page, and tap *Jailbreak*.
2. **Deploy the renderer to AWS.** You need an AWS CLI profile allowed to do what [aws/deployer-policy.json](aws/deployer-policy.json) lists. To create one, add an IAM user with that policy as an inline policy, create a CLI access key for it, and run `aws configure --profile kindle-weather`. Then:
   ```sh
   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt boto3
   AWS_PROFILE=kindle-weather .venv/bin/python aws/deploy.py
   ```
   It saves the function URL and its key to `kindle/weather-dash/config.local.sh`, which isn't committed.
3. **Install on the Kindle** with it plugged in: `kindle/install.sh`. Then eject it.
4. On the Kindle, open **Weather Dashboard - Test** in the library. It checks Wi-Fi, the download, and the tools.
5. Open **Weather Dashboard**.

**To get the normal Kindle back**, hold the power button for about 30 seconds until it restarts. The dashboard doesn't start again by itself.

## Configuration

**Location and units** are settings on the Lambda function. Set any of these when you run `aws/deploy.py`, for example `PLACE_NAME=Glenelg LATITUDE=-34.98 LONGITUDE=138.51 AWS_PROFILE=kindle-weather .venv/bin/python aws/deploy.py`. Settings you don't pass keep their current values.

| Setting | Default | Notes |
|---|---|---|
| `LATITUDE`, `LONGITUDE` | Adelaide CBD | decimal degrees |
| `PLACE_NAME` | `Adelaide` | shown in the header |
| `TIMEZONE` | `Australia/Adelaide` | IANA name. If you change it, change `TIMEZONE` in the Kindle's `config.sh` too. |
| `UNITS` | `metric` | or `imperial` |
| `CLOCK` | `12h` | or `24h` |
| `ROTATE` | `0` | `180` if the Kindle hangs upside down |

**Refresh schedule and power** are set in `weather-dash/config.sh` on the Kindle: `REFRESH_SCHEDULE`, `POWER_MODE` (`sleep` or `awake`), and others. Edit it over USB, then restart the dashboard.

## AWS details

- `aws/deploy.py` creates the `kindle-weather` function (Python 3.14, arm64, 1 GB, 30 s timeout, at most 2 running at once) in `ap-southeast-2`, its function URL, the `kindle-weather-lambda` role (logging only), and a log group kept for 14 days. Re-running it updates the code and keeps the secret key.
- Cost: about 1,500 requests a month, inside Lambda's free allowance and pennies without it. A [zero-spend budget](https://docs.aws.amazon.com/cost-management/latest/userguide/budget-templates.html) emails you if that ever changes.
- Logs: `AWS_PROFILE=kindle-weather aws logs tail /aws/lambda/kindle-weather --region ap-southeast-2`
- Remove everything: `AWS_PROFILE=kindle-weather .venv/bin/python aws/deploy.py --destroy`

## GitHub Actions (older setup)

[render.yml](.github/workflows/render.yml) renders the same image on a schedule and publishes it to GitHub Pages. GitHub's `schedule` trigger is best effort, so runs are often delayed or dropped. You only need this workflow if you aren't using the Lambda function. It can be turned off with `gh workflow disable render.yml`. To keep using it, start it from an external scheduler through the `workflow_dispatch` API, and set the `HEALTHCHECK_URL` secret to a ping monitor (such as [Healthchecks.io](https://healthchecks.io)) so you hear about missed runs.

## Troubleshooting

- Logs are in `weather-dash/logs/` on the Kindle (`dash.log` and `test.log`). The secret key is blanked out in them.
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
