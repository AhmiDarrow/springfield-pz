"""Build the Local Legends loot: models, textures, icons, items, recipes, names.

    python tools/make_legend_loot.py            # write everything into the Legends bundle
    python tools/make_legend_loot.py --check    # validate names against the game, write nothing

Sources: assets/legends/loot/<id>/<id>.glb and .png (concept plate), read
through tools/loot_extract_mesh.py (Blender), cached in output/loot_src/.

What it writes under assets/legends/map_bundle/common/media/:
  models_X/Legends/Loot/SGF_*.x        static meshes, sized in body units
  textures/legends/loot/*.png          256 px colour maps
  textures/Item_SGF_*.png              32 px inventory icons (from the plates)
  textures/Clothes/...                 fur, scale and hide skins for the three wearables
  clothing/clothingItems/SGF_*.xml     wearables on the vanilla poncho, vest and pack meshes
  scripts/sgf_legend_loot.txt          items, models and recipes (module Base, SGF_ prefix)
  lua/shared/Translate/EN/*.json       names, recipe names, tooltips
and the three GUIDs it adds to fileGuidTable.xml.

Sizes: the game's body is 0.98 units tall for a 1.8 m person, so a length
in metres is divided by 1.84. A world item rests on y = 0; a weapon has its
grip at the origin and its length along +y, like the vanilla bat and knife.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
LOOT = ROOT / "assets" / "legends" / "loot"
CACHE = ROOT / "output" / "loot_src"
MEDIA = ROOT / "assets" / "legends" / "map_bundle" / "common" / "media"
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
UNIT = 1.84                     # metres per body unit

# id -> (model name, kind, longest side in metres, grip end for weapons)
MESHES = {
    "club":            ("SGF_Club", "weapon", 1.00, "thin"),
    "claw_knife":      ("SGF_ClawKnife", "weapon", 0.34, "thick"),
    "shackle":         ("SGF_Shackle", "weapon", 0.62, "thick"),
    "kept_hide":       ("SGF_KeptHide", "world", 0.75, None),
    "gowrow_hide":     ("SGF_GowrowHide", "world", 0.62, None),
    "howler_pelt":     ("SGF_HowlerPelt", "world", 0.68, None),
    "snawfus_hide":    ("SGF_SnawfusHide", "world", 0.58, None),
    "gowrow_claws":    ("SGF_GowrowClaws", "world", 0.22, None),
    "gowrow_jaw":      ("SGF_GowrowJaw", "world", 0.62, None),
    "howler_horns":    ("SGF_HowlerHorns", "world", 0.46, None),
    "snawfus_antlers": ("SGF_SnawfusAntlers", "world", 0.74, None),
    "hoard_pouch":     ("SGF_HoardPouch", "world", 0.22, None),
    "surgical_kit":    ("SGF_SurgicalKit", "world", 0.32, None),
}


# ------------------------------------------------------------------ meshes

def load_mesh(item: str) -> dict:
    npz, glb = CACHE / f"{item}.npz", LOOT / item / f"{item}.glb"
    if not npz.exists() or glb.stat().st_mtime > npz.stat().st_mtime:
        blender = shutil.which("blender")
        if blender is None:
            raise SystemExit("Blender is needed to read the .glb files")
        CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run([blender, "-b", "--python", str(ROOT / "tools" / "loot_extract_mesh.py"),
                        "--", str(CACHE), str(glb)], check=True, capture_output=True)
    d = np.load(npz)
    return {k: d[k].copy() for k in ("verts", "tris", "uvs", "normals")}


def orient(mesh: dict, kind: str, metres: float, grip: str | None) -> None:
    """Turn the mesh onto its principal axes and size it."""
    v = mesh["verts"] - mesh["verts"].mean(axis=0)
    _w, vec = np.linalg.eigh(np.cov(v.T))
    axes = vec[:, ::-1].T                       # rows: longest, middle, shortest
    if np.linalg.det(axes) < 0:
        axes[2] *= -1
    p = v @ axes.T
    n = mesh["normals"] @ axes.T
    if kind == "weapon":
        # length along +y; the grip end at the origin
        out = np.stack([p[:, 1], p[:, 0], p[:, 2]], axis=1)
        nn = np.stack([n[:, 1], n[:, 0], n[:, 2]], axis=1)
        lo, hi = out[:, 1].min(), out[:, 1].max()
        span = hi - lo

        def radius(a, b):
            sel = (out[:, 1] >= lo + span * a) & (out[:, 1] <= lo + span * b)
            return float(np.hypot(out[sel, 0], out[sel, 2]).mean())
        low_r, high_r = radius(0.0, 0.25), radius(0.75, 1.0)
        grip_is_low = (low_r < high_r) if grip == "thin" else (low_r > high_r)
        if not grip_is_low:
            out[:, 1] *= -1
            out[:, 0] *= -1
            nn[:, 1] *= -1
            nn[:, 0] *= -1
        out *= (metres / UNIT) / span
        out[:, 1] -= out[:, 1].min() + 0.06 * (metres / UNIT)
        grip_sel = out[:, 1] < 0.12 * (metres / UNIT)
        out[:, 0] -= out[grip_sel, 0].mean()
        out[:, 2] -= out[grip_sel, 2].mean()
    else:
        # lying flat: longest along x, shortest up, resting on y = 0
        out = np.stack([p[:, 0], p[:, 2], p[:, 1]], axis=1)
        nn = np.stack([n[:, 0], n[:, 2], n[:, 1]], axis=1)
        out *= (metres / UNIT) / (out[:, 0].max() - out[:, 0].min())
        out[:, 1] -= out[:, 1].min()
    # the two axis swaps above are mirrors or rotations; keep faces outward
    tris = mesh["tris"]
    a, b, c = out[tris[:, 0]], out[tris[:, 1]], out[tris[:, 2]]
    centre = out.mean(axis=0)
    volume = np.einsum("ij,ij->i", a - centre, np.cross(b - centre, c - centre)).sum()
    if volume < 0:
        tris = tris[:, [0, 2, 1]]
    mesh["verts"], mesh["normals"], mesh["tris"] = out, nn, tris


def static_x(name: str, mesh: dict, reverse: bool) -> str:
    v, n, t = mesh["verts"], mesh["normals"], mesh["tris"]
    if reverse:
        t = t[:, [0, 2, 1]]
    uv = np.stack([mesh["uvs"][:, 0], 1.0 - mesh["uvs"][:, 1]], axis=1)
    f = lambda x: f"{x:.6f}"  # noqa: E731
    faces = ",\n".join(f"  3;{a},{b},{c};" for a, b, c in t) + ";"
    return "\n".join([
        "xof 0303txt 0032", "",
        f"Frame {name} {{", " FrameTransformMatrix {",
        "  1.000000,0.000000,0.000000,0.000000,0.000000,1.000000,0.000000,0.000000,"
        "0.000000,0.000000,1.000000,0.000000,0.000000,0.000000,0.000000,1.000000;;", " }", "",
        f" Mesh {name} {{", f"  {len(v)};",
        ",\n".join("  " + ";".join(f(c) for c in p) + ";" for p in v) + ";",
        f"  {len(t)};", faces, "",
        "  MeshNormals {", f"   {len(v)};",
        ",\n".join("   " + ";".join(f(c) for c in p) + ";" for p in n) + ";",
        f"   {len(t)};", faces, "  }", "",
        "  MeshTextureCoords {", f"   {len(v)};",
        ",\n".join("   " + ";".join(f(c) for c in p) + ";" for p in uv) + ";", "  }",
        " }", "}", ""])


def vanilla_winding_positive() -> bool:
    """Do the vanilla weapon meshes store outward faces with positive signed
    volume? Ours are written the same way round."""
    sys.path.insert(0, str(ROOT / "tools"))
    import xfile
    m = xfile.read(GAME / "media" / "models_X" / "weapons" / "2handed" / "Baseballbat.x")
    v, t = m.verts, m.faces
    c = v.mean(axis=0)
    return float(np.einsum("ij,ij->i", v[t[:, 0]] - c, np.cross(v[t[:, 1]] - c, v[t[:, 2]] - c)).sum()) > 0


# ------------------------------------------------------------------- icons

def icon_from_plate(plate: Path, out: Path) -> None:
    im = Image.open(plate).convert("RGB")
    a = np.asarray(im).astype(int)
    key = (a[:, :, 0] > 150) & (a[:, :, 2] > 90) & (a[:, :, 1] < 90) & (a[:, :, 0] - a[:, :, 1] > 90)
    alpha = Image.fromarray((~key * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(3))
    rgba = im.convert("RGBA")
    rgba.putalpha(alpha)
    box = alpha.getbbox()
    rgba = rgba.crop(box)
    side = max(rgba.size)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(rgba, ((side - rgba.width) // 2, (side - rgba.height) // 2))
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.resize((32, 32), Image.LANCZOS).save(out)


# ---------------------------------------------------------------- wearables

def find_texture(folder: str, pattern: str) -> Path:
    base = GAME / "media" / "textures" / "Clothes" / folder
    hits = sorted(p for p in base.glob("*.png") if re.search(pattern, p.name, re.I))
    if not hits:
        raise SystemExit(f"no vanilla texture matching {pattern} in {base}")
    return hits[0]


def shade_of(src: Path) -> tuple[Image.Image, np.ndarray]:
    im = Image.open(src).convert("RGBA")
    grey = np.asarray(im.convert("L")).astype(float) / 255
    spread = grey[np.asarray(im)[:, :, 3] > 0]
    lo, hi = np.percentile(spread, 2), np.percentile(spread, 98)
    return im, np.clip((grey - lo) / max(hi - lo, 1e-3), 0, 1)


def fur_skin(src: Path, out: Path) -> None:
    im, shade = shade_of(src)
    h, w = shade.shape
    rng = np.random.default_rng(7)
    strands = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(strands)
    for _ in range(w * h // 14):
        x, y = rng.integers(0, w), rng.integers(0, h)
        ln = rng.integers(4, 11)
        d.line([(x, y), (x + rng.integers(-2, 3), y + ln)], fill=int(rng.integers(60, 255)), width=1)
    s = np.asarray(strands.filter(ImageFilter.GaussianBlur(0.6))).astype(float) / 255
    base = np.array([15, 14, 14]) + np.outer(shade.ravel(), [28, 26, 25]).reshape(h, w, 3)
    rgb = base + s[:, :, None] * np.array([40, 37, 35])
    _save(im, rgb, out)


def scale_skin(src: Path, out: Path) -> None:
    im, shade = shade_of(src)
    h, w = shade.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cell = max(6, w // 40)
    row = yy // cell
    cx = (xx + (row % 2) * cell // 2) % cell - cell / 2
    cy = yy % cell - cell / 2
    edge = np.clip(np.maximum(np.abs(cx), np.abs(cy)) / (cell / 2), 0, 1) ** 3
    ridge = np.clip(1 - np.abs(cy + cell * 0.15) / (cell * 0.35), 0, 1)
    rng = np.random.default_rng(11)
    mottle = np.asarray(Image.fromarray((rng.random((h // 8 + 1, w // 8 + 1)) * 255).astype(np.uint8))
                        .resize((w, h), Image.BICUBIC)).astype(float) / 255
    base = np.array([58, 62, 34]) + mottle[:, :, None] * np.array([34, 30, 14])
    rgb = base * (0.55 + 0.45 * shade[:, :, None]) * (1 - 0.55 * edge[:, :, None]) + ridge[:, :, None] * 26
    _save(im, rgb, out)


def hide_skin(src: Path, out: Path) -> None:
    im, shade = shade_of(src)
    h, w = shade.shape
    rng = np.random.default_rng(3)
    blotch = np.asarray(Image.fromarray((rng.random((h // 16 + 1, w // 16 + 1)) * 255).astype(np.uint8))
                        .resize((w, h), Image.BICUBIC)).astype(float) / 255
    base = np.array([168, 142, 134]) + blotch[:, :, None] * np.array([34, 26, 22])
    rgb = base * (0.5 + 0.5 * shade[:, :, None])
    scars = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(scars)
    for _ in range(26):
        x, y = rng.integers(0, w), rng.integers(0, h)
        dx, dy = rng.integers(-w // 9, w // 9), rng.integers(-h // 9, h // 9)
        d.line([(x, y), (x + dx, y + dy)], fill=255, width=2)
        steps = max(abs(dx), abs(dy)) // 6 + 1
        for k in range(steps):                       # stitches across the scar
            px, py = x + dx * k / steps, y + dy * k / steps
            d.line([(px - 3, py + 3), (px + 3, py - 3)], fill=180, width=1)
    s = np.asarray(scars.filter(ImageFilter.GaussianBlur(0.5))).astype(float) / 255
    rgb = rgb * (1 - 0.5 * s[:, :, None]) + s[:, :, None] * np.array([70, 28, 30])
    _save(im, rgb, out)


def _save(src: Image.Image, rgb: np.ndarray, out: Path) -> None:
    arr = np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), np.asarray(src)[:, :, 3]])
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, "RGBA").save(out)


# vanilla clothingItem to copy -> (our name, texture folder, vanilla texture pattern, painter)
WEARABLES = {
    "PonchoYellow":        ("SGF_HowlerCloak", "Poncho", r"poncho_(yellow|green)", fur_skin),
    "Vest_BulletCivilian": ("SGF_GowrowVest", "BulletVest", r"(vest_bulletcivilian|huntingvest)", scale_skin),
    "Bag_ALICEpack":       ("SGF_KeptPack", "Bag", r"alicepack_green", hide_skin),
}


def clothing_xml(vanilla: str, ours: str, folder: str, guid: str) -> str:
    src = (GAME / "media" / "clothing" / "clothingItems" / f"{vanilla}.xml").read_text(encoding="utf-8")
    src = re.sub(r"<m_GUID>[^<]*</m_GUID>", f"<m_GUID>{guid}</m_GUID>", src)
    src = re.sub(r"(?s)<textureChoices>.*</textureChoices>",
                 f"<textureChoices>clothes\\\\{folder.lower()}\\\\{ours.lower()}</textureChoices>", src)
    return src


def add_guid(path_in_media: str, guid: str) -> None:
    table = MEDIA / "fileGuidTable.xml"
    text = table.read_text(encoding="utf-8")
    if path_in_media in text:
        return
    nl = "\r\n" if "\r\n" in text else "\n"
    entry = f"\t<files>{nl}\t\t<path>media/{path_in_media}</path>{nl}\t\t<guid>{guid}</guid>{nl}\t</files>{nl}"
    i = text.rindex("</fileGuidTable>")
    table.write_text(text[:i] + entry + text[i:], encoding="utf-8", newline="")


# ------------------------------------------------------------------ scripts

def vanilla_item(name: str) -> dict:
    """Fields of a vanilla item script, in order."""
    for path in (GAME / "media" / "scripts").rglob("*.txt"):
        text = path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?m)^[ \t]*item[ \t]+" + re.escape(name) + r"[ \t]*\r?\n[ \t]*\{(.*?)^[ \t]*\}", text, re.S)
        if m:
            out = {}
            for line in m.group(1).splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip().rstrip(",")
            return out
    raise SystemExit(f"vanilla item {name} not found")


def vanilla_model(name: str) -> str:
    for path in (GAME / "media" / "scripts").rglob("*.txt"):
        text = path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"(?m)^[ \t]*model[ \t]+" + re.escape(name) + r"[ \t]*\r?\n", text)
        if m:
            start = text.index("{", m.end())
            depth, i = 0, start
            while True:
                depth += text[i] == "{"
                depth -= text[i] == "}"
                if depth == 0:
                    return text[start + 1:i]
                i += 1
    raise SystemExit(f"vanilla model {name} not found")


def all_vanilla_items() -> set:
    names = set()
    for path in (GAME / "media" / "scripts").rglob("*.txt"):
        names.update(re.findall(r"(?m)^[ \t]*item[ \t]+(\w+)[ \t]*$", path.read_text(encoding="utf-8", errors="replace")))
    return names


def item_block(name: str, fields: dict) -> str:
    return f"    item {name}\n    {{\n" + "".join(f"        {k} = {v},\n" for k, v in fields.items()) + "    }\n"


def plain(icon: str, model: str | None, weight: float, category: str = "Material", **extra) -> dict:
    f = {"DisplayCategory": category, "ItemType": "base:normal", "Weight": weight, "Icon": icon}
    if model:
        f["WorldStaticModel"] = model
    f.update(extra)
    return f


def recipe(name: str, action: str, time: int, category: str, skill: str | None, xp: str | None,
           inputs: list, outputs: list) -> str:
    lines = [f"    craftRecipe {name}", "    {", f"        timedAction = {action},", f"        time = {time},",
             "        AllowBatchCraft = false,", "        Tags = AnySurfaceCraft,", f"        category = {category},"]
    if skill:
        lines.append(f"        SkillRequired = {skill},")
    if xp:
        lines.append(f"        xpAward = {xp},")
    lines += ["        inputs", "        {"] + [f"            {i}," for i in inputs] + ["        }",
              "        outputs", "        {"] + [f"            {o}," for o in outputs] + ["        }", "    }", ""]
    return "\n".join(lines)


def build_scripts() -> tuple[str, dict, dict, dict]:
    items, names, tips, recipes = {}, {}, {}, {}

    def add(name, fields, label, tip=None):
        items[name] = fields
        names[f"Base.{name}"] = label
        if tip:
            fields["Tooltip"] = f"Tooltip_{name}"
            tips[f"Tooltip_{name}"] = tip

    # ---- weapons
    bat = vanilla_item("BaseballBat")
    for k in ("OnBreak", "Researchablerecipes", "IconsForTexture", "WeaponSpritesByIndex"):
        bat.pop(k, None)
    club = dict(bat)
    club.update({"DisplayCategory": "Weapon", "Weight": 3.4, "Icon": "SGF_Club", "WeaponSprite": "SGF_Club",
                 "MinDamage": 1.3, "MaxDamage": 2.1, "CriticalChance": 25.0, "CritDmgMultiplier": 2.5,
                 "KnockdownMod": 3.5, "PushBackMod": 0.9, "BaseSpeed": 0.82, "Swingtime": 4.0,
                 "MinimumSwingtime": 4.0, "MaxRange": 1.38, "WeaponLength": 0.55, "ConditionMax": 22,
                 "ConditionLowerChanceOneIn": 30, "DoorDamage": 14, "TreeDamage": 2,
                 "Tags": "base:isfirefuel;base:repairwithglue;base:repairwithtape"})
    add("SGF_Club", club, "Blue Man's Club",
        "A limb off some old tree, cut to fit a hand twice the size of yours. Slow to swing. Nothing stays standing.")
    chain = dict(bat)
    chain.update({"DisplayCategory": "Weapon", "Weight": 2.8, "Icon": "SGF_Shackle", "WeaponSprite": "SGF_Shackle",
                  "TwoHandWeapon": "false", "MinDamage": 0.7, "MaxDamage": 1.5, "CriticalChance": 30.0,
                  "KnockdownMod": 1.6, "PushBackMod": 0.5, "BaseSpeed": 0.9, "Swingtime": 3.6,
                  "MinimumSwingtime": 3.6, "MaxRange": 1.5, "WeaponLength": 0.6, "ConditionMax": 30,
                  "ConditionLowerChanceOneIn": 40, "Tags": "base:hasmetal"})
    add("SGF_Shackle", chain, "Kept's Shackle",
        "A leg iron and six links of chain, snapped at the seventh. Long reach, slow to bring round.")
    knife = vanilla_item("HuntingKnife")
    for k in ("OnBreak", "Researchablerecipes", "IconsForTexture", "WeaponSpritesByIndex", "MetalValue", "Sharpness"):
        knife.pop(k, None)
    knife.update({"Weight": 0.5, "Icon": "SGF_ClawKnife", "WeaponSprite": "SGF_ClawKnife", "MinDamage": 0.5,
                  "MaxDamage": 1.0, "CriticalChance": 70.0, "CritDmgMultiplier": 4.0, "ConditionMax": 8,
                  "ConditionLowerChanceOneIn": 12, "WeaponLength": 0.2,
                  "Tags": "base:cutplant;base:sharpknife;base:butcheranimal;base:killanimal"})
    add("SGF_ClawKnife", knife, "Gowrow Claw Knife",
        "A Gowrow claw lashed to a handle. It finds the gap more often than steel does, and it does not last.")

    # ---- hides: raw, then tanned (counts as vanilla tanned leather)
    for key, label, model, tag, weight, raw_tip in (
        ("KeptHide", "Kept Hide", "SGF_KeptHide", "base:leathercrudetannedmedium", 6.0,
         "Thick as a saddle and scarred all over. Tan it before it turns."),
        ("GowrowHide", "Gowrow Scaled Hide", "SGF_GowrowHide", "base:leatherfurtannedmedium", 4.5,
         "Scutes like roof tiles. Tan it before it turns."),
        ("HowlerPelt", "Howler Pelt", "SGF_HowlerPelt", "base:leatherfurtannedmedium", 5.0,
         "Black fur a hand deep. Tan it before it turns."),
        ("SnawfusHide", "Snawfus Hide", "SGF_SnawfusHide", "base:leatherfurtannedmedium", 2.5,
         "White, and it stays white. Tan it before it turns."),
    ):
        add(f"SGF_{key}_Raw", plain(model, model, weight), f"Raw {label}", raw_tip)
        add(f"SGF_{key}", plain(model, model, weight * 0.8, Tags=tag), f"Tanned {label}",
            "Works anywhere tanned leather does.")
        recipes[f"SGF_Tan{key}"] = (f"Tan {label}", recipe(
            f"SGF_Tan{key}", "Making", 400, "Farming", None, "Tailoring:6",
            [f"item 1 [Base.SGF_{key}_Raw]", "item 1 tags[base:braintan]"],
            [f"item 1 Base.SGF_{key}", "item 1 Base.Bowl"]))

    # ---- parts and trophies
    add("SGF_GowrowClaws", plain("SGF_GowrowClaws", "SGF_GowrowClaws", 0.3), "Gowrow Claws and Teeth",
        "Three claws and two teeth on a thong. One of the claws would take a handle.")
    add("SGF_GowrowJaw", plain("SGF_GowrowJaw", "SGF_GowrowJaw", 2.0, "Junk"), "Gowrow Jaw",
        "Proof, if anyone were left to ask for it.")
    add("SGF_HowlerHorns", plain("SGF_HowlerHorns", "SGF_HowlerHorns", 1.6, "Junk"), "Howler Horns",
        "Still on the piece of skull they grew from.")
    add("SGF_SnawfusAntlers", plain("SGF_SnawfusAntlers", "SGF_SnawfusAntlers", 1.4, "Junk"), "Snawfus Antlers",
        "Dogwood, not bone. The blossoms have not wilted.")
    for key, label in (("GowrowJaw", "Gowrow Jaw"), ("HowlerHorns", "Howler Horns"), ("SnawfusAntlers", "Snawfus Antlers")):
        add(f"SGF_Mount_{key}", plain(f"SGF_{key}", f"SGF_{key}", 2.6, "Furniture"), f"Mounted {label}",
            "Fixed to a board. Set it down where it can be seen.")
        recipes[f"SGF_Mount{key}"] = (f"Mount {label}", recipe(
            f"SGF_Mount{key}", "Making", 250, "Carpentry", "Carving:2", "Carving:10",
            [f"item 1 [Base.SGF_{key}]", "item 1 [Base.Plank]", "item 2 [Base.Nails]",
             "item 1 tags[base:clubhammer;base:hammer] mode:keep flags[MayDegradeLight]"],
            [f"item 1 Base.SGF_Mount_{key}"]))

    # ---- consumables, lore, containers
    add("SGF_DogwoodBlossoms", plain("MashedHerbs", None, 0.1, "FirstAid"), "Snawfus Dogwood Blossoms",
        "From the antlers. Crush them into a poultice.")
    add("SGF_Poultice", plain("MashedHerbs", "Poultice", 0.2, "FirstAid"), "Dogwood Poultice",
        "Right-click to apply. Eases pain and closes wounds faster. It does nothing for a bite that has turned.")
    recipes["SGF_MakePoultice"] = ("Make Dogwood Poultice", recipe(
        "SGF_MakePoultice", "MixingBowl", 120, "Medical", None, "Doctor:10",
        ["item 1 [Base.SGF_DogwoodBlossoms]", "item 1 [Base.RippedSheets]",
         "item 1 [Base.MortarPestle] mode:keep"],
        ["item 2 Base.SGF_Poultice"]))
    add("SGF_HoardPouch", plain("SGF_HoardPouch", "SGF_HoardPouch", 0.4, "Junk"), "Ratman's Hoard Pouch",
        "Something rattles in it. Right-click to open.")
    add("SGF_Wristband", plain("Bracelet_LeftFriendshipTINT" if False else "SGF_Wristband", None, 0.01, "Junk"),
        "Subject Wristband", "SUBJECT 7 - DO NOT FEED - DO NOT SPEAK TO. The clasp was cut from the inside.")
    # Inspectable print media like a vanilla flier: base:literature and no
    # "uninteresting" tag, so ISInventoryPaneContextMenu offers Inspect.
    # LegendLoot.lua stamps modData.printMedia (id sgf_labreport); the page
    # itself is Print_Media_SgfLabReport_* from make_springfield_papers.py.
    add("SGF_LabReport", {"DisplayCategory": "Literature", "Weight": 0.05, "ItemType": "base:literature",
                          "Icon": "Paperwork1", "ReadType": "newspaper", "StaticModel": "Paperwork1",
                          "WorldStaticModel": "Paperwork1", "Tags": "base:fastread"},
        "Lab Report Page",
        "Subject 7, Level 3, June 1993: \"...responds only when unobserved. Movement between frames, never "
        "within one. Recommend the observation window be bricked up. Recommend we stop.\"")
    kit = vanilla_item("FirstAidKit")
    kit.pop("Researchablerecipes", None)
    kit.update({"Icon": "SGF_SurgicalKit", "WorldStaticModel": "SGF_SurgicalKit", "Weight": 0.8})
    add("SGF_SurgicalKit", kit, "Graft's Surgical Roll",
        "Canvas, one strap, and more blades than a surgeon needs.")

    # ---- crafted from the claws
    recipes["SGF_MakeClawKnife"] = ("Make Gowrow Claw Knife", recipe(
        "SGF_MakeClawKnife", "CraftWeapon1H", 200, "Weaponry", "Carving:3", "Carving:15",
        ["item 1 [Base.SGF_GowrowClaws]", "item 1 [Base.WoodenStick2;Base.TreeBranch2]", "item 1 [Base.Twine]",
         "item 1 tags[base:sharpknife] mode:keep flags[MayDegradeLight]"],
        ["item 1 Base.SGF_ClawKnife"]))

    # ---- wearables (sidegrades: each has a cost)
    cloak = vanilla_item("PonchoYellow")
    for k in ("ClothingExtraSubmenu", "ClothingItemExtra", "ClothingItemExtraOption", "ColorBlue", "ColorGreen",
              "ColorRed", "IconsForTexture"):
        cloak.pop(k, None)
    cloak.update({"Icon": "SGF_HowlerPelt", "ClothingItem": "SGF_HowlerCloak", "Insulation": 1.0,
                  "WindResistance": 0.95, "WaterResistance": 0.6, "ScratchDefense": 25, "BiteDefense": 10,
                  "RunSpeedModifier": 0.86, "Weight": 4.0, "DiscomfortModifier": 0.15})
    add("SGF_HowlerCloak", cloak, "Howler Fur Cloak",
        "The warmest thing in Greene County, and the heaviest. You will cook in it by June.")
    vest = vanilla_item("Vest_BulletCivilian")
    for k in ("Researchablerecipes", "Tags", "IconsForTexture"):
        vest.pop(k, None)
    vest.update({"Icon": "SGF_GowrowHide", "ClothingItem": "SGF_GowrowVest", "BiteDefense": 55,
                 "ScratchDefense": 80, "BulletDefense": 0, "Weight": 4.5, "DiscomfortModifier": 0.3,
                 "Insulation": 0.4, "WindResistance": 0.3})
    add("SGF_GowrowVest", vest, "Gowrow Scale Vest",
        "Teeth skid off it. Bullets do not. Stiff, heavy, and it never stops creaking.")
    pack = vanilla_item("Bag_ALICEpack")
    for k in ("Researchablerecipes", "IconsForTexture", "AttachmentsProvided"):
        pack.pop(k, None)
    pack.update({"Icon": "SGF_KeptHide", "ClothingItem": "SGF_KeptPack", "Capacity": 30, "WeightReduction": 80,
                 "Weight": 3.6, "RunSpeedModifier": 0.9})
    add("SGF_KeptPack", pack, "Kept-Hide Pack",
        "Holds more than an army pack and carries worse. The hide does not stretch; your shoulders do.")
    for name, label, hide, skill in (("SGF_HowlerCloak", "Sew Howler Fur Cloak", "SGF_HowlerPelt", 6),
                                     ("SGF_GowrowVest", "Sew Gowrow Scale Vest", "SGF_GowrowHide", 6),
                                     ("SGF_KeptPack", "Sew Kept-Hide Pack", "SGF_KeptHide", 5)):
        recipes[f"SGF_Sew{name[4:]}"] = (label, recipe(
            f"SGF_Sew{name[4:]}", "SewingCloth", 600, "Tailoring", f"Tailoring:{skill}", "Tailoring:40",
            ["item 1 tags[base:sewingneedle;base:awl] mode:keep flags[MayDegradeLight]",
             f"item 2 [Base.{hide}]", "item 3 tags[base:thread;base:twine]", "item 2 [Base.LeatherStrips]"],
            [f"item 1 Base.{name}"]))

    # ---- model scripts
    models = []
    for item, (model, kind, _m, _g) in MESHES.items():
        if kind == "weapon":
            like = "BaseballBat" if item != "claw_knife" else "HuntingKnife"
            body = vanilla_model(like)
            body = re.sub(r"(?m)^[ \t]*mesh[ \t]*=.*\r?\n", "", body)
            body = re.sub(r"(?m)^[ \t]*texture[ \t]*=.*\r?\n", "", body)
            models.append(f"    model {model}\n    {{\n        mesh = Legends/Loot/{model},\n"
                          f"        texture = legends/loot/{item},\n{body.rstrip()}\n    }}\n")
        else:
            models.append(f"    model {model}\n    {{\n        mesh = Legends/Loot/{model},\n"
                          f"        texture = legends/loot/{item},\n    }}\n")
    text = ("/* Local Legends loot. Written by tools/make_legend_loot.py; edit that, not this. */\n"
            "module Base\n{\n" + "\n".join(models) + "\n"
            + "\n".join(item_block(n, f) for n, f in items.items()) + "\n"
            + "\n".join(r for _label, r in recipes.values()) + "}\n")
    return text, names, tips, {k: v[0] for k, v in recipes.items()}


def check_references(text: str) -> list:
    known = all_vanilla_items()
    ours = set(re.findall(r"(?m)^    item (\w+)$", text))
    missing = []
    # a recipe naming a timed action the game does not define stops the
    # whole world from loading
    actions = set()
    for path in (GAME / "media" / "scripts").rglob("*.txt"):
        actions.update(re.findall(r"(?m)^[ \t]*timedAction[ \t]+(\w+)[ \t]*$",
                                  path.read_text(encoding="utf-8", errors="replace")))
    for ref in set(re.findall(r"timedAction = (\w+)", text)):
        if ref not in actions:
            missing.append(f"timedAction {ref}")
    for ref in set(re.findall(r"Base\.(\w+)", text)):
        if ref not in known and ref not in ours:
            missing.append(ref)
    return sorted(missing)


def merge_json(path: Path, add: dict) -> None:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data = {k: v for k, v in data.items() if "SGF_" not in k}
    data.update(add)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text, names, tips, recipe_names = build_scripts()
    missing = check_references(text)
    if missing:
        print("unknown item names:", ", ".join(missing))
        return 1
    absent = [i for i in MESHES if not (LOOT / i / f"{i}.glb").exists()]
    if absent:
        print("meshes not generated yet:", ", ".join(absent))
        return 1
    print(f"{len(names)} items, {len(recipe_names)} recipes, {len(MESHES)} meshes, {len(WEARABLES)} wearables")
    if args.check:
        return 0
    reverse = not vanilla_winding_positive()
    for item, (model, kind, metres, grip) in MESHES.items():
        mesh = load_mesh(item)
        orient(mesh, kind, metres, grip)
        out = MEDIA / "models_X" / "Legends" / "Loot" / f"{model}.x"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(static_x(model, mesh, reverse), encoding="latin-1", newline="\n")
        tex = MEDIA / "textures" / "legends" / "loot" / f"{item}.png"
        tex.parent.mkdir(parents=True, exist_ok=True)
        Image.open(CACHE / f"{item}.png").convert("RGB").save(tex)
        icon_from_plate(LOOT / item / f"{item}.png", MEDIA / "textures" / f"Item_{model}.png")
        size = (mesh["verts"].max(axis=0) - mesh["verts"].min(axis=0)).round(2)
        print(f"  {model:20s} {kind:6s} {len(mesh['tris']):5d} tris, {size[0]} x {size[1]} x {size[2]}")
    # the wristband has no mesh of its own: a plain band icon
    band = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(band)
    d.ellipse([5, 9, 27, 24], outline=(214, 220, 210, 255), width=4)
    d.rectangle([11, 6, 21, 12], fill=(232, 236, 226, 255), outline=(90, 96, 90, 255))
    band.save(MEDIA / "textures" / "Item_SGF_Wristband.png")
    for vanilla, (ours, folder, pattern, paint) in WEARABLES.items():
        guid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"springfieldmo/{ours}"))
        xml = MEDIA / "clothing" / "clothingItems" / f"{ours}.xml"
        xml.write_text(clothing_xml(vanilla, ours, folder, guid), encoding="utf-8", newline="\n")
        add_guid(f"clothing/clothingItems/{ours}.xml", guid)
        paint(find_texture(folder, pattern), MEDIA / "textures" / "Clothes" / folder / f"{ours}.png")
        print(f"  {ours:20s} wearable on the vanilla {vanilla} mesh")
    (MEDIA / "scripts").mkdir(parents=True, exist_ok=True)
    (MEDIA / "scripts" / "sgf_legend_loot.txt").write_text(text, encoding="utf-8", newline="\n")
    tr = MEDIA / "lua" / "shared" / "Translate" / "EN"
    merge_json(tr / "ItemName.json", names)
    merge_json(tr / "Tooltip.json", tips)
    merge_json(tr / "Recipes.json", recipe_names)
    merge_json(tr / "ContextMenu.json", {
        "ContextMenu_SGF_OpenPouch": "Open Pouch",
        "ContextMenu_SGF_ApplyPoultice": "Apply Poultice",
        "ContextMenu_SGF_PoulticeApplied": "Poultice applied",
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
