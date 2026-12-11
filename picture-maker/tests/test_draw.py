"""Brief test 3 (PNG properties) and the margin test."""
import io
import itertools
import os
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageChops

from app import draw

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFERENCE = os.path.join(HERE, "reference", "make_layout.py")
MIN_BOTTOM_MARGIN = 50  # px between the lowest text and the bottom edge (Wes, 2026-12-10)


def ihdr(png: bytes):
    """(width, height, bit depth, color type, interlace) straight from the file."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    assert png[12:16] == b"IHDR"
    return (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big"),
            png[24], png[25], png[28])


def all_times():
    for h in range(24):
        for m in range(60):
            yield f"{h % 12 or 12}:{m:02d}", ("AM" if h < 12 else "PM")


class PngFormat(unittest.TestCase):
    def test_properties(self):
        img, _ = draw.render("10:45", "PM", "Wednesday, December 9", "68°F", "41°F")
        png = draw.to_png(img)
        w, h, depth, ctype, interlace = ihdr(png)
        self.assertEqual((w, h), (758, 1024))
        self.assertEqual(depth, 8)
        self.assertEqual(ctype, 0, "color type 0 = grayscale with no alpha")
        self.assertEqual(interlace, 0, "not interlaced")
        self.assertEqual(Image.open(io.BytesIO(png)).mode, "L")


class SameAsApprovedLayout(unittest.TestCase):
    def test_pixel_identical_to_make_layout(self):
        """make_layout.py's own sample (10:45 PM) must come out pixel for pixel the same."""
        with open(REFERENCE, encoding="utf-8") as f:
            src = f.read()
        src = src.replace('"/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"', repr(draw.BOLD))
        with tempfile.TemporaryDirectory() as tmp:
            script, out = os.path.join(tmp, "ref.py"), os.path.join(tmp, "ref.png")
            with open(script, "w", encoding="utf-8") as f:
                f.write(src)
            subprocess.run([sys.executable, "-I", script, out], check=True, capture_output=True)
            ref = Image.open(out).convert("L")
            mine, _ = draw.render("10:45", "PM", "Wednesday, December 9", "68°F", "41°F")
            self.assertIsNone(ImageChops.difference(ref, mine).getbbox(),
                              "picture differs from make_layout.py")


class FixedTimeFont(unittest.TestCase):
    def test_time_font_is_170_for_every_minute(self):
        sizes = set()
        for t, ap in all_times():
            _, lay = draw.render(t, ap, "Wednesday, December 9", "68°F", "41°F")
            sizes.add(lay["time_font_size"])
        self.assertEqual(sizes, {170})

    def test_layout_does_not_shift_with_the_time(self):
        """Date and readings sit in the same place at every minute of the day."""
        seen = set()
        for t, ap in all_times():
            _, lay = draw.render(t, ap, "Wednesday, December 9", "68°F", "41°F")
            boxes = dict(lay["boxes"])
            seen.add((boxes["date"][1], boxes["date"][3], boxes["sunroom_value"][1], lay["bottom"]))
        self.assertEqual(len(seen), 1, f"layout moved: {sorted(seen)}")


class Margins(unittest.TestCase):
    TIMES = [("12:00", "AM"), ("12:00", "PM"), ("1:05", "AM"), ("9:59", "AM"),
             ("10:45", "PM"), ("11:59", "PM"), ("4:44", "PM"), ("7:17", "AM")]
    DATES = ["Wednesday, September 30", "Wednesday, December 9", "Friday, May 1",
             "Thursday, November 26", "Saturday, February 28"]
    VALUES = ["n/a", "100°F", "-10°F", "88°F", "0°F", "1°F"]

    def test_every_text_element_inside_with_margin(self):
        worst = None
        for (t, ap), dt, sv, ov in itertools.product(self.TIMES, self.DATES, self.VALUES, self.VALUES):
            img, lay = draw.render(t, ap, dt, sv, ov)
            case = f"{t} {ap} | {dt} | {sv} / {ov}"
            for name, (l, top, r, b) in lay["boxes"]:
                self.assertGreaterEqual(l, 20, f"{name} too close to left edge: {case}")
                self.assertLessEqual(r, draw.W - 20, f"{name} too close to right edge: {case}")
                self.assertGreaterEqual(top, 20, f"{name} too close to top: {case}")
            ink_bottom = ImageChops.invert(img).getbbox()[3]
            lowest = max(lay["bottom"], ink_bottom)
            self.assertLessEqual(lowest, draw.H - MIN_BOTTOM_MARGIN,
                                 f"lowest text {draw.H - lowest} px above bottom: {case}")
            if worst is None or lowest > worst[0]:
                worst = (lowest, case)
        print(f"\n  worst case: lowest text {draw.H - worst[0]} px above bottom edge: {worst[1]}")


if __name__ == "__main__":
    unittest.main()
