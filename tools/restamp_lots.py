"""Replace generated houses with vanilla library houses that face the same street.

    py -3 -I tools/restamp_lots.py --plan 39 40          plan one cell, draw before/after
    py -3 -I tools/restamp_lots.py --write 39 40         write to output/restamp/lots
    py -3 -I tools/restamp_lots.py --write 39 40 --live  write into the Workshop map

A cell is planned inside the 3x3 block of cells around it, in world tiles, so
a house split by a cell edge is one house, and a lot or a stamp can run into
the next cell. A house belongs to the cell that holds its north-west square,
so running every cell restamps every house once. Houses of the other cells
still take their share of the ground; they are just not stamped this time.

--write without --live never touches the game's map: it copies every cell the
plan changes into output/restamp/lots/ and writes there (a cell already in
the copy is written on top, so neighbouring runs build up). --live backs each
changed cell up to output/lot_backups/restamp/ first and refuses while Project
Zomboid is running.

Per house:
1. Its lot is the ground nearer it than any other house, MARGIN deep (16 for
   a business, 6 in a trailer park), stopped by the street and by buildings
   that are not houses. Small sheds and garages in the yard and the house's
   own basement (KnoxMap writes it as its own building) go with it.
2. The street is the named streets of streets.xml, buffered by their width,
   plus wide asphalt (3x3 blocks; drives are 1-2 wide), except near a
   business, where wide asphalt is its car park.
3. The wealth tier (tools/wealth.py) sets size, garage, storeys and the odd
   derelict house. Trailer parks (OSM residential=trailer_park) take vanilla
   trailers. Farmyards, rural land and lone houses on farmland or meadow are
   farms: a house, a vanilla barn with its paddock nearby, and vanilla crop
   rows on the farmland around them.
4. An entry whose front faces the street is set with its front lot edge on
   the lot's street edge, centred on the old house, sliding up to 4 tiles. It
   fits when its house, a one-tile ring and its front yard lie in the lot.
5. Three or more kitchens: apartments and row houses take vanilla row houses.
   A business takes the matching vanilla site (BRANDS).
6. Nothing fits: a loose fit (house and ring); then merging with a neighbour
   on the same street that also found nothing; else the old house stays.

Never touched: sgf_ rooms and the columns above and below them, props_sgf
buildings, buildings of 5 or more storeys or over 600 tiles (except named
businesses up to 900), and anything reaching the edge of the 3x3 block.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import osm_areas  # noqa: E402
import polish_house_lots as p  # noqa: E402
import wealth  # noqa: E402
from library_sheet import ROOM_COLORS, ground_color  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "output" / "vanilla_library"
OUT = ROOT / "output" / "restamp"
# Dry runs write here. SPRINGFIELD_DRYRUN picks another folder, so a dry run
# can be made while an older one is still being checked.
COPY = p.lots_target.guard(Path(__import__("os").environ.get("SPRINGFIELD_DRYRUN") or (OUT / "lots")), "dry-run copy")
BACKUP = ROOT / "output" / "lot_backups" / "restamp"
MARGIN = 10
SITE_MARGIN = 16
TRAILER_MARGIN = 6
NONE = 0xFFFFFFFF
SPAN = 768
NONHOUSE = {"motel", "hotel", "motelroom", "motelroomoccupied", "prison", "prisoncells",
            "barracks", "dorm", "classroom", "hospitalroom", "medical", "church", "lobby"}
CLUTTER = {"shed", "garage", "garagestorage", "storage"}
SIDES = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
EIGHT = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
BARE = ("blends_natural_", "blends_grassoverlays", "e_newgrass", "vegetation_groundcover", "d_plants", "f_")
FARM_MARGIN = 20
FARM_REACH = 90       # a farmhouse can sit this far back from its road
BRANDS = {
    "gasstore": ("gas2go", "fossoil", "gas"),
    "conveniencestore": ("zippee",), "cornerstore": ("zippee",),
    "burgerkitchen": ("spiffos", "burgerkitchen"),
    "pizzakitchen": ("pizzawhirled",),
    "grocery": ("greenes", "grocery"), "grocerystorage": ("greenes", "grocery"),
    "dinerkitchen": ("diner",),
    "bank": ("bank",),
    "motelroom": ("motel",),
    "mechanic": ("mechanic",),
}
FARM_KINDS = ("farmyard", "rural")
FIELD_KINDS = ("farmland", "meadow", "orchard")
FIELD_REACH = 70      # crop rows within this many tiles of the farmhouse
FIELD_MAX = 1400      # crop squares per farm (vanilla: ~300 per farmed cell)
BARN_REACH = 50
# The game's farm rooms (knoxbuild/farms.py and the vanilla barns it stamps).
# A farmhouse whose farm already has a building with one of these gets no
# second barn from here (pre-flight B8).
FARM_ROOMS = {"barn", "farmstorage", "stable", "producestorage", "chickencoop", "hayloft"}
FARM_LINK = 60        # knoxbuild's LINK_M: outbuildings closer than this to the next are one farm
FARM_SPAN = 150       # the chain never reaches further than this from the house


# ---------------------------------------------------------------- library

def is_street(tiles: list[str]) -> bool:
    return any(t.startswith(("blends_street_01", "street_curbs", "floors_exterior_street", "street_trafficlines"))
               for t in tiles)


def is_bare(tiles: list[str]) -> bool:
    return bool(tiles) and all(t.startswith(BARE) for t in tiles)


def components(cells: set) -> list[set]:
    seen, out = set(), []
    for c in cells:
        if c in seen:
            continue
        comp, stack = set(), [c]
        seen.add(c)
        while stack:
            x, y = stack.pop()
            comp.add((x, y))
            for dx, dy in SIDES.values():
                n = (x + dx, y + dy)
                if n in cells and n not in seen:
                    seen.add(n)
                    stack.append(n)
        out.append(comp)
    return out


_INDEX: list | None = None


def library() -> list:
    global _INDEX
    if _INDEX is None:
        _INDEX = json.loads((LIB / "index.json").read_text())
    return _INDEX


def pool(kinds, sites: bool = False, any_front: bool = False) -> dict:
    """Entries of the kinds, by front side. Under 45 ground tiles is a cabin
    or a house whose rooms are mostly upstairs (trailers and barns excepted).
    A site must hold more than a pump island."""
    small = 30 if (sites or kinds & {"trailer", "barn"}) else 45
    es = [e for e in library() if e["kind"] in kinds and e["storeys"] >= 1 and e["footprint"] >= small
          and bool(e.get("site")) == sites and (any_front or e["front"] in SIDES)]
    if sites:
        es = [e for e in es if any(r not in ("gas", "empty", "emptyoutside") for r in e["rooms"])]
    if any_front:
        return {"any": es}
    return {s: [e for e in es if e["front"] == s] for s in SIDES}


_BODY: dict = {}


def body(e: dict) -> dict:
    if e["id"] in _BODY:
        return _BODY[e["id"]]
    b = json.loads(gzip.decompress((LIB / "entries" / f"{e['id']}.json.gz").read_bytes()))
    building, room_at = set(), {}
    gz = min((r["z"] for r in b["rooms"]), default=0)
    for r in b["rooms"]:
        c = p.cells_of(r["rects"])
        building |= c
        if r["z"] == gz:
            for q in c:
                room_at[q] = r["name"]
    ring = {(x + dx, y + dy) for x, y in building for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    lw, lh = e["lot"]
    bx, by, bw, bh = e["building"]
    f = e["front"]
    strip = set()
    if f in ("N", "S"):
        ys = range(0, by) if f == "N" else range(by + bh, lh)
        strip = {(x, y) for x in range(max(0, bx - 4), min(lw, bx + bw + 4)) for y in ys}
    elif f in ("W", "E"):
        xs = range(0, bx) if f == "W" else range(bx + bw, lw)
        strip = {(x, y) for y in range(max(0, by - 4), min(lh, by + bh + 4)) for x in xs}
    have = {(x, y) for x, y, z, lr, tiles in b["squares"] if z == gz}
    b["_need"] = (ring | strip) & (have | building)
    b["_loose"] = ring & (have | building)
    b["_building"] = building
    b["_room_at"] = room_at
    b["_garage"] = any(r["name"] in ("garagestorage", "garage") for r in b["rooms"])
    _BODY[e["id"]] = b
    return b


_CROPS: list | None = None


def crop_squares() -> list:
    """Tile lists of real vanilla crop squares (plant over dirt), to copy."""
    global _CROPS
    if _CROPS is not None:
        return _CROPS
    cache = OUT / "vanilla_crops.json"
    if cache.exists():
        _CROPS = json.loads(cache.read_text())
        return _CROPS
    found = []
    for hp in sorted(p.VANILLA.glob("*.lotheader")):
        if b"vegetation_farming_01" not in hp.read_bytes()[:400000]:
            continue
        h = p.read_header(hp)
        sq = p.read_pack(p.VANILLA / f"world_{hp.stem}.lotpack", h["lo"], h["hi"])
        sq.pop("__version__", None)
        for (x, y, z), v in sq.items():
            if z:
                continue
            ts = [h["names"][i] for i in v[1:] if i < len(h["names"])]
            if len(ts) >= 2 and ts[0].startswith("blends_natural_01") and all(
                    t.startswith(("vegetation_farming_01", "vegetation_farming_02", "blends_natural")) for t in ts):
                found.append(ts)
        if len(found) > 4000:
            break
    OUT.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(found))
    _CROPS = found
    return found


# ---------------------------------------------------------------- streets

_STREETS: dict | None = None


def street_segments() -> dict:
    """streets.xml centrelines (live world tiles), indexed by every cell within
    30 tiles of each segment."""
    global _STREETS
    if _STREETS is not None:
        return _STREETS
    _STREETS = {}
    path = p.LIVE / "streets.xml"
    if not path.exists():
        return _STREETS
    txt = path.read_text(encoding="utf-8")
    for m in re.finditer(r'<street name="[^"]*" width="([\d.]+)">(.*?)</street>', txt, re.S):
        w = float(m.group(1))
        pts = [(float(a), float(b)) for a, b in re.findall(r'x="([-\d.]+)" y="([-\d.]+)"', m.group(2))]
        for a, b in zip(pts, pts[1:]):
            m_ = w + 30
            cells = {(int(min(a[0], b[0]) - m_) // 256 + i, int(min(a[1], b[1]) - m_) // 256 + j)
                     for i in range(int(abs(a[0] - b[0]) + 2 * m_) // 256 + 2)
                     for j in range(int(abs(a[1] - b[1]) + 2 * m_) // 256 + 2)}
            for c in cells:
                _STREETS.setdefault(c, []).append((a, b, w))
    return _STREETS


def street_band(ox: int, oy: int, cells) -> set:
    """Region squares within half a street's width (plus one) of a centreline."""
    out = set()
    segs = set()
    for c in cells:
        segs.update(street_segments().get(c, []))
    for (x0, y0), (x1, y1), w in segs:
        r = w / 2 + 1
        ri = int(r)
        n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
        for i in range(n + 1):
            x = x0 + (x1 - x0) * i / n - ox
            y = y0 + (y1 - y0) * i / n - oy
            for dx in range(-ri, ri + 1):
                for dy in range(-ri, ri + 1):
                    if dx * dx + dy * dy <= r * r:
                        X, Y = int(x + dx), int(y + dy)
                        if 0 <= X < SPAN and 0 <= Y < SPAN:
                            out.add((X, Y))
    return out


