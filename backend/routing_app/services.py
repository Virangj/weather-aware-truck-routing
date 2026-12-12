"""External API clients and route/checkpoint construction.

APIs used (all free, no key required):
- Geocoding: Open-Meteo — https://geocoding-api.open-meteo.com (Nominatim fallback)
- Routing:   OSRM public demo server — https://router.project-osrm.org
- Weather:   Open-Meteo — https://api.open-meteo.com

All three calls are wrapped so a failure raises UpstreamError, which the
view turns into a clean 502 JSON response instead of a crash.
"""

import math
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from .risk import (
    classify_checkpoint,
    kmh_to_mph,
    mm_to_in_per_hr,
    cm_to_in_per_hr,
)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

HEADERS = {"User-Agent": "spotter-weather-routing/1.0 (assessment demo)"}
TIMEOUT = 20  # seconds per upstream request
EARTH_RADIUS_MILES = 3958.8
METERS_PER_MILE = 1609.34


class UpstreamError(Exception):
    """An external API failed or returned something unusable."""


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles between two lat/lon points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def geocode(query):
    """Resolve a place name to (lat, lon, display_name).

    Primary: Open-Meteo's geocoding API (free, no key). Nominatim is kept
    as a fallback, but it returns non-JSON block pages to some datacenter
    IPs (observed on Render), so it cannot be the only path.
    """
    # Normalise punctuation people actually type: "Malad/ Mumbai",
    # "Dallas - TX", extra spaces. Commas are kept (state suffix).
    query = re.sub(r"[/\\|;:()\[\]{}<>@#]+", " ", query)
    query = re.sub(r"\s+", " ", query).strip(" ,")
    try:
        return _geocode_open_meteo(query)
    except UpstreamError:
        return _geocode_nominatim(query)


def _open_meteo_search(name, count=5):
    # One retry: the geocoding API occasionally rate-limits datacenter
    # IPs, and a single transient failure should not fail the trip.
    last_exc = None
    for attempt in range(2):
        try:
            resp = requests.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={
                    "name": name,
                    "count": count,
                    "language": "en",
                    "format": "json",
                },
                headers=HEADERS,
                timeout=TIMEOUT,
            )
            resp.raise_for_status()
            return resp.json().get("results") or []
        except (requests.RequestException, ValueError) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(1.5)
    raise last_exc


def _geocode_open_meteo(query):
    # "Dallas, TX" -> search "Dallas", prefer a result in Texas if the
    # suffix names a state/region we can match.
    # "Malad Mumbai" -> the full phrase finds nothing, so search "Malad"
    # and pick the candidate nearest to the context place ("Mumbai").
    name, _, suffix = query.partition(",")
    name = name.strip() or query.strip()
    suffix = suffix.strip().lower()
    try:
        results = _open_meteo_search(name)
        context_words = []
        if not results and len(name.split()) > 1:
            words = name.split()
            context_words = words[1:]
            results = _open_meteo_search(words[0], count=10)
    except (requests.RequestException, ValueError, AttributeError) as exc:
        raise UpstreamError(f"Geocoding service unavailable: {exc}")
    if not results:
        raise UpstreamError(f"Could not find a location for '{query}'.")
    chosen = results[0]
    if suffix:
        for r in results:
            region = (r.get("admin1") or "").lower()
            if suffix == region or region.startswith(suffix):
                chosen = r
                break
    elif context_words and len(results) > 1:
        try:
            context = _open_meteo_search(" ".join(context_words), count=1)
        except (requests.RequestException, ValueError, AttributeError):
            context = []
        if context:
            clat, clon = context[0]["latitude"], context[0]["longitude"]
            chosen = min(
                results,
                key=lambda r: haversine_miles(
                    clat, clon, r["latitude"], r["longitude"]
                ),
            )
    display = ", ".join(
        part
        for part in (chosen.get("name"), chosen.get("admin1"), chosen.get("country"))
        if part
    )
    return float(chosen["latitude"]), float(chosen["longitude"]), display or query


