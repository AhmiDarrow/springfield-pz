"""Set the Springfield metro's zombie density, chunk by chunk, to vanilla Kentucky's for
each kind of place: downtown, commercial strip, industrial, residential, farmsteads,
open farmland, forest, the roads between towns, water, and the special places (malls,
schools, prisons, military, hospitals, motels and resorts), town by town: downtown
Springfield as vanilla Louisville's busy core, the rest of the city easing to West Point,
the bigger satellite towns as Muldraugh and the smallest as Rosewood (REGIONS).

    py -3 -I tools/zombie_density.py --write              plan and write SPRINGFIELD_LOTS
    py -3 -I tools/zombie_density.py --write --lots DIR   the same on another lots folder (tests)
    py -3 -I tools/zombie_density.py --plan               plan only; print the distributions
    py -3 -I tools/zombie_density.py --check              read the written cells back and check them
    py -3 -I tools/zombie_density.py --restore            put every written cell's density back
    py -3 -I tools/zombie_density.py --survey DIR         measure a lots folder (vanilla, or ours) by kind
    py -3 -I tools/zombie_density.py --compare A B        survey two folders side by side

What the game reads. Build 42 takes a chunk's zombie density from the last 1024 bytes
of its cell's lot header (LotHeader.zombieIntensity, one byte per 8 x 8 chunk, chunk x
major: byte cx * 32 + cy), multiplied at load by the sandbox's Voronoi noise
(VoronoiNoise.lua, the same for every map) and scaled by the population settings
(IsoMetaChunk.getZombieIntensity). Nothing else per map: the KnoxMap
*_ZombieSpawnMap.bmp is only an input of the compile (knoxlots turns it into these
bytes); no map file the game loads at run time (map.info, spawnpoints, objects.lua,
the spawn-select pyramid) carries a density. So this tool writes only the header
tails; the rooms, buildings and every pack are left as they are.

How much. Every chunk is given one kind by its cell's own ground-floor rooms and z0
ground (classify below), with the same code for vanilla's lots and ours. VANILLA holds,
per kind, the share of vanilla's chunks at each density byte (measured with --survey
on vanilla's Muldraugh, KY map, output/metro/zombie_density/vanilla_survey.json). A
chunk's byte is that kind's quantile at a smooth noise value: one deterministic value
noise field over the whole map (a few chunks across, as vanilla's painted hot spots
and quiet patches are) is mapped through each kind's distribution, so every kind gets
vanilla's share of each byte, and neighbouring chunks of a kind run high or low
together, as vanilla's do, instead of salt and pepper.

Town kinds (downtown, strip, industrial, residential, road) take the shares of the vanilla
town their place in the metro stands for (REGIONS, measured per town box on vanilla's
map), mixed smoothly where one gives way to the next; the special places and the wild
keep all of Kentucky's (VANILLA). Until 2026-12-05 the city got a flat boost on top
(downtown 8..10, every street 4..8): two to four times vanilla's busiest, which Joe
found far too many. Special places set by other post tools keep their intended levels:
the lake sites' density rects (tools/lake_*.json, as add_lake_resort resolved them and
recorded in output/restamp/lake_resort_density.json) are a floor under the vanilla
value; without that record the bytes inside each site's bounds are kept.

Idempotent. The first write of a cell copies its header to the backup folder; the
record (--state/written.json) holds each written cell's hash (header and pack). The
tail is a pure function of the rooms and ground, which this tool never changes, so a
rerun gives the same bytes; a cell changed since this tool wrote it stops the run
(--force to rewrite it anyway). --restore splices every backed-up tail back into its
header, so an earlier post tool (rural_life, street_life, add_lake_resort, whose
records hash the whole cell) can be rerun; then run this tool again.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
STATE = ROOT / "output" / "metro" / "zombie_density"
BACKUP = ROOT / "output" / "lot_backups" / "zombie_density"
RESORT_DENSITY = ROOT / "output" / "restamp" / "lake_resort_density.json"
RESORT_WRITTEN = ROOT / "output" / "restamp" / "lake_resort_written.json"
RESORT_BACKUP = ROOT / "output" / "lot_backups" / "lake_resort"
VANILLA_LOTS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\maps\Muldraugh, KY")
CELL = 256
CHUNK = 8
CHUNKS = 32
TAIL = 1024
SKIP = 0xFFFFFFFF
MAX_WORKERS = 3            # the user's limit for this job
MAX_LEVEL = 10             # vanilla's bytes run 0..10

# ---------------------------------------------------------------- ground (z 0) per chunk

ASPHALT = ("blends_street_01", "floors_exterior_street")
WATER = ("blends_natural_02",)
TREES = ("vegetation_trees", "jumbo_tree", "e_")

# ---------------------------------------------------------------- buildings by their rooms

HOUSE_ROOMS = {"bedroom", "livingroom", "kidsbedroom", "kitchen", "diningroom", "laundry"}
FLAT_ROOMS = {"apartment", "apartmentlobby"}
WORKS_HINTS = ("factory", "warehouse", "industrial", "shipping", "storageunit", "metalshop", "sawmill",
               "machinery", "plant", "foundry", "distillery", "brewery", "bottling", "industry")
FARM_ROOMS = {"barn", "farmstorage", "stable", "horsebox", "chickencoop", "producestorage", "haystorage",
              "pigsty", "eggstorage", "potatostorage", "agriworkerdorm", "slaughterhousepork", "cattleauction"}
SHED_ROOMS = {"shed", "garage", "garagestorage", "storage", "closet", "bathroom", "empty", "carport", "toolshed",
              "hall", "laundry", "pool", "poolhouse", "greenhouse", "storageunit", "woodshed"}
SHED_FOOTPRINT = 120
FLAT_FOOTPRINT = 320
FLAT_BEDROOMS = 4
# Special places, by any of their rooms (prefixes end in '*'). Checked in this order.
SPECIAL_ROOMS = {
    "prison": {"prisoncells", "prisonlaundry", "prisonlocker", "prisonarmory", "prisonlibrary", "prisonstorage",
               "prisonerbelongings"},
    "military": {"armytent", "armystorage"},
    "hospital": {"hospitalroom", "hospitalhallway", "hospitalstorage", "morgue"},
    "school": {"elementaryclassroom", "secondaryclassroom", "classroom*", "elementaryhall", "secondaryhall",
               "schoolgymstorage", "schoollab", "schoolstorage", "universityclassroom", "universityoffice",
               "universitylibrary", "school"},
    "lodging": {"motelroom", "motelroomoccupied", "motelreception", "motelstorage", "hotelroom*", "hotel*",
                "lodge*"},
}
SPECIAL_ORDER = ("mall", "prison", "military", "hospital", "school", "lodging")
MALL_STORES = 8            # a building with this many store rooms (or a food court) is a mall
SPECIAL_REACH = 16         # a special building's grounds: its ground floor grown by this
KINDS = ("downtown", "strip", "industrial", "residential", "farmstead", "rural_house", "road", "forest",
         "open", "water", "mall", "prison", "military", "hospital", "school", "lodging")
TOWN_KINDS = ("downtown", "strip", "industrial", "residential")
SPECIAL_KINDS = SPECIAL_ORDER

# Block kinds (64 x 64), as tools/street_life.py: the ground-floor rooms within one block
BLOCK = 64
DOWNTOWN_COVER = 0.28
TOWN_COVER = 0.05
MAJORITY = 0.5
# Countryside chunks
ROAD_SQUARES = 10          # a chunk with this many street squares (of 64) is a road
FOREST_TREES = 6           # ... with this many tree squares is forest
WATER_SQUARES = 40         # ... with this much water is water


def _match(name: str, keys) -> bool:
    for k in keys:
        if k.endswith("*"):
            if name.startswith(k[:-1]):
                return True
        elif name == k:
            return True
    return False


def building_class(rooms: list[dict]) -> str:
    """house, flats, shed, farm (barns, stables, coops), shop or works, by its rooms
    (tools/street_life.py's classes, plus farm)."""
    names = [r["name"] for r in rooms]
    homes = sum(1 for n in names if n in HOUSE_ROOMS)
    foot = sum(w * h for r in rooms if r["z"] == 0 for _, _, w, h in r["rects"])
    if any(n in FARM_ROOMS for n in names) and sum(1 for n in names if n in FARM_ROOMS) * 2 >= len(names) - homes:
        return "farm" if homes * 2 < len(names) else "house"
    if not homes and foot <= SHED_FOOTPRINT and all(n in SHED_ROOMS for n in names):
        return "shed"
    if any(n in FLAT_ROOMS for n in names):
        return "flats"
    if homes and homes * 2 >= len(names) * 0.5:
        beds = sum(1 for n in names if n in ("bedroom", "kidsbedroom"))
        return "flats" if foot > FLAT_FOOTPRINT or beds >= FLAT_BEDROOMS * 2 else "house"
    works = sum(1 for n in names if any(k in n for k in WORKS_HINTS))
    return "works" if works * 2 >= len(names) else "shop"


def special_of(rooms: list[dict]) -> str | None:
    names = [r["name"] for r in rooms]
    stores = sum(1 for n in names if n.endswith("store") or n in ("foodcourt", "departmentstore"))
    if "foodcourt" in names or stores >= MALL_STORES:
        return "mall"
    for kind in SPECIAL_ORDER[1:]:
        if any(_match(n, SPECIAL_ROOMS[kind]) for n in names):
            return kind
    return None


# ---------------------------------------------------------------- lots I/O

def cell_names(ck) -> tuple[str, str]:
    return f"{ck[0]}_{ck[1]}.lotheader", f"world_{ck[0]}_{ck[1]}.lotpack"


def cell_sha(folder: Path, ck) -> str | None:
    hn, pn = cell_names(ck)
    if not (Path(folder) / hn).exists() or not (Path(folder) / pn).exists():
        return None
    d = hashlib.sha256()
    for n in (hn, pn):
        d.update((Path(folder) / n).read_bytes())
    return d.hexdigest()


def list_cells(folder: Path) -> list[tuple[int, int]]:
    out = []
    for hp in Path(folder).glob("*.lotheader"):
        m = re.fullmatch(r"(-?\d+)_(-?\d+)", hp.stem)
        if m and (Path(folder) / f"world_{hp.stem}.lotpack").exists():
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(out)


def tail_grid(tail: bytes) -> np.ndarray:
    """The header's 1024 density bytes as a [cy, cx] grid (the file is chunk x major)."""
    return np.frombuffer(bytes(tail), np.uint8).reshape(CHUNKS, CHUNKS).T.copy()


def grid_tail(grid: np.ndarray) -> bytes:
    return np.ascontiguousarray(np.asarray(grid, np.uint8).T).tobytes()


def ground_z0(pack: Path, lo: int, hi: int, names: list[str]) -> dict:
    """Per chunk [cy, cx]: street, tree, water and filled squares at z 0, read from the pack
    without decoding the levels above."""
    kind = np.zeros(len(names) + 1, np.uint8)       # 1 asphalt, 2 water, 4 tree
    for i, n in enumerate(names):
        if n.startswith(ASPHALT):
            kind[i] |= 1
        if n.startswith(WATER):
            kind[i] |= 2
        if n.startswith(TREES):
            kind[i] |= 4
    out = {k: np.zeros((CHUNKS, CHUNKS), np.int16) for k in ("road", "water", "tree", "filled")}
    if lo > 0 or hi < 0:
        return out
    data = pack.read_bytes()
    if data[:4] != b"LOTP":
        raise SystemExit(f"not a lot pack: {pack}")
    count = struct.unpack_from("<I", data, 8)[0]
    offs = struct.unpack_from(f"<{count}Q", data, 12)
    first = (0 - lo) * 64
    last = first + 64
    nn = len(names)
    end = len(data)
    for i in range(count):
        cx, cy = divmod(i, CHUNKS)
        a = offs[i]
        b = offs[i + 1] if i + 1 < count else end
        if a >= end or b > end or a >= b:
            continue
        pos, idx = a, 0
        road = water = tree = filled = 0
        while pos + 4 <= b and idx < last:
            n = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            if n == SKIP:
                idx += struct.unpack_from("<I", data, pos)[0]
                pos += 4
                continue
            if idx >= first and n >= 2:
                vals = struct.unpack_from(f"<{n}I", data, pos)
                filled += 1
                t0 = vals[1]
                f0 = kind[t0] if t0 < nn else 0
                fa = 0
                for t in vals[1:]:
                    if t < nn:
                        fa |= kind[t]
                if f0 & 1 or fa & 1:
                    road += 1
                if f0 & 2:
                    water += 1
                if fa & 4:
                    tree += 1
            pos += 4 * n
            idx += 1
        out["road"][cy, cx] = road
        out["water"][cy, cx] = water
        out["tree"][cy, cx] = tree
        out["filled"][cy, cx] = filled
    return out


# ---------------------------------------------------------------- classify

def _blocks(bidx: np.ndarray, bcls: list[str]) -> list[list[str | None]]:
    """The kind of each 64 x 64 block, [bj][bi], from the ground-floor rooms within one
    block of it (tools/street_life.py's rule), with strips and downtown blocks whose
    commercial floor is mostly works called industrial."""
    nb = CELL // BLOCK
    order = {"shop": 0, "works": 1, "house": 2, "shed": 2, "flats": 3, "farm": 4}
    area = np.zeros((5, nb, nb))
    bmap = np.array([order[c] for c in bcls] or [0], np.int32)
    for j in range(nb):
        for i in range(nb):
            sub = bidx[j * BLOCK:(j + 1) * BLOCK, i * BLOCK:(i + 1) * BLOCK]
            v = sub[sub >= 0]
            if v.size:
                area[:, j, i] = np.bincount(bmap[v], minlength=5)
    out = []
    for j in range(nb):
        row = []
        for i in range(nb):
            j0, j1, i0, i1 = max(0, j - 1), min(nb, j + 2), max(0, i - 1), min(nb, i + 2)
            a = area[:, j0:j1, i0:i1].sum(axis=(1, 2))
            tot = (j1 - j0) * (i1 - i0) * BLOCK * BLOCK
            foot = a[:4].sum()
            cover = foot / tot
            com = (a[0] + a[1]) / foot if foot else 0
            res = (a[2] + a[3]) / foot if foot else 0
            if com >= MAJORITY and cover >= TOWN_COVER:
                if a[1] > a[0]:
                    row.append("industrial")
                elif cover >= DOWNTOWN_COVER:
                    row.append("downtown")
                else:
                    row.append("strip")
            elif res >= MAJORITY and cover >= TOWN_COVER:
                row.append("residential")
            else:
                row.append(None)
        out.append(row)
    return out


def classify(h: dict, ground: dict) -> np.ndarray:
    """Every chunk's kind (an index into KINDS), [cy, cx], from the header's rooms and the z 0 ground."""
    rooms = h["rooms"]
    bidx = np.full((CELL, CELL), -1, np.int32)
    bcls, bspec = [], []
    special = np.zeros((CELL, CELL), np.int8)          # 1 + index in SPECIAL_ORDER
    roomsq = np.zeros((CELL, CELL), bool)
    in_building = set()
    for ids in h["buildings"]:
        rs = [rooms[i] for i in ids if i < len(rooms)]
        in_building.update(ids)
        if not rs:
            continue
        k = len(bcls)
        bcls.append(building_class(rs))
        sp = special_of(rs)
        bspec.append(sp)
        for r in rs:
            if r["z"] != 0:
                continue
            for a, b, w, hh in r["rects"]:
                if w <= 0 or hh <= 0:
                    continue
                bidx[b:b + hh, a:a + w] = k
                roomsq[b:b + hh, a:a + w] = True
                if sp:
                    s = SPECIAL_ORDER.index(sp) + 1
                    y0, y1 = max(0, b - SPECIAL_REACH), min(CELL, b + hh + SPECIAL_REACH)
                    x0, x1 = max(0, a - SPECIAL_REACH), min(CELL, a + w + SPECIAL_REACH)
                    cur = special[y0:y1, x0:x1]
                    np.copyto(cur, s, where=(cur == 0) | (cur > s))
    for i, r in enumerate(rooms):
        if r["z"] == 0 and i not in in_building:
            for a, b, w, hh in r["rects"]:
                roomsq[b:b + hh, a:a + w] = True
    blocks = _blocks(bidx, bcls)
    # per chunk: rooms by building class
    farm = np.zeros((CELL, CELL), bool)
    house = np.zeros((CELL, CELL), bool)
    if bcls:
        cl = np.array(bcls + ["none"])
        farm = (cl[bidx] == "farm") & (bidx >= 0)
        house = np.isin(cl[bidx], ("house", "flats", "shop", "works")) & (bidx >= 0)

    def per_chunk(m):
        return m.reshape(CHUNKS, CHUNK, CHUNKS, CHUNK).sum(axis=(1, 3))

    farm_c = per_chunk(farm)
    house_c = per_chunk(house)
    room_c = per_chunk(roomsq)
    spec_c = special.reshape(CHUNKS, CHUNK, CHUNKS, CHUNK)
    out = np.zeros((CHUNKS, CHUNKS), np.uint8)
    K = {k: i for i, k in enumerate(KINDS)}
    # a farmstead's yard: within one chunk of a farm building
    farm_near = _grow_chunks(farm_c > 0, 1)
    house_near = _grow_chunks(house_c > 0, 1)
    for cy in range(CHUNKS):
        for cx in range(CHUNKS):
            s = spec_c[cy, :, cx, :]
            s = s[s > 0]
            if s.size:
                out[cy, cx] = K[SPECIAL_ORDER[int(s.min()) - 1]]
                continue
            b = blocks[cy * CHUNK // BLOCK][cx * CHUNK // BLOCK]
            if b is not None:
                out[cy, cx] = K[b]
            elif ground["water"][cy, cx] >= WATER_SQUARES and room_c[cy, cx] == 0:
                out[cy, cx] = K["water"]
            elif farm_near[cy, cx]:
                out[cy, cx] = K["farmstead"]
            elif house_near[cy, cx] or room_c[cy, cx]:
                out[cy, cx] = K["rural_house"]
            elif ground["road"][cy, cx] >= ROAD_SQUARES:
                out[cy, cx] = K["road"]
            elif ground["tree"][cy, cx] >= FOREST_TREES:
                out[cy, cx] = K["forest"]
            else:
                out[cy, cx] = K["open"]
    return out


def _grow_chunks(m: np.ndarray, r: int) -> np.ndarray:
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx or dy:
                sh = np.zeros_like(m)
                ys = slice(max(0, dy), CHUNKS + min(0, dy))
                yd = slice(max(0, -dy), CHUNKS + min(0, -dy))
                xs = slice(max(0, dx), CHUNKS + min(0, dx))
                xd = slice(max(0, -dx), CHUNKS + min(0, -dx))
                sh[ys, xs] = m[yd, xd]
                out |= sh
    return out


def read_cell(folder: Path, ck) -> tuple[dict, dict, np.ndarray]:
    hn, pn = cell_names(ck)
    h = p.read_header(Path(folder) / hn)
    g = ground_z0(Path(folder) / pn, h["lo"], h["hi"], h["names"])
    return h, g, tail_grid(h["chunks"])


# ---------------------------------------------------------------- survey

def survey_cell(job: dict) -> dict:
    ck = tuple(job["ck"])
    h, g, dens = read_cell(Path(job["src"]), ck)
    kinds = classify(h, g)
    return {"ck": ck, "kind": kinds, "dens": dens, "tree": g["tree"].astype(np.uint8),
            "road": g["road"].astype(np.uint8), "filled": g["filled"].astype(np.uint8)}


def default_jobs() -> int:
    return max(1, min(MAX_WORKERS, (os.cpu_count() or 4) - 2))


def run_pool(fn, jobs: list, workers: int, label_: str) -> list:
    workers = max(1, min(workers, MAX_WORKERS))
    if workers <= 1 or len(jobs) <= 1:
        return [fn(j) for j in jobs]
    out = []
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(fn, jobs, chunksize=8)):
            out.append(r)
            if (i + 1) % 500 == 0:
                print(f"  {label_}: {i + 1}/{len(jobs)} ({time.time() - t0:.0f} s)", flush=True)
    return out


def world_grids(results: list) -> dict:
    """Stitch per-cell results into world chunk grids (origin at the lowest cell)."""
    cx0 = min(r["ck"][0] for r in results)
    cy0 = min(r["ck"][1] for r in results)
    cx1 = max(r["ck"][0] for r in results)
    cy1 = max(r["ck"][1] for r in results)
    W, H = (cx1 - cx0 + 1) * CHUNKS, (cy1 - cy0 + 1) * CHUNKS
    out = {"origin": (cx0, cy0),
           "kind": np.full((H, W), 255, np.uint8), "dens": np.zeros((H, W), np.uint8),
           "tree": np.zeros((H, W), np.uint8), "road": np.zeros((H, W), np.uint8),
           "filled": np.zeros((H, W), np.uint8)}
    for r in results:
        x, y = (r["ck"][0] - cx0) * CHUNKS, (r["ck"][1] - cy0) * CHUNKS
        for k in ("kind", "dens", "tree", "road", "filled"):
            out[k][y:y + CHUNKS, x:x + CHUNKS] = r[k]
    return out


def summarize(G: dict) -> dict:
    """Per kind: chunks, mean, the share at each byte, quantiles, how much of it is in
    hot spots, and how alike neighbours of a kind are (correlation at 1, 2, 4, 8 chunks)."""
    kind, dens = G["kind"], G["dens"].astype(np.float64)
    out = {}
    for ki, name in enumerate(KINDS):
        m = kind == ki
        n = int(m.sum())
        if not n:
            continue
        v = dens[m]
        hist = np.bincount(v.astype(int), minlength=MAX_LEVEL + 1)
        corr = {}
        for d in (1, 2, 4, 8):
            a, b = [], []
            for axis in (0, 1):
                mm = m & np.roll(m, -d, axis=axis)
                if axis == 0:
                    mm[-d:, :] = False
                else:
                    mm[:, -d:] = False
                a.append(dens[mm])
                b.append(np.roll(dens, -d, axis=axis)[mm])
            a, b = np.concatenate(a), np.concatenate(b)
            corr[d] = round(float(np.corrcoef(a, b)[0, 1]), 3) if a.size > 10 and a.std() > 0 and b.std() > 0 else None
        out[name] = {"chunks": n, "mean": round(float(v.mean()), 3),
                     "share": [round(float(c) / n, 5) for c in hist],
                     "q": {q: float(np.quantile(v, q / 100)) for q in (10, 25, 50, 75, 90, 95, 99)},
                     "zero": round(float((v == 0).mean()), 4), "hot": round(float((v >= 4).mean()), 4),
                     "corr": corr}
    return out


def survey(folder: Path, workers: int, cells: list | None = None) -> tuple[dict, dict]:
    cells = cells or list_cells(folder)
    jobs = [{"ck": list(ck), "src": str(folder)} for ck in cells]
    res = run_pool(survey_cell, jobs, workers, "survey")
    G = world_grids(res)
    return G, summarize(G)


# ---------------------------------------------------------------- vanilla (measured, not guessed)
# zombie_density.py --survey on vanilla's Muldraugh, KY map (all 4065 cells, 4.16 M chunks);
# the full result, with quantiles and neighbour correlations, is
# output/metro/zombie_density/vanilla_survey.json. The share of a kind's chunks at each
# density byte 0, 1, 2 ... (the rest 0).
VANILLA = {
    "downtown": [0.1045, 0.0797, 0.3837, 0.1589, 0.2267, 0.0092, 0.0105, 0.0269],  # 3714 chunks, mean 2.528
    "strip": [0.4159, 0.1499, 0.2834, 0.0955, 0.044, 0.0017, 0.0019, 0.006, 0.0002, 0.0001, 0.0014],  # 42620, 1.258
    "industrial": [0.5848, 0.1448, 0.1912, 0.0256, 0.0368, 0.0016, 0.0048, 0.0104],  # 1250 chunks, mean 0.861
    "residential": [0.2427, 0.1765, 0.5162, 0.0473, 0.013, 0.0008, 0.0012, 0.0023],  # 57964 chunks, mean 1.430
    "farmstead": [0.388, 0.3704, 0.2359, 0.0012, 0.0007, 0.001, 0.0009, 0.0015, 0.0003],  # 5832 chunks, mean 0.872
    "rural_house": [0.2741, 0.3081, 0.3709, 0.0208, 0.0181, 0.0008, 0.0014, 0.0036, 0.0001, 0.0001, 0.0021],  # 1.244
    "road": [0.818, 0.0537, 0.0704, 0.0479, 0.0069, 0.0005, 0.0006, 0.0011, 0.0001, 0.0001, 0.0006],  # 79833, 0.387
    "forest": [0.9977, 0.0009, 0.0006, 0.0007],  # 1735203 chunks, mean 0.005
    "open": [0.9902, 0.0041, 0.0034, 0.0016, 0.0004, 0.0, 0.0001, 0.0001, 0.0, 0.0, 0.0001],  # 2054502, 0.020
    "water": [0.994, 0.0027, 0.0017, 0.0013, 0.0001],  # 144099 chunks, mean 0.012
    "mall": [0.073, 0.1297, 0.4109, 0.1215, 0.2471, 0.0014, 0.0041, 0.0123],  # 1465 chunks, mean 2.422
    "prison": [0.3176, 0.0789, 0.127, 0.0676, 0.085, 0.0584, 0.0768, 0.1885],  # 976 chunks, mean 2.949
    "military": [0.0253, 0.0168, 0.0238, 0.028, 0.0589, 0.0337, 0.0673, 0.3422, 0.0393, 0.0575, 0.3071],  # 713, 7.255
    "hospital": [0.1873, 0.0475, 0.1438, 0.1755, 0.4459],  # 758 chunks, mean 2.645
    "school": [0.4354, 0.1436, 0.222, 0.0659, 0.1332],  # 2793 chunks, mean 1.318
    "lodging": [0.2246, 0.1339, 0.3915, 0.1134, 0.1307, 0.0005, 0.0022, 0.0032],  # 1852 chunks, mean 1.818
}


def cdf_table() -> np.ndarray:
    """[kind, level] cumulative shares, each row ending at exactly 1."""
    t = np.zeros((len(KINDS), MAX_LEVEL + 1))
    for i, k in enumerate(KINDS):
        s = np.zeros(MAX_LEVEL + 1)
        v = VANILLA[k]
        s[:len(v)] = v
        s = s / s.sum()
        t[i] = np.cumsum(s)
        t[i, -1] = 1.0
    return t


CDF = cdf_table()

# ---------------------------------------------------------------- the noise field
# A Gaussian field over world chunks: at each octave, lattice points SPACING chunks
# apart hold N(0, 1) values from a hash of their position; between them the four
# corners are blended with smoothstep weights divided by the root of their squares'
# sum, so the field is exactly N(0, 1) everywhere and smooth. The octaves are summed
# the same way. Phi of it is uniform on [0, 1), and a kind's level is its vanilla
# quantile there. The spacings and weights were tuned so the neighbour correlations
# of the levels match vanilla's within a kind (summarize()'s 'corr' at 1, 2, 4 and 8
# chunks: vanilla residential 0.85 0.66 0.41 0.21, strip 0.89 0.74 0.51 0.27; this
# field on one kind 0.86 0.69 0.44 0.21 and 0.88 0.73 0.46 0.22). Vanilla's rare
# patches in open country, forest, water and on the roads between towns are larger
# (open 0.90 0.76 0.57 0.35, road 0.92 0.82 0.68 0.53), so those kinds read a second,
# coarser field (open 0.94 0.85 0.64 0.36, road 0.96 0.90 0.78 0.56).
OCTAVES = ((10, 1.0), (3, 0.7))        # (spacing in chunks, weight): towns, buildings, special places
WILD_OCTAVES = ((20, 1.0), (5, 0.3))   # road, forest, open, water
WILD_KINDS = ("road", "forest", "open", "water")
SALT = 0x5EED_2D0A_2E5_1993

M64 = (1 << 64) - 1


def _hash_u(xs: np.ndarray, ys: np.ndarray, salt: int) -> np.ndarray:
    """A per-point hash in (0, 1), vectorised splitmix64."""
    with np.errstate(over="ignore"):
        z = (xs.astype(np.int64).astype(np.uint64) * np.uint64(0x9E3779B97F4A7C15)) \
            ^ (ys.astype(np.int64).astype(np.uint64) * np.uint64(0xC2B2AE3D27D4EB4F))
        z ^= np.uint64(salt & M64)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        z = z ^ (z >> np.uint64(31))
    return ((z >> np.uint64(11)).astype(np.float64) + 0.5) / float(1 << 53)


def _gauss(xs: np.ndarray, ys: np.ndarray, salt: int) -> np.ndarray:
    u1 = _hash_u(xs, ys, salt)
    u2 = _hash_u(xs, ys, salt ^ 0xA5A5_5A5A_DEAD_BEEF)
    return np.sqrt(-2.0 * np.log(u1)) * np.cos(2.0 * np.pi * u2)


def _phi(x: np.ndarray) -> np.ndarray:
    """The standard normal CDF (erf by Abramowitz and Stegun 7.1.26, error < 1.5e-7)."""
    z = np.abs(x) / math.sqrt(2.0)
    t = 1.0 / (1.0 + 0.3275911 * z)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t
               + 0.254829592) * t * np.exp(-z * z)
    return 0.5 * (1.0 + np.sign(x) * y)


