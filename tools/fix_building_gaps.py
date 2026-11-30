"""Close the roof ends of houses that stand wall to wall, and report the rows.

Satellite towns are drawn at 1:4 or smaller and their houses are then grown
to at least 9 m on the short side (make_satellites.py), and KnoxMap's infill
puts more houses in the gaps along a street. Many of those houses end up
standing wall to wall. WorldEd then wrote each house's lot over its
neighbour's: the gable caps of one house (the triangular `walls_exterior_roofs`
pieces that close a pitched roof at its end) were overwritten by the plain
plank wall of the next, or by nothing at all. In the game that shows as

  * full-height plank walls standing up on the roof level between two roofs
    (a wall on an upper level with no floor and no room on either side), and
  * open roof ends: a pitched roof whose gable has no cap, so the inside of
    the roof shows (the black shapes behind and above the roofs).

This tool

  1. surveys every cell: the dwelling units (rooms joined without an outside
     wall between them), the pairs of units that touch with no gap, the
     pairs one tile apart, how many of the touching pairs differ in storeys
     or roof level, and every gable end of a 30-degree pitched roof (capped,
     against a real storey, closed only by a floating plank wall, or open);
  2. repairs the roof ends: an open end, or an end closed only by a floating
     plank wall, gets the cap pieces the roof should have had, in the cap
     colour the same roof uses at its other end (else the colour that roof
     sheet is capped with elsewhere in the cell, else the commonest in the
     cell). The floating plank wall on that edge is taken away;
  3. takes away the other floating exterior walls on upper levels: a wall
     piece on a level >= 1 where neither the square nor the square across
     the wall has a floor or a room on that level (nor a room one square
     along the wall line), and a 30-degree roof piece stands on one side of it.
     Gable caps (walls_exterior_roofs_*) are never taken away. Walls with no
     30-degree roof beside them (rings of wall some flat-roofed city buildings
     carry one level up) are counted and left alone.

Left alone and reported: north and west gable ends with no cap (they face
away from the camera; vanilla leaves them open as often as not), gable ends
on a cell's last row or column (the roof may go on in the next cell), and
holes (an edge between two units' rooms with no wall and no door) - in the
city most of those are doorless openings inside one building, so they are
not walled.

Ground-floor walls, floors, rooms, doors, stairs and furniture are never
touched. Only squares that are in no room on that level are changed, so the
header's rooms, room rectangles and buildings stay as they are; the header
only changes when a cap tile the cell does not name yet is added to its name
table (appended, so every index already in the pack keeps its meaning).
Houses that touch are left touching; carving a side yard between them is
reported, not done (see the report in --check output).

Only chunks with a changed square are re-encoded. Each new pack (and header)
is verified in memory, the originals are backed up outside the map folder,
and each file is written to a temp file and swapped in with os.replace. Only
cells that change are backed up.

    python tools/fix_building_gaps.py --check
    python tools/fix_building_gaps.py --check --cells 152_164 --verbose
    python tools/fix_building_gaps.py --cells 152_164
    python tools/fix_building_gaps.py --jobs 6

Exit codes: 0 done, nothing wrong; 1 roof ends or floating walls found
(--check) or a cell failed (verify, locked, unreadable, missing); 2 refused
(game running, bad arguments).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drop_empty_rooms as der  # noqa: E402
import fix_room_floors as rf  # noqa: E402
import fix_room_only_squares as fx  # noqa: E402
import lots_target  # noqa: E402
import polish_house_lots as ph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "building_gaps"
DEFAULT_TILES = rf.DEFAULT_TILES
SATELLITES = ROOT / "bounds" / "satellites.json"
NONE = 0xFFFFFFFF
CELL = 256
CLOSE_EDGES = 3   # tiles of frontage two units must share to count as standing together
DIRS = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}

# Tile properties this tool reads from the game's tile definitions.
KEYS = frozenset({
    "WallN", "WallW", "WallNW", "WallSE", "WindowN", "WindowW", "DoorWallN", "DoorWallW",
    "doorN", "doorW", "doorFrN", "doorFrW", "solidfloor",
})
EDGE_N = frozenset({"WallN", "WallNW", "WindowN", "DoorWallN"})
EDGE_W = frozenset({"WallW", "WallNW", "WindowW", "DoorWallW"})
OPEN_N = frozenset({"doorN", "doorFrN", "DoorWallN"})
OPEN_W = frozenset({"doorW", "doorFrW", "DoorWallW"})

# 30-degree roof sheets (roofs_30_NN). Index in the sheet -> (role, number).
# Laid out the same in every sheet; learned from KnoxMap's .tbx tile entries.
SLOPE30 = {}
for _i in range(6):
    SLOPE30[_i] = ("S", _i + 1)
    SLOPE30[13 - _i] = ("E", _i + 1)
    SLOPE30[16 + _i] = ("W", _i + 1)
    SLOPE30[29 - _i] = ("N", _i + 1)
    SLOPE30[96 + _i] = ("PeakNS", _i + 1)    # middle row of a ridge running west-east
    SLOPE30[109 - _i] = ("PeakWE", _i + 1)   # middle column of a ridge running north-south
# Cap pieces in a walls_exterior_roofs_30_NN sheet. Each sheet holds two colours,
# 48 tiles apart. Role -> offset in the colour block.
CAP30 = {}
for _i in range(6):
    CAP30[("RiseE", _i + 1)] = _i
    CAP30[("FallE", _i + 1)] = 13 - _i
    CAP30[("RiseS", _i + 1)] = 16 + _i
    CAP30[("FallS", _i + 1)] = 29 - _i
    CAP30[("PeakE", _i + 1)] = 32 + _i
    CAP30[("PeakS", _i + 1)] = 40 + _i
CAP30_ROLE = {v: k for k, v in CAP30.items()}
CAP_BLOCK = 48
# Which edges of a slope are gable ends, and which cap closes it there.
#   slopes falling west/east (ridge north-south): ends on N and S, caps *S
#   slopes falling north/south (ridge west-east): ends on W and E, caps *E
GABLES = {
    "W": ("NS", "RiseS"), "E": ("NS", "FallS"), "PeakWE": ("NS", "PeakS"),
    "N": ("WE", "FallE"), "S": ("WE", "RiseE"), "PeakNS": ("WE", "PeakE"),
}
SLOPE_RE = re.compile(r"^(roofs_30_\d+)_(\d+)$")
CAP_RE = re.compile(r"^(walls_exterior_roofs_30_\d+)_(\d+)$")


class Tiles:
    """What the tool needs to know about each sprite name."""

    def __init__(self, props: dict[str, frozenset]):
        self.props = props

    @classmethod
    def load(cls, path: Path) -> "Tiles":
        props: dict[str, frozenset] = {}
        file = None
        sizex = 8
        depth = 0
        xy = None
        got: set[str] = set()
        for line in path.open(encoding="latin-1"):
            raw = line.strip()
            if raw == "{":
                depth += 1
                if depth == 2:
                    xy = None
                    got = set()
                continue
            if raw == "}":
                if depth == 2 and file and xy is not None and got:
                    props[f"{file}_{xy[0] + xy[1] * sizex}"] = frozenset(got)
                depth -= 1
                continue
            if not raw or raw.startswith("//"):
                continue
            key, _, value = raw.partition("=")
            key, value = key.strip(), value.strip()
            if depth == 1 and key == "file":
                file = value
            elif depth == 1 and key == "size":
                sizex = int(value.split(",")[0])
            elif depth == 2 and key == "xy":
                xs, ys = value.split(",")
                xy = (int(xs), int(ys))
            elif depth == 2 and key in KEYS:
                got.add(key)
        return cls(props)


class Names:
    """Per-index classes of one header's name table."""

    def __init__(self, names: list[str], tiles: Tiles):
        self.names = names
        n = len(names)
        self.floor = [False] * n
        self.edge_n = [False] * n
        self.edge_w = [False] * n
        self.open_n = [False] * n
        self.open_w = [False] * n
        self.exterior = [False] * n      # an outside wall piece (not a gable cap)
        self.cap = [False] * n
        self.roof = [False] * n
        self.slope: list = [None] * n    # (sheet, role, number) for 30-degree slopes
        self.capinfo: list = [None] * n  # (sheet, block, role) for 30-degree caps
        self.plain_n = [False] * n       # a plain north wall piece (no corner, window, door)
        self.plain_w = [False] * n
        self.slopeish = [False] * n      # a pitched roof piece
        for i, name in enumerate(names):
            self.classify(i, name, tiles)

    def classify(self, i: int, name: str, tiles: Tiles) -> None:
        p = tiles.props.get(name, frozenset())
        # A ceiling is a floor to the game, but not a storey anyone stands on.
        self.floor[i] = "solidfloor" in p and not name.startswith("ceilings_")
        self.edge_n[i] = bool(p & EDGE_N)
        self.edge_w[i] = bool(p & EDGE_W)
        self.open_n[i] = bool(p & OPEN_N)
        self.open_w[i] = bool(p & OPEN_W)
        self.cap[i] = name.startswith("walls_exterior_roofs")
        self.exterior[i] = name.startswith("walls_exterior") and not self.cap[i]
        self.roof[i] = name.startswith("roofs_")
        self.slopeish[i] = self.roof[i] and "solidfloor" not in p
        self.plain_n[i] = "WallN" in p and not (p & (EDGE_W | OPEN_N | OPEN_W))
        self.plain_w[i] = "WallW" in p and not (p & (EDGE_N | OPEN_N | OPEN_W))
        m = SLOPE_RE.match(name)
        if m and int(m.group(2)) in SLOPE30:
            role, num = SLOPE30[int(m.group(2))]
            self.slope[i] = (m.group(1), role, num)
        m = CAP_RE.match(name)
        if m:
            idx = int(m.group(2))
            block, off = divmod(idx, CAP_BLOCK)
            if off in CAP30_ROLE:
                self.capinfo[i] = (m.group(1), block, CAP30_ROLE[off])

    def add(self, name: str, tiles: Tiles) -> int:
        self.names.append(name)
        for arr, val in ((self.floor, False), (self.edge_n, False), (self.edge_w, False),
                         (self.open_n, False), (self.open_w, False), (self.exterior, False),
                         (self.cap, False), (self.roof, False), (self.slope, None),
                         (self.capinfo, None), (self.plain_n, False), (self.plain_w, False),
                         (self.slopeish, False)):
            arr.append(val)
        i = len(self.names) - 1
        self.classify(i, name, tiles)
        return i


