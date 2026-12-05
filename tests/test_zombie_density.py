"""Tests for tools/zombie_density.py.

    py -3 -m pytest -q tests/test_zombie_density.py

Unit tests run on synthetic cells in tmp_path. The test-window test reads the city window
output/metro/densitytest/city/lots_pristine (a copy of output/metro/streettest/city/lots_after)
read only and is skipped when it is missing.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import add_lake_resort as alr  # noqa: E402
import polish_house_lots as p  # noqa: E402
import zombie_density as zd  # noqa: E402

NONE = 0xFFFFFFFF
CK = (100, 100)
GRASS = "blends_natural_01_16"
ASPHALT = "blends_street_01_96"
WATER = "blends_natural_02_0"
TREE = "e_americanholly_1_0"
FLOOR = "floors_interior_tilesandwood_01_13"
CITY = ROOT / "output" / "metro" / "densitytest" / "city" / "lots_pristine"
K = {k: i for i, k in enumerate(zd.KINDS)}


# ---------------------------------------------------------------- synthetic cells

def write_cell(folder: Path, ck, squares: dict, rooms: list, buildings: list, tail: bytes | None = None) -> None:
    """squares {(x, y): [tiles]} at z 0 (the rest grass)."""
    names, lookup = [], {}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(names)
            names.append(t)
        return lookup[t]

    sq = {}
    for x in range(256):
        for y in range(256):
            sq[(x, y, 0)] = [NONE] + [idx(t) for t in squares.get((x, y), [GRASS])]
    h = {"version": 1, "names": names, "field_a": 8, "field_b": 8, "lo": 0, "hi": 0,
         "rooms": rooms, "buildings": buildings, "chunks": bytearray(tail or bytes(1024))}
    folder.mkdir(parents=True, exist_ok=True)
    p.save_bytes(folder / f"{ck[0]}_{ck[1]}.lotheader", p.write_header(h))
    p.write_pack(folder / f"world_{ck[0]}_{ck[1]}.lotpack", 1, 0, 0, sq)


def building(rooms: list, buildings: list, x0: int, y0: int, w: int, h: int, names: list[str]) -> None:
    ids = []
    rw = max(1, w // len(names))
    for k, name in enumerate(names):
        a = x0 + k * rw
        ww = rw if k < len(names) - 1 else x0 + w - a
        rooms.append({"name": name, "z": 0, "rects": [(a, y0, ww, h)], "objects": []})
        ids.append(len(rooms) - 1)
    buildings.append(ids)


def town_cell(folder: Path, ck=CK, tail: bytes | None = None) -> None:
    """Houses in the north-west quarter, shops in the north-east, a school in the
    south-west, forest, water and a road in the south-east."""
    squares, rooms, buildings = {}, [], []
    for x0 in range(4, 120, 20):                    # houses, 16 x 12, rows 20 apart
        for y0 in range(4, 120, 20):
            building(rooms, buildings, x0, y0, 14, 12, ["livingroom", "kitchen", "bedroom"])
    for x0 in range(132, 252, 30):                  # shops
        for y0 in range(4, 120, 24):
            building(rooms, buildings, x0, y0, 26, 20, ["grocery", "office"])
    building(rooms, buildings, 30, 160, 40, 30, ["elementaryclassroom", "hall", "bathroom"])
    for x in range(176, 256):
        for y in range(176, 256):
            if x >= 240:
                squares[(x, y)] = [ASPHALT]             # a north-south road, 16 wide
            elif y >= 224:
                squares[(x, y)] = [WATER]
            elif (x + y) % 3 == 0:
                squares[(x, y)] = [GRASS, TREE]
    for r in rooms:
        for a, b, w, h in r["rects"]:
            for x in range(a, a + w):
                for y in range(b, b + h):
                    squares[(x, y)] = [GRASS, FLOOR]
    write_cell(folder, ck, squares, rooms, buildings, tail)


def sha(folder: Path) -> str:
    d = hashlib.sha256()
    for f in sorted(Path(folder).glob("*")):
        if f.is_file():
            d.update(f.name.encode())
            d.update(f.read_bytes())
    return d.hexdigest()


def run_args(tmp: Path, lots: Path, *extra: str) -> list[str]:
    return ["--lots", str(lots), "--state", str(tmp / "state"), "--backup-dir", str(tmp / "backup"),
            "--resort-density", str(tmp / "none.json"), "--resort-written", str(tmp / "none.json"),
            "--resort-backup", str(tmp / "none"), "--jobs", "1", *extra]


# ---------------------------------------------------------------- the header tail

def test_tail_is_chunk_x_major():
    g = np.zeros((32, 32), np.uint8)
    g[3, 5] = 7                                     # cy 3, cx 5
    tail = zd.grid_tail(g)
    assert len(tail) == 1024 and tail[5 * 32 + 3] == 7 and sum(tail) == 7
    assert (zd.tail_grid(tail) == g).all()


def test_rects_floor_covers_the_lake_rects_chunks():
    """Every 8x8 chunk a lake rect touches gets its level (the highest where they meet);
    zombie_density is the one density writer, add_lake_resort only records the rects."""
    rects = [(CK[0] * 256 + 13, CK[1] * 256 + 40, 30, 9, 3), (CK[0] * 256 - 20, CK[1] * 256 + 250, 60, 40, 2)]
    floor = zd.rects_floor(CK, rects)
    want = np.zeros((32, 32), np.uint8)
    want[5:7, 1:6] = 3          # x 13..42 -> chunks 1..5, y 40..48 -> chunks 5..6
    want[31, 0:5] = 2           # x -20..39 clipped -> chunks 0..4, y 250.. -> chunk 31
    assert (floor == want).all()


def test_raised_floor_keeps_only_raised_chunks():
    base = bytearray(1024)
    pre = bytearray(1024)
    base[10], pre[10] = 3, 3                      # unchanged: not the resort's
    base[11], pre[11] = 1, 4                      # raised to 4
    f = zd.raised_floor(bytes(pre), bytes(base))
    assert zd.grid_tail(f)[11] == 4 and zd.grid_tail(f)[10] == 0 and f.sum() == 4


# ---------------------------------------------------------------- classes

def rooms_of(*names):
    return [{"name": n, "z": 0, "rects": [(0, 0, 10, 10)], "objects": []} for n in names]


def test_building_classes_and_special_places():
    assert zd.building_class(rooms_of("livingroom", "kitchen", "bedroom")) == "house"
    assert zd.building_class(rooms_of("barn")) == "farm"
    assert zd.building_class(rooms_of("warehouse", "factory", "office")) == "works"
    assert zd.building_class(rooms_of("grocery", "office")) == "shop"
    assert zd.special_of(rooms_of("prisoncells", "hall")) == "prison"
    assert zd.special_of(rooms_of("armytent")) == "military"
    assert zd.special_of(rooms_of("hospitalroom", "office")) == "hospital"
    assert zd.special_of(rooms_of("classroom_physics", "hall")) == "school"
    assert zd.special_of(rooms_of("motelroom", "motelreception")) == "lodging"
    assert zd.special_of(rooms_of("foodcourt", "bathroom")) == "mall"
    assert zd.special_of(rooms_of(*[f"shop{i}store" for i in range(zd.MALL_STORES)])) == "mall"
    assert zd.special_of(rooms_of("clothesstore", "shoestore")) is None
    assert zd.special_of(rooms_of("livingroom")) is None
    assert set(zd.VANILLA) == set(zd.KINDS)


def test_classify_synthetic_cell(tmp_path):
    town_cell(tmp_path)
    h, g, _ = zd.read_cell(tmp_path, CK)
    k = zd.classify(h, g)
    assert k[4, 4] == K["residential"]                          # among the houses
    assert k[4, 24] in (K["strip"], K["downtown"])              # among the shops
    assert k[21, 6] == K["school"]                              # the school (y 160.., x 30..)
    assert k[25, 25] == K["forest"]                             # trees, x 200 y 200
    assert k[30, 25] == K["water"]                              # y 240, x 200
    assert k[25, 30] == K["road"]                               # x 240.., y 200
    assert g["road"][25, 31] == 64 and g["tree"][25, 25] > zd.FOREST_TREES


def test_classify_farm_and_country(tmp_path):
    squares, rooms, buildings = {}, [], []
    building(rooms, buildings, 120, 120, 14, 10, ["barn"])
    building(rooms, buildings, 60, 60, 12, 10, ["livingroom", "kitchen", "bedroom"])
    for r in rooms:
        for a, b, w, h in r["rects"]:
            for x in range(a, a + w):
                for y in range(b, b + h):
                    squares[(x, y)] = [GRASS, FLOOR]
    write_cell(tmp_path, CK, squares, rooms, buildings)
    h, g, _ = zd.read_cell(tmp_path, CK)
    k = zd.classify(h, g)
    assert k[15, 15] == K["farmstead"] and k[16, 17] == K["farmstead"]
    assert k[7, 7] == K["rural_house"]
    assert k[0, 0] == K["open"] and k[31, 31] == K["open"]


# ---------------------------------------------------------------- the levels

def test_field_is_uniform_smooth_and_deterministic():
    X, Y = np.meshgrid(np.arange(600), np.arange(600))
    u = zd.field(X, Y)
    hist = np.histogram(u, bins=10, range=(0, 1))[0] / u.size
    assert np.abs(hist - 0.1).max() < 0.02
    assert np.corrcoef(u[:, :-1].ravel(), u[:, 1:].ravel())[0, 1] > 0.9
    assert (zd.field(X[:50, :50], Y[:50, :50]) == u[:50, :50]).all()       # the same whatever the window


def expected_cdf(kind, region="rosewood"):
    """The country (far from the city and the towns) uses Rosewood's shares for town kinds."""
    return zd.REGION_CDF[zd.REGION_NAMES.index(region), K[kind]]


