"""Tests for tools/rural_life.py.

    py -3 -m pytest -q tests/test_rural_life.py
    py -3 -I tests/test_rural_life.py --make-test-lots   build output/metro/ruraltest/bitmap/lots_pristine
                                                       (3x3 cells round the farms at real 37.024,-93.478)
    py -3 -I tests/test_rural_life.py --place-real NAME  copy a farmstead test compile
                                                       (output/metro/farmtest/NAME/new) into the live frame
                                                       as output/metro/ruraltest/NAME/lots_pristine

Unit tests run on small synthetic lots in tmp_path. The bitmap test lots are made
from the SpringfieldMetro ground and vegetation bitmaps (read only) like
tests/test_add_lake_resort.py's, with two farmsteads stamped as rooms; the real test
lots are a KnoxMap compile of a rural window with knoxbuild's farmsteads (barns,
chicken coops) placed into the live frame the way tools/place_metro.py does. Both
kinds are skipped when their folder is missing.
"""
from __future__ import annotations

import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import polish_house_lots as p  # noqa: E402
import rural_life as rl  # noqa: E402

NONE = 0xFFFFFFFF
TESTLOTS = ROOT / "output" / "metro" / "ruraltest"
FARM_LATLON = (37.024, -93.478)


# ---------------------------------------------------------------- synthetic lots

def write_cell(folder: Path, ck, ground, rooms=(), buildings=(), extra=None, hi=0):
    """A cell whose z0 squares are ground(X, Y) -> list of tile names."""
    names: list[str] = []
    lookup: dict[str, int] = {}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(names)
            names.append(t)
        return lookup[t]

    sq = {}
    bx, by = ck[0] * 256, ck[1] * 256
    for x in range(256):
        for y in range(256):
            sq[(x, y, 0)] = [NONE] + [idx(t) for t in ground(bx + x, by + y)]
    for (X, Y, z), (room, tiles) in (extra or {}).items():
        if bx <= X < bx + 256 and by <= Y < by + 256:
            sq[(X - bx, Y - by, z)] = [room] + [idx(t) for t in tiles]
    h = {"version": 1, "names": names, "field_a": 8, "field_b": 8, "lo": 0, "hi": hi,
         "rooms": list(rooms), "buildings": list(buildings), "chunks": bytearray(1024)}
    folder.mkdir(parents=True, exist_ok=True)
    p.save_bytes(folder / f"{ck[0]}_{ck[1]}.lotheader", p.write_header(h))
    p.write_pack(folder / f"world_{ck[0]}_{ck[1]}.lotpack", 1, 0, hi, sq)


def building(X0, Y0, w, h, rooms, ground_tile="blends_natural_01_16"):
    """Rooms side by side along x (name, width), walls round, a roof on z1.
    Returns ([room dicts in world rects], {(X, Y, z): (room index, tiles)})."""
    out_rooms, extra = [], {}
    x = X0
    for k, (name, rw) in enumerate(rooms):
        out_rooms.append({"name": name, "z": 0, "rects": [(x, Y0, rw, h)], "objects": []})
        for i in range(rw):
            for j in range(h):
                t = [ground_tile, "floors_interior_tilesandwood_01_13"]
                if x + i == X0:
                    t.append("walls_exterior_house_01_0")
                if j == 0:
                    t.append("walls_exterior_house_01_1")
                extra[(x + i, Y0 + j, 0)] = (k, t)
                extra[(x + i, Y0 + j, 1)] = (NONE, ["roofs_01_0"])
        x += rw
    for j in range(h):
        extra[(X0 + w, Y0 + j, 0)] = (NONE, [ground_tile, "walls_exterior_house_01_0"])
    for i in range(w):
        extra[(X0 + i, Y0 + h, 0)] = (NONE, [ground_tile, "walls_exterior_house_01_1"])
    return out_rooms, extra


