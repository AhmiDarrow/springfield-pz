"""Tests for tools/street_life.py.

    py -3 -m pytest -q tests/test_street_life.py

Unit tests run on a small synthetic town in tmp_path (one cell: two streets, a row of shops
with a car park, a block of houses, a bus stop). The real-lots tests run on the city test
window output/metro/streettest/city/lots_restamped (a KnoxMap compile of west Springfield,
cells 177..188 x 190..201, with restamp_city run on it) and are skipped when it is missing.
The vanilla tile checks need the game's tile definitions (Steam install) and skip without them.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import polish_house_lots as p  # noqa: E402
import street_life as sl  # noqa: E402

NONE = 0xFFFFFFFF
TESTLOTS = ROOT / "output" / "metro" / "streettest"
HAVE_TILES = p.TILES.exists()
CK = (100, 100)
MIX0 = 0x6E789E6AA1B965F4   # splitmix64, the second output for seed 0
BX, BY = CK[0] * 256, CK[1] * 256

GRASS = "blends_natural_01_16"
ASPHALT = "blends_street_01_96"
WALK = "floors_exterior_tilesandstone_01_3"
FLOOR = "floors_interior_tilesandwood_01_13"
WALL_W = "walls_exterior_house_01_0"
WALL_N = "walls_exterior_house_01_1"
DOOR_S = "fixtures_doors_01_1"          # a door in a north-edge wall line


# ---------------------------------------------------------------- synthetic town

def town_squares():
    """{(x, y, z): (room index or NONE, [tiles])} and the rooms and buildings of one cell:
    an east-west street (y 120..127) and a north-south one (x 60..67), a walk along the
    street's south side, three shops south of it with a car park behind, and nine houses
    north of it."""
    sq = {}
    rooms, buildings = [], []
    for x in range(256):
        for y in range(256):
            t = [GRASS]
            if 120 <= y < 128 or 60 <= x < 68:
                t = [ASPHALT]
            elif y in (128, 129) and x >= 68:
                t = [WALK]
            elif 168 <= y < 196 and 76 <= x < 236:
                t = [ASPHALT]                     # the car park, right behind the shops
            sq[(x, y, 0)] = [NONE, t]

    def building(x0, y0, w, h, names, door=None):
        ids = []
        rw = w // len(names)
        for k, name in enumerate(names):
            rooms.append({"name": name, "z": 0, "rects": [(x0 + k * rw, y0, rw if k < len(names) - 1 else w - k * rw, h)],
                          "objects": []})
            ids.append(len(rooms) - 1)
        buildings.append(ids)
        for i in range(w):
            for j in range(h):
                t = [GRASS, FLOOR]
                if i == 0:
                    t.append(WALL_W)
                if j == 0:
                    t.append(WALL_N)
                sq[(x0 + i, y0 + j, 0)] = [NONE, t]
                sq[(x0 + i, y0 + j, 1)] = [NONE, ["roofs_01_0"]]
        for j in range(h):                        # the east wall on the squares outside
            sq[(x0 + w, y0 + j, 0)][1].append(WALL_W)
        for i in range(w):                        # the south wall
            sq[(x0 + i, y0 + h, 0)][1].append(WALL_N)
        if door:
            dx, dy = door
            sq[(dx, dy, 0)][1].append(DOOR_S)

    for k in range(3):                            # shops facing the street, doors on the north
        x0 = 76 + k * 54
        building(x0, 136, 46, 32, ["grocery", "office"], door=(x0 + 20, 136))
    for i in range(3):                            # houses north of the street
        for j in range(3):
            x0, y0 = 90 + i * 40, 20 + j * 32
            building(x0, y0, 16, 12, ["livingroom", "kitchen", "bedroom"], door=(x0 + 5, y0 + 12))
    return sq, rooms, buildings


def write_town(folder: Path) -> None:
    sq, rooms, buildings = town_squares()
    names, lookup = [], {}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(names)
            names.append(t)
        return lookup[t]

    out = {k: [v[0]] + [idx(t) for t in v[1]] for k, v in sq.items()}
    h = {"version": 1, "names": names, "field_a": 8, "field_b": 8, "lo": 0, "hi": 1,
         "rooms": rooms, "buildings": buildings, "chunks": bytearray(1024)}
    folder.mkdir(parents=True, exist_ok=True)
    p.save_bytes(folder / f"{CK[0]}_{CK[1]}.lotheader", p.write_header(h))
    p.write_pack(folder / f"world_{CK[0]}_{CK[1]}.lotpack", 1, 0, 1, out)
    (folder / "objects.lua").write_text("objects = {\n}\n", encoding="utf-8")


def stops_file(path: Path) -> Path:
    """A stop list in SpringfieldBusStops.lua's form: one stop with its booth on the walk."""
    path.write_text('local stops = {\n\t{ "test_stop", "Test, MO", %d, %d, { "SlowHound" }, 37.2, -93.3, '
                    '{ %d, %d, "N" } },\n}\n' % (BX + 200, BY + 129, BX + 200, BY + 130), encoding="utf-8")
    return path


