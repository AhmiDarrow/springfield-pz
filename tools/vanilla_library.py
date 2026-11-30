"""Cut every vanilla building out of the Kentucky map, with its lot, into a stamp library.

A library entry is one building and the ground that belongs to it: the porch,
the drive, the fence, the mailbox, the garden and the shed. That ground is
every square within MARGIN tiles that is nearer this building than any other,
and it stops at the curb line. The entry keeps every tile of every level and
the building's rooms, so a restamp puts back exactly what vanilla drew.

Each entry records:
- kind: house, trailer, farm (house with barn ground), barn, a brand
  (gas2go, fossoil, spiffos, ...), or the dominant non-house room;
- front: the side facing the nearest curb, if a door is on it; else the side
  with the most exterior doors; with "front_from" saying which rule decided;
- size: building and lot, storeys, rooms.

    py -3 -I tools/vanilla_library.py            build the library
    py -3 -I tools/vanilla_library.py --summary  print what is in it

Output: output/vanilla_library/index.json and one gzipped entry per building
under output/vanilla_library/entries/. output/ is not in git: the library is
rebuilt from the game's own files.
"""
from __future__ import annotations

import gzip
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "output" / "vanilla_library"
MARGIN = 8          # lot reach beyond the walls
MAX_SIDE = 120      # bigger than this is a landmark, not a stamp
NONE = p.NONE_ROOM if hasattr(p, "NONE_ROOM") else 0xFFFFFFFF
SIDES = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}

# Brand by room name first, then by tile family on the building.
BRAND_ROOMS = {
    "gas2go": "gas2go", "fossoil": "fossoil", "gasstore": "gas",
    "zippeestore": "zippee", "zippeestorage": "zippee",
    "spiffo_dining": "spiffos", "spiffoskitchen": "spiffos", "spiffosstorage": "spiffos",
    "pizzawhirled": "pizzawhirled",
    "jayschicken_dining": "jayschicken", "jayschicken_kitchen": "jayschicken",
    "kitchen_crepe": "pileocrepe", "dining_crepe": "pileocrepe",
    "gigamart": "gigamart",
    "motelroom": "motel", "motelroomoccupied": "motel",
}
BRAND_TILES = {
    "location_shop_gas2go_01": "gas2go", "location_shop_fossoil_01": "fossoil",
    "location_shop_zippee_01": "zippee", "location_restaurant_spiffos_01": "spiffos",
    "location_restaurant_spiffos_02": "spiffos", "location_restaurant_spiffos_03": "spiffos",
    "location_restaurant_pizzawhirled_01": "pizzawhirled",
    "location_restaurant_pileocrepe_01": "pileocrepe",
    "location_restaurant_seahorse_01": "seahorse", "location_restaurant_pie_01": "pie",
    "location_restaurant_diner_01": "diner", "location_shop_greenes_01": "greenes",
    "location_shop_bargNclothes_01": "bargnclothes",
    "location_hospitality_sunstarmotel_01": "motel", "location_hospitality_sunstarmotel_02": "motel",
    "location_business_bank_01": "bank", "location_community_police_01": "police",
}
BRAND_NEEDS = {
    "gas2go": ("gas",), "fossoil": ("gas", "fossoil"), "zippee": ("zippee", "conveniencestore", "cornerstore"),
    "spiffos": ("spiffo", "burger"), "pizzawhirled": ("pizza",), "pileocrepe": ("kitchen_crepe", "dining_crepe"),
    "seahorse": ("seafood",), "pie": ("pie", "bakery", "restaurant"), "diner": ("diner",),
    "greenes": ("grocery", "greenes"), "bargnclothes": ("cloth",), "motel": ("motel",),
    "bank": ("bank",), "police": ("police",),
}
FARM_ROOMS = {"barn", "farmstorage", "stable", "horsebox", "chickencoop", "greenhouse",
              "producestorage", "kennels"}
HOUSE_ROOMS = {"bedroom", "kidsbedroom", "ww_bedroom"}


