"""Checks for the NEXTRAF people-count integration that do not need the model file."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from floodfront_camera.people import PeopleCounter, decode_people, inside, letterbox, summarize
from floodfront_risk import build_priorities


class Decode(unittest.TestCase):
    def test_letterbox_pads_to_square(self):
        blob, scale, pad_x, pad_y = letterbox(Image.new("RGB", (200, 100)), 64)
        self.assertEqual(blob.shape, (1, 3, 64, 64))
        self.assertAlmostEqual(scale, 0.32)
        self.assertEqual((pad_x, pad_y), (0, 16))

    def test_end_to_end_layout_keeps_people_only(self):
        raw = np.array([[[10, 26, 30, 46, 0.9, 0], [10, 26, 30, 46, 0.9, 2], [0, 0, 5, 5, 0.05, 0]]], np.float32)
        dets = decode_people(raw, 0.32, 0, 16, 200, 100)
        self.assertEqual(len(dets), 1)  # car and low-score box dropped
        np.testing.assert_allclose(dets[0][:4], [31.25, 31.25, 93.75, 93.75])

    def test_classic_layout_applies_nms(self):
        a = np.zeros((84, 3), np.float32)
        a[:4, 0] = [50, 50, 20, 40]; a[4, 0] = 0.8          # person
        a[:4, 1] = [51, 50, 20, 40]; a[4, 1] = 0.7          # overlapping duplicate
        a[:4, 2] = [150, 50, 20, 40]; a[6, 2] = 0.9         # a car
        dets = decode_people(a[None], 1.0, 0, 0, 200, 200)
        self.assertEqual(len(dets), 1)

    def test_summary_band_and_road_area(self):
        dets = np.array([[0, 0, 10, 50, 0.9], [100, 0, 110, 20, 0.5], [0, 0, 5, 5, 0.25]], np.float32)
        out = summarize(dets, 0.4, road_polygon=[[0, 40], [200, 40], [200, 100], [0, 100]])
        self.assertEqual((out["people_count"], out["people_count_low"], out["people_count_high"]), (2, 1, 3))
        self.assertEqual(out["people_in_road_area"], 1)  # only the first person's feet (y=50) are in the road

    def test_inside(self):
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        self.assertTrue(inside((5, 5), square))
        self.assertFalse(inside((15, 5), square))

    def test_missing_model_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            counter = PeopleCounter(Path(folder))
            self.assertFalse(counter.available())
            self.assertEqual(counter.count(Image.new("RGB", (8, 8)))["status"], "not_installed")


class InstalledModel(unittest.TestCase):
    def test_installed_model_runs_on_an_empty_image(self):
        counter = PeopleCounter(Path(__file__).resolve().parent.parent / "floodfront_camera" / "model" / "people")
        if not counter.available():
            self.skipTest("people model not installed")
        result = counter.count(Image.new("RGB", (320, 240), (120, 120, 120)), road_polygon=[[0, 100], [319, 100], [319, 239], [0, 239]])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["people_count"], 0)
        self.assertEqual(result["people_in_road_area"], 0)


class EngineUsesPeople(unittest.TestCase):
    def test_people_in_water_rank_first(self):
        now = datetime(2030, 2, 1, 12, 30, tzinfo=timezone.utc).isoformat()
        wet = {"captured_at": now, "water_fraction": 0.5, "region": "road_polygon"}
        result = build_priorities({"mode": "live", "as_of": now, "sites": [
            {"id": "more-water", "camera": wet},
            {"id": "people", "camera": {**wet, "water_fraction": 0.1, "people_count": 3, "people_in_road_area": 2}},
        ]})
        first = result["priorities"][0]
        self.assertEqual(first["site_id"], "people")
        self.assertIn("2 people", first["reasons"][1])

    def test_bad_people_value_rejected(self):
        now = datetime(2030, 2, 1, 12, 30, tzinfo=timezone.utc).isoformat()
        camera = {"captured_at": now, "water_fraction": 0.1, "region": "road_polygon", "people_count": -1}
        with self.assertRaises(ValueError):
            build_priorities({"mode": "live", "as_of": now, "sites": [{"id": "x", "camera": camera}]})


if __name__ == "__main__":
    unittest.main()