def room_squares(header: dict) -> dict[tuple[int, int, int], int]:
    """{(x, y, z): room index} for the parts of rooms inside this cell."""
    out = {}
    for i, room in enumerate(header["rooms"]):
        z = room["z"]
        for x, y in rf.room_cells(room):
            if 0 <= x < CELL and 0 <= y < CELL:
                out[(x, y, z)] = i
    return out


def _edge_owner(x: int, y: int, d: str) -> tuple[tuple[int, int], str]:
    """The square that holds the wall on side `d` of (x, y), and that wall's kind."""
    if d == "N":
        return (x, y), "N"
    if d == "W":
        return (x, y), "W"
    if d == "S":
        return (x, y + 1), "N"
    return (x + 1, y), "W"


class Cell:
    def __init__(self, header: dict, squares: dict, tiles: Tiles):
        self.header = header
        self.squares = squares          # {(x, y, z): [room, tile, ...]}
        self.tiles = tiles
        self.n = Names(header["names"], tiles)
        self.rooms = room_squares(header)
        self.building_of = {}
        for b, ids in enumerate(header["buildings"]):
            for i in ids:
                self.building_of[i] = b

    def tiles_at(self, x, y, z):
        vals = self.squares.get((x, y, z))
        return vals[1:] if vals else ()

    def has_floor(self, x, y, z) -> bool:
        return any(self.n.floor[t] for t in self.tiles_at(x, y, z))

    def walled(self, x, y, z, kind: str, exterior_only: bool) -> bool:
        """A wall piece on the N or W edge of (x, y, z)."""
        arr = self.n.edge_n if kind == "N" else self.n.edge_w
        for t in self.tiles_at(x, y, z):
            if arr[t] and (not exterior_only or self.n.exterior[t]):
                return True
        return False

    def opened(self, x, y, z, kind: str) -> bool:
        arr = self.n.open_n if kind == "N" else self.n.open_w
        return any(arr[t] for t in self.tiles_at(x, y, z))

    def storey(self, x, y, z) -> bool:
        """A real floor of a building on this square and level."""
        return (x, y, z) in self.rooms or self.has_floor(x, y, z)

    def bounds_room(self, x, y, z, kind) -> bool:
        """The wall on the `kind` edge of (x, y, z) bounds a room: a room on
        either side of it, here or one square along the wall line. The second
        part keeps the outside wall of a storey whose floor has a hole at
        that corner."""
        if kind == "N":
            sides = [(x + a, y + b) for a in (-1, 0, 1) for b in (0, -1)]
        else:
            sides = [(x + a, y + b) for a in (0, -1) for b in (-1, 0, 1)]
        return any((sx, sy, z) in self.rooms for sx, sy in sides)

    # ---- dwelling units -------------------------------------------------

    def units(self):
        """Ground-floor room squares grouped into dwelling units.

        Rooms join when a door joins them, or when they meet over two or more
        squares with no wall between (an open-plan kitchen). One square of
        open edge is not enough: where two houses' lots overlapped, a room of
        one pokes a square through the other's wall, and that hole is not a
        way between two rooms of one house. Rooms of different header
        buildings never join."""
        ground = {(x, y): r for (x, y, z), r in self.rooms.items() if z == 0}
        links: dict[tuple[int, int], list] = {}
        for (x, y), r in ground.items():
            for d in "SE":
                dx, dy = DIRS[d]
                q = ground.get((x + dx, y + dy))
                if q is None or q == r:
                    continue
                if self.building_of.get(q) != self.building_of.get(r):
                    continue
                (ox, oy), kind = _edge_owner(x, y, d)
                got = links.setdefault((min(r, q), max(r, q)), [0, 0])
                if self.opened(ox, oy, 0, kind):
                    got[0] += 1
                elif not self.walled(ox, oy, 0, kind, False):
                    got[1] += 1
        parent = {r: r for r in set(ground.values())}

        def find(r):
            while parent[r] != r:
                parent[r] = parent[parent[r]]
                r = parent[r]
            return r

        for (r, q), (doors, opens) in links.items():
            if doors or opens >= 2:
                parent[find(r)] = find(q)
        ids: dict[int, int] = {}
        members: list[list[tuple[int, int]]] = []
        unit_of: dict[tuple[int, int], int] = {}
        for sq, r in ground.items():
            root = find(r)
            if root not in ids:
                ids[root] = len(members)
                members.append([])
            unit_of[sq] = ids[root]
            members[ids[root]].append(sq)
        return ground, unit_of, members

    def unit_height(self, squares) -> tuple[int, int]:
        """(storeys, top roof level) over a unit's footprint."""
        storeys = 1
        roof = 0
        hi = self.header["hi"]
        for x, y in squares:
            for z in range(1, hi + 1):
                if (x, y, z) in self.rooms:
                    storeys = max(storeys, z + 1)
                if any(self.n.roof[t] for t in self.tiles_at(x, y, z)):
                    roof = max(roof, z)
        return storeys, roof

    def pairs(self):
        """{(a, b): (shared edges, gap)} for units touching (gap 0) or one tile apart (gap 1)."""
        ground, unit_of, members = self.units()
        out: dict[tuple[int, int], list] = {}
        for (x, y), u in unit_of.items():
            for dx, dy in ((1, 0), (0, 1)):
                nb = (x + dx, y + dy)
                v = unit_of.get(nb)
                if v is not None and v != u:
                    key = (min(u, v), max(u, v))
                    out.setdefault(key, [0, 0])[0] += 1
                    continue
                if nb in ground:
                    continue
                far = (x + 2 * dx, y + 2 * dy)
                v = unit_of.get(far)
                if v is not None and v != u:
                    key = (min(u, v), max(u, v))
                    out.setdefault(key, [0, 0])[1] += 1
        return members, out

    # ---- roof ends ------------------------------------------------------

    def roof_ends(self):
        """Every gable end of a 30-degree pitched roof:
        [(status, x, y, z, d, slope)] with status capped / storey / plank / open."""
        out = []
        for (x, y, z), vals in self.squares.items():
            if z < 1:
                continue
            for t in vals[1:]:
                s = self.n.slope[t]
                if s is None:
                    continue
                axis = GABLES[s[1]][0]
                for d in (("N", "S") if axis == "NS" else ("W", "E")):
                    dx, dy = DIRS[d]
                    if not (0 <= x + dx < CELL and 0 <= y + dy < CELL):
                        out.append(("cell_edge", x, y, z, d, s))
                        continue        # it may go on in the next cell: not known to end
                    if any(self.n.roof[u] for u in self.tiles_at(x + dx, y + dy, z)):
                        continue        # the roof goes on
                    (ox, oy), kind = _edge_owner(x, y, d)
                    if any(self.n.cap[u] and (self.n.edge_n[u] if kind == "N" else self.n.edge_w[u])
                           for u in self.tiles_at(ox, oy, z)):
                        status = "capped"
                    elif self.storey(x + dx, y + dy, z) or self.storey(x, y, z):
                        status = "storey"
                    elif self.walled(ox, oy, z, kind, False):
                        if self.bounds_room(ox, oy, z, kind):
                            status = "storey"
                        else:
                            status = "plank"
                    else:
                        status = "open"
                    out.append((status, x, y, z, d, s))
        return out

    def leaks(self):
        """[(x, y, z, kind)]: an edge between room squares of two different units
        (same header building) with no wall and no door on it. Where two
        houses' lots overlapped this is a hole in the wall between them; in
        the city it is as often a doorless opening inside one building."""
        ground, unit_of, members = self.units()
        votes: dict[int, Counter] = {}
        for (x, y, z), r in self.rooms.items():
            u = unit_of.get((x, y))
            if u is not None:
                votes.setdefault(r, Counter())[u] += 1
        unit_of_room = {r: c.most_common(1)[0][0] for r, c in votes.items()}
        out = []
        for (x, y, z), r in self.rooms.items():
            for d in "SE":
                dx, dy = DIRS[d]
                q = self.rooms.get((x + dx, y + dy, z))
                if q is None or q == r or self.building_of.get(q) != self.building_of.get(r):
                    continue
                a, b = unit_of_room.get(r), unit_of_room.get(q)
                if a is None or b is None or a == b:
                    continue
                (ox, oy), kind = _edge_owner(x, y, d)
                if self.walled(ox, oy, z, kind, False) or self.opened(ox, oy, z, kind):
                    continue
                out.append((ox, oy, z, kind))
        return out

    def floating_walls(self):
        """([(x, y, z, kind)], walls left alone): outside-wall pieces on levels >= 1
        with no storey on either side, standing among pitched roof pieces (a
        plank wall between two roofs). A wall with no 30-degree roof on either
        side of it (the ring of walls some flat-roofed buildings carry one
        level up) is counted in the second value and left alone."""
        out = []
        alone = 0
        for (x, y, z), vals in self.squares.items():
            if z < 1 or (x, y, z) in self.rooms or self.has_floor(x, y, z):
                continue
            for kind, arr, other in (("N", self.n.edge_n, (x, y - 1)), ("W", self.n.edge_w, (x - 1, y))):
                if not any(arr[t] and self.n.exterior[t] for t in vals[1:]):
                    continue
                if self.storey(other[0], other[1], z):
                    continue
                if self.bounds_room(x, y, z, kind):
                    continue
                # Beside a 30-degree roof, the kind this map's houses carry. Vanilla
                # stands parapets and gable walls beside its 45-degree roofs.
                if not (any(self.n.slope[t] for t in vals[1:])
                        or any(self.n.slope[t] for t in self.tiles_at(other[0], other[1], z))):
                    alone += 1
                    continue
                out.append((x, y, z, kind))
        return out, alone

    # ---- repair ---------------------------------------------------------

    def one_edge_wall(self, t: int, kind: str) -> bool:
        """An outside wall piece on the `kind` edge only. Corner pieces (north
        and west at once) are never taken away: the other half may be real."""
        if not self.n.exterior[t]:
            return False
        if kind == "N":
            return self.n.edge_n[t] and not self.n.edge_w[t]
        return self.n.edge_w[t] and not self.n.edge_n[t]

    def cap_for(self, x, y, z, d, slope, ends_caps, sheet_caps, any_caps):
        """Cap tile name for the end of `slope` at (x, y, z) facing `d`, or None."""
        sheet, role, num = slope
        cap_role = (GABLES[role][1], num)
        if cap_role not in CAP30:
            return None
        # The same roof capped at its other end: walk along the ridge.
        dx, dy = DIRS[d]
        cx, cy = x - dx, y - dy
        for _ in range(CELL):
            if not any(self.n.slope[t] for t in self.tiles_at(cx, cy, z)):
                break
            cx, cy = cx - dx, cy - dy
        # (cx, cy) is past the far end; its cap sits on the far end's own square
        # when that end faces N or W, else on (cx, cy) itself.
        far = (cx + dx, cy + dy) if d in ("S", "E") else (cx, cy)
        found = ends_caps.get((far[0], far[1], z))
        pick = found or sheet_caps.get(sheet) or any_caps
        if pick is None:
            return None
        cap_sheet, block = pick
        return f"{cap_sheet}_{block * CAP_BLOCK + CAP30[cap_role]}"

    def plan(self):
        """(changes {(x, y, z): new vals or None}, counts). Cap names the header
        lacks are appended to self.n.names (the header's own list)."""
        ends = self.roof_ends()
        caps_here: dict[tuple[int, int, int], tuple[str, int]] = {}
        sheet_caps: dict[str, Counter] = {}
        any_caps = Counter()
        for (x, y, z), vals in self.squares.items():
            for t in vals[1:]:
                c = self.n.capinfo[t]
                if c:
                    caps_here[(x, y, z)] = (c[0], c[1])
                    any_caps[(c[0], c[1])] += 1
        for status, x, y, z, d, slope in ends:
            if status != "capped":
                continue
            (ox, oy), _kind = _edge_owner(x, y, d)
            c = caps_here.get((ox, oy, z))
            if c:
                sheet_caps.setdefault(slope[0], Counter())[c] += 1
        best_sheet = {s: c.most_common(1)[0][0] for s, c in sheet_caps.items()}
        best_any = any_caps.most_common(1)[0][0] if any_caps else None

        work: dict[tuple[int, int, int], list] = {}

        def vals_of(key):
            if key not in work:
                cur = self.squares.get(key)
                work[key] = list(cur) if cur else [NONE]
            return work[key]

        lookup = {name: i for i, name in enumerate(self.n.names)}
        counts = Counter()
        for status, x, y, z, d, slope in ends:
            if status == "open" and d in ("N", "W"):
                # The far side of a roof, away from the camera: vanilla leaves
                # these open as often as not, and nothing shows through them.
                status = "open_back"
            counts[f"end_{status}"] += 1
            if status not in ("plank", "open"):
                continue
            (ox, oy), kind = _edge_owner(x, y, d)
            if (ox, oy, z) in self.rooms:
                counts["end_skipped_room"] += 1
                continue
            name = self.cap_for(x, y, z, d, slope, caps_here, best_sheet, best_any)
            if name is None:
                counts["end_skipped_nocap"] += 1
                continue
            idx = lookup.get(name)
            if idx is None:
                idx = self.n.add(name, self.tiles)
                lookup[name] = idx
            vals = vals_of((ox, oy, z))
            if status == "plank":
                before = len(vals)
                vals[1:] = [t for t in vals[1:] if not self.one_edge_wall(t, kind)]
                counts["plank_removed"] += before - len(vals)
            if idx not in vals[1:]:
                # A cap goes over the ceiling and under the slope that shares its square.
                at = next((k for k in range(1, len(vals)) if self.n.slopeish[vals[k]]), len(vals))
                vals.insert(at, idx)
                counts["cap_added"] += 1
        # Holes between units are counted, not walled: in the city most of
        # them are doorless openings inside one building, and walling one
        # can shut a room off.
        counts["holes"] += len(self.leaks())
        floating, alone = self.floating_walls()
        counts["floating_left"] += alone
        for x, y, z, kind in floating:
            counts["floating"] += 1
            vals = vals_of((x, y, z))
            before = len(vals)
            vals[1:] = [t for t in vals[1:] if not self.one_edge_wall(t, kind)]
            counts["floating_removed"] += before - len(vals)
        changes = {}
        for key, vals in work.items():
            new = tuple(vals) if len(vals) >= 2 else None
            old = self.squares.get(key)
            old = tuple(old) if old else None
            if new != old:
                changes[key] = new
        return changes, counts