def digest(folder: Path) -> dict:
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.glob("*.lot*"))}


def run(lots: Path, tmp: Path, *extra) -> int:
    return sl.main(["--write", "--lots", str(lots), "--state", str(tmp / "state"), "--backup-dir",
                    str(tmp / "backup"), "--project", "none", "--jobs", "1", "--no-skip",
                    "--stops", str(stops_file(tmp / "stops.lua")), *extra])


def added_squares(before: Path, after: Path, ck=CK) -> dict:
    """{(x, y, z): [tiles added]} between two copies of a cell."""
    h0, s0, _ = sl.read_cell(before, ck)
    h1, s1, _ = sl.read_cell(after, ck)
    out = {}
    for k in set(s0) | set(s1):
        a = [h0["names"][i] for i in s0.get(k, [NONE])[1:]]
        b = [h1["names"][i] for i in s1.get(k, [NONE])[1:]]
        if a != b:
            assert b[:len(a)] == a, f"tiles removed at {k}"
            out[k] = b[len(a):]
    return out


# ---------------------------------------------------------------- unit tests

def test_unset_lots_refused(monkeypatch):
    monkeypatch.delenv("SPRINGFIELD_LOTS", raising=False)
    if not sl.lots_target.is_metro():
        pytest.skip("old map: SPRINGFIELD_LOTS has a default")
    with pytest.raises(SystemExit):
        sl.main(["--plan", "--project", "none"])


def test_main_checkout_and_game_refused():
    old = Path(__file__).resolve().parents[1] / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMO" / "lots"
    for bad in (old,   # read only from any checkout
                Path.home() / "Zomboid" / "Workshop" / "x"):
        if not sl.lots_target.strict():
            pytest.skip("not strict")
        with pytest.raises(SystemExit):
            sl.main(["--write", "--lots", str(bad), "--project", "none"])


def test_hash_is_fixed():
    assert sl.mix(1, 2, 3) == sl.mix(1, 2, 3) != sl.mix(3, 2, 1)
    assert sl.mix(0) == MIX0
    xs, ys = np.array([5, 6]), np.array([7, 7])
    assert sl.mix_grid(xs, ys, 9).tolist() == sl.mix_grid(xs, ys, 9).tolist()
    assert sum(sl.stoch_round(0.25, i) for i in range(4000)) in range(900, 1100)


def test_building_classes():
    def r(*names, foot=(10, 10)):
        return [{"name": n, "z": 0, "rects": [(0, 0, *foot)], "objects": []} for n in names]
    assert sl.building_class(r("livingroom", "kitchen", "bedroom", "bathroom", foot=(6, 6))) == "house"
    assert sl.building_class(r("livingroom", "kitchen", "bedroom", foot=(30, 20))) == "flats"
    assert sl.building_class(r("shed", foot=(4, 4))) == "shed"
    assert sl.building_class(r("grocery", "office")) == "shop"
    assert sl.building_class(r("warehouse", "factorystorage")) == "works"


def test_bus_stops_are_read_from_the_lua():
    stops = sl.bus_stops()
    assert len(stops) >= 8
    sq = [s for s in stops if s["id"] == "sgf_square"][0]
    assert (sq["x"], sq["y"]) == (51728, 47579) and sq["booth"] == [51727, 47578, "E"]
    assert all(s["booth"] for s in stops)


def test_vanilla_densities_are_the_survey():
    """The constants are the survey's numbers (output/metro/street_life/vanilla_survey.json)."""
    path = ROOT / "output" / "metro" / "street_life" / "vanilla_survey.json"
    if not path.exists():
        pytest.skip("no vanilla survey")
    d = json.loads(path.read_text())
    for kind in sl.KINDS:
        for f, v in sl.VANILLA[kind]["per_km2"].items():
            assert v == d[kind]["per_km2"][f], (kind, f)
        for f, v in sl.VANILLA[kind]["per_house"].items():
            assert v == d[kind]["per_house"][f], (kind, f)