# ---------------------------------------------------------------- region

class Region:
    """The 3x3 cells around (cx, cy), addressed in region tiles 0..767."""

    def __init__(self, cx: int, cy: int, folder: Path):
        self.cx, self.cy = cx, cy
        self.ox, self.oy = (cx - 1) * 256, (cy - 1) * 256
        self.folder = folder
        self.cells = {}
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                ck = (cx + i, cy + j)
                src = folder if (folder / f"{ck[0]}_{ck[1]}.lotheader").exists() else p.LIVE
                hp = src / f"{ck[0]}_{ck[1]}.lotheader"
                if not hp.exists():
                    continue
                h = p.read_header(hp)
                sq = p.read_pack(src / f"world_{ck[0]}_{ck[1]}.lotpack", h["lo"], h["hi"])
                version = sq.pop("__version__")
                self.cells[ck] = {"h": h, "sq": sq, "version": version, "names": h["names"]}

    def at(self, X: int, Y: int):
        ck = (self.cx - 1 + X // 256, self.cy - 1 + Y // 256)
        return ck, (X % 256, Y % 256)

    def base(self, ck) -> tuple[int, int]:
        return (ck[0] - self.cx + 1) * 256, (ck[1] - self.cy + 1) * 256

    def tiles(self, X: int, Y: int, z: int = 0) -> list[str]:
        ck, (x, y) = self.at(X, Y)
        c = self.cells.get(ck)
        if not c:
            return []
        v = c["sq"].get((x, y, z))
        return [c["names"][i] for i in v[1:] if i < len(c["names"])] if v else []

    def levels(self) -> range:
        return range(min(c["h"]["lo"] for c in self.cells.values()),
                     max(c["h"]["hi"] for c in self.cells.values()) + 1)


def plan(cx: int, cy: int, folder: Path | None = None) -> dict:
    R = Region(cx, cy, folder or p.LIVE)
    if (cx, cy) not in R.cells:
        raise SystemExit(f"no cell {cx},{cy}")
    lv = R.levels()
    street_raw = set()
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        names = c["names"]
        for (x, y, z), v in c["sq"].items():
            if z == 0 and v and is_street([names[i] for i in v[1:] if i < len(names)]):
                street_raw.add((bx + x, by + y))
    named = street_band(R.ox, R.oy, R.cells.keys())
    core = {(x, y) for (x, y) in street_raw
            if all((x + dx, y + dy) in street_raw for dx in (-1, 0, 1) for dy in (-1, 0, 1))}
    wide = {(x + dx, y + dy) for (x, y) in core for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    lanes = set().union(*[c for c in components(wide) if len(c) >= 60]) if wide else set()

    # Buildings of all nine cells, halves across a cell edge joined.
    blds = []
    sgf_cols = set()
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        h = c["h"]
        rooms = h["rooms"]
        for r in rooms:
            if r["name"].startswith("sgf_"):
                sgf_cols |= {(bx + x, by + y) for x, y in p.cells_of(r["rects"])}
        for bi, ids in enumerate(h["buildings"]):
            rs = [rooms[i] for i in ids if i < len(rooms)]
            cells = set()
            ground = set()
            for r in rs:
                cc = {(bx + x, by + y) for x, y in p.cells_of(r["rects"])}
                cells |= cc
                if r["z"] == 0:
                    ground |= cc
            if cells:
                blds.append({"members": [(ck, bi)], "rs": rs, "cells": cells, "ground": ground})
    owner_of = {}
    for k, b in enumerate(blds):
        for c in b["cells"]:
            owner_of.setdefault(c, k)
    parent = list(range(len(blds)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for k, b in enumerate(blds):
        for (x, y) in b["cells"]:
            for dx, dy in ((1, 0), (0, 1)):
                n = (x + dx, y + dy)
                if (x + dx) // 256 == x // 256 and (y + dy) // 256 == y // 256:
                    continue  # only across a cell edge
                j = owner_of.get(n)
                if j is not None and j != k:
                    parent[find(j)] = find(k)
    groups = defaultdict(list)
    for k in range(len(blds)):
        groups[find(k)].append(blds[k])
    trailer_polys = [[(x - R.ox, y - R.oy) for x, y in a["points"]]
                     for a in osm_areas.load() if a["kind"] in ("trailer_park", "static_caravan")]
    farm_polys = [[(x - R.ox, y - R.oy) for x, y in a["points"]] for a in osm_areas.load() if a["kind"] in FARM_KINDS]
    field_polys = [[(x - R.ox, y - R.oy) for x, y in a["points"]] for a in osm_areas.load() if a["kind"] in FIELD_KINDS]

    def near(poly, pt, pad=0):
        xs = [q[0] for q in poly]
        ys = [q[1] for q in poly]
        return min(xs) - pad <= pt[0] <= max(xs) + pad and min(ys) - pad <= pt[1] <= max(ys) + pad
    trailer_polys = [q for q in trailer_polys if near(q, (384, 384), 520)]
    farm_polys = [q for q in farm_polys if near(q, (384, 384), 520)]
    field_polys = [q for q in field_polys if near(q, (384, 384), 520)]

    houses, blocked, clutter, basements, protected = [], set(), [], [], 0
    farm_blds = []       # bounding boxes of buildings with farm rooms
    tx0, ty0 = 256, 256
    for g in groups.values():
        rs = [r for b in g for r in b["rs"]]
        cells = set().union(*[b["cells"] for b in g])
        ground = set().union(*[b["ground"] for b in g]) or cells
        members = [m for b in g for m in b["members"]]
        rn = {r["name"] for r in rs}
        if rn & FARM_ROOMS:
            farm_blds.append(bbox(cells))
        storeys = len({r["z"] for r in rs if r["z"] >= 0})
        sgf = bool(cells & sgf_cols) or any(r["name"].startswith("sgf_") for r in rs) or any(
            t.startswith("props_sgf_") for (x, y) in cells for z in lv for t in R.tiles(x, y, z))
        house = "bedroom" in rn and not rn & NONHOUSE
        edge = any(x in (0, SPAN - 1) or y in (0, SPAN - 1) for x, y in cells)
        if not sgf and not edge and all(r["z"] < 0 for r in rs):
            basements.append((members, cells))
            continue
        if not sgf and not edge and rn <= CLUTTER and len(cells) <= 40:
            clutter.append((members, cells))
            continue
        nw = min(ground, key=lambda c: (c[1], c[0]))
        mine = tx0 <= nw[0] < tx0 + 256 and ty0 <= nw[1] < ty0 + 256
        brand = next((BRANDS[r["name"]] for r in rs if r["name"] in BRANDS), None)
        entry = {"members": members, "cells": ground, "all_cells": cells, "active": mine and not edge}
        if brand and not sgf and not house and storeys < 3 and len(ground) <= 900:
            entry.update(brand=brand, margin=SITE_MARGIN)
            houses.append(entry)
            continue
        if not house or sgf or storeys >= 5 or len(ground) > 600 or edge:
            blocked |= cells
            protected += house and mine
            continue
        mid = (sum(c[0] for c in ground) / len(ground), sum(c[1] for c in ground) / len(ground))
        kitchens = sum(1 for r in rs if r["name"] == "kitchen")
        entry.update(rows=kitchens >= 3, margin=MARGIN, mid=mid)
        if any(osm_areas.point_in(mid, q) for q in trailer_polys):
            entry.update(trailer=True, margin=TRAILER_MARGIN)
        elif any(osm_areas.point_in(mid, q) for q in farm_polys) or any(
                osm_areas.point_in(mid, q) for q in field_polys):
            entry.update(farm=True, margin=FARM_MARGIN)
        houses.append(entry)
    blocked |= sgf_cols
    # Lone houses (nothing else within 60 tiles) on open land are farms too.
    for hs in houses:
        if hs.get("farm") or hs.get("trailer") or hs.get("brand") or not hs.get("mid"):
            continue
        mx, my = hs["mid"]
        if not any(o is not hs and o.get("mid") and abs(o["mid"][0] - mx) < 60 and abs(o["mid"][1] - my) < 60
                   for o in houses) and any(osm_areas.point_in(hs["mid"], q) or near(q, hs["mid"], 40)
                                             for q in field_polys):
            hs.update(farm=True, margin=FARM_MARGIN)
    shops = set()
    for hs in houses:
        if hs.get("brand"):
            xs = [c[0] for c in hs["cells"]]
            ys = [c[1] for c in hs["cells"]]
            shops |= {(x, y) for x in range(min(xs) - SITE_MARGIN, max(xs) + SITE_MARGIN + 1)
                      for y in range(min(ys) - SITE_MARGIN, max(ys) + SITE_MARGIN + 1)}
    street = named | (lanes - shops) if named else lanes

    owner = {}
    frontier = []
    for k, hs in enumerate(houses):
        for c in hs["all_cells"]:
            owner[c] = k
            frontier.append((c, k))
    for depth in range(1, max(SITE_MARGIN, FARM_MARGIN) + 1):
        nxt = []
        for (x, y), k in frontier:
            if depth > houses[k]["margin"]:
                continue
            for dx, dy in EIGHT:
                n = (x + dx, y + dy)
                if not (0 <= n[0] < SPAN and 0 <= n[1] < SPAN) or n in owner or n in street or n in blocked:
                    continue
                owner[n] = k
                nxt.append((n, k))
        frontier = nxt
    for hs in houses:
        hs["parcel"] = set()
        hs["choice"] = None
    for c, k in owner.items():
        houses[k]["parcel"].add(c)
    for hs in houses:
        hs["clutter"] = [m for ms, cells in clutter if cells <= hs["parcel"] for m in ms]
        hs["clutter"] += [m for ms, cells in basements if cells & hs["all_cells"] and cells <= hs["parcel"] for m in ms]
        hs["keep_under"] = set().union(*([cells for ms, cells in basements
                                          if cells & hs["parcel"] and not (cells & hs["all_cells"]
                                                                           and cells <= hs["parcel"])] or [set()]))

    town = town_of(cx, cy)
    pools = {"house": pool({"house"}), "rowhouse": pool({"rowhouse"}), "derelict": pool({"derelict"}),
             "trailer": pool({"trailer"})}
    for brand in {b for hs in houses for b in hs.get("brand", ())}:
        pools[brand] = pool({brand}, sites=True)
    active = [hs for hs in houses if hs["active"]]
    for hs in active:
        place(R, hs, street, town, pools)
    for hs in active:
        if hs["choice"] or hs.get("merged") or hs.get("side") is None:
            continue
        for other in active:
            if other is hs or other["choice"] or other.get("merged") or other.get("side") != hs["side"]:
                continue
            if not any((x + dx, y + dy) in other["parcel"] for x, y in hs["parcel"] for dx, dy in SIDES.values()):
                continue
            joined = dict(hs)
            joined["parcel"] = hs["parcel"] | other["parcel"]
            joined["cells"] = hs["cells"] | other["cells"]
            place(R, joined, street, town, pools)
            if joined["choice"]:
                hs.update(joined)
                hs["rule"] = "merged"
                hs["absorbs"] = other
                hs["clutter"] = hs["clutter"] + other["clutter"]
                other["merged"] = True
                break
    res = {"R": R, "cell": (cx, cy), "houses": houses, "street": street, "protected": protected,
           "clutter": clutter, "sgf_cols": sgf_cols, "town": town, "blocked": blocked, "farms": [],
           "farm_blds": farm_blds}
    plan_farms(res, field_polys)
    return res


def town_of(cx: int, cy: int) -> str | None:
    for name, (x0, y0, x1, y1) in p.sat_rects().items():
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            return name
    return None


def place(R: Region, hs: dict, street: set, town, pools) -> None:
    """Choose a library entry for one lot: sets hs choice, side, rule, tier."""
    cells, par = hs["cells"], hs["parcel"]
    hs["choice"] = None
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    dist = {}
    reach = FARM_REACH if hs.get("farm") else 24
    for side, (dx, dy) in SIDES.items():
        best = 99
        for s in (range(x0, x1 + 1) if dx == 0 else range(y0, y1 + 1)):
            for d in range(1, reach):
                pt = (s, y0 - d if dy < 0 else y1 + d) if dx == 0 else (x0 - d if dx < 0 else x1 + d, s)
                if pt in street:
                    best = min(best, d)
                    break
        dist[side] = best
    side = min(dist, key=dist.get)
    if dist[side] == 99:
        # No street straight out from a wall: face the nearest street square
        # within reach, by its larger axis (a farm road off at an angle).
        cx_, cy_ = (x0 + x1) / 2, (y0 + y1) / 2
        near = [(abs(X - cx_) + abs(Y - cy_), X - cx_, Y - cy_) for X, Y in street
                if abs(X - cx_) <= reach and abs(Y - cy_) <= reach]
        if not near:
            hs["side"], hs["rule"] = None, "no street in reach"
            return
        _, ddx, ddy = min(near)
        side = ("E" if ddx > 0 else "W") if abs(ddx) >= abs(ddy) else ("S" if ddy > 0 else "N")
    hs["side"] = side
    mx, my = (x0 + x1) // 2, (y0 + y1) // 2
    t = wealth.tier(R.ox + mx, R.oy + my, town)
    prof = wealth.PROFILE[t]
    hs["tier"] = t
    if side in ("N", "S"):
        col = [y for (x, y) in par if x == mx] or [y0 if side == "N" else y1]
        edge = min(col) if side == "N" else max(col)
    else:
        row = [x for (x, y) in par if y == my] or [x0 if side == "W" else x1]
        edge = min(row) if side == "W" else max(row)
    pxs = [c[0] for c in par]
    pys = [c[1] for c in par]
    pw, ph = max(pxs) - min(pxs) + 1, max(pys) - min(pys) + 1
    wide_room, deep_room = (pw, ph) if side in ("N", "S") else (ph, pw)
    seed = int(hashlib.md5(f"{R.ox + x0},{R.oy + y0}".encode()).hexdigest()[:8], 16)
    roll = (seed % 1000) / 1000
    want_garage = ((seed >> 10) % 1000) / 1000 < prof["garage"]
    want_up = ((seed >> 20) % 1000) / 1000 < prof["two_storey"]
    target = prof["footprint"]
    kinds = ["rowhouse", "house"] if hs.get("rows") else ["house"]
    if roll < prof["worn"]:
        kinds = ["derelict"] + kinds
    if hs.get("trailer"):
        kinds, target, want_garage, want_up = ["trailer"], 60, False, False
    elif hs.get("farm"):
        kinds, want_garage, want_up = ["house"], False, True
        target = max(target, 100)
    if hs.get("brand"):
        kinds = list(hs["brand"])
        k0 = seed % len(kinds)
        kinds = kinds[k0:] + kinds[:k0]
        target = len(cells)
        want_garage = False

    def fits_box(e):
        bw, bh = e["building"][2:]
        w, d = (bw, bh) if side in ("N", "S") else (bh, bw)
        return w + 2 <= wide_room and d + 2 <= deep_room

    def score(e):
        # The index lists each entry's rooms; opening the entry to look for a
        # garage cost half of every cell's planning time.
        garage = "garagestorage" in e["rooms"] or "garage" in e["rooms"]
        s = abs(e["footprint"] - target)
        if not hs.get("brand") and not hs.get("trailer"):
            s += 0 if garage == want_garage else 25
            s += 0 if (e["storeys"] >= 2) == want_up else 15
        return (s, (int(e["id"].split("_")[2]) * 2654435761 ^ seed) & 0xFFFF)

    for rule, key in (("fit", "_need"), ("loose", "_loose")):
        for kind in kinds:
            cands = sorted((e for e in pools[kind][side] if e["footprint"] <= len(par) and fits_box(e)), key=score)
            for e in cands[:1500]:
                b = body(e)
                lw, lh = e["lot"]
                bx, by, bw, bh = e["building"]
                if side == "N":
                    ox, oy = mx - (bx + bw // 2), edge
                elif side == "S":
                    ox, oy = mx - (bx + bw // 2), edge - lh + 1
                elif side == "W":
                    ox, oy = edge, my - (by + bh // 2)
                else:
                    ox, oy = edge - lw + 1, my - (by + bh // 2)
                along = (1, 0) if side in ("N", "S") else (0, 1)
                for slide in (0, -2, 2, -4, 4):
                    sx, sy = ox + along[0] * slide, oy + along[1] * slide
                    if all((sx + x, sy + y) in par for x, y in b["_building"]) and all(
                            (sx + x, sy + y) in par or not (0 <= sx + x < SPAN and 0 <= sy + y < SPAN)
                            for x, y in b[key]):
                        hs["choice"] = (e, sx, sy)
                        hs["rule"] = rule if kind != "derelict" else rule + "+derelict"
                        return
    hs["rule"] = "nothing fits"


def bbox(cells) -> tuple[int, int, int, int]:
    xs = [c[0] for c in cells]
    ys = [c[1] for c in cells]
    return min(xs), min(ys), max(xs), max(ys)


def box_gap(a, b) -> int:
    """Chebyshev gap in tiles between two boxes (0 when they touch or overlap)."""
    return max(0, a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3])


def has_barn(house_cells, farm_blds) -> bool:
    """True when a building with farm rooms belongs to this farmhouse's farm:
    linked to the house by a chain of farm buildings each under FARM_LINK tiles
    from the last (knoxbuild groups a farmstead the same way), the whole chain
    within FARM_SPAN of the house."""
    hb = bbox(house_cells)
    near = [b for b in farm_blds if box_gap(hb, b) <= FARM_SPAN]
    reached = [hb]
    while True:
        new = [b for b in near if any(box_gap(b, r) <= FARM_LINK for r in reached)]
        if not new:
            return len(reached) > 1
        reached += new
        near = [b for b in near if b not in new]


def plan_farms(res: dict, field_polys: list) -> None:
    """A barn and crop rows for every farmhouse that was stamped. A farm that
    already has a barn (any farm room nearby, see has_barn) gets no second one."""
    R = res["R"]
    taken = set(res["street"]) | res["blocked"] | res["sgf_cols"]
    for hs in res["houses"]:
        taken |= hs["parcel"] | hs["all_cells"]
    barns = pool({"barn"}, any_front=True)["any"]
    crops = crop_squares()
    for hs in res["houses"]:
        if not hs.get("farm") or not hs.get("choice") or hs.get("merged"):
            continue
        mx = sum(c[0] for c in hs["cells"]) // len(hs["cells"])
        my = sum(c[1] for c in hs["cells"]) // len(hs["cells"])
        seed = int(hashlib.md5(f"farm{R.ox + mx},{R.oy + my}".encode()).hexdigest()[:8], 16)
        farm = {"house": hs, "barn": None, "crops": [],
                "had_barn": has_barn(hs["all_cells"], res.get("farm_blds", []))}
        # Barn: the nearest open ground (bare on the ground floor, nobody's lot).
        order = [] if farm["had_barn"] else sorted(
            barns, key=lambda e: ((int(e["id"].split("_")[2]) * 2654435761 ^ seed) & 0xFFFF))[:120]
        spots = sorted(((dx, dy) for dx in range(-BARN_REACH, BARN_REACH + 1, 3)
                        for dy in range(-BARN_REACH, BARN_REACH + 1, 3)), key=lambda d: abs(d[0]) + abs(d[1]))
        for e in order:
            b = body(e)
            need = {(x + dx, y + dy) for x, y in b["_building"] for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2)}
            lw, lh = e["lot"]
            for dx, dy in spots:
                ox, oy = mx + dx - lw // 2, my + dy - lh // 2
                ok = True
                for x, y in need:
                    X, Y = ox + x, oy + y
                    if not (2 <= X < SPAN - 2 and 2 <= Y < SPAN - 2) or (X, Y) in taken:
                        ok = False
                        break
                    if not is_bare(R.tiles(X, Y, 0)) or any(R.tiles(X, Y, z) for z in (1, 2)):
                        ok = False
                        break
                if ok:
                    lot = {(ox + x, oy + y) for x, y, z, lr, t in b["squares"] if z == 0}
                    lot = {c for c in lot if c not in taken and is_bare(R.tiles(*c, 0))} | {
                        (ox + x, oy + y) for x, y in b["_building"]}
                    farm["barn"] = (e, ox, oy, lot)
                    taken |= lot
                    break
            if farm["barn"]:
                break
        # Crop rows: bare field squares near the house, every other row.
        if crops:
            rows_along_x = seed % 2 == 0
            got = []
            for poly in field_polys:
                xs = [q[0] for q in poly]
                ys = [q[1] for q in poly]
                if max(xs) < mx - FIELD_REACH or min(xs) > mx + FIELD_REACH or max(ys) < my - FIELD_REACH or min(ys) > my + FIELD_REACH:
                    continue
                for X in range(max(1, mx - FIELD_REACH), min(SPAN - 1, mx + FIELD_REACH)):
                    for Y in range(max(1, my - FIELD_REACH), min(SPAN - 1, my + FIELD_REACH)):
                        if (Y if rows_along_x else X) % 2:
                            continue
                        if (X, Y) in taken or not osm_areas.point_in((X, Y), poly):
                            continue
                        if not is_bare(R.tiles(X, Y, 0)):
                            continue
                        got.append((X, Y))
                        if len(got) >= FIELD_MAX:
                            break
                    if len(got) >= FIELD_MAX:
                        break
            farm["crops"] = [(X, Y, crops[(seed + X * 31 + Y * 17) % len(crops)]) for X, Y in got]
            taken |= {(X, Y) for X, Y in got}
        res["farms"].append(farm)


# ---------------------------------------------------------------- writing

class Edits:
    """Per-cell bookkeeping for one region's changes."""

    def __init__(self, R: Region):
        self.R = R
        self.lookup = {ck: {n: i for i, n in enumerate(c["names"])} for ck, c in R.cells.items()}
        self.gone_rooms = defaultdict(set)
        self.gone_buildings = defaultdict(set)
        self.new_rooms = defaultdict(list)
        self.new_buildings = defaultdict(list)
        self.changed = set()
        self.grass = {}

    def idx(self, ck, t: str) -> int:
        lk = self.lookup[ck]
        if t not in lk:
            names = self.R.cells[ck]["names"]
            lk[t] = len(names)
            names.append(t)
        return lk[t]

    def ground(self, ck) -> int:
        if ck not in self.grass:
            c = Counter()
            names = self.R.cells[ck]["names"]
            for (x, y, z), v in self.R.cells[ck]["sq"].items():
                if z == 0 and v and len(v) == 2 and v[1] < len(names) and names[v[1]].startswith("blends_natural_01"):
                    c[names[v[1]]] += 1
            self.grass[ck] = self.idx(ck, c.most_common(1)[0][0] if c else "blends_natural_01_37")
        return self.grass[ck]

    def put(self, X, Y, z, room, tiles: list[str]) -> None:
        ck, (x, y) = self.R.at(X, Y)
        if ck not in self.R.cells:
            return
        c = self.R.cells[ck]
        c["sq"][(x, y, z)] = [room] + [self.idx(ck, t) for t in tiles]
        c["h"]["lo"] = min(c["h"]["lo"], z)
        c["h"]["hi"] = max(c["h"]["hi"], z)
        self.changed.add(ck)

    def clear(self, X, Y, z) -> None:
        ck, (x, y) = self.R.at(X, Y)
        if ck not in self.R.cells:
            return
        sq = self.R.cells[ck]["sq"]
        if z == 0:
            sq[(x, y, 0)] = [NONE, self.ground(ck)]
        else:
            sq.pop((x, y, z), None)
        self.changed.add(ck)

    def drop_building(self, ck, bi) -> list:
        h = self.R.cells[ck]["h"]
        self.gone_buildings[ck].add(bi)
        ids = [i for i in h["buildings"][bi] if i < len(h["rooms"])]
        self.gone_rooms[ck].update(ids)
        self.changed.add(ck)
        bx, by = self.R.base(ck)
        return [(bx + x, by + y, h["rooms"][i]["z"]) for i in ids for x, y in p.cells_of(h["rooms"][i]["rects"])]

    def stamp(self, e: dict, b: dict, ox: int, oy: int, allowed) -> None:
        """Rooms split at cell edges, squares written where allowed(X, Y) holds.

        A vanilla basement comes along only when every square of it lands on
        empty ground: below ground is the caves, the bunker and the cave legs,
        and nothing is ever written over them."""
        pieces = defaultdict(list)
        room_at = {}
        below = [(ox + x, oy + y, z) for x, y, z, lr, tiles in b["squares"] if z < 0 and tiles]
        if below and not all(0 <= X < SPAN and 0 <= Y < SPAN and not self.R.tiles(X, Y, z)
                             for X, Y, z in below):
            b = {"rooms": [r for r in b["rooms"] if r["z"] >= 0],
                 "squares": [s for s in b["squares"] if s[2] >= 0]}
        for r in b["rooms"]:
            for a, c, w, hh in r["rects"]:
                X0, Y0 = ox + a, oy + c
                for ck in self.R.cells:
                    bx, by = self.R.base(ck)
                    ix0, iy0 = max(X0, bx), max(Y0, by)
                    ix1, iy1 = min(X0 + w, bx + 256), min(Y0 + hh, by + 256)
                    if ix0 >= ix1 or iy0 >= iy1:
                        continue
                    pieces[(ck, id(r))].append((ix0 - bx, iy0 - by, ix1 - ix0, iy1 - iy0))
        for r in b["rooms"]:
            for ck in self.R.cells:
                rects = pieces.get((ck, id(r)))
                if not rects:
                    continue
                bx, by = self.R.base(ck)
                objs = [(t, ox + a - bx, oy + c - by) for t, a, c in r.get("objects", [])
                        if 0 <= ox + a - bx < 256 and 0 <= oy + c - by < 256]
                h = self.R.cells[ck]["h"]
                rid = len(h["rooms"]) + len(self.new_rooms[ck])
                self.new_rooms[ck].append({"name": r["name"], "z": r["z"], "rects": rects, "objects": objs})
                for x, y, w, hh in rects:
                    for i in range(w):
                        for j in range(hh):
                            room_at[(bx + x + i, by + y + j, r["z"])] = rid
                key = ("b", id(b), ox, oy)
                bl = self.new_buildings[ck]
                if not bl or bl[-1][0] != key:
                    bl.append((key, []))
                bl[-1][1].append(rid)
                self.changed.add(ck)
        for x, y, z, lr, tiles in b["squares"]:
            X, Y = ox + x, oy + y
            if not tiles or not (0 <= X < SPAN and 0 <= Y < SPAN) or not allowed(X, Y):
                continue
            self.put(X, Y, z, room_at.get((X, Y, z), NONE), tiles)

    def finish(self) -> Counter:
        stats = Counter()
        for ck in self.changed:
            c = self.R.cells[ck]
            h, sq = c["h"], c["sq"]
            rooms = h["rooms"]
            gone = self.gone_rooms[ck]
            keep = [i for i in range(len(rooms)) if i not in gone]
            remap = {old: new for new, old in enumerate(keep)}
            old_count = len(rooms)
            shift = len(keep)
            buildings = []
            for bi, ids in enumerate(h["buildings"]):
                if bi in self.gone_buildings[ck]:
                    continue
                ids2 = [remap[i] for i in ids if i in remap]
                if ids2:
                    buildings.append(ids2)
            for _, ids in self.new_buildings[ck]:
                buildings.append([shift + (i - old_count) for i in ids])
            for v in sq.values():
                if not v or v[0] == NONE:
                    continue
                if v[0] >= old_count:
                    v[0] = shift + (v[0] - old_count)
                elif v[0] in remap:
                    v[0] = remap[v[0]]
                else:
                    v[0] = NONE
                    stats["stray_room_squares"] += 1
            h["rooms"] = [rooms[i] for i in keep] + self.new_rooms[ck]
            h["buildings"] = buildings
            stats["rooms_removed"] += len(gone)
            stats["rooms_added"] += len(self.new_rooms[ck])
        return stats


def apply(res: dict) -> Counter:
    R = res["R"]
    E = Edits(R)
    keep_cols = res["sgf_cols"]
    stats = Counter()
    lv = R.levels()
    for hs in res["houses"]:
        if not hs.get("active") or not hs.get("choice") or hs.get("merged"):
            continue
        e, ox, oy = hs["choice"]
        b = body(e)
        par = hs["parcel"] - keep_cols
        under = hs.get("keep_under", set())
        olds = list(hs["members"]) + list(hs.get("clutter", []))
        if "absorbs" in hs:
            olds += list(hs["absorbs"]["members"])
        old_squares = []
        for ck, bi in olds:
            if bi not in E.gone_buildings[ck]:
                old_squares += E.drop_building(ck, bi)
        # A lot is cleared from the ground up. Below ground run the caves, the
        # bunker and the cave legs (2026-11-15: clearing every level wiped
        # 6,663 of their squares under yards; tools/restore_underground.py put
        # them back). Only the old building's own squares go below ground.
        for z in lv:
            if z < 0:
                continue
            for (X, Y) in par:
                E.clear(X, Y, z)
        for X, Y, z in old_squares:
            if (X, Y) in keep_cols or (z >= 0 and (X, Y) in par):
                continue
            if z < 0 and (X, Y) in under:
                continue
            E.clear(X, Y, z)
        E.stamp(e, b, ox, oy, lambda X, Y, par=par: (X, Y) in par)
        stats["stamped"] += 1
        stats["rule:" + hs["rule"]] += 1
        stats["kind:" + e["kind"]] += 1
    for farm in res["farms"]:
        if farm["barn"]:
            e, ox, oy, lot = farm["barn"]
            for X, Y in lot:
                for z in lv:
                    if z >= 0:
                        E.clear(X, Y, z)
            E.stamp(e, body(e), ox, oy, lambda X, Y, lot=lot: (X, Y) in lot)
            stats["barns"] += 1
        for X, Y, tiles in farm["crops"]:
            E.put(X, Y, 0, NONE, tiles)
        stats["crop_squares"] += len(farm["crops"])
    stats.update(E.finish())
    res["changed"] = sorted(E.changed)
    return stats


def verify_cell(folder: Path, cx: int, cy: int) -> list[str]:
    """Read a written cell back and check it holds together."""
    problems = []
    h = p.read_header(folder / f"{cx}_{cy}.lotheader")
    sq = p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    sq.pop("__version__", None)
    n = len(h["rooms"])
    for bi, ids in enumerate(h["buildings"]):
        if not ids:
            problems.append(f"building {bi} has no rooms")
        for i in ids:
            if i >= n:
                problems.append(f"building {bi} lists room {i} of {n}")
    used = Counter(i for ids in h["buildings"] for i in ids)
    if any(c > 1 for c in used.values()):
        problems.append("a room is in two buildings")
    for key, v in sq.items():
        if v and v[0] != NONE and v[0] >= n:
            problems.append(f"square {key} in room {v[0]} of {n}")
            break
        if v and any(t >= len(h["names"]) for t in v[1:]):
            problems.append(f"square {key} names a tile past the name table")
            break
    if any(not r["rects"] for r in h["rooms"]):
        problems.append("rooms with no rectangles")
    return problems


def backup_first_touch(folder: Path, backup_dir: Path, ck) -> None:
    """Copy a cell's header and pack into backup_dir unless a copy is already
    there: the copy kept is the cell as it was before the run first wrote it.
    Only the cells a write changes are copied (restamp_city.py --backup changed)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    for name in (f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"):
        target = backup_dir / name
        if target.exists() or not (folder / name).exists():
            continue
        tmp = target.with_name(target.name + ".part")
        shutil.copy2(folder / name, tmp)
        tmp.replace(target)


def write(cx: int, cy: int, live: bool, backup: bool = True, backup_dir: Path | None = None) -> dict:
    """backup: the per-call copies (BACKUP/<stamp>_<name>). backup_dir: one folder
    per run, each changed cell copied there once, before its first write."""
    if live:
        import add_underground as ug
        if p.lots_target.in_game_folder(p.LIVE) and ug.pz_running():
            raise SystemExit("ProjectZomboid64 is running; refusing to modify lots")
        dest = p.LIVE
    else:
        dest = COPY
        dest.mkdir(parents=True, exist_ok=True)
    res = plan(cx, cy, dest)
    stats = apply(res)
    R = res["R"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    problems = {}
    for ck in res["changed"]:
        c = R.cells[ck]
        hn, pn = f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"
        if live and backup:
            BACKUP.mkdir(parents=True, exist_ok=True)
            for name in (hn, pn):
                if not (BACKUP / f"{stamp}_{name}").exists():
                    shutil.copy2(p.LIVE / name, BACKUP / f"{stamp}_{name}")
        if live and backup_dir is not None:
            backup_first_touch(p.LIVE, Path(backup_dir), ck)
        p.save_bytes(dest / hn, p.write_header(c["h"]))
        p.write_pack(dest / pn, c["version"], c["h"]["lo"], c["h"]["hi"], c["sq"])
        bad = verify_cell(dest, *ck)
        if bad:
            problems[f"{ck[0]}_{ck[1]}"] = bad
    return {"cell": [cx, cy], "dest": str(dest), "changed": [f"{a}_{b}" for a, b in res["changed"]],
            **dict(stats), "problems": problems, "report": report(res)}


# ---------------------------------------------------------------- pictures

def draw(res, path: Path, px: int = 3, pad: int = 48) -> None:
    """Before and after of the planned cell plus pad tiles around it."""
    R = res["R"]
    x0, y0, size = 256 - pad, 256 - pad, 256 + 2 * pad
    room_of = {}
    for ck, c in R.cells.items():
        bx, by = R.base(ck)
        for ids in c["h"]["buildings"]:
            for i in ids:
                r = c["h"]["rooms"][i] if i < len(c["h"]["rooms"]) else None
                if r and r["z"] == 0:
                    for x, y in p.cells_of(r["rects"]):
                        room_of[(bx + x, by + y)] = r["name"]
    before = Image.new("RGB", (size * px, size * px), "white")
    after = Image.new("RGB", (size * px, size * px), "white")
    db, da = ImageDraw.Draw(before), ImageDraw.Draw(after)
    replaced = set()
    for hs in res["houses"]:
        if hs.get("active") and hs.get("choice") and not hs.get("merged"):
            replaced |= hs["parcel"]
    for X in range(x0, x0 + size):
        for Y in range(y0, y0 + size):
            tiles = R.tiles(X, Y, 0)
            if not tiles:
                continue
            col = ROOM_COLORS.get(room_of[(X, Y)], (225, 225, 225)) if (X, Y) in room_of else ground_color(tiles)
            box = [(X - x0) * px, (Y - y0) * px, (X - x0) * px + px - 1, (Y - y0) * px + px - 1]
            db.rectangle(box, fill=col)
            da.rectangle(box, fill=(110, 170, 90) if (X, Y) in replaced else col)

    def dot(X, Y, col):
        if x0 <= X < x0 + size and y0 <= Y < y0 + size:
            da.rectangle([(X - x0) * px, (Y - y0) * px, (X - x0) * px + px - 1, (Y - y0) * px + px - 1], fill=col)

    for hs in res["houses"]:
        if not hs.get("active") or hs.get("merged"):
            continue
        if not hs.get("choice"):
            for X, Y in hs["cells"]:
                dot(X, Y, (230, 60, 60))
            continue
        e, ox, oy = hs["choice"]
        b = body(e)
        gz = min((r["z"] for r in b["rooms"]), default=0)
        for x, y, z, lr, tiles in b["squares"]:
            if z == gz and (ox + x, oy + y) in hs["parcel"]:
                room = b["_room_at"].get((x, y))
                dot(ox + x, oy + y, ROOM_COLORS.get(room, (225, 225, 225)) if room else ground_color(tiles))
    for farm in res["farms"]:
        for X, Y, _ in farm["crops"]:
            dot(X, Y, (150, 120, 60))
        if farm["barn"]:
            e, ox, oy, lot = farm["barn"]
            b = body(e)
            for x, y, z, lr, tiles in b["squares"]:
                if z == 0 and (ox + x, oy + y) in lot:
                    room = b["_room_at"].get((x, y))
                    dot(ox + x, oy + y, (170, 60, 50) if room else ground_color(tiles))
    sheet = Image.new("RGB", (size * px * 2 + 12, size * px + 20), "white")
    sheet.paste(before, (0, 20))
    sheet.paste(after, (size * px + 12, 20))
    d = ImageDraw.Draw(sheet)
    for img_x in (0, size * px + 12):
        d.rectangle([img_x + pad * px, 20 + pad * px, img_x + (pad + 256) * px, 20 + (pad + 256) * px],
                    outline=(0, 0, 0))
    d.text((4, 4), f"cell {res['cell']} BEFORE (box = the cell)", fill=(0, 0, 0))
    d.text((size * px + 16, 4), "AFTER (red = kept, nothing fits; brown = crops; dark red = barn)", fill=(0, 0, 0))
    sheet.save(path)


def report(res) -> dict:
    hs = [x for x in res["houses"] if x.get("active") and not x.get("merged")]
    fit = [x for x in hs if x.get("choice")]
    old = [len(x["cells"]) for x in hs]
    new = [x["choice"][0]["footprint"] for x in fit]
    med = lambda v: sorted(v)[len(v) // 2] if v else None
    return {
        "cell": list(res["cell"]), "town": res["town"], "lots": len(hs),
        "protected_houses": res["protected"], "stamped": len(fit),
        "merged_away": sum(1 for x in res["houses"] if x.get("merged")),
        "kept": len(hs) - len(fit),
        "cross_cell": sum(1 for x in hs if len({m[0] for m in x["members"]}) > 1),
        "rules": dict(Counter(x["rule"] for x in hs)),
        "tiers": dict(Counter(x.get("tier") for x in hs)),
        "kinds": dict(Counter(x["choice"][0]["kind"] for x in fit)),
        "trailer_lots": sum(1 for x in hs if x.get("trailer")),
        "farms": len(res["farms"]), "barns": sum(1 for f in res["farms"] if f["barn"]),
        "farms_with_own_barn": sum(1 for f in res["farms"] if f.get("had_barn")),
        "crop_squares": sum(len(f["crops"]) for f in res["farms"]),
        "old_footprint_med": med(old), "new_footprint_med": med(new),
        "distinct_designs": len({x["choice"][0]["id"] for x in fit}),
    }


def main(argv: list[str]) -> None:
    if len(argv) >= 3 and argv[0] in ("--plan", "--write"):
        cx, cy = int(argv[1]), int(argv[2])
        OUT.mkdir(parents=True, exist_ok=True)
        if argv[0] == "--plan":
            res = plan(cx, cy)
            r = report(res)
            draw(res, OUT / f"plan_{cx}_{cy}.png")
            (OUT / f"plan_{cx}_{cy}.json").write_text(json.dumps(r, indent=1))
            print(json.dumps(r))
        else:
            print(json.dumps(write(cx, cy, live="--live" in argv)))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
