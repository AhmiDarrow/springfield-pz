"""Before/after contact sheet for the Springfield papers.

    python tools/paper_contact_sheet.py BEFORE_JSON [--root MOD_MEDIA_PARENT]

BEFORE_JSON is an older Print_Media.json (for example the one in the built
mod). The after side is tools/translate/EN/Print_Media.json with the textures
in assets/papers/ship. Each page is shown at the size the game draws it on a
1080p screen (80% of the screen height), so the sheet reads the way the paper
reads in game. Writes output/papers/contact_before_after.png plus one
full-size side-by-side per page in output/papers/compare/.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import print_media as pm  # noqa: E402

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

REPO = ROOT.parent
OUT = REPO / "output" / "papers"
SCREEN_H = 1080


def stage(src: Path, dst: Path) -> Path:
    tex = dst / "media" / "textures" / "printMedia" / "Springfield"
    if tex.exists():
        shutil.rmtree(tex)
    tex.mkdir(parents=True)
    for png in src.glob("*.png"):
        shutil.copy2(png, tex / png.name)
    return dst


def game_size(im: Image.Image) -> Image.Image:
    h = SCREEN_H * 0.8
    if im.height <= h:
        return im
    k = h / im.height
    return im.resize((round(im.width * k), round(h)), Image.LANCZOS)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("before", type=Path)
    ap.add_argument("--before-textures", type=Path, required=True,
                    help="folder holding the before side's printMedia/Springfield PNGs")
    args = ap.parse_args(argv)
    before = json.loads(args.before.read_text(encoding="utf-8"))
    after = json.loads((ROOT / "translate" / "EN" / "Print_Media.json").read_text(encoding="utf-8"))
    rb = [stage(args.before_textures, OUT / "_root_before"), pm.GAME]
    ra = [stage(REPO / "assets" / "papers" / "ship", OUT / "_root_after"), pm.GAME]
    keys = [k for k in after if k.endswith("_info") and ("News_" in k or "LabReport" in k)]
    (OUT / "compare").mkdir(parents=True, exist_ok=True)
    label = ImageFont.truetype("arialbd.ttf", 22)
    pairs = []
    for k in keys:
        name = k[len("Print_Media_Sgf"):-len("_info")]
        b = game_size(pm.render(before[k], rb).convert("RGB")) if k in before else None
        a = game_size(pm.render(after[k], ra).convert("RGB"))
        w = a.width + (b.width if b else a.width) + 30
        pair = Image.new("RGB", (w, a.height + 40), (40, 40, 40))
        d = ImageDraw.Draw(pair)
        if b:
            pair.paste(b, (0, 40))
        pair.paste(a, (w - a.width, 40))
        d.text((10, 8), f"{name}  BEFORE", font=label, fill=(255, 190, 120))
        d.text((w - a.width + 10, 8), f"{name}  AFTER", font=label, fill=(150, 230, 150))
        pair.save(OUT / "compare" / f"{name}.png")
        pairs.append(pair)
    # overview: every pair at half the game size, two per row
    thumbs = [p.resize((p.width // 2, p.height // 2), Image.LANCZOS) for p in pairs]
    cols = 2
    tw = max(t.width for t in thumbs)
    th = max(t.height for t in thumbs)
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * 10, ((len(thumbs) + cols - 1) // cols) * (th + 10) + 10), (25, 25, 25))
    for i, t in enumerate(thumbs):
        sheet.paste(t, (10 + (i % cols) * (tw + 10), 10 + (i // cols) * (th + 10)))
    sheet.save(OUT / "contact_before_after.png")
    print(f"{len(pairs)} pages -> {OUT / 'contact_before_after.png'} and {OUT / 'compare'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
