"""Vacant lots as vanilla's: bare dirt lots grown over.

    python tools/green_lots.py LOTS [--write] [--jobs N] [--cells A_B,...] [--report FILE]

Joe (2026-12-05): "too many blank lots; if we are not putting a building in it, 8 in 10 empty
lots should be grass and trees". The KnoxMap build lays open land it has no use for (brownfield,
construction, open ground by works) as bare dirt blends: flat brown parcels with nothing on
them, which vanilla's towns do not have.

A lot is a connected run (4-way; not a furrow or track, see furrow()) of at least MIN_LOT level-0 squares of plain dirt ground
(blends_natural_01 Dirt and Dirt_Grass, with nothing on them but ground blends): no room, no
cover, no crops, nothing standing. Per lot, a hash of its first square decides:
* GREEN_SHARE of lots become a grassed vacant lot: vanilla's dark and medium grass blends in
  patches, vanilla's grass overlays, tufts of tall grass, scattered trees and bushes (vanilla's
  own placeholder trees, the game picks the species). No tree or bush within EDGE_CLEAR squares
  of the lot's edge, so the curb, walks, drives and walls beside it stay clear and sightlines
  to the road are open.
* the rest stay dirt and gravel with weeds (vanilla groundcover) so not every lot is the same.
Every choice is a hash of world coordinates. Idempotent: a grassed lot is no longer dirt, and a
dirt lot's weeds go only on squares with none, at the same squares every run.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
import street_life as sl  # noqa: E402

CELL = 256
MIN_LOT = 30
MIN_PAD = 100
MAX_PAD = 2500
PAD_CLEAR = 12
GREEN_SHARE = 0.8
EDGE_CLEAR = 2
DIRT = {f"blends_natural_01_{i}" for i in (*range(64, 72), *range(80, 88))}
DARK = [f"blends_natural_01_{i}" for i in (16, 21, 22, 23)]
MEDIUM = [f"blends_natural_01_{i}" for i in (32, 37, 38, 39)]
OVERLAYS = [f"blends_grassoverlays_01_{i}" for i in range(0, 6)] + \
           [f"blends_grassoverlays_01_{i}" for i in (8, 9, 11, 12, 17, 21)]
TALL = [f"vegetation_groundcover_01_{i}" for i in (18, 19, 21, 22, 23)]
FOLIAGE = [f"vegetation_foliage_01_{i}" for i in range(8, 15)]
TREES = [f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11)]
BUSHES = [f"f_bushes_1_{i}" for i in (96, 99, 100, 102, 103, 104, 107, 111)]
# shares of a grassed lot's squares (inner squares for trees and bushes)
P_OVERLAY, P_TALL, P_TREE, P_BUSH, P_FOLIAGE = 0.40, 0.10, 0.045, 0.012, 0.02
P_WEED = 0.10
SALT_LOT, SALT_SQ = sl.salt_of("green_lots"), sl.salt_of("green_lots_sq")


def erode(m):
    return m & np.roll(m, 1, 0) & np.roll(m, -1, 0) & np.roll(m, 1, 1) & np.roll(m, -1, 1)


def furrow(m, xs, ys, size) -> bool:
    """A furrow or track: no wider than about four squares anywhere (twice eroded, almost
    nothing is left), long (40 squares or more end to end) and filling under 40 % of its
    box (a diagonal or winding stripe). Measured on map_orig 2026-12-05: 134 of 502 dirt
    runs, the striped fields; the other 368 are lots."""
    w, h = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
    core2 = erode(erode(m)).sum()
    return core2 < 0.1 * size and max(w, h) >= 40 and size < 0.4 * w * h


def pick(lst, u):
    return lst[min(int(u * len(lst)), len(lst) - 1)]


def fix_cell(job: dict) -> dict:
    folder, stem, write = Path(job["lots"]), job["cell"], job["write"]
    hp, pp = folder / f"{stem}.lotheader", folder / f"world_{stem}.lotpack"
    h = p.read_header(hp)
    names = h["names"]
    st = {"cell": stem, "green": 0, "gravel": 0, "green_sq": 0, "gravel_sq": 0, "trees": 0, "pads": 0, "lots": []}
    dirt_ids = {i for i, n in enumerate(names) if n in DIRT}
    sl.load_wall_sides()
    sq = p.read_pack(pp, h["lo"], h["hi"])
    version = sq.pop("__version__", None)
    ck = tuple(map(int, stem.split("_")))
    G = sl.Ground(h, sq, ck)
    d = np.zeros((CELL, CELL), bool)
    for (x, y, z), v in sq.items():
        if z == 0 and len(v) > 1 and v[1] in dirt_ids and v[0] == sl.NONE:
            d[y, x] = True
    d &= (G.fl & (sl.BUSY | sl.COVER)) == 0
    d &= G.g == sl.NAT
    d &= ~G.room
    # pads: bare paving (not asphalt: an asphalt field is a car park serving a building) with nothing on it, no lane lines or curbs, compact (not a
    # walk or a drive), and no building within PAD_CLEAR squares: nothing it serves
    tl = {i for i, nm in enumerate(names) if nm.startswith("street_trafficlines")}
    paved = np.zeros((CELL, CELL), bool)
    lines = np.zeros((CELL, CELL), bool)
    for (x, y, z), v in sq.items():
        if z == 0 and len(v) > 1 and v[0] == sl.NONE:
            paved[y, x] = True
            if any(t in tl for t in v[1:]):
                lines[y, x] = True
    paved &= (G.g == sl.WALK) & ((G.fl & (sl.BUSY | sl.COVER | sl.CURB | sl.DOORZ)) == 0)
    paved &= ~sl.grow(lines, 2)
    # a pad never touches the carriageway or a drive: unpainted wide roads class as car park
    paved &= ~sl.grow(np.isin(G.g, (sl.ROAD, sl.DRIVE)) | ((G.fl & sl.CURB) > 0), 1)
    # and serves no building: a paved run that comes within PAD_CLEAR of one is its yard or forecourt,
    # left whole (cutting the far part off would leave a patch of grass in a plaza)
    near_building = sl.grow(G.room | ((G.fl & sl.WALLED) > 0), PAD_CLEAR)
    lab, n = sl.label(d)
    plab, pn = sl.label(paved)
    if not n and not pn:
        return st
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    psizes = np.bincount(plab.ravel(), minlength=pn + 1)
    lookup = {nm: i for i, nm in enumerate(names)}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(names)
            names.append(t)
        return lookup[t]
    gx0, gy0 = ck[0] * CELL, ck[1] * CELL
    changed = False
    todo = [("dirt", lab == li, int(sizes[li])) for li in range(1, n + 1) if sizes[li] >= MIN_LOT]
    todo += [("pad", plab == li, int(psizes[li])) for li in range(1, pn + 1) if psizes[li] >= MIN_PAD]
    for src, m, size in todo:
        ys, xs = np.nonzero(m)
        if src == "dirt" and furrow(m, xs, ys, size):
            continue          # a field's furrow or a dirt track, not a lot
        if src == "pad" and ((m & near_building).any() or erode(erode(m)).sum() < 0.5 * size or size > MAX_PAD
                             or xs.max() - xs.min() >= 64 or ys.max() - ys.min() >= 64):
            continue          # a walk, a drive, a car park's edge or open asphalt that is road, not a pad
        k0 = np.lexsort((xs, ys))[0]
        fx, fy = gx0 + int(xs[k0]), gy0 + int(ys[k0])
        green = sl.frac(fx, fy, SALT_LOT) < GREEN_SHARE
        # distance from the lot's edge (squares outside the lot count as edge)
        inner = m.copy()
        for _ in range(EDGE_CLEAR):
            inner = inner & np.roll(inner, 1, 0) & np.roll(inner, -1, 0) & np.roll(inner, 1, 1) & np.roll(inner, -1, 1)
        inner[:EDGE_CLEAR + sl.EDGE, :] = False
        inner[-(EDGE_CLEAR + sl.EDGE):, :] = False
        inner[:, :EDGE_CLEAR + sl.EDGE] = False
        inner[:, -(EDGE_CLEAR + sl.EDGE):] = False
        st["lots"].append({"x": fx, "y": fy, "squares": int(size), "kind": "green" if green else "gravel", "src": src})
        st["pads"] += src == "pad"
        if green:
            st["green"] += 1
            st["green_sq"] += int(size)
        else:
            st["gravel"] += 1
            st["gravel_sq"] += int(size)
        for x, y in zip(xs.tolist(), ys.tolist()):
            wx, wy = gx0 + x, gy0 + y
            v = sq[(x, y, 0)]
            if green:
                # grass patches: dark or medium by a coarse 6x6 field, so they come in drifts
                patch = sl.frac(wx // 6, wy // 6, SALT_SQ + 1)
                u = [sl.frac(wx, wy, SALT_SQ + i) for i in range(8)]
                tiles = [idx(pick(MEDIUM if patch < 0.12 else DARK, u[0]))]
                if u[1] < P_OVERLAY:
                    tiles.append(idx(pick(OVERLAYS, u[2])))
                if inner[y, x] and u[3] < P_TREE:
                    tiles.append(idx(pick(TREES, u[4])))
                    st["trees"] += 1
                elif inner[y, x] and u[3] < P_TREE + P_BUSH:
                    tiles.append(idx(pick(BUSHES, u[4])))
                elif inner[y, x] and u[3] < P_TREE + P_BUSH + P_FOLIAGE:
                    tiles.append(idx(pick(FOLIAGE, u[4])))
                elif u[5] < P_TALL:
                    tiles.append(idx(pick(TALL, u[6])))
                sq[(x, y, 0)] = [v[0]] + tiles
                changed = True
            else:
                if any(names[t].startswith("vegetation_groundcover") for t in v[1:]):
                    continue
                if sl.frac(wx, wy, SALT_SQ + 9) < P_WEED:
                    sq[(x, y, 0)] = list(v) + [idx(pick(TALL, sl.frac(wx, wy, SALT_SQ + 10)))]
                    changed = True
    if write and changed:
        h["names"] = names
        p.save_bytes(hp, p.write_header(h))
        p.write_pack(pp, version, h["lo"], h["hi"], sq)
    st["changed"] = changed
    return st


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("lots")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cells")
    ap.add_argument("--report")
    a = ap.parse_args(argv)
    lots = Path(a.lots)
    stems = a.cells.split(",") if a.cells else sorted(f.stem for f in lots.glob("*.lotheader"))
    jobs = [{"lots": str(lots), "cell": s, "write": a.write} for s in stems if (lots / f"world_{s}.lotpack").exists()]
    tot, rep, cells = Counter(), [], 0
    with ProcessPoolExecutor(a.jobs) as ex:
        for st in ex.map(fix_cell, jobs, chunksize=16):
            if st.get("changed"):
                cells += 1
            for k in ("green", "gravel", "green_sq", "gravel_sq", "trees", "pads"):
                tot[k] += st[k]
            if st["lots"]:
                rep.append({"cell": st["cell"], "lots": st["lots"]})
    if a.report:
        Path(a.report).write_text(json.dumps(rep))
    print(f"green_lots: {cells} cells {'written' if a.write else 'to change'}; lots green {tot['green']} "
          f"({tot['green_sq']} squares, {tot['trees']} trees), dirt/gravel {tot['gravel']} ({tot['gravel_sq']} squares); of them bare pads {tot['pads']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