def field(X: np.ndarray, Y: np.ndarray, octaves=None, salt: int = SALT) -> np.ndarray:
    """The uniform [0, 1) noise at world chunks (X, Y) (cell * 32 + chunk)."""
    octaves = OCTAVES if octaves is None else octaves
    total = np.zeros(np.broadcast(X, Y).shape)
    wsum = 0.0
    for o, (s, w) in enumerate(octaves):
        gx, fx = np.divmod(X, s)
        gy, fy = np.divmod(Y, s)
        tx = fx / s
        ty = fy / s
        sx = tx * tx * (3 - 2 * tx)
        sy = ty * ty * (3 - 2 * ty)
        acc = np.zeros_like(total)
        ws = np.zeros_like(total)
        for dx, wx in ((0, 1 - sx), (1, sx)):
            for dy, wy in ((0, 1 - sy), (1, sy)):
                k = wx * wy
                acc += k * _gauss(gx + dx, gy + dy, salt + o)
                ws += k * k
        total += w * acc / np.sqrt(ws)
        wsum += w * w
    return _phi(total / math.sqrt(wsum))


# ---------------------------------------------------------------- vanilla's towns, one by one
# Springfield is set town by town to vanilla's own towns (Joe, 2026-12-05: "on par with
# vanilla", downtown the busiest, the outer towns quieter as they get smaller). The shares
# are measured the same way as VANILLA, on the Muldraugh, KY map's chunks inside each
# town's box (output/metro/zombie_density/vanilla_grids.npz, chunk boxes x0, y0, x1, y1):
# Louisville's busy core (1500..1780, 140..300), all of Louisville (1480..1800, 120..460),
# West Point (1340..1540, 800..900), Muldraugh (1280..1500, 1080..1360) and Rosewood
# (940..1080, 1360..1520). Kinds a town has too few chunks of fall back to VANILLA.
# Town means (downtown, strip, industrial, residential, road chunks together): Louisville
# core 1.84, Louisville 1.66, West Point 1.03, Muldraugh 0.95, Rosewood 0.87.
REGIONS = {
    "louisville_core": {
        "downtown": [0.1032, 0.0799, 0.3911, 0.1465, 0.2312, 0.0094, 0.0108, 0.0278],  # 3603 chunks, mean 2.533
        "strip": [0.2153, 0.1574, 0.3893, 0.1188, 0.1109, 0.0022, 0.0022, 0.0039],  # 10758, 1.788
        "industrial": [0.1875, 0.2031, 0.2865, 0.1146, 0.2083],  # 192, 1.953
        "residential": [0.1581, 0.1451, 0.603, 0.0532, 0.0295, 0.0019, 0.0035, 0.0057],  # 13414, 1.699
        "road": [0.2984, 0.1697, 0.2686, 0.2379, 0.0217, 0.0016, 0.0, 0.002],  # 2446, 1.530
    },
    "louisville": {
        "downtown": [0.1032, 0.0799, 0.3911, 0.1465, 0.2312, 0.0094, 0.0108, 0.0278],  # 3603, 2.533
        "strip": [0.2748, 0.1494, 0.362, 0.1219, 0.0841, 0.0021, 0.0021, 0.0036],  # 15391, 1.624
        "industrial": [0.1875, 0.2031, 0.2865, 0.1146, 0.2083],  # 192, 1.953
        "residential": [0.1816, 0.1575, 0.5903, 0.0523, 0.0124, 0.0011, 0.0017, 0.0031],  # 36242, 1.582
        "road": [0.3926, 0.1581, 0.2646, 0.1718, 0.0113, 0.0007, 0.0, 0.0009],  # 5744, 1.258
    },
    "west_point": {
        "downtown": [0.1032, 0.0799, 0.3911, 0.1465, 0.2312, 0.0094, 0.0108, 0.0278],  # Louisville's
        "strip": [0.4716, 0.1542, 0.2805, 0.0721, 0.0105, 0.0032, 0.0042, 0.0037],  # 1900, 1.041
        "residential": [0.3889, 0.2262, 0.3536, 0.0308, 0.0005],  # 3767, 1.028
        "road": [0.8016, 0.1007, 0.0587, 0.0215, 0.0029, 0.0059, 0.0059, 0.0029],  # 1023, 0.379
    },
    "muldraugh": {
        "downtown": [0.5262, 0.1874, 0.2284, 0.057, 0.0011],  # a small town's main street: its strip
        "strip": [0.5262, 0.1874, 0.2284, 0.057, 0.0011],  # 4510, 0.820
        "industrial": [0.651, 0.1667, 0.1823],  # Muldraugh + Riverside, 192, 0.531
        "residential": [0.3068, 0.2647, 0.3877, 0.0275, 0.0134],  # 2546, 1.176
        "road": [0.7359, 0.096, 0.126, 0.0418, 0.0003],  # 3540, 0.475
    },
    "rosewood": {
        "downtown": [0.5562, 0.1116, 0.2545, 0.0668, 0.0108],  # its strip
        "strip": [0.5562, 0.1116, 0.2545, 0.0668, 0.0108],  # 2499, 0.864
        "industrial": [0.651, 0.1667, 0.1823],  # Muldraugh + Riverside
        "residential": [0.4444, 0.1828, 0.3728],  # 558, 0.928
        "road": [0.8797, 0.0332, 0.0328, 0.0272, 0.003, 0.0022, 0.0069, 0.0151],  # 2320, 0.350
    },
}
REGION_NAMES = tuple(REGIONS)


