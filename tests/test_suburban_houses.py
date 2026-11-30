"""Suburban houses (knoxbuild/build.py suburban_house): a plain house-sized
building in a residential area is not made a block of flats by the footprint's
roll.

- suburban_house: untagged, up to SUBURB_HOUSE_MAX_M2 and house-shaped
  (under SUBURB_HOUSE_MAX_ASPECT long to wide), no measured third
  storey, residential area or none, no tall neighbours, no tagged block of
  flats within SUBURB_FLATS_NEAR_M, not a town centre.
- the flats that stay flats: tagged apartments/dormitory, a measured height of
  three storeys, a bigger block, the 120 m neighbour rule, a complex mapped in
  part.
- _point_index / _flats_within: the tagged flats near a building.
- the setting: suburb_houses on by default, 0 turns it off.

The checks need KnoxMap's own Python (shapely), so each pytest test runs one
check of this file in the KnoxMap .venv.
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


def check_rules():
    _setup()
    from knoxbuild import build as B
    from knoxbuild.settings import Settings

    S = Settings()

    def house(tags, m2=220.0, aspect=1.4, category="residential", nearby=None,
              density=0.2, near_flats=False):
        return B.suburban_house(tags, m2, aspect, category, nearby, density, near_flats, S)

    plain = {"building": "yes"}
    # A ranch house in a subdivision, or with no area drawn round it.
    assert house(plain)
    assert house({}, category=None)
    assert house(plain, m2=B.SUBURB_HOUSE_MAX_M2)
    # Microsoft's roof heights: one or two storeys say nothing against a house.
    assert house({"building": "yes", "height": "4.5"})
    assert house({"building": "yes", "height": "7.0"})
    # Three storeys measured, or mapped, is flats.
    assert not house({"building": "yes", "height": "10"})
    assert not house({"building": "yes", "building:levels": "3"})
    # A bigger block still rolls.
    assert not house(plain, m2=B.SUBURB_HOUSE_MAX_M2 + 1)
    assert not house(plain, m2=900.0)
    # A row of townhouses or a strip of garages is not house-shaped.
    assert house(plain, aspect=2.4)
    assert not house(plain, aspect=B.SUBURB_HOUSE_MAX_ASPECT)
    assert not house(plain, aspect=4.0)
    # Tagged flats, dormitories and named buildings are not plain houses.
    assert not house({"building": "apartments"})
    assert not house({"building": "dormitory"})
    assert not house({"building": "yes", "name": "Sunset Woodland Apartments"})
    # Not the suburbs: a mapped area other than residential.
    assert not house(plain, category="commercial")
    assert not house(plain, category="schoolyard")
    # Among tall neighbours (the 120 m median-storeys rule), beside a tagged
    # block of flats, or in a town centre: flats stay.
    assert not house(plain, nearby=3.0)
    assert not house(plain, nearby=2.5)
    assert house(plain, nearby=2.0)
    assert house(plain, nearby=1.0)
    assert not house(plain, near_flats=True)
    assert not house(plain, density=B.SUBURB_MAX_DENSITY)
    assert house(plain, density=B.SUBURB_MAX_DENSITY - 0.01)


def check_flats_within():
    _setup()
    from knoxbuild import build as B

    assert B._point_index([]) is None
    assert not B._flats_within(None, 0, 0, 60)
    idx = B._point_index([(100.0, 100.0), (500.0, 500.0)])
    assert B._flats_within(idx, 150.0, 100.0, 60)
    assert abs(B._outline_aspect([(0, 0), (30, 0), (30, 10), (0, 10)]) - 3.0) < 1e-9
    assert B._flats_within(idx, 142.0, 142.0, 60)       # 59.4 tiles away
    assert not B._flats_within(idx, 143.0, 143.0, 60)   # 60.8: the box, not the circle
    assert not B._flats_within(idx, 300.0, 300.0, 60)


def check_setting():
    _setup()
    from knoxbuild.settings import LIMITS, Settings

    assert Settings().suburb_houses == 1
    assert Settings.from_dict({"suburb_houses": 0}).suburb_houses == 0
    assert LIMITS["suburb_houses"] == (0, 1)


def check_build_wiring():
    """The override runs after every old draw and from its own stream: the
    suburb block draws only from random.Random(f"{seed}:suburb:{i}"), and the
    basements' rolls go by the units the building had before."""
    _setup()
    import inspect
    from knoxbuild import build as B

    src = inspect.getsource(B.build)
    block = src[src.index("settings.suburb_houses and special"):]
    block = block[:block.index("suburb_houses += 1")]
    assert 'random.Random(f"{seed}:suburb:{i}")' in block
    assert "style_rng" not in block
    assert "was_units = len(row_units(fp, was," in block
    # It follows the farms' block, after the style was picked with style_rng.
    assert src.index("style = pick_style(STYLE_AS.get(\"civic\" if hotel") < \
        src.index("settings.suburb_houses and special")


def _in_venv(check: str):
    args = [str(VENV_PY), "-I", __file__, check]
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_suburban_house_rules():
    _in_venv("check_rules")


@needs_venv
def test_flats_within():
    _in_venv("check_flats_within")


@needs_venv
def test_suburb_houses_setting():
    _in_venv("check_setting")


@needs_venv
def test_build_wiring():
    _in_venv("check_build_wiring")


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    print("ok", sys.argv[1])
