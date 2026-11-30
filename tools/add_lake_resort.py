"""Stamp vanilla-built lake sites into the Springfield lots: Fellows Lake Lodge & Marina, McDaniel Lake fish camp.

    py -3 -I tools/add_lake_resort.py --plan              lay them out, check them, draw each site's plan picture
    py -3 -I tools/add_lake_resort.py --write             write them into SPRINGFIELD_LOTS (backups first)
    py -3 -I tools/add_lake_resort.py --write --lots DIR  the same into another lots folder (tests)
    py -3 -I tools/add_lake_resort.py --check             read the written cells back and check them

Each site is data: one json per site, by default every tools/lake_*.json
(tools/lake_resort.json is Fellows Lake, tools/lake_mcdaniel.json the McDaniel
Lake fish camp). --site FILE (repeatable) picks the sites instead. The sites
of one run are the whole set: a --write with fewer sites puts the cells of the
ones left out back to their backups, as a moved site does. Sites are planned
first, checked against each other (no square claimed twice), then written one
after another in the order given; each keeps its own seed, so a site's cells
come out the same whatever other sites run with it. Every position in a site
is relative to its 'anchor' world tile. The sites are built only from vanilla
pieces:

* buildings are vanilla library entries (output/vanilla_library, written by
  tools/vanilla_library.py), each stamped with its lot exactly as vanilla drew
  it: the lodge (33_56_0, the vanilla hotel whose 6x7 wooden cabins 33_56_1-7
  and 32_56/32_57 stand round it in Kentucky), restaurant, bar and grill, camp
  store, shower house, pavilions, bait and tackle, boathouses and beach bar;
* the tiles of drives, car parks, tracks, sand and dock planks are the ones
  vanilla uses for them (see the json's notes);
* campsites are vanilla's own campsites (output/restamp/vanilla_camps.json,
  tools/vanilla_camps.py), set down whole;
* zones are vanilla zone types: ZombiesType (HotelRich, Restaurant, Bar,
  TrailerPark, Swimmer), ZoneStory Beach, TrailerPark, ParkingStall (car
  parks, and 'trailerpark' on the RV pads); chunk zombie density at
  vanilla's resort levels (2-4) is not written here: the rects are recorded
  in output/restamp/lake_resort_density.json (beside --written), which
  tools/zombie_density.py (step 12b), the one density writer, keeps as a floor;
* props (picnic tables, a fish-cleaning bench) are vanilla object tiles set
  on the ground as vanilla sets them, from the site's 'kits';
* a surface marked 'ramp' (a boat ramp) must run down to the water.

The terrain is kept: a stamp's water squares are never written, its lawn is
not laid on the lake, and where a vanilla square stood in water but lands on
ground (or the other way) the map's own ground tile stays under it. Stamps
that stand in the water (boathouses) 'snap' along one axis to the best fit.
The county road is never paved over or built on.

Generated buildings under any part of the resort are taken out (rooms,
building records, and their walls and roofs on every level above ground);
nothing below ground is touched, and a cell holding an sgf_ room under the
resort stops the run.

Idempotent. The first write of a cell copies it to the backup folder
(output/lot_backups/lake_resort/, --backup-dir), and output/restamp/
lake_resort_written.json records the hash of every cell written. Every later
run starts each cell again from that backup, so running twice gives the same
bytes; a cell that changed since this tool wrote it stops the run (--force
to start it from its backup anyway). Cells the site no longer reaches go back
to their backup. Zones go into objects.lua between '-- springfield-lake-resort'
markers, replaced on every run. Every written cell is read back and checked.

Run it on the metro lots after the cleanup steps (BUILD_PLAN.md section 8,
step 11b): clear_orphans would take the dock planks (roomless floor) and
restamp_city would restamp the cabins as houses.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import random
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402
import zone_block  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
SITE = TOOLS / "lake_resort.json"
SITE_GLOB = "lake_*.json"
LIB = ROOT / "output" / "vanilla_library"
CAMPS = ROOT / "output" / "restamp" / "vanilla_camps.json"
WRITTEN = ROOT / "output" / "restamp" / "lake_resort_written.json"
BACKUP = ROOT / "output" / "lot_backups" / "lake_resort"
PICTURE = ROOT / "output" / "metro" / "resort_plan.png"
CELL = 256
NONE = 0xFFFFFFFF
BEGIN = "  -- springfield-lake-resort"
END = "  -- /springfield-lake-resort"
WATER = "blends_natural_02_"
STREET = ("blends_street_01", "street_curbs", "floors_exterior_street", "street_trafficlines")
TREE = ("vegetation_trees", "e_", "jumbo_tree", "vegetation_foliage", "vegetation_ornamental", "f_bushes")
NATURAL = ("blends_natural_01", "blends_grassoverlays", "e_newgrass", "vegetation_groundcover", "d_plants", "f_")
BUILT = ("walls_", "roofs_", "fixtures_doors", "fixtures_windows", "floors_interior", "floor_carpet")
SIDES = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
# Vanilla campsites that are a tent pitch, not a shanty: only these families.
CAMP_FAMILIES = ("camping_01", "camping_02", "camping_04", "furniture_seating_outdoor_01", "boulders",
                 "appliances_cooking_01")


# ---------------------------------------------------------------- site and library

def load_site(path: Path = SITE) -> dict:
    site = json.loads(Path(path).read_text())
    for key in ("anchor", "buildings", "tiles"):
        if key not in site:
            raise SystemExit(f"{path}: no '{key}'")
    return site


def site_paths(chosen=None) -> list[Path]:
    """The given site files, else every tools/lake_*.json (sorted)."""
    paths = [Path(c) for c in chosen] if chosen else sorted(TOOLS.glob(SITE_GLOB))
    if not paths:
        raise SystemExit(f"no site files ({TOOLS / SITE_GLOB})")
    return paths


def load_sites(paths) -> list[dict]:
    sites = [load_site(p_) for p_ in paths]
    names = Counter(s.get("name", "") for s in sites)
    twice = [n for n, k in names.items() if k > 1]
    if twice:
        raise SystemExit(f"two sites share a name: {twice}")
    return sites


def as_sites(site) -> list[dict]:
    """One site dict or a list of them."""
    return [site] if isinstance(site, dict) else list(site)


def picture_for(site: dict) -> Path:
    """The site's plan picture: its 'picture' (a file name under output/metro), else resort_plan.png."""
    return PICTURE.with_name(site["picture"]) if site.get("picture") else PICTURE


class Library:
    """Vanilla library entries by id: index.json plus entries/<id>.json.gz."""

    def __init__(self, folder: Path = LIB):
        self.folder = Path(folder)
        index = self.folder / "index.json"
        if not index.exists():
            raise SystemExit(f"no vanilla library at {self.folder}: run tools/vanilla_library.py")
        self.index = {e["id"]: e for e in json.loads(index.read_text())}
        self._bodies: dict = {}

    def entry(self, eid: str) -> dict:
        if eid not in self.index:
            raise SystemExit(f"vanilla library has no entry {eid}")
        return self.index[eid]

    def body(self, eid: str) -> dict:
        if eid not in self._bodies:
            raw = (self.folder / "entries" / f"{eid}.json.gz").read_bytes()
            self._bodies[eid] = json.loads(gzip.decompress(raw))
        return self._bodies[eid]


def is_water(tiles) -> bool:
    return bool(tiles) and tiles[0].startswith(WATER)