def is_curb(t: str) -> bool:
    return t.startswith("street_curbs_")


def classify(rooms: list[str], families: Counter, outside: Counter) -> str:
    """Brand rooms decide first. Brand tiles only count outside the rooms
    (signs, canopies, pumps): the brand tilesets also hold furniture that
    ordinary houses use, so tiles inside say nothing about the brand."""
    rs = set(rooms)
    for r in rooms:
        if r in BRAND_ROOMS:
            return BRAND_ROOMS[r]
    # Brand tilesets also hold generic yard tiles (pileocrepe_01_14 is ground
    # used 1,400 times), so a tile brand also needs the matching shop room.
    if not rs & HOUSE_ROOMS:
        for fam, brand in BRAND_TILES.items():
            need = BRAND_NEEDS.get(brand, ())
            if outside.get(fam, 0) >= 3 and any(r.startswith(need) for r in rs):
                return brand
    if rs & HOUSE_ROOMS:
        if families.get("location_trailer_01", 0) + families.get("location_trailer_02", 0) >= 2:
            return "trailer"
        if rooms.count("kitchen") >= 3:
            return "rowhouse"
        return "house"
    if rs & FARM_ROOMS:
        return "barn"
    named = Counter(r for r in rooms if not r.startswith("empty"))
    return named.most_common(1)[0][0] if named else "empty"


def cut_cell(cell: tuple[int, int]) -> list[dict]:
    cx, cy = cell
    folder = p.VANILLA
    try:
        h = p.read_header(folder / f"{cx}_{cy}.lotheader")
        sq = p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
    except BaseException:
        return []
    names = h["names"]
    rooms = h["rooms"]
    flags = FLAGS
    sq.pop("__version__", None)

    def tiles_at(x, y, z):
        vals = sq.get((x, y, z))
        return [names[v] for v in vals[1:] if v < len(names)] if vals else []

    curb = {(x, y) for (x, y, z) in sq if z == 0 and any(is_curb(t) for t in tiles_at(x, y, 0))}
    # Building footprints (every level, so overhangs count as the building).
    owner: dict[tuple[int, int], int] = {}
    blds = []
    for bi, ids in enumerate(h["buildings"]):
        rs = [rooms[i] for i in ids if i < len(rooms)]
        cells = set()
        ground = set()
        for r in rs:
            c = p.cells_of(r["rects"])
            cells |= c
            if r["z"] == min(q["z"] for q in rs):
                ground |= c
        if not cells:
            continue
        for c in cells:
            owner[c] = bi
        blds.append((bi, ids, rs, cells, ground))
    lots = with_ring(grow({bi: cells for bi, _, _, cells, _ in blds}, MARGIN, curb), blds, owner)
    singles = {}
    for member in blds:
        e = describe(member[0], [member], lots.get(member[0], set()), cx, cy, h, sq, names, rooms,
                     tiles_at, curb, flags)
        if e:
            singles[member[0]] = e
    # A store is a site: the store plus the canopy, pumps and small sheds
    # beside it, with room for the car park.
    by_bi = {m[0]: m for m in blds}
    base = dict(singles)
    for bi, e in base.items():
        if e["kind"] not in SITE_KINDS:
            continue
        x0, y0, w, hh = e["_bbox"]
        members = [by_bi[bi]]
        for oi, o in base.items():
            if oi == bi or o["kind"] not in ADJUNCT or o["footprint"] > 150:
                continue
            ox0, oy0, ow, oh = o["_bbox"]
            gap = max(ox0 - (x0 + w), x0 - (ox0 + ow), oy0 - (y0 + hh), y0 - (oy0 + oh), 0)
            if gap <= SITE_REACH:
                members.append(by_bi[oi])
        # Canopies and pumps are usually tiles with no room, so even a lone
        # store gets the wider site lot that reaches them.
        union = set().union(*[m[3] for m in members])
        other = set().union(*[m[3] for m in blds if m not in members]) if len(blds) > len(members) else set()
        site_lot = with_ring(grow({bi: union}, SITE_MARGIN, curb | other), [(bi, None, None, union, None)],
                             owner)[bi]
        site = describe(bi, members, site_lot, cx, cy, h, sq, names, rooms, tiles_at, curb, flags,
                        kind=e["kind"])
        if site:
            site["id"] += "_site"
            site["site"] = len(members)
            singles[f"{bi}_site"] = site
    out = list(singles.values())
    for e in out:
        e.pop("_bbox", None)
    return out


