"""Brief test 1 and 2 (formatting part): time, date, rounding, conversion."""
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.fmt import format_date, format_temp, format_time, round_half_up, to_fahrenheit

NY = ZoneInfo("America/New_York")


class TimeFormat(unittest.TestCase):
    def t(self, h, m):
        return format_time(datetime(2026, 12, 9, h, m, tzinfo=NY))

    def test_midnight(self):
        self.assertEqual(self.t(0, 0), ("12:00", "AM"))

    def test_noon(self):
        self.assertEqual(self.t(12, 0), ("12:00", "PM"))

    def test_just_after_midnight_and_noon(self):
        self.assertEqual(self.t(0, 5), ("12:05", "AM"))
        self.assertEqual(self.t(12, 59), ("12:59", "PM"))

    def test_single_digit_hours_no_leading_zero(self):
        self.assertEqual(self.t(9, 5), ("9:05", "AM"))
        self.assertEqual(self.t(1, 0), ("1:00", "AM"))
        self.assertEqual(self.t(13, 7), ("1:07", "PM"))

    def test_last_minute_of_day(self):
        self.assertEqual(self.t(23, 59), ("11:59", "PM"))

    def test_every_minute_of_a_day(self):
        for h in range(24):
            for m in range(60):
                txt, ap = self.t(h, m)
                self.assertFalse(txt.startswith("0"), txt)
                self.assertIn(ap, ("AM", "PM"))
                self.assertRegex(txt, r"^(1[0-2]|[1-9]):[0-5][0-9]$")

    def test_time_zone_including_daylight_time(self):
        winter = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc).astimezone(NY)
        summer = datetime(2026, 7, 1, 16, 0, tzinfo=timezone.utc).astimezone(NY)
        self.assertEqual(format_time(winter), ("12:00", "AM"))   # UTC-5
        self.assertEqual(format_time(summer), ("12:00", "PM"))   # UTC-4


class DateFormat(unittest.TestCase):
    def test_brief_example(self):
        self.assertEqual(format_date(datetime(2026, 12, 9)), "Wednesday, December 9")

    def test_single_digit_day(self):
        self.assertEqual(format_date(datetime(2027, 1, 1)), "Friday, January 1")

    def test_longest(self):
        self.assertEqual(format_date(datetime(2026, 9, 30)), "Wednesday, September 30")


class Rounding(unittest.TestCase):
    def test_half_up_not_bankers(self):
        cases = {"66.5": 67, "67.5": 68, "0.5": 1, "2.5": 3, "66.272": 66, "66.49": 66}
        for raw, want in cases.items():
            self.assertEqual(round_half_up(Decimal(raw)), want, raw)

    def test_negative_halves_go_up(self):
        self.assertEqual(round_half_up(Decimal("-10.5")), -10)
        self.assertEqual(round_half_up(Decimal("-10.6")), -11)

    def test_never_minus_zero(self):
        for raw in ("-0.4", "-0.5", "-0.0", "0", "0.4", "-0.0001"):
            self.assertEqual(format_temp(Decimal(raw)), "0°F", raw)

    def test_display(self):
        self.assertEqual(format_temp(Decimal("66.272")), "66°F")
        self.assertEqual(format_temp(Decimal("-10")), "-10°F")
        self.assertEqual(format_temp(Decimal("100")), "100°F")
        self.assertEqual(format_temp(None), "n/a")


class Conversion(unittest.TestCase):
    def test_fahrenheit_passes_through(self):
        self.assertEqual(to_fahrenheit("66.272", "°F"), Decimal("66.272"))
        self.assertEqual(to_fahrenheit(47, "°F"), Decimal("47"))

    def test_celsius_converted(self):
        self.assertEqual(format_temp(to_fahrenheit("20", "°C")), "68°F")
        self.assertEqual(format_temp(to_fahrenheit("0", "°C")), "32°F")
        self.assertEqual(format_temp(to_fahrenheit("-40", "°C")), "-40°F")
        self.assertEqual(format_temp(to_fahrenheit("18.6", "°C")), "65°F")   # 65.48
        self.assertEqual(format_temp(to_fahrenheit("-17.9", "°C")), "0°F")   # -0.22, not -0

    def test_missing_unit_is_fahrenheit(self):
        self.assertEqual(to_fahrenheit("50", None), Decimal("50"))

    def test_unusable_values(self):
        for raw in ("unavailable", "unknown", "", "nan", "inf", None, True, "12 degrees"):
            self.assertIsNone(to_fahrenheit(raw, "°F"), raw)

    def test_unknown_unit(self):
        self.assertIsNone(to_fahrenheit("290", "K"))


if __name__ == "__main__":
    unittest.main()
