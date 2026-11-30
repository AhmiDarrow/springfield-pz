"""Candidate A-Life car-arrival sites near every start point of the map.

Reads the map folder SPRINGFIELD_LOTS (tools/lots_target.py): its streets.xml (live
tiles) and its start files, spawnpoints.lua (the city, Battlefield included on the
metro map) and spawn_<town>.lua (one per town of tools/metro_region.json). For each
start it picks up to two road sites 78-125 tiles out on a straight run of at least
45 tiles, the car driving toward the start. Sites outside the map's region
(lots_target.region_world) are dropped. Read only on the map.

    set SPRINGFIELD_LOTS=...\\output\\metro\\Springfield, Missouri\\media\\maps\\Springfield, Missouri
    py -3 -I assets/legends/alife_sites/gen_sites.py [--out output/metro/alife_sites/sites_raw.json]

Then verify_sites.py checks each line against the lots and writes M.SITES.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
import streets as st  # noqa: E402  (puts tools/ on sys.path)
import lots_target  # noqa: E402

OUT = REPO / "output" / "metro" / "alife_sites" / "sites_raw.json"
POS = re.compile(r"posX\s*=\s*(-?\d+)\s*,\s*posY\s*=\s*(-?\d+)")
MIN_RUN = 45


def start_points(folder: Path) -> dict:
    """{town label: [(x, y), ...]} from the map folder's start files."""
    files = [("Springfield", folder / "spawnpoints.lua")]
    for t in lots_target.towns(include_caverns=False):
        files.append((t.title, folder / f"spawn_{t.key}.lua"))
    out = {}
    for label, path in files:
        if not path.is_file():
            print(f"no start file {path}")
            continue
        pts = sorted({(int(x), int(y)) for x, y in POS.findall(path.read_text(encoding="utf-8"))})
        if pts:
            out[label] = pts
    return out


def candidates(segments, p):
    out = []
    for n, w, a, b, length in segments:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if math.hypot(mx - p[0], my - p[1]) > length / 2 + 140:
            continue
        for s, e in ((a, b), (b, a)):
            ux, uy = (e[0] - s[0]) / length, (e[1] - s[1]) / length
            t = 0
            while t <= length - 40:
                x, y = s[0] + ux * t, s[1] + uy * t
                d = math.hypot(x - p[0], y - p[1])
                rem = min(length - t, 120)
                if 78 <= d <= 125:
                    # Closest approach along the corridor.
                    along = max(0, min(rem, (p[0] - x) * ux + (p[1] - y) * uy))
                    cx, cy = x + ux * along, y + uy * along
                    ca = math.hypot(cx - p[0], cy - p[1])
                    if along >= 24 and ca <= d - 24:
                        score = ca + abs(d - 90) * 0.5 - min(w, 14) * 2
                        out.append((score, round(x), round(y),
                                    round(math.degrees(math.atan2(uy, ux))) % 360,
                                    int(rem), w, n, round(d), round(ca)))
                t += 3
    out.sort(key=lambda r: r[:3])
    return out


def target() -> Path:
    """The map folder read: SPRINGFIELD_LOTS, through tools/lots_target.py (metro map:
    required, game folders and the main checkout refused)."""
    return lots_target.lots_dir()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--streets", default=None, help="streets.xml (default: SPRINGFIELD_LOTS)")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    folder = target()
    x0, y0, x1, y1 = lots_target.region_world()
    segments = []
    for n, w, a, b in st.segs(st.load(args.streets)):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if length >= MIN_RUN:
            segments.append((n, w, a, b, length))
    res = []
    for town, pts in start_points(folder).items():
        for p in pts:
            picked = []
            for row in candidates(segments, p):
                if not (x0 <= row[1] < x1 and y0 <= row[2] < y1):
                    continue
                if all(math.hypot(row[1] - q[1], row[2] - q[2]) > 40 for q in picked):
                    picked.append(row)
                if len(picked) == 2:
                    break
            for r in picked:
                res.append(dict(town=town, spawn=list(p), x=r[1], y=r[2], heading=r[3], len=r[4],
                                width=r[5], street=r[6], d=r[7], ca=r[8]))
            if not picked:
                print("NO SITE", town, p)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(res, indent=0), encoding="utf-8")
    print(f"{len(res)} candidate sites -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
