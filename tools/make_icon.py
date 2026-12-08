"""Draw the Slidewatch icon: a slide with a stopwatch whose coral wedge
shows the time that is left (the same idea as the overlay's ring).

    uv run --group dev python tools/make_icon.py

Writes slidewatch/assets/slidewatch.ico (16-256 px) and slidewatch.png (256 px).
Every size is drawn on its own (4x supersampled) so small sizes stay crisp.
"""

import os
import sys

from PIL import Image, ImageDraw

BG_TOP = (36, 52, 92)
BG_BOTTOM = (22, 30, 56)
SLIDE = (244, 246, 250)
SLIDE_LINES = (176, 186, 204)
RING = (22, 30, 56)
FACE = (255, 255, 255)
WEDGE = (255, 90, 54)
ACCENT = (255, 176, 0)

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "slidewatch", "assets")


def draw(size, remaining=0.7):
    s = size * 4                     # supersampling
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 100.0                    # 1 unit = 1 % of the icon

    # rounded square with a vertical gradient
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=22 * u, fill=255)
    grad = Image.new("RGBA", (s, s))
    gd = ImageDraw.Draw(grad)
    for y in range(s):
        t = y / (s - 1)
        gd.line([(0, y), (s, y)], fill=tuple(int(a + (b - a) * t)
                                             for a, b in zip(BG_TOP, BG_BOTTOM)) + (255,))
    img.paste(grad, (0, 0), mask)

    small = size <= 24
    # the slide (16:9 card) in the lower left
    sx0, sy0, sx1, sy1 = (10, 36, 74, 82) if not small else (8, 40, 70, 86)
    d.rounded_rectangle((sx0 * u, sy0 * u, sx1 * u, sy1 * u), radius=4 * u, fill=SLIDE)
    if size >= 40:
        # a title bar and two text lines on the slide
        d.rounded_rectangle((16 * u, 46 * u, 40 * u, 51 * u), radius=2 * u, fill=ACCENT)
        for y in (58, 66):
            d.rounded_rectangle((16 * u, y * u, 46 * u, (y + 3.5) * u), radius=1.5 * u,
                                fill=SLIDE_LINES)
    # stopwatch overlapping the slide's top-right corner
    cx, cy, r = (66, 40, 25) if not small else (64, 40, 28)
    ring = 5 if not small else 7
    # crown and side button (behind the ring)
    d.rounded_rectangle(((cx - 5) * u, (cy - r - 9) * u, (cx + 5) * u, (cy - r + 2) * u),
                        radius=2 * u, fill=SLIDE)
    if not small:
        k = 0.7071
        d.line(((cx + r * 0.8 * k) * u, (cy - r * 0.8 * k) * u,
                (cx + (r + 5) * k) * u, (cy - (r + 5) * k) * u),
               fill=SLIDE, width=int(6 * u))
    d.ellipse(((cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u), fill=RING)
    inner = r - ring
    box = ((cx - inner) * u, (cy - inner) * u, (cx + inner) * u, (cy + inner) * u)
    d.ellipse(box, fill=FACE)
    # remaining time: a coral wedge that shrinks clockwise from 12 o'clock
    elapsed = 1.0 - remaining
    start = -90 + elapsed * 360
    d.pieslice(box, start=start, end=270, fill=WEDGE)
    if not small:
        # hand at the boundary + centre pin
        import math
        a = math.radians(start)
        d.line((cx * u, cy * u, (cx + inner * math.cos(a)) * u, (cy + inner * math.sin(a)) * u),
               fill=RING, width=int(2.4 * u))
        d.ellipse(((cx - 2.6) * u, (cy - 2.6) * u, (cx + 2.6) * u, (cy + 2.6) * u), fill=RING)
    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    images = [draw(n) for n in SIZES]
    big = images[-1]
    big.save(os.path.join(OUT, "slidewatch.png"))
    big.save(os.path.join(OUT, "slidewatch.ico"), sizes=[(n, n) for n in SIZES],
             append_images=images[:-1])
    # preview sheet for the README / review
    sheet = Image.new("RGBA", (sum(SIZES) + 10 * (len(SIZES) + 1), 276), (240, 240, 240, 255))
    x = 10
    for n, im in zip(SIZES, images):
        sheet.paste(im, (x, 266 - n), im)
        x += n + 10
    sheet.save(os.path.join(os.path.dirname(HERE), "docs", "icon-sizes.png"))
    print("written:", os.listdir(OUT))


if __name__ == "__main__":
    sys.exit(main())