def place_buildings(folder: Path, cells, ground, blds):
    """Write cells with the buildings [(X0, Y0, w, h, [(room, width)])], rooms clipped by cell."""
    per = {ck: ([], [], {}) for ck in cells}
    for X0, Y0, w, h, rooms in blds:
        rr, extra = building(X0, Y0, w, h, rooms)
        for ck in cells:
            bx, by = ck[0] * 256, ck[1] * 256
            rooms_, blds_, ex_ = per[ck]
            local = {}
            for k, r in enumerate(rr):
                a, b, ww, hh = r["rects"][0]
                a0, b0 = max(a, bx), max(b, by)
                a1, b1 = min(a + ww, bx + 256), min(b + hh, by + 256)
                if a1 > a0 and b1 > b0:
                    local[k] = len(rooms_)
                    rooms_.append({"name": r["name"], "z": 0, "rects": [(a0 - bx, b0 - by, a1 - a0, b1 - b0)],
                                   "objects": []})
            if local:
                blds_.append(list(local.values()))
            for (X, Y, z), (k, t) in extra.items():
                if bx <= X < bx + 256 and by <= Y < by + 256:
                    ex_[(X, Y, z)] = (local.get(k, NONE) if k != NONE else NONE, t)
    for ck in cells:
        rooms_, blds_, ex_ = per[ck]
        write_cell(folder, ck, ground, rooms_, blds_, ex_, hi=1 if rooms_ else 0)


def tiny_lots(folder: Path):
    """2x2 cells (100..101 x 100..101): dark grass, a road along Y = 25700 and a farm
    (house, barn, coop) south of it, a town in the far corner."""
    cells = [(100, 100), (101, 100), (100, 101), (101, 101)]
    rng = random.Random(3)

    def ground(X, Y):
        if 25696 <= Y < 25704:
            return ["blends_street_01_48"]
        if 25900 <= X < 25904 and Y > 25704:
            return ["blends_street_01_48"]     # a farm lane
        t = [f"blends_natural_01_{rng.choice((16, 21, 22, 23))}", "blends_grassoverlays_01_8"]
        if 25750 <= Y < 25760 and 25640 <= X < 25700:
            t.append("vegetation_trees_01_8")
        return t

    blds = [(25880, 25720, 14, 10, [("kitchen", 7), ("bedroom", 7)]),
            (25930, 25740, 20, 14, [("barn", 20)]),
            (25930, 25765, 8, 6, [("chickencoop", 8)])]
    place_buildings(folder, cells, ground, blds)
    (folder / "objects.lua").write_text(
        'objects = {\n  { name = "", type = "TownZone", x = 25600, y = 25600, z = 0, width = 30, height = 30 },\n}\n')
    return cells


def run(lots: Path, tmp: Path, *extra) -> dict:
    rc = rl.main(["--write", "--lots", str(lots), "--state", str(tmp / "state"), "--backup-dir", str(tmp / "backup"),
                  "--project", "none", "--jobs", "1", *extra])
    rep = json.loads((tmp / "state" / "report.json").read_text())
    rep["rc"] = rc
    return rep


def digest(folder: Path) -> dict:
    return {f.name: hashlib.md5(f.read_bytes()).hexdigest() for f in sorted(folder.iterdir()) if f.is_file()}


# ---------------------------------------------------------------- refusals

def test_unset_lots_refused(monkeypatch):
    monkeypatch.delenv("SPRINGFIELD_LOTS", raising=False)
    with pytest.raises(SystemExit):
        rl.main(["--write"])


def test_main_checkout_and_game_refused():
    old = Path(__file__).resolve().parents[1] / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMO" / "x"
    for bad in (str(old),   # read only from any checkout
                str(Path.home() / "Zomboid" / "mods" / "x")):
        with pytest.raises(SystemExit) as e:
            rl.main(["--write", "--lots", bad])
        assert "REFUSED" in str(e.value)


