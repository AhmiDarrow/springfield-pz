"""Take the water's edge pieces off paved squares, and the grass's off pavements.

WorldEd blends every ground into its neighbours, so a road laid across a river carries the
water's edge tiles (blends_natural_02) on its squares beside the water: the road reads as
river there while it still walks as road. Vanilla's bridges are drawn as lots and carry
none (438 such squares in all of Kentucky; 17,480 on the installed map of 2026-11-22).

The same blending lays a grass edge or corner piece (blends_natural_01) on every pavement
square that touches a lawn, and our pavements are one or two squares wide between lawns:
38.8 % of pale concrete squares carried an edge piece and 6.4 % a corner, against 6.9 % and
0.6 % in vanilla, whose pavements mostly meet lot-drawn yards. They read as grass growing
over the pavement.

A square is changed when its floor (first tile) is a full street tile (blends_street_01,
places 0, 5, 6, 7 of a group): its blends_natural_02 tiles go, and on pale concrete
(96, 101, 102, 103) its grass edge and corner pieces too. The rest stays in order; a whole
grass tile over a slab is left. Nothing else is read or written; a pack with no such square
is not touched. Like tools/unpad_names.py it works on the folder it is given.

    py -3 -I tools/dry_paving.py DIR               count, exit 1 if any (changes nothing)
    py -3 -I tools/dry_paving.py DIR --write --backup DIR2 [--jobs N]
"""
from __future__ import annotations

import argparse
import shutil
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

WATER = "blends_natural_02_"
GRASS = "blends_natural_01_"
STREET = "blends_street_01_"
FULL = (0, 5, 6, 7)                 # the whole-square tiles of a ground's 16-tile group; the rest are its edges
SLAB = (96, 101, 102, 103)          # pale concrete slabs: the pavements


def place(name: str) -> int:
    return int(name.rsplit("_", 1)[1])


def plan(names: list[str], squares: dict) -> dict:
    """{square: its values without the edge tiles} for the paved squares that hold any:
    water's on any street floor, grass's on a pavement's."""
    water = {i for i, n in enumerate(names) if n.startswith(WATER)}
    grass = {i for i, n in enumerate(names) if n.startswith(GRASS) and place(n) % 16 not in FULL}
    street = {i for i, n in enumerate(names) if n.startswith(STREET) and place(n) % 16 in FULL}
    slab = {i for i in street if place(names[i]) in SLAB}
    if not street or not (water or (grass and slab)):
        return {}
    out = {}
    for key, v in squares.items():
        if key[2] != 0 or not v or len(v) <= 2 or v[1] not in street:
            continue
        drop = water | grass if v[1] in slab else water
        if any(i in drop for i in v[2:]):
            out[key] = [v[0], v[1], *(i for i in v[2:] if i not in drop)]
    return out


def do_cell(job) -> int:
    folder, label, backup = job
    folder = Path(folder)
    head, pack = folder / f"{label}.lotheader", folder / f"world_{label}.lotpack"
    header = p.read_header(head)
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    changes = plan(header["names"], squares)
    if changes and backup:
        Path(backup).mkdir(parents=True, exist_ok=True)
        if not (Path(backup) / pack.name).exists():      # a second run keeps the first backup
            shutil.copy2(pack, Path(backup) / pack.name)
        squares.update(changes)
        p.write_pack(pack, version, header["lo"], header["hi"], squares)
        back = p.read_pack(pack, header["lo"], header["hi"])
        back.pop("__version__")
        want = {k: v for k, v in squares.items() if v and len(v) > 1}
        if {k: v for k, v in back.items() if v and len(v) > 1} != want:
            shutil.copy2(Path(backup) / pack.name, pack)
            raise SystemExit(f"{pack} did not read back as written; restored")
    return len(changes)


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
    if a.jobs > 1 and len(jobs) > 1:
        with Pool(a.jobs) as pool:
            counts = pool.map(do_cell, jobs, chunksize=16)
    else:
        counts = [do_cell(j) for j in jobs]
    cells, squares = sum(1 for c in counts if c), sum(counts)
    print(f"{squares} paved squares {'cleared' if a.write else 'carry edge tiles of water or grass'} in {cells} of {len(labels)} cells")
    return 0 if a.write or not squares else 1


if __name__ == "__main__":
    sys.exit(main())
