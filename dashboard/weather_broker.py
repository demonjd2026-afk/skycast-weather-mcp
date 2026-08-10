"""
weather_broker.py  (dashboard copy)
-------------------------------------
Identical to mcp_server/weather_broker.py.
Each Databricks App deploys from its own folder independently,
so shared code is duplicated here rather than imported across apps.
See mcp_server/weather_broker.py for full documentation.
"""

from __future__ import annotations

import httpx
from datetime import date
from typing import Any

GEO_URL        = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL   = "https://api.open-meteo.com/v1/forecast"
NWS_ALERTS_URL = "https://api.weather.gov/alerts/active"
TIMEOUT        = 10.0

_WMO: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    85: "Slight snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


def _wmo(code: int) -> str:
    return _WMO.get(code, f"Unknown (WMO {code})")

def _c_to_f(c: float) -> float:
    return round(c * 9 / 5 + 32, 1)

def _geocode(location: str) -> dict[str, Any]:
    try:
        r = httpx.get(GEO_URL, params={"name": location, "count": 1, "language": "en", "format": "json"}, timeout=TIMEOUT)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Geocoding request failed: {exc}") from exc
    results = r.json().get("results")
    if not results:
        raise ValueError(f"Could not resolve location '{location}'.")
    hit = results[0]
    parts = [hit.get("name", location)]
    if hit.get("admin1"): parts.append(hit["admin1"])
    if hit.get("country"): parts.append(hit["country"])
    return {"lat": hit["latitude"], "lon": hit["longitude"], "label": ", ".join(parts), "country": hit.get("country", "")}

def get_current_weather(location: str) -> dict[str, Any]:
    geo = _geocode(location)
    r = httpx.get(FORECAST_URL, params={"latitude": geo["lat"], "longitude": geo["lon"],
        "current": ["temperature_2m","apparent_temperature","relative_humidity_2m",
                    "wind_speed_10m","wind_direction_10m","weathercode","precipitation","is_day"],
        "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm", "timezone": "auto"}, timeout=TIMEOUT)
    r.raise_for_status()
    cur = r.json()["current"]
    tc, fc = cur["temperature_2m"], cur["apparent_temperature"]
    return {"location": geo["label"], "temperature_c": tc, "temperature_f": _c_to_f(tc),
            "feels_like_c": fc, "feels_like_f": _c_to_f(fc), "humidity_pct": cur["relative_humidity_2m"],
            "wind_speed_kmh": cur["wind_speed_10m"], "wind_direction_deg": cur["wind_direction_10m"],
            "conditions": _wmo(cur["weathercode"]), "precipitation_mm": cur["precipitation"],
            "is_day": bool(cur["is_day"]), "observed_at_utc": cur["time"]}

def get_forecast(location: str, days: int = 7) -> dict[str, Any]:
    days = max(1, min(days, 16))
    geo = _geocode(location)
    r = httpx.get(FORECAST_URL, params={"latitude": geo["lat"], "longitude": geo["lon"],
        "daily": ["temperature_2m_max","temperature_2m_min","precipitation_sum",
                  "precipitation_probability_max","wind_speed_10m_max","weathercode"],
        "forecast_days": days, "temperature_unit": "celsius", "wind_speed_unit": "kmh",
        "precipitation_unit": "mm", "timezone": "auto"}, timeout=TIMEOUT)
    r.raise_for_status()
    d = r.json()["daily"]
    days_out = []
    for i, dt in enumerate(d["time"]):
        hi, lo = d["temperature_2m_max"][i], d["temperature_2m_min"][i]
        days_out.append({"date": dt, "temp_max_c": hi, "temp_max_f": _c_to_f(hi),
                         "temp_min_c": lo, "temp_min_f": _c_to_f(lo),
                         "precipitation_mm": d["precipitation_sum"][i],
                         "precipitation_probability_pct": d["precipitation_probability_max"][i],
                         "wind_speed_max_kmh": d["wind_speed_10m_max"][i],
                         "conditions": _wmo(d["weathercode"][i])})
    return {"location": geo["label"], "forecast_days": len(days_out), "forecast": days_out}
