"""
weather_mcp_server.py
---------------------
FastMCP weather server using streamable-http transport.
Databricks AI Gateway compatible.
"""

from __future__ import annotations
import os
import weather_broker as broker
from fastmcp import FastMCP

mcp = FastMCP(
    name="skycast-weather",
    instructions=(
        "Weather intelligence server. Use get_current_weather for live conditions, "
        "get_forecast for multi-day planning, get_travel_recommendation for a scored "
        "go/no-go decision, get_severe_weather_alerts for US NWS alerts, and "
        "compare_cities_weather to rank multiple destinations by weather quality. "
        "Never hallucinate weather figures — always call a tool first."
    ),
)


@mcp.tool()
def get_current_weather(location: str) -> dict:
    """Return current weather conditions for any location worldwide.

    Args:
        location: City name or region, e.g. "Chicago", "London, UK", "Mumbai".

    Returns:
        dict with: location, temperature_c, temperature_f, feels_like_c,
        feels_like_f, humidity_pct, wind_speed_kmh, wind_direction_deg,
        conditions, precipitation_mm, is_day, observed_at_utc.
    """
    try:
        return broker.get_current_weather(location)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


@mcp.tool()
def get_forecast(location: str, days: int = 7) -> dict:
    """Return a multi-day daily weather forecast.

    Args:
        location: City name or region.
        days: Number of forecast days (1-16, default 7).

    Returns:
        dict with: location, forecast_days, forecast list with daily data.
    """
    try:
        return broker.get_forecast(location, days)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


@mcp.tool()
def get_travel_recommendation(location: str, target_date: str = "") -> dict:
    """Generate a travel/outdoor-activity recommendation for a location and date.

    Applies threshold-based logic: umbrella if rain>=40%, wind advisory if
    wind>=40km/h, heat warning if temp>=38C, frost warning if low<=2C.
    Returns an outdoor_activity_score 0-10.

    Args:
        location: City name or region.
        target_date: ISO date YYYY-MM-DD (defaults to today if blank).

    Returns:
        dict with recommendation, tips, umbrella_needed, outdoor_activity_score.
    """
    try:
        return broker.get_travel_recommendation(location, target_date or None)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location, "date": target_date}


@mcp.tool()
def get_severe_weather_alerts(location: str) -> dict:
    """Fetch active NWS severe weather alerts for a US location.

    Args:
        location: US city/region, e.g. "Houston, TX".

    Returns:
        dict with alert_count and alerts list. Non-US returns empty list with note.
    """
    try:
        return broker.get_severe_weather_alerts(location)
    except (ValueError, RuntimeError) as exc:
        return {"error": str(exc), "location": location}


@mcp.tool()
def compare_cities_weather(cities: list[str]) -> dict:
    """Compare current weather conditions across 2-5 cities.

    Args:
        cities: List of 2-5 city names.

    Returns:
        dict with results per city, best_weather_city, and summary.
    """
    try:
        return broker.compare_cities_weather(cities)
    except ValueError as exc:
        return {"error": str(exc), "cities": cities}


if __name__ == "__main__":
    port = int(os.environ.get("DATABRICKS_APP_PORT", 8000))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
