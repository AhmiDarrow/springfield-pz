"""Compare the Springfield underground between two copies of the map.

    py -3 -I tools/underground_diff.py BACKUP_DIR          backup vs the live Workshop map

For every cell that holds an sgf_ room (the Kearney bunker and warehouse, the
cave legs, the lab and the other hand-built underground), compares:
  * the sgf_ room definitions (name, level, rectangles, objects);
  * every square below ground (z < 0), all tiles;
  * every square in an sgf_ room's column, on every level.
Prints each cell that differs and what changed. Exit 1 if anything did.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402


def sgf_cells(folder: Path) -> list[str]:
    out = []
    for hp in folder.glob("*.lotheader"):
        if b"sgf_" in hp.read_bytes():
            out.append(hp.stem)
    return sorted(out)


def snapshot(folder: Path, stem: str):
    h = p.read_header(folder / f"{stem}.lotheader")
    sq = p.read_pack(folder / f"world_{stem}.lotpack", h["lo"], h["hi"])
    sq.pop("__version__", None)
    names = h["names"]
    rooms = sorted((r["name"], r["z"], tuple(map(tuple, r["rects"])), tuple(map(tuple, r["objects"])))
                   for r in h["rooms"] if r["name"].startswith("sgf_"))
    cols = set()
    for r in h["rooms"]:
        if r["name"].startswith("sgf_"):
            cols |= p.cells_of(r["rects"])
    under = {}
    for (x, y, z), v in sq.items():
        if z < 0 or (x, y) in cols:
            under[(x, y, z)] = tuple(names[i] for i in v[1:] if i < len(names))
    room_of = {}
    for r in h["rooms"]:
        if r["name"].startswith("sgf_"):
            for c in p.cells_of(r["rects"]):
                room_of[(c[0], c[1], r["z"])] = r["name"]
    return rooms, under, room_of


def compare(args):
    old_dir, new_dir, stem = args
    try:
        r0, u0, _ = snapshot(Path(old_dir), stem)
        r1, u1, _ = snapshot(Path(new_dir), stem)
    except Exception as e:
        return stem, [f"unreadable: {e}"]
    notes = []
    if r0 != r1:
        notes.append(f"sgf rooms differ ({len(r0)} -> {len(r1)})")
    keys = set(u0) | set(u1)
    changed = [k for k in keys if u0.get(k) != u1.get(k)]
    if changed:
        z = sorted({k[2] for k in changed})
        sample = sorted(changed)[:3]
        notes.append(f"{len(changed)} underground squares differ on levels {z}; e.g. "
                     + "; ".join(f"{k}: {u0.get(k)} -> {u1.get(k)}" for k in sample))
    return stem, notes


def main(argv: list[str]) -> int:
    old = Path(argv[0])
    new = Path(argv[1]) if len(argv) > 1 else p.LIVE
    cells = sorted(set(sgf_cells(old)) | set(sgf_cells(new)))
    bad = 0
    with ProcessPoolExecutor(6) as ex:
        for stem, notes in ex.map(compare, [(str(old), str(new), s) for s in cells]):
            if notes:
                bad += 1
                print(stem, " | ".join(notes))
    print(f"sgf cells compared: {len(cells)}, differing: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
