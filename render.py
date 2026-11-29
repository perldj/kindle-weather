#!/usr/bin/env python3
"""Render a weather dashboard PNG for a Kindle Voyage e-ink screen.

The output is a 1072x1448 (portrait), 8-bit grayscale PNG with no alpha channel,
quantised to the 16 gray levels the e-ink panel can show.

Weather data comes from Open-Meteo (https://open-meteo.com): free, no API key.

Configuration (environment variables, all optional):
  LATITUDE, LONGITUDE   location (default: Adelaide CBD)
  PLACE_NAME            name shown in the header (default: Adelaide)
  TIMEZONE              IANA zone name (default: Australia/Adelaide)
  UNITS                 metric | imperial (default: metric)
  CLOCK                 12h | 24h (default: 12h)
  ROTATE                0 | 180 (default: 0; use 180 if the Kindle hangs upside down)
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_FILE = ROOT / "fonts" / "Inter.ttf"  # variable font: optical size 14-32, weight 100-900
WEIGHT_REGULAR, WEIGHT_BOLD = 450, 700  # regular is slightly heavier than 400 to suit e-ink

WIDTH, HEIGHT = 1072, 1448  # Kindle Voyage screen, portrait
SS = 3  # supersampling factor: draw big, scale down for smooth edges
M = 56  # page margin

# Gray levels that land exactly on the panel's 16-level palette (multiples of 17).
BLACK, DARK, MID, LIGHT, PALE, WHITE = 0, 68, 136, 187, 221, 255

API_URL = "https://api.open-meteo.com/v1/forecast"


# --------------------------------------------------------------------------- config


@dataclass
class Config:
    latitude: float
    longitude: float
    place: str
    timezone: str
    units: str
    clock: str
    rotate: int


def load_config() -> Config:
    env = os.environ.get
    # `or` (not a default arg) so empty strings from unset CI variables fall back too.
    return Config(
        latitude=float(env("LATITUDE") or -34.9285),
        longitude=float(env("LONGITUDE") or 138.6007),
        place=env("PLACE_NAME") or "Adelaide",
        timezone=env("TIMEZONE") or "Australia/Adelaide",
        units=(env("UNITS") or "metric").strip().lower(),
        clock=(env("CLOCK") or "12h").strip().lower(),
        rotate=int(env("ROTATE") or 0),
    )


# --------------------------------------------------------------------------- data


def fetch_forecast(cfg: Config) -> dict:
    params = {
        "latitude": cfg.latitude,
        "longitude": cfg.longitude,
        "timezone": cfg.timezone,
        "forecast_days": 7,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,dew_point_2m,"
        "is_day,weather_code,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "hourly": "temperature_2m,precipitation_probability,weather_code,is_day,apparent_temperature,"
        "relative_humidity_2m,dew_point_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
        "precipitation_sum,sunrise,sunset,uv_index_max",
    }
    if cfg.units == "imperial":
        params.update(temperature_unit="fahrenheit", wind_speed_unit="mph", precipitation_unit="inch")
    else:
        params.update(wind_speed_unit="kmh")
    url = API_URL + "?" + urllib.parse.urlencode(params)
    last_error: Exception | None = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kindle-weather-dashboard/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as exc:  # network hiccup: back off and retry
            last_error = exc
            time.sleep(5 * (attempt + 1))
    raise SystemExit(f"Open-Meteo request failed after retries: {last_error}")


def conditions_at(hourly: dict, when: datetime) -> dict:
    """Estimate conditions at `when` from the hourly forecast, in the same shape
    as Open-Meteo's "current" block. Used to pre-render future time slots."""
    times = [datetime.fromisoformat(t) for t in hourly["time"]]
    local = when.replace(tzinfo=None)
    i = max(0, min(len(times) - 2, bisect.bisect_right(times, local) - 1))
    frac = min(1.0, max(0.0, (local - times[i]).total_seconds() / 3600))
    nearest = i if frac < 0.5 else i + 1

    def lerp(key):
        a, b = hourly[key][i], hourly[key][i + 1]
        if a is None or b is None:
            return a if b is None else b
        return a + (b - a) * frac

    return {
        "temperature_2m": lerp("temperature_2m"),
        "apparent_temperature": lerp("apparent_temperature"),
        "relative_humidity_2m": lerp("relative_humidity_2m"),
        "dew_point_2m": lerp("dew_point_2m"),
        "wind_speed_10m": lerp("wind_speed_10m"),
        "wind_gusts_10m": lerp("wind_gusts_10m"),
        "wind_direction_10m": hourly["wind_direction_10m"][nearest],  # don't average angles
        "weather_code": hourly["weather_code"][nearest],
        "is_day": hourly["is_day"][nearest],
    }