# ---------------------------------------------------------------------------
# areas


def load_areas(path: Path | None = None) -> list[tuple[str, int, int, int, int]]:
    """[(title, cx0, cy0, cx1, cy1)] half-open live cell boxes of the towns and the city.
    No path: metro_region.json's towns and the city canvas (tools/lots_target.py), else
    bounds/satellites.json. A path: that satellites.json."""
    if path is None and lots_target.is_metro():
        out = [(t.title, t.cells[0], t.cells[1], t.cells[2] + 1, t.cells[3] + 1) for t in lots_target.towns()]
        c = lots_target.CITY_CELLS     # first match wins: towns first; the country is "other"
        out.append(("Springfield", c[0], c[1], c[2] + 1, c[3] + 1))
        return out
    if path is None:
        path = SATELLITES
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sx, sy = data.get("origin_shift_cells", [0, 0])
    out = []
    for town in data.get("towns", []):
        px, py = town["place_cell"]
        w, h = town["cells"]
        out.append((town.get("title", town.get("map", "?")), px + sx, py + sy, px + sx + w, py + sy + h))
    c = data.get("city_cells")
    if c:
        out.append(("Springfield", c[0] + sx, c[1] + sy, c[2] + sx + 1, c[3] + sy + 1))
    return out


def area_of(cell: tuple[int, int], areas) -> str:
    for title, x0, y0, x1, y1 in areas:
        if x0 <= cell[0] < x1 and y0 <= cell[1] < y1:
            return title
    return "other"


