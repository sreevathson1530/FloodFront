"""Checks for the next-hour training path and the live review engine.

Run from the project folder:
    python -m unittest discover -s tests -v

TEST FIXTURES ONLY: the rows built below are invented inside a temporary
folder so the code paths can be exercised. They are not Hyderabad records,
are never written into the project, and must never be used as training data.
"""

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from floodfront_risk import FloodRiskModel, build_priorities
from floodfront_risk.flood_training import FIELDS, assemble_examples, check_only, train_and_evaluate

ROOT = Path(__file__).resolve().parent.parent
IST = timezone(timedelta(hours=5, minutes=30))
START = datetime(2030, 1, 1, 18, 0, tzinfo=IST)  # far-future date marks these as fixtures


def fixture_row(event, site, as_of, rain, three_hour, forecast, flooded, hotspot=True):
    rain_through = as_of - timedelta(minutes=10)
    row = {
        "event_id": event, "site_id": site, "as_of": as_of.isoformat(),
        "flood_started_at": (as_of + timedelta(minutes=30)).isoformat() if flooded else "",
        "clear_through": "" if flooded else (as_of + timedelta(minutes=60)).isoformat(),
        "rain_60m_from": (rain_through - timedelta(hours=1)).isoformat(),
        "rain_180m_from": (rain_through - timedelta(hours=3)).isoformat(),
        "rain_through": rain_through.isoformat(),
        "rain_available_at": (rain_through + timedelta(minutes=5)).isoformat(),
        "last_60m_mm": rain, "last_180m_mm": three_hour,
        "forecast_valid_from": as_of.isoformat(),
        "forecast_valid_through": (as_of + timedelta(hours=1)).isoformat(),
        "forecast_issued_at": (as_of - timedelta(minutes=30)).isoformat(),
        "forecast_available_at": (as_of - timedelta(minutes=20)).isoformat(),
        "forecast_next_60m_mm": forecast,
        "known_hotspot": "true" if hotspot else "false",
        "rain_source": "TEST FIXTURE", "label_source": "TEST FIXTURE",
    }
    return row


def fixture_rows():
    rows = []
    for event in range(8):
        base = START + timedelta(days=event)
        for step in range(6):
            as_of = base + timedelta(hours=2 * step)
            for site_index, site in enumerate(("site-a", "site-b", "site-c")):
                heavy = (step + site_index + event) % 3 == 0
                rain = 35.0 if heavy else 2.0
                site_name = "site-new" if event == 7 and site == "site-c" else site
                rows.append(fixture_row(
                    f"event-{event}", site_name, as_of, rain, rain * 2, rain, heavy, hotspot=site != "site-b",
                ))
    return rows


def write_csv(folder, rows, name="examples.csv"):
    path = Path(folder) / name
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


