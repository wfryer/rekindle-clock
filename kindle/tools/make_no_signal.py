#!/usr/bin/env python3
"""Make kindle/kindle-display/no_signal.png, the picture endless mode shows
when the picture server has not answered for several minutes.

Same format as hold_test.png: 758x1024, 8-bit grayscale, no alpha, not
interlaced. It carries no address, name or time, so it can never be mistaken
for a real clock.

Needs Pillow and the DejaVu Sans Bold font. The Mac has neither, so run it in
the local picture-maker image, which has both:

  docker run --rm --entrypoint python -v "$PWD/kindle:/kindle" \\
      picture-maker:local /kindle/tools/make_no_signal.py /kindle/kindle-display/no_signal.png
"""
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 758, 1024
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def centered(draw, y, text, font):
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    draw.text(((W - (right - left)) // 2 - left, y - top), text, font=font, fill=0)
    return y + (bottom - top)


def main(out):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    # A thick black frame, so the marker is clear from across the room.
    for i in range(14):
        d.rectangle([20 + i, 20 + i, W - 21 - i, H - 21 - i], outline=0)
    big = ImageFont.truetype(FONT, 104)
    small = ImageFont.truetype(FONT, 38)
    y = 360
    y = centered(d, y, "NO", big) + 30
    y = centered(d, y, "SIGNAL", big) + 90
    y = centered(d, y, "Picture server not reachable.", small) + 24
    centered(d, y, "Still trying.", small)
    img.save(out, format="PNG", optimize=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "no_signal.png")
