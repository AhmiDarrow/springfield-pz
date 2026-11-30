"""The save buffer budget (knoxbuild/build.py save_budget, _rooms_that_fit,
plan_room_limits) and the metro's setting.

- save_budget: settings.save_budget_mb in MB, or the stock META_BUDGET at 0.
- _rooms_that_fit grows with the budget, by 10 bytes a room.
- plan_room_limits limits nobody when the map fits the budget, and shares
  rooms out when it does not.
- the metro build passes save_budget_mb=56 (SpringfieldSave.jar makes the
  game's buffer 64 MiB), in both generate_metro and metro_blocks.

The knoxbuild checks need KnoxMap's own Python, so each runs in its .venv.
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


def check_budget():
    _setup()
    from knoxbuild import build as B
    from knoxbuild.settings import Settings
    from tools.make_map_mod import META_BUDGET, META_ROOM

    assert B.save_budget(Settings()) == META_BUDGET
    assert Settings().save_budget_mb == 0
    s = Settings.from_dict({"save_budget_mb": 56})
    assert s.save_budget_mb == 56 and B.save_budget(s) == 56_000_000
    assert Settings.from_dict({"save_budget_mb": 999}).save_budget_mb == 60    # clamped
    info = {"cells_x": 10, "cells_y": 10}
    stock = B._rooms_that_fit(1000, info, str(ROOT / "nowhere"), None)
    big = B._rooms_that_fit(1000, info, str(ROOT / "nowhere"), 56_000_000)
    assert big - stock == (56_000_000 - META_BUDGET) // META_ROOM or abs(
        (big - stock) - (56_000_000 - META_BUDGET) // META_ROOM) <= 1


def check_plan_limits():
    _setup()
    from knoxbuild import build as B

    # A job as plan_room_limits reads it: w, h, levels, ..., kind at 5, mask at 6, preset at 19.
    def job(w, h, levels):
        j = [None] * 24
        j[0], j[1], j[2], j[5], j[6], j[19] = w, h, levels, "house", None, ""
        return tuple(j)

    jobs = [job(20, 20, 2) for _ in range(1000)]          # ~89 rooms each by the estimate
    specs = [None] * len(jobs)
    info = {"cells_x": 10, "cells_y": 10}
    roomy, about = B.plan_room_limits(jobs, specs, info, str(ROOT / "nowhere"), 56_000_000)
    assert about["limited"] == 0 and all(x is None for x in roomy), about
    tight, about = B.plan_room_limits(jobs, specs, info, str(ROOT / "nowhere"), 500_000)
    assert about["limited"] > 0 and any(x is not None for x in tight), about


def check_metro_sets():
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_metro as GM

    assert GM.SAVE_BUDGET_MB == 56

    class A:
        region = ROOT / "tools" / "metro_region.json"
        room_solver = None
    assert f"save_budget_mb={GM.SAVE_BUDGET_MB}" in GM.build_sets(A)
    src = (ROOT / "tools" / "metro_blocks.py").read_text(encoding="utf-8")
    assert "save_budget_mb={GM.SAVE_BUDGET_MB}" in src


def _in_venv(check: str):
    args = [str(VENV_PY), "-I", str(Path(__file__).resolve()), check]
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_save_budget():
    _in_venv("check_budget")


@needs_venv
def test_plan_room_limits():
    _in_venv("check_plan_limits")


def test_metro_build_sets():
    check_metro_sets()


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    print("ok", sys.argv[1])
