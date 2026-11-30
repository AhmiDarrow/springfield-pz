"""Tests for tools/add_lake_resort.py.

    py -3 -m pytest -q tests/test_add_lake_resort.py
    py -3 -I tests/test_add_lake_resort.py --make-test-lots   build output/metro/resorttest/lots
                                                         (and the same cells again in lots_pristine)

Unit tests run on small synthetic lots in tmp_path with a tiny site and a
two-entry library, so they need neither the game nor the KnoxMap output.
The site tests (test_site_*) read every tools/lake_*.json (Fellows Lake,
McDaniel Lake) with the real vanilla library and skip when
output/vanilla_library is missing.

--make-test-lots synthesizes the sites' real cells (Fellows: world 232..235 x
137..139; McDaniel: 196..198 x 145..146) from the SpringfieldMetro ground and
vegetation bitmaps (read only): water, streets, dirt trails, grass and trees,
one tile per square as the compile would roughly lay them, plus two generated
sheds per site (one under the site, one outside it) and an objects.lua. They
stand in for the real compiled lots until those exist. Each site's cells come
from their own random stream, so the Fellows cells are the same bytes as
before McDaniel was added.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import add_lake_resort as ar  # noqa: E402
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF
TESTLOTS = ROOT / "output" / "metro" / "resorttest"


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
        sq[(X - bx, Y - by, z)] = [room] + [idx(t) for t in tiles]
    h = {"version": 1, "names": names, "field_a": 8, "field_b": 8, "lo": 0, "hi": hi,
         "rooms": list(rooms), "buildings": list(buildings), "chunks": bytearray(1024)}
    folder.mkdir(parents=True, exist_ok=True)
    p.save_bytes(folder / f"{ck[0]}_{ck[1]}.lotheader", p.write_header(h))
    p.write_pack(folder / f"world_{ck[0]}_{ck[1]}.lotpack", 1, 0, hi, sq)


def shed(X0, Y0, w=6, h=5, name="bedroom"):
    """A generated building: one room, walls on its W and N edges and its E and S
    neighbours, a roof on z1. Returns (room in cell coords, extra squares)."""
    room = {"name": name, "z": 0, "rects": [(X0 % 256, Y0 % 256, w, h)], "objects": []}
    extra = {}
    for i in range(w):
        for j in range(h):
            t = ["floors_interior_tilesandwood_01_13"]
            if i == 0:
                t.append("walls_exterior_house_01_0")
            if j == 0:
                t.append("walls_exterior_house_01_1")
            extra[(X0 + i, Y0 + j, 0)] = (0, ["blends_natural_01_16"] + t)
            extra[(X0 + i, Y0 + j, 1)] = (NONE, ["roofs_01_0"])
    for j in range(h):
        extra[(X0 + w, Y0 + j, 0)] = (NONE, ["blends_natural_01_16", "walls_exterior_house_01_0"])
    for i in range(w):
        extra[(X0 + i, Y0 + h, 0)] = (NONE, ["blends_natural_01_16", "walls_exterior_house_01_1"])
    return room, extra


class Grid:
    """Terrain for unit tests: water where y >= shore."""

    def __init__(self, shore):
        self.shore = shore

    def water(self, X, Y):
        return Y >= self.shore

    def street(self, X, Y):
        return False

    def tree(self, X, Y):
        return False


def mini_library(folder: Path) -> ar.Library:
    """Two entries: a 4x3 one-room cabin with a 2-square yard, and a 'boathouse'
    standing in water with land on its north row (the bank)."""
    (folder / "entries").mkdir(parents=True, exist_ok=True)
    cabin_sq = []
    for x in range(8):
        for y in range(7):
            t = ["blends_natural_01_21"]
            lr = -1
            if 2 <= x < 6 and 2 <= y < 5:
                t = ["floors_interior_tilesandwood_01_13"] + (["walls_exterior_wooden_01_0"] if x == 2 else [])
                lr = 0
            cabin_sq.append([x, y, 0, lr, t])
            if lr == 0:
                cabin_sq.append([x, y, 1, -1, ["roofs_01_0"]])
    cabin = {"rooms": [{"name": "bedroom", "z": 0, "rects": [[2, 2, 4, 3]], "objects": []}], "squares": cabin_sq}
    boat_sq = []
    for x in range(6):
        for y in range(8):
            t = ["blends_natural_02_0"] if y >= 1 else ["blends_natural_01_16"]
            lr = -1
            if 1 <= x < 5 and 2 <= y < 5:
                t = ["blends_natural_02_0", "walls_exterior_wooden_01_0"]
                lr = 0
            boat_sq.append([x, y, 0, lr, t])
    boat = {"rooms": [{"name": "boathouse", "z": 0, "rects": [[1, 2, 4, 3]], "objects": []}], "squares": boat_sq}
    index = [
        {"id": "c1", "kind": "house", "front": "S", "lot": [8, 7], "building": [2, 2, 4, 3], "footprint": 12,
         "storeys": 1, "rooms": {"bedroom": 1}},
        {"id": "b1", "kind": "boathouse", "front": "S", "lot": [6, 8], "building": [1, 2, 4, 3], "footprint": 12,
         "storeys": 1, "rooms": {"boathouse": 1}},
    ]
    for eid, body in (("c1", cabin), ("b1", boat)):
        (folder / "entries" / f"{eid}.json.gz").write_bytes(gzip.compress(json.dumps(body).encode()))
    (folder / "index.json").write_text(json.dumps(index))
    return ar.Library(folder)


def mini_site(anchor=(260, 40)) -> dict:
    return {
        "name": "test resort", "anchor": list(anchor), "seed": 7, "bounds": [-4, -4, 60, 50],
        "tiles": {"asphalt": ["blends_street_01_48"], "dirt": ["blends_natural_01_64"], "path": ["blends_natural_01_64"],
                  "sand": ["blends_natural_01_0"], "plank": "floors_interior_tilesandwood_01_41",
                  "plank_wear": "overlay_grime_floor_01_28"},
        "buildings": [{"name": "lodge", "role": "lodge", "entry": "c1", "at": [0, 0]},
                      {"name": "boathouse", "role": "marina", "entry": "b1", "at": [30, 26],
                       "snap": {"dir": "S", "range": 6}}],
        "rows": [{"name": "row", "role": "cabin", "front": "S", "line": 20, "x0": 0, "pitch": 10,
                  "entries": ["c1", "c1"]}],
        "surfaces": [{"name": "drive", "tile": "asphalt", "rect": [0, 8, 20, 2]},
                     {"name": "park", "tile": "asphalt", "rect": [10, 0, 10, 6], "stalls": "N", "vehicles": ""}],
        "piers": [{"name": "pier", "root": [45, 20], "dir": "S", "out": 6, "width": 2, "fingers": 2, "pitch": 3}],
        "beach": {"rect": [0, 22, 25, 10], "depth": 3},
        "zones": [{"type": "ZombiesType", "name": "Swimmer", "of": "beach"},
                  {"type": "ZombiesType", "name": "HotelRich", "of": "lodge"}],
        "density": [{"of": "lodge", "level": 3}],
    }


SHORE = 70   # world y of the water in the mini lots


def mini_lots(folder: Path, generated: bool = True) -> None:
    def ground(X, Y):
        return ["blends_natural_02_0"] if Y >= SHORE else ["blends_natural_01_16"]
    room, extra = shed(262, 41) if generated else (None, {})
    for ck in ((0, 0), (1, 0)):
        rooms = [room] if (generated and ck == (1, 0)) else []
        blds = [[0]] if rooms else []
        write_cell(folder, ck, ground, rooms, blds, {k: v for k, v in extra.items() if k[0] // 256 == ck[0]},
                   hi=1 if rooms else 0)
    (folder / "objects.lua").write_text('objects = {\n  { name = "", type = "Nav", x = 1, y = 1, z = 0, width = 2, height = 2 },\n}\n')


def snapshot(folder: Path) -> dict:
    return {f.name: f.read_bytes() for f in sorted(folder.iterdir()) if f.is_file()}


# ---------------------------------------------------------------- unit tests

def test_rect_and_loop_squares():
    assert len(ar.rect_squares((0, 0, 3, 2))) == 6
    ring = ar.loop_squares((0, 0, 10, 8), 2)
    assert len(ring) == 10 * 8 - 6 * 4
    assert (1, 1) in ring and (4, 4) not in ring


def test_stall_rows_strips():
    rows = ar.stall_rows({"rect": (0, 0, 20, 38), "stalls": "N"})
    assert rows[0] == (0, 0, 20, 5) and rows[1] == (0, 5, 20, 5) and rows[2] == (0, 16, 20, 5)
    assert all(r[3] == 5 for r in rows)
    assert ar.stall_rows({"rect": (1, 2, 4, 10), "stalls": None}) == [(1, 2, 4, 10)]


def test_terrain_rules_helpers():
    assert ar.is_water(["blends_natural_02_0", "x"]) and not ar.is_water(["blends_natural_01_16"])
    assert ar.only_water(["blends_natural_02_0", "blends_natural_02_9"])
    assert not ar.only_water(["blends_natural_02_0", "walls_exterior_wooden_01_0"])
    assert ar.is_street(["blends_street_01_48"])
    assert ar.only_natural(["blends_natural_01_16", "vegetation_trees_01_8"])


def test_beach_depth():
    sand = ar.beach_squares((0, 60, 5, 20), 3, Grid(70))
    assert {y for _, y in sand} == {67, 68, 69}


def test_pier_starts_at_shore_and_runs_out():
    P = ar.Plan(mini_site())
    pr = ar.lay_pier(P, {"name": "p", "root": [0, 0], "dir": "S", "out": 5, "width": 2, "fingers": 2, "pitch": 2},
                     Grid(50))
    ys = {y for _, y in pr["squares"]}
    assert min(ys) == 50 and max(ys) == 54
    assert {y for _, y in pr["landing"]} == {48, 49}
    assert any(x < 260 or x > 261 for x, _ in pr["squares"])        # fingers


def test_snap_finds_the_shore(tmp_path):
    lib = mini_library(tmp_path / "lib")
    P = ar.make_plan(mini_site(), lib, Grid(SHORE))
    boat = next(s for s in P.stamps if s.name == "boathouse")
    # its one land row (lot row 0) lands on the last land row, the rest in the lake
    good, bad = ar.fit_score(boat, Grid(SHORE))
    assert bad == 0
    assert boat.oy == SHORE - 1, (boat.oy, boat.snapped)


def test_plan_flags_building_on_water(tmp_path):
    lib = mini_library(tmp_path / "lib")
    site = mini_site()
    site["buildings"][0]["at"] = [0, 30]          # lodge at y 70: in the lake
    P = ar.make_plan(site, lib, Grid(SHORE))
    assert any("on the water" in e for e in P.errors), P.errors


def test_plan_flags_overlap(tmp_path):
    lib = mini_library(tmp_path / "lib")
    site = mini_site()
    site["buildings"].append({"name": "twin", "role": "cabin", "entry": "c1", "at": [2, 1]})
    P = ar.make_plan(site, lib, Grid(SHORE))
    assert any("overlaps" in e for e in P.errors), P.errors


def test_write_is_idempotent_and_backed_up(tmp_path):
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots, generated=False)      # the build keeps the site clear
    before = snapshot(lots)
    backup, written = tmp_path / "backup", tmp_path / "written.json"
    res = ar.write(mini_site(), lib, lots, backup, written)
    assert not res["problems"], res["problems"]
    assert res["cells"] == ["1_0"]
    after1 = snapshot(lots)
    assert after1 != before
    # backups hold the cells as they were
    assert (backup / "1_0.lotheader").read_bytes() == before["1_0.lotheader"]
    assert (backup / "world_1_0.lotpack").read_bytes() == before["world_1_0.lotpack"]
    res2 = ar.write(mini_site(), lib, lots, backup, written)
    assert snapshot(lots) == after1, "second run changed the lots"
    assert res2["cells"] == res["cells"]
    obj = (lots / "objects.lua").read_text()
    assert obj.count("springfield-lake-resort") == 2 and obj.count('"Swimmer"') == 1
    assert '"Nav"' in obj


def test_write_contents(tmp_path):
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots, generated=False)      # the build keeps the site clear
    ar.write(mini_site(), lib, lots, tmp_path / "b", tmp_path / "w.json")
    R = ar.LotRegion(lots, [(0, 0), (1, 0)])
    h = R.cells[(1, 0)]["h"]
    names = [r["name"] for r in h["rooms"]]
    # the lodge, two row cabins and the boathouse are in
    assert names.count("bedroom") == 3 and names.count("boathouse") == 1, names
    # the lodge's room squares point at a bedroom
    rid = R.room(263, 43)
    assert rid is not None and h["rooms"][rid]["name"] == "bedroom"
    # drive is asphalt, beach is sand at the water, pier planks over the water
    assert R.tiles(265, 49) == ["blends_street_01_48"]
    assert R.tiles(262, 69)[0] == "blends_natural_01_0"
    assert R.tiles(262, 63)[0] == "blends_natural_01_16"
    planks = [(X, Y) for X in range(300, 310) for Y in range(SHORE, SHORE + 8)
              if R.tiles(X, Y) and R.tiles(X, Y)[0] == "floors_interior_tilesandwood_01_41"]
    assert planks and min(y for _, y in planks) == SHORE
    # boathouse keeps the lake under it
    boat = [r for r in h["rooms"] if r["name"] == "boathouse"][0]
    bx, by = boat["rects"][0][0] + 256, boat["rects"][0][1]
    assert R.tiles(bx + 1, by + 1)[0].startswith("blends_natural_02")
    # density over the lodge is recorded for zombie_density, not written in the header
    assert not any(h["chunks"])
    rects = json.loads((tmp_path / "lake_resort_density.json").read_text())["rects"]
    assert [r["level"] for r in rects] == [3]
    assert not ar.verify_resort(lots, ar.make_plan(mini_site(), lib, ar.LotTerrain(R)), [(1, 0)])


def test_building_on_the_site_is_refused_not_taken_down(tmp_path):
    """The build keeps the site clear (feature_sites.py): a generated building found on
    it stops the write, and nothing is written or taken down."""
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots)                                  # a generated shed under the lodge lot
    before = snapshot(lots)
    with pytest.raises(SystemExit, match="did not keep it clear"):
        ar.write(mini_site(), lib, lots, tmp_path / "b", tmp_path / "w.json")
    assert snapshot(lots) == before


def test_changed_cell_stops_rerun(tmp_path):
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots, generated=False)      # the build keeps the site clear
    ar.write(mini_site(), lib, lots, tmp_path / "b", tmp_path / "w.json")
    pack = lots / "world_1_0.lotpack"
    pack.write_bytes(pack.read_bytes() + b"\0")
    with pytest.raises(SystemExit, match="changed since"):
        ar.write(mini_site(), lib, lots, tmp_path / "b", tmp_path / "w.json")
    ar.write(mini_site(), lib, lots, tmp_path / "b", tmp_path / "w.json", force=True)


def test_moved_site_restores_old_cells(tmp_path):
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots, generated=False)
    before = snapshot(lots)
    ar.write(mini_site((260, 40)), lib, lots, tmp_path / "b", tmp_path / "w.json")
    ar.write(mini_site((20, 40)), lib, lots, tmp_path / "b", tmp_path / "w.json")
    now = snapshot(lots)
    assert now["1_0.lotheader"] == before["1_0.lotheader"] and now["world_1_0.lotpack"] == before["world_1_0.lotpack"]
    assert now["world_0_0.lotpack"] != before["world_0_0.lotpack"]
    assert json.loads((tmp_path / "w.json").read_text()).keys() == {"0_0"}


def test_refuses_game_and_main_checkout(tmp_path):
    lib = mini_library(tmp_path / "lib")
    old = Path(__file__).resolve().parents[1] / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMO" / "lots"
    for bad in (Path.home() / "Zomboid" / "mods" / "x",
                old):   # read only from any checkout
        with pytest.raises(SystemExit):
            ar.write(mini_site(), lib, bad, tmp_path / "b", tmp_path / "w.json")


def test_unset_lots_refused(monkeypatch):
    monkeypatch.delenv("SPRINGFIELD_LOTS", raising=False)
    with pytest.raises(SystemExit):
        ar.main(["--write"])


# ---------------------------------------------------------------- several sites, props, ramps

def other_site(anchor=(20, 40)) -> dict:
    """A second small site (a fish camp) in cell 0_0: a cabin, a ramp, a dock and props."""
    return {
        "name": "test camp", "anchor": list(anchor), "seed": 3, "bounds": [-4, -4, 60, 50],
        "tiles": {"gravel": ["blends_street_01_80"], "concrete": ["blends_street_01_96"],
                  "sand": ["blends_natural_01_0"], "plank": "floors_interior_tilesandwood_01_41"},
        "buildings": [{"name": "bait shop", "role": "bait", "entry": "c1", "at": [0, 0]}],
        "surfaces": [{"name": "camp road", "tile": "gravel", "rect": [10, 0, 4, 22]},
                     {"name": "ramp", "tile": "concrete", "rect": [10, 22, 4, 10], "ramp": True},
                     {"name": "trailers", "tile": "gravel", "rect": [16, 0, 15, 12], "stalls": "W", "aisle": 0,
                      "vehicles": "farm"}],
        "piers": [{"name": "dock", "root": [20, 20], "dir": "S", "out": 5, "width": 2}],
        "kits": {"table": [[0, 0, ["camping_01_9"]], [0, 1, ["camping_01_8"]],
                           [1, 0, ["camping_01_11"]], [1, 1, ["camping_01_10"]]]},
        "props": [{"name": "table", "kit": "table", "at": [2, 12]},
                  {"name": "dock table", "kit": "table", "at": [20, 31]}],
        "zones": [{"type": "ZoneStory", "name": "Lake", "rect": [0, 20, 30, 10]}],
    }


def test_stall_rows_side_by_side():
    rows = ar.stall_rows({"rect": (0, 0, 15, 12), "stalls": "W", "aisle": 0})
    assert rows == [(0, 0, 5, 12), (5, 0, 5, 12), (10, 0, 5, 12)]


def test_props_ramp_and_dock(tmp_path):
    lib = mini_library(tmp_path / "lib")
    P = ar.make_plan(other_site(), lib, Grid(SHORE))
    assert not P.errors, P.errors
    # the dock table stands on the planks over the water: allowed
    assert any(Y >= SHORE for X, Y, _ in P.props[1]["squares"])
    assert ("ParkingStall", "farm", 36, 40, 5, 12) in P.zones
    assert {(X, Y) for X, Y, _ in P.props[0]["squares"]} <= P.claimed()


def test_plan_flags_props_and_dry_ramp(tmp_path):
    lib = mini_library(tmp_path / "lib")
    site = other_site()
    site["props"].append({"name": "wet table", "kit": "table", "at": [40, 35]})
    site["props"].append({"name": "indoor table", "kit": "table", "at": [3, 3]})
    site["props"].append({"name": "twin", "kit": "table", "at": [3, 13]})
    site["props"].append({"name": "lost", "kit": "no such kit", "at": [5, 5]})
    site["surfaces"][1]["rect"] = [10, 5, 4, 4]          # a ramp up on the bank
    P = ar.make_plan(site, lib, Grid(SHORE))
    text = "\n".join(P.errors)
    for want in ("wet table: on the water", "indoor table: on a building", "twin overlaps table",
                 "no kit 'no such kit'", "ramp: a ramp that does not reach the water"):
        assert want in text, (want, P.errors)


def test_two_sites_write_each_as_alone(tmp_path):
    """Each site's cells come out the same whether it runs alone or with the other."""
    lib = mini_library(tmp_path / "lib")
    alone, both = tmp_path / "alone", tmp_path / "both"
    for lots in (alone, both):
        mini_lots(lots, generated=False)
    ar.write(mini_site(), lib, alone, tmp_path / "ba", tmp_path / "wa.json")
    res = ar.write([mini_site(), other_site()], lib, both, tmp_path / "bb", tmp_path / "wb.json")
    assert not res["problems"], res["problems"]
    assert res["cells"] == ["0_0", "1_0"]
    a, b = snapshot(alone), snapshot(both)
    assert a["1_0.lotheader"] == b["1_0.lotheader"] and a["world_1_0.lotpack"] == b["world_1_0.lotpack"]
    assert a["world_0_0.lotpack"] != b["world_0_0.lotpack"]
    obj = b["objects.lua"].decode()
    assert obj.count("springfield-lake-resort") == 2 and '"Lake"' in obj and '"Swimmer"' in obj
    assert obj.index('"Swimmer"') < obj.index('"Lake"'), "zones in site order"
    # idempotent with two sites
    ar.write([mini_site(), other_site()], lib, both, tmp_path / "bb", tmp_path / "wb.json")
    assert snapshot(both) == b
    # the camp's room and props are in cell 0_0
    R = ar.LotRegion(both, [(0, 0)])
    assert [r["name"] for r in R.cells[(0, 0)]["h"]["rooms"]] == ["bedroom"]
    assert R.tiles(22, 52) == ["blends_natural_01_16", "camping_01_9"]
    assert R.tiles(30, 62)[0] == "blends_street_01_96"                      # the ramp
    assert not ar.verify_resort(both, res["plans"], [(0, 0), (1, 0)])
    # dropping a site from the set takes it back out
    ar.write([mini_site()], lib, both, tmp_path / "bb", tmp_path / "wb.json")
    assert snapshot(both)["world_0_0.lotpack"] == snapshot(alone)["world_0_0.lotpack"]
    assert snapshot(both)["world_1_0.lotpack"] == a["world_1_0.lotpack"]


