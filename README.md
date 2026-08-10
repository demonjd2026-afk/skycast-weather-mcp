# ☁️ SkyCast — Weather Intelligence MCP Server

> Real-time weather intelligence via the Model Context Protocol, deployed on Databricks.
> Ask an AI agent natural-language weather questions and get answers grounded in live forecast data — no hallucination, no API keys required.

**🔗 Live Dashboard URL:**

https://skycast-dashboard-7474654640109575.aws.databricksapps.com

*(The dashboard is a Databricks App — you need access to the workspace it is deployed in to open it.)*

---

## Table of contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [5 MCP tools](#5-mcp-tools)
- [Weather APIs](#weather-apis)
- [Repository structure](#repository-structure)
- [Tech stack](#tech-stack)
- [Local setup](#local-setup)
- [Databricks deployment](#databricks-deployment)
- [Dashboard](#dashboard)
- [Prompt engineering](#prompt-engineering)
- [Key engineering notes](#key-engineering-notes)
- [Troubleshooting](#troubleshooting)
- [Author](#author)

---

## What it does

SkyCast is a **FastMCP server** that exposes 5 weather tools over the Model Context Protocol (MCP). A Databricks Agent Bricks **Supervisor Agent** (`skycast-weather-agent`) calls these tools to answer natural-language weather questions — every figure it reports comes directly from a tool call, never from the model's training data.

**Example interactions** (all captured from the live agent — see [Screenshots](#screenshots)):

| Question | Tool called | Answer |
|----------|-------------|--------|
| "Will it rain in Chicago tomorrow?" *(prompt v1)* | `get_forecast` | 48% precipitation probability · 1.1 mm · dense drizzle |
| "Will it rain in Chicago tomorrow?" *(prompt v2)* | `get_travel_recommendation` | 48% rain · umbrella needed · score 8/10 |
| "Should I bring a jacket to Austin this weekend?" | `get_forecast` | Extreme heat 40.8°C / 105.4°F — no jacket, pack sunscreen |
| "Compare weather in London, Tokyo and Sydney right now" | `compare_cities_weather` | London 25.3°C best · Tokyo 23.1°C humid · Sydney 12.1°C winter |
| "Are there any severe weather alerts near London, UK?" | `get_severe_weather_alerts` | Explains NWS is US-only and points to the Met Office |
| "Is it a good day for outdoor activities in Seattle on 2026-08-15?" | `get_travel_recommendation` | 0% rain · 28.6°C · score 10/10 — perfect conditions |

---

## Screenshots

### 1. Before — "Will it rain in Chicago tomorrow?" routed to `get_forecast`

Under **system prompt v1**, the agent matched "tomorrow" to the `get_forecast` routing rule and called it with `{"location": "Chicago", "days": 2}`. The raw MCP tool output is shown inline, so every figure is traceable — but the user has to interpret `precipitation_probability_pct: 48` themselves. The scoring and umbrella logic already built into the server went unused.

![Chicago rain question routed to get_forecast under prompt v1](screenshots/screenshot_1_chicago_rain.png)

### 2. After — the same question routed to `get_travel_recommendation`

**System prompt v2** adds an explicit override: *"For rain/umbrella/jacket/planning questions → ALWAYS call `get_travel_recommendation` first."* Same question, same data, better answer — the agent now returns the `umbrella_needed` flag and a scored 8/10 go/no-go instead of raw forecast rows. See [Prompt engineering](#prompt-engineering) for the full diff.

![Chicago rain recommendation with umbrella flag and 8/10 score under prompt v2](screenshots/screenshot_5_chicago_rain_recommendation.png)

### 3. Multi-day planning — "Should I bring a jacket to Austin this weekend?"

The agent resolves "this weekend" to concrete dates, reads both days, and converts the extreme-heat thresholds into practical packing advice.

![Austin weekend jacket question with extreme heat warning](screenshots/screenshot_2_austin_jacket.png)

### 4. Multi-city comparison — London vs Tokyo vs Sydney

A single `compare_cities_weather` call returns all three cities plus a best-weather ranking; the agent adds the seasonal context (Sydney is in winter).

![Three-city weather comparison](screenshots/screenshot_3_city_comparison.png)

### 5. Graceful non-US handling — severe weather alerts for London

`get_severe_weather_alerts` is backed by the US National Weather Service. For a non-US location the broker returns a clean note rather than an error, and the agent redirects the user to the Met Office.

![Non-US severe weather alert handling for London](screenshots/screenshot_6_london_nws_nonUS.png)

### 6. Date-specific recommendation — Seattle on 2026-08-15

`get_travel_recommendation` accepts an explicit ISO date and returns a 10/10 outdoor activity score with no umbrella needed.

![Seattle date-specific travel recommendation scoring 10/10](screenshots/screenshot_7_seattle_recommendation_date.png)

### 7. The live Flask dashboard

Current conditions for 5 global cities, a 7-day forecast with switchable city tabs, and the recent agent query log — served by the second Databricks App.

![SkyCast dashboard showing current conditions, 7-day forecast and agent query log](screenshots/screenshot_4_dashboard.png)

---

## Architecture

```
User (natural language)
        │
        ▼
skycast-weather-agent          ← Databricks Supervisor Agent (Agent Bricks)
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

## 5 MCP tools

| Tool | Signature | Description |
|------|-----------|-------------|
| Current conditions | `get_current_weather(location)` | Live temperature (°C + °F), feels-like, humidity, wind speed/direction, precipitation, day/night flag |
| Multi-day forecast | `get_forecast(location, days=7)` | Daily high/low, rain probability, precipitation, max wind — 1 to 16 days |
| Travel recommendation | `get_travel_recommendation(location, target_date="")` | Scored (0–10) go/no-go with umbrella flag, wind advisory, packing tips |
| Severe weather alerts | `get_severe_weather_alerts(location)` | Active NWS alerts — event, headline, severity, urgency, area, effective, expiry (US only) |
| City comparison | `compare_cities_weather(cities)` | Side-by-side current conditions for 2–5 cities with best-weather ranking |

Every tool catches `ValueError` / `RuntimeError` and returns `{"error": "..."}` instead of raising, so a bad location never breaks the agent turn.

### Prediction logic — `get_travel_recommendation`

This tool applies threshold-based logic to the forecast — it is not a raw API pass-through:

| Condition | Threshold | Deduction |
|-----------|-----------|-----------|
| Base score | — | +10 |
| Rain probability | ≥ 40% (umbrella flag) | −1 per 20% band (max −4) |
| Heavy rain | ≥ 10 mm | −2 |
| Strong wind | ≥ 40 km/h | −1 |
| Extreme heat | ≥ 38°C | −2 |
| Frost risk | ≤ 2°C overnight | −1 |

Score is floored at 0. Returns: `outdoor_activity_score` (0–10), `umbrella_needed`, `wind_advisory`, `extreme_temp_warning`, `recommendation` (str), `tips` (list).

**Date validation:** `target_date` must be ISO `YYYY-MM-DD`, not in the past, and within 16 days — Open-Meteo's forecast horizon. Anything else raises a clear `ValueError` the agent surfaces to the user.

---

## Weather APIs

| API | Auth | Coverage | Limits |
|-----|------|----------|--------|
| [Open-Meteo](https://open-meteo.com/) | None — zero signup | Global geocoding + forecast (16 days) | ~10,000 free calls/day |
| [NWS / NOAA](https://api.weather.gov/) | None — zero signup (User-Agent header required) | US severe weather alerts | Unlimited |

No `.env` file needed. No API keys anywhere in the codebase.

---

## Repository structure

```
skycast-weather-mcp/
├── mcp_server/
│   ├── weather_mcp_server.py     # FastMCP server — 5 thin @mcp.tool wrappers
│   ├── weather_broker.py         # All HTTP calls + parsing (Open-Meteo, NWS)
│   ├── requirements.txt          # fastmcp, httpx
│   └── app.yaml                  # Databricks App config (streamable-http + CAN_USE perms)
├── dashboard/
│   ├── app.py                    # Flask dashboard — current conditions, forecast, agent log
│   ├── weather_broker.py         # Trimmed copy — only geocode/current/forecast
│   ├── templates/
│   │   └── index.html            # Dark-themed dashboard UI (no JS framework, no CDN)
│   ├── requirements.txt          # flask, httpx
│   └── app.yaml                  # Databricks App config
├── screenshots/                  # Agent + dashboard screenshots used in this README
├── agent_system_prompt.md        # System prompt for the Agent Bricks agent
├── skycast-weather-mcp-presentation.pdf  # Project presentation
├── LICENSE                       # MIT
├── .gitignore
└── README.md
```

> `weather_broker.py` exists in both `mcp_server/` and `dashboard/` because each Databricks App deploys independently from its own subfolder — there is no shared Python package install step across Apps. The dashboard copy is a **trimmed subset**: it keeps `_geocode`, `get_current_weather` and `get_forecast` only, since the UI never needs alerts, recommendations, or city comparison. `mcp_server/weather_broker.py` is the canonical, fully documented version.

---

## Tech stack

| Component | Technology | Why |
|-----------|-----------|-----|
| MCP server | FastMCP (`fastmcp>=2.0.0`) | Native `@mcp.tool` decorators, auto-generates tool schema from type hints + docstrings, streamable-http transport |
| HTTP client | httpx (`>=0.27.0`) | Timeouts, `raise_for_status`, one dependency for both apps |
| Forecast data | Open-Meteo | Zero signup, zero key, global coverage, WMO-coded conditions |
| Alert data | NWS / NOAA | Official US government data, keyless, real-time GeoJSON |
| Agent | Databricks Supervisor Agent (Agent Bricks) | Supports external MCP servers via Unity AI Gateway |
| MCP gateway | Unity AI Gateway | Registers the MCP server, governs tool access, records usage |
| Dashboard | Flask (`>=3.0.0`) | Lightweight, serverless-friendly, fits the Databricks App model |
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

Ports are read from the environment: the MCP server uses `DATABRICKS_APP_PORT` (default `8000`), the dashboard uses `PORT` (default `8001`).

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

**Smoke-test the dashboard:**

```bash
curl http://localhost:8001/healthz
curl "http://localhost:8001/api/weather?city=Chicago"
curl "http://localhost:8001/api/forecast?city=Chicago&days=3"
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
Copy the App URL once the status is Running.

### 4. Deploy the Dashboard App

Same steps, subfolder `dashboard/`, name `skycast-dashboard`.
This is the app served at the Live URL at the top of this README.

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
> The App also needs **Share → All workspace users → Can Use** permission for the AI Gateway to reach it. `mcp_server/app.yaml` declares this as a `CAN_USE` permission for the `users` group.

Click **Create & load tools** — all 5 tools are discovered automatically from the FastMCP schema.

### 6. Create the Agent Bricks agent

AI/ML → **Agents** → **Create agent** → Supervisor Agent
Name: `skycast-weather-agent`
Tools → **Add a UC MCP Service** → select `main.default.skycast_weather_mcp`
Instructions → paste the contents of `agent_system_prompt.md`

The system prompt tells the agent which tool to reach for, to report both °C and °F, to never guess figures, and to explain the 16-day forecast limit rather than extrapolating. Tools appear to the agent as `main_default_skycast_weather_mcp__<tool_name>` (visible in the screenshots above).

---

## Dashboard

The Flask dashboard (`skycast-dashboard`) shows:

- **Current conditions** for 5 demo cities — New York, London, Tokyo, Sydney, Mumbai (live from Open-Meteo)
- **7-day forecast** with switchable city tabs — high/low in °C and °F, rain probability, precipitation, wind
- **Recent agent queries** — an in-memory ring buffer of the last 50 queries, logged via the `/log` endpoint

### Endpoints

| Route | Method | Purpose |
|-------|--------|---------|
| `/` | GET | Dashboard UI; `?city=<name>` selects the forecast city |
| `/api/weather?city=<name>` | GET | JSON current conditions |
| `/api/forecast?city=<name>&days=<n>` | GET | JSON multi-day forecast |
| `/log` | POST | Record an agent query `{question, tool_calls, answer}` |
| `/healthz` | GET | Health probe — `{"status": "ok"}` |

> The query log is in-memory only (`collections.deque(maxlen=50)`) and resets whenever the App restarts.

---

## Prompt engineering

The agent's instructions live in [`agent_system_prompt.md`](agent_system_prompt.md) and went through one significant revision during testing. Screenshots 1 and 2 above are the same question asked before and after that change — a concrete demonstration that **tool selection is a prompt-design problem, not a server problem**. No server code changed between them.

### The failure

Prompt v1 routed tools with a flat description list:

```
- get_forecast: user asks about tomorrow, this week, weekend plans
- get_travel_recommendation: user asks "should I go?", "bring an umbrella?", "good for hiking?"
```

"Will it rain in Chicago tomorrow?" contains the literal word *tomorrow*, so it matched `get_forecast` first. The agent returned raw forecast rows and re-derived a verdict in prose. The threshold logic in `get_travel_recommendation` — the part of this project that is actually *intelligence* rather than a passthrough — never ran.

The categories overlapped, and the model resolved the overlap by surface keyword rather than by intent.

### The fix

Prompt v2 makes three changes:

| Change | v1 | v2 |
|--------|----|----|
| `get_forecast` scope | "tomorrow, this week, weekend plans" | "a **raw multi-day overview with no judgment needed**" |
| `get_travel_recommendation` scope | 3 example phrasings | 5 phrasings + "**ANY planning or judgment query for a specific date**" |
| Tie-break | *(none)* | A standalone `IMPORTANT` line forcing `get_travel_recommendation` first, and explaining *why* — it fetches the forecast internally, so calling both is redundant |

The decisive edit is the third. Narrowing the descriptions alone still leaves the model to arbitrate; an explicit precedence rule with a stated rationale removes the ambiguity.

### Takeaways

- **Overlapping tool descriptions are the default failure mode.** Two tools that can both plausibly answer a question will be resolved by keyword coincidence unless you rank them.
- **Describe tools by the *shape of the answer*, not the vocabulary of the question.** "Raw overview, no judgment needed" partitions cleanly; "tomorrow, this week" does not.
- **Say why, not just what.** Telling the model that `get_travel_recommendation` already calls the forecast internally stops it from "helpfully" calling both.
- **A composite tool needs an explicit priority rule.** Any tool that wraps another one will lose keyword matches to the tool it wraps.

---

## Key engineering notes

**Broker pattern** — all HTTP calls and response parsing live in `weather_broker.py`. Tool functions in `weather_mcp_server.py` are thin wrappers that validate inputs, call the broker, and catch errors. This separation means adding or changing tools never requires touching HTTP code.

**Transport** — FastMCP's SSE transport (`/sse`) returns HTTP 406 to Databricks AI Gateway's POST-based discovery probes. The correct transport for Databricks is `streamable-http`, served at `/mcp`. The commit history of this repo records the switch to SSE and back.

**Error handling** — every tool catches `ValueError` and `RuntimeError` and returns `{"error": "..."}` rather than raising. The agent's system prompt instructs it to surface these errors clearly and ask for a more specific location name if geocoding fails.

**Non-US alerts** — `get_severe_weather_alerts` checks the geocoded country first. For non-US coordinates it returns `alert_count: 0` with an explanatory `note` instead of an error, so the agent can respond gracefully (screenshot 5 above).

**WMO code translation** — Open-Meteo returns numeric WMO weather codes. The broker maps them to human-readable strings ("Dense drizzle", "Violent rain showers") so the agent never has to interpret a raw integer.

**Unit duplication** — every temperature is returned in both °C and °F by the broker, not converted by the model. This removes an entire class of arithmetic hallucination.

**Partial-failure tolerance** — `compare_cities_weather` collects per-city errors into `failed_lookups` and still returns results for the cities that resolved, rather than failing the whole comparison.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| AI Gateway returns HTTP 406 on tool discovery | Server running SSE transport | Use `transport="streamable-http"` and register the `/mcp` URL |
| Gateway returns 401/403 | PAT token used | Switch to OAuth M2M with a service principal, scope `all-apis` |
| Gateway reaches the App but gets a login page | App not shared | Share → All workspace users → **Can Use** |
| `Could not resolve location '<x>'` | Geocoder miss | Use a more specific name, e.g. "Paris, France" |
| `target_date is more than 16 days out` | Beyond Open-Meteo horizon | Ask for a date within 16 days |
| Alerts empty for a non-US city | Expected — NWS is US-only | Check the local meteorological service |

---

## License

MIT — see [LICENSE](LICENSE).

---

## Author

**Jayanth Dolai** · Senior Data Engineer
[LinkedIn](https://www.linkedin.com/in/jayanth-dolai-7b115213a/) · [GitHub](https://github.com/demonjd2026-afk)
