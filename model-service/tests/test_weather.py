"""Offline checks for the weather parsers (no internet)."""

from datetime import datetime, timedelta, timezone
import unittest

from floodfront_live.weather import hourly_window, parse_gauges, rainfall_inputs

PAGE = """<html><body><p>Today's Rainfall (mm) from 29/11/2026 08:30Hrs to 29/11/2026 {end}Hrs</p>
<table><tr><td>S.No</td><td>Aws Id</td><td>District</td><td>Mandal</td><td>Location</td><td>Circle</td><td>Rainfall (mm)</td></tr>
<tr><td>1</td><td>30067</td><td>Medchal-Malkajgiri</td><td>Malkajgiri</td><td>Addagutta Community Hall</td><td>Circle-44</td><td>1.8</td></tr>
<tr><td>2</td><td>30147</td><td>Hyderabad</td><td>Bandlaguda</td><td>Mekalamandi Community Hall</td><td>Circle-26</td><td>1.3</td></tr>
</table></body></html>"""
IST = timezone(timedelta(hours=5, minutes=30))


class GaugePage(unittest.TestCase):
    def test_period_with_minutes(self):
        start, end, stations = parse_gauges(PAGE.format(end="17:30"))
        self.assertEqual(end, datetime(2026, 11, 29, 17, 30, tzinfo=IST))
        self.assertEqual(stations["30067"]["total_mm"], 1.8)

    def test_period_without_minutes(self):
        # The live report switched to "23Hrs" (no minutes) late at night; this used to break.
        start, end, stations = parse_gauges(PAGE.format(end="23"))
        self.assertEqual(start, datetime(2026, 11, 29, 8, 30, tzinfo=IST))
        self.assertEqual(end, datetime(2026, 11, 29, 23, 0, tzinfo=IST))
        self.assertEqual(len(stations), 2)

    def test_page_without_report_rejected(self):
        with self.assertRaises(ValueError):
            parse_gauges("<html>maintenance</html>")


class Windows(unittest.TestCase):
    def test_next_hour_weights_partial_bins(self):
        t = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)
        amounts = {t: 6.0, t + timedelta(hours=1): 3.0, t + timedelta(hours=2): 0.0}
        as_of = t + timedelta(minutes=20)
        # Bins are keyed by hour END: 14:20-15:20 = 40 min of the 14-15 bin (3 mm) + 20 min of 15-16 (0 mm)
        self.assertEqual(hourly_window(amounts, as_of, as_of + timedelta(hours=1)), 2.0)
        rain = rainfall_inputs(amounts, as_of, as_of)
        self.assertEqual(rain["estimated_recent"]["last_60m_mm"], 6.0)
        self.assertIsNone(rain["estimated_recent"]["last_180m_mm"])  # earlier hours missing -> no 3-hour total


if __name__ == "__main__":
    unittest.main()
