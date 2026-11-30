"""Drawing kit for Springfield's own sprites: signs and wall ad boards.

Vanilla Project Zomboid signs are small boxes seen in the game's isometric
view: a frame with a visible top and side, a face that is lit and weathered,
and lettering that lies in the plane of the board. This module draws ours
the same way, so they sit in the world like the vanilla ones.

World units are tiles: +x east, +y south, +z up, origin at the centre of the
tile's floor. A 128x256 sprite cell has that origin at (64, 224). Everything
is drawn four times too large and reduced, then the alpha is made hard, as
vanilla sprites have it.

Faces are painted flat (see the paint_* functions) and laid onto the board
with an affine map. The same flat face is the texture of the 3D model.
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

CELL = (128, 256)
ORIGIN = (64, 224)
ZS = 78.0   # screen pixels per tile of height
SS = 4      # supersampling
FONTS = Path(r"C:\Windows\Fonts")
FONT_FILES = {
    "impact": "impact.ttf",
    "black": "ariblk.ttf",
    "serif": "georgiab.ttf",
    "serif_italic": "georgiaz.ttf",
    "times": "timesbd.ttf",
    "gothic": "framd.ttf",
    "sans": "arialbd.ttf",
    "din": "bahnschrift.ttf",
}

STEEL = (70, 70, 74)
FRAME = (58, 56, 58)
WOOD = (104, 72, 44)
STONE = (150, 146, 136)
BRICK = (124, 70, 56)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS / FONT_FILES.get(name, FONT_FILES["sans"])
    if not path.exists():
        path = FONTS / FONT_FILES["sans"]
    return ImageFont.truetype(str(path), max(4, int(size)))


def shade(rgb, k: float):
    return tuple(max(0, min(255, int(round(c * k)))) for c in rgb[:3])


def mix(a, b, t: float):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# ---------------------------------------------------------------- flat faces

def panel(size, base, seed: int, grime: float = 1.0, grain: bool = False) -> Image.Image:
    """A weathered flat panel: lighter at the top, streaked, slightly noisy."""
    w, h = size
    rng = random.Random(seed)
    img = Image.new("RGB", size, base)
    px = img.load()
    top, bottom = shade(base, 1.10), shade(base, 0.90)
    for y in range(h):
        row = mix(top, bottom, y / max(1, h - 1))
        for x in range(w):
            px[x, y] = row
    if grain:  # wood: long horizontal fibres
        d = ImageDraw.Draw(img)
        for _ in range(h // 3):
            y = rng.randrange(h)
            x0 = rng.randrange(w)
            length = rng.randrange(w // 4, w)
            k = rng.choice((0.86, 0.92, 1.07, 1.12))
            d.line([(x0, y), (x0 + length, y + rng.randrange(-2, 3))], fill=shade(base, k), width=rng.choice((1, 2, 3)))
    # Rain streaks: soft vertical marks that start at the top edge.
    streaks = Image.new("L", size, 0)
    d = ImageDraw.Draw(streaks)
    for _ in range(int((w // 14) * grime)):
        x = rng.randrange(w)
        length = rng.randrange(h // 5, h)
        d.line([(x, 0), (x + rng.randrange(-3, 4), length)], fill=rng.randrange(30, 90), width=rng.choice((2, 3, 5)))
    streaks = streaks.filter(ImageFilter.GaussianBlur(3))
    dark = Image.new("RGB", size, shade(base, 0.55))
    img = Image.composite(dark, img, streaks.point(lambda v: int(v * 0.55 * grime)))
    # Fine speckle.
    noise = Image.effect_noise(size, 18).point(lambda v: 128 + (v - 128) // 3)
    img = ImageChops.overlay(img, Image.merge("RGB", (noise, noise, noise)))
    return img.convert("RGBA")


def fit_lines(draw, lines, face: str, box_w: int, box_h: int, gap: float = 0.18, start: int | None = None):
    """Largest font size at which the lines fit the box. Returns (font, heights, line gap)."""
    size = start or box_h
    while size > 6:
        f = font(face, size)
        boxes = [draw.textbbox((0, 0), line, font=f) for line in lines]
        width = max(b[2] - b[0] for b in boxes)
        heights = [b[3] - b[1] for b in boxes]
        g = int(size * gap)
        if width <= box_w and sum(heights) + g * (len(lines) - 1) <= box_h:
            return f, boxes, g
        size -= max(1, size // 24)
    f = font(face, 6)
    return f, [draw.textbbox((0, 0), line, font=f) for line in lines], 1


def text_block(img, lines, face, box, ink, shadow=None, gap: float = 0.18, depth: int = 0):
    """Centre the lines in box (x0, y0, x1, y1). shadow is an RGB drawn offset by depth."""
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    f, boxes, g = fit_lines(d, lines, face, x1 - x0, y1 - y0, gap)
    total = sum(b[3] - b[1] for b in boxes) + g * (len(lines) - 1)
    y = y0 + ((y1 - y0) - total) // 2
    for line, b in zip(lines, boxes):
        tw = b[2] - b[0]
        x = x0 + ((x1 - x0) - tw) // 2 - b[0]
        if shadow is not None and depth:
            d.text((x + depth, y - b[1] + depth), line, font=f, fill=shadow + (255,))
        d.text((x, y - b[1]), line, font=f, fill=ink + (255,))
        y += (b[3] - b[1]) + g


def wear(img: Image.Image, seed: int, amount: float = 1.0) -> Image.Image:
    """Chip a little paint off the finished face and dull it toward the bottom."""
    w, h = img.size
    rng = random.Random(seed * 7 + 3)
    out = img.copy()
    d = ImageDraw.Draw(out, "RGBA")
    for _ in range(int(w * h / 5200 * amount)):
        x, y = rng.randrange(w), rng.randrange(h)
        r = rng.choice((1, 1, 2, 2, 3))
        tone = rng.choice(((30, 26, 22, 70), (235, 230, 220, 55)))
        d.ellipse((x - r, y - r, x + r, y + r), fill=tone)
    grad = Image.linear_gradient("L").resize((w, h))
    dark = Image.new("RGBA", (w, h), (20, 16, 12, 255))
    out = Image.composite(dark, out, grad.point(lambda v: int(v * 0.16 * amount)))
    out.putalpha(img.getchannel("A"))
    return out


def paint_retail(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """Colour board with a keyline, heavy sans lettering and a subtitle band."""
    w, h = size
    img = panel(size, base, seed)
    d = ImageDraw.Draw(img)
    m = max(3, w // 36)
    band = int(h * 0.24) if sub else 0
    d.rectangle((m, m, w - m - 1, h - m - 1), outline=mix(base, ink, 0.75) + (255,), width=max(2, w // 110))
    if sub:
        d.rectangle((m * 2, h - band - m, w - m * 2 - 1, h - m * 2), fill=accent + (255,))
        text_block(img, [sub], "gothic", (m * 3, h - band - m + band // 6, w - m * 3, h - m * 2 - band // 8), mix(accent, (0, 0, 0), 0.82)
                   if sum(accent) > 380 else (245, 240, 228))
    text_block(img, lines, "black", (m * 3, m * 2 + h // 40, w - m * 3, h - band - m * 2), ink,
               shadow=shade(base, 0.45), depth=max(2, w // 130))
    return wear(img, seed)


def paint_marquee(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """Theatre board: dark field, a row of bulbs round the edge, tall gold letters."""
    w, h = size
    img = panel(size, base, seed, grime=0.6)
    d = ImageDraw.Draw(img)
    m = max(4, w // 26)
    step = max(10, w // 22)
    r = max(2, step // 5)
    bulb, glow = (255, 232, 150), (190, 140, 50)
    xs = range(m, w - m + 1, step)
    ys = range(m, h - m + 1, step)
    for x in xs:
        for y in (m, h - m):
            d.ellipse((x - r - 1, y - r - 1, x + r + 1, y + r + 1), fill=glow + (255,))
            d.ellipse((x - r, y - r, x + r, y + r), fill=bulb + (255,))
    for y in ys:
        for x in (m, w - m):
            d.ellipse((x - r - 1, y - r - 1, x + r + 1, y + r + 1), fill=glow + (255,))
            d.ellipse((x - r, y - r, x + r, y + r), fill=bulb + (255,))
    band = int(h * 0.22) if sub else 0
    if sub:
        d.rectangle((m * 2, m * 2, w - m * 2, m * 2 + band), fill=accent + (255,))
        text_block(img, [sub], "gothic", (m * 3, m * 2 + band // 7, w - m * 3, m * 2 + band - band // 8), (250, 240, 215))
    text_block(img, lines, "impact", (m * 3, m * 2 + band + h // 30, w - m * 3, h - m * 2 - h // 40), ink,
               shadow=shade(ink, 0.45), depth=max(2, w // 110))
    return wear(img, seed, 0.6)


def paint_park(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """Routed timber: wood grain, letters cut in and painted, a routed border."""
    w, h = size
    img = panel(size, base, seed, grain=True)
    d = ImageDraw.Draw(img)
    m = max(4, w // 28)
    cut = shade(base, 0.52)
    d.rounded_rectangle((m, m, w - m - 1, h - m - 1), radius=m, outline=cut + (255,), width=max(2, w // 90))
    d.rounded_rectangle((m + 2, m + 2, w - m + 1, h - m + 1), radius=m, outline=shade(base, 1.22) + (255,), width=1)
    low = int(h * 0.26) if sub else 0
    text_block(img, lines, "serif", (m * 3, m * 2, w - m * 3, h - m * 2 - low), ink, shadow=cut, depth=max(2, w // 100))
    if sub:
        text_block(img, [sub], "serif", (m * 4, h - m * 2 - low + low // 8, w - m * 4, h - m * 2 - low // 10), accent,
                   shadow=cut, depth=max(1, w // 160))
    return wear(img, seed, 0.8)


def paint_civic(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """Institution plaque: serif capitals between two fine rules."""
    w, h = size
    img = panel(size, base, seed, grime=0.8)
    d = ImageDraw.Draw(img)
    m = max(4, w // 30)
    d.rectangle((m, m, w - m - 1, h - m - 1), outline=accent + (255,), width=max(2, w // 100))
    d.rectangle((m * 2, m * 2, w - m * 2 - 1, h - m * 2 - 1), outline=mix(accent, base, 0.5) + (255,), width=1)
    low = int(h * 0.22) if sub else 0
    top = m * 2 + m // 2
    face = "serif" if max(len(line) for line in lines) <= 7 else "times"
    text_block(img, lines, face, (m * 3, top, w - m * 3, h - m * 3 - low), ink, shadow=shade(base, 0.5), depth=max(1, w // 150))
    if sub:
        rule_y = h - m * 3 - low + low // 10
        d.line([(w // 5, rule_y), (w - w // 5, rule_y)], fill=accent + (255,), width=max(1, w // 160))
        text_block(img, [sub], "gothic", (m * 4, rule_y + low // 6, w - m * 4, h - m * 3), accent)
    return wear(img, seed, 0.7)


def paint_industrial(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """Works sign: sheet metal, rivets, condensed capitals, hazard stripes."""
    w, h = size
    img = panel(size, base, seed, grime=1.5)
    d = ImageDraw.Draw(img)
    m = max(4, w // 30)
    band = int(h * 0.2)
    stripe = Image.new("RGBA", (w, band), accent + (255,))
    sd = ImageDraw.Draw(stripe)
    step = band
    for x in range(-band, w + band, step * 2):
        sd.polygon([(x, band), (x + band, 0), (x + band + step, 0), (x + step, band)], fill=(28, 26, 24, 255))
    img.paste(stripe, (0, h - band))
    d.line([(0, h - band), (w, h - band)], fill=(24, 22, 20, 255), width=max(2, w // 120))
    for x, y in ((m * 2, m * 2), (w - m * 2, m * 2)):
        d.ellipse((x - m // 2, y - m // 2, x + m // 2, y + m // 2), fill=shade(base, 0.6) + (255,))
        d.ellipse((x - m // 2, y - m // 2, x + m // 4, y + m // 4), fill=shade(base, 1.25) + (255,))
    low = int(h * 0.2) if sub else 0
    text_block(img, lines, "impact", (m * 3, m * 3, w - m * 3, h - band - m - low), ink)
    if sub:
        text_block(img, [sub], "din", (m * 3, h - band - m - low + low // 8, w - m * 3, h - band - m), ink)
    return wear(img, seed, 1.3)


def paint_shield(size, lines, sub, base, ink, accent, seed) -> Image.Image:
    """US route marker: a brown HISTORIC tab over a white shield on a black plate."""
    w, h = size
    img = panel(size, (22, 22, 24), seed, grime=0.5)
    d = ImageDraw.Draw(img)
    tab = int(h * 0.2)
    d.rectangle((0, 0, w, tab), fill=(96, 62, 34, 255))
    d.rectangle((w // 28, w // 28, w - w // 28, tab - w // 40), outline=(240, 236, 224, 255), width=max(2, w // 60))
    text_block(img, [sub or "HISTORIC"], "gothic", (w // 9, tab // 5, w - w // 9, tab - tab // 5), (244, 240, 228))
    top = tab + h // 30
    s = h - top
    m = w // 12

    def pt(u, v):
        return (m + u * (w - 2 * m), top + v * (s - m // 2))

    outline = [pt(0.04, 0.10), pt(0.20, 0.0), pt(0.38, 0.07), pt(0.5, 0.0), pt(0.62, 0.07), pt(0.80, 0.0), pt(0.96, 0.10),
               pt(0.90, 0.30), pt(1.0, 0.56), pt(0.86, 0.82), pt(0.5, 1.0), pt(0.14, 0.82), pt(0.0, 0.56), pt(0.10, 0.30)]
    d.polygon(outline, fill=(246, 244, 238, 255))
    d.line(outline + [outline[0]], fill=(22, 22, 24, 255), width=max(2, w // 40), joint="curve")
    d.line([pt(0.10, 0.33), pt(0.90, 0.33)], fill=(22, 22, 24, 255), width=max(2, w // 50))
    text_block(img, ["ROUTE"], "gothic", (int(pt(0.26, 0)[0]), int(pt(0, 0.13)[1]), int(pt(0.74, 0)[0]), int(pt(0, 0.30)[1])), (22, 22, 24))
    text_block(img, lines, "din", (int(pt(0.14, 0)[0]), int(pt(0, 0.38)[1]), int(pt(0.86, 0)[0]), int(pt(0, 0.86)[1])), (22, 22, 24))
    return wear(img, seed, 0.6)


def _icon_fish(d, box, ink):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    d.ellipse((x0 + w * 0.16, y0 + h * 0.18, x1 - w * 0.02, y1 - h * 0.18), fill=ink)
    d.polygon([(x0, y0 + h * 0.08), (x0 + w * 0.30, y0 + h * 0.5), (x0, y1 - h * 0.08)], fill=ink)
    d.polygon([(x0 + w * 0.48, y0 + h * 0.2), (x0 + w * 0.66, y0), (x0 + w * 0.74, y0 + h * 0.24)], fill=ink)


def _icon_cheese(d, box, ink):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    d.polygon([(x0, y1 - h * 0.42), (x1, y0 + h * 0.06), (x1, y1 - h * 0.42)], fill=ink)
    d.rectangle((x0, y1 - h * 0.40, x1, y1), fill=ink)
    hole = (250, 226, 120, 255)
    for cx, cy, r in ((0.30, 0.76, 0.09), (0.62, 0.70, 0.12), (0.84, 0.86, 0.07), (0.76, 0.36, 0.07)):
        d.ellipse((x0 + w * (cx - r), y0 + h * (cy - r), x0 + w * (cx + r), y0 + h * (cy + r)), fill=hole)


def _icon_star(d, box, ink):
    import math
    x0, y0, x1, y1 = box
    cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, min(x1 - x0, y1 - y0) / 2
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=ink)


def _icon_bag(d, box, ink):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    d.polygon([(x0 + w * 0.12, y0 + h * 0.34), (x1 - w * 0.12, y0 + h * 0.34), (x1, y1), (x0, y1)], fill=ink)
    d.arc((x0 + w * 0.28, y0, x1 - w * 0.28, y0 + h * 0.62), 180, 360, fill=ink, width=max(2, int(w * 0.09)))


def _icon_hat(d, box, ink):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    d.rectangle((x0 + w * 0.26, y0 + h * 0.08, x1 - w * 0.26, y1 - h * 0.26), fill=ink)
    d.ellipse((x0, y1 - h * 0.36, x1, y1 - h * 0.02), fill=ink)


ICONS = {"fish": _icon_fish, "cheese": _icon_cheese, "star": _icon_star, "bag": _icon_bag, "hat": _icon_hat}


def paint_poster(size, lines, sub, base, ink, accent, seed, icon: str = "") -> Image.Image:
    """Printed shop poster for a wall: paper, a headline, a picture, a strapline."""
    w, h = size
    img = panel(size, base, seed, grime=0.7)
    d = ImageDraw.Draw(img)
    m = max(3, w // 22)
    d.rectangle((m, m, w - m - 1, h - m - 1), outline=accent + (255,), width=max(2, w // 60))
    head = int(h * (0.44 if icon else 0.62))
    low = int(h * 0.20) if sub else 0
    text_block(img, lines, "black", (m * 2 + 2, m * 2, w - m * 2 - 2, m * 2 + head), ink, shadow=shade(base, 0.6), depth=max(1, w // 110))
    if icon in ICONS:
        ih = h - head - low - m * 5
        iw = min(w - m * 8, int(ih * 1.7))
        x0 = (w - iw) // 2
        y0 = m * 3 + head
        ICONS[icon](d, (x0, y0, x0 + iw, y0 + ih), accent + (255,))
    if sub:
        d.rectangle((m * 2, h - m * 2 - low, w - m * 2 - 1, h - m * 2), fill=accent + (255,))
        light = sum(accent) > 400
        text_block(img, [sub], "gothic", (m * 3, h - m * 2 - low + low // 6, w - m * 3, h - m * 2 - low // 7),
                   (30, 24, 20) if light else (248, 244, 232))
    return wear(img, seed, 0.9)


PAINTERS = {
    "retail": paint_retail,
    "marquee": paint_marquee,
    "park": paint_park,
    "civic": paint_civic,
    "industrial": paint_industrial,
    "shield": paint_shield,
    "poster": paint_poster,
}


# ------------------------------------------------------------- isometric cell

def project(x: float, y: float, z: float) -> tuple[float, float]:
    return (ORIGIN[0] + (x - y) * 64.0, ORIGIN[1] + (x + y) * 32.0 - z * ZS)


class Cell:
    """One sprite cell, drawn large. Add boxes back to front, then finish()."""

    def __init__(self):
        self.img = Image.new("RGBA", (CELL[0] * SS, CELL[1] * SS), (0, 0, 0, 0))

    def _p(self, x, y, z):
        sx, sy = project(x, y, z)
        return (sx * SS, sy * SS)

    def quad(self, pts3, colour) -> None:
        ImageDraw.Draw(self.img).polygon([self._p(*p) for p in pts3], fill=tuple(colour[:3]) + (255,))

    def texture(self, tex: Image.Image, tl, tr, bl, light: float = 1.0) -> None:
        """Lay a flat picture on the parallelogram with these three corners."""
        a, b, c = self._p(*tl), self._p(*tr), self._p(*bl)
        tw, th = tex.size
        bx, by = (b[0] - a[0]) / tw, (b[1] - a[1]) / tw
        cx, cy = (c[0] - a[0]) / th, (c[1] - a[1]) / th
        det = bx * cy - cx * by
        if abs(det) < 1e-9:
            return
        ka, kb = cy / det, -cx / det
        kd, ke = -by / det, bx / det
        coeffs = (ka, kb, -(ka * a[0] + kb * a[1]), kd, ke, -(kd * a[0] + ke * a[1]))
        src = tex
        if light != 1.0:
            rgb = src.convert("RGB").point(lambda v: max(0, min(255, int(v * light))))
            rgb.putalpha(src.getchannel("A"))
            src = rgb
        layer = src.transform(self.img.size, Image.AFFINE, coeffs, resample=Image.BICUBIC)
        self.img.alpha_composite(layer)

    def box(self, x0, y0, z0, x1, y1, z1, colour, south: Image.Image | None = None,
            east: Image.Image | None = None, inset: float = 0.0) -> None:
        """The three faces the camera sees: top, south (y1) and east (x1).
        A picture given for a face is set in from its edges by `inset`."""
        self.quad([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], shade(colour, 1.22))
        self.quad([(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)], shade(colour, 1.0))
        self.quad([(x1, y1, z1), (x1, y0, z1), (x1, y0, z0), (x1, y1, z0)], shade(colour, 0.72))
        if south is not None:
            self.texture(south, (x0 + inset, y1, z1 - inset), (x1 - inset, y1, z1 - inset), (x0 + inset, y1, z0 + inset))
        if east is not None:
            self.texture(east, (x1, y1 - inset, z1 - inset), (x1, y0 + inset, z1 - inset), (x1, y1 - inset, z0 + inset), light=0.86)

    def finish(self, seed: int = 0) -> Image.Image:
        # Reduce with premultiplied alpha so edge pixels keep their colour.
        small = self.img.convert("RGBa").resize(CELL, Image.Resampling.LANCZOS).convert("RGBA")
        alpha = small.getchannel("A").point(lambda v: 255 if v >= 128 else 0)
        rgb = small.convert("RGB")
        noise = Image.effect_noise(CELL, 10).point(lambda v: 128 + (v - 128) // 4)
        rgb = ImageChops.overlay(rgb, Image.merge("RGB", (noise, noise, noise)))
        out = rgb.convert("RGBA")
        out.putalpha(alpha)
        return out


def face_pixels(width: float, height: float) -> tuple[int, int]:
    """Texture size for a face this many tiles wide and high, at drawing scale."""
    return (max(8, int(round(width * 64 * SS * 1.12))), max(8, int(round(height * ZS * SS))))
