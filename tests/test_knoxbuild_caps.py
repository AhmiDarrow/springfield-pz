"""knoxbuild's whole-map caps made per place (full-scale limits, metro build).

- knoxbuild/props.py: graves, army stores and picnic tables are capped per
  polygon, with a whole-map ceiling scaled by area that, when it binds,
  scales every polygon down alike instead of leaving the later ones empty.
- knoxbuild/worldmap.py: building labels are counted per town of the metro
  region (metro_region.json), not 40 for the whole map.

The checks need KnoxMap's own Python (shapely, numpy, PIL, pyproj), so each
pytest test runs one check of this file in the KnoxMap .venv.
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


# ---- the checks, run inside the KnoxMap venv -----------------------------------------------

def _setup():
    sys.path.insert(0, str(KNOX))


def _map(tmp: Path, name: str, width: int, height: int):
    from PIL import Image
    Image.new("RGB", (width, height), (90, 140, 60)).save(
        tmp / f"{name}.bmp", format="BMP")
    (tmp / "buildings").mkdir(exist_ok=True)


def _run_props(tmp: Path, name: str, width: int, height: int, items, seed=7):
    import numpy as np
    from knoxbuild import props as P
    from knoxbuild.areas import AreaIndex
    occupied = np.zeros((height, width), dtype=bool)
    placements, counts = P.place_props(str(tmp), name, str(tmp / "buildings"), occupied,
                                       AreaIndex(items), 1.0, seed=seed)
    tiles = {}
    for p in placements:
        tiles[p.tbx_path] = (tmp / p.tbx_path).read_bytes()
    return counts, placements, tiles, occupied


def check_helpers():
    _setup()
    from shapely.geometry import Point, Polygon, box
    from knoxbuild import props as P
    # spread: all when they fit, evenly through them when not, deterministic
    pts = list(range(100))
    assert P.spread(pts, 100) == pts and P.spread(pts, 500) == pts
    assert P.spread(pts, 0) == []
    four = P.spread(pts, 4)
    assert four == [12, 37, 62, 87], four
    # fit_ceiling: untouched under the ceiling, one factor over it, nobody emptied
    assert P.fit_ceiling([10, 20, 30], 60) == [10, 20, 30]
    scaled = P.fit_ceiling([1000, 2000, 3000], 600)
    assert scaled == [100, 200, 300] and sum(scaled) <= 600
    # map_ceiling: never below the old counter, scaled by area above it
    assert P.map_ceiling(40000, 500, 2000, 2000, 1.0) == 40000          # 4 km2
    assert P.map_ceiling(40000, 500, 43800, 36900, 1.0) == int(500 * 43800 * 36900 / 1e6)
    # polygon_cap: the density over the area, rounded out one lattice step
    sq = box(0, 0, 100, 100)
    assert P.polygon_cap(sq, 0.16, 3) == -(-int(0.16 * (10000 + 400 * 3 + 9) * 1000) // 1000)
    # lattice_inside asks the same question as poly.contains(Point(...))
    poly = Polygon([(3, 2), (97, 11), (61, 88), (40, 60), (5, 70)])
    xs, ys = range(1, 100, 2), range(0, 100, 3)
    brute = [(x, y) for y in ys for x in xs if poly.contains(Point(x + 0.5, y + 0.5))]
    assert P.lattice_inside(poly, xs, ys) == brute
    assert P.lattice_inside(poly, range(0, 0), ys) == []


def check_every_cemetery_filled(tmp: Path):
    """Forty cemeteries that together pass the old 40000 graves: every one is
    filled (the old counter left the last ones empty), and the run repeats
    byte for byte."""
    _setup()
    from shapely.geometry import box
    from knoxbuild import props as P
    _map(tmp, "M", 3000, 3000)
    items = [(box(20 + (i % 8) * 360, 20 + (i // 8) * 560, 350 + (i % 8) * 360,
                  560 + (i // 8) * 560), {"category": "cemetery"}) for i in range(40)]
    # A 9 km2 map keeps the old 40000 as its ceiling: shared by all forty.
    counts, placements, tiles, _ = _run_props(tmp, "M", 3000, 3000, items)
    assert 39000 < counts["graves"] <= 40000, counts
    per = _per_polygon(items, tiles, placements)
    assert min(per) >= 975 and max(per) <= 1000, per   # 1000 each, none empty
    # Deterministic: the same inputs give the same files.
    for f in (tmp / "buildings").iterdir():
        f.unlink()
    again = _run_props(tmp, "M", 3000, 3000, items)
    assert again[0] == counts and again[2] == tiles
    # Under a ceiling the region's size gives (the metro's is 808k), every
    # cemetery is filled at the lattice, as the old build filled its first ten.
    for f in (tmp / "buildings").iterdir():
        f.unlink()
    with _no_ceiling(P):
        counts, placements, tiles, _ = _run_props(tmp, "M", 3000, 3000, items)
    assert counts["graves"] > 200000, counts
    per = _per_polygon(items, tiles, placements)
    assert min(per) > 0.14 * 330 * 540, per


def check_ceiling_scales_everyone(tmp: Path):
    """A ceiling that binds thins every cemetery by the same factor."""
    _setup()
    from shapely.geometry import box
    from knoxbuild import props as P
    _map(tmp, "M", 1200, 1200)
    items = [(box(10 + i * 110, 10, 110 + i * 110, 1100), {"category": "cemetery"})
             for i in range(10)]
    old = (P.MAX_GRAVES, P.MAX_GRAVES_PER_MAP_KM2)
    P.MAX_GRAVES, P.MAX_GRAVES_PER_MAP_KM2 = 2000, 0
    try:
        counts, placements, tiles, _ = _run_props(tmp, "M", 1200, 1200, items)
    finally:
        P.MAX_GRAVES, P.MAX_GRAVES_PER_MAP_KM2 = old
    assert 0 < counts["graves"] <= 2000, counts
    per = _per_polygon(items, tiles, placements)
    assert min(per) >= 190 and max(per) <= 200, per   # 200 each, all alike
    # Spread over the whole cemetery, not its top rows.
    ys = _grave_rows(tiles, placements)
    assert min(ys) < 60 and max(ys) > 1000, (min(ys), max(ys))


def check_parks_and_bases(tmp: Path):
    """More parks than the old 300 tables reached, and two bases past the old
    600 stores: each park and base gets its own."""
    _setup()
    from shapely.geometry import box
    from knoxbuild import props as P
    _map(tmp, "M", 4000, 4000)
    items = [(box(20 + (i % 6) * 650, 20 + (i // 6) * 650, 620 + (i % 6) * 650,
                  620 + (i // 6) * 650), {"category": "park"}) for i in range(30)]
    items += [(box(20, 3300, 1300, 3980), {"category": "military"}),
              (box(1400, 3300, 3980, 3980), {"category": "military"})]
    with _no_ceiling(P):
        counts, placements, tiles, _ = _run_props(tmp, "M", 4000, 4000, items)
    assert counts["picnic_tables"] > 300, counts
    assert counts["dumps"] > 600, counts
    per = _per_polygon(items, tiles, placements)
    assert min(per[:30]) > 0 and min(per[30:]) > 0, per
    # About the old filled parks' density (331-479 per km2): 0.36 km2 each.
    tables = [n / 4 for n in per[:30]]
    assert 0.36 * 300 < min(tables) and max(tables) <= 0.36 * 500 * 1.2, tables


class _no_ceiling:
    """The whole-map ceilings lifted, for a test map far smaller than the
    region it stands for."""

    NAMES = ("MAX_GRAVES", "MAX_DUMPS", "MAX_PICNIC_TABLES")

    def __init__(self, P):
        self.P = P

    def __enter__(self):
        self.saved = {n: getattr(self.P, n) for n in self.NAMES}
        for n in self.NAMES:
            setattr(self.P, n, 10 ** 9)

    def __exit__(self, *exc):
        for n, v in self.saved.items():
            setattr(self.P, n, v)


def _decode(tiles, placements):
    import re
    out = []
    for p in placements:
        text = tiles[p.tbx_path].decode()
        names = re.findall(r'<tile tile="([^"]+)"/>',
                           text.split("<user_tiles>")[1].split("</user_tiles>")[0])
        for block in re.findall(r'<tiles layer="Furniture">(.*?)</tiles>', text, re.S):
            for y, row in enumerate(block.strip().splitlines()):
                for x, v in enumerate(row.strip().rstrip(",").split(",")):
                    if int(v):
                        out.append((p.tile_x + x, p.tile_y + y, names[int(v) - 1]))
    return out


def _per_polygon(items, tiles, placements):
    import numpy as np
    import shapely
    pts = np.array([(x + 0.5, y + 0.5) for x, y, _t in _decode(tiles, placements)],
                   dtype=float).reshape(-1, 2)
    return [int(shapely.contains_xy(poly, pts[:, 0], pts[:, 1]).sum()) for poly, _p in items]


def _grave_rows(tiles, placements):
    return [y for x, y, t in _decode(tiles, placements) if "cemetary" in t]


def check_labels():
    _setup()
    from shapely.geometry import box
    from knoxbuild import worldmap as W

    class Region:
        data = {"city_world_box": [1000, 1000, 2000, 2000],
                "towns": [{"key": "nixa", "world_box": [3000, 1000, 3500, 1500]},
                          {"key": "ozark", "world_box": [3000, 2000, 3500, 2500]}]}

    class Proj:
        region = Region()
        origin_world = (500, 500)

    zones = W.label_zones(Proj())
    assert zones == [("city", (500.0, 500.0, 1500.0, 1500.0)),
                     ("nixa", (2500.0, 500.0, 3000.0, 1000.0)),
                     ("ozark", (2500.0, 1500.0, 3000.0, 2000.0))], zones
    assert W.label_zones(object()) == []          # a plain map: one quota

    named = []
    # 60 big buildings in the city, 5 smaller in each town, 3 in the country.
    for i in range(60):
        named.append((5000 - i, f"city{i}", box(600 + i * 10, 600, 608 + i * 10, 608)))
    for t, (x0, y0) in (("nixa", (2600, 600)), ("ozark", (2600, 1600))):
        for i in range(5):
            named.append((300 - i, f"{t}{i}", box(x0 + i * 10, y0, x0 + 8 + i * 10, y0 + 8)))
    for i in range(3):
        named.append((200, f"farm{i}", box(100 + i * 10, 100, 108 + i * 10, 108)))
    got = [n for _a, n, _p in W.building_labels(named, zones)]
    assert got[:40] == [f"city{i}" for i in range(40)]
    assert got[40:] == ([f"nixa{i}" for i in range(5)] + [f"ozark{i}" for i in range(5)]
                        + [f"farm{i}" for i in range(3)]), got[40:]
    # No zones: exactly the old rule, the 40 largest of the whole map.
    plain = [n for _a, n, _p in W.building_labels(named, [])]
    old = [n for _a, n, _p in sorted(named, key=lambda b: -b[0])[:W.MAX_BUILDING_LABELS]]
    assert plain == old


# ---- pytest side ------------------------------------------------------------------------

def _in_venv(check: str, tmp_path: Path | None = None):
    args = [str(VENV_PY), "-I", __file__, check] + ([str(tmp_path)] if tmp_path else [])
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_props_helpers():
    _in_venv("check_helpers")


@needs_venv
def test_every_cemetery_filled(tmp_path):
    _in_venv("check_every_cemetery_filled", tmp_path)


@needs_venv
def test_ceiling_scales_every_cemetery(tmp_path):
    _in_venv("check_ceiling_scales_everyone", tmp_path)


@needs_venv
def test_parks_and_bases_each_get_their_own(tmp_path):
    _in_venv("check_parks_and_bases", tmp_path)


@needs_venv
def test_building_labels_per_town():
    _in_venv("check_labels")


if __name__ == "__main__":
    fn = globals()[sys.argv[1]]
    fn(*[Path(a) for a in sys.argv[2:]])
    print("ok", sys.argv[1])
