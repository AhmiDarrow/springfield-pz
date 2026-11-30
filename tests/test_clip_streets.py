"""tools/clip_streets.py: streets end at the map's cells; streets inside are not touched."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import clip_streets as cs  # noqa: E402


def street(name, points):
    body = "".join(f'            <point x="{x:.1f}" y="{y:.1f}"/>\n' for x, y in points)
    return (f'    <street name="{name}" width="6">\n        <points>\n{body}'
            f'        </points>\n    </street>\n')


INSIDE = street("In", [(10, 10), (200, 10), (300, 10)])                    # cells 0,0 and 1,0
OUTSIDE = street("Out", [(600, 10), (700, 10)])                            # cell 2,0: no lots
LEAVES = street("Back", [(10, 20), (100, 20), (600, 20), (300, 20), (280, 20), (700, 20), (20, 20)])


def test_clip():
    text = '<streets version="1">\n' + INSIDE + OUTSIDE + LEAVES + "</streets>\n"
    new, points, streets = cs.clip(text, {(0, 0), (1, 0)})
    want = ('<streets version="1">\n' + INSIDE + street("Back", [(10, 20), (100, 20)])
            + street("Back", [(300, 20), (280, 20)]) + "</streets>\n")
    assert new == want
    assert (points, streets) == (2 + 3, 1)       # Out's two; Back's two outside and its lone last point
    assert cs.clip(new, {(0, 0), (1, 0)}) == (new, 0, 0)


def test_check_and_write(tmp_path):
    lots, backup = tmp_path / "lots", tmp_path / "backup"
    lots.mkdir()
    (lots / "0_0.lotheader").write_bytes(b"")
    text = '<streets version="1">\n' + INSIDE + OUTSIDE + "</streets>\n"
    (lots / "streets.xml").write_text(text, encoding="utf-8", newline="")
    assert cs.main([str(lots)]) == 1 and not backup.exists()
    assert cs.main([str(lots), "--write", "--backup", str(backup)]) == 0
    assert (backup / "streets.xml").read_text(encoding="utf-8") == text
    assert (lots / "streets.xml").read_text(encoding="utf-8") == (
        '<streets version="1">\n' + street("In", [(10, 10), (200, 10)]) + "</streets>\n")
    assert cs.main([str(lots)]) == 0
