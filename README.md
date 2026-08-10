# ☁️ SkyCast — Weather Intelligence MCP Server

> Real-time weather intelligence via the Model Context Protocol, deployed on Databricks.  
> Ask an AI agent natural-language weather questions and get answers grounded in live forecast data — no hallucination, no API keys required.

---

## What it does

SkyCast is a **FastMCP server** that exposes 5 weather tools over the Model Context Protocol (MCP). A Databricks Agent Bricks agent uses these tools to answer natural-language weather questions — every figure it reports comes directly from a tool call, never from the model's training data.

**Example interactions:**

| Question | Tool called | Answer |
|----------|-------------|--------|
| "Will it rain in Chicago tomorrow?" | `get_travel_recommendation` | 48% rain · umbrella needed · score 8/10 |
| "Should I bring a jacket to Austin this weekend?" | `get_travel_recommendation` | Extreme heat 40.8°C/105.4°F — no jacket, pack sunscreen |
| "Compare weather in London, Tokyo and Sydney" | `compare_cities_weather` | London 25.1°C best · Tokyo 23.2°C humid · Sydney 12.1°C winter |
| "Any severe weather alerts near Dallas?" | `get_severe_weather_alerts` | Active NWS alerts with severity, urgency, and expiry |
| "Good day for outdoor activities in Seattle?" | `get_travel_recommendation` | 0% rain · 28.6°C · score 10/10 — perfect conditions |

---

## Architecture

```
User (natural language)
        │
        ▼
skycast-weather-agent          ← Databricks Supervisor Agent
        │
        │  MCP tool calls (streamable-http)
        ▼
Unity AI Gateway               ← main.default.skycast_weather_mcp
        │
        ▼
skycast-weather-mcp            ← Databricks App (FastMCP server)
        │
        ▼
weather_broker.py              ← All HTTP calls + parsing live here
        │                  │
  Open-Meteo API        NWS API
  (geocoding +         (US severe
   forecast)            weather alerts)

skycast-dashboard              ← Databricks App (Flask UI)
        │
        ▼
weather_broker.py → Open-Meteo API
```

Two independent Databricks Apps deploy from the same GitHub repo — the MCP server and the dashboard each have their own subfolder with their own `app.yaml` and `requirements.txt`.

---

## 5 MCP Tools

| Tool | Signature | Description |
|------|-----------|-------------|
| Current conditions | `get_current_weather(location)` | Live temperature (°C + °F), humidity, wind, precipitation, conditions |
| Multi-day forecast | `get_forecast(location, days)` | Daily high/low, rain probability, wind — up to 16 days |
| Travel recommendation | `get_travel_recommendation(location, target_date)` | Scored (0–10) go/no-go with umbrella flag, wind advisory, packing tips |
| Severe weather alerts | `get_severe_weather_alerts(location)` | Active NWS alerts — event, severity, urgency, area, expiry (US only) |
| City comparison | `compare_cities_weather(cities)` | Side-by-side current conditions for 2–5 cities with best-weather ranking |

### Prediction logic — `get_travel_recommendation`

This tool applies threshold-based logic to the forecast — it is not a raw API pass-through:

| Condition | Threshold | Deduction |
|-----------|-----------|-----------|
| Rain probability | ≥ 40% | −1 per 20% band (max −4) |
| Heavy rain | ≥ 10 mm | −2 |
| Strong wind | ≥ 40 km/h | −1 |
| Extreme heat | ≥ 38°C | −2 |
| Frost risk | ≤ 2°C overnight | −1 |
| Base score | — | +10 |

Returns: `outdoor_activity_score` (0–10), `umbrella_needed`, `wind_advisory`, `extreme_temp_warning`, `recommendation` (str), `tips` (list).

---

## Weather APIs

