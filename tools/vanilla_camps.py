"""Lift vanilla's own campsites out of the Kentucky map, as templates to set down.

    py -3 -I tools/vanilla_camps.py      write output/restamp/vanilla_camps.json and a summary

A campsite is the cluster of objects around a campfire, sleeping bag, tent
or makeshift mattress on the ground floor: everything within 4 tiles that is
an object (not ground, floor, grass, trees or fences). Templates keep each
square's tiles exactly, relative to the cluster's corner, so multi-square
pieces stay whole.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "restamp" / "vanilla_camps.json"
SEEDS = ("camping_01_4", "camping_01_5", "camping_01_6", "camping_02_", "carpentry_02_76", "carpentry_02_77",
         "carpentry_02_78", "carpentry_02_79", "camping_01_0", "camping_01_1", "camping_01_2", "camping_01_3",
         "camping_03_2")
GROUND = ("floors_", "blends_", "e_", "vegetation_", "d_plants", "f_", "street_", "fencing_", "walls_",
          "roofs_", "fixtures_", "lighting_outdoor", "location_", "industry_railroad")
REACH = 4


def is_seed(t: str) -> bool:
    return t.startswith(SEEDS)


def objects(tiles: list[str]) -> list[str]:
    return [t for t in tiles if not t.startswith(GROUND)]


def main() -> None:
    camps = []
    for hp in sorted(p.VANILLA.glob("*.lotheader")):
        data = hp.read_bytes()[:400000]
        if b"camping_0" not in data and b"carpentry_02_7" not in data:
            continue
        h = p.read_header(hp)
        sq = p.read_pack(p.VANILLA / f"world_{hp.stem}.lotpack", h["lo"], h["hi"])
        sq.pop("__version__", None)
        names = h["names"]
        in_room = set()
        for r in h["rooms"]:
            if r["z"] == 0:
                in_room |= p.cells_of(r["rects"])
        ground = {}
        for (x, y, z), v in sq.items():
            if z == 0 and (x, y) not in in_room:
                ground[(x, y)] = [names[i] for i in v[1:] if i < len(names)]
        seeds = [(x, y) for (x, y), ts in ground.items() if any(is_seed(t) for t in ts)]
        used = set()
        for sx, sy in seeds:
            if (sx, sy) in used:
                continue
            cluster = {}
            for dx in range(-REACH, REACH + 1):
                for dy in range(-REACH, REACH + 1):
                    k = (sx + dx, sy + dy)
                    obj = objects(ground.get(k, []))
                    if obj:
                        cluster[k] = obj
            for k in cluster:
                used.add(k)
            if len(cluster) < 3:
                continue
            xs = [k[0] for k in cluster]
            ys = [k[1] for k in cluster]
            x0, y0 = min(xs), min(ys)
            camps.append({"from": hp.stem, "size": [max(xs) - x0 + 1, max(ys) - y0 + 1],
                          "squares": [[x - x0, y - y0, ts] for (x, y), ts in sorted(cluster.items())]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(camps))
    kinds = Counter(t.rsplit("_", 1)[0] for c in camps for _, _, ts in c["squares"] for t in ts)
    print(f"{len(camps)} campsites; object families: {kinds.most_common(20)}")


if __name__ == "__main__":
    main()