def _geocode_nominatim(query):
    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={"q": query, "format": "json", "limit": 1},
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise UpstreamError(f"Geocoding service unavailable: {exc}")
    try:
        results = resp.json()
    except ValueError:
        raise UpstreamError("Geocoding service returned an unreadable response.")
    if not results:
        raise UpstreamError(f"Could not find a location for '{query}'.")
    first = results[0]
    return float(first["lat"]), float(first["lon"]), first.get("display_name", query)


def get_routes(origin, destination):
    """Ask OSRM for up to 3 alternative driving routes.

    The OSRM public demo server often returns only 1 alternative for a
    corridor even when asked for 3, so we build the extra options
    ourselves: one direct route plus two routes forced through a via-point
    offset to either side of the straight line between origin and
    destination. OSRM snaps the via-point to the nearest road, so each
    via-route is a real, drivable alternative. Near-duplicates (a via-point
    that snapped back onto the direct route) are dropped and retried with
    a larger offset.

    Returns a list of dicts: geometry (list of [lon, lat]), distance_miles,
    duration_seconds. Fewer than 3 routes are returned only if no distinct
    alternative exists.
    """
    direct = _osrm_route([origin, destination])
    routes = [direct] if direct else []
    if not direct:
        raise UpstreamError("Routing service could not find a route for this trip.")

    straight_miles = haversine_miles(origin[0], origin[1], destination[0], destination[1])
    mid_lat = (origin[0] + destination[0]) / 2
    mid_lon = (origin[1] + destination[1]) / 2
    base_bearing = _bearing(origin[0], origin[1], destination[0], destination[1])

    for side in (+1, -1):
        if len(routes) >= 3:
            break
        # Via-point offsets scale with trip length so short trips get
        # sensible detours too.
        offsets = (
            max(15, round(straight_miles * 0.08)),
            max(30, round(straight_miles * 0.17)),
            max(50, round(straight_miles * 0.30)),
        )
        for offset_miles in offsets:
            via_lat, via_lon = _destination_point(
                mid_lat, mid_lon, base_bearing + 90 * side, offset_miles
            )
            alt = _osrm_route([origin, (via_lat, via_lon), destination])
            if alt and not _is_duplicate(alt, routes):
                routes.append(alt)
                break

    # Drop absurd detours: on a short trip the via-point offsets can
    # produce alternatives many times longer than the direct route.
    # Fewer than 3 routes is better than a nonsensical option.
    routes = [routes[0]] + [
        r for r in routes[1:] if r["distance"] <= 1.6 * routes[0]["distance"]
    ]

    out = []
    for r in routes:
        out.append(
            {
                "geometry": r["geometry"]["coordinates"],
                "distance_miles": r["distance"] / METERS_PER_MILE,
                "duration_seconds": r["duration"],
            }
        )
    return out


