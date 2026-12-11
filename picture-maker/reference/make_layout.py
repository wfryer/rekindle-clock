"""Draw the simple big layout for the Kindle PW1 (758 x 1024, 8-bit grayscale).

Time, date, sunroom temperature, outside temperature. Pure black on white,
because e-ink is crispest that way. The values here are sample numbers; the
real program on the Pi will fill in live readings.
"""
import sys
from PIL import Image, ImageDraw, ImageFont

W, H = 758, 1024
out = sys.argv[1]

BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

img = Image.new("L", (W, H), 255)
d = ImageDraw.Draw(img)


def font(size):
    return ImageFont.truetype(BOLD, size)


def fit(text, max_w, max_h):
    """Largest bold font size where the text fits inside max_w x max_h."""
    size = 10
    while True:
        f = font(size + 2)
        l, t, r, b = f.getbbox(text, anchor="ls")
        if (r - l) > max_w or (b - t) > max_h:
            return font(size)
        size += 2


def draw_center(text, f, baseline, fill=0):
    l, t, r, b = f.getbbox(text, anchor="ls")
    x = (W - (r - l)) // 2 - l
    d.text((x, baseline), text, font=f, fill=fill, anchor="ls")
    return baseline + b  # bottom edge


# ---- sample data -------------------------------------------------------
time_txt, ampm = "10:45", "PM"
date_txt = "Wednesday, December 9"
sun_label, sun_val = "SUNROOM", "68°F"
out_label, out_val = "OUTSIDE", "41°F"

# ---- time (with small AM/PM beside it) ----------------------------------
f_time = fit(time_txt, 540, 230)
f_ampm = font(max(48, f_time.size // 4))
tl, tt, tr, tb = f_time.getbbox(time_txt, anchor="ls")
al, at, ar, ab = f_ampm.getbbox(ampm, anchor="ls")
gap = 18
block_w = (tr - tl) + gap + (ar - al)
x0 = (W - block_w) // 2
time_base = 80 - tt  # top of digits sits 80 px from the top edge
d.text((x0 - tl, time_base), time_txt, font=f_time, fill=0, anchor="ls")
d.text((x0 + (tr - tl) + gap - al, time_base), ampm, font=f_ampm, fill=0, anchor="ls")

# ---- date ---------------------------------------------------------------
f_date = fit(date_txt, 680, 70)
date_base = time_base + 40 + 70
bottom = draw_center(date_txt, f_date, date_base)

# ---- two big readings, stacked -----------------------------------------
d.line([(50, bottom + 48), (W - 50, bottom + 48)], fill=0, width=4)

f_label = font(40)
f_val = fit("88°F", 560, 190)


def reading(label, val, top):
    lbase = top + 40
    d.text((60, lbase), label, font=f_label, fill=0, anchor="ls")
    vl, vt, vr, vb = f_val.getbbox(val, anchor="ls")
    vbase = lbase + 28 - vt
    x = (W - (vr - vl)) // 2 - vl
    d.text((x, vbase), val, font=f_val, fill=0, anchor="ls")
    return vbase + vb


y = bottom + 48 + 34
y = reading(sun_label, sun_val, y)
d.line([(50, y + 36), (W - 50, y + 36)], fill=0, width=2)
y = reading(out_label, out_val, y + 36 + 24)

print("time font", f_time.size, "val font", f_val.size, "last y", y, "of", H)
assert y < H - 60, "layout runs off the bottom"
img.save(out, format="PNG", optimize=False)
print("saved", out, img.size, img.mode)