def describe(code: int, is_day: bool = True) -> tuple[str, str]:
    """Map a WMO weather code to (icon name, short description)."""
    if code == 0:
        return ("clear-day", "Sunny") if is_day else ("clear-night", "Clear")
    if code in (1, 2):
        icon = "partly-day" if is_day else "partly-night"
        if code == 1:
            return icon, "Mostly sunny" if is_day else "Mostly clear"
        return icon, "Partly cloudy"
    if code == 3:
        return "cloudy", "Cloudy"
    if code in (45, 48):
        return "fog", "Fog"
    if code in (51, 53, 55):
        return "drizzle", {51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle"}[code]
    if code in (56, 57):
        return "drizzle", "Freezing drizzle"
    if code in (61, 63, 65):
        return "rain", {61: "Light rain", 63: "Rain", 65: "Heavy rain"}[code]
    if code in (66, 67):
        return "rain", "Freezing rain"
    if code in (71, 73, 75, 77):
        return "snow", {71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains"}[code]
    if code in (80, 81, 82):
        text = {80: "Light showers", 81: "Showers", 82: "Heavy showers"}[code]
        return ("showers-day" if is_day else "rain"), text
    if code in (85, 86):
        return "snow", "Snow showers"
    if code == 95:
        return "storm", "Thunderstorm"
    if code in (96, 99):
        return "storm", "Storm with hail"
    return "cloudy", ""


def rnd(x: float) -> int:
    """Round half away from zero (Python's round() is banker's rounding)."""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def deg(x: float) -> str:
    return f"{rnd(x)}°"


def compass(degrees: float) -> str:
    points = "N NNE NE ENE E ESE SE SSE S SSW SW WSW W WNW NW NNW".split()
    return points[int((degrees % 360) / 22.5 + 0.5) % 16]


def uv_category(uv: float) -> str:
    if uv < 3:
        return "Low"
    if uv < 6:
        return "Moderate"
    if uv < 8:
        return "High"
    if uv < 11:
        return "Very high"
    return "Extreme"


def fmt_time(dt: datetime, clock: str) -> str:
    if clock == "24h":
        return dt.strftime("%H:%M")
    return f"{dt.hour % 12 or 12}:{dt.minute:02d} {'am' if dt.hour < 12 else 'pm'}"


def fmt_hour(dt: datetime, clock: str) -> str:
    if clock == "24h":
        return dt.strftime("%H:00")
    return f"{dt.hour % 12 or 12} {'am' if dt.hour < 12 else 'pm'}"


# --------------------------------------------------------------------------- drawing


class Canvas:
    """Draw in design pixels; everything is rendered SS times larger, then scaled down."""

    def __init__(self, width: int, height: int):
        self.img = Image.new("L", (width * SS, height * SS), WHITE)
        self.draw = ImageDraw.Draw(self.img)
        self._fonts: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}

    def font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (size, bold)
        if key not in self._fonts:
            font = ImageFont.truetype(str(FONT_FILE), size * SS)
            optical_size = max(14, min(32, size * 0.6))  # display cut for big text, text cut for small
            font.set_variation_by_axes([optical_size, WEIGHT_BOLD if bold else WEIGHT_REGULAR])
            self._fonts[key] = font
        return self._fonts[key]

    def text(self, x, y, s, size, bold=False, fill=BLACK, anchor="ls"):
        self.draw.text((x * SS, y * SS), s, font=self.font(size, bold), fill=fill, anchor=anchor)

    def width(self, s, size, bold=False) -> float:
        return self.draw.textlength(s, font=self.font(size, bold)) / SS

    def fit_size(self, s, max_width, size, bold=False, min_size=24) -> int:
        while size > min_size and self.width(s, size, bold) > max_width:
            size -= 2
        return size

    def line(self, points, fill=BLACK, width=2.0):
        pts = [(x * SS, y * SS) for x, y in points]
        w = width * SS
        self.draw.line(pts, fill=fill, width=round(w), joint="curve")
        r = w / 2  # round caps
        for x, y in (pts[0], pts[-1]):
            self.draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def rect(self, x1, y1, x2, y2, fill, radius=0):
        box = [x1 * SS, y1 * SS, x2 * SS, y2 * SS]
        if radius:
            self.draw.rounded_rectangle(box, radius=radius * SS, fill=fill)
        else:
            self.draw.rectangle(box, fill=fill)

    def dot(self, x, y, r, fill=BLACK):
        self.draw.ellipse([(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS], fill=fill)

    def icon(self, name: str, x: float, y: float, size: int):
        """Paste icon `name` with its top-left corner at (x, y)."""
        ic = icon_image(name, size * SS)
        box = (round(x * SS), round(y * SS))
        region = self.img.crop((*box, box[0] + ic.width, box[1] + ic.height))
        self.img.paste(ImageChops.darker(region, ic), box)

    def finish(self) -> Image.Image:
        out = self.img.resize((self.img.width // SS, self.img.height // SS), Image.LANCZOS)
        return out.point([min(255, round(v / 17) * 17) for v in range(256)])


# --------------------------------------------------------------------------- icons
# Icons are drawn on a 100x100 grid ("u" units), outline style, so they read
# well at any size on e-ink.

CLOUD_PARTS = [  # union of shapes, in grid units
    ("circle", 34, 56, 16),
    ("circle", 56, 44, 22),
    ("circle", 76, 58, 13),
    ("rrect", 14, 54, 89, 76, 11),
]


def icon_image(name: str, px: int) -> Image.Image:
    img = Image.new("L", (px, px), WHITE)
    d = ImageDraw.Draw(img)
    u = px / 100.0
    sw = max(2.0, 6.0 * u)  # stroke width in pixels

    def circle(cx, cy, r, fill):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)

    def stroke(x1, y1, x2, y2, width=sw, fill=BLACK):
        d.line([(x1 * u, y1 * u), (x2 * u, y2 * u)], fill=fill, width=max(1, round(width)))
        circle(x1 * u, y1 * u, width / 2, fill)
        circle(x2 * u, y2 * u, width / 2, fill)

    def cloud(ox=0.0, oy=0.0, scale=1.0, fill=WHITE):
        def shapes(grow, color):
            for kind, *p in CLOUD_PARTS:
                if kind == "circle":
                    cx, cy, r = p
                    circle((ox + cx * scale) * u, (oy + cy * scale) * u, r * scale * u + grow, color)
                else:
                    x1, y1, x2, y2, rad = p
                    d.rounded_rectangle(
                        [
                            (ox + x1 * scale) * u - grow,
                            (oy + y1 * scale) * u - grow,
                            (ox + x2 * scale) * u + grow,
                            (oy + y2 * scale) * u + grow,
                        ],
                        radius=rad * scale * u + grow,
                        fill=color,
                    )

        shapes(sw, BLACK)  # outline: the union grown by one stroke width
        shapes(0, fill)

    def sun(cx, cy, core, ray_in, ray_out):
        for i in range(8):
            a = i * math.pi / 4
            stroke(cx + ray_in * math.cos(a), cy + ray_in * math.sin(a),
                   cx + ray_out * math.cos(a), cy + ray_out * math.sin(a))
        circle(cx * u, cy * u, core * u + sw, BLACK)
        circle(cx * u, cy * u, core * u, LIGHT)

    def moon(cx, cy, r):
        # Crescent = disc minus an offset disc, with a uniform outline.
        kx, ky, kr = cx + 0.45 * r, cy - 0.32 * r, 0.80 * r
        outer = Image.new("L", img.size, 0)
        od = ImageDraw.Draw(outer)
        od.ellipse([(cx - r) * u - sw, (cy - r) * u - sw, (cx + r) * u + sw, (cy + r) * u + sw], fill=255)
        od.ellipse([(kx - kr) * u + sw, (ky - kr) * u + sw, (kx + kr) * u - sw, (ky + kr) * u - sw], fill=0)
        inner = Image.new("L", img.size, 0)
        idr = ImageDraw.Draw(inner)
        idr.ellipse([(cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u], fill=255)
        idr.ellipse([(kx - kr) * u, (ky - kr) * u, (kx + kr) * u, (ky + kr) * u], fill=0)
        img.paste(BLACK, mask=outer)
        img.paste(LIGHT, mask=inner)

    def drops(xs, y1=70, length=16, slant=6):
        for i, x in enumerate(xs):
            dy = 6 if i % 2 else 0
            stroke(x, y1 + dy, x - slant, y1 + dy + length)

    if name == "clear-day":
        sun(50, 50, 19, 30, 43)
    elif name == "clear-night":
        moon(46, 52, 32)
    elif name == "partly-day":
        sun(36, 36, 13, 21, 30)
        cloud(ox=16, oy=20, scale=0.84)
    elif name == "partly-night":
        moon(36, 36, 21)
        cloud(ox=16, oy=20, scale=0.84)
    elif name == "cloudy":
        cloud(ox=26, oy=2, scale=0.74, fill=LIGHT)
        cloud(ox=0, oy=18, scale=0.86)
    elif name == "fog":
        for y, x1, x2 in ((30, 20, 80), (46, 12, 72), (62, 26, 88), (78, 16, 76)):
            stroke(x1, y, x2, y)
    elif name == "drizzle":
        cloud(ox=2, oy=-10, scale=0.96)
        for x, y in ((32, 76), (52, 84), (72, 76), (42, 94), (62, 94)):
            circle(x * u, y * u, 3.6 * u, BLACK)
    elif name == "rain":
        cloud(ox=2, oy=-10, scale=0.96)
        drops((36, 54, 72))
    elif name == "showers-day":
        sun(34, 30, 11, 18, 26)
        cloud(ox=14, oy=4, scale=0.82)
        drops((42, 58, 74), y1=76, length=14)
    elif name == "snow":
        cloud(ox=2, oy=-10, scale=0.96)
        for cx, cy in ((32, 80), (52, 88), (72, 80)):
            for k in range(3):
                a = k * math.pi / 3 + math.pi / 2
                stroke(cx - 7 * math.cos(a), cy - 7 * math.sin(a),
                       cx + 7 * math.cos(a), cy + 7 * math.sin(a), width=sw * 0.75)
    elif name == "storm":
        cloud(ox=2, oy=-10, scale=0.96)
        bolt = [(57, 58), (39, 80), (51, 80), (43, 99), (67, 72), (55, 72), (63, 58)]
        d.polygon([(x * u, y * u) for x, y in bolt], fill=BLACK)
    else:
        cloud()
    return img


# --------------------------------------------------------------------------- layout


def parse_local(s: str, tz: ZoneInfo) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=tz)


def render(data: dict, cfg: Config, now: datetime | None = None,
           current: dict | None = None, issued: datetime | None = None) -> Image.Image:
    """Draw the dashboard as it should look at `now`.

    `current` replaces the observed conditions (used for future time slots), and
    `issued` is when the forecast was fetched; the footer shows it.
    """
    tz = ZoneInfo(cfg.timezone)
    now = now or datetime.now(tz)
    issued = issued or now
    cur = current or data["current"]
    hourly, daily = data["hourly"], data["daily"]
    speed_unit = "mph" if cfg.units == "imperial" else "km/h"
    rain_unit = "in" if cfg.units == "imperial" else "mm"

    c = Canvas(WIDTH, HEIGHT)

    # Which day in the daily forecast is "today" (later than 0 for slots after midnight).
    today = now.date().isoformat()
    day0 = daily["time"].index(today) if today in daily["time"] else 0

    # After today's sunset the "today" numbers are history: show tomorrow's instead.
    sunset_today = parse_local(daily["sunset"][day0], tz)
    focus = day0 + 1 if now >= sunset_today else day0
    focus_label = "tomorrow" if focus > day0 else "today"

    # ---- header: place + date on the left, sun times on the right
    sunrise = parse_local(daily["sunrise"][focus], tz)
    sunset = parse_local(daily["sunset"][focus], tz)
    right_w = 290
    place_size = c.fit_size(cfg.place, WIDTH - 2 * M - right_w, 60, bold=True)
    c.text(M, 92, cfg.place, place_size, bold=True)
    c.text(M, 138, now.strftime("%A %-d %B"), 36, fill=DARK)
    c.text(WIDTH - M, 88, f"Sunrise {fmt_time(sunrise, cfg.clock)}", 30, fill=DARK, anchor="rs")
    c.text(WIDTH - M, 134, f"Sunset {fmt_time(sunset, cfg.clock)}", 30, fill=DARK, anchor="rs")

    # ---- current conditions
    icon_name, condition = describe(int(cur["weather_code"]), cur.get("is_day", 1) == 1)
    c.icon(icon_name, M - 12, 176, 300)
    tx = M + 330
    c.text(tx - 6, 404, deg(cur["temperature_2m"]), 250, bold=True)
    c.text(tx, 468, condition, c.fit_size(condition, WIDTH - M - tx, 46, bold=True), bold=True)
    c.text(tx, 514, f"Feels like {deg(cur['apparent_temperature'])}", 36, fill=DARK)
    hi, lo = daily["temperature_2m_max"][focus], daily["temperature_2m_min"][focus]
    hilo = f"High {deg(hi)}   Low {deg(lo)}"
    if focus > day0:
        hilo = "Tomorrow: " + hilo
    c.text(tx, 558, hilo, c.fit_size(hilo, WIDTH - M - tx, 36), fill=DARK)

    # ---- stats row
    top, bottom = 600, 750
    c.rect(M, top - 2, WIDTH - M, top, PALE)
    rain_p = daily["precipitation_probability_max"][focus] or 0
    rain_amt = daily["precipitation_sum"][focus] or 0
    uv = daily["uv_index_max"][focus] or 0
    gust = cur.get("wind_gusts_10m")
    rain_sub = f"{rain_amt:.1f} {rain_unit}" if rain_amt >= 0.1 else ("Mostly dry" if rain_p else "Dry")
    stats = [
        (f"Rain {focus_label}", f"{rnd(rain_p)}%", rain_sub),
        ("Wind", f"{rnd(cur['wind_speed_10m'])} {speed_unit}",
         f"{compass(cur['wind_direction_10m'])}" + (f" · gusts {rnd(gust)}" if gust else "")),
        ("Humidity", f"{rnd(cur['relative_humidity_2m'])}%", f"Dew point {deg(cur['dew_point_2m'])}"),
        (f"UV {focus_label}", f"{rnd(uv)}", uv_category(uv)),
    ]
    cell_w = (WIDTH - 2 * M) / len(stats)
    for i, (label, value, sub) in enumerate(stats):
        x = M + i * cell_w + (0 if i == 0 else 22)
        if i:
            c.rect(M + i * cell_w, top + 22, M + i * cell_w + 2, bottom - 18, PALE)
        maxw = cell_w - 30
        c.text(x, top + 40, label, c.fit_size(label, maxw, 28), fill=DARK)
        c.text(x, top + 98, value, c.fit_size(value, maxw, 50, bold=True), bold=True)
        c.text(x, top + 134, sub, c.fit_size(sub, maxw, 27), fill=DARK)
    c.rect(M, bottom, WIDTH - M, bottom + 2, PALE)

    # ---- next 24 hours
    times = [datetime.fromisoformat(t) for t in hourly["time"]]
    start_hour = now.replace(tzinfo=None, minute=0, second=0, microsecond=0)
    i0 = next((i for i, t in enumerate(times) if t >= start_hour), 0)
    idx = list(range(i0, min(i0 + 25, len(times))))
    temps = [hourly["temperature_2m"][i] for i in idx]
    probs = [hourly["precipitation_probability"][i] or 0 for i in idx]

    sec_top = bottom + 46
    c.text(M, sec_top, "Next 24 hours", 30, bold=True, fill=DARK)
    legend = "Bars: chance of rain"
    c.text(WIDTH - M, sec_top, legend, 26, fill=DARK, anchor="rs")

    x0, x1 = M + 26, WIDTH - M - 26
    step = (x1 - x0) / max(1, len(idx) - 1)
    icon_y = sec_top + 16
    line_top, line_bot = sec_top + 118, sec_top + 170
    bars_base, bars_h = sec_top + 262, 50
    labels_y = bars_base + 34
    t_min, t_max = min(temps), max(temps)
    span = max(t_max - t_min, 4.0)
    mid = (t_max + t_min) / 2

    def ty(t):
        return line_bot - (t - (mid - span / 2)) / span * (line_bot - line_top)

    pts = [(x0 + k * step, ty(t)) for k, t in enumerate(temps)]
    # rain chance bars
    for k, p in enumerate(probs):
        if p < 10:  # ignore noise-level chances
            continue
        h = bars_h * p / 100
        bx = x0 + k * step
        c.rect(bx - step * 0.36, bars_base - h, bx + step * 0.36, bars_base, MID if p >= 50 else LIGHT, radius=3)
    c.rect(x0 - step / 2, bars_base, x1 + step / 2, bars_base + 2, PALE)
    # temperature line
    c.line(pts, fill=BLACK, width=4.5)
    for k in range(0, len(idx), 3):
        x, y = pts[k]
        t = times[idx[k]]
        code = hourly["weather_code"][idx[k]]
        name, _ = describe(int(code), hourly["is_day"][idx[k]] == 1)
        c.icon(name, x - 24, icon_y, 48)
        c.dot(x, y, 8, BLACK)
        c.dot(x, y, 3.5, WHITE)
        c.text(x, y - 18, deg(temps[k]), 30, bold=True, anchor="ms")
        label = "Now" if k == 0 else fmt_hour(t, cfg.clock)
        c.text(x, labels_y, label, 26, bold=(k == 0), fill=BLACK if k == 0 else DARK, anchor="ms")
        if probs[k] >= 20:
            c.text(x, bars_base - bars_h * probs[k] / 100 - 8, f"{rnd(probs[k])}%", 22, fill=DARK, anchor="ms")

    # ---- next days
    rows_top = labels_y + 30
    c.rect(M, rows_top, WIDTH - M, rows_top + 2, PALE)
    days = list(range(day0 + 1, min(day0 + 6, len(daily["time"]))))
    row_h = 54
    lows = [daily["temperature_2m_min"][i] for i in days]
    highs = [daily["temperature_2m_max"][i] for i in days]
    w_min, w_max = min(lows), max(highs)
    w_span = max(w_max - w_min, 1.0)
    bar_x0, bar_x1 = M + 470, WIDTH - M - 92
    for r, i in enumerate(days):
        y = rows_top + 16 + r * row_h
        base = y + 36
        day = datetime.fromisoformat(daily["time"][i])
        c.text(M, base, day.strftime("%a"), 34, bold=True)
        name, _ = describe(int(daily["weather_code"][i]), True)
        c.icon(name, M + 92, y + 2, 46)
        p = daily["precipitation_probability_max"][i] or 0
        if p >= 20:
            c.text(M + 158, base, f"{rnd(p)}%", 28, fill=DARK)
        c.text(bar_x0 - 18, base, deg(daily["temperature_2m_min"][i]), 34, fill=DARK, anchor="rs")
        c.text(WIDTH - M, base, deg(daily["temperature_2m_max"][i]), 34, bold=True, anchor="rs")
        cy = base - 12
        c.rect(bar_x0, cy - 6, bar_x1, cy + 6, PALE, radius=6)
        a = bar_x0 + (daily["temperature_2m_min"][i] - w_min) / w_span * (bar_x1 - bar_x0)
        b = bar_x0 + (daily["temperature_2m_max"][i] - w_min) / w_span * (bar_x1 - bar_x0)
        c.rect(a, cy - 6, max(b, a + 12), cy + 6, DARK, radius=6)

    # ---- footer (left side intentionally blank: the Kindle shows its status line there)
    stamp = fmt_time(issued, cfg.clock)
    if issued.date() != now.date():
        stamp = issued.strftime("%a ") + stamp
    c.text(WIDTH - M, HEIGHT - 18, f"Updated {stamp}  ·  Open-Meteo", 24, fill=DARK, anchor="rs")

    out = c.finish()
    if cfg.rotate == 180:
        out = out.rotate(180)
    return out


def render_slots(data: dict, cfg: Config, issued: datetime, count: int, folder: Path) -> None:
    """Pre-render the dashboard for the next `count` half-hour slots.

    GitHub's scheduler often skips runs, so the Kindle doesn't depend on a fresh
    render every half hour: it downloads slots/<YYYYMMDD-HHMM>.png for the current
    half hour (named by the slot's start in UTC), drawn from the latest forecast.
    Each image shows the weather as forecast for 15 minutes into its slot.
    """
    tz = ZoneInfo(cfg.timezone)
    folder.mkdir(parents=True, exist_ok=True)
    start = issued.astimezone(timezone.utc).replace(second=0, microsecond=0)
    start = start.replace(minute=0 if start.minute < 30 else 30)
    for k in range(count):
        slot = start + timedelta(minutes=30 * k)
        when = (slot + timedelta(minutes=15)).astimezone(tz)
        current = data["current"] if k == 0 else conditions_at(data["hourly"], when)
        render(data, cfg, when, current=current, issued=issued).save(folder / f"{slot:%Y%m%d-%H%M}.png", optimize=True)
    print(f"wrote {count} half-hour slot images to {folder}/")


def icon_sheet() -> Image.Image:
    names = ["clear-day", "clear-night", "partly-day", "partly-night", "cloudy", "fog",
             "drizzle", "rain", "showers-day", "snow", "storm"]
    c = Canvas(WIDTH, 700)
    for k, n in enumerate(names):
        col, row = k % 4, k // 4
        c.icon(n, M + col * 250, 30 + row * 220, 170)
        c.text(M + col * 250 + 85, 30 + row * 220 + 200, n, 24, fill=DARK, anchor="ms")
    return c.finish()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="weather.png", help="output PNG path")
    ap.add_argument("--data", help="render from a saved Open-Meteo JSON file instead of fetching")
    ap.add_argument("--save-data", help="also save the fetched JSON here (for debugging)")
    ap.add_argument("--now", help="pretend the time is this local ISO time, e.g. 2026-11-30T09:00")
    ap.add_argument("--icons", action="store_true", help="render an icon sheet instead (for development)")
    ap.add_argument("--slots", type=int, default=0, metavar="N",
                    help="also pre-render the next N half-hour slots into slots/ beside --out")
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.icons:
        icon_sheet().save(out, optimize=True)
        print(f"wrote {out}")
        return

    cfg = load_config()
    if args.data:
        data = json.loads(Path(args.data).read_text())
    else:
        data = fetch_forecast(cfg)
        if args.save_data:
            Path(args.save_data).write_text(json.dumps(data))
    tz = ZoneInfo(cfg.timezone)
    now = datetime.fromisoformat(args.now).replace(tzinfo=tz) if args.now else datetime.now(tz)
    img = render(data, cfg, now)
    assert img.size == (WIDTH, HEIGHT) and img.mode == "L"
    img.save(out, optimize=True)
    print(f"wrote {out} ({out.stat().st_size} bytes) for {cfg.place}")
    if args.slots:
        render_slots(data, cfg, now, args.slots, out.parent / "slots")


if __name__ == "__main__":
    main()