@pytest.mark.skipif(not HAVE_TILES, reason="no vanilla tile definitions")
def test_tiles_are_vanilla_and_face_the_way_we_say():
    props = {}
    file, sizex, depth, xy, cur = None, 8, 0, (0, 0), {}
    for line in p.TILES.open(encoding="latin-1"):
        raw = line.strip()
        if raw == "{":
            depth += 1
            if depth == 2:
                xy, cur = (0, 0), {}
            continue
        if raw == "}":
            if depth == 2 and file:
                props[f"{file}_{xy[0] + xy[1] * sizex}"] = cur
            depth -= 1
            continue
        k, _, v = raw.partition("=")
        k, v = k.strip(), v.strip()
        if depth == 1 and k == "file":
            file = v
        elif depth == 1 and k == "size":
            sizex = int(v.split(",")[0])
        elif depth == 2 and k == "xy":
            a, b = v.split(",")
            xy = (int(a), int(b))
        elif depth == 2:
            cur[k] = v
    for t in sl.TILE_FAMILY:
        assert t in props, t
    for fam, table in (("dumpster", sl.DUMPSTER), ("bench", sl.BENCH)):
        for d, pairs in table.items():
            for a, b in pairs:
                assert props[a]["Facing"] == props[b]["Facing"] == d, (fam, a, b)
                second = "1,0" if d in "SN" else "0,1"
                assert props[a]["SpriteGridPos"] == "0,0" and props[b]["SpriteGridPos"] == second, (a, b)
    for d, tiles in sl.PICNIC.items():
        assert [props[t]["SpriteGridPos"] for t in tiles] == ["0,0", "1,0", "0,1", "1,1"]
        assert all(props[t]["Facing"] == d for t in tiles)
    for d, (a, b) in sl.BEACH_CHAIR.items():
        assert props[a]["Facing"] == props[b]["Facing"] == d
    for table in (sl.PAYPHONE, sl.POSTBOX, sl.DOGHOUSE, sl.WHEELIE):
        for d, t in table.items():
            assert props[t]["Facing"] == d, t
    assert props[sl.HYDRANT] == {} or "Facing" not in props[sl.HYDRANT]
    assert all("lightR" in props[t] for t in sl.LIGHT_HEAD.values())
    assert all(props[t]["CustomName"] == "Trash" for t in sl.LITTER)
    # no newspaper box tile in vanilla: nothing to place
    assert not any("news" in (q.get("CustomName", "") + q.get("GroupName", "")).lower() for q in props.values())


def test_ground_and_blocks_of_the_synthetic_town(tmp_path):
    sl.load_wall_sides()
    write_town(tmp_path / "lots")
    h, sq, _ = sl.read_cell(tmp_path / "lots", CK)
    G = sl.Ground(h, sq, CK)
    assert G.g[124, 10] == sl.ROAD and G.g[10, 64] == sl.ROAD
    assert G.g[190, 150] == sl.LOT
    assert G.g[129, 100] == sl.WALK and G.g[150, 100] == sl.ROOM
    assert G.fl[136, 96] & sl.DOOR and G.fl[134, 96] & sl.DOORZ
    assert G.fl[150, 100] & sl.BUSY
    kinds = G.blocks()
    assert kinds[2][1] == "strip" and kinds[0][2] == "residential"
    assert {b["cls"] for b in G.buildings} == {"shop", "house"}


def test_write_is_idempotent_and_clean(tmp_path):
    lots = tmp_path / "lots"
    write_town(lots)
    pristine = tmp_path / "pristine"
    shutil.copytree(lots, pristine)
    assert run(lots, tmp_path) == 0
    first = digest(lots)
    assert first != digest(pristine)
    assert run(lots, tmp_path) == 0
    assert digest(lots) == first
    rep = json.loads((tmp_path / "state" / "report.json").read_text())
    assert not rep["problems"] and not rep["errors"]
    assert sl.main(["--check", "--lots", str(lots), "--state", str(tmp_path / "state"),
                    "--backup-dir", str(tmp_path / "backup"), "--project", "none"]) == 0
    added = added_squares(pristine, lots)
    sl.load_wall_sides()
    h, sq, _ = sl.read_cell(pristine, CK)
    G = sl.Ground(h, sq, CK)
    fams = Counter()
    for (x, y, z), tiles in added.items():
        for t in tiles:
            fams[sl.TILE_FAMILY.get(t, "head" if t in sl.LIGHT_HEAD.values() else t)] += 1
        if z == 1:
            assert tiles[0] in sl.LIGHT_HEAD.values()
            continue
        assert G.g[y, x] not in (sl.ROAD, sl.DRIVE, sl.ROOM, sl.WATER), (x, y, tiles)
        assert not G.fl[y, x] & (sl.DOOR | sl.CURB | sl.STALL | sl.COVER), (x, y, tiles)
        assert sl.EDGE <= x < 256 - sl.EDGE and sl.EDGE <= y < 256 - sl.EDGE
        solid = not all(t in sl.LITTER or t in sl.WALL_LAMPS for t in tiles)
        if solid:
            assert not G.fl[y, x] & sl.DOORZ, (x, y, tiles)
    assert fams["litter"] > 0 and fams["light"] > 0 and fams["dumpster"] >= 2
    # the stop's two benches stand beside its booth, facing the street (north)
    near = [(x, y) for (x, y, z), t in added.items() if z == 0 and any(q in sl.BENCH_TILES for q in t)
            and abs(x - 200) <= 8 and abs(y - 130) <= 2]
    assert len(near) >= 4
    assert rep["placed"].get("bench:stop") == 2


