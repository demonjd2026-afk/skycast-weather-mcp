"""
weather_broker.py
-----------------
All HTTP calls and response-parsing logic for:
  - Open-Meteo geocoding + forecast API   (no key, no signup)
  - National Weather Service alerts API   (no key, US-only)

MCP tool functions in weather_mcp_server.py stay thin;
all network/parsing complexity lives here.
"""

from __future__ import annotations

import httpx
from datetime import date
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

GEO_URL      = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
NWS_ALERTS_URL = "https://api.weather.gov/alerts/active"
TIMEOUT = 10.0

# WMO weather interpretation codes → human-readable description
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


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _wmo(code: int) -> str:
    return _WMO.get(code, f"Unknown (WMO {code})")


def _c_to_f(c: float) -> float:
    return round(c * 9 / 5 + 32, 1)


def _geocode(location: str) -> dict[str, Any]:
    """Resolve city/place name → lat, lon, display name.

    Raises:
        ValueError: location not recognised.
        RuntimeError: geocoding API unreachable.
    """
    try:
        r = httpx.get(
            GEO_URL,
            params={"name": location, "count": 1, "language": "en", "format": "json"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Geocoding request failed: {exc}") from exc

    results = r.json().get("results")
    if not results:
        raise ValueError(
            f"Could not resolve location '{location}'. "
            "Try a more specific city name or add the country (e.g. 'Paris, France')."
        )
    hit = results[0]
    parts = [hit.get("name", location)]
    if hit.get("admin1"):
        parts.append(hit["admin1"])
    if hit.get("country"):
        parts.append(hit["country"])
    return {
        "lat": hit["latitude"],
        "lon": hit["longitude"],
        "label": ", ".join(parts),
        "country": hit.get("country", ""),
    }


def _wind_label(kmh: float) -> str:
    if kmh < 20:   return "calm"
    if kmh < 40:   return "moderate breeze"
    if kmh < 60:   return "strong wind"
    return "high wind"


def _temp_feel(c: float) -> str:
    if c <= 0:    return "freezing"
    if c <= 10:   return "cold"
    if c <= 18:   return "cool"
    if c <= 26:   return "comfortable"
    if c <= 33:   return "warm"
    return "hot"


# ---------------------------------------------------------------------------
# Public functions (called by MCP tools)
# ---------------------------------------------------------------------------

def get_current_weather(location: str) -> dict[str, Any]:
    """Return current conditions for a location.

    Args:
        location: City name or region, e.g. "Chicago" or "London, UK".

    Returns:
        dict with: location, temperature_c, temperature_f, feels_like_c,
        feels_like_f, humidity_pct, wind_speed_kmh, wind_direction_deg,
        conditions, precipitation_mm, is_day, observed_at_utc.

    Raises:
        ValueError: location not resolved.
        RuntimeError: API call failed.
    """
    geo = _geocode(location)
    try:
        r = httpx.get(
            FORECAST_URL,
            params={
                "latitude": geo["lat"],
                "longitude": geo["lon"],
                "current": [
                    "temperature_2m", "apparent_temperature",
                    "relative_humidity_2m", "wind_speed_10m",
                    "wind_direction_10m", "weathercode",
                    "precipitation", "is_day",
                ],
                "temperature_unit": "celsius",
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
                "timezone": "auto",
            },
            timeout=TIMEOUT,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Weather API request failed: {exc}") from exc

    cur = r.json()["current"]
    tc = cur["temperature_2m"]
    fc = cur["apparent_temperature"]
    return {
        "location": geo["label"],
        "temperature_c": tc,
        "temperature_f": _c_to_f(tc),
        "feels_like_c": fc,
        "feels_like_f": _c_to_f(fc),
        "humidity_pct": cur["relative_humidity_2m"],
        "wind_speed_kmh": cur["wind_speed_10m"],
        "wind_direction_deg": cur["wind_direction_10m"],
        "conditions": _wmo(cur["weathercode"]),
        "precipitation_mm": cur["precipitation"],
        "is_day": bool(cur["is_day"]),
        "observed_at_utc": cur["time"],
    }


def get_forecast(location: str, days: int = 7) -> dict[str, Any]:
    """Return a multi-day daily forecast for a location.

    Args:
        location: City name or region.
        days: Forecast horizon 1–16. Defaults to 7.

    Returns:
        dict with: location, forecast_days (int), forecast (list of
        daily dicts: date, temp_max_c/f, temp_min_c/f,
        precipitation_mm, precipitation_probability_pct,
        wind_speed_max_kmh, conditions).

    Raises:
        ValueError: location not resolved.
        RuntimeError: API call failed.
    """
    days = max(1, min(days, 16))
    geo = _geocode(location)
    try:
        r = httpx.get(
            FORECAST_URL,
            params={
                "latitude": geo["lat"],
                "longitude": geo["lon"],
                "daily": [
                    "temperature_2m_max", "temperature_2m_min",
                    "precipitation_sum", "precipitation_probability_max",
                    "wind_speed_10m_max", "weathercode",
                ],
                "forecast_days": days,
                "temperature_unit": "celsius",
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
                "timezone": "auto",
            },
            timeout=TIMEOUT,
        )
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Weather API request failed: {exc}") from exc

    d = r.json()["daily"]
    days_out = []
    for i, dt in enumerate(d["time"]):
        hi = d["temperature_2m_max"][i]
        lo = d["temperature_2m_min"][i]
        days_out.append({
            "date": dt,
            "temp_max_c": hi,
            "temp_max_f": _c_to_f(hi),
            "temp_min_c": lo,
            "temp_min_f": _c_to_f(lo),
            "precipitation_mm": d["precipitation_sum"][i],
            "precipitation_probability_pct": d["precipitation_probability_max"][i],
            "wind_speed_max_kmh": d["wind_speed_10m_max"][i],
            "conditions": _wmo(d["weathercode"][i]),
        })

    return {
        "location": geo["label"],
        "forecast_days": len(days_out),
        "forecast": days_out,
    }


def get_travel_recommendation(location: str, target_date: str | None = None) -> dict[str, Any]:
    """Generate a travel/activity recommendation for a location and date.

    Applies threshold-based logic to produce a concrete, reasoned recommendation.

    Thresholds applied:
      - umbrella_needed     : precipitation_probability >= 40 %
      - heavy_rain_warning  : precipitation_sum >= 10 mm
      - wind_advisory       : wind_speed_max >= 40 km/h
      - extreme_heat        : temp_max >= 38 °C
      - frost_warning       : temp_min <= 2 °C
      - outdoor_score       : starts at 10, deducted per condition above

    Args:
        location: City name or region.
        target_date: ISO date YYYY-MM-DD (defaults to today).

    Returns:
        dict with: location, date, conditions, temp_max_c/f, temp_min_c/f,
        precipitation_probability_pct, umbrella_needed (bool),
        wind_advisory (bool), extreme_temp_warning (bool),
        outdoor_activity_score (0–10), recommendation (str), tips (list[str]).

    Raises:
        ValueError: invalid date, date in the past, or beyond 16 days.
        RuntimeError: API call failed.
    """
    today = date.today()
    if target_date is None:
        target_date = str(today)

    try:
        tgt = date.fromisoformat(target_date)
    except ValueError:
        raise ValueError(f"Invalid date '{target_date}'. Use YYYY-MM-DD format.")

    delta = (tgt - today).days
    if delta < 0:
        raise ValueError("target_date is in the past — only today or future dates supported.")
    if delta > 16:
        raise ValueError("target_date is more than 16 days out — Open-Meteo only forecasts 16 days.")

    fc = get_forecast(location, days=delta + 1)
    day = next((d for d in fc["forecast"] if d["date"] == target_date), None)
    if day is None:
        raise ValueError(f"No forecast data found for {target_date} at {location}.")

    prob   = day["precipitation_probability_pct"] or 0
    prec   = day["precipitation_mm"] or 0
    wind   = day["wind_speed_max_kmh"] or 0
    hi_c   = day["temp_max_c"]
    lo_c   = day["temp_min_c"]
    cond   = day["conditions"]

    umbrella  = prob >= 40
    heavy     = prec >= 10
    wind_adv  = wind >= 40
    ext_heat  = hi_c >= 38
    frost     = lo_c <= 2

    tips = []
    if umbrella:
        tips.append(f"Carry an umbrella — {prob}% chance of rain.")
    if heavy:
        tips.append(f"Heavy rain expected ({prec:.1f} mm). Consider waterproof boots.")
    if wind_adv:
        tips.append(f"Strong winds ({wind:.0f} km/h). Secure loose items; avoid exposed ridges.")
    if ext_heat:
        tips.append(f"Extreme heat ({hi_c}°C / {day['temp_max_f']}°F). Stay hydrated, avoid midday sun.")
    if frost:
        tips.append(f"Near-freezing overnight low ({lo_c}°C). Dress in warm layers.")
    if not tips:
        tips.append("Conditions look great — enjoy your trip!")

    score = 10
    score -= min(4, int(prob / 20))
    score -= 2 if heavy else 0
    score -= 1 if wind_adv else 0
    score -= 2 if ext_heat else 0
    score -= 1 if frost else 0
    score = max(0, score)

    rec = (
        f"On {target_date} in {fc['location']}: {cond}. "
        f"High {hi_c}°C ({day['temp_max_f']}°F), low {lo_c}°C ({day['temp_min_f']}°F). "
        f"Feels {_temp_feel(hi_c)} during the day. "
        f"Wind: {_wind_label(wind)} ({wind:.0f} km/h). "
        f"Rain probability: {prob}%. "
        f"Outdoor activity score: {score}/10."
    )

    return {
        "location": fc["location"],
        "date": target_date,
        "conditions": cond,
        "temp_max_c": hi_c,
        "temp_max_f": day["temp_max_f"],
        "temp_min_c": lo_c,
        "temp_min_f": day["temp_min_f"],
        "precipitation_probability_pct": prob,
        "umbrella_needed": umbrella,
        "wind_advisory": wind_adv,
        "extreme_temp_warning": ext_heat or frost,
        "outdoor_activity_score": score,
        "recommendation": rec,
        "tips": tips,
    }


def get_severe_weather_alerts(location: str) -> dict[str, Any]:
    """Fetch active NWS severe weather alerts for a US location.

    Non-US locations return an empty alert list with an explanatory note
    rather than an error, so the agent can handle them gracefully.

    Args:
        location: US city name or region (e.g. "Dallas, TX").

    Returns:
        dict with: location, alert_count (int), alerts (list of dicts:
        event, headline, severity, urgency, area, effective, expires,
        description), note (str, present for non-US locations).

    Raises:
        ValueError: location not resolved.
        RuntimeError: NWS API call failed.
    """
    geo = _geocode(location)

    if "united states" not in geo["country"].lower() and geo["country"].lower() not in ("us", "usa", ""):
        return {
            "location": geo["label"],
            "alert_count": 0,
            "alerts": [],
            "note": "NWS severe weather alerts are only available for US locations.",
        }

    try:
        r = httpx.get(
            NWS_ALERTS_URL,
            params={"point": f"{geo['lat']},{geo['lon']}"},
            headers={"User-Agent": "skycast-weather-mcp/1.0 (homework-project)"},
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        features = r.json().get("features", [])
    except httpx.HTTPError as exc:
        raise RuntimeError(f"NWS alerts request failed: {exc}") from exc

    alerts = []
    for feat in features:
        p = feat.get("properties", {})
        alerts.append({
            "event":       p.get("event", "Unknown"),
            "headline":    p.get("headline", ""),
            "severity":    p.get("severity", "Unknown"),
            "urgency":     p.get("urgency", "Unknown"),
            "area":        p.get("areaDesc", ""),
            "effective":   p.get("effective", ""),
            "expires":     p.get("expires", ""),
            "description": (p.get("description") or "")[:400],
        })

    return {
        "location": geo["label"],
        "alert_count": len(alerts),
        "alerts": alerts,
    }


def compare_cities_weather(cities: list[str]) -> dict[str, Any]:
    """Compare current weather across 2–5 cities.

    Args:
        cities: List of 2–5 city names.

    Returns:
        dict with: compared_cities (list), results (list of current-condition
        dicts), best_weather_city (str — highest outdoor score), failed_lookups
        (list of {"city", "error"}), summary (str).

    Raises:
        ValueError: fewer than 2 or more than 5 cities.
    """
    if len(cities) < 2:
        raise ValueError("Provide at least 2 cities to compare.")
    if len(cities) > 5:
        raise ValueError("Maximum 5 cities per comparison call.")

    results, errors = [], []
    for city in cities:
        try:
            results.append(get_current_weather(city))
        except (ValueError, RuntimeError) as exc:
            errors.append({"city": city, "error": str(exc)})

    def _score(r: dict) -> int:
        s = 10
        s -= 3 if r["precipitation_mm"] > 0 else 0
        s -= 2 if r["wind_speed_kmh"] > 40 else 0
        s -= 2 if r["temperature_c"] > 35 or r["temperature_c"] < 0 else 0
        return s

    best = max(results, key=_score)["location"] if results else None
    summary = " | ".join(
        f"{r['location']}: {r['conditions']}, {r['temperature_c']}°C" for r in results
    )

    return {
        "compared_cities": [r["location"] for r in results],
        "results": results,
        "best_weather_city": best,
        "failed_lookups": errors,
        "summary": summary,
    }
