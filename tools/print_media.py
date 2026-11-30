"""Read, measure and preview Project Zomboid print-media layout strings.

The game's PZAPI/ui/organisms/PrintMedia.lua splits a layout on "<" and ">",
then the parameter block on "," and ":". parse() does the same, so anything
it rejects the game rejects too.

Text is measured with the game's own SDF bitmap fonts (media/fonts/*.fnt).
render() draws an approximate preview with PIL: solid and textured rects,
and text set from the SDF atlases. Rotation of the paper stack is applied;
textLeading is treated as extra font units per line.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
FONT_DIR = GAME / "media" / "fonts"
FONT_FILES = {
    "SdfOldBold": "SdfOldBold", "SdfOldRegular": "SdfOldRegular", "SdfOldBoldItalic": "SdfOldBoldItalic",
    "SdfOldItalic": "SdfOldItalic", "SdfRegular": "sdfRegular", "SdfBold": "sdfBold", "SdfItalic": "sdfItalic",
    "SdfBoldItalic": "sdfBoldItalic", "SdfCaveat": "sdfCaveat", "SdfRobertoSans": "sdfRobertoSans",
}


# ------------------------------------------------------------------ parsing

class ParseError(ValueError):
    pass


def parse(data: str) -> list[dict]:
    """Elements as dicts: params (str values) plus '_text' for text elements."""
    out = []
    for val in data.split("<"):
        if val == "":
            continue
        parts = val.split(">")
        params = {}
        for v in parts[0].split(","):
            kv = v.split(":")
            if len(kv) < 2 or kv[0].strip() == "" and kv[1].strip() == "":
                raise ParseError(f"incorrect parameter {v!r} in <{parts[0][:60]}>")
            if len(kv) > 2:
                raise ParseError(f"extra ':' in parameter {v!r}")
            params[kv[0].strip()] = kv[1].strip()
        if len(parts) > 2:
            raise ParseError(f"stray '>' after <{parts[0][:40]}>")
        if params.get("type") == "text":
            params["_text"] = parts[1] if len(parts) > 1 else ""
        elif len(parts) > 1 and parts[1].strip():
            raise ParseError(f"text after a non-text element: {parts[1][:40]!r}")
        out.append(params)
    return out


# ------------------------------------------------------------------ fonts

class Font:
    def __init__(self, name: str):
        self.name = name
        path = FONT_DIR / (FONT_FILES[name] + ".fnt")
        text = path.read_text(encoding="utf-8", errors="replace")
        common = re.search(r"lineHeight=(\d+)\s+base=(\d+)", text)
        self.line_height, self.base = int(common.group(1)), int(common.group(2))
        self.pages = {int(i): FONT_DIR / f for i, f in re.findall(r'page id=(\d+) file="([^"]+)"', text)}
        self.chars = {}
        for m in re.finditer(r"char id=(\d+)\s+(.*)", text):
            kv = dict(re.findall(r"(\w+)=(-?\d+)", m.group(2)))
            self.chars[int(m.group(1))] = {k: int(v) for k, v in kv.items()}
        self.kern = {}
        for a, b, amt in re.findall(r"kerning first=(\d+)\s+second=(\d+)\s+amount=(-?\d+)", text):
            self.kern[(int(a), int(b))] = int(amt)
        self._atlas = {}

    def has(self, ch: str) -> bool:
        return ord(ch) in self.chars

    def width(self, s: str) -> float:
        w, prev = 0, None
        for ch in s:
            c = self.chars.get(ord(ch)) or self.chars.get(ord("?"))
            if prev is not None:
                w += self.kern.get((prev, ord(ch)), 0)
            w += c["xadvance"]
            prev = ord(ch)
        return w

    def atlas(self, page: int):
        from PIL import Image
        if page not in self._atlas:
            im = Image.open(self.pages[page]).convert("RGBA")
            r, g, b, a = im.split()
            # the game's shader reads the distance from alpha (media/shaders/sdf.frag);
            # the colour channels are a hard 0/255 mask
            best = max((a, r, g, b), key=lambda ch: len(set(ch.getdata())))
            self._atlas[page] = best
        return self._atlas[page]


@lru_cache(maxsize=None)
def font(name: str) -> Font:
    if name not in FONT_FILES:
        raise KeyError(name)
    return Font(name)


def wrap_lines(text: str, f: Font, auto_width: float | None) -> list[str]:
    """Lines as the game would break them: '^' is a newline; autoWidth (font
    units) wraps greedily on spaces."""
    lines = []
    for para in text.split("^"):
        if not auto_width:
            lines.append(para)
            continue
        cur = ""
        for word in para.split(" "):
            trial = word if cur == "" else cur + " " + word
            if f.width(trial) <= auto_width or cur == "":
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
    return lines


def text_box(el: dict) -> tuple[float, float]:
    f = font(el.get("font", "SdfRegular"))
    sx = float(el.get("scaleX", 1))
    sy = float(el.get("scaleY", 1))
    lead = float(el.get("textLeading", 0))
    aw = float(el["autoWidth"]) if "autoWidth" in el else None
    lines = wrap_lines(el.get("_text", ""), f, aw)
    w = max((f.width(s) for s in lines), default=0)
    h = len(lines) * (f.line_height + lead) - lead
    return w * sx, h * sy


# ------------------------------------------------------------------ preview

def _comp(canvas, img, x: int, y: int) -> None:
    """alpha_composite that tolerates offsets off the canvas."""
    if x < 0 or y < 0:
        img = img.crop((max(0, -x), max(0, -y), img.width, img.height))
        x, y = max(0, x), max(0, y)
    if img.width <= 0 or img.height <= 0 or x >= canvas.width or y >= canvas.height:
        return
    img = img.crop((0, 0, min(img.width, canvas.width - x), min(img.height, canvas.height - y)))
    canvas.alpha_composite(img, (x, y))


def render(data: str, texture_root: list[Path], scale: float = 1.0):
    """PIL preview of one layout. texture_root: folders that hold media/..."""
    from PIL import Image, ImageOps
    els = parse(data)
    parent = next((e for e in els if e.get("type") == "parent"), {"width": "800", "height": "800"})
    W, H = int(float(parent["width"])), int(float(parent["height"]))
    canvas = Image.new("RGBA", (W, H), (48, 48, 48, 255))

    def find_tex(path: str):
        for root in texture_root:
            p = root / path
            if p.is_file():
                return p
        return None

    for el in els:
        kind = el.get("type")
        a = float(el.get("a", 1))
        col = tuple(int(255 * float(el.get(k, 1))) for k in ("r", "g", "b"))
        x, y = float(el.get("x", 0)), float(el.get("y", 0))
        if kind == "texture":
            w, h = float(el.get("width", 0)), float(el.get("height", 0))
            sx, sy = float(el.get("scaleX", 1)), float(el.get("scaleY", 1))
            if "texture" in el:
                p = find_tex(el["texture"])
                if p is None:
                    continue
                img = Image.open(p).convert("RGBA").resize((max(1, int(abs(w * sx))), max(1, int(abs(h * sy)))))
                if sx < 0:
                    img = ImageOps.mirror(img)
                if sy < 0:
                    img = ImageOps.flip(img)
                if col != (255, 255, 255):
                    r, g, b, al = img.split()
                    r = r.point(lambda v, c=col[0]: v * c // 255)
                    g = g.point(lambda v, c=col[1]: v * c // 255)
                    b = b.point(lambda v, c=col[2]: v * c // 255)
                    img = Image.merge("RGBA", (r, g, b, al))
            else:
                img = Image.new("RGBA", (max(1, int(w * sx)), max(1, int(h * sy))), col + (255,))
            if a < 1:
                img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
            px = x - float(el.get("pivotX", 0)) * img.width
            py = y - float(el.get("pivotY", 0)) * img.height
            ang = float(el.get("angle", 0))
            if ang:
                img = img.rotate(-ang, expand=True, resample=Image.BICUBIC)
            _comp(canvas, img, int(round(px)), int(round(py)))
        elif kind == "text":
            f = font(el.get("font", "SdfRegular"))
            sx, sy = float(el.get("scaleX", 1)), float(el.get("scaleY", 1))
            lead = float(el.get("textLeading", 0))
            # as AtomUIText/sdf.frag: smoothing 0.125 / on-screen scale, edge at
            # 0.5, or at (1 - outlineThick) / 2 when an outline is set
            thick = float(el.get("outlineThick", 0))
            edge = (1 - thick) / 2 if thick else 0.5
            soft = 0.125 / max(0.05, sy * scale)

            def sdf_lut(v, edge=edge, soft=soft):
                t = min(1.0, max(0.0, (v / 255 - (edge - soft)) / (2 * soft)))
                return int(255 * t * t * (3 - 2 * t))
            aw = float(el["autoWidth"]) if "autoWidth" in el else None
            lines = wrap_lines(el.get("_text", ""), f, aw)
            bw, bh = text_box(el)
            ox = x - float(el.get("pivotX", 0)) * bw
            oy = y - float(el.get("pivotY", 0)) * bh
            for li, line in enumerate(lines):
                cx = 0.0
                ly = oy + li * (f.line_height + lead) * sy
                prev = None
                for ch in line:
                    c = f.chars.get(ord(ch)) or f.chars.get(ord("?"))
                    if prev is not None:
                        cx += f.kern.get((prev, ord(ch)), 0)
                    prev = ord(ch)
                    if c["width"] > 0 and c["height"] > 0:
                        atlas = f.atlas(c["page"])
                        g = atlas.crop((c["x"], c["y"], c["x"] + c["width"], c["y"] + c["height"]))
                        gw, gh = max(1, round(c["width"] * sx)), max(1, round(c["height"] * sy))
                        g = g.resize((gw, gh), Image.BILINEAR)
                        mask = g.point(sdf_lut)
                        if a < 1:
                            mask = mask.point(lambda v: int(v * a))
                        glyph = Image.new("RGBA", (gw, gh), col + (255,))
                        glyph.putalpha(mask)
                        _comp(canvas, glyph, int(round(ox + (cx + c["xoffset"]) * sx)),
                                              int(round(ly + c["yoffset"] * sy)))
                    cx += c["xadvance"]
    if scale != 1.0:
        canvas = canvas.resize((int(W * scale), int(H * scale)), Image.LANCZOS)
    return canvas