def only_water(tiles) -> bool:
    return bool(tiles) and all(t.startswith(WATER) for t in tiles)


def is_street(tiles) -> bool:
    return any(t.startswith(STREET) for t in tiles)


def only_natural(tiles) -> bool:
    return bool(tiles) and all(t.startswith(NATURAL + (WATER,) + TREE) for t in tiles)


# ---------------------------------------------------------------- plan

class Stamp:
    def __init__(self, name: str, role: str, eid: str, entry: dict, body: dict, ox: int, oy: int):
        self.name, self.role, self.eid, self.entry, self.body = name, role, eid, entry, body
        self.ox, self.oy = ox, oy
        self.snapped = 0

    def squares(self, z: int | None = 0):
        """(X, Y, z, local room, tiles) in world tiles."""
        for x, y, zz, lr, tiles in self.body["squares"]:
            if z is None or zz == z:
                yield self.ox + x, self.oy + y, zz, lr, tiles

    def room_squares(self, z: int | None = 0) -> set:
        out = set()
        for r in self.body["rooms"]:
            if z is not None and r["z"] != z:
                continue
            for a, b, w, h in r["rects"]:
                out |= {(self.ox + a + i, self.oy + b + j) for i in range(w) for j in range(h)}
        return out

    def building_squares(self) -> set:
        """The ground floor's rooms and every z0 square with a wall, door or window on it."""
        out = self.room_squares(0)
        for X, Y, z, lr, tiles in self.squares(0):
            if any(t.startswith(BUILT[:4]) for t in tiles):
                out.add((X, Y))
        return out

    def lot_rect(self) -> tuple[int, int, int, int]:
        w, h = self.entry["lot"]
        return self.ox, self.oy, w, h


def rect_squares(rect) -> set:
    x, y, w, h = rect
    return {(x + i, y + j) for i in range(w) for j in range(h)}


def loop_squares(rect, width: int) -> set:
    x, y, w, h = rect
    outer = rect_squares(rect)
    inner = rect_squares((x + width, y + width, w - 2 * width, h - 2 * width))
    return outer - inner


