"""Draw preview PNGs with sample values, using the same code as the server.

Run from the picture-maker folder:  python -m tools.make_previews ../previews
"""
import os
import sys
from datetime import datetime
from decimal import Decimal

from app import draw
from app.fmt import format_date, format_temp, format_time

CASES = [
    # file name, time, sunroom, outside
    ("preview-normal.png", datetime(2026, 12, 10, 20, 47), Decimal("66.272"), Decimal("47")),
    ("preview-one-na.png", datetime(2026, 12, 10, 7, 5), Decimal("66.272"), None),
    ("preview-long-numbers.png", datetime(2026, 9, 30, 0, 0), Decimal("99.5"), Decimal("-10.4")),
    ("preview-both-na-59px.png", datetime(2026, 5, 1, 0, 0), None, None),
]


def main(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for name, dt, sun, out in CASES:
        t, ap = format_time(dt)
        img, lay = draw.render(t, ap, format_date(dt), format_temp(sun), format_temp(out))
        path = os.path.join(out_dir, name)
        with open(path, "wb") as f:
            f.write(draw.to_png(img))
        print(f"{name}: {t} {ap}, {format_date(dt)}, {format_temp(sun)} / {format_temp(out)}, "
              f"lowest text {draw.H - lay['bottom']} px above bottom")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "previews")