def _osrm_route(points):
    """One OSRM call for a list of (lat, lon) waypoints. Returns the raw
    route dict or None on failure (a single failed alternative must not
    kill the whole request)."""
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    url = f"https://router.project-osrm.org/route/v1/driving/{coords}"
    try:
        resp = requests.get(
            url,
            params={"overview": "full", "geometries": "geojson", "steps": "false"},
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
    except requests.RequestException:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    if data.get("code") != "Ok" or not data.get("routes"):
        return None
    return data["routes"][0]


def _is_duplicate(candidate, existing_routes):
    """True if the candidate is essentially the same route as one already
    kept (distance and duration both within 1%)."""
    for r in existing_routes:
        if (
            abs(candidate["distance"] - r["distance"]) / r["distance"] < 0.01
            and abs(candidate["duration"] - r["duration"]) / r["duration"] < 0.01
        ):
            return True
    return False


def _bearing(lat1, lon1, lat2, lon2):
    """Initial bearing in degrees from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    x = math.sin(dlmb) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def _destination_point(lat, lon, bearing_deg, dist_miles):
    """Point `dist_miles` away from (lat, lon) along `bearing_deg`."""
    ang = dist_miles / EARTH_RADIUS_MILES
    br = math.radians(bearing_deg)
    p1 = math.radians(lat)
    l1 = math.radians(lon)
    p2 = math.asin(
        math.sin(p1) * math.cos(ang) + math.cos(p1) * math.sin(ang) * math.cos(br)
    )
    l2 = l1 + math.atan2(
        math.sin(br) * math.sin(ang) * math.cos(p1),
        math.cos(ang) - math.sin(p1) * math.sin(p2),
    )
    return math.degrees(p2), math.degrees(l2)


def build_checkpoints(geometry, distance_miles, duration_seconds,
                      interval_miles, departure):
    """Place checkpoints every `interval_miles` along a route geometry.

    ETA at each checkpoint is interpolated by distance: the truck is assumed
    to cover the route at a constant average speed (total distance / total
    duration from OSRM). The final checkpoint is always the destination.

    Returns a list of dicts with lat, lon, miles_from_origin, segment_miles
    (miles from this checkpoint to the next one / destination) and eta.
    """
    # Cumulative distance along the geometry.
    cumulative = [0.0]
    for i in range(1, len(geometry)):
        prev_lon, prev_lat = geometry[i - 1]
        lon, lat = geometry[i]
        cumulative.append(
            cumulative[-1] + haversine_miles(prev_lat, prev_lon, lat, lon)
        )
    total = cumulative[-1] if cumulative[-1] > 0 else distance_miles

    targets = []
    d = interval_miles
    while d < total:
        targets.append(d)
        d += interval_miles
    targets.append(total)  # destination

    checkpoints = []
    for target in targets:
        # Find the geometry segment containing `target` miles and interpolate.
        idx = next(
            (i for i, c in enumerate(cumulative) if c >= target),
            len(cumulative) - 1,
        )
        if idx == 0:
            lon, lat = geometry[0]
            frac = 0.0
        else:
            seg_len = cumulative[idx] - cumulative[idx - 1]
            frac = (target - cumulative[idx - 1]) / seg_len if seg_len else 0.0
            lon0, lat0 = geometry[idx - 1]
            lon1, lat1 = geometry[idx]
            lon = lon0 + frac * (lon1 - lon0)
            lat = lat0 + frac * (lat1 - lat0)
        fraction_of_trip = target / total if total else 0.0
        eta = departure + timedelta(seconds=duration_seconds * fraction_of_trip)
        checkpoints.append(
            {
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "miles_from_origin": round(target, 1),
                "eta": eta,
            }
        )

    # Segment miles: distance covered *to reach* this checkpoint from the
    # previous one (from the origin for the first checkpoint). Summed over
    # all checkpoints this equals the full trip distance, so Severe/High
    # miles are the miles actually driven under that risk level.
    prev = 0.0
    for cp in checkpoints:
        cp["segment_miles"] = round(cp["miles_from_origin"] - prev, 1)
        prev = cp["miles_from_origin"]
    return checkpoints


def fetch_weather(checkpoints):
    """Fetch hourly Open-Meteo forecasts for all checkpoints in one call.

    Open-Meteo accepts comma-separated latitudes/longitudes and returns one
    hourly series per location, in the same order. Wind is requested in km/h,
    precipitation in mm and snowfall in cm; conversions happen in risk.py.

    Returns a list (one entry per checkpoint) of dicts with the hourly
    series, or None for a checkpoint whose series is missing.
    """
    if not checkpoints:
        return []
    lats = ",".join(str(cp["lat"]) for cp in checkpoints)
    lons = ",".join(str(cp["lon"]) for cp in checkpoints)
    try:
        resp = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": lats,
                "longitude": lons,
                "hourly": "wind_speed_10m,precipitation,snowfall",
                "temperature_unit": "fahrenheit",
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
                "timezone": "UTC",
                "forecast_days": 16,
            },
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise UpstreamError(f"Weather service unavailable: {exc}")
    try:
        data = resp.json()
    except ValueError:
        raise UpstreamError("Weather service returned an unreadable response.")
    if isinstance(data, dict) and data.get("error"):
        raise UpstreamError(
            f"Weather service error: {data.get('reason', 'unknown reason')}"
        )
    series = data if isinstance(data, list) else [data]
    out = []
    for entry in series:
        hourly = entry.get("hourly") or {}
        times = hourly.get("time") or []
        out.append(
            {
                "times": [
                    # Open-Meteo returns naive ISO times in the requested
                    # timezone (UTC here); attach tzinfo so comparisons work.
                    datetime.fromisoformat(t.replace("Z", "+00:00")).replace(
                        tzinfo=timezone.utc
                    )
                    for t in times
                ],
                "wind_kmh": hourly.get("wind_speed_10m") or [],
                "precip_mm": hourly.get("precipitation") or [],
                "snow_cm": hourly.get("snowfall") or [],
            }
        )
    # Pad/truncate to match checkpoints.
    while len(out) < len(checkpoints):
        out.append(None)
    return out[: len(checkpoints)]


def weather_at(series, when):
    """Pick the hourly forecast entry nearest to `when` (UTC).

    Returns (wind_mph, rain_in_hr, snow_in_hr) or None if the series has no
    usable data (e.g. departure is beyond the 16-day forecast window).
    """
    if not series or not series["times"]:
        return None
    when_utc = when.astimezone(timezone.utc) if when.tzinfo else when.replace(
        tzinfo=timezone.utc
    )
    idx = min(range(len(series["times"])), key=lambda i: abs(series["times"][i] - when_utc))
    # Only use the forecast if it is within 3 hours of the requested time;
    # beyond that the data is not a forecast for this trip.
    if abs(series["times"][idx] - when_utc) > timedelta(hours=3):
        return None
    wind = series["wind_kmh"][idx] if idx < len(series["wind_kmh"]) else None
    rain = series["precip_mm"][idx] if idx < len(series["precip_mm"]) else None
    snow = series["snow_cm"][idx] if idx < len(series["snow_cm"]) else None
    if wind is None and rain is None and snow is None:
        return None
    return (
        kmh_to_mph(wind or 0.0),
        mm_to_in_per_hr(rain or 0.0),
        cm_to_in_per_hr(snow or 0.0),
    )


def attach_weather(checkpoints, series_list, load_weight_lb, departure):
    """Classify every checkpoint using its ETA weather and the load rules.

    Also attaches a compact 0-48h forecast (one entry per hour from the
    departure time) per checkpoint, so the frontend heatmap slider can
    re-classify risk at any hour offset without another network request.
    The frontend applies the same thresholds (see frontend/src/risk.js,
    which mirrors routing_app/risk.py).
    """
    for cp, series in zip(checkpoints, series_list):
        w = weather_at(series, cp["eta"]) if series else None
        if w is None:
            cp["weather"] = None
            cp["risk"] = {
                "wind": None, "rain": None, "snow": None,
                "level": None, "level_name": "No data",
            }
        else:
            wind_mph, rain_in_hr, snow_in_hr = w
            cp["weather"] = {
                "wind_mph": round(wind_mph, 1),
                "rain_in_hr": round(rain_in_hr, 2),
                "snow_in_hr": round(snow_in_hr, 2),
            }
            cp["risk"] = classify_checkpoint(wind_mph, rain_in_hr, snow_in_hr, load_weight_lb)
        cp["forecast_48h"] = forecast_window(series, departure) if series else []
    return checkpoints


def forecast_window(series, departure, hours=48):
    """Hourly converted weather for offsets 0..`hours` from departure."""
    out = []
    for offset in range(hours + 1):
        when = departure + timedelta(hours=offset)
        w = weather_at(series, when)
        if w is None:
            out.append({"hour_offset": offset, "wind_mph": None,
                        "rain_in_hr": None, "snow_in_hr": None})
        else:
            wind_mph, rain_in_hr, snow_in_hr = w
            out.append({
                "hour_offset": offset,
                "wind_mph": round(wind_mph, 1),
                "rain_in_hr": round(rain_in_hr, 2),
                "snow_in_hr": round(snow_in_hr, 2),
            })
    return out