def test_levels_continue_across_cell_edges():
    kinds = np.full((32, 32), K["residential"], np.uint8)
    a = zd.levels_for(kinds, (10, 10))
    b = zd.levels_for(kinds, (11, 10))
    X, Y = np.meshgrid(np.arange(320, 384), np.arange(320, 352))
    u = zd.field(X, Y)
    want = (u[..., None] >= expected_cdf("residential")).sum(-1)
    assert (np.hstack([a, b]) == want).all()


@pytest.mark.parametrize("kind", ["residential", "downtown", "road", "open", "school", "military"])
def test_levels_have_vanilla_shares(kind):
    """Over a big area of one kind the shares at each level are vanilla's (in the country,
    town kinds take Rosewood's; the special places and the wild take all of Kentucky's)."""
    kinds = np.full((32, 32), K[kind], np.uint8)
    hist = np.zeros(zd.MAX_LEVEL + 1)
    for cx in range(40):
        for cy in range(40):
            hist += np.bincount(zd.levels_for(kinds, (cx, cy)).ravel(), minlength=zd.MAX_LEVEL + 1)
    share = hist / hist.sum()
    v = np.diff(np.concatenate([[0.0], expected_cdf(kind)]))
    if kind in ("open", "school", "military"):
        w = np.zeros(zd.MAX_LEVEL + 1)
        w[:len(zd.VANILLA[kind])] = zd.VANILLA[kind]
        assert np.allclose(v, w / w.sum())
    mean, vmean = (share * np.arange(11)).sum(), (v * np.arange(11)).sum()
    assert abs(mean - vmean) < 0.12 + 0.05 * vmean, (mean, vmean)
    assert np.abs(share - v).max() < 0.06