def test_changed_cell_stops_a_rerun(tmp_path):
    lots = tmp_path / "lots"
    write_town(lots)
    assert run(lots, tmp_path) == 0
    hp = lots / f"{CK[0]}_{CK[1]}.lotheader"
    hp.write_bytes(hp.read_bytes())          # same bytes: fine
    assert run(lots, tmp_path) == 0
    pack = lots / f"world_{CK[0]}_{CK[1]}.lotpack"
    pack.write_bytes(pack.read_bytes() + b"\0")
    with pytest.raises(SystemExit):
        run(lots, tmp_path)
    assert run(lots, tmp_path, "--force") == 0


def test_cells_of_others_are_left_alone(tmp_path):
    resort = tmp_path / "resort.json"
    rural = tmp_path / "rural.json"
    resort.write_text(json.dumps({"232_137": "x"}))
    rural.write_text(json.dumps({"100_100": "y", "232_137": "z"}))
    skip = sl.others_cells(resort, rural)
    assert skip[(232, 137)] == "lake resort" and skip[(100, 100)] == "rural life"
    lakes = sl.lake_cells()
    assert (59440 // 256, 35104 // 256) in lakes and (50400 // 256, 37330 // 256) in lakes
    lots = tmp_path / "lots"
    write_town(lots)
    before = digest(lots)
    rep = sl.write_all(lots, tmp_path / "state", tmp_path / "backup", False, 1, None, skip=skip,
                       stops_path=stops_file(tmp_path / "stops.lua"))
    assert digest(lots) == before and rep["skipped"] == {"rural life": 1}


def test_nothing_to_place_restores_the_cell(tmp_path, monkeypatch):
    lots = tmp_path / "lots"
    write_town(lots)
    pristine = digest(lots)
    assert run(lots, tmp_path) == 0
    assert digest(lots) != pristine
    monkeypatch.setattr(sl, "cell_plan", lambda G, ck, stops, parks: ({}, {}))
    assert run(lots, tmp_path) == 0
    assert digest(lots) == pristine


# ---------------------------------------------------------------- the city test window

CITY = TESTLOTS / "city" / "lots_restamped"


@pytest.mark.skipif(not (CITY / "objects.lua").exists(), reason="no city test lots (see the module docstring)")
def test_city_window(tmp_path):
    lots = tmp_path / "lots"
    shutil.copytree(CITY, lots)
    args = ["--write", "--lots", str(lots), "--state", str(tmp_path / "state"), "--backup-dir",
            str(tmp_path / "backup"), "--project", "none", "--jobs", "4", "--no-skip"]
    assert sl.main(args) == 0
    first = digest(lots)
    assert sl.main(args) == 0
    assert digest(lots) == first
    rep = json.loads((tmp_path / "state" / "report.json").read_text())
    assert not rep["problems"] and not rep["errors"]
    placed = Counter()
    for k, v in rep["placed"].items():
        placed[k.split(":")[0]] += v
    for fam in ("litter", "dumpster", "bench", "hydrant", "light", "postbox"):
        assert placed[fam] > 0, fam


def test_square_mask_leaves_the_plaza_to_build_square():
    """The two squares the full post run's ledger refused (litter, a lamp on
    build_square's plaza in cell 201_185) are in the mask; a cell away from it has none."""
    m = sl.square_mask((201, 185))
    assert m is not None and m[158, 251] and m[200, 248]
    assert sl.square_mask((150, 150)) is None
