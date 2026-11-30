"""Settings.credit_lettering: 0 keeps the KnoxMap credit out of the ground.

Run from the KnoxMap folder:

    python -m knoxbuild.test_credit_lettering      (or pytest on this file)

It builds a tiny 24 x 24 map folder (one lawn bitmap, no buildings), calls
yards.paint_paths with the credit on and off, and records every call to
credit_ground.paint. Off must make no call; on must make exactly one.
"""
from __future__ import annotations

import inspect
import os
import tempfile

import numpy as np
from PIL import Image

from generator import pz_colors as C

from . import build as build_module
from . import credit_ground, yards
from .settings import Settings


def _tiny_map(folder: str, name: str = "Tiny") -> str:
    ground = np.zeros((24, 24, 3), dtype=np.uint8)
    ground[:, :] = C.MEDIUM_GRASS
    Image.fromarray(ground).save(os.path.join(folder, f"{name}.bmp"), format="BMP")
    os.makedirs(os.path.join(folder, "buildings"), exist_ok=True)
    return name


def _calls_with(credit: bool | None) -> int:
    calls = []
    original = credit_ground.paint

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    credit_ground.paint = spy
    try:
        with tempfile.TemporaryDirectory() as folder:
            name = _tiny_map(folder)
            occupied = np.zeros((24, 24), dtype=bool)
            kwargs = {} if credit is None else {"credit": credit}
            yards.paint_paths(folder, name, [], occupied, [], [], fronts=set(), **kwargs)
    finally:
        credit_ground.paint = original
    return len(calls)


def test_off_skips_credit_ground() -> None:
    assert _calls_with(False) == 0


def test_on_and_default_paint_it() -> None:
    assert _calls_with(True) == 1
    assert _calls_with(None) == 1          # upstream behaviour by default


def test_setting_defaults_and_parses() -> None:
    assert Settings().credit_lettering == 1
    assert Settings.from_dict({}).credit_lettering == 1
    assert Settings.from_dict({"credit_lettering": 0}).credit_lettering == 0
    assert Settings.from_dict({"credit_lettering": "0"}).credit_lettering == 0
    assert Settings.from_dict({"credit_lettering": 7}).credit_lettering == 1   # clamped
    # metro_warp is a path and survives the settings.json round trip.
    path = r"C:\somewhere\metro_region.json"
    s = Settings.from_dict({"metro_warp": path})
    assert s.metro_warp == path
    assert Settings.from_dict(s.to_dict()).metro_warp == path
    assert Settings.from_dict({"metro_warp": 5}).metro_warp == ""


def test_build_passes_the_setting() -> None:
    source = inspect.getsource(build_module.build)
    assert 'credit=bool(getattr(settings, "credit_lettering", 1))' in source


def main() -> int:
    tests = [test_off_skips_credit_ground, test_on_and_default_paint_it,
             test_setting_defaults_and_parses, test_build_passes_the_setting]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"{len(tests)} passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