# ---------------------------------------------------------------- pure pieces

def test_hash_is_fixed():
    assert rl.mix(1, 2, 3) == rl.mix(1, 2, 3)
    assert rl.mix(1, 2, 3) != rl.mix(3, 2, 1)
    assert rl.mix(0) == 7960286522194355700      # pinned: a change reshuffles every farm
    v = rl.mix_grid(np.arange(1000), np.arange(1000) * 7, 5)
    assert ((v >= 0) & (v < 1)).all() and len(set(v.tolist())) > 990


def test_plot_grid_tiles_each_block():
    for bi in range(-3, 4):
        for bj in range(-3, 4):
            plots = rl.block_plots(bi, bj)
            area = sum((c - a) * (d - b) for _, (a, b, c, d) in plots)
            assert area == rl.PITCH * rl.PITCH
            for _, (a, b, c, d) in plots:
                assert rl.MIN_SPLIT <= c - a <= rl.PITCH - 0 and rl.MIN_SPLIT <= d - b <= rl.PITCH
    got = rl.plots_in(1000, 1000, 1256, 1256)
    for pid, r in got:
        assert rl.plot_rect(pid) == r
        assert r[0] < 1256 and r[2] > 1000
    # every square of the box is in exactly one plot
    cover = np.zeros((256, 256), int)
    for _, (a, b, c, d) in got:
        cover[max(b, 1000) - 1000:min(d, 1256) - 1000, max(a, 1000) - 1000:min(c, 1256) - 1000] += 1
    assert (cover == 1).all()


def test_classify_squares():
    names = ["blends_natural_01_16", "blends_natural_01_48", "blends_street_01_48", "blends_natural_02_0",
             "vegetation_trees_01_8", "fencing_01_20", "vegetation_farm_01_33", "blends_grassoverlays_01_3",
             "floors_interior_tilesandwood_01_13", "roofs_01_0", "street_decoration_01_18", "blends_natural_01_64"]
    h = {"names": names, "hi": 1}
    sq = {(0, 0, 0): [NONE, 0, 7], (1, 0, 0): [NONE, 1], (2, 0, 0): [NONE, 2], (3, 0, 0): [NONE, 3],
          (4, 0, 0): [NONE, 0, 4], (5, 0, 0): [NONE, 0, 5], (6, 0, 0): [NONE, 11, 6], (7, 0, 0): [0, 8],
          (8, 0, 0): [NONE, 0], (8, 0, 1): [NONE, 9], (9, 0, 0): [NONE, 0, 10], (10, 0, 0): [NONE, 11]}
    cls, mail = rl.classify(h, sq)
    want = [rl.OPEN, rl.LIGHT, rl.ROAD, rl.WATER, rl.TREE, rl.OBJ, rl.FARMED, rl.BUILT, rl.BUILT, rl.OBJ, rl.DIRT]
    assert [int(c) for c in cls[0, :11]] == want
    assert mail == [(9, 0)]


def test_fence_line_closes_and_gates_are_vanilla_pairs():
    edges = rl.fence_line((10, 20, 14, 23))
    assert len(edges) == 2 * 4 + 2 * 3
    assert (10, 20, "N") in edges and (10, 20, "W") in edges and (14, 22, "W") in edges and (13, 23, "N") in edges
    assert rl.GATE["N"] == ("fixtures_doors_fences_01_122", "fixtures_doors_fences_01_123")
    assert rl.GATE["W"] == ("fixtures_doors_fences_01_121", "fixtures_doors_fences_01_120")
    item = rl.normalize({"floor": None, "add": [rl.WIRE["N"], rl.GATE["N"][0], rl.WIRE["W"]]})
    assert item["add"] == [rl.GATE["N"][0], rl.WIRE["W"]]


