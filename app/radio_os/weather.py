"""Weer en datum. Weerdata van Open-Meteo (gratis, geen account): https://open-meteo.com"""

import json
import logging
import urllib.parse
import urllib.request

log = logging.getLogger("radio.weather")

GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
REFRESH_S = 30 * 60

DAYS = ["ma", "di", "wo", "do", "vr", "za", "zo"]
DAYS_LONG = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]
MONTHS_LONG = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
               "oktober", "november", "december"]
MONTHS = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def date_text(d):
    """'di 15 dec' (zonder Nederlandse locale op het systeem)."""
    return f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"


def _get(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers={"User-Agent": "RadioOS"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def geocode(name):
    """Plaatsen die bij een naam passen: [{'name', 'detail', 'lat', 'lon'}]."""
    data = _get(GEO_URL, {"name": name.strip(), "count": 8, "language": "nl", "format": "json"})
    out = []
    for r in data.get("results") or []:
        detail = ", ".join(x for x in (r.get("admin1"), r.get("country")) if x)
        out.append({"name": r.get("name", ""), "detail": detail,
                    "lat": round(float(r["latitude"]), 4), "lon": round(float(r["longitude"]), 4)})
    return out


def describe(code, is_day=True):
    """WMO-weercode -> (Nederlandse omschrijving, icoon)."""
    c = int(code)
    if c == 0:
        return ("Zonnig" if is_day else "Helder"), ("sun" if is_day else "moon")
    if c in (1, 2):
        return "Half bewolkt", ("partly" if is_day else "partly-night")
    if c == 3:
        return "Bewolkt", "cloud"
    if c in (45, 48):
        return "Mist", "fog"
    if c in (51, 53, 55, 56, 57):
        return "Motregen", "rain"
    if c in (61, 63, 65, 66, 67, 80, 81, 82):
        return ("Zware regen" if c in (65, 67, 82) else "Regen"), "rain"
    if c in (71, 73, 75, 77, 85, 86):
        return "Sneeuw", "snow"
    if c in (95, 96, 99):
        return "Onweer", "storm"
    return "Bewolkt", "cloud"


def forecast(lat, lon):
    """Huidig weer en drie dagen vooruit."""
    data = _get(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,weather_code,is_day,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "minutely_15": "precipitation", "forecast_minutely_15": 9,
    })
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    days = []
    for i, date in enumerate(daily.get("time") or []):
        def val(key, default=None):
            v = daily.get(key) or []
            return v[i] if i < len(v) and v[i] is not None else default
        days.append({"date": date, "code": val("weather_code", 3), "max": val("temperature_2m_max"),
                     "min": val("temperature_2m_min"), "rain": val("precipitation_probability_max")})
    m15 = data.get("minutely_15") or {}
    rain = [(t[11:16], float(p or 0)) for t, p in zip(m15.get("time") or [], m15.get("precipitation") or [])]
    return {"temp": cur.get("temperature_2m"), "code": cur.get("weather_code", 3),
            "is_day": bool(cur.get("is_day", 1)), "wind": cur.get("wind_speed_10m"), "days": days,
            "rain": rain[:9]}


WET_MM = 0.1   # per kwartier; minder telt als droog


def rain_text(rain):
    """Korte zin over regen in de komende twee uur."""
    if not rain:
        return ""
    wet = [p >= WET_MM for _, p in rain]
    if not any(wet):
        return "Droog de komende 2 uur"
    if all(wet):
        return "Regen de komende 2 uur"
    if wet[0]:
        return f"Regen, droog vanaf {rain[wet.index(False)][0]}"
    return f"Regen vanaf {rain[wet.index(True)][0]}"


def temp_text(t):
    return "–" if t is None else f"{round(t)}°"