def test_overlapping_sites_refused(tmp_path):
    lib = mini_library(tmp_path / "lib")
    lots = tmp_path / "lots"
    mini_lots(lots)
    before = snapshot(lots)
    with pytest.raises(SystemExit, match="both claim"):
        ar.write([mini_site(), other_site((262, 40))], lib, lots, tmp_path / "b", tmp_path / "w.json")
    assert snapshot(lots) == before


def test_default_sites_are_every_lake_json():
    paths = ar.site_paths()
    assert ar.SITE in paths and ar.TOOLS / "lake_mcdaniel.json" in paths
    assert all(p_.name.startswith("lake_") for p_ in paths)
    assert ar.site_paths([ar.SITE]) == [ar.SITE]
    names = [s["name"] for s in ar.load_sites(paths)]
    assert len(set(names)) == len(names)
    with pytest.raises(SystemExit, match="share a name"):
        ar.load_sites([ar.SITE, ar.SITE])


def test_picture_per_site():
    assert ar.picture_for(ar.load_site()) == ar.PICTURE
    assert ar.picture_for(ar.load_site(ar.TOOLS / "lake_mcdaniel.json")).name == "fishcamp_plan.png"
    with pytest.raises(SystemExit, match="one --site"):
        ar.main(["--plan", "--picture", "x.png"])


