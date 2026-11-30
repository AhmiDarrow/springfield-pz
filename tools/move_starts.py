"""Move every start that is not in a home into the nearest home in its own town.

    py -3 -I tools/move_starts.py --plan       list the moves, write output/fix/starts_plan.json
    py -3 -I tools/move_starts.py --write      plan again on the lots, then write the start files

Vanilla starts every player indoors in a house. Springfield's town starts were
put in KnoxMap's houses, and the house restamp later replaced most of those
houses, so 52 of 68 starts stood in yards, lots and streets (the game logs
"initSpawnBuildings: no room or building" for each).

A start already in a home room stays. Any other moves to the nearest bedroom
or living room (then kitchen) inside its own town's bounds (the city for the
downtown starts), on a floor square with nothing else on it and no wall on
it, as near the room's middle as it can be; each start gets a building of its
own. Files written: tools/spawns/map/spawn_<town>.lua (synced into the mod by
tools/sync_mod.py) and the installed map's spawnpoints.lua for downtown, plus
the KnoxMap output copy of downtown's.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import add_rooms as ar  # noqa: E402
import audit_map as am  # noqa: E402
import lots_target  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "output" / "fix" / "starts_plan.json"
SRC = ROOT / "tools" / "spawns" / "map"
OUT_DOWNTOWN = lots_target.knox_project() / "downtown_spawnpoints.lua"
NONE = 0xFFFFFFFF
PREFER = ("bedroom", "kidsbedroom", "livingroom", "kitchen")
RADIUS_CELLS = 3
TOWN_OF_FILE = {"spawn_battlefield.lua": "SgfBattlefield", "spawn_nixa.lua": "SgfNixa",
                "spawn_ozark.lua": "SgfOzark", "spawn_republic.lua": "SgfRepublic",
                "spawn_rogersville.lua": "SgfRogersville", "spawn_strafford.lua": "SgfStrafford",
                "spawn_willard.lua": "SgfWillard", "spawnpoints.lua": "city"}


# Battlefield is part of the city on the metro map: it has no spawn file of its
# own there (write_town_spawns.py), so a leftover old one is not read.
if lots_target.is_metro():
    TOWN_OF_FILE["spawn_battlefield.lua"] = None


def town_boxes() -> dict:
    """{map name: Town}: each town's world_box and extra core boxes (lots_target.Town.holds)
    from metro_region.json, or place_cell + origin shift on the old stitched map."""
    return {t.map_name: t for t in lots_target.towns()}


def where(boxes, x, y) -> str:
    for name, town in boxes.items():
        if town.holds(x, y):
            return name
    return "city"


def candidates(x, y, town, boxes, cache):
    """Home rooms near (x, y), in the town: (distance, world square, room name, building key)."""
    out = []
    cx0, cy0 = x // 256, y // 256
    for cx in range(cx0 - RADIUS_CELLS, cx0 + RADIUS_CELLS + 1):
        for cy in range(cy0 - RADIUS_CELLS, cy0 + RADIUS_CELLS + 1):
            key = (cx, cy)
            if key not in cache:
                cache[key] = am.load(p.LIVE, cx, cy)
            c = cache[key]
            if not c:
                continue
            h, sq = c
            names = h["names"]
            room_building = {}
            for bi, ids in enumerate(h["buildings"]):
                for ri in ids:
                    room_building[ri] = bi
            for ri, r in enumerate(h["rooms"]):
                if r["z"] != 0 or r["name"] not in PREFER:
                    continue
                cells = [(a, b) for a, b in p.cells_of(r["rects"]) if 0 <= a < 256 and 0 <= b < 256]
                if len(cells) < 6:
                    continue
                mx = sum(a for a, _ in cells) / len(cells)
                my = sum(b for _, b in cells) / len(cells)
                best = None
                for a, b in cells:
                    v = sq.get((a, b, 0))
                    ts = [names[i] for i in v[1:] if i < len(names)] if v else []
                    # One indoor floor tile and nothing else: lawn under a ghost room
                    # is a floor too, and is no place to start.
                    if len(ts) != 1 or not ar.indoor_floor(ts[0]):
                        continue   # furniture, a wall or a rug edge here: not a place to stand
                    d = (a - mx) ** 2 + (b - my) ** 2
                    if best is None or d < best[0]:
                        best = (d, a, b)
                if best is None:
                    continue
                X, Y = cx * 256 + best[1], cy * 256 + best[2]
                if where(boxes, X, Y) != town:
                    continue
                dist = ((X - x) ** 2 + (Y - y) ** 2) ** 0.5
                rank = PREFER.index(r["name"]) // 2      # bedrooms and living rooms first
                out.append((rank, dist, (X, Y), r["name"], (cx, cy, room_building.get(ri, -ri))))
    out.sort()
    return out


def room_at(h: dict, x: int, y: int) -> str | None:
    """The z 0 room whose header rects hold cell square (x, y): squares carry no room id
    (0xFFFFFFFF), the header rects are the rooms (full post run 2026-11-22)."""
    for r in h["rooms"]:
        if r["z"] == 0 and any(rx <= x < rx + w and ry <= y < ry + hh for rx, ry, w, hh in r["rects"]):
            return r["name"]
    return None


def plan() -> dict:
    boxes = town_boxes()
    files = [f for f in sorted(SRC.glob("spawn_*.lua")) if TOWN_OF_FILE.get(f.name)] + [p.LIVE / "spawnpoints.lua"]
    used = set()
    cache = {}
    moves = []
    for f in files:
        town = TOWN_OF_FILE[f.name]
        for x, y in [tuple(map(int, m)) for m in re.findall(r"posX = (\d+), posY = (\d+)", f.read_text(encoding="utf-8"))]:
            c = am.load(p.LIVE, x // 256, y // 256)
            room = room_at(c[0], x % 256, y % 256) if c else None
            if room in am.HOME_ROOMS and room not in ("garage", "closet"):
                moves.append({"file": f.name, "from": [x, y], "to": [x, y], "room": room, "moved": False})
                continue
            pick = next((c for c in candidates(x, y, town, boxes, cache) if c[4] not in used), None)
            if pick is None:
                moves.append({"file": f.name, "from": [x, y], "to": [x, y], "room": room, "moved": False,
                              "note": "no home found nearby"})
                continue
            used.add(pick[4])
            moves.append({"file": f.name, "from": [x, y], "to": list(pick[2]), "room": pick[3], "moved": True,
                          "distance": round(pick[1])})
    return {"moves": moves}


def write(data: dict) -> list:
    changed = []
    by_file = {}
    for m in data["moves"]:
        by_file.setdefault(m["file"], []).append(m)
    for name, ms in by_file.items():
        targets = [p.LIVE / name] if name == "spawnpoints.lua" else [SRC / name]
        if name != "spawnpoints.lua" and (p.LIVE / name).exists():
            targets.append(p.LIVE / name)      # write_town_spawns wrote both copies
        if name == "spawnpoints.lua" and OUT_DOWNTOWN.exists():
            targets.append(OUT_DOWNTOWN)
        for path in targets:
            text = path.read_text(encoding="utf-8")
            for m in ms:
                if not m["moved"]:
                    continue
                old = f"posX = {m['from'][0]}, posY = {m['from'][1]}, posZ = 0"
                new = f"posX = {m['to'][0]}, posY = {m['to'][1]}, posZ = 0"
                if old in text:
                    text = text.replace(old, new, 1)
            path.write_text(text, encoding="utf-8", newline="\n")
            changed.append(str(path))
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args(argv)
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    if args.plan:
        data = plan()
        PLAN.write_text(json.dumps(data, indent=1), encoding="utf-8")
        moved = [m for m in data["moves"] if m["moved"]]
        stuck = [m for m in data["moves"] if m.get("note")]
        print(f"{len(moved)} moved, {len(data['moves']) - len(moved) - len(stuck)} already in a home, {len(stuck)} with no home near")
        for m in data["moves"]:
            print(f"  {m['file']:24} {m['from']} -> {m['to']} {m['room']} {m.get('distance', '')} {m.get('note', '')}")
    elif args.write:
        # Plan on the lots as they are now (full post run 2026-11-22: --write alone found no plan).
        data = plan()
        PLAN.write_text(json.dumps(data, indent=1), encoding="utf-8")
        print("\n".join(write(data)))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