def test_zombie_types_from_rooms():
    def b(area, names=None):
        return {"area": area, "names": sorted(names or area)}
    assert rl.ztype_of(b({"policeoffice": 60, "hall": 40})) == "Police"
    assert rl.ztype_of(b({"church": 30, "hall": 200})) == "Church"
    assert rl.ztype_of(b({"office": 80, "hall": 20})) == "Offices"
    assert rl.ztype_of(b({"office": 30, "bedroom": 40, "kitchen": 30})) is None
    assert rl.ztype_of(b({"bedroom": 40, "kitchen": 30})) is None


def test_ranch_names_are_vanilla_definitions():
    defs = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\lua\shared"
                r"\Definitions\animal\RanchZoneDefinitions.lua")
    if not defs.exists():
        pytest.skip("no game install")
    text = defs.read_text(encoding="utf-8", errors="replace")
    for name in list(rl.RANCH) + list(rl.PADDOCK_RANCH) + ["chicken"]:
        assert f'RanchZoneDefinitions.type["{name}"]' in text, name


def test_add_life_leaves_open_herds_to_rural_life():
    import os
    cwd = os.getcwd()
    try:
        import add_life
    finally:
        os.chdir(cwd)
    assert add_life.open_herds("auto") is False      # the metro map
    assert add_life.open_herds("on") is True


# ---------------------------------------------------------------- a synthetic farm, written

def test_write_tiny_farm_is_idempotent_and_clean(tmp_path):
    lots = tmp_path / "lots"
    tiny_lots(lots)
    pristine = digest(lots)
    rep = run(lots, tmp_path)
    assert rep["rc"] == 0 and not rep["problems"] and not rep["refused"], rep
    assert rep["farms"].get("barn") == 1
    assert rep["tiles"].get("add:fencing_01", 0) > 100
    zones = rep["zones"]
    assert zones.get("Farm:") == 1 and zones.get("ZombiesType:Farm") == 1
    assert zones.get("Ranch:chicken") == 1
    assert zones.get("ParkingStall:farm") == 1
    assert rep["ranch_zones"] >= 1                     # the coop (a pasture or paddock by hash)
    first = digest(lots)
    assert first != pristine
    text = (lots / "objects.lua").read_text()
    assert text.count(rl.BEGIN.strip()) == 1 and 'type = "TownZone"' in text
    assert 'properties = { Direction = "' in text
    # again: the same bytes, objects.lua included
    rep2 = run(lots, tmp_path)
    assert rep2["rc"] == 0
    assert digest(lots) == first
    # every written cell against its backup: nothing on a road, a building or water
    for key in json.loads((tmp_path / "state" / "written.json").read_text()):
        ck = tuple(int(v) for v in key.split("_"))
        assert rl.check_cell(lots, tmp_path / "backup", ck) == []
    # no tile of ours on the road rows or inside the buildings
    for ck in [(100, 100), (101, 100), (100, 101), (101, 101)]:
        h, sq, _ = rl.read_cell(lots, ck)
        h0, sq0, _ = rl.read_cell(tmp_path / "backup", ck) if (tmp_path / "backup" / f"{ck[0]}_{ck[1]}.lotheader").exists() \
            else (h, sq, None)
        for (x, y, z), v in sq.items():
            Y = ck[1] * 256 + y
            if z == 0 and 25696 <= Y < 25704:
                assert [h["names"][i] for i in v[1:]] == ["blends_street_01_48"]


def test_changed_cell_stops_a_rerun(tmp_path):
    lots = tmp_path / "lots"
    tiny_lots(lots)
    run(lots, tmp_path)
    written = json.loads((tmp_path / "state" / "written.json").read_text())
    key = sorted(written)[0]
    pack = lots / f"world_{key}.lotpack"
    pack.write_bytes(pack.read_bytes() + b"\0")
    with pytest.raises(SystemExit) as e:
        run(lots, tmp_path)
    assert "changed since rural_life wrote it" in str(e.value)
    rep = run(lots, tmp_path, "--force")
    assert rep["rc"] == 0