class Plan:
    def __init__(self, site: dict):
        self.site = site
        self.ax, self.ay = site["anchor"]
        self.rng = random.Random(site.get("seed", 0))
        self.stamps: list[Stamp] = []
        self.surfaces: list[dict] = []      # {name, tile, squares, stalls?, vehicles?, rect}
        self.pads: list[dict] = []
        self.piers: list[dict] = []         # {name, squares (water), landing (land)}
        self.beach: set = set()
        self.props: list[dict] = []         # {name, kit, squares: [(X, Y, tiles)]}
        self.camps: list[tuple[int, int, dict]] = []
        self.zones: list[tuple[str, str, int, int, int, int]] = []
        self.density: list[tuple[tuple[int, int, int, int], int]] = []
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.groups: dict[str, list] = defaultdict(list)    # name -> world rects

    def w(self, dx, dy) -> tuple[int, int]:
        return self.ax + dx, self.ay + dy

    def wrect(self, r) -> tuple[int, int, int, int]:
        return self.ax + r[0], self.ay + r[1], r[2], r[3]

    def bounds(self) -> tuple[int, int, int, int]:
        b = self.site.get("bounds", [-20, -10, 900, 600])
        return self.wrect(b)

    def cells(self) -> list[tuple[int, int]]:
        x, y, w, h = self.bounds()
        return [(cx, cy) for cx in range(x // CELL, (x + w - 1) // CELL + 1)
                for cy in range(y // CELL, (y + h - 1) // CELL + 1)]

    def claimed(self) -> set:
        """Every ground square the resort writes on."""
        out = set()
        for s in self.stamps:
            out |= {(X, Y) for X, Y, z, lr, t in s.squares(0) if t}
        for s in self.surfaces + self.pads:
            out |= s["squares"]
        for pr in self.piers:
            out |= pr["squares"] | pr["landing"]
        out |= self.beach
        for pr in self.props:
            out |= {(X, Y) for X, Y, _ in pr["squares"]}
        for X, Y, tpl in self.camps:
            out |= {(X + a, Y + b) for a, b, _ in tpl["squares"]}
        return out


def make_plan(site: dict, lib: Library, terrain, camps: list | None = None) -> Plan:
    P = Plan(site)

    def add_stamp(name, role, eid, ox, oy, snap=None):
        e, b = lib.entry(eid), lib.body(eid)
        s = Stamp(name, role, eid, e, b, ox, oy)
        if snap:
            fit_snap(s, terrain, snap["dir"], int(snap.get("range", 12)))
        P.stamps.append(s)
        P.groups[name].append(s.lot_rect())
        return s

    for bspec in site["buildings"]:
        X, Y = P.w(*bspec["at"])
        add_stamp(bspec["name"], bspec.get("role", "other"), bspec["entry"], X, Y, bspec.get("snap"))
    for row in site.get("rows", []):
        for i, eid in enumerate(row["entries"]):
            e = lib.entry(eid)
            lw, lh = e["lot"]
            if e["front"] != row["front"]:
                P.warnings.append(f"{row['name']}: {eid} faces {e['front']}, the row faces {row['front']}")
            x = row["x0"] + i * row["pitch"] + max(0, (row["pitch"] - lw) // 2)
            y = row["line"] - lh + 1 if row["front"] == "S" else row["line"]
            X, Y = P.w(x, y)
            s = add_stamp(f"{row['name']} {i + 1}", row.get("role", "cabin"), eid, X, Y)
            P.groups[row["name"]].append(s.lot_rect())

    for sp in site.get("surfaces", []):
        if "loop" in sp:
            rect = P.wrect(sp["loop"])
            sq = loop_squares(rect, int(sp.get("width", 4)))
        else:
            rect = P.wrect(sp["rect"])
            sq = rect_squares(rect)
        surface = {"name": sp["name"], "tile": sp["tile"], "rect": rect, "squares": sq,
                   "stalls": sp.get("stalls"), "vehicles": sp.get("vehicles"), "loop": "loop" in sp}
        if "aisle" in sp:
            surface["aisle"] = int(sp["aisle"])
        if sp.get("ramp"):
            surface["ramp"] = True
        P.surfaces.append(surface)
        P.groups[sp["name"]].append(rect)

    pads = site.get("rv_pads")
    if pads:
        loop = next((s for s in P.surfaces if s["name"] == pads["loop"]), None)
        if loop is None:
            P.errors.append(f"rv_pads: no surface {pads['loop']}")
        else:
            lx, ly, lw, lh = loop["rect"]
            ring = next(s for s in site["surfaces"] if s["name"] == pads["loop"]).get("width", 4)
            L, W, pitch = pads["length"], pads["width"], pads["pitch"]
            for side in pads["sides"]:
                x = lx + ring if side == "W" else lx + lw - ring - L
                for y in range(ly + ring + 2, ly + lh - ring - W - 1, pitch):
                    rect = (x, y, L, W)
                    P.pads.append({"name": f"rv pad {side}{len(P.pads) + 1}", "tile": pads["tile"], "rect": rect,
                                   "squares": rect_squares(rect), "vehicles": pads.get("vehicles", "trailerpark")})

    for pr in site.get("piers", []):
        P.piers.append(lay_pier(P, pr, terrain))

    bs = site.get("beach")
    if bs:
        rect = P.wrect(bs["rect"])
        P.groups["beach"].append(rect)
        P.beach = beach_squares(rect, int(bs.get("depth", 20)), terrain)

    kits = site.get("kits", {})
    for spec in site.get("props", []):
        kit = kits.get(spec["kit"])
        if kit is None:
            P.errors.append(f"{spec['name']}: no kit '{spec['kit']}'")
            continue
        X0, Y0 = P.w(*spec["at"])
        squares = [(X0 + a, Y0 + b, list(ts)) for a, b, ts in kit]
        P.props.append({"name": spec["name"], "kit": spec["kit"], "squares": squares})
        P.groups[spec.get("group", spec["name"])].append(bbox({(X, Y) for X, Y, _ in squares}))

    # What is built so far; the checks and the campsites go round it.
    taken = set()
    for s in P.stamps:
        taken |= {(X, Y) for X, Y, z, lr, t in s.squares(0) if t}
    for s in P.surfaces + P.pads:
        taken |= s["squares"]
    for pr in P.piers:
        taken |= pr["squares"] | pr["landing"]
    for pr in P.props:
        taken |= {(X, Y) for X, Y, _ in pr["squares"]}

    cs = site.get("campsites")
    if cs:
        if camps is None:
            P.warnings.append(f"no campsite templates ({CAMPS} missing: run tools/vanilla_camps.py); campsites left out")
        else:
            P.camps = place_camps(P, cs, camps, terrain, taken)
            P.groups["campsites"].append(P.wrect(cs["rect"]))

    for z in site.get("zones", []):
        for rect in group_rects(P, z):
            P.zones.append((z["type"], z.get("name", ""), *rect))
    for sp in P.surfaces + P.pads:
        if sp.get("vehicles") is None:
            continue
        for rect in stall_rows(sp):
            P.zones.append(("ParkingStall", sp["vehicles"], *rect))
    for d in site.get("density", []):
        for rect in group_rects(P, d):
            P.density.append((rect, int(d["level"])))

    check_plan(P, terrain)
    return P


def group_rects(P: Plan, spec: dict) -> list:
    if "rect" in spec:
        return [P.wrect(spec["rect"])]
    rects = P.groups.get(spec["of"])
    if not rects:
        P.errors.append(f"zone or density refers to '{spec['of']}', which is not in the plan")
        return []
    xs0 = min(r[0] for r in rects)
    ys0 = min(r[1] for r in rects)
    xs1 = max(r[0] + r[2] for r in rects)
    ys1 = max(r[1] + r[3] for r in rects)
    return [(xs0, ys0, xs1 - xs0, ys1 - ys0)]


def stall_rows(sp: dict) -> list:
    """Vehicle zones for a car park: rows of 5-deep stalls with a 6-wide aisle
    between each pair of rows (vanilla draws its ParkingStall zones as such strips);
    a pad is one zone. 'aisle' sets the aisle width; 0 lays the strips side by
    side (pull-through trailer spaces)."""
    x, y, w, h = sp["rect"]
    if sp.get("stalls") is None:
        return [sp["rect"]]
    out = []
    vertical = sp["stalls"] in ("N", "S")
    span = h if vertical else w
    aisle = sp.get("aisle", 6)
    pos, k = 0, 0
    while pos + 5 <= span:
        out.append((x, y + pos, w, 5) if vertical else (x + pos, y, 5, h))
        pos += 5 if k % 2 == 0 else 5 + aisle
        k += 1
    return out


def fit_score(s: Stamp, terrain) -> tuple[int, int]:
    """(squares whose water/land matches the map, ground-floor building squares that
    would stand on the wrong one)."""
    good = bad = 0
    rooms = s.building_squares()
    for X, Y, z, lr, tiles in s.squares(0):
        if not tiles:
            continue
        src_w = is_water(tiles)
        tgt_w = terrain.water(X, Y)
        if src_w == tgt_w:
            good += 1
        elif (X, Y) in rooms and not src_w:
            bad += 1
    return good, bad


def fit_snap(s: Stamp, terrain, side: str, reach: int) -> None:
    dx, dy = SIDES[side]
    x0, y0 = s.ox, s.oy
    best = None
    for k in range(-reach, reach + 1):
        s.ox, s.oy = x0 + k * dx, y0 + k * dy
        good, bad = fit_score(s, terrain)
        key = (-bad, good, -abs(k))
        if best is None or key > best[0]:
            best = (key, k)
    k = best[1]
    s.ox, s.oy = x0 + k * dx, y0 + k * dy
    s.snapped = k


def lay_pier(P: Plan, spec: dict, terrain) -> dict:
    """A dock from the shore out over the water: from the root, walk the direction
    to the first water square; the planks start two squares before it (on the
    bank) and run 'out' squares over the water; finger piers every 'pitch'."""
    dx, dy = SIDES[spec["dir"]]
    rx, ry = P.w(*spec["root"])
    width = int(spec.get("width", 3))
    shore = None
    for k in range(0, 120):
        if terrain.water(rx + dx * k, ry + dy * k):
            shore = k
            break
    out = {"name": spec["name"], "squares": set(), "landing": set(), "shore": None}
    if shore is None:
        P.errors.append(f"{spec['name']}: no water within 120 squares of its root")
        return out
    out["shore"] = (rx + dx * shore, ry + dy * shore)
    px, py = (-dy, dx) if dx == 0 else (dy, dx)   # across the pier
    px, py = abs(px), abs(py)
    for k in range(max(0, shore - 2), shore + int(spec["out"])):
        for j in range(width):
            X, Y = rx + dx * k + px * j, ry + dy * k + py * j
            (out["squares"] if terrain.water(X, Y) else out["landing"]).add((X, Y))
    fl, pitch = int(spec.get("fingers", 0)), int(spec.get("pitch", 0))
    if fl and pitch:
        for k in range(shore + pitch, shore + int(spec["out"]) - 1, pitch):
            for side in (-1, 1):
                for f in range(1, fl + 1):
                    off = (-f) if side < 0 else (width - 1 + f)
                    X, Y = rx + dx * k + px * off, ry + dy * k + py * off
                    if terrain.water(X, Y):
                        out["squares"].add((X, Y))
    P.groups[spec["name"]].append(bbox(out["squares"] | out["landing"]))
    return out


def bbox(squares) -> tuple[int, int, int, int]:
    if not squares:
        return (0, 0, 0, 0)
    xs = [a for a, b in squares]
    ys = [b for a, b in squares]
    return min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1


def beach_squares(rect, depth: int, terrain) -> set:
    """Land squares of the rect within 'depth' squares of the water (a breadth-first
    walk from the shore)."""
    sq = rect_squares(rect)
    land = {c for c in sq if not terrain.water(*c) and not terrain.street(*c)}
    front = [c for c in land if any(terrain.water(c[0] + a, c[1] + b) for a, b in SIDES.values())]
    dist = {c: 0 for c in front}
    while front:
        nxt = []
        for x, y in front:
            for a, b in SIDES.values():
                n = (x + a, y + b)
                if n in land and n not in dist and dist[(x, y)] + 1 < depth:
                    dist[n] = dist[(x, y)] + 1
                    nxt.append(n)
        front = nxt
    return set(dist)


def camp_templates(camps: list, max_side: int, need=None) -> list:
    """Vanilla campsites that are a pitch: tent, table and fire families only, with
    a picnic table or (with 'need') one of the needed tiles, e.g. a tent or fire."""
    out = []
    for c in camps:
        w, h = c["size"]
        if w > max_side or h > max_side:
            continue
        tiles = [t for _, _, ts in c["squares"] for t in ts]
        if not tiles or not all(t.startswith(CAMP_FAMILIES) for t in tiles):
            continue
        if not any(t.startswith("camping_01") for t in tiles):
            continue
        if need and not set(tiles) & set(need):
            continue
        out.append(c)
    return out


def place_camps(P: Plan, spec: dict, camps: list, terrain, taken: set) -> list:
    pool = camp_templates(camps, int(spec.get("max_side", 7)), spec.get("need"))
    if not pool:
        P.warnings.append("no vanilla campsite template fits; campsites left out")
        return []
    x, y, w, h = P.wrect(spec["rect"])
    pitch = int(spec["pitch"])
    placed = []
    for j in range(y, y + h, pitch):
        for i in range(x, x + w, pitch):
            if len(placed) >= int(spec.get("max", 99)):
                return placed
            tpl = pool[P.rng.randrange(len(pool))]
            sq = {(i + a, j + b) for a, b, _ in tpl["squares"]}
            ring = {(a + u, b + v) for a, b in sq for u in (-1, 0, 1) for v in (-1, 0, 1)}
            if ring & taken or any(terrain.water(*c) or terrain.street(*c) for c in ring):
                continue
            if not all(x <= a < x + w and y <= b < y + h for a, b in sq):
                continue
            placed.append((i, j, tpl))
            taken |= ring
    return placed


def check_plan(P: Plan, terrain) -> None:
    """Errors stop a write: a building on the water or on the county road, two
    stamps on one square, a surface over a building, anything outside the bounds."""
    bx, by, bw, bh = P.bounds()
    owner: dict = {}
    for s in P.stamps:
        _, bad = fit_score(s, terrain)
        if bad:
            P.errors.append(f"{s.name} ({s.eid}): {bad} ground-floor building squares on the water")
        built = s.building_squares()
        roads = sum(1 for c in built if terrain.street(*c))
        if roads:
            P.errors.append(f"{s.name} ({s.eid}): {roads} building squares on a street")
        for X, Y, z, lr, t in s.squares(0):
            if not t or only_water(t):
                continue
            if not (bx <= X < bx + bw and by <= Y < by + bh):
                P.errors.append(f"{s.name}: outside the site bounds at {X},{Y}")
                break
            if (X, Y) in owner and owner[(X, Y)] is not s:
                P.errors.append(f"{s.name} overlaps {owner[(X, Y)].name} at {X},{Y}")
                break
            owner[(X, Y)] = s
    built = set()
    for s in P.stamps:
        built |= s.building_squares()
    for sp in P.surfaces + P.pads:
        hit = sp["squares"] & built
        if hit:
            P.errors.append(f"{sp['name']} runs over a building at {sorted(hit)[0]}")
        wet = sum(1 for c in sp["squares"] if terrain.water(*c))
        if wet:
            P.warnings.append(f"{sp['name']}: {wet} squares on the water are left as water")
    for pr in P.piers:
        hit = (pr["squares"] | pr["landing"]) & built
        if hit:
            P.errors.append(f"{pr['name']} runs into a building at {sorted(hit)[0]}")
    for sp in P.surfaces:
        if sp.get("ramp"):
            dry = {c for c in sp["squares"] if not terrain.water(*c)}
            wet_edge = any(terrain.water(X + a, Y + b) for X, Y in dry for a, b in SIDES.values())
            if not dry or not wet_edge:
                P.errors.append(f"{sp['name']}: a ramp that does not reach the water")
    decks = set()
    for pr in P.piers:
        decks |= pr["squares"]
    used: dict = {}
    for pr in P.props:
        for X, Y, _ in pr["squares"]:
            if (X, Y) in built:
                P.errors.append(f"{pr['name']}: on a building at {X},{Y}")
                break
            if terrain.water(X, Y) and (X, Y) not in decks:
                P.errors.append(f"{pr['name']}: on the water at {X},{Y}")
                break
            if terrain.street(X, Y):
                P.errors.append(f"{pr['name']}: on a street at {X},{Y}")
                break
            if (X, Y) in used:
                P.errors.append(f"{pr['name']} overlaps {used[(X, Y)]} at {X},{Y}")
                break
            if not (bx <= X < bx + bw and by <= Y < by + bh):
                P.errors.append(f"{pr['name']}: outside the site bounds at {X},{Y}")
                break
            used[(X, Y)] = pr["name"]


# ---------------------------------------------------------------- terrain

class BitmapTerrain:
    """Water, streets and trees from the KnoxMap project's bitmaps (read only):
    what the compile will draw. Used by --plan before there are lots."""

    PAVED = {(150, 150, 150), (100, 100, 100), (165, 160, 140), (80, 80, 80), (120, 120, 120),
             (170, 160, 130), (110, 100, 100), (130, 120, 120)}

    def __init__(self, box: tuple[int, int, int, int], project: Path | None = None):
        import numpy as np
        project = Path(project or lots_target.knox_project())
        name = project.name
        ox, oy = lots_target.project_origin()
        x, y, w, h = box
        self.x0, self.y0, self.w, self.h = x, y, w, h
        g = read_bmp(project / f"{name}.bmp", x - ox, y - oy, w, h)
        v = read_bmp(project / f"{name}_veg.bmp", x - ox, y - oy, w, h)
        self.ground = g
        self._water = (g[:, :, 0] == 0) & (g[:, :, 1] == 138) & (g[:, :, 2] == 255)
        key = g[:, :, 0].astype("int32") * 65536 + g[:, :, 1].astype("int32") * 256 + g[:, :, 2]
        paved = np.zeros(key.shape, bool)
        for r, gg, b in self.PAVED:
            paved |= key == r * 65536 + gg * 256 + b
        self._street = paved
        self._tree = (v[:, :, 0] >= 64) & (v[:, :, 1] == 0) & (v[:, :, 2] == 0)

    def _at(self, arr, X, Y) -> bool:
        i, j = Y - self.y0, X - self.x0
        if 0 <= i < self.h and 0 <= j < self.w:
            return bool(arr[i, j])
        return False

    def water(self, X, Y) -> bool:
        return self._at(self._water, X, Y)

    def street(self, X, Y) -> bool:
        return self._at(self._street, X, Y)

    def tree(self, X, Y) -> bool:
        return self._at(self._tree, X, Y)


def read_bmp(path: Path, x0: int, y0: int, w: int, h: int):
    """A window of a 24-bit bottom-up BMP as (h, w, 3) RGB; outside the picture is black."""
    import struct

    import numpy as np
    out = np.zeros((h, w, 3), np.uint8)
    with open(path, "rb") as f:
        head = f.read(64)
        off = struct.unpack_from("<I", head, 10)[0]
        W, H = struct.unpack_from("<ii", head, 18)
        bpp = struct.unpack_from("<H", head, 28)[0] // 8
        if bpp != 3:
            raise SystemExit(f"{path}: {bpp * 8}-bit, expected 24")
        stride = (W * 3 + 3) & ~3
        a0, a1 = max(0, x0), min(W, x0 + w)
        if a0 >= a1:
            return out
        for y in range(max(0, y0), min(H, y0 + h)):
            f.seek(off + (H - 1 - y) * stride + a0 * 3)
            row = np.frombuffer(f.read((a1 - a0) * 3), np.uint8).reshape(-1, 3)
            out[y - y0, a0 - x0:a1 - x0] = row[:, ::-1]
    return out


class LotRegion:
    """Any rectangle of lot cells, addressed in world tiles (restamp_lots.Edits
    works on it unchanged: .cells, .at, .base). Each cell is read from
    sources[ck] when given (its backup), else from the folder."""

    def __init__(self, folder: Path, cells, sources: dict | None = None):
        self.folder = Path(folder)
        self.cells = {}
        self.missing = []
        for ck in cells:
            src = (sources or {}).get(ck, self.folder)
            hp = Path(src) / f"{ck[0]}_{ck[1]}.lotheader"
            if not hp.exists():
                self.missing.append(ck)
                continue
            h = p.read_header(hp)
            sq = p.read_pack(Path(src) / f"world_{ck[0]}_{ck[1]}.lotpack", h["lo"], h["hi"])
            version = sq.pop("__version__")
            self.cells[ck] = {"h": h, "sq": sq, "version": version, "names": h["names"]}

    def at(self, X: int, Y: int):
        return (X // CELL, Y // CELL), (X % CELL, Y % CELL)

    def base(self, ck) -> tuple[int, int]:
        return ck[0] * CELL, ck[1] * CELL

    def tiles(self, X: int, Y: int, z: int = 0) -> list[str]:
        ck, (x, y) = self.at(X, Y)
        c = self.cells.get(ck)
        if not c:
            return []
        v = c["sq"].get((x, y, z))
        return [c["names"][i] for i in v[1:] if i < len(c["names"])] if v else []

    def room(self, X: int, Y: int, z: int = 0):
        ck, (x, y) = self.at(X, Y)
        c = self.cells.get(ck)
        v = c["sq"].get((x, y, z)) if c else None
        return v[0] if v and v[0] != NONE else None


class LotTerrain:
    def __init__(self, R: LotRegion):
        self.R = R

    def water(self, X, Y) -> bool:
        return is_water(self.R.tiles(X, Y))

    def street(self, X, Y) -> bool:
        return is_street(self.R.tiles(X, Y))

    def tree(self, X, Y) -> bool:
        return any(t.startswith(TREE) for t in self.R.tiles(X, Y))


# ---------------------------------------------------------------- apply

def edits_for(R: LotRegion):
    import restamp_lots as rl
    return rl.Edits(R)


def ground_of(R: LotRegion, E, X, Y) -> str:
    """The map's own ground tile under a square (its first tile when that is
    natural ground), else the cell's lawn."""
    t = R.tiles(X, Y)
    if t and t[0].startswith(("blends_natural_01", WATER)):
        return t[0]
    ck, _ = R.at(X, Y)
    return R.cells[ck]["names"][E.ground(ck)]


def stamp(E, R: LotRegion, s: Stamp, stats: Counter) -> None:
    """restamp_lots.Edits.stamp for a region of any size, with the terrain rules:
    a vanilla water square is never written; vanilla lawn is not laid on the
    lake; a built square keeps the map's own ground under it where vanilla's
    ground (water or land) does not match; county road squares are left alone;
    nothing below ground."""
    b = s.body
    room_at = {}
    for r in b["rooms"]:
        if r["z"] < 0:
            continue
        pieces = defaultdict(list)
        for a, c, w, hh in r["rects"]:
            X0, Y0 = s.ox + a, s.oy + c
            for ck in R.cells:
                bx, by = R.base(ck)
                ix0, iy0 = max(X0, bx), max(Y0, by)
                ix1, iy1 = min(X0 + w, bx + CELL), min(Y0 + hh, by + CELL)
                if ix0 < ix1 and iy0 < iy1:
                    pieces[ck].append((ix0 - bx, iy0 - by, ix1 - ix0, iy1 - iy0))
        for ck, rects in pieces.items():
            bx, by = R.base(ck)
            objs = [(t, s.ox + a - bx, s.oy + c - by) for t, a, c in r.get("objects", [])
                    if 0 <= s.ox + a - bx < CELL and 0 <= s.oy + c - by < CELL]
            h = R.cells[ck]["h"]
            rid = len(h["rooms"]) + len(E.new_rooms[ck])
            E.new_rooms[ck].append({"name": r["name"], "z": r["z"], "rects": rects, "objects": objs})
            for x, y, w, hh in rects:
                for i in range(w):
                    for j in range(hh):
                        room_at[(bx + x + i, by + y + j, r["z"])] = rid
            key = ("resort", s.name)
            bl = E.new_buildings[ck]
            if not bl or bl[-1][0] != key:
                bl.append((key, []))
            bl[-1][1].append(rid)
            E.changed.add(ck)
    for X, Y, z, lr, tiles in s.squares(None):
        if z < 0 or not tiles:
            continue
        ck, _ = R.at(X, Y)
        if ck not in R.cells:
            stats["stamp_squares_off_map"] += 1
            continue
        if only_water(tiles):
            continue
        if z == 0:
            target = R.tiles(X, Y)
            tgt_w = is_water(target)
            room = room_at.get((X, Y, z))
            if is_street(target) and room is None:
                stats["kept_street"] += 1
                continue
            if tgt_w and room is None and only_natural(tiles):
                stats["kept_water"] += 1
                continue
            if is_water(tiles) and not tgt_w:
                tiles = [ground_of(R, E, X, Y)] + [t for t in tiles[1:] if not t.startswith(WATER)]
            elif tgt_w and not is_water(tiles) and tiles[0].startswith("blends_natural_01"):
                tiles = [target[0]] + tiles[1:]
        E.put(X, Y, z, room_at.get((X, Y, z), NONE), tiles)
        stats["stamp_squares"] += 1


def drop_generated(E, R: LotRegion, claimed: set, stats: Counter, errors: list) -> list:
    """A check, no longer a demolition: every generated building with a room on a
    claimed square is an error (the build keeps the site clear, feature_sites.py),
    and nothing is written. Returns [] (nothing is taken down)."""
    for ck, c in R.cells.items():
        h = c["h"]
        bx, by = R.base(ck)
        for bi, ids in enumerate(h["buildings"]):
            rooms = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
            foot = set()
            for r in rooms:
                if r["z"] < 0:
                    continue
                foot |= {(bx + x, by + y) for x, y in p.cells_of(r["rects"])}
            if not foot & claimed:
                continue
            # The build keeps the site clear (tools/feature_sites.py, knoxbuild keep_clear):
            # a building here is a hole in that, to fix there, never one to take down here.
            errors.append(f"cell {ck[0]}_{ck[1]} building {bi} ({sorted({r['name'] for r in rooms})[:4]}) "
                          f"stands on the site: the build did not keep it clear (feature_sites.py)")
    return []


def paint(E, R: LotRegion, squares, tiles: list[str], rng: random.Random, skip: set, stats: Counter, key: str):
    for X, Y in sorted(squares):
        ck, _ = R.at(X, Y)
        if ck not in R.cells or (X, Y) in skip:
            continue
        t = R.tiles(X, Y)
        if is_water(t) or is_street(t):
            continue
        E.put(X, Y, 0, NONE, [rng.choice(tiles)])
        for z in range(1, R.cells[ck]["h"]["hi"] + 1):
            if R.tiles(X, Y, z):
                E.clear(X, Y, z)
        stats[key] += 1


def apply(P: Plan, R: LotRegion) -> tuple[Counter, list, set]:
    E = edits_for(R)
    stats = Counter()
    T = P.site["tiles"]
    rng = random.Random(P.site.get("seed", 0))
    claimed = P.claimed()
    errors: list[str] = []
    dropped = drop_generated(E, R, claimed, stats, errors)
    # Anything left standing on a stamp's lot above the ground (a roof over a
    # yard, a loose wall) goes before the stamp.
    for s in P.stamps:
        for X, Y, z, lr, t in s.squares(0):
            if not t or only_water(t):
                continue
            ck, _ = R.at(X, Y)
            if ck not in R.cells:
                continue
            for zz in range(1, R.cells[ck]["h"]["hi"] + 1):
                if R.tiles(X, Y, zz) and R.room(X, Y, zz) is None:
                    E.clear(X, Y, zz)
    for s in P.stamps:
        stamp(E, R, s, stats)
        stats["buildings_stamped"] += 1
    built = set()
    for s in P.stamps:
        built |= s.building_squares()
    for sp in P.surfaces + P.pads:
        paint(E, R, sp["squares"], T[sp["tile"]], rng, built, stats, "surface_squares")
    plank, wear = T["plank"], T.get("plank_wear")
    for pr in P.piers:
        for X, Y in sorted(pr["squares"] | pr["landing"]):
            ck, _ = R.at(X, Y)
            if ck not in R.cells or (X, Y) in built:
                continue
            edge = any((X + a, Y + b) not in pr["squares"] | pr["landing"] for a, b in SIDES.values())
            E.put(X, Y, 0, NONE, [plank] + ([wear] if wear and edge and rng.random() < 0.5 else []))
            stats["dock_squares"] += 1
    sand = T["sand"]
    for X, Y in sorted(P.beach):
        ck, _ = R.at(X, Y)
        if ck not in R.cells or (X, Y) in built or (X, Y) in claimed - P.beach:
            continue
        t = R.tiles(X, Y)
        if not t or is_water(t) or is_street(t) or not t[0].startswith("blends_natural_01"):
            continue
        rest = [q for q in t[1:] if q.startswith(WATER)]       # keep the shore blend
        E.put(X, Y, 0, NONE, [rng.choice(sand)] + rest)
        stats["sand_squares"] += 1
    for X0, Y0, tpl in P.camps:
        for a, b, ts in tpl["squares"]:
            X, Y = X0 + a, Y0 + b
            ck, _ = R.at(X, Y)
            if ck not in R.cells:
                continue
            t = R.tiles(X, Y)
            ground = [q for q in t if q.startswith(("blends_natural_01", "blends_grassoverlays"))] \
                or [ground_of(R, E, X, Y)]
            E.put(X, Y, 0, NONE, ground + list(ts))
            stats["campsite_squares"] += 1
        stats["campsites"] += 1
    for pr in P.props:
        for X, Y, ts in pr["squares"]:
            ck, _ = R.at(X, Y)
            if ck not in R.cells:
                continue
            # The floor stays (ground, its grass overlays, a painted track or
            # dock planks); whatever stood there (a bush, a tree) goes.
            t = R.tiles(X, Y)
            floor = [q for q in t if q.startswith(("blends_", "floors_", "overlay_grime_floor"))] \
                or [ground_of(R, E, X, Y)]
            E.put(X, Y, 0, NONE, floor + list(ts))
            stats["prop_squares"] += 1
        stats["props"] += 1
    # Density is not written here: zombie_density (step 12b) is its one writer and takes
    # P.density from lake_resort_density.json as a floor (full post run 2026-11-22: the
    # ledger refused this step for writing it).
    stats.update(E.finish())
    return stats, errors, set(E.changed)


# ---------------------------------------------------------------- zones

def zone_lines(P: Plan) -> list[str]:
    out = []
    for kind, name, x, y, w, h in P.zones:
        if w <= 0 or h <= 0:
            continue
        out.append(f'  {{ name = "{name}", type = "{kind}", x = {x}, y = {y}, z = 0, width = {w}, height = {h} }}')
    return out


def splice(path: Path, lines: list[str]) -> None:
    """Our block in objects.lua, replaced on every run (tools/zone_block.py)."""
    zone_block.splice(path, BEGIN, END, lines)


# ---------------------------------------------------------------- write, check

def cell_names(ck) -> tuple[str, str]:
    return f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"


def cell_sha(folder: Path, ck) -> str | None:
    hn, pn = cell_names(ck)
    if not (folder / hn).exists():
        return None
    d = hashlib.sha256()
    for n in (hn, pn):
        d.update((folder / n).read_bytes())
    return d.hexdigest()


def load_written(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def backup_first_touch(folder: Path, backup_dir: Path, ck) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    for name in cell_names(ck):
        target = backup_dir / name
        if target.exists() or not (folder / name).exists():
            continue
        tmp = target.with_name(target.name + ".part")
        shutil.copy2(folder / name, tmp)
        tmp.replace(target)


def density_path(written_path: Path) -> Path:
    """Where write() records its density rects: beside the hash record
    (output/restamp/lake_resort_density.json by default)."""
    return Path(written_path).with_name("lake_resort_density.json")


def verify_resort(folder: Path, P, cells) -> list[str]:
    """Each stamped room is in the header with its name, and each of its squares
    in the pack points at a room of that name; plus restamp_lots.verify_cell.
    P is one plan or a list of them."""
    import restamp_lots as rl
    problems = []
    for ck in cells:
        if (folder / cell_names(ck)[0]).exists():
            problems += [f"{ck[0]}_{ck[1]}: {m}" for m in rl.verify_cell(folder, *ck)]
    R = LotRegion(folder, cells)
    plans = P if isinstance(P, (list, tuple)) else [P]
    for s in (s for Q in plans for s in Q.stamps):
        for r in s.body["rooms"]:
            if r["z"] < 0:
                continue
            for a, b, w, h in r["rects"]:
                X, Y = s.ox + a, s.oy + b
                ck, (x, y) = R.at(X, Y)
                c = R.cells.get(ck)
                if not c:
                    continue
                v = c["sq"].get((x, y, r["z"]))
                rid = v[0] if v else None
                if rid is None or rid == NONE or rid >= len(c["h"]["rooms"]) or c["h"]["rooms"][rid]["name"] != r["name"]:
                    problems.append(f"{s.name}: room {r['name']} z{r['z']} not found at {X},{Y}")
                    break
    return problems


def cross_site_errors(plans: list) -> list[str]:
    """Two sites may share cells but never a square."""
    errors = []
    claimed = [Q.claimed() for Q in plans]
    for i in range(len(plans)):
        for j in range(i + 1, len(plans)):
            hit = claimed[i] & claimed[j]
            if hit:
                errors.append(f"{plans[i].site['name']} and {plans[j].site['name']} both claim "
                              f"{len(hit)} squares, first {sorted(hit)[0]}")
    return errors


def write(site, lib: Library, lots: Path, backup_dir: Path, written_path: Path, force: bool = False,
          camps: list | None = None) -> dict:
    """Plan the sites on the lots themselves and write them (see the module notes).
    site is one site dict or a list of them: the whole set this run leaves in the lots."""
    sites = as_sites(site)
    probes = [Plan(s) for s in sites]
    lots = lots_target.guard(lots, "lots folder")
    if any(P.errors for P in probes):
        raise SystemExit("plan has errors, nothing written:\n  " + "\n  ".join(e for P in probes for e in P.errors))
    cells = sorted({ck for P in probes for ck in P.cells()})
    if lots_target.is_metro() and lots / "map.info" in list(lots.glob("map.info")):
        outside = [ck for ck in cells if not lots_target.in_region_cell(*ck)]
        if outside:
            raise SystemExit(f"site cells outside the metro region: {outside}")
    written = load_written(written_path)
    sources = {}
    for key, sha in written.items():
        ck = tuple(int(v) for v in key.split("_"))
        now = cell_sha(lots, ck)
        if now != sha and not force:
            raise SystemExit(f"cell {key} changed since add_lake_resort wrote it; restore it or pass --force")
        if not (backup_dir / cell_names(ck)[0]).exists():
            raise SystemExit(f"cell {key} was written but has no backup in {backup_dir}")
        sources[ck] = backup_dir
    R = LotRegion(lots, sorted(set(cells) | set(sources)), sources)
    if any(ck in cells for ck in R.missing):
        missing = [f"{a}_{b}" for a, b in R.missing if (a, b) in cells]
        raise SystemExit(f"lot cells missing in {lots}: {' '.join(missing)}")
    T = LotTerrain(R)
    # The plans were made on some terrain; the lots decide. Re-plan on them,
    # every site before any is written.
    plans = [make_plan(s, lib, T, camps) for s in sites]
    errs = [f"{Q.site['name']}: {e}" if len(plans) > 1 else e for Q in plans for e in Q.errors]
    if errs:
        raise SystemExit("plan on the lots has errors, nothing written:\n  " + "\n  ".join(errs))
    errs = cross_site_errors(plans)
    if errs:
        raise SystemExit("sites overlap, nothing written:\n  " + "\n  ".join(errs))
    stats, changed = Counter(), set()
    for Q in plans:
        st, errors, ch = apply(Q, R)
        if errors:
            raise SystemExit("not written:\n  " + "\n  ".join(errors))
        stats.update(st)
        changed |= ch
    # Every changed cell is written; a cell written last time but not reached
    # now is written back exactly as its backup holds it.
    touched = sorted(changed | set(sources))
    out_written = {}
    for ck in touched:
        key = f"{ck[0]}_{ck[1]}"
        backup_first_touch(lots, backup_dir, ck)
        if ck not in changed:
            for name in cell_names(ck):
                shutil.copy2(backup_dir / name, lots / name)
            continue
        c = R.cells[ck]
        hn, pn = cell_names(ck)
        p.save_bytes(lots / hn, p.write_header(c["h"]))
        p.write_pack(lots / pn, c["version"], c["h"]["lo"], c["h"]["hi"], c["sq"])
        out_written[key] = cell_sha(lots, ck)
    written_path.parent.mkdir(parents=True, exist_ok=True)
    written_path.write_text(json.dumps(out_written, indent=1, sort_keys=True))
    # The density rects as planned (world tiles), for tools/zombie_density.py, which
    # sets every chunk's density late in the post steps and keeps these as a floor.
    density_path(written_path).write_text(json.dumps(
        {"rects": [{"site": Q.site["name"], "rect": list(rect), "level": level}
                   for Q in plans for rect, level in Q.density]}, indent=1))
    problems = verify_resort(lots, plans, sorted(touched))
    objects = lots / "objects.lua"
    zones = "skipped (no objects.lua)"
    if objects.exists():
        splice(objects, [line for Q in plans for line in zone_lines(Q)])
        zones = f"{sum(len(Q.zones) for Q in plans)} zones"
    return {"cells": sorted(out_written), "stats": dict(stats), "problems": problems, "zones": zones,
            "plan": plans[0], "plans": plans}


# ---------------------------------------------------------------- picture

def preview_crop(box, project: Path | None = None):
    """The KnoxMap preview over a world box, read a strip of rows at a time and
    stopping at the box's last row (small_preview's own decoder, no cache)."""
    from PIL import Image
    project = Path(project or lots_target.knox_project())
    path = project / f"{project.name}_preview.png"
    spec = importlib.util.spec_from_file_location(
        "small_preview", lots_target.KNOX / "tools" / "small_preview.py")
    sp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sp)
    ox, oy = lots_target.project_origin()
    x, y, w, h = box
    px0, py0 = x - ox, y - oy
    head = sp._header(str(path))
    if head is None:
        return None
    W, H, colour, extra = head
    stride = 1 + W * sp.CHANNELS[colour]
    out = Image.new("RGB", (w, h))
    pending, prev, top = bytearray(), None, 0
    per = 256
    for piece in sp._idat_stream(str(path)):
        pending += piece
        while top < H and len(pending) >= min(per, H - top) * stride:
            n = min(per, H - top)
            strip = sp._decode_rows(W, colour, extra, prev, bytes(pending[:n * stride]), n)
            del pending[:n * stride]
            prev = strip.crop((0, n - 1, W, n)).tobytes()
            if top + n > py0 and top < py0 + h:
                part = sp._rgb(strip).crop((px0, 0, px0 + w, n))
                out.paste(part, (0, top - py0))
            top += n
        if top >= py0 + h:
            return out
    return out


ROLE_COLORS = {"lodge": (200, 60, 60), "restaurant": (230, 140, 40), "bar": (200, 90, 160),
               "cabin": (150, 95, 50), "camp": (60, 150, 60), "marina": (40, 90, 200), "beach": (240, 210, 120),
               "store": (230, 140, 40), "bait": (40, 90, 200), "other": (120, 120, 120)}
TILE_COLORS = {"asphalt": (70, 70, 70), "dirt": (140, 100, 60), "path": (180, 150, 100),
               "gravel": (175, 165, 140), "concrete": (205, 205, 200), "deck": (160, 110, 60)}


def draw(P: Plan, terrain, path: Path, scale: int = 2, background=None) -> None:
    from PIL import Image, ImageDraw
    bx, by, bw, bh = P.bounds()
    if background is None:
        img = Image.new("RGB", (bw, bh), (88, 100, 40))
        px = img.load()
        for j in range(bh):
            for i in range(bw):
                if terrain.water(bx + i, by + j):
                    px[i, j] = (40, 120, 220)
                elif terrain.street(bx + i, by + j):
                    px[i, j] = (150, 150, 150)
                elif terrain.tree(bx + i, by + j):
                    px[i, j] = (50, 65, 25)
    else:
        img = background.copy()
    img = img.resize((bw * scale, bh * scale), Image.NEAREST).convert("RGBA")
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)

    def sq(X, Y, col, a=255):
        x, y = (X - bx) * scale, (Y - by) * scale
        d.rectangle([x, y, x + scale - 1, y + scale - 1], fill=col + (a,))

    for X, Y in P.beach:
        sq(X, Y, (235, 215, 150), 200)
    for s in P.surfaces + P.pads:
        for X, Y in s["squares"]:
            sq(X, Y, TILE_COLORS.get(s["tile"], (100, 100, 100)), 230)
    for pr in P.piers:
        for X, Y in pr["squares"] | pr["landing"]:
            sq(X, Y, (160, 110, 60))
    for X0, Y0, tpl in P.camps:
        for a, b, _ in tpl["squares"]:
            sq(X0 + a, Y0 + b, (255, 255, 255), 220)
    for pr in P.props:
        for X, Y, _ in pr["squares"]:
            sq(X, Y, (255, 80, 200), 240)
    for s in P.stamps:
        col = ROLE_COLORS.get(s.role, ROLE_COLORS["other"])
        x, y, w, h = s.lot_rect()
        d.rectangle([(x - bx) * scale, (y - by) * scale, (x + w - bx) * scale - 1, (y + h - by) * scale - 1],
                    outline=col + (255,))
        for X, Y in s.building_squares():
            sq(X, Y, col, 240)
    for kind, name, x, y, w, h in P.zones:
        if kind == "ParkingStall":
            d.rectangle([(x - bx) * scale, (y - by) * scale, (x + w - bx) * scale - 1, (y + h - by) * scale - 1],
                        outline=(255, 255, 0, 160))
    img = Image.alpha_composite(img, over)
    d = ImageDraw.Draw(img)
    for s in P.stamps:
        if s.role == "cabin" and not s.name.endswith(" 1"):
            continue
        x, y, w, h = s.lot_rect()
        label = s.name.rsplit(" ", 1)[0] if s.role == "cabin" else s.name
        d.text(((x - bx) * scale + 2, (y - by) * scale + 2), label, fill=(255, 255, 255, 255))
    for pr in P.piers:
        if pr["squares"]:
            x, y, w, h = bbox(pr["squares"])
            d.text(((x + w - bx) * scale + 3, (y + h // 2 - by) * scale), pr["name"], fill=(255, 255, 255, 255))
    d.text((6, 6), f"{P.site['name']}  (world {bx},{by}; 1 tile = {scale} px)", fill=(255, 255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path)


def report(P: Plan) -> dict:
    roles = Counter(s.role for s in P.stamps)
    rooms = Counter()
    for s in P.stamps:
        rooms.update(r["name"] for r in s.body["rooms"])
    beds = sum(1 for s in P.stamps for r in s.body["rooms"] if r["name"] in ("motelroom", "motelroomoccupied", "bedroom"))
    shore = len({sq for pr in P.piers for sq in pr["squares"]})
    bx, by, bw, bh = P.bounds()
    return {
        "site": P.site["name"], "bounds_world": [bx, by, bw, bh], "cells": [f"{a}_{b}" for a, b in P.cells()],
        "buildings": [{"name": s.name, "entry": s.eid, "kind": s.entry["kind"], "at": [s.ox, s.oy],
                       "lot": s.entry["lot"], "snapped": s.snapped} for s in P.stamps],
        "roles": dict(roles), "guest_rooms_and_bedrooms": beds,
        "surfaces": {s["name"]: len(s["squares"]) for s in P.surfaces}, "rv_pads": len(P.pads),
        "dock_squares": shore, "beach_squares": len(P.beach), "campsites": len(P.camps),
        "props": Counter(pr["kit"] for pr in P.props),
        "ramps": [s["name"] for s in P.surfaces if s.get("ramp")],
        "zones": Counter(f"{k}:{n}" for k, n, *_ in P.zones), "density_rects": len(P.density),
        "errors": P.errors, "warnings": P.warnings,
    }


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="lay out, check and draw; writes no lots")
    mode.add_argument("--write", action="store_true", help="write into the lots (SPRINGFIELD_LOTS or --lots)")
    mode.add_argument("--check", action="store_true", help="read the written cells back and check them")
    ap.add_argument("--site", type=Path, action="append",
                    help=f"a site json (repeatable; default every tools/{SITE_GLOB}). The sites given are "
                         "the whole set: --write takes the ones left out back out")
    ap.add_argument("--lots", type=Path, help="lots folder (default SPRINGFIELD_LOTS)")
    ap.add_argument("--library", type=Path, default=LIB)
    ap.add_argument("--backup-dir", type=Path, default=BACKUP)
    ap.add_argument("--written", type=Path, default=WRITTEN, help="the hash record of written cells")
    ap.add_argument("--picture", type=Path, default=None,
                    help="--plan with one site: the picture (default: the site's 'picture' under output/metro)")
    ap.add_argument("--terrain", choices=("bitmap", "lots"), default=None,
                    help="--plan: read water/roads from the KnoxMap bitmaps or from the lots "
                         "(default: lots when they hold the site's cells, else bitmaps)")
    ap.add_argument("--no-preview", action="store_true", help="--plan: draw on the terrain, not the preview")
    ap.add_argument("--force", action="store_true", help="--write: start changed cells from their backup anyway")
    a = ap.parse_args(argv)

    # The lots folder is resolved (and guarded) before anything else is read.
    folder = None
    if not a.plan:
        folder = lots_target.guard(a.lots, "lots folder") if a.lots else lots_target.lots_dir()
    sites = load_sites(site_paths(a.site))
    if a.picture and len(sites) > 1:
        raise SystemExit("--picture names one picture: give it with one --site")
    lib = Library(a.library)
    camps = json.loads(CAMPS.read_text()) if CAMPS.exists() else None

    if a.plan:
        plans = []
        for site in sites:
            probe = Plan(site)
            bx, by, bw, bh = probe.bounds()
            terrain = None
            if a.terrain != "bitmap":
                try:
                    folder = lots_target.guard(a.lots, "lots folder") if a.lots else lots_target.lots_dir()
                    done = load_written(a.written)
                    sources = {ck: a.backup_dir for ck in probe.cells()
                               if f"{ck[0]}_{ck[1]}" in done and (a.backup_dir / cell_names(ck)[0]).exists()}
                    R = LotRegion(folder, probe.cells(), sources)
                    if not R.missing:
                        terrain = LotTerrain(R)
                except SystemExit as exc:
                    if a.terrain == "lots":
                        raise
                    print(f"lots: {exc}; planning on the KnoxMap bitmaps")
            if terrain is None:
                terrain = BitmapTerrain((bx, by, bw, bh))
            P = make_plan(site, lib, terrain, camps)
            picture = a.picture or picture_for(site)
            bg = None if a.no_preview else preview_crop((bx, by, bw, bh))
            draw(P, terrain, picture, background=bg)
            print(json.dumps(report(P), indent=1, default=list))
            print(f"picture: {picture}")
            plans.append(P)
        overlap = cross_site_errors(plans)
        for e in overlap:
            print(f"error: {e}")
        return 1 if overlap or any(P.errors for P in plans) else 0

    if a.check:
        written = load_written(a.written)
        cells = [tuple(int(v) for v in k.split("_")) for k in written]
        bad = [k for k, sha in written.items() if cell_sha(folder, tuple(int(v) for v in k.split("_"))) != sha]
        # Plan on the cells as they were before the sites (their backups), as --write does.
        sources = {ck: a.backup_dir for ck in cells if (a.backup_dir / cell_names(ck)[0]).exists()}
        plans = []
        for site in sites:
            R = LotRegion(folder, Plan(site).cells(), sources)
            plans.append(make_plan(site, lib, LotTerrain(R), camps))
        problems = verify_resort(folder, plans, cells) + [f"{k}: changed since written" for k in bad]
        print(json.dumps({"cells": sorted(written), "problems": problems}, indent=1))
        return 1 if problems else 0

    res = write(sites, lib, folder, a.backup_dir, a.written, a.force, camps)
    res.pop("plan")
    plans = res.pop("plans")
    print(json.dumps({**res, "reports": [report(Q) for Q in plans]}, indent=1, default=list))
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
