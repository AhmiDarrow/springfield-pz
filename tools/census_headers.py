"""Count tile families across every installed lot header. Read only."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402

LOTS = lots_target.lots_dir()   # SPRINGFIELD_LOTS (tools/lots_target.py; required on the metro map)
FAMILIES = ("vegetation_", "e_", "walls_", "floors_", "blends_street", "fixtures_stairs_", "furniture_", "roofs_")


def families(path: Path) -> set[str]:
    data = path.read_bytes()
    if data[:4] != b"LOTH":
        return set()
    n = struct.unpack_from("<I", data, 8)[0]
    i = 12
    found = set()
    for _ in range(n):
        j = data.index(b"\n", i)
        name = data[i:j]
        for fam in FAMILIES:
            if name.startswith(fam.encode()):
                found.add(fam)
        i = j + 1
        if len(found) == len(FAMILIES):
            # Still must walk the rest? No, we only need presence.
            break
    return found


def main() -> None:
    files = list(LOTS.glob("[0-9]*_[0-9]*.lotheader"))
    counts = {fam: 0 for fam in FAMILIES}
    both = 0
    road_wall = 0
    n = 0
    for path in files:
        found = families(path)
        n += 1
        for fam in found:
            counts[fam] += 1
        if ("vegetation_" in found or "e_" in found) and ("floors_" in found or "walls_" in found):
            both += 1
        if "blends_street" in found and "walls_" in found:
            road_wall += 1
    print(f"headers={n}")
    for fam, c in counts.items():
        print(f"  {fam} {c}")
    print(f"veg_and_building={both}")
    print(f"street_and_walls={road_wall}")


if __name__ == "__main__":
    main()
