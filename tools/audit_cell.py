"""Read-only audit of one installed lot cell. Does not modify the live map.

Usage: python audit_cell.py 42 29
Prints counts of collisions that make a generated city look stamped out.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_underground as u

LOTS = u.LOTS
KNOXLOTS = u.KNOXLOTS


def classify(names: list[str]) -> set[str]:
    kinds = set()
    for name in names:
        if name.startswith(("vegetation_", "e_")):
            kinds.add("veg")
        elif name.startswith(("blends_street",)) or "location_road" in name or "street_" in name:
            kinds.add("road")
        elif name.startswith("walls_") or name.startswith("industry_01_"):
            kinds.add("wall")
        elif name.startswith("floors_") or name.startswith("carpentry_02_"):
            kinds.add("floor")
        elif name.startswith("furniture_") or name.startswith("appliances_") or name.startswith("fixtures_doors"):
            kinds.add("furn")
        elif name.startswith("fixtures_stairs_"):
            kinds.add("stair")
        elif name.startswith("roofs_"):
            kinds.add("roof")
    return kinds


def audit(cx: int, cy: int) -> None:
    work = Path(tempfile.gettempdir()) / f"sgf_audit_{cx}_{cy}"
    if work.exists():
        shutil.rmtree(work)
    orig = work / "orig"
    src = work / "src"
    orig.mkdir(parents=True)
    for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
        path = LOTS / name
        if not path.exists():
            print(f"MISSING {cx},{cy}")
            return
        shutil.copy2(path, orig / name)
    subprocess.run(
        [str(KNOXLOTS), "export", str(orig), str(src), "--keep-zombie"],
        check=True, capture_output=True, text=True,
    )
    cell = u.parse_kcell((src / f"cell_{cx}_{cy}.kcell").read_bytes())
    veg_floor = veg_wall = road_wall = furn_bare = stairs = stair_bad = 0
    examples = []
    ox, oy = cx * 256, cy * 256
    # Index squares by (x, y, z) for the stair-hole check.
    have = {}
    for (z, x, y), (_room, tiles) in cell.squares.items():
        names = [cell.names[i] for i in tiles]
        kinds = classify(names)
        have[(z, x, y)] = kinds
        world = (ox + x, oy + y, z)
        if "veg" in kinds and "floor" in kinds:
            veg_floor += 1
            if len(examples) < 6:
                examples.append(("veg_on_floor", world, names[:6]))
        if "veg" in kinds and "wall" in kinds:
            veg_wall += 1
        if "road" in kinds and "wall" in kinds:
            road_wall += 1
            if len(examples) < 8:
                examples.append(("wall_in_road", world, names[:6]))
        if "furn" in kinds and "floor" not in kinds and "road" not in kinds:
            furn_bare += 1
        if "stair" in kinds:
            stairs += 1
            above = have.get((z + 1, x, y))
            # The hole is the absence of a floor on the level above. Checked in a second pass.
    for (z, x, y), kinds in have.items():
        if "stair" not in kinds:
            continue
        above = have.get((z + 1, x, y))
        if above is None or "floor" not in above and "road" not in above:
            continue
        # Surface roads/grass are floors of a sort. A stair wants the tiles above
        # gone. Count it only when the square above still has a solid floor tile.
        if above and ("floor" in above or "road" in above):
            stair_bad += 1
            if len(examples) < 10:
                examples.append(("stair_capped", (ox + x, oy + y, z), sorted(above)))
    rooms = {}
    for name, _z, rects, _obj in cell.rooms:
        rooms[name] = rooms.get(name, 0) + len(rects)
    print(
        f"CELL {cx},{cy} z={cell.min_z}..{cell.max_z} squares={len(cell.squares)} "
        f"rooms={len(cell.rooms)} buildings={len(cell.buildings)}"
    )
    print(
        f"  veg_on_floor={veg_floor} veg_on_wall={veg_wall} wall_in_road={road_wall} "
        f"furn_without_floor={furn_bare} stairs={stairs} capped_stairs={stair_bad}"
    )
    top = sorted(rooms.items(), key=lambda kv: -kv[1])[:8]
    print("  rooms", top)
    for kind, world, names in examples:
        print(f"  eg {kind} {world} {names}")


if __name__ == "__main__":
    audit(int(sys.argv[1]), int(sys.argv[2]))