# ---------------------------------------------------------------- the real site

LIBRARY = ROOT / "output" / "vanilla_library"
needs_library = pytest.mark.skipif(not (LIBRARY / "index.json").exists(), reason="no vanilla library")


@needs_library
@pytest.mark.parametrize("path", ar.site_paths(), ids=lambda p_: p_.stem)
def test_site_entries_exist_and_face_their_rows(path):
    site = ar.load_site(path)
    lib = ar.Library(LIBRARY)
    for b in site["buildings"]:
        lib.entry(b["entry"])
    for row in site.get("rows", []):
        for eid in row["entries"]:
            assert lib.entry(eid)["front"] == row["front"], (row["name"], eid)


@needs_library
def test_site_plan_on_its_lots_or_bitmaps():
    site = ar.load_site()
    lib = ar.Library(LIBRARY)
    P = ar.Plan(site)
    lots = TESTLOTS / "lots_pristine"      # the test lots before any write
    if all((lots / f"{a}_{b}.lotheader").exists() for a, b in P.cells()):
        terrain = ar.LotTerrain(ar.LotRegion(lots, P.cells()))
    else:
        try:
            terrain = ar.BitmapTerrain(P.bounds())
        except OSError:
            pytest.skip("no SpringfieldMetro bitmaps")
    Q = ar.make_plan(site, lib, terrain)
    assert not Q.errors, Q.errors
    roles = {s.role for s in Q.stamps}
    assert {"lodge", "restaurant", "bar", "cabin", "camp", "marina", "beach"} <= roles
    assert len([s for s in Q.stamps if s.role == "cabin"]) >= 12
    assert Q.beach and Q.pads and all(pr["squares"] for pr in Q.piers)
    x0 = min(s.ox for s in Q.stamps)
    x1 = max(s.ox + s.entry["lot"][0] for s in Q.stamps)
    assert x1 - x0 >= 500, "a destination: several hundred metres of shore"


