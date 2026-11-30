"""Art for the Springfield print media: photos, fliers, masthead, lab form.

    python tools/make_paper_art.py gen [names...] [--force]   # call the image model for missing plates
    python tools/make_paper_art.py build                       # compose every shipped PNG from the plates

Plates (model output, no lettering) live in assets/papers/src/, their prompts
in assets/papers/prompts/. `build` writes the shipped textures to
assets/papers/ship/, which tools/sync_mod.py copies to
common/media/textures/printMedia/Springfield/ in the mod.

Image models cannot letter reliably, so nothing the reader has to read is
generated: newspaper photos carry no text (the layout markup sets the type),
and flier lettering is drawn here with PIL.

Photos are made with the image-edit endpoint and one of the game's own
newspaper photos as the style anchor, so they come back as the same smooth
greyscale low-poly render. The anchor is read from the game install and only
a downsized copy is sent; it is not stored in the repo.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
PAPERS = ROOT / "assets" / "papers"
SRC = PAPERS / "src"
PROMPTS = PAPERS / "prompts"
SHIP = PAPERS / "ship"
CACHE = ROOT / "output" / "papers"
GEN_IMAGE = ROOT / "assets" / "legends" / "gen_image.py"
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
ANCHOR = GAME / "media" / "textures" / "printMedia" / "NewspaperPics" / "KnoxJuly1.png"
FONTS = Path(r"C:\Windows\Fonts")
# AhmiPrint (SIL OFL 1.1, assets/papers/fonts): the typewriter and newspaper face for typed text.
PRINT_FONTS = PAPERS / "fonts"

PHOTO_STYLE = (
    "Keep this exact rendering style: a black and white press photo of a simple stylized 3D video game render, "
    "smooth shading, the people are Project Zomboid in-game character models: realistic adult body proportions, "
    "low-polygon heads with simple painted faces, plain cloth textures; not toys, not LEGO, not Roblox, not "
    "cartoon. Soft natural light, shallow depth of field, greyscale, slight film grain. Summer 1993 in the "
    "Missouri Ozarks. "
    "Replace the whole scene with: {what} "
    "No flags, no seals, no text, no letters, no numbers, no logos, no signs with writing."
)

PHOTOS = {
    "fair": "a teenage 4-H girl in jeans and a white shirt shows a big spotted show pig in a straw-floored livestock "
            "barn at a county fairgrounds, a farmer in a cap watching, fans hanging from the rafters, hot summer light.",
    "graft": "night on a narrow gravel farm road between cedar trees, a pickup truck's headlights on a rusted iron "
             "farm gate hung with a chain and padlock, an old two-storey farmhouse dark beyond it; two scared "
             "teenage boys stand by the truck while a county deputy shines a flashlight at the gate.",
    "caverns": "an open-top tour jeep pulling a small open tram full of tourists drives along a paved road inside a "
               "large lit limestone cave with stalactites and flowstone, a guide with a microphone headset in front.",
    "howler": "a heavyset middle-aged sheriff's deputy in a uniform shirt and campaign hat stands at a split-rail "
              "fence at the edge of a grassy Civil War battlefield at dawn, pointing toward a cedar-covered ridge.",
    "creek": "two city public works men in hard hats, rubber waders and work gloves stand at the dark square mouth of "
             "a huge concrete box culvert where a shallow creek runs out, one holding a muddy shopping cart, the "
             "other rolling an old tire; downtown brick buildings above the culvert wall.",
    "snawfus": "a rural mail carrier in a short-sleeved uniform shirt leans out of a small boxy mail jeep stopped on a "
               "gravel country road, and two kids with bicycles beside him point toward a line of cedar and dogwood "
               "trees on a hillside.",
    "cheese": "a wide shot down a vast underground warehouse carved from limestone, rows of square rock pillars "
              "and a low rock ceiling lit by hanging sodium lamps, stacked pallets of boxed cheese, a forklift in the "
              "middle distance and a middle-aged man with a moustache and a clipboard standing beside it.",
    "doling": "a lifeguard in a T-shirt and cap sits on a tall white lifeguard chair beside a small park lake, "
              "families on beach towels on the grass bank; behind them a tall chain-link fence and the sheer rock wall "
              "of a flooded old quarry.",
    "route": "night on a small downtown square, classic 1950s and 1960s American cars with chrome bumpers parked "
             "nose to tail around a fountain plaza, people in shorts leaning on fenders, brick storefronts lit up.",
    "blue": "an elderly Ozark farmer in bib overalls and a straw hat crouches on a muddy creek bank in the woods and "
            "points at a single enormous bare human footprint pressed deep into the mud, much bigger than his boot.",
    "sequiota": "a park worker in a work shirt crouches at the mouth of a small cave that opens over still spring "
                "water, a heavy steel bar grate across the cave, his flashlight on long scrape marks in the wet "
                "mud bank below the grate; trees and a footbridge behind him.",
    "subject": "night outside the entrance to an underground cold-storage warehouse cut into a limestone bluff, "
               "a loading dock with a big steel roll-up door, a short railroad spur with a refrigerated boxcar, and a "
               "night watchman with a flashlight standing at a chain-link gate looking back over his shoulder.",
}

FLIER_STYLE = (
    "Colour illustration for a 1993 American small-town promotional flier, painted in the style of a stylized "
    "3D video game render like Project Zomboid's in-world posters: simple chunky shapes, warm saturated colours, "
    "soft light, a little worn print texture. Full-bleed scene, the subject in the middle of the frame with open "
    "sky or empty space at the top for a title. {what} Absolutely no text, no letters, no numbers, no logos, no signs."
)

FLIERS = {
    "weekender": "A summer evening on a small Missouri downtown square with a round fountain, brick storefronts, "
                 "a vintage car, a family with ice cream cones, and a lit Ferris wheel in the far distance.",
    "tour": "An open-top jeep pulling a little open tram of happy tourists drives into a glowing lit limestone cave "
            "full of stalactites, warm lamps along the rock, cool blue shadows.",
    "battle": "A Civil War cannon on a grassy ridge at golden hour beside a split-rail fence, rolling Ozark hills and "
              "cedar trees, a few wildflowers, a park visitor family walking a path in the distance.",
    "bears": "A maroon and white American college football helmet and a football resting on a bench at the edge of a "
             "sunlit stadium field, maroon bleachers behind, summer haze.",
    "shrine": "A grand 1920s brick Moorish-revival temple auditorium with arched windows and a lit marquee frame at "
              "dusk, couples in 1990s clothes walking in, old cars at the curb, warm windows.",
    "swim": "Kids in 1990s swimsuits jumping off a wooden dock into a sparkling small park lake on a hot July day, "
            "a lifeguard chair, a red ice cream stand, big shade trees.",
}

LAB_PLATE = ("A plain sheet of old off-white office paper photographed flat from above, filling the whole frame, "
             "faint water damage at one corner, a light coffee ring, a few creases, a paper clip at the top left. "
             "Completely blank: no text, no letters, no lines, no logos.")


# ------------------------------------------------------------------ generation

def anchor() -> Path:
    out = CACHE / "style_anchor.jpg"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(ANCHOR).convert("RGB")
        im.thumbnail((1200, 1200))
        im.save(out, quality=88)
    return out


def gen_one(name: str, force: bool) -> bool:
    if name.startswith("photo_"):
        key = name[6:]
        prompt, aspect, image = PHOTO_STYLE.format(what=PHOTOS[key]), "4:3", anchor()
    elif name.startswith("flier_"):
        key = name[6:]
        prompt, aspect, image = FLIER_STYLE.format(what=FLIERS[key]), "2:3", None
    elif name == "lab_paper":
        prompt, aspect, image = LAB_PLATE, "2:3", None
    else:
        raise SystemExit(f"unknown plate {name}")
    png = SRC / f"{name}.png"
    if png.exists() and not force:
        return True
    PROMPTS.mkdir(parents=True, exist_ok=True)
    pfile = PROMPTS / f"{name}.txt"
    pfile.write_text(prompt + "\n", encoding="utf-8")
    cmd = [sys.executable, str(GEN_IMAGE), "--prompt-file", str(pfile), "--out", str(png), "--aspect", aspect]
    if image:
        cmd += ["--image", str(image)]
    ok = subprocess.run(cmd).returncode == 0
    print(f"{name}: {'ok' if ok else 'FAILED'}", flush=True)
    return ok


def all_plates() -> list[str]:
    return [f"photo_{k}" for k in PHOTOS] + [f"flier_{k}" for k in FLIERS] + ["lab_paper"]


# ------------------------------------------------------------------ composing

def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    local = PRINT_FONTS / name
    return ImageFont.truetype(str(local if local.is_file() else FONTS / name), size)


def grain(im: Image.Image, amount: float, seed: int = 1) -> Image.Image:
    import numpy as np
    rng = np.random.default_rng(seed)
    a = np.asarray(im).astype(float)
    noise = rng.normal(0, amount, a.shape[:2])
    if a.ndim == 3:
        noise = noise[:, :, None]
    return Image.fromarray(np.clip(a + noise, 0, 255).astype("uint8"))


def build_photo(key: str) -> None:
    im = Image.open(SRC / f"photo_{key}.png").convert("L")
    im = ImageOps.autocontrast(im, cutoff=0.5)
    im = ImageEnhance.Contrast(im).enhance(1.08)
    # 3:2, the frame make_springfield_papers.py gives the front-page photo
    im = ImageOps.fit(im, (1200, 800), Image.LANCZOS, centering=(0.5, 0.45))
    im = grain(im, 5, seed=len(key))
    im.save(SHIP / f"Photo_{key}.png", optimize=True)


def text_w(draw: ImageDraw.ImageDraw, s: str, f) -> int:
    box = draw.textbbox((0, 0), s, font=f)
    return box[2] - box[0]


def fit(draw, s: str, name: str, size: int, width: int):
    while size > 10:
        f = font(name, size)
        if text_w(draw, s, f) <= width:
            return f
        size -= 2
    return font(name, size)


def centered(draw, y: int, s: str, f, fill, W: int, stroke=0, stroke_fill=None, shadow=None) -> int:
    w = text_w(draw, s, f)
    x = (W - w) // 2
    if shadow:
        draw.text((x + 4, y + 5), s, font=f, fill=shadow)
    draw.text((x, y), s, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
    box = draw.textbbox((x, y), s, font=f)
    return box[3]


def wrap(draw, s: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = (cur + " " + word).strip()
        if text_w(draw, trial, f) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def paper_texture(size, base=(238, 228, 204), seed=3) -> Image.Image:
    import numpy as np
    rng = np.random.default_rng(seed)
    w, h = size
    low = Image.fromarray((rng.random((h // 24 + 1, w // 24 + 1)) * 255).astype("uint8")).resize((w, h), Image.BICUBIC)
    a = np.asarray(low).astype(float)[:, :, None] / 255
    rgb = np.array(base, float) * (0.94 + 0.08 * a)
    im = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"))
    return grain(im, 4, seed)


# Each flier: art crop box (fraction of page), palette, and the lettering.
# Lines are (kind, text). Kinds: title, sub, body, tag, foot.
FLIER_LAYOUT = {
    "weekender": dict(
        bg=(244, 233, 205), ink=(52, 38, 30), accent=(170, 46, 36), band=(32, 70, 96),
        title=["GREENE COUNTY", "WEEKENDER"], title_font="impact.ttf",
        sub="Where to go when the house is too hot",
        body=["Park Central Square - if you want people.",
              "Dickerson Park Zoo - shade, and a tiger that ignores you.",
              "Ozark Empire Fair - July 30 to August 8. Ham It Up!",
              "Fantastic Caverns - a jacket in July.",
              "Sequiota Park - a spring and a short cave.",
              "Wilson's Creek - grass older than you."],
        foot="The Square is the middle. Everything else is a decision."),
    "tour": dict(
        bg=(24, 30, 40), ink=(240, 232, 214), accent=(244, 176, 60), band=(150, 40, 30),
        title=["FANTASTIC", "CAVERNS"], title_font="impact.ttf",
        sub="Ride the cave. Keep your arms in.",
        body=["The jeep-drawn tour, north of Springfield.",
              "Sixty degrees all year. July included.",
              "Tours all day. The gift shop runs longer.",
              "Do not write your name on the rock.",
              "The rock is older than your name, and ruder."],
        foot="North on Highway 13, then follow the signs."),
    "battle": dict(
        bg=(232, 222, 196), ink=(44, 40, 36), accent=(120, 32, 28), band=(52, 62, 44),
        title=["WILSON'S CREEK"], title_font="georgiab.ttf",
        sub="August 10, 1861. The grass remembers.",
        body=["National Battlefield, southwest of Springfield.",
              "Living-history weekend leads up to the anniversary.",
              "The visitor path is the path.",
              "Dogs on leashes. Rumors on leashes too.",
              "The ridge has been loud at night. Staff calls it wildlife.",
              "Hike in daylight anyway."],
        foot="Tour road open daily. Stay off the creek banks."),
    "bears": dict(
        bg=(236, 230, 222), ink=(70, 18, 28), accent=(110, 22, 36), band=(110, 22, 36),
        title=["SMSU BEARS"], title_font="ariblk.ttf",
        sub="Southwest Missouri State. Not the other name.",
        body=["The school on the south side is SMSU.",
              "It will keep that name for a while yet.",
              "Fall camp talk is already too loud.",
              "Wear maroon. Park where the sign says.",
              "The sign is older than the argument."],
        foot="Go Bears. Bring a hat. The concrete gives the sun back."),
    "shrine": dict(
        bg=(30, 24, 38), ink=(244, 230, 200), accent=(214, 170, 72), band=(120, 30, 44),
        title=["SHRINE MOSQUE"], title_font="georgiab.ttf",
        sub="The marquee is the honest part.",
        body=["Abou Ben Adhem Shrine Mosque, downtown.",
              "Shows posted on the marquee are the shows.",
              "Park early or walk from the Square.",
              "Commercial Street is awake on cruise night.",
              "No refunds on weather. It is Missouri."],
        foot="St. Louis Street, a short walk east of the Square."),
    "swim": dict(
        bg=(226, 240, 244), ink=(20, 50, 70), accent=(214, 60, 46), band=(20, 90, 130),
        title=["DOLING PARK"], title_font="ariblk.ttf",
        sub="Swim in the lake. Not in the pit.",
        body=["The park lake is staffed and posted. Use it.",
              "The old Garrett quarry next door is fenced.",
              "The pit is flooded. The fence is new.",
              "The sign is short because the idea is short.",
              "Ice cream is in the park. Heroics are not."],
        foot="North Springfield. Lifeguard on duty, noon to dusk."),
}


def build_flier(key: str) -> None:
    L = FLIER_LAYOUT[key]
    W, H = 1240, 1754
    page = paper_texture((W, H), L["bg"], seed=len(key) + 7)
    if sum(L["bg"]) < 200:
        page = Image.new("RGB", (W, H), L["bg"])
        page = grain(page, 3, len(key))
    d = ImageDraw.Draw(page)
    # border
    d.rectangle([28, 28, W - 29, H - 29], outline=L["accent"], width=10)
    d.rectangle([48, 48, W - 49, H - 49], outline=L["ink"], width=3)
    # title
    y = 86
    for line in L["title"]:
        f = fit(d, line, L["title_font"], 190, W - 200)
        y = centered(d, y, line, f, L["accent"], W, stroke=4, stroke_fill=L["ink"]) + 14
    f = fit(d, L["sub"], "georgiai.ttf", 60, W - 200)
    y = centered(d, y + 6, L["sub"], f, L["ink"], W) + 26
    # body first, so the art takes whatever height is left
    fb = font("georgiab.ttf", 40)
    body = [wrap(d, line, fb, W - 260) for line in L["body"]]
    body_h = sum(len(parts) * 50 + 4 for parts in body)
    band_top = H - 150
    aw = W - 160
    ah = band_top - 30 - body_h - 30 - 16 - y
    art = Image.open(SRC / f"flier_{key}.png").convert("RGB")
    art = ImageOps.fit(art, (aw, ah), Image.LANCZOS, centering=(0.5, 0.55))
    frame = Image.new("RGB", (aw + 16, ah + 16), L["ink"])
    frame.paste(art, (8, 8))
    page.paste(frame, (80 - 8, y))
    y += ah + 16 + 30
    bullet = 22
    for parts in body:
        for i, part in enumerate(parts):
            if i == 0:
                cy = y + 26
                d.ellipse([110, cy - bullet // 2, 110 + bullet, cy + bullet // 2], fill=L["accent"])
            d.text((150, y), part, font=fb, fill=L["ink"])
            y += 50
        y += 4
    # footer band
    d.rectangle([48, band_top, W - 49, H - 49], fill=L["band"])
    ff = fit(d, L["foot"], "georgiai.ttf", 44, W - 180)
    centered(d, band_top + 30, L["foot"], ff, (250, 244, 230), W)
    page.save(SHIP / f"Flier_{key}.png", optimize=True)


def build_masthead() -> None:
    """The News-Leader nameplate as an RGBA logo, like the vanilla logos/*.png."""
    W, H = 2000, 300
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink = (20, 18, 16, 255)
    f = fit(d, "Springfield News-Leader", "timesbd.ttf", 230, W - 120)
    box = d.textbbox((0, 0), "Springfield News-Leader", font=f)
    x = (W - (box[2] - box[0])) // 2 - box[0]
    d.text((x, 14 - box[1] + 10), "Springfield News-Leader", font=f, fill=ink)
    fs = font("timesi.ttf", 46)
    tag = "Serving the Ozarks  -  Greene County's Daily Newspaper"
    tw = text_w(d, tag, fs)
    d.text(((W - tw) // 2, 236), tag, font=fs, fill=ink)
    d.line([(60, 258), ((W - tw) // 2 - 30, 258)], fill=ink, width=4)
    d.line([((W + tw) // 2 + 30, 258), (W - 60, 258)], fill=ink, width=4)
    im.save(SHIP / "Masthead_NewsLeader.png", optimize=True)


LAB_LINES = [
    ("head", "OBSERVATION LOG  -  SEALED WING, LEVEL 3"),
    ("field", "SUBJECT:  7          RECEIVED:  NOV 1989          FILE:  K-3/7"),
    ("field", "SHIFT:  2200 - 0600          DATE:  JUNE 28, 1993"),
]


LAB_RULE_PITCH = 46  # px between rules at 1240 wide; tools/make_springfield_papers.py lab_page() matches


def build_lab_form() -> None:
    """Letterhead and ruled form; the report text itself is layout markup."""
    W, H = 1240, 1754
    if (SRC / "lab_paper.png").exists():
        page = ImageOps.fit(Image.open(SRC / "lab_paper.png").convert("RGB"), (W, H), Image.LANCZOS)
        page = ImageEnhance.Color(page).enhance(0.6)
    else:
        page = paper_texture((W, H), (240, 236, 222))
    d = ImageDraw.Draw(page)
    ink = (40, 44, 52)
    red = (150, 34, 30)
    # letterhead: a plain seal ring and the contract name
    d.ellipse([90, 80, 250, 240], outline=ink, width=6)
    d.ellipse([112, 102, 228, 218], outline=ink, width=2)
    d.polygon([(170, 120), (204, 192), (136, 192)], outline=ink, width=4)
    d.text((290, 92), "OZARK REGIONAL COLD STORAGE  -  CONTRACT ANNEX", font=font("arialbd.ttf", 32), fill=ink)
    d.text((290, 148), "Level 3 (Sealed)  -  Restricted Distribution  -  Do Not Remove From Wing",
           font=font("arial.ttf", 28), fill=ink)
    d.text((290, 192), "Form OBS-4 (Rev. 2/91)", font=font("arialbd.ttf", 28), fill=ink)
    d.line([(90, 270), (W - 90, 270)], fill=ink, width=5)
    d.line([(90, 280), (W - 90, 280)], fill=ink, width=2)
    y = 306
    for kind, s in LAB_LINES:
        f = font("AhmiPrint-Bold.ttf" if kind == "head" else "AhmiPrint-Regular.ttf", 32 if kind == "head" else 29)
        d.text((100, y), s, font=f, fill=ink)
        y += 52
    d.line([(90, y + 6), (W - 90, y + 6)], fill=ink, width=2)
    # ruled area for the typed report (make_springfield_papers.py sets the text
    # on top: first rule at y + 70 = 532, then every LAB_RULE_PITCH px)
    for ry in range(y + 70, H - 260, LAB_RULE_PITCH):
        d.line([(100, ry), (W - 100, ry)], fill=(170, 186, 204), width=2)
    d.line([(170, y + 20), (170, H - 270)], fill=(214, 150, 150), width=2)
    # rubber stamp
    stamp = Image.new("RGBA", (640, 150), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    sd.rectangle([6, 6, 633, 143], outline=red + (200,), width=8)
    sd.text((30, 26), "NOT FOR TRANSFER", font=font("impact.ttf", 84), fill=red + (190,))
    stamp = stamp.rotate(8, expand=True, resample=Image.BICUBIC)
    # low on the page, under the typed log and the handwritten note
    page.paste(stamp, (W - 760, H - 400), stamp)
    d.text((100, H - 130), "Reviewed: ______________     Initials: ______     Copy 2 of 3",
           font=font("AhmiPrint-Regular.ttf", 29), fill=ink)
    page = grain(page, 2.0, 11)
    page.save(SHIP / "LabReport_Form.png", optimize=True)


def build() -> int:
    SHIP.mkdir(parents=True, exist_ok=True)
    missing = [p for p in all_plates() if p != "lab_paper" and not (SRC / f"{p}.png").exists()]
    if missing:
        print("plates not generated yet:", ", ".join(missing))
        return 1
    for key in PHOTOS:
        build_photo(key)
    for key in FLIERS:
        build_flier(key)
    build_masthead()
    build_lab_form()
    for p in sorted(SHIP.glob("*.png")):
        im = Image.open(p)
        print(f"  {p.name:28s} {im.size[0]}x{im.size[1]} {im.mode} {p.stat().st_size // 1024} KB")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["gen", "build"])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "gen":
        SRC.mkdir(parents=True, exist_ok=True)
        failed = sum(not gen_one(n, args.force) for n in (args.names or all_plates()))
        return 1 if failed else 0
    return build()


if __name__ == "__main__":
    sys.exit(main())