# ---------------------------------------------------------------- write, rerun, check, restore

def test_write_rerun_check_restore(tmp_path, capsys):
    lots = tmp_path / "lots"
    town_cell(lots, CK, tail=bytes([9]) * 1024)           # the compile's too-thick density
    town_cell(lots, (101, 100))
    before = sha(lots)
    pack0 = (lots / "world_100_100.lotpack").read_bytes()
    head0 = (lots / "100_100.lotheader").read_bytes()
    assert zd.main(run_args(tmp_path, lots, "--write")) == 0
    once = sha(lots)
    assert once != before
    assert (lots / "world_100_100.lotpack").read_bytes() == pack0          # packs never written
    head1 = (lots / "100_100.lotheader").read_bytes()
    assert head1[:-1024] == head0[:-1024] and head1[-1024:] != head0[-1024:]
    assert max(head1[-1024:]) <= zd.MAX_LEVEL
    written = json.loads((tmp_path / "state" / "written.json").read_text())
    assert written["100_100"] == zd.cell_sha(lots, CK)
    assert (tmp_path / "backup" / "100_100.lotheader").read_bytes() == head0
    assert zd.main(run_args(tmp_path, lots, "--write")) == 0
    assert sha(lots) == once                                                 # twice, the same bytes
    capsys.readouterr()
    assert zd.main(run_args(tmp_path, lots, "--check")) == 0
    assert json.loads(capsys.readouterr().out)["problems"] == []
    assert zd.main(run_args(tmp_path, lots, "--restore")) == 0
    assert sha(lots) == before                                               # back to the compile's bytes
    assert not (tmp_path / "state" / "written.json").exists()
    assert not list((tmp_path / "backup").glob("*.lotheader"))
    assert zd.main(run_args(tmp_path, lots, "--write")) == 0
    assert sha(lots) == once