def region_cdf(region: str) -> np.ndarray:
    """[kind, level] cumulative shares for a town: its own where measured, else VANILLA's."""
    t = CDF.copy()
    for k, v in REGIONS[region].items():
        s = np.zeros(MAX_LEVEL + 1)
        s[:len(v)] = v
        t[KINDS.index(k)] = np.cumsum(s / s.sum())
        t[KINDS.index(k), -1] = 1.0
    return t


REGION_CDF = np.stack([region_cdf(r) for r in REGION_NAMES])     # [region, kind, level]

# The developed part of Springfield in live city tiles (an ellipse; Battlefield is in it,
# the satellite towns are not). Inside CITY_CORE_RADIUS the city is Louisville's busy core,
# easing to all of Louisville by CITY_INNER_RADIUS and to West Point by CITY_MID_RADIUS;
# from CITY_FULL_RADIUS to the edge it eases out to the country.
CITY_CENTER = (51800, 48700)
CITY_RADII = (7200, 8100)
CITY_CORE_RADIUS = 0.18
CITY_INNER_RADIUS = 0.35
CITY_MID_RADIUS = 0.55
CITY_FULL_RADIUS = 0.72
# The satellite towns, by size (tools/wealth.py's tiers): the bigger ones as Muldraugh,
# the smallest as Rosewood. Town kinds out in the country (a strip on a highway) are Rosewood's.
TOWN_REGION = {"nixa": "muldraugh", "ozark": "muldraugh", "republic": "muldraugh",
               "rogersville": "muldraugh", "willard": "rosewood", "strafford": "rosewood",
               "caverns": "rosewood"}