MCDANIEL = ar.TOOLS / "lake_mcdaniel.json"


def site_terrain(P: ar.Plan):
    lots = TESTLOTS / "lots_pristine"      # the test lots before any write
    if all((lots / f"{a}_{b}.lotheader").exists() for a, b in P.cells()):
        return ar.LotTerrain(ar.LotRegion(lots, P.cells()))
    try:
        return ar.BitmapTerrain(P.bounds())
    except OSError:
        pytest.skip("no SpringfieldMetro bitmaps")


@needs_library
def test_site_mcdaniel_fish_camp():
    site = ar.load_site(MCDANIEL)
    lib = ar.Library(LIBRARY)
    P = ar.Plan(site)
    terrain = site_terrain(P)
    camps = json.loads(ar.CAMPS.read_text()) if ar.CAMPS.exists() else None
    Q = ar.make_plan(site, lib, terrain, camps)
    assert not Q.errors, Q.errors
    kinds = {s.name: s.entry["kind"] for s in Q.stamps}
    assert kinds["bait shop"] == "fishing"
    assert "generalstore" in lib.entry("14_22_2")["rooms"]
    assert 3 <= len([s for s in Q.stamps if s.role == "cabin"]) <= 6, "a handful of cabins"
    # its own road: from the county road (a street square just east of its end) to the ramp at the water
    road = next(s for s in Q.surfaces if s["name"] == "fish camp road")
    x, y, w, h = road["rect"]
    assert any(terrain.street(X, Y) for X in range(x + w - 6, x + w + 2) for Y in range(y, y + h))
    ramp = next(s for s in Q.surfaces if s.get("ramp"))
    assert ramp["squares"] & road["squares"] or any(
        (X + a, Y + b) in road["squares"] for X, Y in ramp["squares"] for a, b in ar.SIDES.values())
    assert len(Q.piers) >= 2 and all(pr["squares"] for pr in Q.piers)
    assert any(s.get("vehicles") == "farm" for s in Q.surfaces), "trailer spaces"
    assert any(s.get("vehicles") == "" for s in Q.surfaces), "car stalls"
    kits = {pr["kit"] for pr in Q.props}
    assert {"picnic table S", "fish-cleaning bench"} <= kits
    zones = {(k, n) for k, n, *_ in Q.zones}
    assert {("ZoneStory", "Lake"), ("ZoneStory", "Forest"), ("ZombiesType", "TrailerPark"),
            ("ZombiesType", "Survivalist")} <= zones
    if camps is not None:
        assert len(Q.camps) >= 4, "tent sites"


