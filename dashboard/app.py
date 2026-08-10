"""
dashboard/app.py
----------------
Flask dashboard for SkyCast Weather MCP.

Shows:
  - Live current conditions for a set of demo cities
  - 7-day forecast for a selected city
  - Recent agent query log (stored in memory; reset on restart)

Deploy as its own Databricks App pointed at the dashboard/ subfolder.
"""

from __future__ import annotations

import os
import json
from datetime import datetime, timezone
from collections import deque

from flask import Flask, render_template, request, jsonify
import weather_broker as broker

app = Flask(__name__)

# In-memory ring-buffer of the last 50 agent queries logged via /log endpoint
_query_log: deque[dict] = deque(maxlen=50)

DEMO_CITIES = ["New York", "London", "Tokyo", "Sydney", "Mumbai"]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    city_data = []
    for city in DEMO_CITIES:
        try:
            city_data.append(broker.get_current_weather(city))
        except Exception as exc:
            city_data.append({"location": city, "error": str(exc)})

    selected = request.args.get("city", DEMO_CITIES[0])
    forecast = None
    try:
        forecast = broker.get_forecast(selected, days=7)
    except Exception as exc:
        forecast = {"error": str(exc)}

    return render_template(
        "index.html",
        city_data=city_data,
        forecast=forecast,
        selected_city=selected,
        demo_cities=DEMO_CITIES,
        query_log=list(reversed(_query_log)),
    )


@app.route("/api/weather")
def api_weather():
    """JSON endpoint — current conditions for any city."""
    city = request.args.get("city", "")
    if not city:
        return jsonify({"error": "city parameter required"}), 400
    try:
        return jsonify(broker.get_current_weather(city))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/forecast")
def api_forecast():
    """JSON endpoint — multi-day forecast."""
    city = request.args.get("city", "")
    days = int(request.args.get("days", 7))
    if not city:
        return jsonify({"error": "city parameter required"}), 400
    try:
        return jsonify(broker.get_forecast(city, days))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/log", methods=["POST"])
def log_query():
    """Called by the Agent Bricks agent (or a webhook) to record a query."""
    data = request.get_json(silent=True) or {}
    _query_log.append({
        "ts": datetime.now(timezone.utc).isoformat(),
        "question": data.get("question", ""),
        "tool_calls": data.get("tool_calls", []),
        "answer": data.get("answer", ""),
    })
    return jsonify({"logged": True})


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8001))
    app.run(host="0.0.0.0", port=port, debug=False)
