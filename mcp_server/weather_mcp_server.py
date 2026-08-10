"""
weather_mcp_server.py
---------------------
FastMCP server exposing 5 weather tools over streamable HTTP —
the transport Databricks' MCP gateway expects when you host an
MCP server as a Databricks App.

All HTTP calls and parsing live in weather_broker.py.
Tool functions here are intentionally thin: validate → delegate → return.

Tools exposed:
  1. get_current_weather        – current conditions for any location
  2. get_forecast               – multi-day daily forecast (up to 16 days)
  3. get_travel_recommendation  – derived recommendation with scoring & tips
  4. get_severe_weather_alerts  – NWS active alerts (US locations only)
  5. compare_cities_weather     – side-by-side current conditions for 2–5 cities

Data sources (all free, no API key required):
  - Open-Meteo  https://open-meteo.com/  (geocoding + forecast)
  - NWS / NOAA  https://api.weather.gov/ (US alerts only)
"""

from __future__ import annotations

import weather_broker as broker
from fastmcp import FastMCP

mcp = FastMCP(
    name="skycast-weather",
    instructions=(
        "Weather intelligence server. Use get_current_weather for live conditions, "
        "get_forecast for multi-day planning, get_travel_recommendation for a scored "
        "go/no-go decision, get_severe_weather_alerts for US NWS alerts, and "
        "compare_cities_weather to rank multiple destinations by weather quality. "
        "All data comes from Open-Meteo (global) and the NWS API (US alerts). "
        "Always call a tool before reporting weather data — never hallucinate figures."
    ),
)


# ---------------------------------------------------------------------------
# Tool 1 – current conditions
# ---------------------------------------------------------------------------

@mcp.tool()
def get_current_weather(location: str) -> dict:
    """Return current weather conditions for any location worldwide.

    Args:
        location: City name or region, e.g. "Chicago", "London, UK", "Mumbai".

    Returns:
        dict with: location, temperature_c, temperature_f, feels_like_c,
        feels_like_f, humidity_pct, wind_speed_kmh, wind_direction_deg,
        conditions (plain-English description), precipitation_mm,
        is_day (bool), observed_at_utc.

    Raises:
        ValueError: if the location cannot be geocoded.
        RuntimeError: if the upstream API is unreachable.
    """
    try:
        return broker.get_current_weather(location)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


# ---------------------------------------------------------------------------
# Tool 2 – multi-day forecast
# ---------------------------------------------------------------------------

@mcp.tool()
def get_forecast(location: str, days: int = 7) -> dict:
    """Return a multi-day daily weather forecast.

    Args:
        location: City name or region.
        days: Number of forecast days (1–16, default 7).

    Returns:
        dict with: location, forecast_days (int), forecast (list of dicts
        per day: date, temp_max_c, temp_max_f, temp_min_c, temp_min_f,
        precipitation_mm, precipitation_probability_pct,
        wind_speed_max_kmh, conditions).

    Raises:
        ValueError: if location cannot be geocoded.
        RuntimeError: if the upstream API is unreachable.
    """
    try:
        return broker.get_forecast(location, days)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


# ---------------------------------------------------------------------------
# Tool 3 – prediction / recommendation  (the "derived judgement" tool)
# ---------------------------------------------------------------------------

@mcp.tool()
def get_travel_recommendation(location: str, target_date: str = "") -> dict:
    """Generate a travel/outdoor-activity recommendation for a location and date.

    Applies threshold-based logic to the forecast and returns a scored
    recommendation with actionable tips. Does not merely echo API data —
    it interprets it.

    Scoring rules (deductions from a base score of 10):
      - Each 20 % rain probability band: –1 (max –4)
      - Heavy rain (≥10 mm): –2
      - Strong wind (≥40 km/h): –1
      - Extreme heat (≥38 °C): –2
      - Frost risk (≤2 °C overnight): –1

    Args:
        location: City name or region.
        target_date: ISO date YYYY-MM-DD (defaults to today if blank).

    Returns:
        dict with: location, date, conditions, temp_max_c/f, temp_min_c/f,
        precipitation_probability_pct, umbrella_needed (bool),
        wind_advisory (bool), extreme_temp_warning (bool),
        outdoor_activity_score (0–10), recommendation (str), tips (list[str]).

    Raises:
        ValueError: invalid/past/too-far date, or unresolvable location.
        RuntimeError: upstream API unreachable.
    """
    try:
        return broker.get_travel_recommendation(location, target_date or None)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location, "date": target_date}


# ---------------------------------------------------------------------------
# Tool 4 – NWS severe weather alerts (US only)
# ---------------------------------------------------------------------------

@mcp.tool()
def get_severe_weather_alerts(location: str) -> dict:
    """Fetch active NWS severe weather alerts for a US location.

    Non-US locations return an empty list with an explanatory note rather
    than an error, so the agent can react gracefully.

    Args:
        location: US city/region, e.g. "Houston, TX" or "Phoenix, Arizona".

    Returns:
        dict with: location, alert_count (int), alerts (list of dicts:
        event, headline, severity, urgency, area, effective, expires,
        description), and optionally a note for non-US locations.

    Raises:
        ValueError: if location cannot be geocoded.
        RuntimeError: if the NWS API is unreachable.
    """
    try:
        return broker.get_severe_weather_alerts(location)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


# ---------------------------------------------------------------------------
# Tool 5 – compare cities (stretch / bonus tool)
# ---------------------------------------------------------------------------

@mcp.tool()
def compare_cities_weather(cities: list[str]) -> dict:
    """Compare current weather conditions across 2–5 cities.

    Useful for questions like "Where should I travel this weekend?" or
    "Which of these cities has the best weather right now?"

    Args:
        cities: List of 2–5 city names, e.g. ["Chicago", "Austin", "Seattle"].

    Returns:
        dict with: compared_cities (list), results (list of full
        current-condition dicts per city), best_weather_city (str — city
        with the highest weather quality score), failed_lookups (list of
        {"city", "error"} for any cities that couldn't be resolved),
        summary (one-line pipe-delimited text comparison).

    Raises:
        ValueError: if fewer than 2 or more than 5 cities are provided.
    """
    try:
        return broker.compare_cities_weather(cities)
    except ValueError as exc:
        return {"error": str(exc), "cities": cities}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import os
    # Databricks Apps injects the port via DATABRICKS_APP_PORT
    port = int(os.environ.get("DATABRICKS_APP_PORT", 8000))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
