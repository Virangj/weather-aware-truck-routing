# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver choose the safest route
based on **weather, load weight, and travel time**. Built for the Spotter.Ai
Full Stack Developer take-home assessment.

Enter an origin, destination, departure date/time and load weight. The app
generates 3 route options, samples the weather at each checkpoint's estimated
arrival time, classifies the risk with the brief's risk/load rules, recommends
the best route, and shows everything on a Leaflet map — including a weather
heatmap along the trip corridor with a 0–48 hour forecast slider.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | React 18 + Vite, Leaflet (OpenStreetMap tiles) |
| Backend | Django 5.1 (plain `JsonResponse` views — no DRF needed), `requests` |
| Routing | OSRM public demo server (`router.project-osrm.org`) |
| Geocoding | Open-Meteo (Nominatim fallback) |
| Weather | Open-Meteo (free, no API key) |

No API keys are required anywhere. All routing, weather and risk logic
lives in the backend; the frontend is presentation + map only (except the
heatmap slider, which re-classifies the forecast the backend already sent —
see `frontend/src/risk.js`, a mirror of `backend/routing_app/risk.py`).

## Quick start

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py check
python manage.py test        # 14 tests: risk bands, load rules, ranking
python manage.py runserver   # http://127.0.0.1:8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev                  # http://localhost:5173 (proxies /api to Django)
npm run build                # production build -> frontend/dist
```

For a production deployment, serve `frontend/dist` from any static host and
point the API base at your Django host (or serve the build through Django).
The dev-only CORS middleware in `backend/config/middleware.py` allows
cross-origin calls locally; replace it with an allow-list before deploying.

## API

### `GET /api/health/`

```json
{ "status": "ok" }
```

### `POST /api/routes/`

Request body:

```json
{
  "origin": "Dallas, TX",
  "destination": "Houston, TX",
  "departure": "2026-12-11T08:00:00Z",
  "load_weight_lb": 35000,
  "interval_miles": 25
}
```

| Field | Notes |
|---|---|
| `origin`, `destination` | Place names, resolved by Open-Meteo geocoding |
| `departure` | ISO 8601 date/time (UTC assumed if no offset given) |
| `load_weight_lb` | 1–100,000 lb |
| `interval_miles` | `10`, `25` (default) or `50` — weather checkpoint spacing |

Response (trimmed — real response from Dallas, TX → Houston, TX, 11 Dec 2026):

```json
{
  "origin": { "lat": 32.7762719, "lon": -96.7968559, "name": "Dallas, Dallas County, Texas, United States" },
  "destination": { "lat": 29.7589382, "lon": -95.3676974, "name": "Houston, Harris County, Texas, United States" },
  "departure": "2026-12-11T08:00:00+00:00",
  "load_weight_lb": 35000.0,
  "interval_miles": 25,
  "routes_returned": 3,
  "routes": [
    {
      "rank": 1,
      "recommended": true,
      "distance_miles": 238.5,
      "duration_minutes": 253,
      "summary": { "severe_miles": 0.0, "high_miles": 0.0, "avg_risk": 0.0, "worst_level": 0, "worst_level_name": "Low" },
      "ranking_reason": "0.0 mi Severe, 0.0 mi High, avg risk 0.00, 253 min",
      "geometry": [[-96.79, 32.77], "..."],
      "checkpoints": [
        {
          "lat": 32.45736, "lon": -96.66341,
          "miles_from_origin": 25, "segment_miles": 25.0,
          "eta": "2026-12-11T08:26:30.705564+00:00",
          "weather": { "wind_mph": 6.6, "rain_in_hr": 0.0, "snow_in_hr": 0.0 },
          "risk": { "wind": 0, "rain": 0, "snow": 0, "level": 0, "level_name": "Low" },
          "forecast_48h": [{ "hour_offset": 0, "wind_mph": 6.6, "rain_in_hr": 0.0, "snow_in_hr": 0.0 }, "..."]
        }
      ]
    }
  ]
}
```

Each route also carries `duration_seconds`, a `geometry` polyline
(`[lon, lat]` pairs) and a `forecast_48h` array (49 hourly entries) per
checkpoint, which powers the heatmap slider. Errors come back as
`{"error": "..."}` — `400` for invalid input, `502` when an upstream
service (geocoding / routing / weather) is unavailable; the UI shows the
message instead of crashing.

## Risk rules (exactly as specified in the brief)

Levels are numbered 0–4: Low, Moderate, High, Severe, No Travel.
Checkpoint risk = worst of wind / rain / snow.

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules:

- ≥55 mph wind → **No Travel** for any load.
- 45–54 mph wind + load > 30,000 lb → **No Travel**.
- 35–44 mph wind + load > 40,000 lb → checkpoint escalated to **Severe**
  (never downgrades a checkpoint that is already Severe / No Travel).

### Unit conversions (Open-Meteo → brief units)

Open-Meteo returns wind in km/h, precipitation in mm/hour and snowfall in
cm/hour. The brief's thresholds are in mph and in/hr:

- Wind: `mph = km/h × 0.621371`
- Rain: `in/hr = mm × 0.0393701`
- Snow: `in/hr = cm × 0.393701` (1 cm = 0.393701 in)

Conversions live in `backend/routing_app/risk.py` and are covered by tests.

### Route recommendation

Routes are ranked by, in order:

1. Fewest Severe miles
2. Fewest High miles
3. Lowest average risk (mean of checkpoint risk levels 0–4)
4. Shortest travel time

The UI shows the ranking reason on every route card
(e.g. `0.0 mi Severe, 0.0 mi High, avg risk 0.00, 253 min`) and the API
returns the same string as `ranking_reason`.

## How the pieces work

1. **Geocode** — origin/destination are resolved with Open-Meteo geocoding (Nominatim fallback).
2. **Routes** — OSRM is asked for a direct route. The public OSRM demo
   server usually returns only one alternative per corridor even when asked
   for three, so two more options are built by routing through via-points
   offset to either side of the straight line (offsets scale with trip
   length: ~8% / ~17% / ~30% of the straight-line distance). OSRM snaps
   each via-point to the nearest road. Near-duplicates (distance and
   duration both within 1% of a route already kept) are dropped and retried
   with a larger offset. If fewer than 3 distinct routes exist, the app
   returns what exists and says so.
3. **Checkpoints** — placed every 10 / 25 / 50 miles along each route's
   geometry (haversine distance along the polyline; the destination is
   always the final checkpoint). ETA at each checkpoint is interpolated by
   distance at the route's average speed (OSRM total distance / duration).
4. **Weather** — one Open-Meteo request fetches hourly forecasts for all
   checkpoints of a route (comma-separated lat/lon). The hourly entry
   nearest each checkpoint's ETA is used. Forecast window is 16 days.
5. **Risk + ranking** — each checkpoint is classified with the load rules;
   each route is summarised (Severe/High miles, average risk, worst level)
   and ranked.
6. **Heatmap** — the response includes a compact 0–48h hourly forecast per
   checkpoint. The slider re-classifies risk at the selected hour offset
   entirely in the browser, so it is instant and needs no extra requests.

## Assumptions & known limits

- **Constant average speed.** ETAs assume the truck covers the route at
  its OSRM average speed. Real traffic, rest stops and speed limits are
  not modelled.
- **Hourly weather.** Open-Meteo is hourly; the forecast entry nearest the
  ETA is used (within 3 hours, otherwise the checkpoint is marked
  "No data" and excluded from the average risk).
- **Departure beyond the forecast window.** Open-Meteo forecasts 16 days
  ahead. A departure further out returns "No data" checkpoints rather than
  invented weather.
- **Severe/High miles.** Each checkpoint "covers" the miles driven to reach
  it from the previous checkpoint (from the origin for the first), so the
  miles sum to the full trip distance.
- **OSRM demo server.** The public server is rate-limited and meant for
  demos; for production use, run your own OSRM instance or a commercial
  routing API. The routing code is isolated in `services._osrm_route`, so
  swapping providers is a small change.
- **No persistence.** Trips are not saved; each search is a fresh request.
- **Dev CORS is permissive** (`Access-Control-Allow-Origin: *`) — tighten
  before deploying.

## Project layout

```
spotter-assessment/
├── README.md
├── .gitignore
├── backend/
│   ├── requirements.txt          # Django 5.1.4, requests 2.32.3 (pinned)
│   ├── manage.py
│   ├── config/                   # settings, urls, wsgi, dev CORS middleware
│   └── routing_app/
│       ├── risk.py               # thresholds, conversions, load rules, ranking
│       ├── services.py           # Open-Meteo / OSRM clients, checkpoints
│       ├── views.py              # POST /api/routes/, GET /api/health/
│       ├── urls.py
│       └── tests.py              # 14 tests, run offline
└── frontend/
    ├── package.json              # react, react-dom, leaflet, vite
    ├── vite.config.js            # dev proxy /api -> Django :8000
    └── src/
        ├── App.jsx               # form, route cards, checkpoint table, heatmap slider
        ├── MapView.jsx           # Leaflet map: routes, checkpoints, popups
        ├── risk.js               # risk thresholds mirrored for the heatmap slider
        └── main.jsx / index.css
