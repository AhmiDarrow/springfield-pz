"""metro_remap's booth rules (Map to Map Bus review_stops) on a made-up street.

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_metro_remap_booth.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import metro_remap as mr  # noqa: E402


def street():
    """Rows y < 0 grass, y 0 sidewalk with a kerb line, y >= 1 road (an east-west street)."""
    g = {}
    for x in range(-20, 21):
        for y in range(-10, 11):
            kind = "open" if y < 0 else "walk" if y == 0 else "road"
            g[(x, y)] = (kind, {"curb"} if y == 0 else set())
    return g


def test_booth_on_the_sidewalk_bay_on_the_road():
    g = street()
    # S-facing booth rows y -1..0, kerb y 0, bay y 1..2, lane beyond y 3: a good site.
    assert mr.score_site(g, 0, 2, 0, -1, "S") is not None
    # Booth standing in the road: refused.
    assert mr.score_site(g, 0, 2, 0, 1, "S") is None
    # A bay on the grass behind the sidewalk scores far worse than one on the road.
    on_road = mr.score_site(g, 0, 2, 0, -1, "S")
    in_field = mr.score_site(g, 0, 2, 0, -5, "S")
    assert in_field is not None and in_field > on_road + 20


def test_buildings_and_trees_block_a_booth():
    g = street()
    g[(1, -1)] = ("building", set())
    assert mr.score_site(g, 0, 2, 0, -1, "S") is None
    g = street()
    g[(1, 0)] = ("blocked", set())
    assert mr.score_site(g, 0, 2, 0, -1, "S") is None
