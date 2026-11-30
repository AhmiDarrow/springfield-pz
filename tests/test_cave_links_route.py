"""add_cave_links' tunnel routes stay inside allowed() for the current tools/metro_region.json.

allowed() skips forbidden tiles without a word (the carve and raster code just
leave them out), so a forbidden row across a route cuts the tunnel in two. This
walks each mouth's anchor chain (the straight legs and the wandered path, which
falls back to the straight line) tile by tile through allowed(). The mouth
start is the stair column the build picks, a few tiles off the room centre, so
each straight leg is also checked a few tiles either side.

No lots are read: only the anchor chain and wander() are used.

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_cave_links_route.py
    py -3 -I tests/test_cave_links_route.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
SIDE = 256


def _load():
    if str(TOOLS) not in sys.path:
        sys.path.insert(0, str(TOOLS))
    import add_cave_links as acl
    return acl


def _line(a, b):
    (x0, y0), (x1, y1) = a, b
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1):
        yield round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n)


def _bad_on_chain(acl, name, start, spread=6):
    chain = acl.anchors_for(name, start)
    bad = []
    for a, b in zip(chain, chain[1:]):
        for dx in range(-spread, spread + 1):
            for x, y in _line((a[0] + dx, a[1]), (b[0] + dx, b[1])):
                if not acl.allowed(x, y):
                    bad.append((x, y))
        for x, y in acl.wander(a[0], a[1], b[0], b[1], seed=100):
            if not acl.allowed(int(round(x)), int(round(y))):
                bad.append((round(x), round(y)))
    return chain, bad


def test_caverns_route_allowed():
    acl = _load()
    mx, my = acl.leg.CAVERNS_MOUTH
    assert acl.CAVERNS_CELL == (mx // SIDE, my // SIDE)
    cav = acl.CAVERNS_BOX_CELLS
    assert cav[0] <= mx // SIDE <= cav[2] and cav[1] <= my // SIDE <= cav[3], \
        f"Caverns mouth {mx},{my} is outside the Caverns box cells {cav}"
    chain, bad = _bad_on_chain(acl, "caverns", (mx, my + 3))
    assert chain[1][1] > my, f"bend y {chain[1][1]} is not south of the mouth {my}"
    assert acl.CITY_CELLS[1] <= chain[1][1] // SIDE, "the bend is not in the city"
    assert not bad, (f"caverns chain {chain}: {len(bad)} tiles outside allowed(), "
                     f"e.g. {bad[:3]} (cell rows {sorted({y // SIDE for _, y in bad})})")
    print(f"ok  caverns route {chain} inside allowed() "
          f"(box cells {cav}, strip to row {acl.CAVERNS_CELLS[3]})")


def test_city_mouth_routes_allowed():
    acl = _load()
    for name, _room, cx, cy in acl.MOUTHS:
        if name == "caverns":
            continue
        # Room centre of the mouth cell; the real stair is inside that cell.
        start = (cx * SIDE + 128, cy * SIDE + 128)
        chain, bad = _bad_on_chain(acl, name, start, spread=0)
        assert not bad, f"{name} chain {chain}: {len(bad)} tiles outside allowed(), e.g. {bad[:3]}"
    print("ok  city mouth routes inside allowed()")


def test_old_map_strip_is_empty():
    """On the old stitched map the Caverns box touched the city: no strip added."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPRINGFIELD_")}
    env["SPRINGFIELD_METRO_JSON"] = str(REPO / "output" / "metro" / "_no_such_region.json")
    code = ("import sys; sys.path.insert(0, %r); import add_cave_links as a; "
            "print(a.CAVERNS_BOX_CELLS == a.CAVERNS_CELLS, a.CAVERNS_BEND_Y)" % str(TOOLS))
    out = subprocess.run([sys.executable, "-I", "-c", code], env=env, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["True", "40100"], out.stdout
    print("ok  old map: Caverns cells unchanged, bend y 40100")


if __name__ == "__main__":
    test_caverns_route_allowed()
    test_city_mouth_routes_allowed()
    test_old_map_strip_is_empty()
    sys.exit(0)
