# Deploy + submit — Spotter.Ai Weather-Aware Truck Routing

Due ~Mon 14 Dec. The app is built and verified; this file covers the two
deliverables still open: **host it live** and **record the Loom**.

## What changed since the first zip (v1)

The v1 zip runs locally but cannot deploy as-is. v2 fixes that — 5 small
changes, no logic touched:

1. `frontend/src/App.jsx` — the API URL now comes from `VITE_API_URL`
   (empty locally, so the Vite proxy to `:8000` still works unchanged).
2. `backend/config/middleware.py` — answers CORS preflight (`OPTIONS`)
   with 200. Without this, a cross-origin `POST` from Vercel to Render
   fails before it reaches the view (the view only accepts POST, so the
   preflight got a 405). Verified: preflight now returns 200 with the
   CORS headers.
3. `backend/requirements.txt` — added `gunicorn` (Render needs it).
4. `backend/config/settings.py` — `SECRET_KEY` and `DEBUG` now read from
   the environment (Render sets them; local defaults unchanged).
5. New files: `render.yaml`, `frontend/vercel.json`,
   `backend/.env.example`, `frontend/.env.example`.

Verified 11 Dec: `manage.py check` clean, all 14 tests pass, `/api/health/`
returns `{"status": "ok"}`, OPTIONS preflight 200, and `npm run build`
with `VITE_API_URL` set bakes the backend URL into the bundle.

## Deploy (about 20 minutes, both free)

**1. Push the code** — v2 zip, or add these files as a second commit if
v1 is already on GitHub. Push the whole `spotter-assessment` folder as
the repo root.

**2. Backend on Render (free)**
- render.com → New → Web Service → pick the repo → it finds
  `render.yaml` automatically → Create. (Blueprint deploy.)
- Wait for the build, then open the URL Render gives you
  (e.g. `https://spotter-routing-api.onrender.com`) and check
  `/api/health/` shows `{"status": "ok"}`.
- Note the exact URL — you need it in the next step.
- Free services sleep after inactivity: the first request after a pause
  takes ~30–60s to wake. Warm it up (open `/api/health/`) before you
  demo or record, and before you send the link to Ena.

**3. Frontend on Vercel (free)**
- vercel.com → Add New → Project → import the same repo.
- Set **Root Directory** to `frontend`.
- Environment variable: `VITE_API_URL` = your Render URL from step 2,
  no trailing slash. (Vite bakes this in at build time, so set it
  *before* the first deploy — changing it later needs a redeploy.)
- Deploy. Open the Vercel URL and run Dallas, TX → Houston, TX,
  tomorrow 08:00, 35,000 lb, 25-mile checkpoints. You should get 3
  routes with the Recommended badge.

If the frontend shows "Could not reach the backend", the backend is
probably asleep — open its `/api/health/` once, wait for `{"status":
"ok"}`, then retry the search.

## ⚠️ Read before you record: Open-Meteo is rate-limiting this network

On 11 Dec, Open-Meteo returned **429 Too Many Requests** for every
request from this machine — even a single-point test — while OSRM and
Nominatim answered fine (200). The app handles it correctly (a clear
502 "Weather service unavailable" instead of a crash), and the same
Dallas → Houston trip worked live on 10 Dec. So this is a network
rate-limit, not a code bug.

What it means for you:
- **Record the Loom from your own machine/network**, not from here —
  your IP is almost certainly not the one being limited.
- Run the demo trip **once** to warm it up, then record. Don't hammer
  the same search repeatedly — each search is 3 weather calls, and
  repeated retries are what trips the limit.
- If a search does fail with the weather error on your machine, wait a
  few minutes and try once more. If it still fails, record the Loom
  against the local app with the tests + code tour carrying the
  weather section, and say so plainly in the video.

## Loom walkthrough (5–10 min) — script

Record against the **live** Vercel URL, warmed up first. Demo trip:
Dallas, TX → Houston, TX, tomorrow 08:00, 35,000 lb, 25-mile
checkpoints. Keep it under 10 minutes — trim the code tour first,
never the demo.

| Time | Say / show |
|---|---|
| 0:00–0:45 | "A trucker picks a route on weather and load, not just time." Tour the form: origin, destination, departure, load weight, checkpoint spacing. |
| 0:45–2:00 | Submit the demo trip. Show the 3 route cards and the Recommended badge. Read one ranking reason aloud and explain the order: fewest Severe miles → fewest High miles → lowest average risk → shortest time. |
| 2:00–3:30 | Map: all 3 routes, checkpoint dots coloured by risk. Click a checkpoint — ETA plus wind, rain, snow. Scroll the checkpoint table for the selected route. |
| 3:30–4:30 | Heatmap: turn it on, drag the 0–48h slider, show the corridor recolouring and the timestamp updating. "This re-uses the forecast already fetched — no extra requests." |
| 4:30–5:30 | Load rules: change the load to 45,000 lb and re-run; point out how a windy checkpoint escalates. If the demo weather is calm, show the rule in `risk.py` and the passing tests instead. |
| 5:30–7:00 | Code tour: `risk.py` (thresholds, unit conversions, load rules), `services.py` (OSRM via-point alternatives, checkpoint ETAs, one Open-Meteo call per route), `App.jsx` + `MapView.jsx`. |
| 7:00–8:00 | Run `python manage.py test` (14 tests) and `npm run build`; show the live API response. |
| 8:00–9:00 | Assumptions, honestly: constant-speed ETAs, hourly weather, OSRM demo server, 16-day forecast window, no trip persistence. Close. |

## Submit — checklist

- [ ] Repo pushed to GitHub (yours, with your commit history)
- [ ] Backend live on Render, `/api/health/` = `{"status": "ok"}`
- [ ] Frontend live on Vercel, demo trip returns 3 routes
- [ ] Loom recorded (5–10 min) and link copied
- [ ] Reply to Ena's email with: GitHub repo link, hosted app link,
      Loom link. One line each, no extra pitch — the work speaks.
- [ ] Keep the repo and the hosted app up until the process ends
      (don't delete the Render/Vercel projects after submitting).