```

## Loom walkthrough outline (5–10 min)

Record against the live app (backend on :8000, frontend on :5173), using
Dallas, TX → Houston, TX, departing tomorrow 08:00, 35,000 lb, 25-mile
checkpoints as the demo trip.

| Time | Section | What to show |
|---|---|---|
| 0:00–0:45 | Intro | The problem: a driver picking a route on weather + load, not just time. Tour of the form. |
| 0:45–2:00 | The three routes | Submit the demo trip. Show the 3 route cards, the Recommended badge and the ranking reason on each card. Explain the ranking order (Severe miles → High miles → avg risk → time). |
| 2:00–3:30 | Map & checkpoints | The Leaflet map: all 3 routes, checkpoint dots coloured by risk, click a checkpoint for ETA + wind/rain/snow. Scroll the checkpoint table for the selected route. |
| 3:30–4:30 | Heatmap slider | Turn on the heatmap, drag 0–48h, show the corridor recolouring and the timestamp updating. Explain it re-uses the forecast already fetched (no extra requests). |
| 4:30–5:30 | Load rules | Change the load to 45,000 lb and re-run; point out how a windy checkpoint escalates. (If the demo weather is calm, show the rule in `risk.py` and the passing tests instead.) |
| 5:30–7:00 | Code tour | Backend: `risk.py` (thresholds + conversions), `services.py` (OSRM via-point alternatives, checkpoint ETAs, one Open-Meteo call per route). Frontend: `App.jsx` + `MapView.jsx`. |
| 7:00–8:00 | Tests & verification | Run `python manage.py test` (14 tests) and `npm run build`; show the live API response in the terminal. |
| 8:00–9:00 | Assumptions & limits | Constant-speed ETAs, hourly weather, OSRM demo server, 16-day forecast window, no persistence. Close. |

Keep it under 10 minutes — if a section runs long, trim the code tour,
not the demo.