COUNTRY_REGION = "rosewood"
TOWN_EDGE = 600     # tiles over which a town's own region eases out to the country's


def _smooth(t: np.ndarray) -> np.ndarray:
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _town_boxes() -> list:
    """[(x0, y0, x1, y1, region)] live tiles, the towns' boxes and extra boxes."""
    try:
        towns = lots_target.towns()
    except Exception:
        return []
    out = []
    for t in towns:
        r = TOWN_REGION.get(t.key)
        if r:
            out += [(*b, r) for b in (t.box,) + tuple(t.extra)]
    return out


_TOWNS = None


def town_boxes() -> list:
    global _TOWNS
    if _TOWNS is None:
        _TOWNS = _town_boxes()
    return _TOWNS


def region_weights(wx: np.ndarray, wy: np.ndarray) -> np.ndarray:
    """[region, ...] mixing weights (summing to 1) at live tiles (wx, wy)."""
    w = np.zeros((len(REGION_NAMES),) + wx.shape)
    ix = {r: i for i, r in enumerate(REGION_NAMES)}
    # Outside the city: the country, or a town (easing out over TOWN_EDGE past its box).
    w[ix[COUNTRY_REGION]] = 1.0
    for x0, y0, x1, y1, r in town_boxes():
        dx = np.maximum(np.maximum(x0 - wx, wx - x1), 0)
        dy = np.maximum(np.maximum(y0 - wy, wy - y1), 0)
        t = _smooth(1 - np.hypot(dx, dy) / TOWN_EDGE)
        t = np.minimum(t, w[ix[COUNTRY_REGION]])
        w[ix[COUNTRY_REGION]] -= t
        w[ix[r]] += t
    # The city: core -> Louisville -> West Point by radius, eased into the outside at its edge.
    radius = np.hypot((wx - CITY_CENTER[0]) / CITY_RADII[0], (wy - CITY_CENTER[1]) / CITY_RADII[1])
    core = 1 - _smooth((radius - CITY_CORE_RADIUS) / (CITY_INNER_RADIUS - CITY_CORE_RADIUS))
    mid = _smooth((radius - CITY_INNER_RADIUS) / (CITY_MID_RADIUS - CITY_INNER_RADIUS))
    city = 1 - _smooth((radius - CITY_FULL_RADIUS) / (1 - CITY_FULL_RADIUS))
    inside = np.zeros_like(w)
    inside[ix["louisville_core"]] = core
    inside[ix["louisville"]] = (1 - core) * (1 - mid)
    inside[ix["west_point"]] = (1 - core) * mid
    return city * inside + (1 - city) * w