@needs_library
def test_sites_do_not_overlap():
    lib = ar.Library(LIBRARY)
    plans = []
    for path in ar.site_paths():
        site = ar.load_site(path)
        plans.append(ar.make_plan(site, lib, site_terrain(ar.Plan(site))))
    assert not ar.cross_site_errors(plans)


# ---------------------------------------------------------------- test lots from the bitmaps

FELLOWS_SHEDS = {(59640, 35160): "lodge lot", (60330, 35300): "outside the resort"}
MCDANIEL_SHEDS = {(50494, 37478): "bait shop lot", (50760, 37560): "outside the camp"}


def make_test_lots(out: Path = TESTLOTS / "lots", site_path: Path = ar.SITE, sheds: dict | None = None) -> list:
    import random

    site = ar.load_site(site_path)
    P = ar.Plan(site)
    cells = P.cells()
    x0, y0 = min(c[0] for c in cells) * 256, min(c[1] for c in cells) * 256
    x1, y1 = (max(c[0] for c in cells) + 1) * 256, (max(c[1] for c in cells) + 1) * 256
    T = ar.BitmapTerrain((x0, y0, x1 - x0, y1 - y0))
    g = T.ground
    rng = random.Random(5)
    grass = [f"blends_natural_01_{i}" for i in (16, 21, 22, 23)]
    dirt = [f"blends_natural_01_{i}" for i in (64, 69, 70, 71)]
    trees = [f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11)]

    def ground(X, Y):
        i, j = Y - y0, X - x0
        c = tuple(int(v) for v in g[i, j])
        if T.water(X, Y):
            return [f"blends_natural_02_{rng.choice((0, 5, 6, 7))}"]
        if c == (120, 70, 20):
            return [rng.choice(dirt)]
        if T.street(X, Y):
            return ["blends_street_01_48"]
        t = [rng.choice(grass)]
        if T.tree(X, Y) and rng.random() < 0.35:
            t.append(rng.choice(trees))
        return t

    sheds = FELLOWS_SHEDS if sheds is None else sheds
    for ck in cells:
        rooms, blds, extra, hi = [], [], {}, 0
        for (X, Y), _ in sheds.items():
            if (X // 256, Y // 256) == ck:
                room, ex = shed(X, Y)
                rooms.append(room)
                blds.append([len(rooms) - 1])
                for (a, b, z), (r, t) in ex.items():
                    extra[(a, b, z)] = (len(rooms) - 1 if r == 0 else r, t)
                hi = 1
        # the generated squares go over the bitmap ground: merge on z0
        for k, (r, t) in list(extra.items()):
            if k[2] == 0:
                extra[k] = (r, ground(k[0], k[1])[:1] + t[1:])
        write_cell(out, ck, ground, rooms, blds, extra, hi)
    (out / "objects.lua").write_text('objects = {\n  { name = "", type = "TownZone", x = 59000, y = 35000, z = 0, width = 10, height = 10 },\n}\n')
    return cells


if __name__ == "__main__":
    if "--make-test-lots" in sys.argv:
        made = []
        for folder in (TESTLOTS / "lots", TESTLOTS / "lots_pristine"):
            made = make_test_lots(folder)
            made += make_test_lots(folder, MCDANIEL, MCDANIEL_SHEDS)
        print(f"wrote {len(made)} cells to {TESTLOTS / 'lots'} and {TESTLOTS / 'lots_pristine'}")
    else:
        sys.exit(pytest.main([__file__, "-q"]))