| API | Auth | Coverage | Calls/day |
|-----|------|----------|-----------|
| [Open-Meteo](https://open-meteo.com/) | None — zero signup | Global geocoding + forecast | ~10,000 free |
| [NWS / NOAA](https://api.weather.gov/) | None — zero signup | US severe weather alerts | Unlimited |

No `.env` file needed. No API keys anywhere in the codebase.

---

## Repository structure

```
skycast-weather-mcp/
├── mcp_server/
│   ├── weather_mcp_server.py     # FastMCP server — 5 thin @mcp.tool wrappers
│   ├── weather_broker.py         # All HTTP calls + parsing (Open-Meteo, NWS)
│   ├── requirements.txt          # fastmcp, httpx
│   └── app.yaml                  # Databricks App config (streamable-http)
├── dashboard/
│   ├── app.py                    # Flask dashboard — current conditions, forecast, agent log
│   ├── weather_broker.py         # Duplicate of mcp_server copy (independent deploy)
│   ├── templates/
│   │   └── index.html            # Dark-themed dashboard UI
│   ├── requirements.txt          # flask, httpx
│   └── app.yaml                  # Databricks App config
├── agent_system_prompt.md        # System prompt for the Agent Bricks agent
├── skycast-weather-mcp-presentation.pdf  # Project presentation
├── .env.example
├── .gitignore
└── README.md
```

> `weather_broker.py` is duplicated in both `mcp_server/` and `dashboard/` because each Databricks App deploys independently from its own subfolder — there is no shared Python package install step across Apps.

---

## Tech stack

| Component | Technology | Why |
|-----------|-----------|-----|
| MCP server | FastMCP 3.4.6 | Native `@mcp.tool` decorators, auto-generates tool schema, streamable-http transport |
| Forecast data | Open-Meteo | Zero signup, zero key, global coverage, WMO-coded conditions |
| Alert data | NWS / NOAA | Official US government data, keyless, real-time GeoJSON |
| Agent | Databricks Supervisor Agent | Supports external MCP servers via Unity AI Gateway |
| MCP gateway | Unity AI Gateway | Registers the MCP server, governs tool access, records usage |
| Dashboard | Flask | Lightweight, serverless-friendly, fits Databricks App model |
| Auth | OAuth M2M (service principal) | Databricks Apps require workspace OAuth — PAT tokens are rejected by the App proxy |

---

## Local setup

```bash
# Clone
git clone https://github.com/demonjd2026-afk/skycast-weather-mcp.git
cd skycast-weather-mcp

# Run MCP server (port 8000)
cd mcp_server
pip install -r requirements.txt
python weather_mcp_server.py

# In a second terminal — run dashboard (port 8001)
cd dashboard
pip install -r requirements.txt
python app.py
# Open http://localhost:8001
```

**Smoke-test the MCP server:**

```bash
# List tools
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

# Call a tool
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_current_weather","arguments":{"location":"Chicago"}}}'
```

---

## Databricks deployment

### 1. Push to GitHub

```bash
git init && git add .
git commit -m "Initial commit"
git remote add origin https://github.com/<your-username>/skycast-weather-mcp.git
git push -u origin main
```

### 2. Create a Git folder in Databricks

Workspace → **Add** → **Git folder** → paste repo URL → Create.

### 3. Deploy the MCP server App

Compute → **Apps** → **Create app** → Custom  
Source: Git folder → subfolder `mcp_server/`  
Name: `skycast-weather-mcp` → **Deploy**  
Copy the App URL once Running.

### 4. Deploy the Dashboard App

Same steps, subfolder `dashboard/`, name `skycast-dashboard`.

### 5. Register the MCP server in AI Gateway

AI/ML → **AI Gateway** → **MCPs** → **+ MCP** → Connect an existing MCP server

| Field | Value |
|-------|-------|
| Name | `skycast_weather_mcp` |
| Server URL | `https://<your-app-url>/mcp` |
| Authentication | OAuth M2M |
| Token endpoint | `https://<workspace>.cloud.databricks.com/oidc/v1/token` |
| Client ID | Service principal Application ID |
| Client secret | Generated from the service principal Secrets tab |
| OAuth scope | `all-apis` |

> **Auth note:** Databricks Apps use workspace OAuth — PAT Bearer tokens are silently rejected by the App proxy. Use OAuth M2M with a service principal instead.  
> The App also needs **Share → All workspace users → Can Use** permission for the AI Gateway to reach it.

Click **Create & load tools** — all 5 tools are discovered automatically.

### 6. Create the Agent Bricks agent

AI/ML → **Agents** → **Create agent** → Supervisor Agent  
Tools → **Add a UC MCP Service** → select `main.default.skycast_weather_mcp`  
Instructions → paste contents of `agent_system_prompt.md`

---

## Dashboard

The Flask dashboard (`skycast-dashboard`) shows:

- **Current conditions** for 5 global cities (live from Open-Meteo)
- **7-day forecast** with switchable city tabs — high/low, rain probability, wind
- **Recent agent queries** — logged via a `/log` POST endpoint the agent can call

---

## Key engineering notes

**Broker pattern** — all HTTP calls and response parsing live in `weather_broker.py`. Tool functions in `weather_mcp_server.py` are thin wrappers that validate inputs, call the broker, and catch errors. This separation means adding or changing tools never requires touching HTTP code.

**Transport** — FastMCP's SSE transport (`/sse`) returns HTTP 406 to Databricks AI Gateway's POST-based discovery probes. The correct transport for Databricks is `streamable-http` (`/mcp`).

**Error handling** — every tool catches `ValueError` and `RuntimeError` and returns `{"error": "..."}` rather than raising. The agent's system prompt instructs it to surface these errors clearly and ask for a more specific location name if geocoding fails.

**Non-US alerts** — `get_severe_weather_alerts` calls the NWS API for any location. For non-US coordinates, the API returns an empty result; the broker wraps this in a clean note rather than an error, so the agent can respond gracefully.

---

## Author

**Jayanth Dolai** · Senior Data Engineer  
[LinkedIn](https://www.linkedin.com/in/jayanth-dolai-7b115213a/) · [GitHub](https://github.com/demonjd2026-afk)