def levels_for(kinds: np.ndarray, ck) -> np.ndarray:
    """Density in cell ck, [cy, cx]: each chunk's kind at its noise value, through the
    shares of the vanilla town(s) its place in the metro stands for."""
    cx = np.arange(CHUNKS)
    X, Y = np.meshgrid(ck[0] * CHUNKS + cx, ck[1] * CHUNKS + cx)
    wild = np.isin(kinds, [KINDS.index(k) for k in WILD_KINDS])
    u = field(X, Y)
    if wild.any():
        u = np.where(wild, field(X, Y, WILD_OCTAVES, SALT ^ 0x3C3C_0F0F_7777_1111), u)
    wx, wy = (X + 0.5) * CHUNK, (Y + 0.5) * CHUNK
    wts = region_weights(wx, wy)                                     # [region, cy, cx]
    ki = kinds.astype(np.intp)
    rows = np.einsum("ryx,ryxl->yxl", wts, REGION_CDF[:, ki])        # mixed CDF per chunk
    return (u[..., None] >= rows).sum(axis=-1).clip(0, MAX_LEVEL).astype(np.uint8)


# The lake sites (tools/lake_*.json): without add_lake_resort's rect record, the bytes inside
# each site's bounds are kept as a floor (the resort set them; both lie outside the city).
def site_boxes() -> list:
    out = []
    for f in sorted(TOOLS.glob("lake_*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            ax, ay = d["anchor"]
            b0, b1, b2, b3 = d["bounds"]
            out.append((ax + b0, ay + b1, ax + b2, ay + b3))
        except Exception:
            continue
    return out


# ---------------------------------------------------------------- the lake sites' floor

def load_written(path: Path) -> dict:
    return json.loads(Path(path).read_text()) if Path(path).exists() else {}


def load_resort_rects(path: Path = RESORT_DENSITY) -> list | None:
    """[(x, y, w, h, level)] world rects add_lake_resort recorded, or None when it left no record."""
    if not Path(path).exists():
        return None
    d = json.loads(Path(path).read_text())
    return [(*[int(v) for v in r["rect"]], int(r["level"])) for r in d.get("rects", [])]


def rects_floor(ck, rects: list) -> np.ndarray:
    """The highest rect level over each chunk of ck, [cy, cx] (any chunk a rect touches)."""
    out = np.zeros((CHUNKS, CHUNKS), np.uint8)
    bx, by = ck[0] * CELL, ck[1] * CELL
    for x, y, w, h, level in rects:
        if w <= 0 or h <= 0:
            continue
        cx0 = max(0, (x - bx) // CHUNK)
        cx1 = min(CHUNKS, -(-(x + w - bx) // CHUNK))
        cy0 = max(0, (y - by) // CHUNK)
        cy1 = min(CHUNKS, -(-(y + h - by) // CHUNK))
        if cx1 > cx0 and cy1 > cy0:
            sub = out[cy0:cy1, cx0:cx1]
            np.maximum(sub, min(int(level), 255), out=sub)
    return out


def raised_floor(pre: bytes, base: bytes) -> np.ndarray:
    """Without the rect record: the chunks the lake resort raised (its result above its
    backup) keep its level."""
    a, b = tail_grid(pre), tail_grid(base)
    return np.where(a > b, a, 0).astype(np.uint8)


# ---------------------------------------------------------------- plan and write (per cell)

def header_tail(path: Path) -> bytes:
    data = Path(path).read_bytes()
    if data[:4] != b"LOTH" or len(data) < TAIL:
        raise SystemExit(f"not a lot header: {path}")
    return data[-TAIL:]


def splice(path: Path, tail: bytes) -> None:
    """Replace the header's last 1024 bytes (its chunk densities), nothing else."""
    if len(tail) != TAIL:
        raise SystemExit(f"density tail of {len(tail)} bytes")
    p.read_header(Path(path))                 # refuses anything that is not a whole header
    data = Path(path).read_bytes()
    p.save_bytes(Path(path), data[:-TAIL] + bytes(tail))


def backup_first_touch(folder: Path, backup_dir: Path, ck) -> Path:
    """The header as it was before this tool first wrote it (the pack is never written)."""
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    name = cell_names(ck)[0]
    target = backup_dir / name
    if not target.exists():
        tmp = target.with_name(target.name + ".part")
        shutil.copy2(Path(folder) / name, tmp)
        tmp.replace(target)
    return target


def floor_for(job: dict, ck, cur: np.ndarray) -> np.ndarray:
    if job.get("rects"):
        return rects_floor(ck, job["rects"])
    if job.get("resort_base"):
        own = Path(job["backup"]) / cell_names(ck)[0]
        pre = header_tail(own) if own.exists() else grid_tail(cur)
        return raised_floor(pre, header_tail(Path(job["resort_base"])))
    if job.get("keep"):
        own = Path(job["backup"]) / cell_names(ck)[0]
        pre = tail_grid(header_tail(own)) if own.exists() else cur
        out = np.zeros((CHUNKS, CHUNKS), np.uint8)
        bx, by = ck[0] * CELL, ck[1] * CELL
        for x0, y0, x1, y1 in job["keep"]:
            cx0, cx1 = max(0, (x0 - bx) // CHUNK), min(CHUNKS, -(-(x1 - bx) // CHUNK))
            cy0, cy1 = max(0, (y0 - by) // CHUNK), min(CHUNKS, -(-(y1 - by) // CHUNK))
            if cx0 < cx1 and cy0 < cy1:
                out[cy0:cy1, cx0:cx1] = np.maximum(out[cy0:cy1, cx0:cx1], pre[cy0:cy1, cx0:cx1])
        return out
    return np.zeros((CHUNKS, CHUNKS), np.uint8)


def plan_cell(job: dict) -> dict:
    ck = tuple(job["ck"])
    lots = Path(job["lots"])
    own = Path(job["backup"]) / cell_names(ck)[0]
    h, g, cur = read_cell(lots, ck)
    kinds = classify(h, g)
    base = levels_for(kinds, ck)
    floor = floor_for(job, ck, cur)
    lv = np.maximum(base, floor)
    new = grid_tail(lv)
    orig = tail_grid(header_tail(own)) if own.exists() else cur
    nl = MAX_LEVEL + 1
    ki = kinds.astype(np.int64)
    out = {"ck": list(ck), "kinds": np.bincount(ki.ravel(), minlength=len(KINDS)).tolist(),
           "hist_new": np.bincount((ki * nl + np.minimum(lv, MAX_LEVEL)).ravel(), minlength=len(KINDS) * nl).tolist(),
           "hist_old": np.bincount((ki * nl + np.minimum(orig, MAX_LEVEL)).ravel(), minlength=len(KINDS) * nl).tolist(),
           "floored": int((floor > base).sum()),
           "changed": new != grid_tail(cur), "sha": None}
    if job.get("write") and (out["changed"] or own.exists()):
        backup_first_touch(lots, Path(job["backup"]), ck)
        if out["changed"]:
            splice(lots / cell_names(ck)[0], new)
        out["sha"] = cell_sha(lots, ck)
    return out


def check_cell(lots: Path, backup: Path, job: dict) -> list[str]:
    """The header is its backup save the tail, and the tail is the plan."""
    ck = tuple(job["ck"])
    key = f"{ck[0]}_{ck[1]}"
    hn = cell_names(ck)[0]
    own = Path(backup) / hn
    if not own.exists():
        return [f"{key}: no backup"]
    now, was = (Path(lots) / hn).read_bytes(), own.read_bytes()
    problems = []
    if now[:-TAIL] != was[:-TAIL]:
        problems.append(f"{key}: rooms, buildings or tiles differ from the backup")
    if plan_cell({**job, "write": False})["changed"]:
        problems.append(f"{key}: density is not the plan")
    return problems


# ---------------------------------------------------------------- the run

def jobs_for(lots: Path, backup: Path, cells: list, write: bool, resort_density: Path,
             resort_written: Path, resort_backup: Path) -> list:
    rects = load_resort_rects(resort_density)
    resort_cells = {tuple(int(v) for v in k.split("_")) for k in load_written(resort_written)}
    sites = site_boxes() if rects is None else []
    jobs = []
    for ck in cells:
        j = {"ck": list(ck), "lots": str(lots), "backup": str(backup), "write": write}
        if rects is not None:
            mine = [r for r in rects if r[0] < (ck[0] + 1) * CELL and r[0] + r[2] > ck[0] * CELL
                    and r[1] < (ck[1] + 1) * CELL and r[1] + r[3] > ck[1] * CELL]
            if mine:
                j["rects"] = mine
        elif tuple(ck) in resort_cells and (Path(resort_backup) / cell_names(ck)[0]).exists():
            j["resort_base"] = str(Path(resort_backup) / cell_names(ck)[0])
        else:
            keep = [b for b in sites if b[0] < (ck[0] + 1) * CELL and b[2] > ck[0] * CELL
                    and b[1] < (ck[1] + 1) * CELL and b[3] > ck[1] * CELL]
            if keep:
                j["keep"] = keep
        jobs.append(j)
    return jobs


def tally(results: list) -> dict:
    """Per kind: chunks, mean and shares before and after, against vanilla."""
    nk, nl = len(KINDS), MAX_LEVEL + 1
    new = np.zeros((nk, nl), np.int64)
    old = np.zeros((nk, nl), np.int64)
    for r in results:
        new += np.array(r["hist_new"]).reshape(nk, nl)
        old += np.array(r["hist_old"]).reshape(nk, nl)
    lv = np.arange(nl)
    out = {}
    for i, k in enumerate(KINDS):
        n = int(new[i].sum())
        if not n:
            continue
        v = np.zeros(nl)
        v[:len(VANILLA[k])] = VANILLA[k]
        out[k] = {"chunks": n,
                  "mean_before": round(float((old[i] * lv).sum() / n), 3),
                  "mean_after": round(float((new[i] * lv).sum() / n), 3),
                  "mean_vanilla": round(float((v * lv).sum() / v.sum()), 3),
                  "share_before": [round(float(c) / n, 4) for c in old[i]],
                  "share_after": [round(float(c) / n, 4) for c in new[i]],
                  "share_vanilla": [round(float(c), 4) for c in v / v.sum()]}
    return out


def changed_cells(lots: Path, written: dict) -> list[str]:
    return [key for key, sha in sorted(written.items())
            if cell_sha(lots, tuple(int(v) for v in key.split("_"))) != sha]


def run(lots: Path, state: Path, backup: Path, workers: int, write: bool, force: bool,
        resort_density: Path = RESORT_DENSITY, resort_written: Path = RESORT_WRITTEN,
        resort_backup: Path = RESORT_BACKUP, cells: list | None = None) -> dict:
    lots = lots_target.guard(lots, "lots folder")
    written_path = Path(state) / "written.json"
    written = load_written(written_path)
    bad = changed_cells(lots, written)
    if bad and write and not force:
        raise SystemExit(f"REFUSED: cells changed since zombie_density wrote them: {' '.join(bad[:10])}"
                         f"{f' (+{len(bad) - 10})' if len(bad) > 10 else ''}. Restore them (--restore) "
                         "or pass --force.")
    cells = cells or list_cells(lots)
    if not cells:
        raise SystemExit(f"no lot cells in {lots}")
    t0 = time.time()
    rects = load_resort_rects(resort_density)
    jobs = jobs_for(lots, backup, cells, write, resort_density, resort_written, resort_backup)
    res = run_pool(plan_cell, jobs, workers, "zombie density")
    rep = {"lots": str(lots), "cells": len(res), "changed": sum(1 for r in res if r["changed"]),
           "floored_chunks": sum(r["floored"] for r in res),
           "resort_record": "rects" if rects is not None else ("raised chunks" if load_written(resort_written)
                                                               else "none"),
           "changed_by_others": bad, "seconds": round(time.time() - t0, 1), "kinds": tally(res)}
    Path(state).mkdir(parents=True, exist_ok=True)
    if write:
        for r in res:
            if r["sha"]:
                written[f"{r['ck'][0]}_{r['ck'][1]}"] = r["sha"]
        written_path.write_text(json.dumps(written, indent=1, sort_keys=True))
        rep["written"] = len(written)
    (Path(state) / ("report.json" if write else "plan.json")).write_text(json.dumps(rep, indent=1))
    return rep


def restore(lots: Path, state: Path, backup: Path, force: bool) -> dict:
    """Splice every backed-up tail back into its header, then drop the backups and the record."""
    lots = lots_target.guard(lots, "lots folder")
    written_path = Path(state) / "written.json"
    bad = changed_cells(lots, load_written(written_path))
    if bad and not force:
        raise SystemExit(f"REFUSED: cells changed since zombie_density wrote them: {' '.join(bad[:10])}"
                         " (--force splices the old density into them anyway)")
    done = 0
    for hp in sorted(Path(backup).glob("*.lotheader")):
        target = Path(lots) / hp.name
        if target.exists():
            tail = header_tail(hp)
            if header_tail(target) != tail:
                splice(target, tail)
            done += 1
        hp.unlink()
    if written_path.exists():
        written_path.unlink()
    return {"restored": done, "changed_by_others": bad}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="plan and write the lot headers' densities")
    mode.add_argument("--plan", action="store_true", help="plan; write nothing to the lots")
    mode.add_argument("--check", action="store_true", help="read the written cells back and check them")
    mode.add_argument("--restore", action="store_true", help="put back every density this tool changed")
    mode.add_argument("--survey", type=Path, metavar="DIR", help="measure a lots folder by kind (read only)")
    mode.add_argument("--compare", nargs="+", type=Path, metavar="DIR",
                      help="survey lots folders (read only) and print each kind's mean beside vanilla's")
    ap.add_argument("--lots", type=Path, help="lots folder (default SPRINGFIELD_LOTS)")
    ap.add_argument("--state", type=Path, default=STATE, help="written.json, report.json, plan.json")
    ap.add_argument("--backup-dir", type=Path, default=BACKUP)
    ap.add_argument("--resort-density", type=Path, default=RESORT_DENSITY,
                    help="add_lake_resort's density rects (output/restamp/lake_resort_density.json)")
    ap.add_argument("--resort-written", type=Path, default=RESORT_WRITTEN)
    ap.add_argument("--resort-backup", type=Path, default=RESORT_BACKUP)
    ap.add_argument("--jobs", type=int, default=default_jobs(), help=f"processes (at most {MAX_WORKERS})")
    ap.add_argument("--force", action="store_true", help="--write/--restore: go on over cells changed by others")
    ap.add_argument("--cells", nargs=4, type=int, metavar=("CX0", "CY0", "CX1", "CY1"),
                    help="only these cells (inclusive)")
    ap.add_argument("--out", type=Path, default=None, help="--survey/--compare: also write the json here")
    a = ap.parse_args(argv)

    def pick(folder):
        cells = list_cells(folder)
        if a.cells:
            x0, y0, x1, y1 = a.cells
            cells = [c for c in cells if x0 <= c[0] <= x1 and y0 <= c[1] <= y1]
        return cells

    if a.survey or a.compare:
        res = {}
        for folder in ([a.survey] if a.survey else a.compare):
            _, S = survey(folder, a.jobs, pick(folder))       # read only: vanilla may be surveyed
            res[str(folder)] = S
        vmean = {k: round(float(sum(i * s for i, s in enumerate(v)) / sum(v)), 3) for k, v in VANILLA.items()}
        res["vanilla_mean"] = vmean
        text = json.dumps(res, indent=1)
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(text)
        if a.compare:
            names = [str(f) for f in a.compare]
            print(f"{'kind':12s} {'vanilla':>8s} " + " ".join(f"{Path(n).name[:18]:>18s}" for n in names))
            for k in KINDS:
                row = [res[n].get(k) for n in names]
                print(f"{k:12s} {vmean[k]:8.3f} " + " ".join(
                    f"{r['mean']:8.3f} n={r['chunks']:<7d}" if r else f"{'-':>18s}" for r in row))
        else:
            print(text)
        return 0
    lots = lots_target.guard(a.lots, "lots folder") if a.lots else lots_target.lots_dir()
    if a.restore:
        print(json.dumps(restore(lots, a.state, a.backup_dir, a.force), indent=1))
        return 0
    if a.check:
        written = load_written(a.state / "written.json")
        bad = []
        cells = [tuple(int(v) for v in k.split("_")) for k in sorted(written)]
        for job in jobs_for(lots, a.backup_dir, cells, False, a.resort_density, a.resort_written,
                            a.resort_backup):
            ck = tuple(job["ck"])
            key = f"{ck[0]}_{ck[1]}"
            if cell_sha(lots, ck) != written[key]:
                bad.append(f"{key}: changed since written")
                continue
            bad += check_cell(lots, a.backup_dir, job)
        print(json.dumps({"cells": len(written), "problems": bad}, indent=1))
        return 1 if bad else 0
    rep = run(lots, a.state, a.backup_dir, a.jobs, a.write, a.force, a.resort_density, a.resort_written,
              a.resort_backup, pick(lots) if a.cells else None)
    print(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
