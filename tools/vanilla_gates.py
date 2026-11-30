"""Vanilla-or-better gates: the map's rates against vanilla Kentucky's, measured the same way.

    py -3 -I tools/vanilla_gates.py --vanilla          measure vanilla KY, write output/vanilla_rates.json
    py -3 -I tools/vanilla_gates.py [--lots DIR]       measure the map (SPRINGFIELD_LOTS), compare; exit 1 if worse

The user's bar (2026-11-22): every check passes when the map is at or better than vanilla.
Vanilla itself is not at zero on these (bedrooms with no bed, floorless room squares, open
roof ends), so a zero gate would fail vanilla's own buildings; this compares rates instead.

  bedless      bedrooms (bedroom, kidsbedroom) with no furniture_bedding tile in them
  floorless    room squares with no floor tile, leaving out stair openings (the squares over
               a staircase on the level below: open by design, as vanilla's), ground floor and
               upper floors apart (vanilla's upper floors hold many unfloored rooms; one rate
               would hide a ground-floor fault)
  open_ends    south and east gable ends of 30-degree roofs with no cap, wall or storey
               (fix_building_gaps.Cell.roof_ends "open"; north/west ends face away)
  ghost        home rooms that are ghosts (drop_ghost_rooms.plan_cell), of all home rooms;
               a room reaching into a cell not in the folder is left out on both counts
               (a proof copy holds only some cells; read without its neighbour it looks bare)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import audit_map as am  # noqa: E402
import drop_ghost_rooms as dg  # noqa: E402
import fix_building_gaps as G  # noqa: E402
import polish_house_lots as p  # noqa: E402

RATES = ROOT / "output" / "vanilla_rates.json"
NONE = 0xFFFFFFFF
BEDROOMS = ("bedroom", "kidsbedroom")
_TILES = None
_PRESENT: set = set()


def _init(present):
    global _PRESENT
    _PRESENT = present


def measure_cell(job) -> Counter:
    global _TILES
    folder, label = job
    folder = Path(folder)
    c = Counter()
    try:
        hdata = (folder / f"{label}.lotheader").read_bytes()
        pdata = (folder / f"world_{label}.lotpack").read_bytes()
        h = p.read_header(folder / f"{label}.lotheader")
        sq = p.read_pack(folder / f"world_{label}.lotpack", h["lo"], h["hi"])
    except (OSError, SystemExit):
        c["unreadable"] += 1
        return c
    sq.pop("__version__", None)
    names = h["names"]

    def tiles(x, y, z):
        return [names[i] for i in (sq.get((x, y, z)) or [0])[1:] if i < len(names)]

    for r in h["rooms"]:
        if r["z"] < 0:
            continue
        cells = [(x, y) for x0, y0, w, hh in r["rects"] for x in range(max(x0, 0), min(x0 + w, 256))
                 for y in range(max(y0, 0), min(y0 + hh, 256))]
        if not cells:
            continue
        bed = False
        for x, y in cells:
            t = tiles(x, y, r["z"])
            bed |= any(n.startswith("furniture_bedding") for n in t)
            lv = "ground" if r["z"] == 0 else "upper"
            if any(am.is_floor(n) for n in t):
                c[f"room_squares_{lv}"] += 1
            elif not any(n.startswith("fixtures_stairs") for n in tiles(x, y, r["z"] - 1)):
                c[f"room_squares_{lv}"] += 1
                c[f"floorless_{lv}"] += 1
        if r["name"] in BEDROOMS:
            c["bedrooms"] += 1
            c["bedless"] += not bed
    cx, cy = map(int, label.split("_"))
    ghosts = {g["room"] for g in (dg.plan_cell((folder, cx, cy)) or {"ghosts": []})["ghosts"]}
    for ri, r in enumerate(h["rooms"]):
        if r["z"] < 0 or r["name"] not in dg.HOME:
            continue
        if all((cx + x // 256, cy + y // 256) in _PRESENT for x, y in p.cells_of(r["rects"])):
            c["home_rooms"] += 1
            c["ghosts"] += ri in ghosts
    if _TILES is None:
        _TILES = G.Tiles.load(G.DEFAULT_TILES)
    try:
        header = G.der.parse_header(hdata, label)
        cell = G.Cell(header, G.decode_all(G.rf.Pack(pdata, header["lo"]), header), _TILES)
        for status, _x, _y, _z, d, _s in cell.roof_ends():
            if status == "cell_edge" or d not in ("S", "E"):
                continue
            c["ends"] += 1
            c["open_ends"] += status == "open"
    except Exception:  # noqa: BLE001 - a cell the roof reader cannot read is counted, not hidden
        c["roof_unreadable"] += 1
    return c


def measure(folder: Path, procs: int) -> dict:
    labels = sorted(f.stem for f in folder.glob("*.lotheader")
                    if (folder / f"world_{f.stem}.lotpack").is_file())
    tot = Counter()
    present = {tuple(map(int, lb.split("_"))) for lb in labels}
    with Pool(max(1, procs), initializer=_init, initargs=(present,)) as pool:
        for c in pool.imap_unordered(measure_cell, [(str(folder), lb) for lb in labels], chunksize=8):
            tot.update(c)
    out = {"cells": len(labels), **tot}
    out["rates"] = {
        "bedless": tot["bedless"] / max(1, tot["bedrooms"]),
        "floorless_ground": tot["floorless_ground"] / max(1, tot["room_squares_ground"]),
        "floorless_upper": tot["floorless_upper"] / max(1, tot["room_squares_upper"]),
        "open_ends": tot["open_ends"] / max(1, tot["ends"]),
        "ghost": tot["ghosts"] / max(1, tot["home_rooms"]),
    }
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vanilla", action="store_true", help="measure vanilla KY and write the rates")
    ap.add_argument("--vanilla-lots", type=Path, default=p.VANILLA)
    ap.add_argument("--lots", type=Path, default=None)
    ap.add_argument("--rates", type=Path, default=RATES)
    ap.add_argument("--procs", type=int, default=int(os.environ.get("SPRINGFIELD_PROCS") or 4))
    a = ap.parse_args(argv)
    if a.vanilla:
        got = measure(a.vanilla_lots, a.procs)
        a.rates.parent.mkdir(parents=True, exist_ok=True)
        a.rates.write_text(json.dumps(got, indent=1), encoding="utf-8")
        print(json.dumps(got, indent=1))
        return 0
    import lots_target
    lots = a.lots or lots_target.lots_dir()
    try:
        vanilla = json.loads(a.rates.read_text(encoding="utf-8"))["rates"]
    except (OSError, ValueError, KeyError) as e:
        print(f"REFUSED: no vanilla rates ({a.rates}: {e}); run with --vanilla first")
        return 2
    got = measure(lots, a.procs)
    missing = sorted(set(got["rates"]) - set(vanilla))
    if missing:
        print(f"REFUSED: {a.rates} has no vanilla rate for {missing}; run with --vanilla again")
        return 2
    worse = {k: (v, vanilla[k]) for k, v in got["rates"].items() if v > vanilla[k]}
    for k, v in got["rates"].items():
        print(f"{k:10s} map {100 * v:6.2f}%   vanilla {100 * vanilla[k]:6.2f}%   "
              f"{'WORSE' if k in worse else 'ok'}")
    print(json.dumps({k: v for k, v in got.items() if k != "rates"}))
    if got.get("unreadable") or got.get("roof_unreadable"):
        print(f"FAILED: unreadable cells {got.get('unreadable', 0)}, roofs {got.get('roof_unreadable', 0)}")
        return 1
    return 1 if worse else 0


if __name__ == "__main__":
    sys.exit(main())
