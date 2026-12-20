"""Apply a metro inspection CSV to a separate overlay. Original lots stay read-only."""

import csv
import json
import runpy
import struct
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import audit_metro_sections as metro
import map_sense
import polish_house_lots as lots

# The map generator also imports a top-level module named knoxmap.
FURNITURE = runpy.run_path(
    str(Path(__file__).parent / "knoxmap/KnoxMap/knoxbuild/catalog.py")
)["FURNITURE"]


class Cell:
    def __init__(self, folder, name):
        self.name = name
        self.header = folder / (name + ".lotheader")
        self.pack = folder / ("world_" + name + ".lotpack")
        self.h = lots.read_header(self.header)
        self.names = self.h["names"]
        self.ids = {v: i for i, v in enumerate(self.names)}
        self.buf = self.pack.read_bytes()
        self.offsets = (*struct.unpack_from("<1024Q", self.buf, 12), len(self.buf))
        self.chunks = {}
        self.hi = self.h["hi"]

    def chunk(self, i):
        if i not in self.chunks:
            grid = []
            for run in lots.parse_chunk(
                self.buf[self.offsets[i] : self.offsets[i + 1]]
            ):
                if isinstance(run, int):
                    grid.extend([None] * run)
                else:
                    grid.append(run)
            self.chunks[i] = grid
        return self.chunks[i]

    def slot(self, x, y, z):
        g = self.chunk((x % 256 // 8) * 32 + y % 256 // 8)
        return g, (z - self.h["lo"]) * 64 + x % 8 * 8 + y % 8

    def get(self, x, y, z):
        if not self.h["lo"] <= z <= self.hi:
            return []
        g, i = self.slot(x, y, z)
        return (g[i] if i < len(g) else None) or []

    def set(self, x, y, z, room, tiles):
        assert z >= self.h["lo"]
        self.hi = max(self.hi, z)
        g, i = self.slot(x, y, z)
        if len(g) <= i:
            g.extend([None] * (i + 1 - len(g)))
        g[i] = (
            [room] + [lots._idx(self.names, self.ids, n) for n in tiles]
            if tiles
            else None
        )

    def save(self, out):
        body = bytearray(self.buf[:8204])
        size = (self.hi - self.h["lo"] + 1) * 64
        for i in range(1024):
            struct.pack_into("<Q", body, 12 + i * 8, len(body))
            if i not in self.chunks and self.hi == self.h["hi"]:
                body += self.buf[self.offsets[i] : self.offsets[i + 1]]
                continue
            g = self.chunk(i)
            run = 0
            for v in g:
                if not v:
                    run += 1
                    continue
                assert len(v) > 1
                if run:
                    body += struct.pack("<II", lots.SKIP, run)
                    run = 0
                body += struct.pack(f"<{1 + len(v)}I", len(v), *v)
            run += size - len(g)
            if run:
                body += struct.pack("<II", lots.SKIP, run)
        self.h["hi"] = self.hi
        (out / self.header.name).write_bytes(lots.write_header(self.h))
        (out / self.pack.name).write_bytes(body)


def key(x, y):
    return f"{x // 256}_{y // 256}"


class World:
    def __init__(self, base, overlay):
        self.base, self.overlay = base, overlay
        self.changes = defaultdict(dict)
        self.stats = Counter()
        self.review = []

        self.cell = lru_cache(12)(self._cell)

    def _cell(self, name):
        return Cell(
            self.overlay
            if (self.overlay / (name + ".lotheader")).exists()
            else self.base,
            name,
        )

    def read(self, x, y, z):
        name = key(x, y)
        change = self.changes.get(name, {}).get((x, y, z))
        if change:
            return change
        c = self.cell(name)
        v = c.get(x, y, z)
        return (v[0] if v else lots.NONE_ROOM, [c.names[i] for i in v[1:]])

    def tiles(self, x, y, z):
        return self.read(x, y, z)[1]

    def put(self, x, y, z, tiles, room=None):
        if room is None:
            room = self.read(x, y, z)[0]
        self.changes[key(x, y)][x, y, z] = (room, tiles)

    def area(self, r):
        cx, cy = map(int, r["header"].split("_"))
        h = self.cell(r["header"]).h
        room = h["rooms"][int(r["room"])]
        assert room["name"] == r["type"] and room["z"] == int(r["z"])
        return {
            (cx * 256 + x, cy * 256 + y) for x, y in metro.rect_squares(room["rects"])
        }


def references(w, name):
    c = w.cell(name)
    cx, cy = map(int, name.split("_"))
    rooms = c.h["rooms"]
    bad = {}
    for i in range(1024):
        for j, v in enumerate(c.chunk(i)):
            if v and len(rooms) <= v[0] < lots.NONE_ROOM:
                bad[
                    i // 32 * 8 + j % 64 // 8, i % 32 * 8 + j % 8, j // 64 + c.h["lo"]
                ] = v
    for ri, r in enumerate(rooms):
        for x, y in metro.rect_squares(r["rects"]):
            loc = x, y, r["z"]
            v = bad.pop(loc, None)
            if v:
                w.put(
                    cx * 256 + x, cy * 256 + y, r["z"], [c.names[k] for k in v[1:]], ri
                )
                w.stats["relinked"] += 1
    for (x, y, z), v in bad.items():
        w.put(
            cx * 256 + x, cy * 256 + y, z, [c.names[k] for k in v[1:]], lots.NONE_ROOM
        )
        w.stats["outside local rooms"] += 1


def edges(u):
    for x, y in sorted(u):
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            if (x + dx, y + dy) not in u:
                yield (
                    (x, y),
                    (x + dx, y + dy),
                    (max(x, x + dx), max(y, y + dy)),
                    "W" if dx else "N",
                )


def properties(n):
    metro.classify(n)
    return metro._PROPS.get(n, set())


def access(w, r):
    u = w.area(r)
    z = int(r["z"])
    h = w.cell(r["header"]).h
    cx, cy = map(int, r["header"].split("_"))
    ids = next(l for l in h["buildings"] if int(r["room"]) in l)
    other = {
        (i + cx * 256, j + cy * 256): h["rooms"][l]["name"]
        for l in ids
        if h["rooms"][l]["z"] == z and l != int(r["room"])
        for i, j in metro.rect_squares(h["rooms"][l]["rects"])
    }
    options = []
    for a, b, xy, side in edges(u):
        v = w.tiles(*xy, z)
        if any(
            "DoorWall" + side in properties(n) or n.startswith("fixtures_doors")
            for n in v
        ):
            w.stats["existing entries"] += 1
            return
        if b not in other:
            continue
        wall = [
            n
            for n in v
            if "Wall" + side in properties(n)
            and n.startswith(("walls_interior_house", "walls_commercial"))
        ]
        if len(wall) != 1:
            continue
        both = w.tiles(*a, z) + w.tiles(*b, z)
        if any(
            not n.startswith(
                (
                    "floors_",
                    "walls_",
                    "lighting_",
                    "overlay_",
                    "location_shop_generic_01_4",
                    "trash_",
                )
            )
            for n in both
        ):
            continue
        options.append((other[b] != "hall", other[b], xy, side, wall[0]))
    if not options:
        w.review.append(r)
        return
    _, _dest, xy, side, old = min(options)
    base, idx = old.rsplit("_", 1)
    new = base + "_" + str(int(idx) // 16 * 16 + 10 + int(side == "N"))
    assert "DoorWall" + side in properties(new)
    v = w.tiles(*xy, z)
    w.put(
        *xy,
        z,
        [
            new if n == old else n
            for n in v
            if not n.startswith(("walls_detailing", "walls_interior_detailing"))
        ]
        + list(map_sense.DOOR[side]),
    )
    w.stats["doors"] += 1


def roof(w, r):
    cx, cy, ri = r["room"]
    name = f"{cx}_{cy}"
    h = w.cell(name).h
    z = r["z"]
    room = h["rooms"][ri]
    assert room["name"] == r["name"]
    sky = []
    for i, j in metro.rect_squares(room["rects"]):
        x, y = cx * 256 + i, cy * 256 + j
        if not any(w.tiles(x, y, k) for k in range(z + 1, z + metro.SKY_LEVELS + 1)):
            sky.append((x, y))
    if len(sky) != r["squares"]:
        w.review.append(r)
        return
    for x, y in sky:
        w.put(x, y, z + 1, ["ceilings_01_0"])
    w.stats["covered rooms"] += 1
    w.stats["ceilings"] += len(sky)


RECIPES = {
    "livingroom": ("sofa", "armchair", "round_table", "shelf"),
    "bedroom": ("bed", "dresser_alt", "armchair"),
    "motelroom": ("bed_alt", "round_table", "chair", "dresser_alt"),
    "office": ("desk", "office_chair", "shelf", "armchair"),
    "lobby": ("sofa", "armchair", "round_table", "armchair"),
    "classroom": ("school_desk", "chair", "shelf", "desk"),
    "library": ("shelf", "shelf", "armchair", "round_table"),
    "bathroom": ("toilet", "sink"),
    "kitchen": ("counter", "sink", "round_table", "chair"),
    "clothingstore": ("clothes_rack_small", "shelf"),
    "restaurantdining": ("round_table", "chair", "chair"),
    "diningroom": ("round_table", "chair", "chair"),
}
MOVES = ((1, 0), (-1, 0), (0, 1), (0, -1))


def connected(free, links):
    if not free:
        return False
    seen = {next(iter(free))}
    queue = list(seen)
    for a in queue:
        for b in links[a]:
            if b in free and b not in seen:
                seen.add(b)
                queue.append(b)
    return len(seen) == len(free)


def piece(kind, side, x, y):
    v = FURNITURE[kind].get(side, {})
    result = {}
    for pos, n in v.items():
        i, j = map(int, pos.split(","))
        base, k = n.rsplit("_", 1)
        result[x + i, y + j] = base + "_" + str(int(k))
    return result


def furnish(w, r):
    u = w.area(r)
    z = int(r["z"])
    seed = int(r["x"]) * 31 + int(r["y"]) * 17
    cache = {}

    def at(x, y):
        if (x, y) not in cache:
            cache[x, y] = w.tiles(x, y, z)
        return cache[x, y]

    def barrier(a, b):
        x, y = map(max, a, b)
        flag = 2 if a[0] != b[0] else 1
        return any(metro.classify(n)[0] & flag for n in at(x, y))

    free = set()
    avoid = set()
    links = defaultdict(set)
    for x, y in u:
        v = at(x, y)
        if any(
            n.startswith(
                (
                    "floors_interior",
                    "carpentry_02_5",
                    "location_shop_generic_01_4",
                    "floors_exterior",
                    "floors_rugs",
                    "floors_burnt",
                )
            )
            or n in ("cave_sgf_01_0", "cave_sgf_01_1", "cave_sgf_01_2")
            for n in v
        ):
            free.add((x, y))
        for dx, dy in MOVES:
            b = x + dx, y + dy
            if b in u and not barrier((x, y), b):
                links[x, y].add(b)
            if any(
                n.startswith(
                    (
                        "fixtures_doors",
                        "fixtures_stairs",
                        "fixtures_escalators",
                        "walls_garage",
                    )
                )
                or properties(n) & {"DoorWallW", "DoorWallN"}
                for n in at(max(x, b[0]), max(y, b[1]))
            ):
                avoid.add((x, y))
        if any(
            n.startswith(
                ("fixtures_stairs", "fixtures_railings", "fixtures_escalators")
            )
            for n in w.tiles(x, y, z - 1) + v
        ):
            avoid.update([(x, y)] + [(x + dx, y + dy) for dx, dy in MOVES])
    for x, y in u - free:
        avoid.update((x + dx, y + dy) for dx, dy in MOVES)
    for a, b, xy, side in edges(u):
        if not barrier(a, b) and any(
            n.startswith(("floors_interior", "carpentry_", "location_shop_generic"))
            for n in at(*b)
        ):
            avoid.add(a)
    # Keep every connected component intact, including rooms divided by partitions.
    components = {}
    for a in sorted(free):
        if a in components:
            continue
        group = {a}
        queue = [a]
        for b in queue:
            components[b] = group
            for c in links[b] & free - group:
                group.add(c)
                queue.append(c)
    spots = []
    for a, b, xy, side in edges(u):
        if a not in free - avoid or not barrier(a, b):
            continue
        face = "E" if b[0] > a[0] else "S" if b[1] > a[1] else side
        window = any(n.startswith("fixtures_windows") for n in at(*xy))
        spots.append(
            (
                window,
                -sum(1 for dx, dy in MOVES if (a[0] + dx, a[1] + dy) not in u),
                (a[0] * 191 + a[1] * 233 + seed) % 307,
                *a,
                face,
            )
        )
    spots.sort()
    if not spots and r["type"].endswith("store"):
        for x, y in sorted(free - avoid):
            if len(links[x, y]) == 4:
                spots.append((False, 0, (x * 31 + y) % 307, x, y, "N"))
    recipe = RECIPES.get(r["type"], ("shelf", "counter", "shelf"))
    if r["type"] in ("livingroom", "lobby") and seed % 2:
        recipe = ("armchair", "round_table", "sofa", "shelf")
    if r["type"] == "bedroom" and seed % 2:
        recipe = ("bed_alt", "dresser_alt", "shelf")
    used = set()
    target = min(16, 2 + len(u) // 16)
    for kind in (recipe * 5)[: max(len(recipe), target + 2)]:
        if len(used) >= target:
            break
        choices = []
        for window, corner, shuffle, x, y, face in spots:
            if (x, y) in used:
                continue
            item = piece(kind, face, x, y)
            footprint = set(item)
            if not item or not footprint <= free - avoid - used:
                continue
            if any(components[a] is not components[x, y] for a in footprint):
                continue
            if len(item) > 1 and not footprint - {(x, y)} <= links[x, y]:
                continue
            if kind in ("shelf", "dresser_alt") and window:
                continue
            dist = min((abs(x - i) + abs(y - j) for i, j in used), default=0)
            choices.append(
                (
                    (
                        dist if kind in ("chair", "office_chair", "round_table") else 0,
                        window,
                        corner,
                        shuffle,
                        x,
                        y,
                    ),
                    item,
                )
            )
        for _, item in sorted(choices, key=lambda v: v[0]):
            group = components[next(iter(item))]
            left = group - used - set(item)
            if len(left) < 3 or not connected(left, links):
                continue
            if not all(links[a] & left for a in set(item) | (used & group)):
                continue
            for a, n in item.items():
                w.put(*a, z, at(*a) + [n])
            used.update(item)
            w.stats["pieces"] += 1
            break
    if used:
        w.stats["furnished"] += 1
    else:
        w.review.append(r)


def basement(w):
    # Parallel flights. Keep both landings and the return aisle unobstructed.
    for z, x in [(-1, 57365), (-2, 57369)]:
        for i in range(5):
            y = 43320 + i
            for level in (z, z + 1):
                assert w.tiles(x, y, level)[0] == "carpentry_02_56"
            if i in (0, 4):
                continue
            assert w.tiles(x, y, z + 1) == ["carpentry_02_56"]
            w.put(x, y, z + 1, [])
            w.put(x, y, z, w.tiles(x, y, z) + [f"fixtures_stairs_01_{11 - i}"])
        w.stats["flights"] += 1
    for x in range(57348, 57404, 7):
        if 57360 <= x <= 57373:
            continue
        for j, n in enumerate([26, 27]):
            assert w.tiles(x + j, 43321, -1) == ["carpentry_02_56"]
            w.put(x + j, 43321, -1, ["carpentry_02_56", f"furniture_shelving_01_{n}"])


def roads(w, records):
    for r in records:
        x, y = r["edge_at"]
        dx, dy = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}[r["side"]]
        x -= dx > 0
        y -= dy > 0
        road = {
            (d, i)
            for d in range(-16, 18)
            for i in range(-20, r["length"] + 20)
            if map_sense.is_road_tile(
                w.tiles(x + d * dx + i * abs(dy), y + d * dy + i * abs(dx), 0)
            )
        }
        reach = {(0, i) for i in range(r["length"])}
        assert reach <= road
        queue = list(reach)
        for i, j in queue:
            for a, b in MOVES:
                pt = i + a, j + b
                if pt in road and pt not in reach:
                    reach.add(pt)
                    queue.append(pt)
        if max(d for d, i in reach) > 0:
            w.stats["connected paving"] += 1
        elif any(d > 0 and 0 <= i < r["length"] for d, i in road):
            w.review.append(r)
        else:
            w.stats["paving ends"] += 1


def build(base, overlay, checks, out):
    assert not out.exists()
    w = World(base, overlay)
    data = json.loads((checks / "metroaudit.json").read_text())

    def records(k):
        return [r for s in data["sections"] for r in s["defects"].get(k, [])]

    for r in records("verify"):
        references(w, "_".join(map(str, r["cell"])))
    for r in json.loads((checks / "checks/closed.json").read_text()):
        if not r.get("stair") and (r["x"], r["y"]) != ("57343", "43320"):
            access(w, r)
    basement(w)
    roads(w, records("road_break"))
    for r in records("open_roof_rooms"):
        roof(w, r)
    print(w.stats, flush=True)
    with (checks / "checks/final_rooms.csv").open() as f:
        for r in csv.DictReader(f):
            if r["check"] == "bare":
                furnish(w, r)
    print(w.stats, len(w.review), flush=True)
    assert w.tiles(51969, 48291, 0) == ["floors_interior_carpet_01_10"]
    spawn = (base / "spawnpoints.lua").read_bytes()
    assert spawn.count(b"51943, posY = 48166") == 1
    out.mkdir()
    (out / "spawnpoints.lua").write_bytes(
        spawn.replace(b"51943, posY = 48166", b"51969, posY = 48291")
    )
    (out / "review.json").write_text(json.dumps(w.review, indent=2))
    added = set()
    for j, (name, changes) in enumerate(sorted(w.changes.items())):
        c = w.cell(name)
        start = len(c.names)
        for xyz, (room, tiles) in changes.items():
            c.set(*xyz, room, tiles)
        added.update(c.names[start:])
        c.save(out)
        after = Cell(out, name)
        assert after.h == c.h
        for xyz, (room, tiles) in changes.items():
            v = after.get(*xyz)
            assert v == ([room] + [after.ids[n] for n in tiles] if tiles else []), (
                name,
                xyz,
                v,
            )
        if j % 500 == 0:
            print(j, flush=True)
    report = {"stats": w.stats, "cells": sorted(w.changes), "sprites": sorted(added)}
    (out / "repairs.json").write_text(json.dumps(report, indent=2))
    print(len(w.changes), added, flush=True)


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:]))