# ---------------------------------------------------------------------------
# one cell


_STATE: dict = {}


def _init(lots, backup_dir, check, tiles, verbose):
    _STATE.update(lots=lots, backup_dir=backup_dir, check=check, tiles=tiles, verbose=verbose)


def survey(cell: Cell) -> Counter:
    """Units, and pairs of units closer than a two-tile side yard over at
    least CLOSE_EDGES tiles: wall to wall (party wall) or a one-tile slot
    between two walls. Mismatch: different storeys or roof levels."""
    members, pairs = cell.pairs()
    heights = [cell.unit_height(m) for m in members]
    stats = Counter()
    stats["units"] = len(members)
    for (a, b), (edges, gap_edges) in pairs.items():
        if edges + gap_edges < CLOSE_EDGES:
            continue
        stats["close"] += 1
        stats["close_party" if edges >= gap_edges else "close_slot"] += 1
        if heights[a][0] != heights[b][0]:
            stats["close_storeys_differ"] += 1
        if heights[a][1] != heights[b][1]:
            stats["close_roofs_differ"] += 1
    return stats


def work(cell_xy: tuple[int, int]):
    """(status, message, stats Counter)."""
    s = _STATE
    label = f"{cell_xy[0]}_{cell_xy[1]}"
    hpath = s["lots"] / f"{label}.lotheader"
    ppath = s["lots"] / f"world_{label}.lotpack"
    try:
        hdata = hpath.read_bytes()
        hstat = hpath.stat()
        pdata = ppath.read_bytes()
        pstat = ppath.stat()
    except FileNotFoundError as exc:
        return "missing", f"MISSING  {label}: {exc.filename}", Counter()
    except OSError as exc:
        return "error", f"ERROR    {label}: cannot read ({exc})", Counter()
    try:
        header = der.parse_header(hdata, label)
        pack = rf.Pack(pdata, header["lo"])
        squares = decode_all(pack, header)
        names_before = len(header["names"])
        cell = Cell(header, squares, s["tiles"])
        stats = survey(cell)
        changes, counts = cell.plan()
    except (der.CellError, fx.PackError) as exc:
        return "error", f"ERROR    {label}: {exc}", Counter()
    stats.update(counts)
    stats["squares_changed"] = len(changes)
    if not changes:
        return "clean", "", stats
    summary = (f"{counts['cap_added']} caps, {counts['plank_removed']} plank walls at roof ends, "
               f"{counts['floating_removed']} other floating walls")
    if s["check"]:
        msg = f"ENDS     {label}: {len(changes)} squares; {summary}" if s["verbose"] else ""
        return "offending", msg, stats
    for (x, y, z), vals in changes.items():
        pack.put(x, y, z, vals)
    new_pack = pack.encode()
    new_header = ph.write_header(header) if len(header["names"]) != names_before else None
    problem = verify(pdata, new_pack, header["lo"], changes, hdata, new_header, label)
    if problem:
        return "verify", f"VERIFY   {label}: {problem}; not written", stats
    try:
        fx.backup(ppath, s["backup_dir"])
        if new_header is not None:
            fx.backup(hpath, s["backup_dir"])
    except OSError as exc:
        return "error", f"ERROR    {label}: backup failed ({exc}); not written", stats
    if new_header is not None:
        result = fx.replace_file(hpath, new_header, hstat)
        if result != "ok":
            return ("locked" if result == "locked" else "error"), f"{result.upper():8} {label}: header not replaced; skipped", stats
    result = fx.replace_file(ppath, new_pack, pstat)
    if result != "ok":
        if new_header is not None:
            fx.replace_file(hpath, hdata, hpath.stat())   # put the old header back
        return ("locked" if result == "locked" else "error"), f"{result.upper():8} {label}: pack not replaced; skipped", stats
    if ppath.read_bytes() != new_pack or (new_header is not None and hpath.read_bytes() != new_header):
        return "error", f"ERROR    {label}: read-back differs after replace; backup in {s['backup_dir']}", stats
    msg = f"FIXED    {label}: {len(changes)} squares; {summary}" if s["verbose"] else ""
    return "repaired", msg, stats


