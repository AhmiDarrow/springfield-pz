"""Farmsteads in the metro's countryside (knoxbuild/farms.py) and the barns on them.

- farms.farmsteads: a farmhouse near the road with barns and a shed behind it,
  a grain bin left out, the neighbour's house on the same road left a house,
  and a house with only a garden shed left alone.
- farms.untagged / is_rural: what counts as "nothing says otherwise".
- tools/vanilla_barns.py: a library barn becomes a .tbx whose rooms, tiles and
  levels knoxbuild's compile reads back (buildtiles), with the yard's ground
  left to the map.
- presets.choose_fitting: a vanilla barn only where it stands inside the
  plot's outline and fills most of it.
- layout: a generated barn is the game's farm rooms only, its hayloft barn.
- generate_metro / metro_blocks pass the barn library to the build.

The checks need KnoxMap's own Python (shapely, numpy), so each pytest test runs
one check of this file in the KnoxMap .venv.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    import pytest
except ImportError:          # inside the KnoxMap venv, running one check
    pytest = None

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
VENV_PY = KNOX / ".venv" / "Scripts" / "python.exe"


def _setup():
    sys.path.insert(0, str(KNOX))
    sys.path.insert(0, str(ROOT / "tools"))


def _rect(x, y, w, h):
    from shapely.geometry import box
    return box(x, y, x + w, y + h)


class _Roads:
    """A road hierarchy grid: one public road along row `y` (class 3)."""

    def __init__(self, size, y):
        import numpy as np
        self.a = np.zeros((size, size), dtype=np.uint8)
        self.a[y:y + 6, :] = 3
        self.shape = self.a.shape

    def __getitem__(self, key):
        return self.a[key]


def check_farmstead():
    _setup()
    from knoxbuild import farms as F
    roads = _Roads(1000, 100)
    R = F.Rural
    rural = [
        R(1, _rect(400, 130, 14, 10), 140.0, 6.0),       # the farmhouse, 30 m off the road
        R(2, _rect(420, 190, 30, 20), 600.0, 9.0),       # the barn behind it
        R(3, _rect(390, 175, 18, 9), 162.0, None),        # a machine shed (barn-sized)
        R(4, _rect(440, 160, 7, 7), 49.0, None),          # a small shed
        R(5, _rect(455, 165, 4, 4), 16.0, None),          # too small to say (left to the build)
        R(6, _rect(470, 220, 5, 5), 25.0, 15.0),          # a grain bin: tall and small
        R(7, _rect(455, 132, 13, 11), 143.0, None),       # the neighbour's house on the road
        R(8, _rect(408, 205, 14, 4), 56.0, None),         # long and narrow, under 60 m2: a shed
        R(9, _rect(450, 240, 20, 5), 100.0, None),        # long and narrow: a barn (a coop)
        # A house with a garden shed and nothing else, far away: not a farm.
        R(20, _rect(800, 130, 12, 10), 120.0, None),
        R(21, _rect(815, 150, 6, 6), 36.0, None),
    ]
    roles = F.farmsteads(rural, 1.0, roads)
    assert roles == {1: "farmhouse", 2: "barn", 3: "barn", 4: "shed", 6: "silo",
                     8: "shed", 9: "barn"}, roles
    # Deterministic: the same footprints in another order give the same answer.
    assert F.farmsteads(list(reversed(rural)), 1.0, roads) == roles
    # Two metres a tile: the same farm drawn at half the tiles is the same farm.
    half = [R(b.index, _scaled(b.shape, 0.5), b.m2, b.height_m) for b in rural]
    roads2 = _Roads(1000, 50)
    assert F.farmsteads(half, 2.0, roads2) == roles


def _scaled(shape, k):
    from shapely import affinity
    return affinity.scale(shape, k, k, origin=(0, 0))


def check_rules():
    _setup()
    from knoxbuild import farms as F
    assert F.untagged({"building": "yes", "height": "6", "addr:street": "Farm Rd"})
    assert F.untagged({})
    assert not F.untagged({"building": "barn"})
    assert not F.untagged({"building": "yes", "name": "Grange Hall"})
    assert not F.untagged({"building": "yes", "shop": "farm"})
    assert F.height_m({"height": "12 m"}) == 12.0
    assert F.height_m({"building:levels": "2"}) == 6.0
    assert F.height_m({"building": "yes"}) is None
    assert F.is_silo(80.0, 12.0) and not F.is_silo(80.0, 6.0) and not F.is_silo(200.0, 15.0)
    assert F.outbuilding(130.0, _rect(0, 0, 13, 10)) == "barn"
    assert F.outbuilding(40.0, _rect(0, 0, 20, 2)) == "shed"
    assert F.outbuilding(90.0, _rect(0, 0, 9, 10)) == "shed"
    assert F.outbuilding(90.0, _rect(0, 0, 18, 5)) == "barn"

    class Ctx:
        def __init__(self, d):
            self.d = d

        def density(self, x, y):
            return self.d

    class Areas:
        def __init__(self, cat):
            self.cat = cat

        def category_at(self, x, y):
            return self.cat

    assert F.is_rural(0, 0, Ctx(0.01), Areas(None))
    assert F.is_rural(0, 0, Ctx(0.01), Areas("residential"))
    assert not F.is_rural(0, 0, Ctx(0.01), Areas("industrial"))
    assert not F.is_rural(0, 0, Ctx(0.2), Areas(None))
    from knoxbuild.settings import Settings
    s = Settings.from_dict({"barn_library": "  C:/x/barns ", "farmsteads": "0"})
    assert s.barn_library == "C:/x/barns" and s.farmsteads == 0
    assert Settings().farmsteads == 1 and Settings().barn_library == ""


def _entry():
    """A vanilla library entry: a 4x3 barn at (5, 5) of a 14x14 lot, its
    roof on level 1 and a hayloft room on level 1 over half of it."""
    squares = []
    for y in range(14):
        for x in range(14):
            squares.append([x, y, 0, -1, ["blends_natural_01_21", "vegetation_trees_01_10"]])
    rooms = [{"name": "barn", "z": 0, "rects": [[5, 5, 4, 3]], "objects": []},
             {"name": "barn", "z": 1, "rects": [[5, 5, 2, 3]], "objects": []}]
    for y in range(5, 8):
        for x in range(5, 9):
            squares.append([x, y, 0, -1, ["floors_interior_tilesandwood_01_41",
                                          "vegetation_farm_01_12"]])
    # The east wall stands on the square past the barn, on the yard's grass.
    for y in range(5, 8):
        squares.append([9, y, 0, -1, ["blends_natural_01_21", "location_barn_01_0"]])
    for y in range(5, 8):
        for x in range(5, 9):
            squares.append([x, y, 1, -1, ["roofs_03_54"]])
    # The same square listed once per level: keep the last (as the entries do).
    seen = {}
    for s in squares:
        seen[(s[0], s[1], s[2])] = s
    entry = {"id": "9_9_9", "kind": "barn", "building": [5, 5, 4, 3], "footprint": 12,
             "storeys": 2, "rooms": {"barn": 2}}
    return entry, {"rooms": rooms, "squares": list(seen.values())}


def check_vanilla_convert(tmp: Path):
    _setup()
    import vanilla_barns as V
    from knoxbuild import buildtiles as BT
    entry, data = _entry()
    text, record = V.convert(entry, data)
    b = BT.parse_tbx(text)
    assert (b.width, b.height) == (4, 3)
    assert [r["Name"] for r in b.rooms] == ["barn", "barn"]
    assert record["ground"] == ["####", "####", "####"] and record["storeys"] == 2
    assert len(b.floors) == 3                     # two storeys and the roof level
    z0 = BT.level_tiles(b, 0)
    assert z0[(0, 0)] == ["floors_interior_tilesandwood_01_41", "vegetation_farm_01_12"]
    # The wall on the yard square stays; the yard's grass and tree go to the map.
    assert z0[(4, 1)] == ["location_barn_01_0"]
    assert all(t.startswith(("floors_", "vegetation_farm", "location_barn"))
               for tiles in z0.values() for t in tiles)
    assert BT.level_tiles(b, 1)[(3, 2)] == ["roofs_03_54"]
    assert b.floors[1].rooms[0][:2] == [2, 2] and b.floors[1].rooms[0][2:] == [0, 0]
    # As a preset: four rooms' worth of measure, and choose_fitting reads the index.
    from knoxbuild import presets as P
    (tmp / record["file"]).write_text(text, encoding="utf-8")
    import json
    (tmp / "index.json").write_text(json.dumps({"barns": {"9_9_9": record}}), encoding="utf-8")
    lib = P.vanilla_barns(str(tmp))
    assert len(lib) == 1 and lib[0]["kind"] == "barn" and len(lib[0]["ground"]) == 12
    assert P.measure(text)["width"] == 4
    # A cellar or a building whose rooms leave its box will not go.
    bad = dict(data, rooms=data["rooms"] + [{"name": "barn", "z": -1, "rects": [[5, 5, 1, 1]]}])
    assert V.convert(entry, bad) is None


def check_choose_fitting():
    _setup()
    from knoxbuild import presets as P

    def barn(name, w, h, ground=None):
        g = ground or {(x, y) for x in range(w) for y in range(h)}
        return {"name": name, "file": name, "kind": "barn", "width": w, "height": h,
                "storeys": 1, "ground": g}

    small, mid, big = barn("s", 4, 4), barn("m", 8, 6), barn("b", 12, 10)
    lib = [small, mid, big]
    assert P.choose_fitting(lib, 10, 8, 0) is mid           # the biggest that fits
    assert P.choose_fitting(lib, 10, 8, 0, min_fill=0.7) is None   # 48 of 80: too small
    assert P.choose_fitting(lib, 12, 10, 3, min_fill=0.6) is big
    # An L-shaped plot: the 8x6 barn's corner would stand outside it.
    mask = [[x < 5 or y < 3 for x in range(10)] for y in range(8)]
    assert P.choose_fitting(lib, 10, 8, 0, mask=mask) is small
    # The seed picks among equals, the same one every time.
    twin = barn("m2", 8, 6)
    picks = {P.choose_fitting([mid, twin], 9, 7, s)["name"] for s in range(4)}
    assert picks == {"m", "m2"}
    assert P.choose_fitting([mid, twin], 9, 7, 5) is P.choose_fitting([mid, twin], 9, 7, 5)


def check_vanilla_houses(tmp: Path):
    """tools/vanilla_houses.py keeps lived-in detached houses with a known front;
    presets reads them as kind "house" with that front; the setting parses."""
    _setup()
    import json
    import vanilla_houses as VH
    from knoxbuild import presets as P
    from knoxbuild.settings import Settings
    ok = {"id": "a", "kind": "house", "front": "S", "footprint": 60, "lost_squares": 0,
          "rooms": {"bedroom": 2, "kitchen": 1, "bathroom": 1, "livingroom": 1}}
    keep = VH.house_entries([ok, dict(ok, id="b", front=None), dict(ok, id="c", kind="barn"),
                             dict(ok, id="d", rooms={"bedroom": 1}), dict(ok, id="e", footprint=20),
                             # entangled with another building, or from before the count
                             dict(ok, id="f", lost_squares=3),
                             {k: v for k, v in ok.items() if k != "lost_squares"} | {"id": "g"},
                             # a flat over a bar is not a house
                             dict(ok, id="h", rooms=dict(ok["rooms"], bar=1))])
    assert [e["id"] for e in keep] == ["a"]
    # A 7x3 room walled all round is closed; the same with its south wall gone
    # (a porch with railings only, as some vanilla houses have) is an open side.
    wall, rail = "walls_exterior_house_01_0", "fixtures_railings_01_64"
    room = {"name": "livingroom", "z": 0, "rects": [[0, 0, 7, 3]]}

    def house(south):
        sq = [[x, y, 0, 0, [wall] if x == 0 or y == 0 else ["floors_interior_carpet_01_0"]]
              for x in range(7) for y in range(3)]
        sq += [[7, y, 0, -1, [wall]] for y in range(3)]
        sq += [[x, 3, 0, -1, [south]] for x in range(7)]
        return {"rooms": [room], "squares": sq}
    assert not VH.open_side(house(wall))
    assert VH.open_side(house(rail))
    (tmp / "a.tbx").write_text("<building/>", encoding="utf-8")
    (tmp / "index.json").write_text(json.dumps({"houses": {"a": {
        "file": "a.tbx", "width": 3, "height": 2, "storeys": 2, "front": "S",
        "rooms": {"bedroom": 2}, "ground": ["###", "##."]}}}), encoding="utf-8")
    lib = P.vanilla_barns(str(tmp), "house")
    assert len(lib) == 1 and lib[0]["kind"] == "house" and lib[0]["front"] == "S"
    assert len(lib[0]["ground"]) == 5 and lib[0]["storeys"] == 2
    assert P.vanilla_barns(str(tmp)) == []           # a house index has no barns
    s = Settings.from_dict({"house_library": " C:/x/houses "})
    assert s.house_library == "C:/x/houses" and Settings().house_library == ""


def check_keep_clear(tmp: Path):
    """keep_clear: a footprint touching a site rectangle is refused; the file is required;
    feature_sites puts the mall and both lakes inside the map, in project tiles."""
    _setup()
    import json
    from knoxbuild import build as B
    from knoxbuild.settings import Settings
    rects = [(10, 10, 20, 20)]
    assert B._in_keep_clear(rects, 15, 15, 16, 16)          # inside
    assert B._in_keep_clear(rects, 5, 5, 10, 10)            # touching its corner square
    assert not B._in_keep_clear(rects, 20, 20, 25, 25)      # ends exclusive
    assert not B._in_keep_clear(rects, 0, 0, 9.5, 30)
    (tmp / "k.json").write_text(json.dumps([[1, 2, 3, 4]]), encoding="utf-8")
    assert B._load_keep_clear(str(tmp / "k.json")) == [(1.0, 2.0, 3.0, 4.0)]
    assert B._load_keep_clear("") == []
    try:
        B._load_keep_clear(str(tmp / "missing.json"))
        raise AssertionError("a missing keep_clear file must stop the build")
    except OSError:
        pass
    assert Settings.from_dict({"keep_clear": " C:/k.json "}).keep_clear == "C:/k.json"
    import feature_sites as FS
    got = FS.sites()
    assert set(got) == {"mall", "McDaniel Lake Fish Camp", "Fellows Lake Lodge & Marina"}, set(got)
    assert len(got["mall"]) == 36


def check_bedrooms_get_beds():
    """Generated bedrooms get a bed at least as often as vanilla Kentucky's (93.3%): a double
    that does not fit falls back to a single, and a trimmed list keeps its bed."""
    _setup()
    from knoxbuild.layout import build_building
    from knoxbuild.settings import Settings
    s = Settings.from_dict({})
    tot = none = 0
    for kind, (w, h, lv) in (("apartment", (14, 12, 3)), ("apartment", (24, 18, 3)), (None, (12, 10, 2))):
        for seed in range(8):
            plan = build_building(w, h, levels=lv, commercial=False, seed=seed, kind=kind, settings=s)
            for st in plan.storeys:
                beds = {(x, y) for role, x, y, _o in st.furniture if "bed" in role and "bedside" not in role}
                for ri, r in enumerate(st.rooms, 1):
                    if r.kind in ("bedroom", "kidsbedroom"):
                        tot += 1
                        cells = {(x, y) for y, row in enumerate(st.grid) for x, v in enumerate(row) if v == ri}
                        none += not (cells & beds)
    assert tot > 100 and none / tot <= 0.02, (none, tot)


def check_big_untagged():
    """D2: a big building nothing names is flats on residential ground, else a warehouse."""
    _setup()
    from knoxbuild import build as B
    assert B.BIG_UNTAGGED_M2 == 1000 and B.SUBURB_HOUSE_MAX_M2 < B.BIG_UNTAGGED_M2
    assert B.big_untagged_kind("residential") == "apartment"
    for cat in (None, "farmland", "grass", "retail"):
        assert B.big_untagged_kind(cat) == "industrial", cat


def check_road_under_buildings():
    """D3: carriageway under a placed building's footprint becomes yard dirt; other ground
    and road outside footprints stay."""
    _setup()
    import numpy as np
    from generator import pz_colors as C
    from knoxbuild.sections import clear_road_under
    g = np.zeros((3, 3, 3), np.uint8)
    g[:] = C.DARK_ASPHALT
    g[2, 2] = C.PALE_CONCRETE
    occ = np.zeros((3, 3), bool)
    occ[0, :] = True
    occ[2, 2] = True
    assert clear_road_under(g, occ) == 3
    assert all(tuple(g[0, x]) == C.DIRT for x in range(3))
    assert tuple(g[1, 1]) == C.DARK_ASPHALT and tuple(g[2, 2]) == C.PALE_CONCRETE


def check_generated_barn():
    _setup()
    from knoxbuild import build as B
    from knoxbuild.layout import build_building
    from knoxbuild.layout.core import ROOM_STYLE, SPECIAL_MIXES
    from knoxbuild.settings import Settings
    from knoxbuild.tbx import render_tbx
    from knoxbuild import buildtiles as BT
    import random

    farm = {"barn", "farmstorage", "stable", "producestorage", "chickencoop"}
    mix, fill = SPECIAL_MIXES["barn"]
    assert set(mix) <= farm and fill == ["barn"]
    assert farm <= set(ROOM_STYLE)
    s = Settings()
    for w, h, levels, seed in ((24, 14, 1, 1), (30, 20, 2, 2), (60, 30, 1, 5)):
        plan = build_building(w, h, levels=levels, commercial=True, seed=seed, kind="barn",
                              settings=s)
        style = B.pick_style("barn", 0, 0, random.Random(1), s)
        b = BT.parse_tbx(render_tbx(plan, "barn", style))
        names = [r["Name"] for r in b.rooms]
        assert set(names) <= farm | {"hall"}, names
        assert sum(n != "hall" for n in names) <= 3 * levels, names   # a few big rooms
        if levels > 1:
            upstairs = {plan.rooms.index(r) for r in plan.storeys[1].rooms}
            assert all(plan.rooms[i].kind in ("barn", "hall") for i in upstairs)


def check_metro_sets():
    _setup()
    import generate_metro as GM
    args = GM.parse([])
    sets = GM.build_sets(args)
    has = (GM.BARN_LIBRARY / "index.json").is_file()
    assert any(s.startswith("barn_library=") for s in sets) == has
    # A map generated in a folder since moved: its _info.json names a region file
    # that is gone, and the build's own metro_warp (the same file, moved) is used.
    from generator import warp as W
    from knoxbuild.settings import Settings
    moved = {"metro_warp": r"C:\gone\tools\metro_region.json", "meters_per_tile": 1.0}
    got = W.projector_for_info(moved, Settings.from_dict({"metro_warp": str(GM.REGION)}))
    assert type(got).__name__ == "AnchoredProjector"
    assert f"keep_clear={GM.KEEP_CLEAR}" in sets           # always: the build stops without it
    has_houses = (GM.HOUSE_LIBRARY / "index.json").is_file()
    assert any(s.startswith("house_library=") for s in sets) == has_houses
    import metro_blocks as MB
    margs = MB.parse([])
    assert MB.build_sets(margs) == [s for s in sets if not s.startswith("room_solver=")] + \
        [s for s in sets if s.startswith("room_solver=")]


def _in_venv(check: str, tmp_path: Path | None = None):
    args = [str(VENV_PY), "-I", __file__, check] + ([str(tmp_path)] if tmp_path else [])
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_farmstead_roles():
    _in_venv("check_farmstead")


@needs_venv
def test_rural_rules():
    _in_venv("check_rules")


@needs_venv
def test_vanilla_barn_convert(tmp_path):
    _in_venv("check_vanilla_convert", tmp_path)


@needs_venv
def test_choose_fitting():
    _in_venv("check_choose_fitting")


@needs_venv
def test_vanilla_houses(tmp_path):
    _in_venv("check_vanilla_houses", tmp_path)


@needs_venv

def test_keep_clear(tmp_path):
    _in_venv("check_keep_clear", tmp_path)


@needs_venv
def test_bedrooms_get_beds():
    _in_venv("check_bedrooms_get_beds")


@needs_venv
def test_big_untagged():
    _in_venv("check_big_untagged")


@needs_venv
def test_road_under_buildings():
    _in_venv("check_road_under_buildings")


@needs_venv
def test_generated_barn_rooms():
    _in_venv("check_generated_barn")


@needs_venv
def test_metro_passes_barn_library():
    _in_venv("check_metro_sets")


if __name__ == "__main__":
    fn = globals()[sys.argv[1]]
    fn(*[Path(a) for a in sys.argv[2:]])
    print("ok", sys.argv[1])