class TrainingValidation(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.good = fixture_row("e1", "s1", START, 5, 10, 5, False)

    def rejects(self, changes, message):
        row = {**self.good, **changes}
        with self.assertRaisesRegex(ValueError, message):
            assemble_examples(write_csv(self.folder.name, [row]))

    def test_template_is_header_only(self):
        with self.assertRaisesRegex(ValueError, "no verified training examples"):
            assemble_examples(ROOT / "floodfront_risk" / "flood_training_template.csv")

    def test_valid_row_is_accepted(self):
        self.assertEqual(check_only(write_csv(self.folder.name, [self.good]))["valid_rows"], 1)

    def test_rain_available_after_decision_is_leakage(self):
        self.rejects({"rain_available_at": (START + timedelta(minutes=1)).isoformat()}, "available by as_of")

    def test_forecast_available_after_decision_is_leakage(self):
        self.rejects({"forecast_available_at": (START + timedelta(minutes=1)).isoformat()}, "issued and available")

    def test_forecast_must_cover_next_hour(self):
        self.rejects({"forecast_valid_through": (START + timedelta(minutes=30)).isoformat()}, "exactly the hour")

    def test_rain_windows_must_be_exact(self):
        self.rejects({"rain_180m_from": (START - timedelta(hours=2)).isoformat()}, "exact 60-minute")

    def test_needs_exactly_one_outcome(self):
        self.rejects({"flood_started_at": (START + timedelta(minutes=5)).isoformat()}, "one verified flood start")
        self.rejects({"clear_through": ""}, "one verified flood start")

    def test_whitespace_is_not_an_outcome(self):
        row = {**self.good, "flood_started_at": "   "}
        self.assertEqual(assemble_examples(write_csv(self.folder.name, [row]))[0].outcome, 0)

    def test_clear_must_cover_full_hour(self):
        self.rejects({"clear_through": (START + timedelta(minutes=59)).isoformat()}, "full next hour")

    def test_flood_must_start_after_decision(self):
        self.rejects({"clear_through": "", "flood_started_at": START.isoformat()}, "next 60 minutes")

    def test_unknown_hotspot_rejected(self):
        self.rejects({"known_hotspot": ""}, "known_hotspot")

    def test_three_hour_includes_one_hour(self):
        self.rejects({"last_60m_mm": "10", "last_180m_mm": "5"}, "Three-hour")

    def test_missing_timezone_rejected(self):
        self.rejects({"as_of": "2030-01-01T18:00:00"}, "timezone")

    def test_needs_sources(self):
        self.rejects({"label_source": " "}, "label-source")

    def test_error_names_line(self):
        self.rejects({"known_hotspot": "maybe"}, "Line 2")


class LabelQuality(unittest.TestCase):
    def test_weak_labels_make_weak_model(self):
        rows = fixture_rows()
        for row in rows:
            row["label_quality"] = "social_or_news_report_unconfirmed" if row["flood_started_at"] else "proxy_clear_dry_hour"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "weak.csv"
            with path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=FIELDS + ("label_quality",))
                writer.writeheader()
                writer.writerows(rows)
            model, report = train_and_evaluate(path)
        self.assertEqual(model.data_kind, "weak_historical")
        self.assertTrue(report["warnings"][0].startswith("Weak labels"))
        self.assertTrue(any("artefact" in warning for warning in report["warnings"]))

    def test_proxy_clear_cannot_be_flood(self):
        row = {**fixture_row("e1", "s1", START, 5, 10, 5, True), "label_quality": "proxy_clear_dry_hour"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.csv"
            with path.open("w", encoding="utf-8", newline="") as target:
                writer = csv.DictWriter(target, fieldnames=FIELDS + ("label_quality",))
                writer.writeheader()
                writer.writerow(row)
            with self.assertRaisesRegex(ValueError, "proxy-clear"):
                assemble_examples(path)

    def write_with_quality(self, folder, rows):
        path = Path(folder) / "rows.csv"
        with path.open("w", encoding="utf-8", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=FIELDS + ("label_quality",))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_simulated_labels_make_simulated_model(self):
        rows = [{**row, "label_quality": "simulated"} for row in fixture_rows()]
        with tempfile.TemporaryDirectory() as folder:
            model, report = train_and_evaluate(self.write_with_quality(folder, rows))
        self.assertEqual(model.data_kind, "simulated")
        self.assertTrue(report["warnings"][0].startswith("SIMULATED"))

    def test_simulated_cannot_mix_with_real(self):
        rows = fixture_rows()
        rows[0]["label_quality"] = "simulated"
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "mix simulated"):
                train_and_evaluate(self.write_with_quality(folder, rows))

    def test_simulated_data_file_is_simulated(self):
        path = ROOT / "floodfront_risk" / "simulated" / "simulated_flood_examples.csv"
        if path.exists():
            self.assertEqual(check_only(path)["data_kind"], "simulated")

    def test_news_data_file_is_weak(self):
        path = ROOT / "floodfront_risk" / "weak_data" / "news_weak_flood_examples.csv"
        if path.exists():
            summary = check_only(path)
            self.assertEqual(summary["data_kind"], "weak_historical")
            self.assertIn("news_report_approximate_time", summary["label_quality_counts"])

    def test_weak_data_file_is_weak(self):
        path = ROOT / "floodfront_risk" / "weak_data" / "weak_flood_examples.csv"
        if path.exists():
            self.assertEqual(check_only(path)["data_kind"], "weak_historical")


class TrainingRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        path = write_csv(cls.folder.name, fixture_rows())
        cls.model, cls.report = train_and_evaluate(path)
        cls.model_path = Path(cls.folder.name) / "fixture_model.json"
        cls.model.save(cls.model_path)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_split_holds_out_later_events(self):
        self.assertEqual(self.report["test_event_ids"], ["event-6", "event-7"])
        self.assertNotIn("event-6", self.report["training_event_ids"])
        self.assertEqual(self.report["unseen_test_site_ids"], ["site-new"])

    def test_report_has_metrics_and_baseline(self):
        holdout = self.report["holdout"]
        for key in ("precision", "recall", "balanced_accuracy", "ranking_auc", "prototype_rain_rule_for_comparison"):
            self.assertIn(key, holdout)
        self.assertIn("uncalibrated", holdout["score_note"])
        self.assertIsInstance(self.report["warnings"], list)

    def test_small_dataset_warns(self):
        rows = [row for row in fixture_rows() if row["event_id"] in {"event-0", "event-1"}]
        with tempfile.TemporaryDirectory() as folder:
            _, report = train_and_evaluate(write_csv(folder, rows))
        self.assertTrue(any("flood onsets in training" in warning for warning in report["warnings"]))
        self.assertTrue(any("new locations" in warning for warning in report["warnings"]))

    def test_heavier_rain_ranks_higher(self):
        low = self.model.score(1, 2, 1, True, site_id="site-a")
        high = self.model.score(40, 80, 40, True, site_id="site-a")
        self.assertGreater(high, low)

    def test_round_trip(self):
        loaded = FloodRiskModel.load(self.model_path)
        self.assertEqual(loaded.weights, self.model.weights)
        self.assertEqual(loaded.provenance["training_rows"], self.report["training_rows"])

    def test_live_engine_uses_model_only_with_all_inputs(self):
        now = datetime(2030, 2, 1, 12, 30, tzinfo=timezone.utc)
        rain = {
            "estimated_recent": {
                "through": now.replace(minute=0).isoformat(), "fetched_at": now.isoformat(),
                "last_60m_mm": 30, "last_180m_mm": 60,
            },
            "forecast": {
                "valid_from": now.isoformat(), "valid_through": (now + timedelta(hours=1)).isoformat(),
                "fetched_at": now.isoformat(), "rain_mm": 30,
            },
        }
        sites = [
            {"id": "site-a", "rain": rain, "known_hotspot": True},
            {"id": "unchecked", "rain": rain, "known_hotspot": None},
        ]
        result = build_priorities({"mode": "live", "as_of": now.isoformat(), "sites": sites}, flood_model=self.model)
        by_id = {review["site_id"]: review["flood_risk_model"] for review in result["priorities"]}
        self.assertIsNotNone(by_id["site-a"]["ranking_score"])
        self.assertFalse(by_id["site-a"]["is_probability"])
        self.assertEqual(by_id["unchecked"]["status"], "insufficient_data")


class EngineWithoutModel(unittest.TestCase):
    def test_no_model_is_reported(self):
        now = datetime(2030, 2, 1, 12, 30, tzinfo=timezone.utc)
        result = build_priorities({"mode": "live", "as_of": now.isoformat(), "sites": [{"id": "x"}]})
        self.assertEqual(result["priorities"][0]["flood_risk_model"]["status"], "not_configured")
        self.assertEqual(result["priorities"][0]["priority"], "check_inputs")

    def test_camera_water_ranks_first(self):
        now = datetime(2030, 2, 1, 12, 30, tzinfo=timezone.utc)
        camera = {"captured_at": now.isoformat(), "water_fraction": 0.1, "region": "road_polygon"}
        result = build_priorities({"mode": "live", "as_of": now.isoformat(), "sites": [
            {"id": "dry"}, {"id": "wet", "camera": camera},
        ]})
        self.assertEqual(result["priorities"][0]["site_id"], "wet")
        self.assertEqual(result["priorities"][0]["priority"], "water_evidence")

    def test_rejects_non_historical_model(self):
        with self.assertRaises(ValueError):
            FloodRiskModel("demo", (0,) * 4, (1,) * 4, (0,) * 4, 0.0)


if __name__ == "__main__":
    unittest.main()
