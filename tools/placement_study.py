"""Measure how a map places houses: design reuse, facade swaps, front facing, setbacks, curbs.

    py -3 -I tools/placement_study.py vanilla|realusa|ours [cells]

Reads lots only. Writes output/<which>_placement.json and prints a summary.
Used to learn placement rules from vanilla and RealUSA (method only; nothing
from RealUSA is copied into Springfield).
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402
FOLDERS = {
    "vanilla": p.VANILLA,
    "ours": p.LIVE,
    "realusa": Path(r"C:\Program Files (x86)\Steam\steamapps\workshop\content\108600\3829712469"
                    r"\mods\RealUSA\common\media\maps\Real USA Country"),
}
NONHOUSE = {"motel", "hotel", "motelroom", "motelroomoccupied", "prison", "prisoncells",
            "barracks", "dorm", "classroom", "hospitalroom", "medical", "church", "lobby"}

OUT = Path(__file__).resolve().parents[1] / "output"


def is_road(t: str) -> bool:
    return t.startswith(("blends_street_01", "floors_exterior_street"))


def is_curb(t: str) -> bool:
    return t.startswith("street_curbs_")


def signature(rs, x0, y0) -> str:
    parts = []
    for r in rs:
        rects = sorted((x - x0, y - y0, w, h) for x, y, w, h in r["rects"])
        parts.append((r["name"], r["z"], tuple(rects)))
    return hashlib.md5(repr(sorted(parts)).encode()).hexdigest()[:12]


def study(which: str, ncells: int) -> dict:
    folder = FOLDERS[which]
    heads = sorted(folder.glob("*.lotheader"))
    random.seed(7)
    flags = p.load_flags()
    # Pick cells that hold houses, quickly, from headers only.
    random.shuffle(heads)
    chosen = []
    designs = Counter()
    for hp in heads:
        try:
            h = p.read_header(hp)
        except BaseException:
            continue
        n = 0
        for ids in h["buildings"]:
            rs = [h["rooms"][i] for i in ids if i < len(h["rooms"])]
            names = {r["name"] for r in rs}
            if "bedroom" in names and not names & NONHOUSE:
                n += 1
                cells = p.cells_of([q for r in rs for q in r["rects"]])
                if cells:
                    designs[signature(rs, min(c[0] for c in cells), min(c[1] for c in cells))] += 1
        if n >= 3 and len(chosen) < ncells:
            chosen.append(hp)
        if len(chosen) >= ncells and len(designs) > 0 and sum(designs.values()) > 6000:
            break
    stats = Counter()
    facing = Counter()
    setback = []
    side_yard = []
    curb_ground = Counter()
    facade = defaultdict(set)
    porch_front = Counter()
    for hp in chosen:
        cx, cy = map(int, hp.stem.split("_"))
        h = p.read_header(hp)
        names = h["names"]
        try:
            sq = p.read_pack(folder / f"world_{cx}_{cy}.lotpack", h["lo"], h["hi"])
        except BaseException:
            continue
        road = set()
        for (x, y, z), vals in sq.items() if False else []:
            pass
        ground_top = {}
        for key, vals in sq.items():
            if key == "__version__" or key[2] != 0 or not vals:
                continue
            tiles = [names[v] for v in vals[1:] if v < len(names)]
            # The curb line is the street edge. Driveways use street tiles too.
            if any(is_curb(t) for t in tiles):
                road.add(key[:2])
                stats["curb_tiles"] += 1
            if any(t.startswith("floors_exterior_tilesandstone_01") for t in tiles):
                stats["paving_tiles"] += 1
            ground_top[key[:2]] = tiles
        # curbs: what natural ground sits beside each curb blend
        for (x, y), tiles in ground_top.items():
            for t in tiles:
                if is_curb(t):
                    blend = t.rsplit("_", 1)[0]
                    for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                        nt = ground_top.get((nx, ny))
                        if nt and not any(is_road(a) or is_curb(a) for a in nt):
                            curb_ground[(blend, nt[0].rsplit("_", 1)[0])] += 1
                            break
        rooms = h["rooms"]
        for ids in h["buildings"]:
            rs = [rooms[i] for i in ids if i < len(rooms)]
            rn = {r["name"] for r in rs}
            if "bedroom" not in rn or rn & NONHOUSE:
                continue
            fp = set()
            for r in rs:
                if r["z"] == 0:
                    fp |= p.cells_of(r["rects"])
            if not fp:
                continue
            xs = [c[0] for c in fp]
            ys = [c[1] for c in fp]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            if x0 < 14 or y0 < 14 or x1 > 241 or y1 > 241:
                continue
            stats["houses"] += 1
            # nearest road per side, scanning outward along the house's extent
            dist = {}
            for side, (dx, dy) in {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}.items():
                best = 99
                span = range(x0, x1 + 1) if dx == 0 else range(y0, y1 + 1)
                for s in span:
                    for d in range(1, 14):
                        if dx == 0:
                            pt = (s, (y0 - d) if dy < 0 else (y1 + d))
                        else:
                            pt = ((x0 - d) if dx < 0 else (x1 + d), s)
                        if pt in road:
                            best = min(best, d - 1)
                            break
                dist[side] = best
            street = min(dist, key=dist.get)
            if dist[street] == 99:
                stats["no_road_near"] += 1
                continue
            # exterior door sides
            doors = Counter()
            for (x, y), tiles in ground_top.items():
                if not (x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1):
                    continue
                for t in tiles:
                    if not t.startswith("fixtures_doors_") or "frames" in t:
                        continue
                    f = flags.get(t, "")
                    if f == "W":
                        a, b = (x, y) in fp, (x - 1, y) in fp
                        if a and not b:
                            doors["W"] += 1
                        elif b and not a:
                            doors["E"] += 1
                    elif f == "N":
                        a, b = (x, y) in fp, (x, y - 1) in fp
                        if a and not b:
                            doors["N"] += 1
                        elif b and not a:
                            doors["S"] += 1
            if doors:
                facing["door_on_street_side" if doors.get(street) else "door_elsewhere"] += 1
                facing[f"doors_{sum(doors.values())}"] += 1
            setback.append(dist[street])
            others = sorted(v for k, v in dist.items() if k != street)
            # porch: emptyoutside room on the street side
            for r in rs:
                if r["name"] == "emptyoutside" and r["z"] == 0:
                    pc = p.cells_of(r["rects"])
                    if pc:
                        cx_, cy_ = sum(c[0] for c in pc) / len(pc), sum(c[1] for c in pc) / len(pc)
                        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                        side = ("E" if cx_ > mx else "W") if abs(cx_ - mx) > abs(cy_ - my) else ("S" if cy_ > my else "N")
                        porch_front["porch_street" if side == street else "porch_back_or_side"] += 1
            # facade set per design
            walls = Counter()
            for (x, y), tiles in ground_top.items():
                if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                    for t in tiles:
                        if t.startswith(("walls_exterior", "walls_exterior_wooden")):
                            walls[t.rsplit("_", 1)[0]] += 1
            if walls:
                facade[signature(rs, x0, y0)].add(walls.most_common(1)[0][0])
    # side yards from the header-level survey
    surv = OUT / f"{which}_houses.json"
    if surv.exists():
        side_yard = [h.get("gap", 99) for h in json.loads(surv.read_text())]
    reused = [c for c in designs.values()]
    rep = [s for s, sets in facade.items() if len(sets) > 0]
    multi = sum(1 for s in rep if len(facade[s]) > 1)
    q = lambda v: (sorted(v)[len(v) // 10], sorted(v)[len(v) // 2], sorted(v)[9 * len(v) // 10]) if v else None
    res = {
        "cells_studied": len(chosen),
        "houses": stats["houses"],
        "no_curb_near": stats["no_road_near"],
        "curb_tiles_per_cell": stats["curb_tiles"] / max(1, len(chosen)),
        "paving_tiles_per_cell": stats["paving_tiles"] / max(1, len(chosen)),
        "designs_seen": len(designs),
        "houses_in_design_scan": sum(reused),
        "uses_per_design_p10_med_p90": q(reused),
        "top_design_uses": [c for _, c in designs.most_common(10)],
        "designs_with_more_than_one_facade": f"{multi}/{len(rep)}",
        "facing": dict(facing),
        "front_to_curb_p10_med_p90": q(setback),
        "side_gap_p10_med_p90": q(side_yard),
        "porch": dict(porch_front),
        "curb_vs_ground_top": [[a, b, n] for (a, b), n in curb_ground.most_common(25)],
        "design_hashes": list(designs),
    }
    (OUT / f"{which}_placement.json").write_text(json.dumps(res))
    return res


if __name__ == "__main__":
    which = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    r = study(which, n)
    r.pop("design_hashes")
    print(json.dumps(r, indent=1))
