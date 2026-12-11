"""Draw the Kindle PW1 picture (758 x 1024, 8-bit grayscale).

This is the drawing code from make_layout.py (the approved layout, kept in
reference/make_layout.py), unchanged except for three things:

1. The values come in as arguments instead of sample numbers.
2. The time font is sized once for the widest time, "12:00", so every time
   uses the same size (170). make_layout.py sized it for whatever time was
   shown.
3. The time is lined up by the tallest digit, so the layout does not move
   by 2 px for times without round digits. For make_layout.py's own sample
   (10:45 PM) the picture is pixel for pixel the same.

It also records where each piece of text landed, so tests can check margins.
"""
import io
import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

W, H = 758, 1024
BOLD = os.environ.get("FONT_PATH", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
WIDEST_TIME = "12:00"
TALLEST_DIGITS = "0123456789:"  # round digits sit 2 px higher than flat ones


@lru_cache(maxsize=None)
def font(size):
    return ImageFont.truetype(BOLD, size)


@lru_cache(maxsize=512)
def fit(text, max_w, max_h):
    """Largest bold font size where the text fits inside max_w x max_h."""
    size = 10
    while True:
        f = font(size + 2)
        l, t, r, b = f.getbbox(text, anchor="ls")
        if (r - l) > max_w or (b - t) > max_h:
            return font(size)
        size += 2


def render(time_txt, ampm, date_txt, sun_val, out_val,
           sun_label="SUNROOM", out_label="OUTSIDE"):
    """Return (image, layout). layout holds text boxes and the lowest y."""
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    boxes = []

    def text(name, xy, s, f):
        d.text(xy, s, font=f, fill=0, anchor="ls")
        boxes.append((name, d.textbbox(xy, s, font=f, anchor="ls")))

    def draw_center(name, s, f, baseline):
        l, t, r, b = f.getbbox(s, anchor="ls")
        x = (W - (r - l)) // 2 - l
        text(name, (x, baseline), s, f)
        return baseline + b  # bottom edge

    # ---- time (with small AM/PM beside it) ------------------------------
    f_time = fit(WIDEST_TIME, 540, 230)
    f_ampm = font(max(48, f_time.size // 4))
    tl, tt, tr, tb = f_time.getbbox(time_txt, anchor="ls")
    al, at, ar, ab = f_ampm.getbbox(ampm, anchor="ls")
    gap = 18
    block_w = (tr - tl) + gap + (ar - al)
    x0 = (W - block_w) // 2
    # Top of the tallest digits sits 80 px from the top edge. make_layout.py
    # measured the time being shown, which moved the layout by 2 px for times
    # with no round digits (like "1:15"); measuring all digits keeps it still.
    time_base = 80 - f_time.getbbox(TALLEST_DIGITS, anchor="ls")[1]
    text("time", (x0 - tl, time_base), time_txt, f_time)
    text("ampm", (x0 + (tr - tl) + gap - al, time_base), ampm, f_ampm)

    # ---- date -----------------------------------------------------------
    f_date = fit(date_txt, 680, 70)
    date_base = time_base + 40 + 70
    bottom = draw_center("date", date_txt, f_date, date_base)

    # ---- two big readings, stacked -------------------------------------
    d.line([(50, bottom + 48), (W - 50, bottom + 48)], fill=0, width=4)

    f_label = font(40)
    f_val = fit("88°F", 560, 190)

    def reading(key, label, val, top):
        lbase = top + 40
        text(key + "_label", (60, lbase), label, f_label)
        vl, vt, vr, vb = f_val.getbbox(val, anchor="ls")
        vbase = lbase + 28 - vt
        x = (W - (vr - vl)) // 2 - vl
        text(key + "_value", (x, vbase), val, f_val)
        return vbase + vb

    y = bottom + 48 + 34
    y = reading("sunroom", sun_label, sun_val, y)
    d.line([(50, y + 36), (W - 50, y + 36)], fill=0, width=2)
    y = reading("outside", out_label, out_val, y + 36 + 24)

    layout = {"boxes": boxes, "bottom": y, "time_font_size": f_time.size,
              "value_font_size": f_val.size, "time_baseline": time_base}
    return img, layout


def to_png(img) -> bytes:
    """8-bit grayscale PNG, no alpha, not interlaced."""
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