def test_cells_restore_when_nothing_is_left_to_draw(tmp_path, monkeypatch):
    lots = tmp_path / "lots"
    tiny_lots(lots)
    pristine = digest(lots)
    run(lots, tmp_path)
    assert digest(lots) != pristine
    # nothing to draw any more (no worked plot, no farm): every cell goes back to its backup
    monkeypatch.setattr(rl, "WORKED_MIN", 10 ** 9)
    monkeypatch.setattr(rl, "find_farms", lambda buildings, towns: [])
    rep = run(lots, tmp_path)
    assert rep["rc"] == 0 and rep["plots"] == {} and rep["cells_written"] == 0
    after = digest(lots)
    for name, md5 in pristine.items():
        if name != "objects.lua":
            assert after[name] == md5, name
    assert rl.BEGIN.strip() not in (lots / "objects.lua").read_text() or rep["zones"] == {}


# ---------------------------------------------------------------- bitmap test lots (real ground)

def make_test_lots(out: Path = TESTLOTS / "bitmap" / "lots_pristine") -> list:
    """3x3 lot cells round the farms at real 37.024,-93.478 from the SpringfieldMetro ground and
    vegetation bitmaps, with two farmsteads (house, barn, coop) on open ground near a road."""
    import add_lake_resort as ar
    import lots_target
    X, Y = (int(v) for v in lots_target.latlon_to_world(*FARM_LATLON))
    cx, cy = X // 256, Y // 256
    cells = [(cx + i, cy + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    x0, y0 = (cx - 1) * 256, (cy - 1) * 256
    T = ar.BitmapTerrain((x0, y0, 768, 768))
    g = T.ground
    rng = random.Random(7)
    alias = {(90, 100, 35): (16, 21, 22, 23), (117, 117, 47): (32, 37, 38, 39), (145, 135, 60): (48, 53, 54, 55),
             (120, 70, 20): (64, 69, 70, 71)}
    trees = [f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11)]

    def ground(Xq, Yq):
        i, j = Yq - y0, Xq - x0
        c = tuple(int(v) for v in g[i, j])
        if T.water(Xq, Yq):
            return [f"blends_natural_02_{rng.choice((0, 5, 6, 7))}"]
        if T.street(Xq, Yq):
            return ["blends_street_01_48"]
        t = [f"blends_natural_01_{rng.choice(alias.get(c, (16, 21, 22, 23)))}", "blends_grassoverlays_01_8"]
        if T.tree(Xq, Yq) and rng.random() < 0.35:
            t.append(rng.choice(trees))
        return t

    # two farmsteads on open ground: the nearest spots to the real point that fit
    open_ = np.ones((768, 768), bool)
    for j in range(768):
        for i in range(768):
            if T.water(x0 + i, y0 + j) or T.street(x0 + i, y0 + j) or T.tree(x0 + i, y0 + j):
                open_[j, i] = False
    spots = rl.rect_spots(open_, 60, 40)
    jj, ii = np.nonzero(spots)
    d = np.hypot(ii + x0 + 30 - X, jj + y0 + 20 - Y)
    order = np.argsort(d)
    farms = []
    for k in order:
        fx, fy = int(ii[k] + x0), int(jj[k] + y0)
        if all(abs(fx - a) > 250 or abs(fy - b) > 250 for a, b in farms):
            farms.append((fx, fy))
        if len(farms) == 2:
            break
    blds = []
    for fx, fy in farms:
        blds += [(fx + 2, fy + 2, 14, 10, [("kitchen", 7), ("bedroom", 7)]),
                 (fx + 30, fy + 4, 20, 14, [("barn", 12), ("farmstorage", 8)]),
                 (fx + 30, fy + 26, 8, 6, [("chickencoop", 8)])]
    out.mkdir(parents=True, exist_ok=True)
    place_buildings(out, cells, ground, blds)
    (out / "objects.lua").write_text(
        f'objects = {{\n  {{ name = "", type = "TownZone", x = {x0}, y = {y0}, z = 0, width = 20, height = 20 }},\n}}\n')
    (out / "farms.json").write_text(json.dumps({"farms": farms, "point": [X, Y]}))
    return cells


def place_real(name: str) -> Path:
    """output/metro/farmtest/NAME/new/FarmNAME (a rural test compile with farmsteads) into the
    live frame: cells renamed by its region's region_cells, objects.lua from its .pzw."""
    import place_metro
    src = ROOT / "output" / "metro" / "farmtest" / name
    proj = src / "new" / f"Farm{name}"
    region = json.loads((src / "region" / "metro_region.json").read_text())
    cx0, cy0 = region["region_cells"][:2]
    X0, Y0 = region["region_world"][:2]
    dest = TESTLOTS / name / "lots_pristine"
    dest.mkdir(parents=True, exist_ok=True)
    for hp in (proj / "lots").glob("*.lotheader"):
        a, b = map(int, hp.stem.split("_"))
        shutil.copy2(hp, dest / f"{a + cx0}_{b + cy0}.lotheader")
        shutil.copy2(proj / "lots" / f"world_{a}_{b}.lotpack", dest / f"world_{a + cx0}_{b + cy0}.lotpack")
    place_metro.write_objects(proj, dest, X0, Y0)
    return dest


def run_folder(pristine: Path, tmp: Path, project: str = "none", jobs: int = 4) -> tuple[dict, dict, dict]:
    lots = tmp / "lots"
    shutil.copytree(pristine, lots)
    args = ["--write", "--lots", str(lots), "--state", str(tmp / "state"), "--backup-dir", str(tmp / "backup"),
            "--jobs", str(jobs)]
    if project:
        args += ["--project", project]
    assert rl.main(args) == 0
    first = digest(lots)
    assert rl.main(args) == 0
    second = digest(lots)
    rep = json.loads((tmp / "state" / "report.json").read_text())
    return rep, first, second


@pytest.mark.skipif(not (TESTLOTS / "bitmap" / "lots_pristine" / "objects.lua").exists(),
                    reason="no bitmap test lots (--make-test-lots)")
def test_bitmap_lots_round_the_real_farms(tmp_path):
    rep, first, second = run_folder(TESTLOTS / "bitmap" / "lots_pristine", tmp_path)
    assert first == second
    assert not rep["problems"] and not rep["refused"]
    assert rep["farms"].get("barn") == 2
    assert rep["zones"].get("Ranch:chicken") == 2 and rep["zones"].get("Farm:") == 2
    assert rep["tiles"].get("add:fencing_01", 0) > 1000
    assert sum(rep["plots"].values()) >= 6


@pytest.mark.skipif(not (TESTLOTS / "ruralA" / "lots_pristine" / "objects.lua").exists(),
                    reason="no real rural test lots (--place-real ruralA)")
def test_real_rural_lots(tmp_path):
    rep, first, second = run_folder(TESTLOTS / "ruralA" / "lots_pristine", tmp_path, project="")
    assert first == second
    assert not rep["problems"] and not rep["refused"]
    assert rep["farms"].get("barn", 0) >= 5 and rep["ranch_zones"] >= 5
    assert rep["zones"].get("ParkingStall:farm", 0) >= 5
    assert rep["tiles"].get("refused_squares", 0) == 0


if __name__ == "__main__":
    if "--make-test-lots" in sys.argv:
        made = make_test_lots()
        print(f"wrote {len(made)} cells to {TESTLOTS / 'bitmap' / 'lots_pristine'}")
    elif "--place-real" in sys.argv:
        name = sys.argv[sys.argv.index("--place-real") + 1]
        print(f"placed {place_real(name)}")
    else:
        sys.exit(pytest.main([__file__, "-q"]))
