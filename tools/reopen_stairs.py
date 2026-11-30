"""Reopen squares floored over a basement stair.

    py -3 -I tools/reopen_stairs.py --check
    py -3 -I tools/reopen_stairs.py --write

Before 2026-11-16, fix_room_floors floored empty room squares on the ground
floor even with a stair directly below, sealing basement stairs from above.
This finds room squares at z >= 0 that have stairs directly below, carry a
floor, and were empty in the backup taken before the city run, and empties
them again. Backs up each changed cell first.
"""
from __future__ import annotations

import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ORIG = ROOT / "output" / "lot_backups" / "city_20261115-203500"
NONE = 0xFFFFFFFF


def work(args):
    stem, write, bdir = args
    try:
        h = p.read_header(p.LIVE / f"{stem}.lotheader")
        if h["lo"] >= 0:
            return stem, 0
        sq = p.read_pack(p.LIVE / f"world_{stem}.lotpack", h["lo"], h["hi"])
        ver = sq.pop("__version__")
        names = h["names"]
        stairs = {(x, y, z) for (x, y, z), v in sq.items()
                  if any(names[i].startswith("fixtures_stairs") for i in v[1:] if i < len(names))}
        if not stairs:
            return stem, 0
        old = None
        if (ORIG / f"{stem}.lotheader").exists():
            h0 = p.read_header(ORIG / f"{stem}.lotheader")
            old = p.read_pack(ORIG / f"world_{stem}.lotpack", h0["lo"], h0["hi"])
        sealed = []
        for (x, y, z) in stairs:
            above = (x, y, z + 1)
            v = sq.get(above)
            if not v or len(v) != 2 or not names[v[1]].startswith("floors_"):
                continue  # only a lone floor tile, the kind fix_room_floors lays
            if old is not None and old.get(above):
                continue  # it was there before: not ours to open
            sealed.append(above)
        if sealed and write:
            for n in (f"{stem}.lotheader", f"world_{stem}.lotpack"):
                shutil.copy2(p.LIVE / n, Path(bdir) / n)
            for k in sealed:
                sq.pop(k, None)
            p.write_pack(p.LIVE / f"world_{stem}.lotpack", ver, h["lo"], h["hi"], sq)
        return stem, len(sealed)
    except Exception as e:
        return stem, f"error {e}"


def main(argv):
    write = "--write" in argv
    if write:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("Project Zomboid is running; nothing written")
    bdir = ROOT / "output" / "lot_backups" / ("reopen_stairs_" + time.strftime("%Y%m%d-%H%M%S"))
    if write:
        bdir.mkdir(parents=True)
    stems = sorted(hp.stem for hp in p.LIVE.glob("*.lotheader"))
    total, cells, errors = 0, 0, 0
    with ProcessPoolExecutor(6) as ex:
        for stem, n in ex.map(work, [(s, write, str(bdir)) for s in stems], chunksize=16):
            if isinstance(n, str):
                errors += 1
                print(stem, n)
            elif n:
                total += n
                cells += 1
    print(f"squares {'reopened' if write else 'sealed over a stair'}: {total} in {cells} cells; errors {errors}")


if __name__ == "__main__":
    main(sys.argv[1:])