def decode_all(pack: "rf.Pack", header: dict) -> dict:
    squares = {}
    lo, hi = header["lo"], header["hi"]
    for i in range(pack.count):
        cx, cy = divmod(i, rf.CHUNKS)
        chunk = pack._chunk(i)
        for k, vals in enumerate(chunk):
            if vals is None or len(vals) < 2:
                continue
            level, rest = divmod(k, rf.PER_LEVEL)
            z = lo + level
            if z > hi:
                continue
            x = cx * rf.CHUNK + rest // rf.CHUNK
            y = cy * rf.CHUNK + rest % rf.CHUNK
            squares[(x, y, z)] = list(vals)
    return squares


def verify(old_p: bytes, new_p: bytes, lo: int, changes: dict, old_h: bytes,
           new_h: bytes | None, label: str) -> str | None:
    problem = rf.verify(old_p, new_p, lo, changes)
    if problem:
        return problem
    if new_h is not None:
        try:
            h0 = der.parse_header(old_h, label)
            h1 = der.parse_header(new_h, label)
        except der.CellError as exc:
            return f"header re-parse failed: {exc}"
        for key in ("version", "field_a", "field_b", "lo", "hi", "rooms", "buildings", "chunks"):
            if h0[key] != h1[key]:
                return f"header field {key} changed"
        if h1["names"][:len(h0["names"])] != h0["names"]:
            return "header names reordered"
        top = len(h1["names"])
    else:
        top = len(der.parse_header(old_h, label)["names"])
    pack = rf.Pack(new_p, lo)
    for i in range(pack.count):
        for vals in pack._chunk(i):
            if vals is None:
                continue
            if len(vals) < 2:
                return "a record with a room id and no tiles"
            if any(t >= top for t in vals[1:]):
                return "a tile index past the name table"
    return None


