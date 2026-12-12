"""Risk classification, load rules and route ranking.

Implements the risk table and load rules from the Spotter.Ai brief exactly,
plus the unit conversions from the Open-Meteo responses.

Unit conversions (documented here and in the README):
- Wind: Open-Meteo returns km/h.  mph = km/h * 0.621371
- Rain: Open-Meteo returns precipitation in mm (per hour).  in/hr = mm * 0.0393701
- Snow: Open-Meteo returns snowfall in cm (per hour).  in/hr = cm * 0.393701
  (1 cm = 0.393701 in)
"""

# Risk levels, ordered low -> high. Numeric score is used for averaging.
LOW = 0
MODERATE = 1
HIGH = 2
SEVERE = 3
NO_TRAVEL = 4

LEVEL_NAMES = {
    LOW: "Low",
    MODERATE: "Moderate",
    HIGH: "High",
    SEVERE: "Severe",
    NO_TRAVEL: "No Travel",
}

LEVEL_COLORS = {
    LOW: "#2e9e5b",
    MODERATE: "#e8b93c",
    HIGH: "#e07b39",
    SEVERE: "#d64545",
    NO_TRAVEL: "#7a1f1f",
}

# Conversion factors
KMH_TO_MPH = 0.621371
MM_TO_IN = 0.0393701
CM_TO_IN = 0.393701

# Load-rule thresholds (lb)
LOAD_NO_TRAVEL_WIND_MPH = 55          # >= 55 mph -> No Travel, any load
LOAD_HEAVY_NO_TRAVEL_WIND_LO = 45     # 45-54 mph + >30,000 lb -> No Travel
LOAD_HEAVY_NO_TRAVEL_WIND_HI = 54
LOAD_HEAVY_NO_TRAVEL_LB = 30_000
LOAD_ESCALATE_WIND_LO = 35            # 35-44 mph + >40,000 lb -> Severe
LOAD_ESCALATE_WIND_HI = 44
LOAD_ESCALATE_LB = 40_000


def kmh_to_mph(kmh):
    return kmh * KMH_TO_MPH


def mm_to_in_per_hr(mm):
    return mm * MM_TO_IN


def cm_to_in_per_hr(cm):
    return cm * CM_TO_IN


def classify_wind(wind_mph):
    """Wind (mph): Low <25, Moderate 25-34, High 35-44, Severe 45-54, No Travel >=55."""
    if wind_mph >= 55:
        return NO_TRAVEL
    if wind_mph >= 45:
        return SEVERE
    if wind_mph >= 35:
        return HIGH
    if wind_mph >= 25:
        return MODERATE
    return LOW


def classify_rain(rain_in_hr):
    """Rain (in/hr): Low <0.10, Moderate 0.10-0.25, High 0.25-0.50, Severe 0.50-1.00, No Travel >1.00."""
    if rain_in_hr > 1.00:
        return NO_TRAVEL
    if rain_in_hr >= 0.50:
        return SEVERE
    if rain_in_hr >= 0.25:
        return HIGH
    if rain_in_hr >= 0.10:
        return MODERATE
    return LOW


def classify_snow(snow_in_hr):
    """Snow (in/hr): Low <0.5, Moderate 0.5-1.0, High 1.0-2.0, Severe 2.0-3.0, No Travel >3.0."""
    if snow_in_hr > 3.0:
        return NO_TRAVEL
    if snow_in_hr >= 2.0:
        return SEVERE
    if snow_in_hr >= 1.0:
        return HIGH
    if snow_in_hr >= 0.5:
        return MODERATE
    return LOW


def classify_checkpoint(wind_mph, rain_in_hr, snow_in_hr, load_weight_lb):
    """Classify one checkpoint.

    Checkpoint risk = worst of wind / rain / snow, then load rules apply:
    - >=55 mph wind -> No Travel for any load (already the wind band).
    - 45-54 mph wind + load > 30,000 lb -> No Travel.
    - 35-44 mph wind + load > 40,000 lb -> escalate the checkpoint to Severe
      (only escalates upward; a checkpoint already Severe / No Travel stays).

    Returns dict with the per-condition levels and the final level.
    """
    wind_level = classify_wind(wind_mph)
    rain_level = classify_rain(rain_in_hr)
    snow_level = classify_snow(snow_in_hr)

    level = max(wind_level, rain_level, snow_level)

    # Load rules (wind-based only, per brief).
    if 45 <= wind_mph <= 54 and load_weight_lb > LOAD_HEAVY_NO_TRAVEL_LB:
        level = NO_TRAVEL
    elif 35 <= wind_mph <= 44 and load_weight_lb > LOAD_ESCALATE_LB:
        level = max(level, SEVERE)

    return {
        "wind": wind_level,
        "rain": rain_level,
        "snow": snow_level,
        "level": level,
        "level_name": LEVEL_NAMES[level],
    }


def score_route(checkpoints):
    """Summarise a route's checkpoints for ranking.

    Each checkpoint 'covers' the miles from itself to the next checkpoint
    (the final checkpoint covers the remaining miles to the destination),
    so severe/high miles are the miles driven under that risk level.

    Returns dict with severe_miles, high_miles, avg_risk (mean of the
    numeric risk scores of checkpoints that have weather data) and
    worst_level.
    """
    severe_miles = 0.0
    high_miles = 0.0
    scores = []
    worst = LOW
    for cp in checkpoints:
        level = cp["risk"]["level"]
        if level is None:
            continue
        miles = cp.get("segment_miles", 0.0)
        if level == SEVERE:
            severe_miles += miles
        elif level == HIGH:
            high_miles += miles
        scores.append(level)
        worst = max(worst, level)
    avg_risk = round(sum(scores) / len(scores), 2) if scores else None
    return {
        "severe_miles": round(severe_miles, 1),
        "high_miles": round(high_miles, 1),
        "avg_risk": avg_risk,
        "worst_level": worst,
        "worst_level_name": LEVEL_NAMES[worst],
    }


def rank_routes(routes):
    """Rank routes per the brief, in order:
    1) fewest Severe miles, 2) fewest High miles,
    3) lowest average risk, 4) shortest travel time.

    Mutates each route dict in place, adding 'rank', 'recommended' and a
    human-readable 'ranking_reason'. Returns the routes sorted best first.
    """
    def sort_key(route):
        summary = route["summary"]
        avg = summary["avg_risk"]
        # A route with no weather data at all sorts as average risk 0, but
        # that only matters if severe/high miles also tie; it is flagged
        # in the UI via weather_available.
        return (
            summary["severe_miles"],
            summary["high_miles"],
            avg if avg is not None else 0.0,
            route["duration_seconds"],
        )

    ordered = sorted(routes, key=sort_key)
    for i, route in enumerate(ordered):
        route["rank"] = i + 1
        route["recommended"] = i == 0
        s = route["summary"]
        avg_text = f"{s['avg_risk']:.2f}" if s["avg_risk"] is not None else "n/a"
        route["ranking_reason"] = (
            f"{s['severe_miles']:.1f} mi Severe, {s['high_miles']:.1f} mi High, "
            f"avg risk {avg_text}, {route['duration_minutes']} min"
        )
    return ordered
