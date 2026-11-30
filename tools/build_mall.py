"""Build Batterfield Mall into the Springfield lots as a vanilla-style indoor mall.

Every store carries a made-up pun name (Infamous-Barr, J.C. Penury,
Dullard's, Monotony Ward, Sneers, Here's and the in-line shops in
TENANTS); the real stores they stand in for are not named anywhere in game.

    py -3 -I tools/build_mall.py --plan            draw the pictures, no writing
    py -3 -I tools/build_mall.py --write           write to output/restamp/lots (a copy)
    py -3 -I tools/build_mall.py --write --live    write into the Workshop map (only after the user's OK)
    py -3 -I tools/build_mall.py --write --base DIR   start the copy from the lots in DIR (the pre-mall backup)

The layout is in docs/BATTLEFIELD_MALL.md. Everything is vanilla:

* Footprint: the OSM outline of the mall (way 268205433) redrawn as a union
  of rectangles (OUTLINE_RECTS), the way a vanilla mapper would draw an angled
  wing: long straight walls with a few big steps, not a 1-2 tile staircase.
* Rooms carry vanilla room names (bookstore + bookstorage, departmentstore,
  foodcourt, pizzakitchen, theatre, hall ...), so vanilla loot spawns.
* Corridors are `hall`, floored with location_shop_mall_01_22 (edge band _23),
  16 tiles wide (Louisville: 14), with vanilla kiosks (hotdogstand,
  glassesstore) and the Louisville corridor furniture: planters, benches,
  vending machines (location_shop_mall_01_24+ and friends).
* Storefronts are the Louisville ones: the store's interior wall set, the
  location_shop_mall_01_4/_5 trim on the corridor face, a walls_commercial_01
  _16/_17 + location_shop_mall_01_7 pilaster at each shop edge, a 6-tile open
  front and a location_shop_mall_signs_01/_02 sign over it on z1.
* Storeys are double height like the vanilla mall: a floor on z0, its walls
  repeated on z1, the next floor on z2, the flat roof roofs_04_54 two levels
  above the top floor. Infamous-Barr, J.C. Penury and Dullard's have a second
  floor on z2, reached by the Louisville escalator assembly copied tile for
  tile (fixtures_escalators_01: z0 flight, z1 landing, z1 flight, z2 top),
  set in a railed void (location_shop_mall_01_24 W / _25 N railings).
  Vanilla also puts a floorless `empty` room over every z1; that is left out
  because the repair tools (fix_room_floors) count floorless room squares.
* Outer walls walls_commercial_01 (48 W, 49 N, 50 NW, 51 post); entrances are
  the vanilla glass double doors (fixtures_doors_02_40/44 W, _41/_45 N in
  fixtures_doors_frames_01_24-27); back rooms walls_interior_house_02_58/59
  door walls with fixtures_doors_01_52/53.
* Furniture and shelving are copied whole from vanilla rooms of the same name
  (output/restamp/mall_templates.json.gz), never cut at a template edge,
  kept off doorways, storefronts and escalators.

Rooms are split at cell edges and into rectangles of at most 64 tiles a side,
one building per cell, through restamp_lots' Region and Edits. Writing to the
copy starts again from the live map for any cell whose copy still holds
exactly what this tool wrote last time (output/restamp/mall_written.json);
a copy cell someone else has changed since stops the run.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import random
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import osm_areas  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
COPY = rl.COPY
BACKUP = OUT / "lot_backups" / "mall"
TEMPLATES = OUT / "restamp" / "mall_templates.json.gz"
VBITS = OUT / "restamp" / "mall_vanilla_bits.json.gz"
OUTLINE = OUT / "restamp" / "mall_outline.json"
WRITTEN = OUT / "restamp" / "mall_written.json"
# Lat/lon footprints of the KnoxMap project (SpringfieldMetro on the metro map); the
# outline goes through the city projection, which is the same on both maps.
BUILDINGS = p.lots_target.knox_project() / f"{p.lots_target.knox_project().name}_buildings.geojson"
CX, CY = 211, 205                    # the 3x3 cells 210..212 x 204..206 hold the footprint
NONE = 0xFFFFFFFF
SEED = 1970                          # the year the mall opened

EXT = ("walls_commercial_01", 48)    # W, N, NW corner, post = base + 0..3
BACKSET = ("walls_interior_house_02", 48)
SHOPSETS = [("walls_interior_house_03", 32), ("walls_interior_house_01", 48), ("walls_interior_house_04", 20),
            ("walls_interior_house_01", 16), ("walls_interior_house_03", 4), ("walls_interior_house_02", 0),
            ("walls_interior_house_04", 16), ("walls_interior_house_01", 32)]
DOOR_W = ["walls_interior_house_02_58", "fixtures_doors_01_52"]
DOOR_N = ["walls_interior_house_02_59", "fixtures_doors_01_53"]
GLASS_W = (["fixtures_doors_frames_01_25", "fixtures_doors_02_40"], ["fixtures_doors_frames_01_24", "fixtures_doors_02_44"])
GLASS_N = (["fixtures_doors_frames_01_26", "fixtures_doors_02_41"], ["fixtures_doors_frames_01_27", "fixtures_doors_02_45"])
TRIM = {"W": "location_shop_mall_01_4", "N": "location_shop_mall_01_5"}
PILASTER = {"W": ["walls_commercial_01_16", "location_shop_mall_01_7"],
            "N": ["walls_commercial_01_17", "location_shop_mall_01_7"]}
RAIL = {"W": "location_shop_mall_01_24", "N": "location_shop_mall_01_25"}
MALL_FLOOR, MALL_EDGE = "location_shop_mall_01_22", "location_shop_mall_01_23"
FLOORISH = ("blends_", "floors_interior", "floors_exterior", "location_shop_mall_01_20", "location_shop_mall_01_21",
            MALL_FLOOR, MALL_EDGE)
ROOF = "roofs_04_54"
LIGHT = {"N": "lighting_indoor_01_0", "W": "lighting_indoor_01_1"}

# Mall signs: sheet and W base. A sign is four tiles: W faces base..base+3
# (laid with y going up the index downwards), N faces base+4..base+7 (x up).
# Read off the stores they hang over in the two vanilla malls (cells 52_4 and
# 54_22); a side the tile definitions lack is not used.
SIGNS = {"chinese": (1, 8), "taco": (1, 16), "clothesA": (1, 24), "fishchips": (1, 48), "gift": (1, 56),
         "candy": (1, 64), "shoe": (1, 72), "sewing": (1, 80), "clothesB": (1, 88), "jewelry": (1, 96),
         "pharmacy": (1, 104), "toy": (1, 112), "book": (1, 120), "clothesC": (1, 128),
         "optometrist": (2, 8), "sport": (2, 16), "aesthetic": (2, 32), "furniture": (2, 40)}

# In-line tenants, 1993 shop types under made-up pun names, in the house
# style of tools/make_springfield_signs.py (Giggle Oz, Dreary, Here's): a
# sound-alike of a period mall chain or a plain pun, never a real name.
# The shops take the 28 slots in turn, so slot k always gives the same shop
# type, vanilla room name, stockroom and sign (and so the same loot); each
# time round the slots a shop gets the slot's next name, so no name repeats.
# (room, storage room, sign, three names)
TENANT_SLOTS = [
    ("bookstore", "bookstorage", "book", ["Woulden Books", "B. Doltin' Books", "Readers Digressed"]),
    ("clothesstore", "clothesstorage", "clothesA", ["Berth's", "The Gape", "Victoria's Regret"]),
    ("jewelrystore", "jewelrystorage", "jewelry", ["Okay Jewelers", "Glare's", "Bling Theory"]),
    ("giftstore", "giftstorestorage", "gift", ["Hallmock Cards", "Hickory Harms", "Gift of Grab"]),
    ("shoestore", "shoestorage", "shoe", ["Skinny Shoes", "Pointless ShoeSource", "Hush Pupils Shoes"]),
    ("toystore", "toystorestorage", "toy", ["Toys Were Us", "Kay-Flea Toys", "Toyed Away"]),
    ("musicstore", "musicstorage", None, ["Sam Goofy", "Wrecked Town Records", "Tape Worm Records"]),
    ("clothesstore", "clothesstorage", "clothesB", ["The Limpet", "Wilting Leather", "Depress"]),
    ("optometrist", "optometriststorage", "optometrist", ["Peril Vision", "Sunglass Hutch", "Optical Delusion"]),
    ("electronicsstore", "electronicsstorage", None, ["Radio Shock", "Cabbage's Software", "Circuit Bored"]),
    ("candystore", "candystorage", "candy", ["Fanny Charmer Candies", "Sweet Tooth Decay", "Lolly Gagging"]),
    ("sportstore", "sportstorage", "sport", ["Chumps Sports", "Champion Chumps Athletics", "Bat Out of Heck Sports"]),
    ("clothesstore", "clothesstorage", "clothesC", ["Chest King", "Lame Bryant", "Eddie Sour"]),
    ("aesthetic", "aestheticstorage", "aesthetic", ["Merle No-Man", "Bath & Bawdy Works", "Pout & About Cosmetics"]),
    ("movierental", "storage", None, ["Flopbuster Video", "Sunburnt Video", "Rewind & Grind Video"]),
    ("sewingstore", "sewingstorage", "sewing", ["Jo-Yawn Fabrics", "Sew Fourth Fabrics", "Notions of Grandeur"]),
    ("clothesstore", "clothesstorage", "clothesA", ["Gown & Country", "Merry-Go-Rot", "Scrunchie Business"]),
    ("cdstore", "storage", None, ["Musicbland", "Came-a-Lot Music", "Disc Jockeying"]),
    ("tobaccostore", "tobaccostorage", None, ["Cinder Box", "Smoke Signals Tobacco", "Puff Love"]),
    ("petstore", "storage", None, ["Petulant Pets", "Pettiland", "Fur Real Pets"]),
    ("camerastore", "storage", None, ["Blitz Camera", "Photomutt", "Snap Judgment Cameras"]),
    ("housewarestore", "storage", None, ["Kitsch Collection", "Lecturers Housewares", "Pots & Panic"]),
    ("comicstore", "storage", None, ["Comic Grief", "Panel Discussion Comics", "Spandex Appeal Comics"]),
    ("shoestore", "shoestorage", "shoe", ["Foot Lacker", "Floorshame Shoes", "Sole Searching"]),
    ("jewelrystore", "jewelrystorage", "jewelry", ["Wails Jewelers", "Overthoughts", "Carat & Stick"]),
    ("bakery", "storage", "candy", ["Grate American Cookie", "Crumb & Get It Bakery", "Knead to Know Bakery"]),
    ("giftstore", "giftstorestorage", "gift", ["Things Dismembered", "Crookstone", "Knick-Knack Paddy-Whack"]),
    ("clothesstore", "clothesstorage", "clothesB", ["Contempt Casuals", "The Clothes Call", "Hot Topical"]),
]
TENANTS = [(names[k], room, store, sign) for k in range(3) for room, store, sign, names in TENANT_SLOTS]
WIDTHS = [15, 12, 18, 10, 16, 14, 12, 20]
FLOOR_DEFAULT = "floors_interior_tilesandwood_01_9"
BACK_FLOOR = "floors_interior_tilesandwood_01_23"
NOT_FURNITURE = ("floors_interior", "floors_exterior", "walls_", "fixtures_doors", "fixtures_windows",
                 "fixtures_railings", "location_shop_mall", "roofs_", "overlay_grime", "trash_walls",
                 "blends_", "street_", "lighting_indoor", "fixtures_stairs", "industry_railroad",
                 "floors_burnt", "carpentry_02")


# Pun-name signs (tools/make_mall_signs.py draws them). The vanilla generic
# mall signs (location_shop_mall_signs_*) are no longer put up: every front
# carries its own name instead.
VANILLA_SIGNS = False
MALLSIGN_SHEET = "mallsigns_sgf_01"
MALLSIGN_SHEETS = ("mallsigns_sgf_01", "mallsigns_sgf_02")


def mallsign_name(index: int) -> str:
    """Sign sprite number -> tile name; matches make_mall_signs.sprite_name."""
    return f"{MALLSIGN_SHEETS[index // 512]}_{index % 512}"
SIGNS_JSON = OUT / "restamp" / "mall_signs.json"
# (board, ink): period mall colours.
SIGN_PALETTES = [
    ((128, 24, 30), (250, 240, 222)), ((22, 44, 92), (246, 206, 92)), ((28, 74, 48), (240, 230, 198)),
    ((20, 20, 22), (236, 190, 64)), ((14, 96, 104), (248, 248, 240)), ((92, 56, 34), (244, 226, 190)),
    ((112, 36, 78), (250, 214, 230)), ((214, 104, 28), (44, 28, 18)), ((236, 226, 204), (128, 24, 30)),
    ((54, 54, 120), (250, 250, 250)), ((40, 112, 160), (255, 236, 120)), ((196, 160, 52), (36, 28, 20)),
]

# The footprint, world tiles inclusive: the OSM outline as rectangles. Big
# steps where the outline runs at an angle (the 1982 west wing, Dullard's
# octagon, the Sneers end); overhang into the car park is at most half a step.
OUTLINE_RECTS = [
    # east block (1970): Infamous-Barr, the concourse block with its loading notches, Monotony Ward
    (54229, 52447, 54320, 52506), (54221, 52507, 54295, 52516), (54221, 52517, 54327, 52533),
    (54221, 52534, 54313, 52549), (54221, 52550, 54327, 52729), (54221, 52730, 54300, 52737),
    (54221, 52738, 54323, 52782), (54213, 52783, 54281, 52791), (54213, 52590, 54220, 52782),
    (54204, 52792, 54332, 52872),
    # junction, J.C. Penury, the shops east of the food court
    (54100, 52557, 54212, 52589), (53972, 52590, 54212, 52605), (54143, 52606, 54212, 52698),
    (54042, 52606, 54142, 52631), (54042, 52632, 54089, 52650),
    # food court
    (53972, 52606, 54071, 52668),
    # Dullard's, chamfered in two steps like the octagon
    (54000, 52528, 54098, 52589), (54008, 52512, 54090, 52527), (54020, 52498, 54080, 52511),
    (53972, 52568, 53999, 52589),
    # west wing section B: concourse, north shops, cinema and Here's stepping down the angled south wall
    (53882, 52596, 53971, 52613), (53914, 52580, 53951, 52595), (53952, 52568, 53971, 52595),
    (53956, 52614, 53971, 52668), (53940, 52614, 53955, 52677), (53924, 52614, 53939, 52685),
    (53908, 52614, 53923, 52694), (53892, 52614, 53907, 52702), (53876, 52614, 53891, 52710),
    # section C: West Entrance court, Southwest Entrance shops, Sneers
    (53836, 52605, 53881, 52621), (53860, 52622, 53875, 52718), (53844, 52622, 53859, 52726),
    (53812, 52600, 53843, 52629), (53802, 52630, 53843, 52680), (53788, 52681, 53843, 52718),
    (53800, 52719, 53843, 52734),
]

# Vanilla pieces copied tile for tile (Louisville mall, world tiles of the
# B42 map). Escalator: two up lanes running north; origin = its top-left on
# the upper floor's edge row. Rel rows 3-6 are the z1 landing (and the closed
# box under it on z0), rows 7-11 the z0 flight, rows 1-3 the z1 flight.
ESC_ORIGIN = (13540, 1321)
KIOSKS = {"hotdogstand": (13604, 1288), "glassesstore": (13604, 1302)}   # 6x6, room = inner 4x4


# ---------------------------------------------------------------- outline

def outline() -> list[tuple[float, float]]:
    if OUTLINE.exists():
        return [tuple(q) for q in json.loads(OUTLINE.read_text())]
    _, _, P, (sx, sy), _ = osm_areas.maps()[0]
    data = json.loads(BUILDINGS.read_text(encoding="utf-8"))
    for f in data["features"]:
        if f["properties"].get("name") == "Battlefield Mall":     # the OSM name, a lookup key only
            ring = f["geometry"]["coordinates"][0]
            pts = []
            for lon, lat in ring:
                x, y = P.px(lat, lon)
                pts.append((x + sx, y + sy))
            OUTLINE.parent.mkdir(parents=True, exist_ok=True)
            OUTLINE.write_text(json.dumps(pts))
            return pts
    raise SystemExit("Battlefield Mall not found in the KnoxMap buildings")


def footprint_mask(poly=None) -> set:
    return {(X, Y) for x0, y0, x1, y1 in OUTLINE_RECTS for X in range(x0, x1 + 1) for Y in range(y0, y1 + 1)}


def polygon_squares(poly) -> set:
    xs = [q[0] for q in poly]
    ys = [q[1] for q in poly]
    return {(X, Y) for X in range(int(min(xs)) - 1, int(max(xs)) + 2)
            for Y in range(int(min(ys)) - 1, int(max(ys)) + 2)
            if osm_areas.point_in((X + 0.5, Y + 0.5), poly)}


# ---------------------------------------------------------------- vanilla templates

def vanilla_room_names() -> set:
    names = set()
    for hp in p.VANILLA.glob("*.lotheader"):
        names.update(r["name"] for r in p.read_header(hp)["rooms"])
    return names


FALLBACK = {"tacokitchen": ["mexicankitchen"]}


def tpl_for(tpl: dict, name: str) -> list:
    """Templates for a room name, plus kin for a name vanilla furnished too
    rarely; a stockroom vanilla never furnished takes plain storage shelving."""
    ts = list(tpl.get(name) or [])
    for alt in FALLBACK.get(name, []):
        ts += tpl.get(alt) or []
    return ts or (tpl.get("storage") if name.endswith("storage") or name == "electricroom" else None) or []


def vanilla_world(cells) -> tuple[dict, dict]:
    """Tiles {(X, Y, z): [names]} and room names {(X, Y, z): name} of vanilla
    cells, in world tiles. Rooms come from the header rects (cell-local, they
    may run past 256): the per-square room ids of vanilla B42 packs do not
    line up with them."""
    T, R = {}, {}
    for cx, cy in cells:
        h = p.read_header(p.VANILLA / f"{cx}_{cy}.lotheader")
        sq = p.read_pack(p.VANILLA / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
        sq.pop("__version__", None)
        for (x, y, z), v in sq.items():
            if v:
                T[(cx * 256 + x, cy * 256 + y, z)] = [h["names"][i] for i in v[1:] if i < len(h["names"])]
        for r in h["rooms"]:
            for a, b, w, hh in r["rects"]:
                for dx in range(w):
                    for dy in range(hh):
                        R[(cx * 256 + a + dx, cy * 256 + b + dy, r["z"])] = r["name"]
    return T, R


def vanilla_bits() -> dict:
    """The escalator assembly, the two corridor kiosks and the corridor
    furniture clusters of the vanilla malls, cut once and cached."""
    if VBITS.exists():
        return json.loads(gzip.decompress(VBITS.read_bytes()))
    flags = p.load_flags()
    T, R = vanilla_world([(52, 4), (52, 5), (53, 4), (53, 5), (54, 21), (54, 22), (55, 22)])
    ex, ey = ESC_ORIGIN
    trims = tuple(f"location_shop_mall_01_{i}" for i in (4, 5, 7))
    esc = {}
    for dx in range(0, 6):
        for dy in range(0, 13):
            for z in (0, 1, 2):
                ts = [t for t in T.get((ex + dx, ey + dy, z), []) if not t.startswith("overlay_grime")]
                if z == 0:
                    if dy < 3:
                        continue
                    ts = [t for t in ts if not t.startswith(FLOORISH) and t not in trims]
                    if dx == 5:
                        ts = [t for t in ts if t.startswith("walls_")]
                elif z == 1:
                    if not 1 <= dy <= 7:
                        continue
                elif z == 2:
                    if dy > 1 or dx == 5:
                        continue
                    ts = [t for t in ts if not t.startswith(FLOORISH) and t not in (RAIL["N"], RAIL["W"])]
                if ts:
                    esc[f"{dx},{dy},{z}"] = ts
    kiosks = {}
    for name, (kx, ky) in KIOSKS.items():
        k = {}
        for dx in range(6):
            for dy in range(6):
                for z in (0, 1):
                    ts = [t for t in T.get((kx + dx, ky + dy, z), []) if not t.startswith("overlay_grime")]
                    if z == 0:
                        ts = [t for t in ts if not t.startswith(FLOORISH)]
                    if ts:
                        k[f"{dx},{dy},{z}"] = ts
        kiosks[name] = k
    # corridor furniture: small clusters standing free in a vanilla mall hall
    families = ("location_shop_mall_01_", "furniture_seating_indoor", "vegetation_indoor", "trashcontainers",
                "appliances_com", "furniture_tables")
    hall = {(X, Y) for (X, Y, z), n in R.items() if z == 0 and n == "hall"}
    deco = {}
    for s in hall:
        ts = T.get((s[0], s[1], 0), [])
        if any("escalator" in t or "railings" in t or t.startswith(("walls_", "fixtures_doors", "roofs_")) for t in ts):
            continue
        keep = [t for t in ts if keep_tile(t, flags) and t.startswith(families)]
        if keep:
            deco[s] = keep
    clusters, seen = [], set()
    for comp in rl.components(set(deco)):
        xs = [x for x, _ in comp]
        ys = [y for _, y in comp]
        w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        ring = {(x + dx, y + dy) for x, y in comp for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - comp
        if w > 6 or h > 6 or not ring <= hall or (w == 1 and h == 1):
            continue
        g = {f"{x - min(xs)},{y - min(ys)}": deco[(x, y)] for x, y in comp}
        key = json.dumps(g, sort_keys=True)
        if key not in seen:
            seen.add(key)
            clusters.append({"w": w, "h": h, "grid": g})
    out = {"escalator": esc, "kiosks": kiosks, "decor": clusters}
    VBITS.parent.mkdir(parents=True, exist_ok=True)
    VBITS.write_bytes(gzip.compress(json.dumps(out).encode()))
    return out


def keep_tile(t: str, flags) -> bool:
    if t.startswith("floors_rugs"):
        return True
    if t.startswith("location_shop_mall_01_"):      # 0-19 walls and trim, 20-23 floor, 24+ tables, benches, planters
        return int(t.rsplit("_", 1)[1]) >= 24 and flags.get(t, "") == ""
    if t.startswith(NOT_FURNITURE):
        return False
    return flags.get(t, "") == ""


def templates(want: set) -> dict:
    """Furnished vanilla rooms by name: {"w","h","floor","grid":{"dx,dy":[tiles]}}.
    Vanilla B42 room rects are cell-local (they may run past 256 into the
    next cell); only rooms wholly inside their own cell and exactly
    rectangular are taken."""
    cache = {}
    if TEMPLATES.exists():
        cache = json.loads(gzip.decompress(TEMPLATES.read_bytes()))
        if want <= set(cache["_asked"]):
            return cache
    flags = p.load_flags()
    found = defaultdict(list)
    for hp in sorted(p.VANILLA.glob("*.lotheader")):
        h = p.read_header(hp)
        cand = []
        for i, r in enumerate(h["rooms"]):
            if r["name"] not in want or r["z"] != 0 or len(found[r["name"]]) >= 10:
                continue
            cs = set()
            for a, b, w, hh in r["rects"]:
                cs |= {(a + dx, b + dy) for dx in range(w) for dy in range(hh)}
            if not cs:
                continue
            x0, y0 = min(q[0] for q in cs), min(q[1] for q in cs)
            x1, y1 = max(q[0] for q in cs), max(q[1] for q in cs)
            w, hh = x1 - x0 + 1, y1 - y0 + 1
            if x0 < 0 or y0 < 0 or x1 > 255 or y1 > 255 or len(cs) < 0.6 * w * hh or not (3 <= w <= 70 and 3 <= hh <= 70):
                continue
            cand.append((i, r["name"], x0, y0, w, hh, cs))
        if not cand:
            continue
        sq = p.read_pack(p.VANILLA / f"world_{hp.stem}.lotpack", h["lo"], h["hi"])
        names = h["names"]
        for i, name, x0, y0, w, hh, cs in cand:
            if len(found[name]) >= 10:
                continue
            grid, floors, n = {}, Counter(), 0
            for dx in range(w):
                for dy in range(hh):
                    if (x0 + dx, y0 + dy) not in cs:
                        continue
                    v = sq.get((x0 + dx, y0 + dy, 0))
                    ts = [names[k] for k in v[1:] if k < len(names)] if v else []
                    for t in ts:
                        if t.startswith("floors_interior") or t in (MALL_FLOOR, MALL_EDGE):
                            floors[t] += 1
                    keep = [t for t in ts if keep_tile(t, flags)]
                    if keep:
                        grid[f"{dx},{dy}"] = keep
                        n += 1
            if n < max(2, w * hh // 30) or not floors:
                continue
            found[name].append({"w": w, "h": hh, "floor": floors.most_common(1)[0][0], "grid": grid,
                                "cells": [[x - x0, y - y0] for x, y in sorted(cs)], "src": f"{hp.stem}:{i}"})
        if all(len(found[n]) >= 10 for n in want):
            break
    out = {k: v for k, v in cache.items() if not k.startswith("_")}
    out.update(found)
    out["_asked"] = sorted(want | set(cache.get("_asked", [])))
    TEMPLATES.parent.mkdir(parents=True, exist_ok=True)
    TEMPLATES.write_bytes(gzip.compress(json.dumps(out).encode()))
    return out


# ---------------------------------------------------------------- layout

class Mall:
    """Room maps per level: levels[0] the mall floor, levels[1] escalator
    landings, levels[2] the anchors' upper floors (and the escalator voids)."""

    def __init__(self, mask: set):
        self.mask = mask
        self.levels = {0: {}, 1: {}, 2: {}}
        self.z = 0
        self.room_of = self.levels[0]
        self.rooms: list = []
        self.doors: list = []          # (rid_a, rid_b, count)
        self.entrances: list = []      # (rid, side, pairs, label)
        self.stamps: list = []         # (kind, X, Y, name)
        self.keep_clear = {0: set(), 2: set()}
        self.no_rail: set = set()      # edge keys left open (escalator exits)
        self.corridors: list = []      # (x0, y0, x1, y1, axis) for corridor furniture
        self.tenant_i = 0
        self.set_i = 0
        self.rng = random.Random(SEED)

    def at_level(self, z: int) -> None:
        self.z = z
        self.room_of = self.levels[z]

    def room(self, name, kind, label="", group=None, front_open=0, sign=None, wallset=None):
        if wallset is None:
            wallset = SHOPSETS[self.set_i % len(SHOPSETS)] if kind in ("shop", "anchor", "kitchen", "lobby") else BACKSET
            self.set_i += 1
        self.rooms.append({"name": name, "kind": kind, "label": label or name, "group": group, "z": self.z,
                           "front_open": front_open, "sign": sign, "set": wallset, "front": None})
        return len(self.rooms) - 1

    def paint(self, x0, y0, x1, y1, rid, within=None) -> int:
        n = 0
        mask = self.mask if within is None else within
        for X in range(min(x0, x1), max(x0, x1) + 1):
            for Y in range(min(y0, y1), max(y0, y1) + 1):
                if (X, Y) in mask:
                    self.room_of[(X, Y)] = rid
                    n += 1
        return n

    # A band is a strip beside a corridor, given in world tiles with the side
    # that faces the corridor. u runs along the corridor, v away from it.
    @staticmethod
    def frame(x0, y0, x1, y1, front):
        if front in ("N", "S"):
            L, D = x1 - x0 + 1, y1 - y0 + 1
            if front == "N":
                f = lambda u, v: (x0 + u, y0 + v)
            else:
                f = lambda u, v: (x0 + u, y1 - v)
        else:
            L, D = y1 - y0 + 1, x1 - x0 + 1
            if front == "W":
                f = lambda u, v: (x0 + v, y0 + u)
            else:
                f = lambda u, v: (x1 - v, y0 + u)
        return L, D, f

    def paint_uv(self, f, u0, u1, v0, v1, rid, within=None) -> int:
        n = 0
        mask = self.mask if within is None else within
        for u in range(u0, u1):
            for v in range(v0, v1):
                s = f(u, v)
                if s in mask:
                    self.room_of[s] = rid
                    n += 1
        return n

    def next_tenant(self):
        t = TENANTS[self.tenant_i % len(TENANTS)]
        self.tenant_i += 1
        return t

    def shops(self, x0, y0, x1, y1, front, tenants=None, sales=28, storage=8, skip=()):
        """Shops along a band: sales room at the front, its stockroom behind,
        a back storeroom if the band is deeper still. skip: u ranges left
        empty (for entrance corridors painted separately)."""
        L, D, f = self.frame(x0, y0, x1, y1, front)
        cuts, u, wi = [], 0, self.rng.randrange(len(WIDTHS))
        while u < L:
            blocked = next((b for b in skip if b[0] <= u < b[1]), None)
            if blocked:
                u = blocked[1]
                continue
            w = WIDTHS[wi % len(WIDTHS)]
            wi += 1
            end = min(u + w, L)
            nxt = next((b[0] for b in skip if u < b[0] < end + 8), None)
            if nxt is not None and nxt - end < 8:
                end = nxt
            if L - end < 8 and not any(end <= b[0] < L for b in skip):
                end = L
            cuts.append((u, end))
            u = end
        made = []
        for u0, u1 in cuts:
            label, name, store, sign = tenants.pop(0) if tenants else self.next_tenant()
            ds = min(sales, D - storage) if D >= 20 else D
            sid = self.room(name, "shop", label, front_open=6 if u1 - u0 >= 9 else 4, sign=sign)
            self.rooms[sid]["front"] = front
            self.paint_uv(f, u0, u1, 0, ds, sid)
            made.append(sid)
            if D > ds:
                st_end = D if D - (ds + storage) < 6 else ds + storage
                tid = self.room(store, "storage", label + " stockroom")
                self.paint_uv(f, u0, u1, ds, st_end, tid)
                self.doors.append((sid, tid, 1))
                if st_end < D:
                    bid = self.room("storage", "back", label + " back room")
                    self.paint_uv(f, u0, u1, st_end, D, bid)
                    self.doors.append((tid, bid, 1))
        return made

    def anchor(self, x0, y0, x1, y1, front, label, front_depts, mid_depts, back=10, front_depth=20,
               upper=None, escalator=None):
        """A department store: open sales floor in vanilla departments, a
        walled back strip (stockroom, offices, restrooms). upper: departments
        of a second floor on z2 over the same footprint. escalator: (X, Y) of
        the escalator's top-left on the upper floor."""
        L, D, f = self.frame(x0, y0, x1, y1, front)
        group = "anchor:" + label
        rids = []
        for strip, depts, v0, v1 in (("front", front_depts, 0, front_depth), ("mid", mid_depts, front_depth, D - back)):
            n = len(depts)
            for k, name in enumerate(depts):
                u0, u1 = k * L // n, (k + 1) * L // n
                rid = self.room(name, "anchor", f"{label}: {name}", group=group,
                                front_open=16 if strip == "front" else 0)
                self.rooms[rid]["front"] = front
                self.paint_uv(f, u0, u1, v0, v1, rid)
                rids.append(rid)
        backs = self.back_strip(f, L, D, back, label, rids)
        if upper:
            ground = {s for s, r in self.room_of.items() if r in set(rids) | set(backs)}
            self.at_level(2)
            up = []
            n = len(upper)
            for k, name in enumerate(upper):
                u0, u1 = k * L // n, (k + 1) * L // n
                rid = self.room(name, "anchor", f"{label} upstairs: {name}", group=group + ":2")
                self.paint_uv(f, u0, u1, 0, D - back, rid, within=ground)
                up.append(rid)
            self.back_strip(f, L, D, back, label + " upstairs", up, within=ground)
            if escalator:
                self.escalator(*escalator, label)
            self.at_level(0)
        return rids

    def back_strip(self, f, L, D, back, label, floor_rids, within=None):
        office_w = min(14, L // 5)
        sto = self.room("departmentstorage", "back", f"{label}: stockroom")
        self.paint_uv(f, 0, L - 2 * office_w, D - back, D, sto, within)
        off = self.room("office", "back", f"{label}: offices")
        self.paint_uv(f, L - 2 * office_w, L - office_w, D - back, D, off, within)
        wc = self.room("bathroom", "back", f"{label}: restrooms")
        self.paint_uv(f, L - office_w, L, D - back, D, wc, within)
        mids = [r for r in floor_rids if not self.rooms[r]["front_open"]] or floor_rids
        for r in mids:
            self.doors.append((sto, r, 1))
        self.doors.append((off, mids[-1], 1))
        self.doors.append((wc, mids[-1], 1))
        return [sto, off, wc]

    def escalator(self, X, Y, label) -> None:
        """The Louisville escalator pair, top-left (X, Y) on the upper floor
        (z2), rising north. A z1 landing room, a railed void over the shaft."""
        z = self.z
        self.at_level(1)
        land = self.room("hall", "landing", f"{label}: escalator landing")
        self.paint(X, Y + 3, X + 4, Y + 6, land)
        self.at_level(2)
        void = self.room("void", "void", f"{label}: escalator well")
        self.paint(X, Y + 1, X + 4, Y + 11, void)
        self.at_level(z)
        self.stamps.append(("escalator", X, Y, label))
        self.no_rail |= {(X + dx, Y + 1, "N") for dx in range(5)}
        self.keep_clear[0] |= {(X + dx, Y + dy) for dx in range(-1, 7) for dy in range(2, 14)}
        self.keep_clear[2] |= {(X + dx, Y + dy) for dx in range(-1, 7) for dy in range(-2, 13)}

    def kiosk(self, X, Y, name, label="") -> None:
        """A vanilla 6x6 corridor kiosk with its 4x4 room, set in a hall."""
        rid = self.room(name, "kiosk", label or name, group="hall", wallset=BACKSET)
        self.paint(X + 1, Y + 1, X + 4, Y + 4, rid)
        self.stamps.append(("kiosk", X, Y, name))
        self.keep_clear[0] |= {(X + dx, Y + dy) for dx in range(-2, 8) for dy in range(-2, 8)}

    def hall(self, x0, y0, x1, y1, label="corridor", kind="hall", furnish_axis=None):
        rid = self.room("hall", kind, label, group="hall", wallset=BACKSET)
        self.paint(x0, y0, x1, y1, rid)
        if furnish_axis:
            self.corridors.append((x0, y0, x1, y1, furnish_axis))
        return rid


def layout(mask: set) -> Mall:
    """Batterfield Mall, about 1993, in live world tiles (inclusive)."""
    M = Mall(mask)
    # ---- East block: the 1970 mall along Glenstone, Infamous-Barr north, Monotony Ward south.
    M.hall(54258, 52507, 54273, 52791, "east concourse", furnish_axis="y")
    M.hall(53972, 52590, 54257, 52605, "west wing concourse / Penury Court", furnish_axis="x")
    svc_e = M.hall(54304, 52507, 54306, 52791, "east service corridor", kind="service")
    east_ent = M.hall(54274, 52644, 54330, 52651, "East Entrance")
    M.entrances.append((east_ent, "E", 2, "East Entrance (Glenstone)"))
    M.anchor(54229, 52447, 54320, 52506, "S", "Infamous-Barr",
             ["jewelrystore", "aesthetic", "shoestore", "aesthetic"],
             ["clothesstore", "departmentstore", "clothesstore", "housewarestore"],
             upper=["clothesstore", "furniturestore", "housewarestore", "clothesstore"],
             escalator=(54272, 52459))
    M.anchor(54204, 52792, 54332, 52872, "N", "Monotony Ward",
             ["electronicsstore", "departmentstore", "shoestore", "sportstore"],
             ["clothesstore", "departmentstore", "toolstore", "housewarestore", "furniturestore"])
    # east side: shops, a service corridor, mall offices and restrooms
    M.shops(54274, 52507, 54303, 52643, "W")
    M.shops(54274, 52652, 54303, 52791, "W")
    backs = ["bathroom", "janitor", "security", "office", "storage", "breakroom", "bathroom", "storage",
             "office", "electricroom", "storage", "janitor", "storage", "storage", "breakroom", "storage",
             "bathroom", "storage", "office", "storage"]
    y, k = 52507, 0
    while y <= 52791:
        if 52644 <= y <= 52651:
            y = 52652
            continue
        y1 = min(y + 13, 52791)
        if y1 >= 52644 > y:
            y1 = 52643
        rid = M.room(backs[k % len(backs)], "back", "mall " + backs[k % len(backs)])
        M.paint(54307, y, 54330, y1, rid)
        M.doors.append((rid, svc_e, 1))
        y, k = y1 + 1, k + 1
    # west side of the east block
    M.shops(54221, 52507, 54257, 52589, "E", sales=27, storage=10)
    M.shops(54217, 52606, 54257, 52790, "E", sales=28, storage=10)
    M.hall(54213, 52606, 54216, 52790, "Penury service corridor", kind="service")
    # ---- Junction: J.C. Penury (two floors, escalators), shops north of the court
    M.shops(54100, 52557, 54212, 52589, "S", sales=24, storage=8)
    M.anchor(54143, 52606, 54212, 52698, "N", "J.C. Penury",
             ["clothesstore", "jewelrystore", "shoestore"],
             ["clothesstore", "departmentstore", "housewarestore"],
             upper=["clothesstore", "aesthetic", "housewarestore", "furniturestore"],
             escalator=(54175, 52638))
    # ---- West wing (1982): Dullard's north, food court south, cinema, Sneers at the end
    M.anchor(54000, 52498, 54098, 52589, "S", "Dullard's",
             ["aesthetic", "jewelrystore", "shoestore", "clothesstore"],
             ["clothesstore", "clothesstore", "departmentstore", "housewarestore"],
             upper=["clothesstore", "clothesstore", "housewarestore", "furniturestore"],
             escalator=(54047, 52538))
    M.hall(53972, 52568, 53981, 52589, "North Entrance")
    M.entrances.append((M.room_of.get((53977, 52585)), "N", 2, "North Entrance"))
    M.shops(53982, 52568, 53999, 52589, "S", sales=14, storage=8)
    # food court: seating open to the concourse, kitchens on its west and south sides
    court = M.room("foodcourt", "court", "food court", group="hall", wallset=BACKSET)
    M.paint(53990, 52606, 54041, 52651, court)
    # Three kitchens down the west side and four along the south, every one
    # with a counter on the seating; the corner behind them is their storeroom.
    kitchens = [("Pander Express", "chinesekitchen", "chinese"), ("Taco Belch", "tacokitchen", "taco"),
                ("Long Jawn Silver's", "fishchipskitchen", "fishchips")]
    west = []
    for i, (lab, name, sign) in enumerate(kitchens):
        y0 = 52606 + i * 15
        rid = M.room(name, "kitchen", lab, front_open=10, sign=sign)
        M.rooms[rid]["front"] = "E"
        M.paint(53972, y0, 53989, 52651 if i == 2 else y0 + 14, rid)
        west.append(rid)
    south = []
    for i, (lab, name) in enumerate([("Sorrow's Pizza", "pizzakitchen"), ("Spiffo's", "spiffoskitchen"),
                                     ("Jay's Chicken", "jayschicken_kitchen"), ("Basking Robbins", "icecreamkitchen")]):
        x0 = 53990 + i * 13
        rid = M.room(name, "kitchen", lab, front_open=9)
        M.rooms[rid]["front"] = "N"
        M.paint(x0, 52652, 54041 if i == 3 else x0 + 12, 52668, rid)
        south.append(rid)
    fc_store = M.room("storage", "back", "food court storeroom")
    M.paint(53972, 52652, 53989, 52668, fc_store)
    M.doors += [(fc_store, west[-1], 1), (fc_store, south[0], 1)]
    # south of the concourse, east of the food court, with the South Entrance
    s_ent = M.hall(54052, 52606, 54059, 52670, "South Entrance")
    M.entrances.append((s_ent, "S", 2, "South Entrance"))
    M.shops(54042, 52606, 54142, 52668, "N", sales=26, storage=8, skip=[(10, 18)])
    # section B: shops north, the six-screen cinema south
    M.hall(53882, 52598, 53971, 52613, "west wing concourse", furnish_axis="x")
    M.shops(53882, 52568, 53971, 52597, "S", sales=12, storage=4)
    lobby = M.room("lobby", "lobby", "Batterfield Six Cinema lobby", group="cinema", front_open=12)
    M.rooms[lobby]["front"] = "N"
    M.paint(53908, 52614, 53971, 52625, lobby)
    conc = M.room("theatrekitchen", "anchor", "Batterfield Six concessions", group="cinema")
    M.paint(53908, 52614, 53927, 52621, conc)
    tst = M.room("theatrestorage", "back", "Batterfield Six storeroom")
    M.paint(53964, 52614, 53971, 52621, tst)
    M.doors.append((tst, lobby, 1))
    for i, (sx0, sx1) in enumerate([(53908, 53917), (53918, 53928), (53929, 53939), (53940, 53949),
                                    (53950, 53960), (53961, 53971)]):
        rid = M.room("theatre", "back", f"Batterfield Six screen {i + 1}")
        M.paint(sx0, 52626, sx1, 52710, rid)
        M.doors.append((rid, lobby, 1))
    M.anchor(53882, 52614, 53907, 52710, "N", "Here's", ["clothesstore", "giftstore"],
             ["departmentstore", "clothesstore"], back=10, front_depth=24)
    # section C: West Entrance north, Southwest Entrance south, Sneers at the end
    c_c = M.hall(53836, 52605, 53881, 52621, "West Entrance court")
    M.entrances.append((c_c, "N", 2, "West Entrance"))
    sw = M.hall(53862, 52622, 53869, 52745, "Southwest Entrance")
    M.entrances.append((sw, "S", 2, "Southwest Entrance (Battlefield Rd side)"))
    M.shops(53844, 52622, 53861, 52745, "E", sales=12, storage=6)
    M.shops(53870, 52622, 53875, 52745, "W", sales=6, storage=0)
    M.anchor(53780, 52580, 53843, 52752, "E", "Sneers",
             ["electronicsstore", "clothesstore", "sportstore", "shoestore", "toolstore"],
             ["toolstore", "departmentstore", "clothesstore", "gardenstore", "housewarestore"], back=12)
    # anchors' own doors to the car park
    for lab, side in (("Infamous-Barr", "E"), ("Monotony Ward", "E"), ("J.C. Penury", "W"), ("Dullard's", "E"),
                      ("Sneers", "S")):
        rids = [i for i, r in enumerate(M.rooms) if r["group"] == "anchor:" + lab]
        M.entrances.append((rids, side, 2, f"{lab} outside doors"))
    # vanilla kiosks down the concourses
    for X, Y, name, label in ((54263, 52535, "hotdogstand", "Hot Dog on a Schtick"),
                              (54263, 52700, "glassesstore", "Sunglass Hutch kiosk"),
                              (54012, 52595, "glassesstore", "Spec-tacular"),
                              (54176, 52595, "hotdogstand", "Frank Admiration"),
                              (53930, 52603, "hotdogstand", "Weiner Takes All")):
        M.kiosk(X, Y, name, label)
    tidy(M)
    return M


def tidy(M: Mall) -> None:
    """Rooms the outline cut down to slivers go to their neighbours; a room
    the outline cut in two keeps its biggest piece."""
    fixed = ("hall", "service", "court", "void", "landing", "kiosk")

    def give_away(ro, rid, cs):
        for s in cs:
            n = Counter(ro.get((s[0] + dx, s[1] + dy)) for dx, dy in rl.SIDES.values())
            n.pop(rid, None)
            n.pop(None, None)
            for k in list(n):
                if M.rooms[k]["kind"] in ("void", "kiosk"):
                    n.pop(k)
            if n:
                ro[s] = n.most_common(1)[0][0]
            else:
                del ro[s]

    for z, ro in M.levels.items():
        for _ in range(3):
            cells = defaultdict(list)
            for s, r in ro.items():
                cells[r].append(s)
            for rid, cs in cells.items():
                kind = M.rooms[rid]["kind"]
                if kind in fixed:
                    continue
                small = len(cs) < (24 if kind in ("shop", "kitchen") else 12)
                thin = min(len({x for x, _ in cs}), len({y for _, y in cs})) < 3
                if small or thin:
                    give_away(ro, rid, cs)
        cells = defaultdict(set)
        for s, r in ro.items():
            cells[r].add(s)
        for rid, cs in cells.items():
            if M.rooms[rid]["kind"] in fixed:
                continue
            for comp in sorted(rl.components(cs), key=len, reverse=True)[1:]:
                give_away(ro, rid, comp)


# ---------------------------------------------------------------- walls, doors, signs

def open_pair(M: Mall, a, b) -> bool:
    ra, rb = M.rooms[a], M.rooms[b]
    return ra["group"] is not None and ra["group"] == rb["group"]


def edges(M: Mall, ro: dict) -> dict:
    """{(X, Y, side): (west/north room or None, east/south room or None)}; the
    wall tile goes on square (X, Y)."""
    out = {}
    for (X, Y), rid in ro.items():
        for side, (dx, dy) in (("W", (-1, 0)), ("N", (0, -1))):
            o = ro.get((X + dx, Y + dy))
            if o != rid and not (o is not None and open_pair(M, o, rid)):
                out[(X, Y, side)] = (o, rid)
        if (X + 1, Y) not in ro:
            out[(X + 1, Y, "W")] = (rid, None)
        if (X, Y + 1) not in ro:
            out[(X, Y + 1, "N")] = (rid, None)
    return out


def runs_along(keys, side):
    """Split edge keys on one side into straight runs of neighbours."""
    lines = defaultdict(list)
    for k in keys:
        lines[k[1] if side == "N" else k[0]].append(k)
    runs = []
    for ks in lines.values():
        ks.sort(key=lambda k: k[0] if side == "N" else k[1])
        cur = [ks[0]]
        for k in ks[1:]:
            if (k[0] if side == "N" else k[1]) == (cur[-1][0] if side == "N" else cur[-1][1]) + 1:
                cur.append(k)
            else:
                runs.append(cur)
                cur = [k]
        runs.append(cur)
    return runs


def plan_walls(M: Mall, z: int) -> dict:
    """Decide every edge of level z: wall, front (storefront wall), opening,
    pilaster, door, glass, rail. {"edge": {key: info}, "signs": [...], "entrances": [...]}"""
    ro = M.levels[z]
    E = edges(M, ro)
    info = {}
    front_runs = defaultdict(list)
    for key, (a, b) in E.items():
        ka = M.rooms[a]["kind"] if a is not None else None
        kb = M.rooms[b]["kind"] if b is not None else None
        if "void" in (ka, kb):
            if ka == kb or None in (ka, kb) or key in M.no_rail:
                continue
            info[key] = {"t": "rail", "set": BACKSET}
            continue
        if a is None or b is None:
            info[key] = {"t": "ext", "set": EXT}
            continue
        shop = None
        for s, o in ((a, b), (b, a)):
            if M.rooms[s]["front_open"] and M.rooms[o]["kind"] in ("hall", "court"):
                shop = s
        if shop is not None:
            info[key] = {"t": "front", "set": M.rooms[shop]["set"], "shop": shop,
                         "hall_owner": kb in ("hall", "court")}
            front_runs[(shop, key[2])].append(key)
            continue
        if {ka, kb} & {"storage", "back", "service"}:
            ws = BACKSET
        else:
            ws = (M.rooms[b] if kb != "hall" else M.rooms[a])["set"]
        info[key] = {"t": "wall", "set": ws, "pair": frozenset((a, b))}
    signs = []
    fronts = []
    shop_runs = defaultdict(list)
    flags = p.load_flags()
    for (shop, side), keys in front_runs.items():
        runs = runs_along(keys, side)
        for r in runs:
            if info[r[0]]["hall_owner"]:
                info[r[0]]["t"] = "pilaster"
        shop_runs[shop] += runs
    for shop, runs in shop_runs.items():
        wide = M.rooms[shop]["kind"] in ("anchor", "lobby")
        pick = [r for r in runs if len(r) >= 8] if wide else [max(runs, key=len)]
        for run in pick:
            side = run[0][2]
            n = len(run)
            w = min(M.rooms[shop]["front_open"], n - 2)
            if w < 2:
                continue
            s0 = (n - w) // 2
            for k in run[s0:s0 + w]:
                info[k]["t"] = "open"
            fronts.append({"shop": shop, "keys": run[s0:s0 + w], "side": side, "hall_owner": info[run[0]]["hall_owner"]})
            sg = M.rooms[shop]["sign"]
            if VANILLA_SIGNS and sg and info[run[0]]["hall_owner"] and w >= 4:
                sheet, base = SIGNS[sg]
                b = base if side == "W" else base + 4
                names = [f"location_shop_mall_signs_0{sheet}_{b + i}" for i in range(4)]
                if all(flags.get(t) == side for t in names):
                    mid = s0 + (w - 4) // 2
                    for i in range(4):
                        signs.append((run[mid + i], names[i] if side == "N" else names[3 - i]))
    # doors between rooms
    by_pair = defaultdict(list)
    for key, d in info.items():
        if d["t"] == "wall":
            by_pair[d["pair"]].append(key)
    asked = {frozenset((a, b)) for a, b, _ in M.doors}
    extra = []
    for pair in by_pair:
        if len(pair) != 2 or pair in asked:
            continue
        a, b = tuple(pair)
        kinds = {M.rooms[a]["kind"], M.rooms[b]["kind"]}
        if "service" in kinds and kinds & {"storage", "back"}:
            extra.append((a, b, 1))
    for a, b, count in M.doors + extra:
        keys = by_pair.get(frozenset((a, b)), [])
        if not keys:
            continue
        side = Counter(k[2] for k in keys).most_common(1)[0][0]
        run = max(runs_along([k for k in keys if k[2] == side], side), key=len)
        for j in range(count):
            info[run[(j + 1) * len(run) // (count + 1)]]["t"] = "door"
    # entrances: glass double doors on the outer wall (ground floor only)
    ents = []
    for rid, side, pairs, label in (M.entrances if z == 0 else []):
        rids = set(rid) if isinstance(rid, list) else {rid}
        o = "N" if side in ("N", "S") else "W"
        keys = [key for key, (a, b) in E.items() if key[2] == o and info.get(key, {}).get("t") == "ext"
                and ((side in ("N", "W") and a is None and b in rids) or (side in ("S", "E") and b is None and a in rids))]
        if not keys:
            print(f"no outer wall for entrance {label}")
            continue
        far = (lambda r: -(r[0][1] if o == "N" else r[0][0])) if side in ("N", "W") else (lambda r: (r[0][1] if o == "N" else r[0][0]))
        run = max(runs_along(keys, o), key=lambda r: (len(r), far(r)))
        if len(run) < 2:
            print(f"entrance {label}: no straight outer run")
            continue
        n = len(run)
        spots = [max(0, n // 2 - 1)] if pairs == 1 or n < 10 else [n // 3 - 1, 2 * n // 3 - 1]
        for s in spots:
            info[run[s]]["t"] = "glass0"
            info[run[s + 1]]["t"] = "glass1"
        ents.append({"label": label, "at": [list(run[s][:2]) for s in spots], "side": side})
    return {"edge": info, "signs": signs, "entrances": ents, "fronts": fronts}


def sign_palette(label: str):
    """A period colour pair for a sign, fixed by its name."""
    hh = hashlib.md5(label.encode("utf-8")).digest()
    return SIGN_PALETTES[hh[0] % len(SIGN_PALETTES)]


def plan_signs(M: Mall, W0: dict) -> list:
    """One pun-name sign per store over its entrance, facing the camera.

    A front on the camera side of the corridor (store north or west of it,
    the wall on the corridor's own squares) gets a fascia board on that wall,
    like the vanilla mall signs (orient N or W). A front on the far side
    (store south or east, the wall on the store's squares, whose corridor
    face the game never shows) gets a double-faced board hung from the
    ceiling one square out, just in front of the entrance (HS faces south,
    HE faces east). Kiosks get a board over their south counter (HK).
    Each sign is one sprite per tile, left to right as read; the sprites
    are numbered here and drawn by tools/make_mall_signs.py from the same
    list (output/restamp/mall_signs.json), so lots and pack agree."""
    ro = M.levels[0]
    pending = []
    anchors = defaultdict(list)
    for fr in W0["fronts"]:
        r = M.rooms[fr["shop"]]
        g = r["group"] or ""
        if r["kind"] == "anchor" and g.startswith("anchor:"):
            anchors[g[7:]].append(fr)
        elif r["kind"] == "lobby":
            pending.append((fr, "Batterfield Six", "SIX SCREENS", "cinema"))
        else:
            pending.append((fr, r["label"], None, r["kind"]))
    for label, frs in anchors.items():
        def centre(fr):
            return sum((k[0] if fr["side"] == "N" else k[1]) for k in fr["keys"]) / len(fr["keys"])
        mid = sum(centre(fr) for fr in frs) / len(frs)
        best = max(frs, key=lambda fr: (len(fr["keys"]), -abs(centre(fr) - mid)))
        pending.append((best, label, "DEPARTMENT STORE", "anchor"))
    caps = {"anchor": 8, "cinema": 8, "kitchen": 6}
    signs = []
    for fr, label, sub, kind in pending:
        side = fr["side"]
        keys = sorted(fr["keys"], key=lambda k: k[0] if side == "N" else -k[1])
        n = min(len(keys), caps.get(kind, 6))
        keys = keys[(len(keys) - n) // 2:(len(keys) - n) // 2 + n]
        if fr["hall_owner"]:
            orient = side
            squares = [(X, Y) for X, Y, _s in keys]
        else:
            orient = "HS" if side == "N" else "HE"
            squares = [(X, Y - 1) if side == "N" else (X - 1, Y) for X, Y, _s in keys]
        if not all(M.rooms[ro[s]]["kind"] in ("hall", "court", "service") for s in squares if s in ro) or \
                not all(s in ro for s in squares):
            continue
        signs.append({"label": label, "sub": sub, "kind": kind, "orient": orient, "squares": squares})
    for kind, X, Y, name in M.stamps:
        if kind != "kiosk":
            continue
        rid = ro.get((X + 1, Y + 1))
        label = M.rooms[rid]["label"] if rid is not None else name
        signs.append({"label": label, "sub": None, "kind": "kiosk", "orient": "HK",
                      "squares": [(X + dx, Y + 4) for dx in range(1, 5)]})
    order = {"anchor": 0, "cinema": 1, "kitchen": 2, "shop": 3, "kiosk": 4}
    signs.sort(key=lambda s: (order.get(s["kind"], 5), s["squares"][0][1], s["squares"][0][0]))
    i = 0
    for k, s in enumerate(signs):
        s["id"] = k
        s["base"], s["ink"] = sign_palette(s["label"])
        # Past 512 signs run on into the second sheet: one tileset holds at most
        # 512 tiles (tools/make_mall_signs.py, SHEETS).
        s["sprites"] = [mallsign_name(i + j) for j in range(len(s["squares"]))]
        s["squares"] = [list(q) for q in s["squares"]]
        i += len(s["squares"])
    return signs


def wall_tiles(ws, side) -> str:
    name, base = ws
    return f"{name}_{base + (0 if side == 'W' else 1)}"


def wall_layers(W: dict) -> tuple[dict, dict]:
    """Per square, the tiles of the level's walls (lower half) and of the
    level above (upper half: the same walls, openings closed, signs on)."""
    info = W["edge"]
    sq0, sq1 = defaultdict(list), defaultdict(list)
    has0, has1 = defaultdict(set), defaultdict(set)
    for (X, Y, side), d in info.items():
        t, ws = d["t"], d["set"]
        if t == "rail":
            sq0[(X, Y)].append(("x", RAIL[side]))
            continue
        plain = wall_tiles(ws, side)
        sq1[(X, Y)].append((side, plain))
        has1[(X, Y)].add(side)
        if t == "open":
            continue
        has0[(X, Y)].add(side)
        if t in ("wall", "ext"):
            sq0[(X, Y)].append((side, plain))
        elif t == "front":
            sq0[(X, Y)].append((side, plain))
            if d["hall_owner"]:
                sq0[(X, Y)].append(("x", TRIM[side]))
        elif t == "pilaster":
            if d["hall_owner"]:
                sq0[(X, Y)] += [("x", tt) for tt in PILASTER[side]]
            else:
                sq0[(X, Y)].append((side, plain))
        elif t == "door":
            sq0[(X, Y)] += [("x", tt) for tt in (DOOR_W if side == "W" else DOOR_N)]
        elif t in ("glass0", "glass1"):
            sq0[(X, Y)] += [("x", tt) for tt in (GLASS_W if side == "W" else GLASS_N)[0 if t == "glass0" else 1]]
    for (X, Y, side), tt in W["signs"]:
        sq1[(X, Y)].append(("x", tt))

    def corners(sq, has):
        out = {}
        for s, items in sq.items():
            ws = [t for side, t in items if side == "W"]
            ns = [t for side, t in items if side == "N"]
            rest = [t for side, t in items if side == "x"]
            tiles = []
            if len(ws) == 1 and len(ns) == 1 and ws[0].rsplit("_", 1)[0] == ns[0].rsplit("_", 1)[0] \
                    and int(ns[0].rsplit("_", 1)[1]) == int(ws[0].rsplit("_", 1)[1]) + 1:
                name, i = ws[0].rsplit("_", 1)
                tiles.append(f"{name}_{int(i) + 2}")
            else:
                tiles += ws + ns
            out[s] = tiles + rest
        # posts where a wall line ends at a square that has none of its own
        ends = {}
        for (X, Y), sides in has.items():
            if "W" in sides:
                ends.setdefault((X, Y + 1), (X, Y, "W"))
            if "N" in sides:
                ends.setdefault((X + 1, Y), (X, Y, "N"))
        for s, k in ends.items():
            if has.get(s):
                continue
            d = info.get(k)
            ws = d["set"] if d else EXT
            out.setdefault(s, []).append(f"{ws[0]}_{ws[1] + 3}")
        return out

    return corners(sq0, has0), corners(sq1, has1)


def kept_clear(M: Mall, W: dict, z: int) -> set:
    clear = set(M.keep_clear.get(z, set()))
    for (X, Y, side), d in W["edge"].items():
        if d["t"] in ("door", "open", "glass0", "glass1"):
            a = (X - 1, Y) if side == "W" else (X, Y - 1)
            clear |= {a, (X, Y)}
            dx, dy = (1, 0) if side == "W" else (0, 1)
            reach = 3 if d["t"] in ("open", "glass0", "glass1") else 1
            for k in range(1, reach + 1):
                clear |= {(X + dx * k, Y + dy * k), (X - dx * (k + 1), Y - dy * (k + 1))}
    return clear


def render(M: Mall, Ws: dict, tpl: dict, bits: dict, region_tiles) -> dict:
    """{(X, Y, z): [room rid or None, [tiles]]}."""
    res = {}

    def add(key, tiles, rid=None, first=False):
        e = res.setdefault(key, [None, []])
        if rid is not None:
            e[0] = rid
        e[1] = (list(tiles) + e[1]) if first else (e[1] + list(tiles))

    floor_of = {}
    for rid, r in enumerate(M.rooms):
        if r["kind"] in ("hall", "service", "void", "landing", "kiosk"):
            continue
        ts = tpl_for(tpl, r["name"])
        floor_of[rid] = Counter(t["floor"] for t in ts).most_common(1)[0][0] if ts else (
            BACK_FLOOR if r["kind"] in ("storage", "back") else FLOOR_DEFAULT)
    ground, upper = M.levels[0], M.levels[2]
    # roofs two levels above each top floor
    for s in ground:
        if s not in upper:
            add((s[0], s[1], 2), [ROOF])
    for s in upper:
        add((s[0], s[1], 4), [ROOF])
    for z in (0, 2):
        W = Ws[z]
        ro = M.levels[z]
        w0, w1 = wall_layers(W)
        wallside = set(W["edge"])
        for (X, Y), rid in ro.items():
            r = M.rooms[rid]
            if r["kind"] == "void":
                add((X, Y, z), w0.get((X, Y), []))
                continue
            if r["kind"] in ("hall", "service", "kiosk"):
                edge = any((X + dx, Y + dy, sd) in wallside for dx, dy, sd in ((0, 0, "W"), (0, 0, "N"), (1, 0, "W"), (0, 1, "N")))
                fl = MALL_EDGE if edge or r["kind"] == "service" else MALL_FLOOR
            else:
                fl = floor_of[rid]
            add((X, Y, z), [fl] + w0.get((X, Y), []), rid=rid)
        for s, tiles in w0.items():
            if s in ro:
                continue
            if z == 0:
                base = region_tiles(*s)
                add((s[0], s[1], 0), base + [t for t in tiles if t not in base])
            else:
                add((s[0], s[1], z), tiles)
        for s, tiles in w1.items():
            add((s[0], s[1], z + 1), tiles)
    # stamped vanilla pieces, then the z1 landings they floor
    for kind, X, Y, name in M.stamps:
        piece = bits["escalator"] if kind == "escalator" else bits["kiosks"][name]
        for k, tiles in piece.items():
            dx, dy, z = (int(v) for v in k.split(","))
            key = (X + dx, Y + dy, z)
            have = res.get(key)
            if have and (have[0] is not None or any(t.startswith(FLOORISH) for t in have[1])):
                tiles = [t for t in tiles if not t.startswith(FLOORISH)]
            add(key, tiles)
    for (X, Y), rid in M.levels[1].items():
        res.setdefault((X, Y, 1), [None, []])[0] = rid
    stats = {"decor": corridor_furniture(M, Ws[0], bits, res)}
    for z in (0, 2):
        stats[f"furnished_z{z}"] = furnish(M, Ws[z], tpl, res, z)
        stats[f"lights_z{z}"] = lights(M, Ws[z], res, z)
    signs = plan_signs(M, Ws[0])
    for sg in signs:
        for (X, Y), spr in zip(sg["squares"], sg["sprites"]):
            res[(X, Y, 0)][1].append(spr)
    stats["mall_signs"] = len(signs)
    stats["mall_sign_sprites"] = sum(len(sg["sprites"]) for sg in signs)
    Ws["signs_pun"] = signs
    Ws["stats"] = stats
    return res


def corridor_furniture(M: Mall, W: dict, bits: dict, res: dict) -> int:
    """Vanilla planters, benches and vending machines down the middle of the
    concourses, one cluster about every 14 tiles, clear of kiosks, shop
    fronts, entrances and each other."""
    ro = M.levels[0]
    clear = kept_clear(M, W, 0)
    hall = {s for s, r in ro.items() if M.rooms[r]["kind"] == "hall"}
    used = set()
    deck = [d for d in bits["decor"] if any(t.startswith(("location_shop_mall_01_", "furniture_seating", "vegetation",
                                                          "appliances_com")) for v in d["grid"].values() for t in v)]
    rng = random.Random(SEED + 1)
    rng.shuffle(deck)
    n = i = 0
    for x0, y0, x1, y1, axis in M.corridors:
        a0, a1 = (x0, x1) if axis == "x" else (y0, y1)
        mid = (y0 + y1) // 2 if axis == "x" else (x0 + x1) // 2
        pos = a0 + 8
        while pos < a1 - 8:
            for tries in range(len(deck)):
                d = deck[(i + tries) % len(deck)]
                w, h = (d["w"], d["h"])
                X = pos if axis == "x" else mid - w // 2 + (0 if w % 2 else 1)
                Y = mid - h // 2 + (0 if h % 2 else 1) if axis == "x" else pos
                foot = {(X + dx, Y + dy) for dx in range(w) for dy in range(h)}
                ring = {(x + dx, y + dy) for x, y in foot for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)}
                if ring <= hall and not (ring & (clear | used)):
                    for k, tiles in d["grid"].items():
                        dx, dy = (int(v) for v in k.split(","))
                        res[(X + dx, Y + dy, 0)][1] += tiles
                    used |= ring
                    n += 1
                    i += tries + 1
                    break
            pos += 14
    return n


def furnish(M: Mall, W: dict, tpl: dict, res: dict, z: int) -> dict:
    ro = M.levels[z]
    clear = kept_clear(M, W, z)
    cells = defaultdict(set)
    for s, rid in ro.items():
        cells[rid].add(s)
    rng = random.Random(SEED + z)
    placed = Counter()
    for rid, cs in sorted(cells.items()):
        r = M.rooms[rid]
        if r["kind"] in ("hall", "service", "void", "landing", "kiosk") or r["name"] == "lobby":
            continue
        ts = tpl_for(tpl, r["name"])
        if not ts:
            continue
        free = cs - clear
        if r["kind"] == "shop":     # keep the two rows behind the front open
            f = r["front"]
            dx, dy = rl.SIDES[f]
            free -= {s for s in cs if any(ro.get((s[0] + dx * k, s[1] + dy * k)) != rid for k in (1, 2))}
        xs = [x for x, _ in cs]
        ys = [y for _, y in cs]
        bx0, by0, bx1, by1 = min(xs), min(ys), max(xs), max(ys)
        order = [t for t in ts if t["w"] <= bx1 - bx0 + 1 and t["h"] <= by1 - by0 + 1]
        rng.shuffle(order)
        order.sort(key=lambda t: -(t["w"] * t["h"]))
        big = len(cs) > 900
        loose = r["kind"] in ("court", "kitchen")   # one template: drop only what lands on a kept-clear square
        n = 0
        for t in order[:6]:
            tw, th = t["w"], t["h"]
            Y = by0
            while Y + th - 1 <= by1:
                X = bx0
                hit = False
                while X + tw - 1 <= bx1:
                    foot = [(X + a, Y + b) for a, b in t["cells"]]
                    furn = [(X + int(k.split(",")[0]), Y + int(k.split(",")[1])) for k in t["grid"]]
                    if all(q in cs for q in foot) and (loose or all(q in free for q in furn)):
                        for k, tiles in t["grid"].items():
                            a, b = (int(v) for v in k.split(","))
                            if (X + a, Y + b) not in free:
                                continue
                            res[(X + a, Y + b, z)][1] += tiles
                            free.discard((X + a, Y + b))
                        free -= set(foot)
                        n += 1
                        hit = True
                        X += tw + (2 if big else 1)
                        if not big:
                            break
                    else:
                        X += 1
                if hit and not big:
                    break
                Y += th + 1 if hit else 1
            if n and not big:
                break
        placed[r["name"]] += n
    return dict(placed)


def lights(M: Mall, W: dict, res: dict, z: int) -> int:
    ro = M.levels[z]
    own = defaultdict(list)
    for (X, Y, side), d in W["edge"].items():
        if d["t"] in ("wall", "front", "ext") and (X, Y) in ro:
            own[ro[(X, Y)]].append((X, Y, side))
    n = 0
    for rid, ks in own.items():
        ks.sort()
        r = M.rooms[rid]
        many = r["kind"] in ("hall", "service", "court") or len(ks) > 60
        for X, Y, side in (ks[::12] if many else [ks[len(ks) // 2]]):
            res[(X, Y, z)][1].append(LIGHT[side])
            n += 1
    return n


# ---------------------------------------------------------------- lots

def rect_split(cells: set, cap: int = 64) -> list:
    """Cover cells with rectangles (x, y, w, h), sides at most cap."""
    left = set(cells)
    out = []
    for x, y in sorted(cells, key=lambda q: (q[1], q[0])):
        if (x, y) not in left:
            continue
        w = 1
        while w < cap and (x + w, y) in left:
            w += 1
        h = 1
        while h < cap and all((x + i, y + h) in left for i in range(w)):
            h += 1
        for i in range(w):
            for j in range(h):
                left.discard((x + i, y + j))
        out.append((x, y, w, h))
    return out


def apply(M: Mall, Ws: dict, res: dict, R: rl.Region) -> tuple[rl.Edits, Counter]:
    E = rl.Edits(R)
    stats = Counter()
    ox, oy = R.ox, R.oy
    footprint = set(M.levels[0])
    walls_out = {(X, Y) for (X, Y, z) in res if (X, Y) not in footprint}
    near = {(X + dx, Y + dy) for X, Y in footprint for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)}
    repave = set()
    removed = []
    # old buildings standing in the footprint go
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        h = c["h"]
        for bi, ids in enumerate(h["buildings"]):
            sqs = {(ox + bx + x, oy + by + y) for i in ids if i < len(h["rooms"]) for x, y in p.cells_of(h["rooms"][i]["rects"])}
            ground = {(ox + bx + x, oy + by + y) for i in ids if i < len(h["rooms"]) and h["rooms"][i]["z"] == 0
                      for x, y in p.cells_of(h["rooms"][i]["rects"])}
            stub = len(ground) <= 64 and ground & near   # a shed-sized building against the mall wall
            if sqs & (footprint | walls_out) or stub:
                names = Counter(h["rooms"][i]["name"] for i in ids if i < len(h["rooms"]))
                # The build keeps the mall's ground clear (tools/feature_sites.py, knoxbuild
                # keep_clear): a building here is a hole in that, never one to take down here.
                raise SystemExit(f"a building stands on the mall's ground: cell {ck} building {bi} "
                                 f"{dict(names)}; the build did not keep it clear (feature_sites.py)")
    Ws["removed"] = removed
    old_room = set()
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        for r in c["h"]["rooms"]:
            old_room |= {(ox + bx + x, oy + by + y) for x, y in p.cells_of(r["rects"])}
    for X, Y in repave:
        ring = Counter()
        for dx in range(-5, 6):
            for dy in range(-5, 6):
                q = (X + dx, Y + dy)
                if q in footprint or q in repave or q in old_room:
                    continue
                ts = R.tiles(q[0] - ox, q[1] - oy, 0)
                if ts:
                    ring[tuple(ts)] += 1
        if ring:
            E.put(X - ox, Y - oy, 0, NONE, list(ring.most_common(1)[0][0]))
    stats["repaved"] = len(repave)
    lv = R.levels()
    for X, Y in footprint:
        for z in lv:
            if z >= 1:
                E.clear(X - ox, Y - oy, z)
    for X, Y in walls_out:
        for z in lv:
            if z >= 1 and (X, Y, z) not in res:
                E.clear(X - ox, Y - oy, z)
    # rooms, per cell and level, rectangles of at most 64
    per_cell = defaultdict(lambda: defaultdict(set))
    # The escalator well is a room named "empty", as vanilla's (Louisville, 16_37): the
    # floors round it face a room, not the open air (full post run 2026-11-22: six shells).
    for z, ro in M.levels.items():
        for (X, Y), rid in ro.items():
            ck, (x, y) = R.at(X - ox, Y - oy)
            per_cell[ck][rid].add((x, y))
    rid_map = {}
    for ck, rooms in per_cell.items():
        h = R.cells[ck]["h"]
        ids = []
        for rid, cs in sorted(rooms.items()):
            new = len(h["rooms"]) + len(E.new_rooms[ck])
            name = "empty" if M.rooms[rid]["kind"] == "void" else M.rooms[rid]["name"]
            E.new_rooms[ck].append({"name": name, "z": M.rooms[rid]["z"], "rects": rect_split(cs),
                                    "objects": []})
            rid_map[(ck, rid)] = new
            ids.append(new)
        E.new_buildings[ck].append((("mall", ck), ids))
        E.changed.add(ck)
        stats["rooms_added"] += len(ids)
    for (X, Y, z), (rid, tiles) in res.items():
        ck, _ = R.at(X - ox, Y - oy)
        if ck not in R.cells:
            stats["squares_off_region"] += 1
            continue
        room = rid_map[(ck, rid)] if rid is not None else NONE
        seen, uniq = set(), []
        for t in tiles:
            if t not in seen:
                seen.add(t)
                uniq.append(t)
        if not uniq:
            continue
        E.put(X - ox, Y - oy, z, room, uniq)
        stats[f"squares_z{z}"] += 1
    stats.update(E.finish())
    return E, stats


# ---------------------------------------------------------------- picture

def color(name: str):
    if name in ("hall",):
        return (238, 232, 196)
    if name == "foodcourt":
        return (250, 214, 150)
    if name == "void":
        return (40, 40, 60)
    hh = hashlib.md5(name.encode()).digest()
    return (90 + hh[0] % 150, 90 + hh[1] % 150, 90 + hh[2] % 150)


def draw(M: Mall, Ws: dict, R: rl.Region, poly, path: Path, upper_path: Path, px: int = 2) -> None:
    xs = [q[0] for q in poly]
    ys = [q[1] for q in poly]
    X0, Y0, X1, Y1 = int(min(xs)) - 24, int(min(ys)) - 24, int(max(xs)) + 24, int(max(ys)) + 24
    w, h = (X1 - X0) * px, (Y1 - Y0) * px
    room_old = {}
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        for ids in c["h"]["buildings"]:
            for i in ids:
                r = c["h"]["rooms"][i] if i < len(c["h"]["rooms"]) else None
                if r and r["z"] == 0:
                    for x, y in p.cells_of(r["rects"]):
                        room_old[(R.ox + bx + x, R.oy + by + y)] = r["name"]
    base = {}
    for X in range(X0, X1):
        for Y in range(Y0, Y1):
            ts = R.tiles(X - R.ox, Y - R.oy, 0)
            c = color(room_old[(X, Y)]) if (X, Y) in room_old else (rl.ground_color(ts) if ts else None)
            if c is not None:
                base[(X, Y)] = c

    def panel(z, faded):
        img = Image.new("RGB", (w, h), "white")
        d = ImageDraw.Draw(img)
        ro = M.levels[z] if z is not None else {}
        for (X, Y), c in base.items():
            if z is not None and faded:
                c = tuple(int(v * 0.45 + 140) for v in c)
            rid = ro.get((X, Y))
            if rid is not None:
                c = color(M.rooms[rid]["name"] if M.rooms[rid]["kind"] != "void" else "void")
            d.rectangle([(X - X0) * px, (Y - Y0) * px, (X - X0) * px + px - 1, (Y - Y0) * px + px - 1], fill=c)
        if z is not None:
            for (X, Y, side), e in Ws[z]["edge"].items():
                col = {"open": None, "door": (40, 90, 230), "glass0": (230, 30, 30), "glass1": (230, 30, 30),
                       "rail": (120, 120, 255)}.get(e["t"], (20, 20, 20))
                if col is None:
                    continue
                x, y = (X - X0) * px, (Y - Y0) * px
                d.line([x, y, x, y + px] if side == "W" else [x, y, x + px, y], fill=col, width=1 if col == (20, 20, 20) else 2)
            for kind, X, Y, name in M.stamps:
                if kind == "kiosk" and z == 0:
                    d.rectangle([(X - X0) * px, (Y - Y0) * px, (X + 6 - X0) * px, (Y + 6 - Y0) * px], outline=(160, 40, 160))
                if kind == "escalator":
                    d.rectangle([(X - X0) * px, (Y - Y0) * px, (X + 5 - X0) * px, (Y + 12 - Y0) * px], outline=(0, 160, 160), width=2)
        return img

    before = panel(None, False)
    db = ImageDraw.Draw(before)
    pts = [((x - X0) * px, (y - Y0) * px) for x, y in poly]
    db.line(pts + [pts[0]], fill=(230, 30, 30), width=1)
    after = panel(0, False)
    labels = defaultdict(list)
    for (X, Y), rid in M.levels[0].items():
        g = M.rooms[rid]["group"]
        if g and g.startswith("anchor:"):
            labels[g[7:]].append((X, Y))
    sheet = Image.new("RGB", (w, 2 * h + 60), "white")
    sheet.paste(before, (0, 24))
    sheet.paste(after, (0, h + 56))
    d = ImageDraw.Draw(sheet)
    d.text((6, 6), f"BEFORE: live map, world x {X0}-{X1}, y {Y0}-{Y1}; red = OSM outline of Batterfield Mall", fill=(0, 0, 0))
    d.text((6, h + 38), "AFTER, ground floor: rooms by vanilla name (beige = hall, orange = foodcourt); black = walls, "
                        "blue = doors, red = glass entrance doors, purple box = kiosk, teal box = escalators", fill=(0, 0, 0))
    for lab, cs in labels.items():
        cx = sum(x for x, _ in cs) / len(cs)
        cy = sum(y for _, y in cs) / len(cs)
        d.text(((cx - X0) * px - 30, h + 56 + (cy - Y0) * px), lab, fill=(0, 0, 0))
    sheet.save(path)
    up = panel(2, True)
    du = ImageDraw.Draw(up)
    du.text((6, 6), "UPPER FLOOR (z2): Infamous-Barr, J.C. Penury, Dullard's second floors; dark = escalator well, "
                    "light blue = railings; the rest of the mall is one storey", fill=(0, 0, 0))
    up.save(upper_path)


# ---------------------------------------------------------------- main

def build(folder: Path):
    poly = outline()
    mask = footprint_mask(poly)
    M = layout(mask)
    want = {r["name"] for r in M.rooms if r["kind"] not in ("void",)} | {"storage"} | \
        {alt for alts in FALLBACK.values() for alt in alts}
    vn_path = OUT / "restamp" / "vanilla_room_names.json"
    if not vn_path.exists():
        vn_path.write_text(json.dumps(sorted(vanilla_room_names())))
    bad = sorted(want - set(json.loads(vn_path.read_text())))
    if bad:
        raise SystemExit(f"room names not in vanilla: {bad}")
    tpl = templates(want)
    bits = vanilla_bits()
    Ws = {z: plan_walls(M, z) for z in (0, 2)}
    R = rl.Region(CX, CY, folder)
    res = render(M, Ws, tpl, bits, lambda X, Y: R.tiles(X - R.ox, Y - R.oy, 0))
    return poly, mask, M, Ws, R, res, tpl


def unreachable(M: Mall, Ws: dict) -> list:
    """Rooms nobody can walk into: walked from the corridors on z0 and from
    the escalator tops on z2, through openings, doors and open-plan edges."""
    out = []
    for z in (0, 2):
        ro, edge = M.levels[z], Ws[z]["edge"]
        links = defaultdict(set)
        for (X, Y), a in ro.items():
            for dx, dy, key in ((1, 0, (X + 1, Y, "W")), (0, 1, (X, Y + 1, "N"))):
                b = ro.get((X + dx, Y + dy))
                if b is None or b == a:
                    continue
                d = edge.get(key)
                if d is None or d["t"] in ("open", "door", "glass0", "glass1"):
                    links[a].add(b)
                    links[b].add(a)
        if z == 0:
            start = {r for r in ro.values() if M.rooms[r]["kind"] in ("hall", "court")}
        else:
            start = {ro[(X + dx, Y)] for kind, X, Y, _n in M.stamps if kind == "escalator"
                     for dx in range(5) if (X + dx, Y) in ro}
        seen, todo = set(start), list(start)
        while todo:
            for b in links[todo.pop()] - seen:
                seen.add(b)
                todo.append(b)
        out += [f"z{z} {M.rooms[r]['label']} ({M.rooms[r]['name']})" for r in sorted(set(ro.values()) - seen)
                if M.rooms[r]["kind"] not in ("void",)]
    return out


def report(M: Mall, Ws: dict, poly, tpl, stats=None) -> dict:
    areas = Counter()
    for z, ro in M.levels.items():
        for s, rid in ro.items():
            areas[rid] += 1
    names = Counter(M.rooms[rid]["name"] for rid in areas if M.rooms[rid]["kind"] != "void")
    anchors = Counter()
    for rid, n in areas.items():
        g = M.rooms[rid]["group"]
        if g and g.startswith("anchor:"):
            anchors[g[7:].replace(":2", " (upper floor)")] += n
    ground = set(M.levels[0])
    osm = polygon_squares(poly)
    W0 = Ws[0]
    return {
        "building_tiles_ground": len(ground), "upper_floor_tiles": sum(1 for r in M.levels[2].values()
                                                                        if M.rooms[r]["kind"] != "void"),
        "osm_outline_tiles": len(osm), "outline_overhang_into_car_park": len(ground - osm),
        "osm_outline_not_built": len(osm - ground),
        "rooms": len(names and [r for r in areas if M.rooms[r]["kind"] != "void"]),
        "room_names": dict(names.most_common()), "anchors": dict(anchors),
        "inline_shops": sum(1 for r in areas if M.rooms[r]["kind"] == "shop"),
        "kitchens": sum(1 for r in areas if M.rooms[r]["kind"] == "kitchen"),
        "kiosks": [n for k, _, _, n in M.stamps if k == "kiosk"],
        "escalators": [n for k, _, _, n in M.stamps if k == "escalator"],
        "edges_ground": dict(Counter(d["t"] for d in W0["edge"].values())),
        "edges_upper": dict(Counter(d["t"] for d in Ws[2]["edge"].values())),
        "signs": len(W0["signs"]) // 4, "entrances": W0["entrances"], "render": Ws.get("stats"),
        "rooms_without_furniture_template": sorted({M.rooms[r]["name"] for r in areas if not tpl_for(tpl, M.rooms[r]["name"])
                                                    and M.rooms[r]["kind"] not in ("hall", "service", "void", "landing", "kiosk")}),
        "removed": Ws.get("removed"), "stats": dict(stats or {}),
        "unreachable_rooms": unreachable(M, Ws),
    }


def mall_cells() -> list:
    return [(CX + i, CY + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]


def sha(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def reset_copy() -> list:
    """Copy cells that still hold exactly what this tool wrote last time are
    taken out of the copy, so the build starts again from the live map. A
    copy cell changed by someone else since stops the run."""
    if not WRITTEN.exists():
        return []
    rec = json.loads(WRITTEN.read_text())
    gone = []
    for name, digest in rec.items():
        path = COPY / name
        if path.exists() and sha(path) != digest:
            raise SystemExit(f"{path} changed since build_mall wrote it; not overwriting someone else's work")
    for name in rec:
        (COPY / name).unlink(missing_ok=True)
        gone.append(name)
    WRITTEN.unlink()
    return gone


def main(argv: list[str]) -> None:
    if not argv or argv[0] not in ("--plan", "--write"):
        print(__doc__)
        return
    live = "--live" in argv
    if argv[0] == "--plan":
        poly, mask, M, Ws, R, res, tpl = build(COPY)
        _, stats = apply(M, Ws, res, R)
        r = report(M, Ws, poly, tpl, stats)
        draw(M, Ws, rl.Region(CX, CY, COPY), poly, OUT / "battlefield_mall_plan.png", OUT / "battlefield_mall_upper.png")
        (OUT / "battlefield_mall_plan.json").write_text(json.dumps(r, indent=1))
        SIGNS_JSON.write_text(json.dumps(Ws["signs_pun"], indent=1))
        print(json.dumps({k: v for k, v in r.items() if k not in ("room_names",)}, indent=1))
        return
    if live:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest = p.LIVE
    else:
        dest = COPY
        dest.mkdir(parents=True, exist_ok=True)
        reset_copy()
        if "--base" in argv:
            # Start the copy from these lots (say, the pre-mall backup once the
            # mall is live), so a second mall is never stacked on the first.
            base = Path(argv[argv.index("--base") + 1])
            for cx, cy in mall_cells():
                for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
                    if (base / name).exists() and not (dest / name).exists():
                        shutil.copy2(base / name, dest / name)
    poly, mask, M, Ws, R, res, tpl = build(dest)
    before = rl.Region(CX, CY, dest)
    E, stats = apply(M, Ws, res, R)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    problems, written = {}, {}
    for ck in sorted(E.changed):
        c = R.cells[ck]
        hn, pn = f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"
        if live:
            BACKUP.mkdir(parents=True, exist_ok=True)
            for name in (hn, pn):
                shutil.copy2(p.LIVE / name, BACKUP / f"{stamp}_{name}")
        p.save_bytes(dest / hn, p.write_header(c["h"]))
        p.write_pack(dest / pn, c["version"], c["h"]["lo"], c["h"]["hi"], c["sq"])
        bad = rl.verify_cell(dest, *ck)
        if bad:
            problems[f"{ck[0]}_{ck[1]}"] = bad
        written[hn], written[pn] = sha(dest / hn), sha(dest / pn)
    if not live:
        WRITTEN.write_text(json.dumps(written, indent=1))
    r = report(M, Ws, poly, tpl, stats)
    r.update({"dest": str(dest), "changed": [f"{a}_{b}" for a, b in sorted(E.changed)], "problems": problems})
    draw(M, Ws, before, poly, OUT / "battlefield_mall_plan.png", OUT / "battlefield_mall_upper.png")
    (OUT / "battlefield_mall_plan.json").write_text(json.dumps(r, indent=1))
    SIGNS_JSON.write_text(json.dumps(Ws["signs_pun"], indent=1))
    print(json.dumps({k: v for k, v in r.items() if k not in ("room_names",)}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
