"""Buildings at Project Zomboid's proportions (knoxbuild/pzscale.py) and its hook.

- factor: a typical real house (195 m^2) comes out near vanilla's 80 tiles; a
  kept class is 1.0; never above 1.0, never below MIN_FACTOR, never under
  MIN_TILES_AFTER tiles.
- scale_class: sheds, garages, named and landmark buildings, attached ones and
  industrial or institutional land keep their size; farm barns use the barn
  curve; commercial land the shop curve.
- scaled_points: shape and centroid kept, area by f^2.
- attached: footprints that share a wall are found.
- the setting: off by default; the metro build turns it on in both pipelines.

The checks need KnoxMap's own Python (shapely), so each runs in its .venv.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    import pytest
except ImportError:
    pytest = None

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
VENV_PY = KNOX / ".venv" / "Scripts" / "python.exe"


def _setup():
    sys.path.insert(0, str(KNOX))


def check_factor():
    _setup()
    from knoxbuild import pzscale as Z
    f = Z.factor(195.0, "house")
    assert 70 <= 195 * f * f <= 90, f
    assert Z.factor(195.0, None) == 1.0
    for a in (40, 80, 300, 2000, 20000):
        for c in ("house", "barn", "shop"):
            v = Z.factor(a, c)
            assert Z.MIN_FACTOR <= v <= 1.0
            assert a * v * v >= min(a, Z.MIN_TILES_AFTER) - 1e-6 or v == Z.MIN_FACTOR
    assert Z.factor(30, "house") == 1.0      # small stays small, never grows


def check_class():
    _setup()
    from knoxbuild import pzscale as Z
    assert Z.scale_class({"building": "shed"}, None, None, False) is None
    assert Z.scale_class({"building": "garage"}, None, None, False) is None
    assert Z.scale_class({"building": "yes", "name": "Kum & Go"}, None, None, False) is None
    assert Z.scale_class({"building": "yes"}, None, None, True) is None
    assert Z.scale_class({"building": "yes"}, None, "industrial", False) is None
    assert Z.scale_class({"building": "yes"}, None, "school", False) is None
    assert Z.scale_class({"building": "yes"}, None, None, False) == "house"
    assert Z.scale_class({"building": "house"}, None, None, False) == "house"
    assert Z.scale_class({"building": "yes"}, "barn", None, False) == "barn"
    assert Z.scale_class({"building": "yes"}, "farmhouse", None, False) == "house"
    assert Z.scale_class({"building": "yes"}, "silo", None, False) is None
    assert Z.scale_class({"building": "yes"}, None, "shop", False) == "shop"
    assert Z.scale_class({"building": "retail"}, None, None, False) == "shop"


def check_points_and_attached():
    _setup()
    from shapely.geometry import Polygon
    from knoxbuild import pzscale as Z
    px = [(0, 0), (20, 0), (20, 10), (0, 10)]
    out = Z.scaled_points(px, 0.5)
    p0, p1 = Polygon(px), Polygon(out)
    assert abs(p1.area - p0.area * 0.25) < 1e-6
    assert p0.centroid.distance(p1.centroid) < 1e-9
    assert Z.scaled_points(px, 1.0) is px
    shapes = {1: Polygon([(0, 0), (10, 0), (10, 10), (0, 10)]),
              2: Polygon([(10, 0), (20, 0), (20, 10), (10, 10)]),     # shares a wall with 1
              3: Polygon([(40, 0), (50, 0), (50, 10), (40, 10)])}     # stands alone
    assert Z.attached(shapes) == {1, 2}


def check_setting_and_hook():
    _setup()
    from knoxbuild.settings import Settings
    assert Settings().pz_scale == 0
    assert Settings.from_dict({"pz_scale": 1}).pz_scale == 1
    src = (KNOX / "knoxbuild" / "build.py").read_text(encoding="utf-8")
    for needle in ("PZ.attached(shapes, metres_per_tile)", "place(place_px, occupied",
                   "/ (pz_f * pz_f)"):
        assert needle in src, needle
    assert src.count("place(place_px, occupied") == 2


def check_metro_sets():
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_metro as GM

    class A:
        region = ROOT / "tools" / "metro_region.json"
        room_solver = None
    assert "pz_scale=1" in GM.build_sets(A)
    assert '"pz_scale=1"' in (ROOT / "tools" / "metro_blocks.py").read_text(encoding="utf-8")


def _in_venv(check: str):
    args = [str(VENV_PY), "-I", str(Path(__file__).resolve()), check]
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_factor():
    _in_venv("check_factor")


@needs_venv
def test_class():
    _in_venv("check_class")


@needs_venv
def test_points_and_attached():
    _in_venv("check_points_and_attached")


@needs_venv
def test_setting_and_hook():
    _in_venv("check_setting_and_hook")


def test_metro_sets():
    check_metro_sets()


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    print("ok", sys.argv[1])