SITE_KINDS = {"gas2go", "fossoil", "gas", "zippee", "spiffos", "pizzawhirled", "jayschicken",
              "pileocrepe", "seahorse", "pie", "diner", "greenes", "gigamart", "bargnclothes", "motel",
              "bank", "police", "grocery", "mechanic", "burgerkitchen"}
ADJUNCT = {"empty", "gasstorage", "storage", "garagestorage", "janitor", "bathroom", "security", "shed",
           "garage", "storageunit", "gas"}
SITE_REACH = 12
SITE_MARGIN = 14


def grow(sources: dict, margin: int, stop: set) -> dict:
    """Lots: every source grows eight ways at once, margin deep, never into
    another source's squares or a stop square (a curb)."""
    owner = {}
    frontier = []
    for k, cells in sources.items():
        for c in cells:
            if c not in owner:
                owner[c] = k
                frontier.append((c, k))
    steps = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]
    for _ in range(margin):
        nxt = []
        for (x, y), k in frontier:
            for dx, dy in steps:
                n = (x + dx, y + dy)
                if not (0 <= n[0] < 256 and 0 <= n[1] < 256) or n in owner or n in stop:
                    continue
                owner[n] = k
                nxt.append((n, k))
        frontier = nxt
    lots: dict = {k: set() for k in sources}
    for c, k in owner.items():
        lots[k].add(c)
    return lots


def with_ring(lots: dict, blds, owner: dict) -> dict:
    """Each lot plus the squares just east, south and south-east of its building, where
    its east and south walls and its roof's gable caps stand, unless another building
    stands there. grow() never enters a curb square, so a house against the sidewalk
    lost those squares: 20% of the proof map's roof ends open (vanilla's own: 8%)."""
    for bi, _ids, _rs, cells, _g in blds:
        mine = set(cells)
        ring = {(x + dx, y + dy) for x, y in mine for dx, dy in ((1, 0), (0, 1), (1, 1))} - mine
        lots[bi] = lots.get(bi, set()) | {c for c in ring if 0 <= c[0] < 256 and 0 <= c[1] < 256
                                          and c not in owner}
    return lots