def test_changed_cell_stops_a_rerun(tmp_path):
    lots = tmp_path / "lots"
    town_cell(lots)
    assert zd.main(run_args(tmp_path, lots, "--write")) == 0
    hp = lots / "100_100.lotheader"
    h = p.read_header(hp)
    h["rooms"].append({"name": "bedroom", "z": 0, "rects": [(250, 250, 2, 2)], "objects": []})
    p.save_bytes(hp, p.write_header(h))                                      # another tool's edit
    with pytest.raises(SystemExit, match="REFUSED"):
        zd.main(run_args(tmp_path, lots, "--write"))
    with pytest.raises(SystemExit, match="REFUSED"):
        zd.main(run_args(tmp_path, lots, "--restore"))
    assert zd.main(run_args(tmp_path, lots, "--write", "--force")) == 0
    assert p.read_header(hp)["rooms"][-1]["rects"] == [(250, 250, 2, 2)]    # the other tool's edit kept


def test_resort_rects_are_a_floor(tmp_path):
    lots = tmp_path / "lots"
    town_cell(lots)
    rect = [CK[0] * 256 + 180, CK[1] * 256 + 180, 40, 30, 4]                # in the forest
    (tmp_path / "density.json").write_text(json.dumps(
        {"rects": [{"site": "t", "rect": rect[:4], "level": rect[4]}]}))
    args = run_args(tmp_path, lots, "--write")
    args[args.index("--resort-density") + 1] = str(tmp_path / "density.json")
    assert zd.main(args) == 0
    g = zd.tail_grid((lots / "100_100.lotheader").read_bytes()[-1024:])
    assert (g[22:26, 22:28] >= 4).all()
    assert g[22:26, 22:28].max() <= zd.MAX_LEVEL


def test_lake_resort_records_its_rects():
    assert alr.density_path(Path("x/output/restamp/lake_resort_written.json")) == \
        Path("x/output/restamp/lake_resort_density.json")


def test_game_folder_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("SPRINGFIELD_REBUILD", "1")   # strict mode, with or without metro_region.json
    with pytest.raises(SystemExit, match="REFUSED"):
        zd.run(Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid\media\maps\Muldraugh, KY"),
               tmp_path / "state", tmp_path / "backup", 1, True, False)


def _mean(kind, x, y, cells=3):
    """Mean level of one kind over cells x cells lot cells centred on live tile (x, y)."""
    kinds = np.full((zd.CHUNKS, zd.CHUNKS), zd.KINDS.index(kind), dtype=np.uint8)
    c0x, c0y = x // zd.CELL - cells // 2, y // zd.CELL - cells // 2
    return float(np.mean([zd.levels_for(kinds, (c0x + i, c0y + j)) for i in range(cells) for j in range(cells)]))


def _vmean(region, kind):
    v = np.diff(np.concatenate([[0.0], zd.REGION_CDF[zd.REGION_NAMES.index(region), K[kind]]]))
    return float((v * np.arange(zd.MAX_LEVEL + 1)).sum())


