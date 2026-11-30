"""Small fire, police, and gas stations for the Springfield metro.

Fill gaps in the satellite towns' fire and police coverage, keep at least
three gas stations per town, and build highway truck stops on rural roads.
Rooms use the names the game stocks: firegarage, firestorage,
policeoffice, policelocker, policegunstorage, gasstore.

    py -3 tools/town_stations.py --dry
    py -3 tools/town_stations.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import lots_target  # noqa: E402
import polish_house_lots as p  # noqa: E402

FLOOR = "floors_interior_tilesandwood_01_0"
TARMAC = "blends_street_01_64"
GRASS = "blends_natural_01_37"
DOOR = ("fixtures_doors_frames_01_38", "fixtures_doors_02_49")
GARAGE = ("walls_garage_02_3", "walls_garage_02_4", "walls_garage_02_5")
WALL_W = "walls_interior_house_03_0"
WALL_N = "walls_interior_house_03_1"
LOCKER_GUN = "furniture_storage_02_8"
LOCKER_ARMOR = "furniture_storage_02_4"
COUNTER = "fixtures_counters_01_35"
SHELF = "furniture_shelving_01_26"
PUMP_HALF = "location_shop_fossoil_01_15"
PUMP_BODY = "location_shop_fossoil_01_14"
TOILET = "fixtures_bathroom_01_3"

# Room names used to recognize existing services.
HAVE = {
    "police": {"policeoffice", "policelocker", "policegunstorage"},
    "fire": {"firegarage", "firestorage"},
    "gas": {"gasstore", "gasstorage"},
}


# Use fixed targets so rerunning the build does not keep adding stations.
TOWN_GAS_TARGET = 3
CITY_GAS_TARGETS = {
    "Springfield North": 4, "Springfield West": 9,
    "Springfield East": 3, "Springfield South": 6,
}
# Inclusive lot cells. Battlefield is part of the metro city frame, outside
# the satellite list, so give it a separate fuel district.
CITY_FUEL_DISTRICTS = {
    "Springfield North": (192, 164, 209, 177),
    "Springfield West": (180, 183, 195, 199),
    "Springfield East": (210, 182, 225, 198),
    "Springfield South": (193, 201, 216, 217),
    "Battlefield": (172, 222, 182, 231),
}

# Fixed forecourt corners in world tiles, on access roads near the highways.
HIGHWAY_STOPS = (
    ("West county highway truck stop", 36495, 49905),
    ("Highway O truck stop", 48132, 36235),
    ("Route 160 truck stop", 47932, 71709),
    ("Old US 65 truck stop", 58637, 62756),
)


# The metro's town sheets include several kilometres of surrounding farmland.
# Keep new pumps within roughly a kilometre of the named town centre.
def gas_placement_rects():
    spec = lots_target.metro_spec()
    rects = {"Battlefield": (173, 223, 179, 229)}
    for town in spec["towns"] if spec else ():
        if town["key"] == "caverns":
            continue
        x0, y0, x1, y1 = town["disc_world_box"]
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        radius = 900
        edge = lots_target.CELL
        rects[town["name"]] = ((cx - radius) // edge, (cy - radius) // edge,
                               (cx + radius) // edge, (cy + radius) // edge)
    return rects


def _grounded(squares, x, y) -> bool:
    return bool(squares.get((x, y, 0)))


def _blocked(solid, road, x, y) -> bool:
    return (x, y) in solid or (x, y) in road or not (0 <= x <= 255 and 0 <= y <= 255)


def _pad_ok(squares, solid, road, ox, oy, w, h, fore) -> bool:
    """Interior is w by h. East and south walls sit one tile outside that.
    `fore` clear rows north of the building are the apron or the pumps."""
    need = []
    for dy in range(h + 1):
        for dx in range(w + 1):
            need.append((ox + dx, oy + dy))
    for dy in range(1, fore + 1):
        for dx in range(w):
            need.append((ox + dx, oy - dy))
    if any(_blocked(solid, road, x, y) for x, y in need):
        return False
    return sum(_grounded(squares, x, y) for x, y in need) >= int(len(need) * 0.6)


def _road_north(squares, names, ox, oy, w) -> bool:
    for dy in range(1, 8):
        for dx in range(w):
            vals = squares.get((ox + dx, oy - dy, 0))
            if not vals:
                continue
            for idx in vals[1:]:
                if idx < len(names) and "street" in names[idx]:
                    return True
    return False


def _find_pad(squares, names, solid, road, w, h, fore):
    fallback = None
    for oy in range(fore + 2, 250 - h, 3):
        for ox in range(4, 250 - w, 3):
            if not _pad_ok(squares, solid, road, ox, oy, w, h, fore):
                continue
            if _road_north(squares, names, ox, oy, w):
                return ox, oy
            if fallback is None:
                fallback = (ox, oy)
    return fallback


def _roof_name(dy, depth) -> str:
    if dy == 0:
        return p.ROOF_ROW[0]
    if dy >= depth - 1:
        return p.ROOF_ROW[2]
    return p.ROOF_ROW[1]


def _roof_east(dy, depth) -> str:
    if dy == 0:
        return p.ROOF_EAST[0]
    if dy >= depth - 1:
        return p.ROOF_EAST[2]
    return p.ROOF_EAST[1]


def _cell_order(rect):
    x0, y0, x1, y1 = rect
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2
    cells = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    cells.sort(key=lambda pxy: -((pxy[0] - cx) ** 2 + (pxy[1] - cy) ** 2))
    return cells


def _owned(header) -> set[str]:
    return {room["name"] for room in header["rooms"] if room["z"] == 0}


def town_services(rect):
    owned = set()
    gas_stations = 0
    gas_cells = set()
    for cx, cy in _cell_order(rect):
        path = p.LIVE / f"{cx}_{cy}.lotheader"
        if path.exists():
            header = p.read_header(path)
            owned |= _owned(header)
            count = sum(any(header["rooms"][i]["z"] == 0 and header["rooms"][i]["name"] in HAVE["gas"]
                            for i in building) for building in header["buildings"])
            if count:
                gas_stations += count
                gas_cells.add((cx, cy))
    return owned, gas_stations, gas_cells


def _new_room(header, name, rects) -> int:
    header["rooms"].append({"name": name, "z": 0, "rects": rects, "objects": []})
    return len(header["rooms"]) - 1


def _paint(squares, names, lookup, header, ox, oy, w, h, room_at, extras) -> None:
    """Shell. `room_at[(dx, dy)]` is the room index for interior floor tiles.

    The north and west outer walls stand on the row 0 and column 0 squares, so those
    squares are inside: each joins the room next to it, header rects and all (full post
    run 2026-11-22: a strip with no room and no roof, 13 shells)."""
    for dx in range(w):
        room_at.setdefault((dx, 0), room_at.get((max(dx, 1), 1), p.NONE_ROOM))
    for dy in range(1, h):
        room_at.setdefault((0, dy), room_at.get((1, dy), p.NONE_ROOM))
    for ri in {v for v in room_at.values() if v != p.NONE_ROOM}:
        r = header["rooms"][ri]
        r["rects"] = [(rx - (rx == ox + 1), ry - (ry == oy + 1), rw + (rx == ox + 1), rh + (ry == oy + 1))
                      for rx, ry, rw, rh in r["rects"]]
    for dy in range(h):
        for dx in range(w):
            tiles = [FLOOR]
            if dx == 0 and dy == 0:
                tiles.append(p.WOOD_NW)
            elif dx == 0:
                tiles.append(p.WOOD_W)
            elif dy == 0 and (dx, dy) in extras:
                tiles.extend(extras[(dx, dy)])
            elif dy == 0:
                tiles.append(p.WOOD_N)
            if (dx, dy) in extras and dy != 0:
                tiles.extend(extras[(dx, dy)])
            room = room_at.get((dx, dy), p.NONE_ROOM)
            p._put(squares, names, lookup, ox + dx, oy + dy, 0, room, tiles, replace=True)
    for dy in range(h):
        p._put(squares, names, lookup, ox + w, oy + dy, 0, p.NONE_ROOM, [p.WOOD_W], replace=False)
    _roof(squares, names, lookup, header, ox, oy, w, h, room_at)
    for dx in range(w):
        p._put(squares, names, lookup, ox + dx, oy + h, 0, p.NONE_ROOM, [p.WOOD_N], replace=False)
    p._put(squares, names, lookup, ox + w, oy + h, 0, p.NONE_ROOM, [p.WOOD_SE], replace=False)


def _roof(squares, names, lookup, header, ox, oy, w, h, room_at) -> None:
    """Ceiling and roof one level up, and the east caps. A cell that held only ground
    (header hi 0) gets its level 1 here: the roof used to be left out there, and the
    stations of two towns stood open to the sky (installed map 2026-11-22: 5 buildings)."""
    header["hi"] = max(header["hi"], 1)
    for dy in range(h):
        for dx in range(w):
            room = room_at.get((dx, dy), p.NONE_ROOM)
            if room != p.NONE_ROOM:
                p._put(squares, names, lookup, ox + dx, oy + dy, 1, room,
                       [p.CEILING, _roof_name(dy, h)], replace=True)
        p._put(squares, names, lookup, ox + w, oy + dy, 1, p.NONE_ROOM,
               [_roof_east(dy, h)], replace=False)


def _fill(room_at, x0, y0, x1, y1, room) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            room_at[(x, y)] = room


def stamp_police(squares, names, lookup, header, ox, oy) -> None:
    w, h = 8, 6
    lobby = _new_room(header, "lobby", [(ox + 1, oy + 1, 3, 2)])
    office = _new_room(header, "policeoffice", [(ox + 4, oy + 1, 4, 2)])
    locker = _new_room(header, "policelocker", [(ox + 1, oy + 3, 3, 3)])
    guns = _new_room(header, "policegunstorage", [(ox + 4, oy + 3, 2, 3)])
    bath = _new_room(header, "bathroom", [(ox + 6, oy + 3, 2, 3)])
    header["buildings"].append([lobby, office, locker, guns, bath])
    room_at = {}
    _fill(room_at, 1, 1, 3, 2, lobby)
    _fill(room_at, 4, 1, 7, 2, office)
    _fill(room_at, 1, 3, 3, 5, locker)
    _fill(room_at, 4, 3, 5, 5, guns)
    _fill(room_at, 6, 3, 7, 5, bath)
    extras = {
        (2, 0): DOOR,
        (4, 0): (p.WOOD_N, WALL_W),
        (4, 1): (WALL_W,),
        (0, 3): (WALL_N,),
        (1, 3): (WALL_N,),
        (2, 3): (WALL_N,),
        (4, 3): (WALL_N, WALL_W),
        (5, 3): (WALL_N,),
        (7, 3): (WALL_N,),
        (2, 4): (LOCKER_ARMOR,),
        (4, 4): (LOCKER_GUN,),
        (5, 1): (COUNTER,),
        (6, 4): (TOILET,),
    }
    _paint(squares, names, lookup, header, ox, oy, w, h, room_at, extras)


def stamp_fire(squares, names, lookup, header, ox, oy) -> None:
    w, h = 11, 7
    bay = _new_room(header, "firegarage", [(ox + 1, oy + 1, 6, 4)])
    office = _new_room(header, "office", [(ox + 7, oy + 1, 4, 2)])
    store = _new_room(header, "firestorage", [(ox + 7, oy + 3, 4, 4)])
    bunk = _new_room(header, "bedroom", [(ox + 1, oy + 5, 4, 2)])
    bath = _new_room(header, "bathroom", [(ox + 5, oy + 5, 2, 2)])
    header["buildings"].append([bay, office, store, bunk, bath])
    room_at = {}
    _fill(room_at, 1, 1, 6, 4, bay)
    _fill(room_at, 7, 1, 10, 2, office)
    _fill(room_at, 7, 3, 10, 6, store)
    _fill(room_at, 1, 5, 4, 6, bunk)
    _fill(room_at, 5, 5, 6, 6, bath)
    extras = {
        (1, 0): (GARAGE[0],),
        (2, 0): (GARAGE[1],),
        (3, 0): (GARAGE[2],),
        (4, 0): (GARAGE[0],),
        (5, 0): (GARAGE[1],),
        (6, 0): (GARAGE[2],),
        (8, 0): DOOR,
        (7, 0): (p.WOOD_N, WALL_W),
        (7, 1): (WALL_W,),
        (7, 2): (WALL_W,),
        (7, 3): (WALL_W, WALL_N),
        (8, 3): (WALL_N,),
        (9, 3): (WALL_N,),
        (0, 5): (WALL_N,),
        (1, 5): (WALL_N,),
        (2, 5): (WALL_N,),
        (3, 5): (WALL_N,),
        (4, 5): (WALL_N,),
        (5, 5): (WALL_N,),
        (6, 5): (WALL_N, TOILET),
        (7, 5): (WALL_W,),
        (7, 6): (WALL_W,),
        (8, 4): (LOCKER_ARMOR,),
        (9, 4): (SHELF,),
        (8, 1): (COUNTER,),
    }
    _paint(squares, names, lookup, header, ox, oy, w, h, room_at, extras)


def stamp_pump(squares, names, lookup, x, y):
    p._put(squares, names, lookup, x - 1, y, 0, p.NONE_ROOM, [TARMAC, PUMP_HALF], replace=True)
    p._put(squares, names, lookup, x, y, 0, p.NONE_ROOM, [TARMAC, PUMP_BODY], replace=True)


def stamp_gas(squares, names, lookup, header, ox, oy) -> None:
    w, h = 8, 6
    store = _new_room(header, "gasstore", [(ox + 1, oy + 1, 7, 2), (ox + 1, oy + 3, 4, 3)])
    bath = _new_room(header, "bathroom", [(ox + 5, oy + 3, 3, 3)])
    header["buildings"].append([store, bath])
    room_at = {}
    _fill(room_at, 1, 1, 7, 2, store)
    _fill(room_at, 1, 3, 4, 5, store)
    _fill(room_at, 5, 3, 7, 5, bath)
    extras = {
        (3, 0): DOOR,
        (5, 3): (WALL_W, WALL_N),
        (6, 3): (WALL_N,),
        (7, 3): (WALL_N,),
        (0, 3): (WALL_N,),
        (1, 3): (WALL_N,),
        (2, 3): (WALL_N,),
        (3, 3): (WALL_N,),
        (2, 1): (COUNTER,),
        (4, 1): (SHELF,),
        (5, 1): (SHELF,),
        (6, 4): (TOILET,),
    }
    _paint(squares, names, lookup, header, ox, oy, w, h, room_at, extras)
    # Two pump islands on the apron, facing the door.
    for px in (ox + 2, ox + 5):
        stamp_pump(squares, names, lookup, px, oy - 3)
    for dy in range(1, 5):
        for dx in range(w):
            x, y = ox + dx, oy - dy
            if squares.get((x, y, 0)) and any(
                idx < len(names) and names[idx] in (PUMP_HALF, PUMP_BODY)
                for idx in squares[(x, y, 0)][1:]
            ):
                continue
            cur = squares.get((x, y, 0))
            if cur and any(idx < len(names) and "street" in names[idx] for idx in cur[1:]):
                continue
            p._put(squares, names, lookup, x, y, 0, p.NONE_ROOM, [TARMAC], replace=True)



TRUCK_WIDTH = 32
TRUCK_DEPTH = 8
TRUCK_APRON = 20
TRUCK_SHOP_X = 12


def stamp_truck_stop(squares, names, lookup, header, x, y):
    for yy in range(y - TRUCK_APRON, y + TRUCK_DEPTH + 1):
        for xx in range(x, x + TRUCK_WIDTH):
            p._put(squares, names, lookup, xx, yy, 0, p.NONE_ROOM, [TARMAC], replace=True)
    stamp_gas(squares, names, lookup, header, x + TRUCK_SHOP_X, y)
    # Put the truck pumps down the centre, with paved pull-through space on
    # either side and room to park along the outer edges of the forecourt.
    for dx in (10, 22):
        for dy in (8, 14):
            stamp_pump(squares, names, lookup, x + dx, y - dy)


def truck_pad_ok(squares, names, solid, road, x, y):
    edge = lots_target.CELL
    if not (0 <= x <= edge - TRUCK_WIDTH and TRUCK_APRON + 1 <= y < edge - TRUCK_DEPTH):
        return False
    front = y - TRUCK_APRON
    # The pull-through entrance meets a road across at least nine tiles.
    entrance = range(x + 8, x + TRUCK_WIDTH - 8)
    if sum((xx, front - 1) in road for xx in entrance) < 9:
        return False
    for yy in range(front, y + TRUCK_DEPTH + 1):
        for xx in range(x, x + TRUCK_WIDTH):
            if (xx, yy) in solid or (xx, yy) in road:
                return False
            tiles = [names[i] for i in (squares.get((xx, yy, 0)) or ())[1:]]
            if tiles and (len(tiles) != 1 or not tiles[0].startswith(
                ("blends_natural_01_", "floors_exterior_natural_01_")
            )):
                return False
    return True


STAMP = {
    "police": (stamp_police, 8, 6, 2),
    "fire": (stamp_fire, 11, 7, 2),
    "gas": (stamp_gas, 8, 6, 5),
}


def write_station(head, pack, header, squares, version, stamp, spot):
    names = header["names"]
    stamp(squares, names, {name: i for i, name in enumerate(names)}, header, *spot)
    original = head.read_bytes()
    p.save_bytes(head, p.write_header(header))
    try:
        p.write_pack(pack, version, header["lo"], header["hi"], squares)
    except Exception:
        p.save_bytes(head, original)
        raise


def place_truck_stop(title, world_x, world_y, dry):
    cx, x = divmod(world_x, lots_target.CELL)
    cy, y = divmod(world_y, lots_target.CELL)
    head = p.LIVE / f"{cx}_{cy}.lotheader"
    pack = p.LIVE / f"world_{cx}_{cy}.lotpack"
    if not head.is_file() or not pack.is_file():
        return False, f"{title}: missing lot {cx}_{cy}"
    header = p.read_header(head)
    shop_square = (x + TRUCK_SHOP_X + 1, y + 1)
    if any(r["name"] == "gasstore" and r["z"] == 0 and shop_square in p.cells_of(r["rects"])
           for r in header["rooms"]):
        return True, f"{title}: truck stop already built"
    squares = p.read_pack(pack, header["lo"], header["hi"])
    version = squares.pop("__version__")
    names = header["names"]
    solid, road = p._solid_and_road(squares, names, header["rooms"])
    if not truck_pad_ok(squares, names, solid, road, x, y):
        return False, f"{title}: truck stop site at {world_x},{world_y} is blocked or lacks road access"
    if not dry:
        write_station(head, pack, header, squares, version, stamp_truck_stop, (x, y))
    return True, f"{title}: truck stop at {world_x},{world_y}"


def place(title, rect, kind, dry: bool, occupied_cells=(), skip_cells=()) -> tuple[str, tuple[int, int] | None]:
    fn, w, h, fore = STAMP[kind]
    fallback = None
    cells = _cell_order(rect)
    cells.sort(key=lambda cell: cell in occupied_cells)
    for cx, cy in cells:
        if (cx, cy) in skip_cells:
            continue
        head = p.LIVE / f"{cx}_{cy}.lotheader"
        pack = p.LIVE / f"world_{cx}_{cy}.lotpack"
        if not head.exists() or not pack.exists():
            continue
        if pack.stat().st_size > 30_000_000:
            continue
        header = p.read_header(head)
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        names = header["names"]
        solid, road = p._solid_and_road(squares, names, header["rooms"])
        spot = _find_pad(squares, names, solid, road, w, h, fore)
        if spot is None:
            continue
        facing = _road_north(squares, names, spot[0], spot[1], w)
        if not facing:
            if kind != "gas" and fallback is None:
                fallback = (cx, cy, spot, header, squares, version)
            continue
        if dry:
            return f"{title} {kind} {cx}_{cy} at {spot} facing street", (cx, cy)
        try:
            write_station(head, pack, header, squares, version, fn, spot)
        except PermissionError:
            return f"{title} {kind} locked {cx}_{cy}", None
        return f"{title} {kind} {cx}_{cy} at {spot} facing street", (cx, cy)
    if fallback is None:
        return f"{title} {kind} no suitable pad", None
    cx, cy, spot, header, squares, version = fallback
    if dry:
        return f"{title} {kind} {cx}_{cy} at {spot} open ground", (cx, cy)
    head = p.LIVE / f"{cx}_{cy}.lotheader"
    pack = p.LIVE / f"world_{cx}_{cy}.lotpack"
    try:
        write_station(head, pack, header, squares, version, fn, spot)
    except PermissionError:
        return f"{title} {kind} locked {cx}_{cy}", None
    return f"{title} {kind} {cx}_{cy} at {spot} open ground", (cx, cy)


def roof_missing(lots: Path, write: bool) -> int:
    """Lay the roof on stations that stand without one, in the folder given: those stamped
    before _roof raised a ground-only cell's level (the build of 2026-11-22: five, in two
    cells). Returns how many it found; with `write` they are roofed. For the copy the
    game reads (tools/install_metro.ps1), like tools/unpad_names.py."""
    station = set().union(*HAVE.values())
    sizes = {(w, h) for _fn, w, h, _fore in STAMP.values()}
    found = 0
    for head in sorted(lots.glob("*.lotheader")):
        header = p.read_header(head)
        mine = [ids for ids in header["buildings"]
                if any(header["rooms"][i]["name"] in station for i in ids)
                and all(header["rooms"][i]["z"] == 0 for i in ids)]
        if not mine:
            continue
        pack = lots / f"world_{head.stem}.lotpack"
        squares = p.read_pack(pack, header["lo"], header["hi"])
        version = squares.pop("__version__")
        names = header["names"]
        lookup = {n: i for i, n in enumerate(names)}
        done = 0
        for ids in mine:
            room_at = {(x, y): i for i in ids for x, y in p.cells_of(header["rooms"][i]["rects"])}
            if any(len(squares.get((x, y, 1)) or ()) > 1 for x, y in room_at):
                continue                          # it has its roof
            ox, oy = min(x for x, _ in room_at), min(y for _, y in room_at)
            w, h = max(x for x, _ in room_at) - ox + 1, max(y for _, y in room_at) - oy + 1
            if len(room_at) != w * h or (w, h) not in sizes:
                continue                          # not one of ours: a vanilla station, left alone
            _roof(squares, names, lookup, header, ox, oy, w, h,
                  {(x - ox, y - oy): i for (x, y), i in room_at.items()})
            done += 1
        if done and write:
            p.write_pack(pack, version, header["lo"], header["hi"], squares)
            p.save_bytes(head, p.write_header(header))
        found += done
    return found


def main() -> int:
    if "--roofs" in sys.argv:
        lots, write = Path(sys.argv[sys.argv.index("--roofs") + 1]), "--write" in sys.argv
        n = roof_missing(lots, write)
        print(f"{n} stations {'roofed' if write else 'stand without a roof'} in {lots}")
        return 0 if write or not n else 1
    dry = "--dry" in sys.argv
    towns = p.sat_rects()
    districts = CITY_FUEL_DISTRICTS | towns
    gas_rects = gas_placement_rects()
    missing = False
    for title, rect in districts.items():
        owned, gas_stations, gas_cells = town_services(rect)
        if title in towns:
            for kind in ("police", "fire"):
                if owned & HAVE[kind]:
                    print(f"{title} {kind} already", flush=True)
                    continue
                message, _ = place(title, rect, kind, dry)
                print(message, flush=True)
        target = CITY_GAS_TARGETS.get(title, TOWN_GAS_TARGET)
        print(f"{title}: {gas_stations} existing gas stations, target {target}", flush=True)
        planned_cells = set()
        for _ in range(max(0, target - gas_stations)):
            message, cell = place(title, gas_rects.get(title, rect), "gas", dry, gas_cells, planned_cells)
            print(message, flush=True)
            if cell is None:
                missing = True
                break
            gas_cells.add(cell)
            if dry:
                planned_cells.add(cell)
    if lots_target.metro_spec() is not None:
        for title, x, y in HIGHWAY_STOPS:
            ok, message = place_truck_stop(title, x, y, dry)
            print(message, flush=True)
            missing |= not ok
    return int(missing)


if __name__ == "__main__":
    sys.exit(main())
