"""Take the street-light heads off the ground, and the street lights off the carriageway.

A vanilla street light is two tiles: the pole (lighting_outdoor_01_16 or _17) on the ground and
its head (lighting_outdoor_01_8..15, 18, 19) on the level above. KnoxMap's road furniture lays
its "street lamp" as the head tile alone, on the ground, every 18 squares along both edges of
every carriageway (worlded/patch_rules_roads.py, generator/rendering/furniture.py): 713,885 on
the installed map of 2026-11-23, next to the 84,681 whole lights tools/street_life.py set at
vanilla's rate. In the game: knee-high lamps in rows along every street, some on the tarmac.

* A head tile on level 0 goes; the rest of its square stays as it is.
* A whole light whose pole stands on a carriageway (tarmac no wider than a road, by
  narrow_roads' measure) goes, pole and head. One in a car park stays.

Nothing else is read or written; a pack with neither is not touched. Like tools/dry_paving.py
it works on the folder it is given.

    py -3 -I tools/short_lights.py DIR               count, exit 1 if any (changes nothing)
    py -3 -I tools/short_lights.py DIR --write --backup DIR2 [--jobs N]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import narrow_roads as nr  # noqa: E402
import polish_house_lots as p  # noqa: E402

PRE = "lighting_outdoor_01_"
HEADS = {PRE + str(i) for i in (*range(8, 16), 18, 19)}
POLES = {PRE + "16", PRE + "17"}
ROAD_T = nr.MAX_ROAD // 2          # thickness (narrow_roads.depth_and_thickness) of the widest road


def plan(header: dict, squares: dict) -> tuple[dict, Counter]:
    """({square: its new value, or None when nothing is left on it}, counts)."""
    names = header["names"]
    heads = {i for i, n in enumerate(names) if n in HEADS}
    poles = {i for i, n in enumerate(names) if n in POLES}
    out, c = {}, Counter()
    if not heads:
        return out, c
    thick = None
    for (x, y, z), v in squares.items():
        if z != 0 or not v or len(v) < 3:
            continue
        if any(i in heads for i in v[2:]):
            out[(x, y, 0)] = [i for n, i in enumerate(v) if n < 2 or i not in heads]
            c["heads"] += 1
        elif any(i in poles for i in v[2:]):
            if thick is None:
                road = nr.masks(header, squares)[0]
                thick = nr.depth_and_thickness(road)[1] * road
            if 0 < thick[y, x] <= ROAD_T:
                out[(x, y, 0)] = [i for n, i in enumerate(v) if n < 2 or i not in poles]
                up = squares.get((x, y, 1))
                if up and any(i in heads for i in up[1:]):
                    left = [i for n, i in enumerate(up) if n < 1 or i not in heads]
                    out[(x, y, 1)] = left if len(left) > 1 else None
                c["on_road"] += 1
    return out, c


def do_cell(job) -> Counter:
    folder, label, backup = job
    folder = Path(folder)
    head, pack = folder / f"{label}.lotheader", folder / f"world_{label}.lotpack"
    header = p.read_header(head)
    if not HEADS.intersection(header["names"]):
        return Counter()
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    changes, c = plan(header, squares)
    if changes and backup:
        Path(backup).mkdir(parents=True, exist_ok=True)
        if not (Path(backup) / pack.name).exists():      # a second run keeps the first backup
            shutil.copy2(pack, Path(backup) / pack.name)
        for k, v in changes.items():
            if v is None:
                del squares[k]
            else:
                squares[k] = v
        p.write_pack(pack, version, header["lo"], header["hi"], squares)
        back = p.read_pack(pack, header["lo"], header["hi"])
        back.pop("__version__")
        want = {k: v for k, v in squares.items() if v and len(v) > 1}
        if {k: v for k, v in back.items() if v and len(v) > 1} != want:
            shutil.copy2(Path(backup) / pack.name, pack)
            raise SystemExit(f"{pack} did not read back as written; restored")
    if changes:
        c["cells"] = 1
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lots", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path, help="with --write: the changed packs as they were go here")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    if a.write and not a.backup:
        print("REFUSED: --write needs --backup DIR")
        return 2
    labels = sorted(f.stem for f in a.lots.glob("*.lotheader") if (a.lots / f"world_{f.stem}.lotpack").is_file())
    jobs = [(str(a.lots), lb, str(a.backup) if a.write else "") for lb in labels]
    tot = Counter()
    if a.jobs > 1 and len(jobs) > 1:
        with Pool(a.jobs) as pool:
            for c in pool.imap_unordered(do_cell, jobs, chunksize=16):
                tot.update(c)
    else:
        for j in jobs:
            tot.update(do_cell(j))
    verb = "taken away" if a.write else "to take away"
    print(f"{tot['heads']} street-light heads on the ground and {tot['on_road']} street lights on a carriageway "
          f"{verb} in {tot['cells']} of {len(labels)} cells")
    return 0 if a.write or not (tot["heads"] or tot["on_road"]) else 1


if __name__ == "__main__":
    sys.exit(main())
