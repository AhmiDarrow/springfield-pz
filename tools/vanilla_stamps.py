"""Furniture stamps from vanilla rooms: for every single-rectangle room of the vanilla
map cells given, the furniture (and wall-mounted pieces on its north and west walls) in
room positions, with the room's name and size. tools/big_building_plans.py furnishes a
rebuilt room from the stamp of the same name whose size fits it best, so a rebuilt
break room, office or stock room is laid out as vanilla lays it out.

    python tools/vanilla_stamps.py VANILLA_MAP_DIR --out tools/vanilla_stamps.json.gz
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
from pathlib import Path

import polish_house_lots as p
import rebuild_big_buildings as r


def stamps_of_cell(folder: Path, stem: str, props) -> list:
    header = p.read_header(folder / f"{stem}.lotheader")
    ox, oy = (int(v) for v in stem.split("_"))
    packs = r.Packs(folder, keep=9)
    out = []
    for room in header["rooms"]:
        rects = room["rects"]
        if len(rects) != 1 or room["name"] in ("empty", "emptyoutside", "hall", "hallway", "corridor"):
            continue
        x0, y0, w, h = rects[0]
        if w < 2 or h < 2 or w * h > 900:
            continue
        z = room["z"]
        items = []
        containers = 0
        for dx in range(w):
            for dy in range(h):
                tiles = packs.get(ox, oy, x0 + dx, y0 + dy, z) or []
                keep = []
                for t in tiles:
                    k = r.kind_of(t, props)
                    if k == "furniture":
                        keep.append(t)
                    elif k == "attached":
                        e = r.attached_edge(t, props)
                        if (e == "W" and dx == 0) or (e == "N" and dy == 0):
                            keep.append(t)
                    if k in ("furniture", "attached") and "container" in props.get(t, {}):
                        containers += 1
                if keep:
                    items.append([dx, dy, keep])
        if items:
            out.append(dict(name=room["name"], w=w, h=h, src=f"{stem}:{x0},{y0},{z}",
                            containers=containers, items=items))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("map", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("vanilla_stamps.json.gz"))
    a = ap.parse_args(argv)
    props = r.tile_props()
    lib = collections.defaultdict(list)
    for f in sorted(a.map.glob("*.lotheader")):
        if not (a.map / f"world_{f.stem}.lotpack").is_file():
            continue
        for s in stamps_of_cell(a.map, f.stem, props):
            lib[s["name"]].append(s)
    a.out.write_bytes(gzip.compress(json.dumps(lib, separators=(",", ":"), sort_keys=True).encode(), mtime=0))
    print(f"vanilla_stamps: {sum(map(len, lib.values()))} stamps of {len(lib)} room kinds -> {a.out}")
    for n, v in sorted(lib.items(), key=lambda kv: -len(kv[1]))[:40]:
        sz = sorted(s["w"] * s["h"] for s in v)
        cpr = sorted(s["containers"] for s in v)
        print(f"  {n:22s} {len(v):4d}  size median {sz[len(sz)//2]:4d}  containers median {cpr[len(cpr)//2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