# ---------------------------------------------------------------------------


def main(argv=None, tiles: Tiles | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="map folder with X_Y.lotheader and world_X_Y.lotpack "
                    "(default: SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; survey and count what would change")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--start-after", metavar="X_Y", help="resume after this cell (sorted order)")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    ap.add_argument("--tiles", type=Path, default=DEFAULT_TILES, help="the game's newtiledefinitions.tiles.txt")
    ap.add_argument("--areas", type=Path, default=None,
                    help="a satellites.json for the per-town report (default: metro_region.json, else bounds/satellites.json)")
    ap.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    ap.add_argument("--verbose", action="store_true", help="one line per changed or offending cell")
    ap.add_argument("--force", action="store_true", help="skip the game-running refusal")
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()

    if not args.lots.is_dir():
        print(f"no such folder: {args.lots}")
        return 2
    if tiles is None:
        if not args.tiles.is_file():
            print(f"tile definitions not found: {args.tiles}")
            return 2
        tiles = Tiles.load(args.tiles)
    if not args.check:
        if fx.inside(args.backup_dir, args.lots):
            print(f"backup dir {args.backup_dir} is inside the map folder; refusing")
            return 2
        if os.name == "nt" and not args.force and fx.pz_running():
            print("ProjectZomboid64 is running; refusing to modify packs (use --force to override)")
            return 2
    cells = fx.cell_list(args)
    areas = load_areas(args.areas)
    mode = "check" if args.check else "repair"
    print(f"{mode}: {len(cells)} cells in {args.lots}", flush=True)
    t0 = time.monotonic()
    init = (args.lots, args.backup_dir, args.check, tiles, args.verbose)
    if args.jobs > 1 and len(cells) > 16:
        pool = Pool(args.jobs, initializer=_init, initargs=init)
        results = pool.imap(work, cells, chunksize=8)
    else:
        pool = None
        _init(*init)
        results = map(work, cells)
    status = Counter()
    by_area: dict[str, Counter] = {}
    done = 0
    for cell, (st, message, stats) in zip(cells, results):
        status[st] += 1
        by_area.setdefault(area_of(cell, areas), Counter()).update(stats)
        if message:
            print(message)
        done += 1
        if done % 500 == 0:
            print(f"progress: {done}/{len(cells)} cells, {time.monotonic() - t0:.1f}s", flush=True)
    if pool:
        pool.close()
        pool.join()
    elapsed = time.monotonic() - t0
    total = Counter()
    for c in by_area.values():
        total.update(c)
    cols = ("units", "close", "close_party", "close_slot", "close_storeys_differ", "close_roofs_differ",
            "end_capped", "end_storey", "end_plank", "end_open", "end_open_back", "cap_added", "plank_removed",
            "floating_removed", "holes")
    heads = ("units", "close-pairs", "party-wall", "1-tile-slot", "storeys-diff", "roofs-diff",
             "ends-capped", "ends-storey", "ends-plank", "ends-open", "open-back", "caps+", "planks-", "floating-", "holes")
    print("area".ljust(12) + "".join(h.rjust(13) for h in heads))
    for name in sorted(by_area, key=lambda a: (a == "other", a)):
        c = by_area[name]
        print(name[:12].ljust(12) + "".join(str(c[k]).rjust(13) for k in cols))
    print("TOTAL".ljust(12) + "".join(str(total[k]).rjust(13) for k in cols))
    skipped = total["end_skipped_room"] + total["end_cell_edge"] + total["end_skipped_nocap"]
    if total["floating_left"]:
        print(f"floating walls left alone (no 30-degree roof beside them): {total['floating_left']}")
    if total["holes"]:
        print(f"holes (an edge with no wall or door between two units' rooms), reported only: {total['holes']}")
    if skipped:
        print(f"roof ends left alone: {total['end_skipped_room']} in a room, "
              f"{total['end_cell_edge']} at a cell edge (not known to end), {total['end_skipped_nocap']} with no cap colour known")
    if args.check:
        print(f"summary: {done} cells scanned in {elapsed:.2f}s, {status['clean']} clean, "
              f"{status['offending']} would change ({total['squares_changed']} squares), "
              f"{status['error']} unreadable, {status['missing']} missing")
    else:
        print(f"summary: {done} cells in {elapsed:.2f}s, {status['clean']} clean, "
              f"{status['repaired']} repaired ({total['squares_changed']} squares), "
              f"{status['verify']} verify failures, {status['locked']} locked, "
              f"{status['error']} errors, {status['missing']} missing")
    failed = status["offending"] + status["verify"] + status["locked"] + status["error"] + status["missing"]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