def test_springfield_is_on_par_with_vanilla_towns():
    """Downtown is vanilla Louisville's busy core, the city's middle West Point, the
    bigger satellite towns Muldraugh and the smallest Rosewood: busiest in the middle,
    quieter as the towns get smaller (Joe, 2026-12-05: counts were far too high)."""
    cx, cy = zd.CITY_CENTER
    core = _mean("residential", cx, cy)
    mid = _mean("residential", cx + int(0.62 * zd.CITY_RADII[0]), cy)
    towns = {t.key: t for t in zd.lots_target.towns()}
    def centre(t):
        x0, y0, x1, y1 = t.box
        return (x0 + x1) // 2, (y0 + y1) // 2
    nixa = _mean("residential", *centre(towns["nixa"]))
    willard = _mean("residential", *centre(towns["willard"]))
    assert abs(core - _vmean("louisville_core", "residential")) < 0.25, core
    assert abs(mid - _vmean("west_point", "residential")) < 0.25, mid
    assert abs(nixa - _vmean("muldraugh", "residential")) < 0.25, nixa
    assert abs(willard - _vmean("rosewood", "residential")) < 0.25, willard
    assert core > mid and nixa > willard
    # Downtown is the busiest place, at vanilla Louisville downtown's level, not above it.
    down = _mean("downtown", cx, cy)
    assert abs(down - 2.533) < 0.3 and down > core, down
    # Nothing near the old boost (downtown 8..10, every city street 4..8).
    for kind in ("downtown", "strip", "residential", "road", "industrial"):
        assert _mean(kind, cx, cy) < 3.0, kind


def test_wild_and_special_places_keep_kentuckys_shares():
    cx, cy = zd.CITY_CENTER
    for kind in ("water", "forest", "open", "mall", "hospital", "prison"):
        kinds = np.full((zd.CHUNKS, zd.CHUNKS), K[kind], np.uint8)
        a = zd.levels_for(kinds, (cx // zd.CELL, cy // zd.CELL))
        X, Y = np.meshgrid((cx // zd.CELL) * 32 + np.arange(32), (cy // zd.CELL) * 32 + np.arange(32))
        u = zd.field(X, Y, zd.WILD_OCTAVES, zd.SALT ^ 0x3C3C_0F0F_7777_1111) if kind in zd.WILD_KINDS else zd.field(X, Y)
        assert (a == (u[..., None] >= zd.CDF[K[kind]]).sum(-1)).all(), kind


def test_region_weights_sum_to_one():
    xs, ys = np.meshgrid(np.linspace(30000, 78000, 60), np.linspace(33000, 72000, 60))
    w = zd.region_weights(xs, ys)
    assert np.allclose(w.sum(0), 1) and (w >= -1e-12).all()


def test_lake_sites_keep_their_bytes(tmp_path):
    lots = tmp_path / "lots"
    site = zd.site_boxes()[0]
    ck = (site[0] // zd.CELL, site[1] // zd.CELL)
    town_cell(lots, ck, tail=bytes([4]) * 1024)
    assert zd.main(run_args(tmp_path, lots, "--write")) == 0
    g = zd.tail_grid((lots / f"{ck[0]}_{ck[1]}.lotheader").read_bytes()[-1024:])
    bx, by = ck[0] * zd.CELL, ck[1] * zd.CELL
    cx0, cy0 = max(0, (site[0] - bx) // zd.CHUNK), max(0, (site[1] - by) // zd.CHUNK)
    assert (g[cy0:, cx0:] >= 4).all()


# ---------------------------------------------------------------- the city test window (read only)

@pytest.mark.skipif(not CITY.exists(), reason="no city test window")
def test_city_window_plan_is_vanilla_busy(tmp_path):
    cells = [c for c in zd.list_cells(CITY) if 180 <= c[0] <= 185 and 193 <= c[1] <= 198]
    rep = zd.run(CITY, tmp_path / "state", tmp_path / "backup", 1, False, False, tmp_path / "none.json",
                 tmp_path / "none.json", tmp_path / "none", cells)
    assert not (tmp_path / "backup").exists()
    town = [k for k in ("downtown", "strip", "industrial", "residential") if k in rep["kinds"]]
    n = sum(rep["kinds"][k]["chunks"] for k in town)
    after = sum(rep["kinds"][k]["chunks"] * rep["kinds"][k]["mean_after"] for k in town) / n
    want = sum(rep["kinds"][k]["chunks"] * rep["kinds"][k]["mean_vanilla"] for k in town) / n
    assert after < 2.6, (after, want)             # at most vanilla Louisville's busiest
    assert rep["kinds"]["open"]["mean_after"] <= 1