def describe(bi, members, lot, cx, cy, h, sq, names, rooms, tiles_at, curb, flags, kind=None):
    """One library entry for one building or a site of several."""
    flags = flags or FLAGS
    ids = [i for m in members for i in m[1]]
    rs = [r for m in members for r in m[2]]
    cells = set().union(*[m[3] for m in members])
    ground = set().union(*[m[4] for m in members])
    if True:
        if not lot:
            return None  # every square is shared with an overlapping building
        xs = [c[0] for c in lot]
        ys = [c[1] for c in lot]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        bx = [c[0] for c in cells]
        by = [c[1] for c in cells]
        if max(bx) - min(bx) >= MAX_SIDE or max(by) - min(by) >= MAX_SIDE:
            return None
        # A lot cut by the cell edge would be stamped half-built.
        if x0 <= 0 or y0 <= 0 or x1 >= 255 or y1 >= 255:
            return None
        if len(ground) < 4:
            return None  # a fragment, not a building
        room_names = [r["name"] for r in rs]
        families = Counter()
        for (x, y) in cells:
            for z in range(h["lo"], h["hi"] + 1):
                for t in tiles_at(x, y, z):
                    families[t.rsplit("_", 1)[0]] += 1
        outside = Counter()
        for (x, y) in lot:
            if (x, y) in cells:
                continue
            for z in range(h["lo"], h["hi"] + 1):
                for t in tiles_at(x, y, z):
                    outside[t.rsplit("_", 1)[0]] += 1
        # Wall signs hang on the building's outer squares too.
        for (x, y) in cells:
            for t in tiles_at(x, y, 0):
                if t.startswith("location_") and flags.get(t, "") in ("W", "N"):
                    outside[t.rsplit("_", 1)[0]] += 1
        kind = kind or classify(room_names, families, outside)
        # Front: nearest curb side with a door, else the door side.
        gx = [c[0] for c in ground] or bx
        gy = [c[1] for c in ground] or by
        gx0, gx1, gy0, gy1 = min(gx), max(gx), min(gy), max(gy)
        curb_d = {}
        for side, (dx, dy) in SIDES.items():
            best = 99
            span = range(gx0, gx1 + 1) if dx == 0 else range(gy0, gy1 + 1)
            for s in span:
                for d in range(1, 16):
                    pt = (s, gy0 - d if dy < 0 else gy1 + d) if dx == 0 else (gx0 - d if dx < 0 else gx1 + d, s)
                    if pt in curb:
                        best = min(best, d - 1)
                        break
            curb_d[side] = best
        doors = Counter()
        gz = min(r["z"] for r in rs)
        for x in range(gx0 - 1, gx1 + 2):
            for y in range(gy0 - 1, gy1 + 2):
                for t in tiles_at(x, y, gz):
                    if not t.startswith("fixtures_doors_") or "frames" in t:
                        continue
                    f = flags.get(t, "")
                    if f == "W":
                        a, b = (x, y) in ground, (x - 1, y) in ground
                        if a != b:
                            doors["W" if a else "E"] += 1
                    elif f == "N":
                        a, b = (x, y) in ground, (x, y - 1) in ground
                        if a != b:
                            doors["N" if a else "S"] += 1
                    elif t.startswith("fixtures_doors_garage") or "garage" in t:
                        pass
        # The driveway runs to the street: the lot side where street tiles
        # reach the lot's edge.
        drive = Counter()
        for (x, y) in lot:
            if (x, y) in cells or not any(t.startswith("blends_street") for t in tiles_at(x, y, 0)):
                continue
            if y == y0:
                drive["N"] += 1
            if y == y1:
                drive["S"] += 1
            if x == x0:
                drive["W"] += 1
            if x == x1:
                drive["E"] += 1
        street = min(curb_d, key=curb_d.get)
        if curb_d[street] < 99 and doors.get(street):
            front, rule = street, "curb+door"
        elif drive:
            front, rule = drive.most_common(1)[0][0], "drive"
        elif doors:
            front, rule = doors.most_common(1)[0][0], "door"
        elif curb_d[street] < 99:
            front, rule = street, "curb"
        else:
            front, rule = "?", "none"
        # Pack the squares of the lot, all levels, room ids made local.
        local = {rid: k for k, rid in enumerate(ids)}
        squares = []
        for (x, y) in sorted(lot):
            for z in range(h["lo"], h["hi"] + 1):
                vals = sq.get((x, y, z))
                if not vals:
                    continue
                rid = vals[0]
                lr = local.get(rid, -1) if rid != NONE else -1
                if rid != NONE and lr < 0:
                    continue  # another building's room square inside our lot reach
                squares.append([x - x0, y - y0, z, lr, [names[v] for v in vals[1:] if v < len(names)]])
        lost = lost_squares(ids, rs, sq, NONE)
        entry_rooms = [{"name": r["name"], "z": r["z"],
                        "rects": [[a - x0, b - y0, w, hh] for a, b, w, hh in r["rects"]],
                        "objects": [[t, ox - x0, oy - y0] for t, ox, oy in r["objects"]]} for r in rs]
        eid = f"{cx}_{cy}_{bi}"
        return {
            "id": eid, "cell": [cx, cy], "origin": [x0, y0],
            "kind": kind, "front": front, "front_from": rule,
            "curb_gap": curb_d.get(front, 99) if front != "?" else 99,
            "doors": dict(doors),
            "lot": [x1 - x0 + 1, y1 - y0 + 1],
            "building": [min(bx) - x0, min(by) - y0, max(bx) - min(bx) + 1, max(by) - min(by) + 1],
            "footprint": len(ground),
            "storeys": len({r["z"] for r in rs if r["z"] >= 0}),
            "lost_squares": lost,
            "rooms": Counter(room_names),
            "families": [f for f, _ in families.most_common(12)],
            "_bbox": [min(bx), min(by), max(bx) - min(bx) + 1, max(by) - min(by) + 1],
            "_rooms": entry_rooms, "_squares": squares,
        }


