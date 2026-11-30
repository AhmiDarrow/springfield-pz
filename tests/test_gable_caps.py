"""knoxbuild.buildtiles.compose_lots keeps a roof's gable cap (walls_exterior_roofs_*)
when a later lot's ceiling, flat roof or wall takes the same square outside its rooms
(fix 1, 2026-11-19: 43,099 open roof ends on the rehearsal's quarter map).

Runs in KnoxMap's .venv (numpy); the lots are stand-ins with level_layers patched.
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
CAP = "walls_exterior_roofs_01_096"


def check_caps():
    sys.path.insert(0, str(KNOX))
    from knoxbuild import buildtiles as T

    class F:
        def __init__(self, rooms):
            self.rooms = rooms

    class B:
        def __init__(self, name, layers):
            self.name = name
            self.layers = layers
            self.floors = [F([[0, 0], [0, 0]])]     # no rooms: the square is outside both

    layers = {}
    T.level_layers = lambda b, z: b.layers
    house = B("a", {(0, 0): [("roof", "roofs_01_0"), ("roof", CAP)]})
    # a later neighbour's flat roof / ceiling (floor channel) on the cap's square
    flat = B("b", {(0, 0): [("floor", "floors_exterior_street_01_16")]})
    out = T.compose_lots([(house, 0, 0, 0), (flat, 0, 0, 0)])
    assert CAP in out[(0, 0, 0)], out
    # a later neighbour's own wall on the cap's square
    walled = B("c", {(0, 0): [("walls", "walls_exterior_house_01_032")]})
    out = T.compose_lots([(house, 0, 0, 0), (walled, 0, 0, 0)])
    assert CAP in out[(0, 0, 0)] and "walls_exterior_house_01_032" in out[(0, 0, 0)], out
    # a square inside the later lot's rooms is still the later lot's alone
    roomy = B("d", {(0, 0): [("floor", "floors_interior_tilesandwood_01_42")]})
    roomy.floors = [F([[1, 0], [0, 0]])]
    out = T.compose_lots([(house, 0, 0, 0), (roomy, 0, 0, 0)])
    assert CAP not in out[(0, 0, 0)], out


def check_painted_walls():
    """A vanilla house (tools/vanilla_houses.py) paints its walls, doors and windows as tile
    layers ("painted"), not BuildingEd walls. Its east and south walls stand on the square
    past its rooms; a later neighbour's floor there (a generated lot's yard or flat roof,
    or a vanilla neighbour's porch, itself painted) must not take them."""
    sys.path.insert(0, str(KNOX))
    from knoxbuild import buildtiles as T

    class F:
        def __init__(self, rooms):
            self.rooms = rooms

    class B:
        def __init__(self, layers, rooms=None):
            self.layers = layers
            self.floors = [F(rooms or [[0, 0], [0, 0]])]

    T.level_layers = lambda b, z: b.layers
    wall, window, door = "walls_exterior_house_01_48", "fixtures_windows_01_0", "fixtures_doors_02_4"
    vanilla = B({(0, 0): [("painted", wall), ("painted", window)], (1, 0): [("painted", wall), ("painted", door)]})
    generated_yard = B({(0, 0): [("floor", "floors_exterior_tilesandstone_01_3")],
                        (1, 0): [("floor", "floors_exterior_tilesandstone_01_3")]})
    out = T.compose_lots([(vanilla, 0, 0, 0), (generated_yard, 0, 0, 0)])
    assert wall in out[(0, 0, 0)] and window in out[(0, 0, 0)], out
    assert door in out[(1, 0, 0)], out
    vanilla_porch = B({(0, 0): [("painted", "floors_exterior_tilesandstone_01_2")],
                       (1, 0): [("painted", "floors_exterior_tilesandstone_01_2")]})
    out = T.compose_lots([(vanilla, 0, 0, 0), (vanilla_porch, 0, 0, 0)])
    assert wall in out[(0, 0, 0)] and window in out[(0, 0, 0)] and door in out[(1, 0, 0)], out
    # the neighbour's own room on the square is still the neighbour's alone (WorldEd)
    roomy = B({(0, 0): [("painted", "floors_interior_tilesandwood_01_42")]}, rooms=[[1, 0], [0, 0]])
    out = T.compose_lots([(vanilla, 0, 0, 0), (roomy, 0, 0, 0)])
    assert wall not in out[(0, 0, 0)], out


def check_roof_ends_capped():
    """tbx._roof_pieces: a gable end is open only where an equal roof carries straight on;
    beside a flat roof or a roof turned the other way it is capped."""
    sys.path.insert(0, str(KNOX))
    from knoxbuild import tbx as X
    from knoxbuild.layout.assemble import roof_rects

    def pieces(grid):
        return X._roof_pieces(roof_rects(grid), True)

    def ends_open(ps):
        return [(t, box, s) for t, _d, c, box in ps
                for s in ("WE" if "WE" in t else "NS" if "NS" in t else "") if not c["capped" + s]]

    # An L: a wing 9 wide meets a block 5 deep; the wing's end against it must be capped.
    L = [[1] * 15 for _ in range(5)] + [[1] * 9 + [0] * 6 for _ in range(6)]
    assert ends_open(pieces(L)) == [], ends_open(pieces(L))
    # A plain rectangle: one roof, both ends capped.
    assert ends_open(pieces([[1] * 12 for _ in range(7)])) == []
    # Two equal roofs in a row: the shared end stays open (the roof goes on).
    two = [("Peak30WE", "Zero", dict(X._NO_CAPS), (0, 0, 6, 7)),
           ("Peak30WE", "Zero", dict(X._NO_CAPS), (6, 0, 6, 7))]
    got = X._cap_open_ends(two)
    assert got[0][2]["cappedE"] is False and got[1][2]["cappedW"] is False
    assert got[0][2]["cappedW"] and got[1][2]["cappedE"]
    # A hip only on a square: on a rectangle buildroofs cuts the quad and its ends show
    # open (proof 4), so every single rectangle is a gable with both ends capped.
    for w in range(3, 13):
        for h in range(3, 13):
            for rx, ry in ((0, 0), (1, 0), (0, 1), (1, 1)):
                for t, _d, c, (bx, by, bw, bh) in X._roof_pieces([(rx, ry, w, h, dict(X._NO_CAPS))], True):
                    assert t != "Peak30Quad" or bw == bh, (w, h, t, bw, bh)
    hips = [t for rx in range(4) for ry in range(4)
            for t, *_ in X._roof_pieces([(rx, ry, 7, 7, dict(X._NO_CAPS))], True)]
    assert "Peak30Quad" in hips      # squares still get theirs


def _in_venv(check: str):
    args = [str(VENV_PY), "-I", str(Path(__file__).resolve()), check]
    proc = subprocess.run(args, cwd=str(KNOX), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr


needs_venv = (pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
              if pytest else (lambda f: f))


@needs_venv
def test_gable_caps_survive():
    _in_venv("check_caps")


@needs_venv
def test_roof_ends_capped():
    _in_venv("check_roof_ends_capped")


@needs_venv
def test_painted_walls_survive_a_neighbours_floor():
    _in_venv("check_painted_walls")


if __name__ == "__main__":
    globals()[sys.argv[1]]()
    print("ok", sys.argv[1])
