"""streets.xml: no street past the map's cells.

The road network is drawn for the whole region, wider than the cells that were built
(installed map of 2026-11-22: 3,785 of 68,310 points in cells with no lots, 292 streets
wholly outside). The in-game map names streets over empty land, and the game refuses the
road zones past its grid at every load (2,203 lines of `not adding suspicious zone "" "Nav"`).

A point is kept when its cell has a .lotheader. A street that leaves the map and comes
back becomes one street per run of points inside; a run of one point is dropped.

    python tools/clip_streets.py <map folder>                      check: exit 1 if any
    python tools/clip_streets.py <map folder> --write [--backup DIR]

tools/place_metro.py clips as it writes the file; tools/install_metro.ps1 runs this on
the new copy.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

CELL = 256
STREET = re.compile(r"[ \t]*<street\b.*?</street>[ \t]*\n?", re.S)
POINT = re.compile(r'[ \t]*<point x="(-?[\d.]+)" y="(-?[\d.]+)"/>[ \t]*\n?')


def map_cells(folder: Path) -> set:
    return {tuple(int(v) for v in f.name[:-len(".lotheader")].split("_"))
            for f in folder.glob("*.lotheader")}


def clip(text: str, cells: set) -> tuple:
    """(new text, points dropped, streets dropped). Streets wholly inside are not touched."""
    dropped = [0, 0]

    def street(m):
        s = m.group(0)
        points = list(POINT.finditer(s))
        inside = [(int(float(p.group(1))) // CELL, int(float(p.group(2))) // CELL) in cells
                  for p in points]
        if all(inside):
            return s
        # shortcut: a street ends at its last point inside, not on the cell edge itself;
        # cut the crossing segment at the edge if the gap ever shows on the map.
        runs, run = [], []
        for p, ok in zip(points, inside):
            if ok:
                run.append(p.group(0))
            else:
                runs.append(run)
                run = []
        runs = [r for r in runs + [run] if len(r) > 1]
        dropped[0] += len(points) - sum(len(r) for r in runs)
        dropped[1] += not runs
        head, tail = s[:points[0].start()], s[points[-1].end():]
        return "".join(head + "".join(r) + tail for r in runs)

    return STREET.sub(street, text), dropped[0], dropped[1]


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    write = "--write" in args
    backup = Path(args[args.index("--backup") + 1]) if "--backup" in args else None
    folder = Path(args[0])
    path = folder / "streets.xml"
    if not path.exists():
        print(f"clip_streets: no streets.xml in {folder}")
        return 0
    cells = map_cells(folder)
    if not cells:
        print(f"clip_streets: no .lotheader in {folder}; nothing to clip against")
        return 2
    text = path.read_text(encoding="utf-8")
    new, points, streets = clip(text, cells)
    print(f"clip_streets: {points} points outside the map's {len(cells)} cells, "
          f"{streets} streets wholly outside")
    if new == text:
        return 0
    if not write:
        return 1
    if backup:
        backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backup / path.name)
    # In place, not by rename: the test server's copy is a hard link to this file.
    with open(path, "w", encoding="utf-8", newline="") as out:
        out.write(new)
    print(f"clip_streets: wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
