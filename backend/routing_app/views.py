"""API views.

POST /api/routes/ — the only endpoint that does work. It geocodes the
origin/destination, fetches up to 3 OSRM route alternatives, samples
weather at each checkpoint's ETA from Open-Meteo, classifies risk with the
load rules, and ranks the routes. All heavy logic lives in services.py
and risk.py; this module only validates input, orchestrates, and shapes
the JSON response.
"""

import json
from datetime import datetime, timezone

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from . import services
from .risk import LEVEL_NAMES, rank_routes, score_route

ALLOWED_INTERVALS = (10, 25, 50)


def health(request):
    return JsonResponse({"status": "ok"})


@csrf_exempt
def plan_routes(request):
    if request.method != "POST":
        return JsonResponse({"error": "Use POST."}, status=405)
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Request body must be valid JSON."}, status=400)

    origin_q = (payload.get("origin") or "").strip()
    destination_q = (payload.get("destination") or "").strip()
    departure_raw = (payload.get("departure") or "").strip()
    load_weight = payload.get("load_weight_lb")
    interval = payload.get("interval_miles", 25)

    errors = {}
    if not origin_q:
        errors["origin"] = "Origin is required."
    if not destination_q:
        errors["destination"] = "Destination is required."
    try:
        load_weight = float(load_weight)
        if load_weight <= 0 or load_weight > 100_000:
            errors["load_weight_lb"] = "Load weight must be between 1 and 100,000 lb."
    except (TypeError, ValueError):
        errors["load_weight_lb"] = "Load weight must be a number (lb)."
    try:
        interval = int(interval)
        if interval not in ALLOWED_INTERVALS:
            errors["interval_miles"] = "Interval must be 10, 25 or 50 miles."
    except (TypeError, ValueError):
        errors["interval_miles"] = "Interval must be 10, 25 or 50 miles."
    try:
        departure = datetime.fromisoformat(departure_raw.replace("Z", "+00:00"))
        if departure.tzinfo is None:
            departure = departure.replace(tzinfo=timezone.utc)
    except (ValueError, AttributeError):
        errors["departure"] = "Departure must be an ISO 8601 date/time."
    if errors:
        return JsonResponse({"error": "Invalid input.", "details": errors}, status=400)

    try:
        origin = services.geocode(origin_q)
        destination = services.geocode(destination_q)
        raw_routes = services.get_routes(origin[:2], destination[:2])

        routes = []
        for raw in raw_routes:
            checkpoints = services.build_checkpoints(
                raw["geometry"],
                raw["distance_miles"],
                raw["duration_seconds"],
                interval,
                departure,
            )
            series = services.fetch_weather(checkpoints)
            services.attach_weather(checkpoints, series, load_weight, departure)
            summary = score_route(checkpoints)
            routes.append(
                {
                    "distance_miles": round(raw["distance_miles"], 1),
                    "duration_seconds": int(raw["duration_seconds"]),
                    "duration_minutes": int(round(raw["duration_seconds"] / 60)),
                    "geometry": [[lon, lat] for lon, lat in raw["geometry"]],
                    "checkpoints": [
                        {
                            "lat": cp["lat"],
                            "lon": cp["lon"],
                            "miles_from_origin": cp["miles_from_origin"],
                            "segment_miles": cp["segment_miles"],
                            "eta": cp["eta"].isoformat(),
                            "weather": cp["weather"],
                            "risk": cp["risk"],
                            "forecast_48h": cp["forecast_48h"],
                        }
                        for cp in checkpoints
                    ],
                    "summary": summary,
                }
            )
        rank_routes(routes)
    except services.UpstreamError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    except Exception as exc:  # never return an HTML 500 to the frontend
        return JsonResponse(
            {"error": f"Unexpected server error ({type(exc).__name__}: {exc})"},
            status=502,
        )

    return JsonResponse(
        {
            "origin": {"lat": origin[0], "lon": origin[1], "name": origin[2]},
            "destination": {
                "lat": destination[0],
                "lon": destination[1],
                "name": destination[2],
            },
            "departure": departure.isoformat(),
            "load_weight_lb": load_weight,
            "interval_miles": interval,
            "routes_returned": len(routes),
            "routes": routes,
            "risk_levels": LEVEL_NAMES,
        }
    )
