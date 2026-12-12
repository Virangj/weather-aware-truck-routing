"""Tests for the risk classification, load rules and route ranking.

Run:  python manage.py test
These are pure-logic tests (no network calls) so they run offline.
"""

from django.test import SimpleTestCase

from .risk import (
    LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL,
    classify_checkpoint, classify_rain, classify_snow, classify_wind,
    rank_routes, score_route,
)


def _cp(level, segment_miles=25.0):
    return {"risk": {"level": level}, "segment_miles": segment_miles}


class WindClassificationTests(SimpleTestCase):
    def test_bands(self):
        self.assertEqual(classify_wind(10), LOW)
        self.assertEqual(classify_wind(24.9), LOW)
        self.assertEqual(classify_wind(25), MODERATE)
        self.assertEqual(classify_wind(34), MODERATE)
        self.assertEqual(classify_wind(35), HIGH)
        self.assertEqual(classify_wind(44), HIGH)
        self.assertEqual(classify_wind(45), SEVERE)
        self.assertEqual(classify_wind(54), SEVERE)
        self.assertEqual(classify_wind(55), NO_TRAVEL)
        self.assertEqual(classify_wind(80), NO_TRAVEL)


class RainClassificationTests(SimpleTestCase):
    def test_bands(self):
        self.assertEqual(classify_rain(0.05), LOW)
        self.assertEqual(classify_rain(0.09), LOW)
        self.assertEqual(classify_rain(0.10), MODERATE)
        self.assertEqual(classify_rain(0.25), HIGH)
        self.assertEqual(classify_rain(0.50), SEVERE)
        self.assertEqual(classify_rain(1.00), SEVERE)
        self.assertEqual(classify_rain(1.01), NO_TRAVEL)


class SnowClassificationTests(SimpleTestCase):
    def test_bands(self):
        self.assertEqual(classify_snow(0.2), LOW)
        self.assertEqual(classify_snow(0.49), LOW)
        self.assertEqual(classify_snow(0.5), MODERATE)
        self.assertEqual(classify_snow(1.0), HIGH)
        self.assertEqual(classify_snow(2.0), SEVERE)
        self.assertEqual(classify_snow(3.0), SEVERE)
        self.assertEqual(classify_snow(3.1), NO_TRAVEL)


class CheckpointAndLoadRuleTests(SimpleTestCase):
    def test_worst_condition_wins(self):
        # Calm wind, heavy rain -> Severe from rain alone.
        result = classify_checkpoint(10, 0.75, 0.0, 10_000)
        self.assertEqual(result["level"], SEVERE)
        self.assertEqual(result["rain"], SEVERE)
        self.assertEqual(result["wind"], LOW)

    def test_55mph_wind_is_no_travel_any_load(self):
        for load in (0, 10_000, 45_000):
            result = classify_checkpoint(55, 0.0, 0.0, load)
            self.assertEqual(result["level"], NO_TRAVEL)

    def test_45_to_54mph_heavy_load_is_no_travel(self):
        # 50 mph + 35,000 lb -> No Travel.
        result = classify_checkpoint(50, 0.0, 0.0, 35_000)
        self.assertEqual(result["level"], NO_TRAVEL)
        # Same wind, 30,000 lb exactly -> stays Severe (rule is > 30,000).
        result = classify_checkpoint(50, 0.0, 0.0, 30_000)
        self.assertEqual(result["level"], SEVERE)
        # Same wind, light load -> stays Severe.
        result = classify_checkpoint(50, 0.0, 0.0, 10_000)
        self.assertEqual(result["level"], SEVERE)

    def test_35_to_44mph_very_heavy_load_escalates_to_severe(self):
        # 40 mph + 45,000 lb -> Severe (wind alone is only High).
        result = classify_checkpoint(40, 0.0, 0.0, 45_000)
        self.assertEqual(result["level"], SEVERE)
        # 40,000 lb exactly -> stays High (rule is > 40,000).
        result = classify_checkpoint(40, 0.0, 0.0, 40_000)
        self.assertEqual(result["level"], HIGH)
        # Light load -> stays High.
        result = classify_checkpoint(40, 0.0, 0.0, 20_000)
        self.assertEqual(result["level"], HIGH)

    def test_escalation_never_downgrades(self):
        # Already No Travel from snow; heavy-load wind rule must not lower it.
        result = classify_checkpoint(40, 0.0, 3.5, 45_000)
        self.assertEqual(result["level"], NO_TRAVEL)


class ScoreRouteTests(SimpleTestCase):
    def test_severe_and_high_miles_sum_segment_miles(self):
        cps = [_cp(SEVERE, 25), _cp(HIGH, 25), _cp(LOW, 25), _cp(MODERATE, 25)]
        summary = score_route(cps)
        self.assertEqual(summary["severe_miles"], 25.0)
        self.assertEqual(summary["high_miles"], 25.0)
        self.assertEqual(summary["avg_risk"], 1.5)  # (3+2+0+1)/4
        self.assertEqual(summary["worst_level"], SEVERE)

    def test_checkpoints_without_weather_are_skipped(self):
        cps = [{"risk": {"level": None}, "segment_miles": 25}, _cp(HIGH, 25)]
        summary = score_route(cps)
        self.assertEqual(summary["severe_miles"], 0.0)
        self.assertEqual(summary["high_miles"], 25.0)
        self.assertEqual(summary["avg_risk"], 2.0)


class RankRoutesTests(SimpleTestCase):
    def _route(self, severe, high, avg, minutes):
        cps = []
        for _ in range(int(severe // 25)):
            cps.append(_cp(SEVERE, 25))
        for _ in range(int(high // 25)):
            cps.append(_cp(HIGH, 25))
        # Pad with low checkpoints so avg_risk is computable; then override.
        if not cps:
            cps.append(_cp(LOW, 25))
        route = {
            "duration_seconds": minutes * 60,
            "duration_minutes": minutes,
            "checkpoints": cps,
            "summary": score_route(cps),
        }
        route["summary"]["avg_risk"] = avg
        route["summary"]["severe_miles"] = float(severe)
        route["summary"]["high_miles"] = float(high)
        return route

    def test_fewest_severe_miles_wins_first(self):
        a = self._route(severe=50, high=0, avg=1.0, minutes=100)
        b = self._route(severe=0, high=100, avg=3.0, minutes=300)
        ranked = rank_routes([a, b])
        self.assertIs(ranked[0], b)
        self.assertTrue(b["recommended"])
        self.assertEqual(b["rank"], 1)
        self.assertIn("0.0 mi Severe", b["ranking_reason"])

    def test_high_miles_breaks_severe_tie(self):
        a = self._route(severe=25, high=50, avg=1.0, minutes=100)
        b = self._route(severe=25, high=25, avg=2.5, minutes=200)
        ranked = rank_routes([a, b])
        self.assertIs(ranked[0], b)

    def test_avg_risk_breaks_high_tie(self):
        a = self._route(severe=0, high=25, avg=1.5, minutes=100)
        b = self._route(severe=0, high=25, avg=1.0, minutes=200)
        ranked = rank_routes([a, b])
        self.assertIs(ranked[0], b)

    def test_shortest_time_breaks_final_tie(self):
        a = self._route(severe=0, high=0, avg=1.0, minutes=180)
        b = self._route(severe=0, high=0, avg=1.0, minutes=150)
        ranked = rank_routes([a, b])
        self.assertIs(ranked[0], b)
