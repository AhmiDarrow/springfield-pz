"""Compare house buildings: vanilla Kentucky lots vs Springfield lots.

    py -3 house_survey.py vanilla|ours [sample_for_pack]
Writes <which>_houses.json next to this script.
"""
import json, random, sys, statistics as st
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p

which = sys.argv[1]
nsample = int(sys.argv[2]) if len(sys.argv) > 2 else 250
FOLDERS = {
    "vanilla": p.VANILLA,
    "ours": p.LIVE,
    "realusa": Path(r"C:\Program Files (x86)\Steam\steamapps\workshop\content\108600\3829712469"
                    r"\mods\RealUSA\common\media\maps\Real USA Country"),
}
folder = FOLDERS[which]
OUT = Path(__file__).resolve().parents[1] / "output" / f"{which}_houses.json"
NONHOUSE = {"motel", "hotel", "motelroom", "motelroomoccupied", "prison", "prisoncells",
            "barracks", "dorm", "classroom", "hospitalroom", "medical", "church", "lobby"}

def footprint(rooms, z):
    cells = set()
    for r in rooms:
        if r["z"] == z:
            cells |= p.cells_of(r["rects"])
    return cells

def corners(cells):
    # count outline corners (convex+concave) via 2x2 window rule
    n = 0
    xs = [c[0] for c in cells]; ys = [c[1] for c in cells]
    for x in range(min(xs), max(xs) + 2):
        for y in range(min(ys), max(ys) + 2):
            k = sum(((x - a, y - b) in cells) for a in (0, 1) for b in (0, 1))
            if k in (1, 3):
                n += 1
            elif k == 2 and (((x, y) in cells) == ((x - 1, y - 1) in cells)):
                n += 2
    return n

houses = []
headers = sorted(folder.glob("*.lotheader"))
for hp in headers:
    try:
        cx, cy = map(int, hp.stem.split("_"))
        h = p.read_header(hp)
    except Exception:
        continue
    rooms = h["rooms"]
    for bi, ids in enumerate(h["buildings"]):
        rs = [rooms[i] for i in ids if i < len(rooms)]
        names = [r["name"] for r in rs]
        if "bedroom" not in names or any(n in NONHOUSE for n in names):
            continue
        zs = sorted({r["z"] for r in rs})
        g = 0 if 0 in zs else zs[0]
        fp = footprint(rs, g)
        if not fp:
            continue
        xs = [c[0] for c in fp]; ys = [c[1] for c in fp]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x0 <= 0 or y0 <= 0 or x1 >= 255 or y1 >= 255:
            continue  # cut by the cell edge
        w, hh = x1 - x0 + 1, y1 - y0 + 1
        ground = [r for r in rs if r["z"] == g]
        houses.append({
            "cell": [cx, cy], "b": bi, "bbox": [x0, y0, w, hh],
            "area": len(fp), "fill": len(fp) / (w * hh), "corners": corners(fp),
            "storeys": len([z for z in zs if z >= 0]), "basement": any(z < 0 for z in zs),
            "rooms": len(rs), "ground_rooms": len(ground),
            "names": names,
            "room_areas": [[r["name"], len(p.cells_of(r["rects"])), len(r["rects"])] for r in rs],
            "fp": sorted(fp),
        })
print(which, "houses", len(houses), "from", len(headers), "cells")

# neighbour gap within a cell (Chebyshev between footprints)
bycell = {}
for hs in houses:
    bycell.setdefault(tuple(hs["cell"]), []).append(hs)
for cell, hs in bycell.items():
    for a in hs:
        best = 99
        ax, ay, aw, ah = a["bbox"]
        for b in hs:
            if b is a:
                continue
            bx, by, bw, bh = b["bbox"]
            gx = max(bx - (ax + aw), ax - (bx + bw), 0)
            gy = max(by - (ay + ah), ay - (by + bh), 0)
            best = min(best, max(gx, gy))
        a["gap"] = best

# pack metrics on a sample
random.seed(4)
sample = random.sample(houses, min(nsample, len(houses)))
flags = p.load_flags()
packs = {}
for hs in sorted(sample, key=lambda s: s["cell"]):
    cx, cy = hs["cell"]
    key = (cx, cy)
    if key not in packs:
        packs.clear()
        h = p.read_header(folder / f"{cx}_{cy}.lotheader")
        packs[key] = (h, p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"]))
    h, sq = packs[key]
    names = h["names"]
    fp = set(map(tuple, hs["fp"]))
    x0, y0, w, hh = hs["bbox"]
    c = Counter()
    ring = Counter()
    road_d = 99
    for x in range(x0 - 12, x0 + w + 13):
        for y in range(y0 - 12, y0 + hh + 13):
            for z in range(0, 4):
                vals = sq.get((x, y, z))
                if not vals:
                    continue
                tiles = [names[v] for v in vals[1:] if v < len(names)]
                inside = (x, y) in fp or (x - 1, y) in fp or (x, y - 1) in fp
                near = x0 - 1 <= x <= x0 + w and y0 - 1 <= y <= y0 + hh
                for t in tiles:
                    pre = t.rsplit("_", 1)[0]
                    if near:
                        if t.startswith("fixtures_doors_") and "frames" not in t and z == 0:
                            c["door_tiles"] += 1
                        if t.startswith("fixtures_windows_") and "curtain" not in t and "detailing" not in t:
                            c["windows"] += 1
                        if t.startswith("roofs_"):
                            c["roof"] += 1
                            if "_0" in t[-3:] or True:
                                c["roofset:" + pre] += 1
                        if t.startswith("walls_exterior") and z == 0:
                            c["extwall:" + pre] += 1
                    if z == 0 and not inside and (x, y) not in fp:
                        d = max(x0 - x, x - (x0 + w - 1), y0 - y, y - (y0 + hh - 1), 0)
                        if d <= 6:
                            for k in ("fencing_", "vegetation_ornamental", "location_", "floors_exterior",
                                      "floors_interior", "carpentry_02", "furniture_", "appliances_",
                                      "fixtures_railings", "street_", "blends_street", "lighting_outdoor",
                                      "fixtures_mailbox", "trashcontainers"):
                                if t.startswith(k):
                                    ring[k] += 1
                        if t.startswith(("blends_street", "street_trafficlines")) and "blends_street_01_" in t or t.startswith("street_"):
                            road_d = min(road_d, d)
    hs["pack"] = dict(c)
    hs["ring"] = dict(ring)
    hs["road_d"] = road_d
OUT.write_text(json.dumps(houses))
print("wrote", OUT)
