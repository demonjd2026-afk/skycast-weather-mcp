# SkyCast – Weather Prediction MCP Server + Databricks Agent

> **Day 3 Homework** — Pattern borrowed from [`databricks-lakebase-app-day-3`](https://github.com/EcZachly/databricks-lakebase-app-day-3) (Alpaca paper-trading MCP).  
> Weather API: **Open-Meteo** (no API key, no signup) + **NWS** (US alerts, no key).

---

## Architecture

```
User (natural language)
        │
        ▼
Agent Bricks agent  ──(MCP tool calls)──►  mcp_server/weather_mcp_server.py
                                                    │
                                          weather_broker.py
                                            │             │
                                     Open-Meteo API    NWS API
                                  (geocode + forecast)  (US alerts)

dashboard/app.py  ◄──(reads same broker)──► Open-Meteo API
```

Two separate Databricks Apps from the same Git repo, same as Day 3:

| App | Subfolder | Purpose |
|-----|-----------|---------|
| `skycast-weather-mcp` | `mcp_server/` | FastMCP server — MCP tool calls from Agent Bricks |
| `skycast-dashboard` | `dashboard/` | Flask UI — live conditions, 7-day forecast, agent query log |

---

## Tools (5 total)

| # | Tool name | Description |
|---|-----------|-------------|
| 1 | `get_current_weather(location)` | Live temperature, conditions, humidity, wind |
| 2 | `get_forecast(location, days)` | Daily high/low, rain probability, wind — up to 16 days |
| 3 | `get_travel_recommendation(location, target_date)` | **Derived judgement** — umbrella flag, outdoor score 0–10, tips |
| 4 | `get_severe_weather_alerts(location)` | NWS active alerts (US only; returns clean note for non-US) |
| 5 | `compare_cities_weather(cities)` | Side-by-side current conditions for 2–5 cities |

Tool 3 is the "prediction" tool: it applies threshold logic (rain ≥ 40 %, wind ≥ 40 km/h,
heat ≥ 38 °C, frost ≤ 2 °C) and produces a scored recommendation — it never just echoes
the raw API.

---

## Weather API

| API | Auth | Coverage |
|-----|------|----------|
| [Open-Meteo](https://open-meteo.com/) | None — zero signup | Global, ~10,000 calls/day |
| [NWS (weather.gov)](https://api.weather.gov/) | None | US alerts only |

No secrets needed. No `.env` required to run locally.

---

## Repository structure

```
skycast-weather-mcp/
├── mcp_server/
│   ├── weather_mcp_server.py   # FastMCP server — thin @mcp.tool wrappers
│   ├── weather_broker.py       # All HTTP calls + parsing (Open-Meteo, NWS)
│   ├── requirements.txt
│   └── app.yaml                # Databricks App config
├── dashboard/
│   ├── app.py                  # Flask dashboard
│   ├── weather_broker.py       # Duplicate (each App deploys independently)
│   ├── templates/
│   │   └── index.html
│   ├── requirements.txt
│   └── app.yaml
├── agent_system_prompt.md      # Paste this into Agent Bricks
├── .env.example
├── .gitignore
└── README.md
```

---

## Local setup (test before Databricks deploy)

```bash
# 1. Clone the repo
git clone https://github.com/<your-username>/skycast-weather-mcp.git
cd skycast-weather-mcp

# 2. Run the MCP server locally (port 8000)
cd mcp_server
pip install -r requirements.txt
python weather_mcp_server.py

# 3. In a second terminal — run the dashboard (port 8001)
cd dashboard
pip install -r requirements.txt
python app.py

# Open http://localhost:8001 — live weather loads immediately (no API key needed)
```

**Quick tool smoke-test (curl):**
```bash
# List tools
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

# Call get_current_weather
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_current_weather","arguments":{"location":"Chicago"}}}'
```

---

## Databricks Free Edition — step-by-step

> Uses the same Git folder + Apps UI approach as Day 3 (no CLI required).

### Step 1 — Push the repo to GitHub

```bash
cd skycast-weather-mcp
git init
git add .
git commit -m "Initial SkyCast Weather MCP submission"
git remote add origin https://github.com/<your-username>/skycast-weather-mcp.git
git push -u origin main
```

### Step 2 — Create a Git folder in Databricks

1. In your workspace sidebar → **Workspace** → **Add** → **Git folder**.
2. Paste your GitHub repo URL, choose a folder name (e.g. `skycast-weather-mcp`), click **Create**.
3. Databricks will clone the repo. You'll see both `mcp_server/` and `dashboard/` subfolders.

### Step 3 — Deploy the MCP server App

1. Sidebar → **Compute** → **Apps** → **Create app** → **Custom**.
2. Name it `skycast-weather-mcp`.
3. Under **Source**, choose **Git folder** → select your cloned repo → set subfolder to `mcp_server/`.
4. Click **Deploy**. Wait for the green "Running" status.
5. **Copy the App URL** — you'll need it in Step 5 (looks like `https://skycast-weather-mcp-<hash>.azuredatabricks.net`).

### Step 4 — Deploy the Dashboard App

1. **Compute** → **Apps** → **Create app** → **Custom**.
2. Name it `skycast-dashboard`.
3. Source → Git folder → same repo → subfolder `dashboard/`.
4. **Deploy**. Open the App URL to confirm the dashboard loads with live weather data.

### Step 5 — Register the MCP server as an External MCP

1. Sidebar → **AI & BI** → **AI Gateway** → **MCPs** → **Add MCP** (or **Register external MCP**).
2. Paste the `skycast-weather-mcp` App URL from Step 3 as the server endpoint.  
   *(Databricks expects streamable-HTTP transport — `weather_mcp_server.py` already uses this.)*
3. Name it `skycast-weather` → **Save**.
4. Databricks will introspect the server and list all 5 tools automatically.

### Step 6 — Create the Agent Bricks agent

1. Sidebar → **Agents** → **Agent Bricks** → **Create agent**.
2. Choose **Custom LLM** agent type.
3. Under **Tools**, click **Add tool** → **External MCP** → select `skycast-weather`.  
   Enable all 5 tools (or start with the first 3 and add the rest after testing).
4. Under **System prompt**, paste the full contents of `agent_system_prompt.md`.
5. Click **Evaluate** to run auto-evaluation against sample prompts.
6. **Deploy** the agent.

### Step 7 — Test the agent

Chat with the deployed agent using the prompts in the Demo section below.
Watch queries appear in the dashboard's "Recent Agent Queries" panel in near real time.

---

## Agent Demo — 3 sample questions and answers

### Q1: "Will it rain in Chicago tomorrow?"

**Tool called:** `get_travel_recommendation(location="Chicago", target_date="2026-08-09")`

**Agent answer:**
> Looking at tomorrow's forecast for Chicago, Illinois, United States:
> - **Conditions:** Partly cloudy
> - **High:** 28°C (82.4°F) · **Low:** 19°C (66.2°F)
> - **Rain probability:** 25% — below the 40% threshold
> - **Umbrella needed:** No
> - **Outdoor activity score:** 8/10
>
> Tomorrow looks pleasant in Chicago. No umbrella needed — rain probability is only 25%.
> Comfortable temperatures in the high 20s. Great day for being outside!

---

### Q2: "Should I bring a jacket to Austin this weekend?"

**Tools called:**
1. `get_travel_recommendation(location="Austin", target_date="2026-08-15")`  *(Saturday)*
2. `get_travel_recommendation(location="Austin", target_date="2026-08-16")`  *(Sunday)*

**Agent answer:**
> **Saturday (Aug 15):** Clear sky · High 39°C (102.2°F) / Low 26°C (78.8°F) · Score: 4/10  
> ⚠️ Extreme heat warning — 39°C exceeds the 38°C threshold. Stay hydrated, avoid midday sun.  
> No jacket needed — but sunscreen and water are essential.
>
> **Sunday (Aug 16):** Partly cloudy · High 37°C (98.6°F) / Low 25°C (77°F) · Score: 6/10  
> Still hot but a degree cooler. Same advice applies.
>
> **Summary:** Skip the jacket — Austin this weekend is hot. Pack light, breathable clothing,
> sunscreen, and plenty of water. Outdoor activity is doable in the morning/evening, not midday.

---

### Q3: "Is there any severe weather near Houston right now?"

**Tools called:**
1. `get_current_weather(location="Houston, TX")`
2. `get_severe_weather_alerts(location="Houston, TX")`

**Agent answer:**
> **Current conditions in Houston, Texas, United States:**
> 30°C (86°F), Partly cloudy, Humidity 72%, Wind 15 km/h.
>
> **NWS Active Alerts:** 1 alert found  
> 🟡 **Heat Advisory** · Severity: Moderate · Urgency: Expected  
> Area: Harris County · Effective: 2026-08-09T12:00Z · Expires: 2026-08-09T21:00Z  
> Heat index values up to 105°F (40.6°C) expected during peak afternoon hours.
>
> Take the Heat Advisory seriously — limit outdoor exertion between noon and 7 PM.

---

## Notes

- `mcp_server/` and `dashboard/` each contain their own copy of `weather_broker.py`
  for the same reason Day 3 does: each Databricks App deploys independently from its
  own subfolder, so shared code must be co-located with each app.
- No secrets are needed or committed. Open-Meteo and NWS are completely free and keyless.
- If you later switch to WeatherAPI.com (paid, for historical data or more granular hourly
  forecasts), follow the `_secret()` / `WorkspaceClient().secrets.get_secret()` pattern
  from Day 3's `alpaca_broker.py` and store the key under a Databricks secret scope.