def lost_squares(ids, rs, sq, none) -> int:
    """Squares this building needs that the entry cannot hold: its room squares that
    carry no data or another building's room (vanilla drew two buildings over each
    other: a flat in a restaurant), and the squares just east and south of its rooms,
    where its own east and south walls stand, when another building's room holds
    them (a wall shared with the house next door). The entry packs only its own
    squares, so such a building stamped alone has floorless rooms or open walls;
    the cutters (vanilla_houses.py, vanilla_barns.py) take only lost_squares == 0."""
    mine = set(ids)
    own = set()
    for r in rs:
        for x, y, w, h in r["rects"]:
            own |= {(x + i, y + j, r["z"]) for i in range(w) for j in range(h)}
    lost = 0
    for x, y, z in own:
        vals = sq.get((x, y, z))
        if not vals or (vals[0] != none and vals[0] not in mine):
            lost += 1
    ring = {(x + dx, y + dy, z) for x, y, z in own for dx, dy in ((1, 0), (0, 1))} - own
    for key in ring:
        vals = sq.get(key)
        if vals and vals[0] != none and vals[0] not in mine:
            lost += 1
    return lost


FLAGS: dict = {}


def _init():
    global FLAGS
    FLAGS = p.load_flags()


def build() -> None:
    (OUT / "entries").mkdir(parents=True, exist_ok=True)
    cells = []
    for hp in p.VANILLA.glob("*.lotheader"):
        try:
            cells.append(tuple(map(int, hp.stem.split("_"))))
        except ValueError:
            pass
    t0 = time.time()
    index = []
    # SPRINGFIELD_PROCS caps the pool (the hub's limit is by use, not every core).
    procs = int(__import__("os").environ.get("SPRINGFIELD_PROCS") or 0) or None
    with ProcessPoolExecutor(max_workers=procs, initializer=_init) as ex:
        for n, entries in enumerate(ex.map(cut_cell, sorted(cells), chunksize=16)):
            for e in entries:
                body = {"rooms": e.pop("_rooms"), "squares": e.pop("_squares")}
                (OUT / "entries" / f"{e['id']}.json.gz").write_bytes(
                    gzip.compress(json.dumps(body, separators=(",", ":")).encode()))
                index.append(e)
            if n % 500 == 0:
                print(f"{n}/{len(cells)} cells, {len(index)} entries, {time.time() - t0:.0f}s", flush=True)
    (OUT / "index.json").write_text(json.dumps(index))
    print(f"wrote {len(index)} entries to {OUT}")


def summary() -> None:
    index = json.loads((OUT / "index.json").read_text())
    kinds = Counter(e["kind"] for e in index)
    print(len(index), "entries")
    print("kinds:", kinds.most_common(60))
    houses = [e for e in index if e["kind"] in ("house", "trailer")]
    print("house fronts:", Counter(e["front"] for e in houses))
    print("house front rule:", Counter(e["front_from"] for e in houses))
    for k in ("gas2go", "fossoil", "spiffos", "zippee", "pizzawhirled", "jayschicken", "pileocrepe",
              "greenes", "gigamart", "motel", "trailer", "barn"):
        es = [e for e in index if e["kind"] == k]
        print(f"  {k:12s} {len(es):4d} fronts {dict(Counter(e['front'] for e in es))}")


if __name__ == "__main__":
    if "--summary" in sys.argv:
        summary()
    else:
        build()
        summary()
