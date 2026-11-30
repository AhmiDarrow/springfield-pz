"""Streets of the map's streets.xml, in live world tiles.

The map folder is SPRINGFIELD_LOTS (tools/lots_target.py; required on the metro map).
The metro rebuild sets it to output/metro/Springfield, Missouri/media/maps/Springfield,
Missouri, whose streets.xml
place_metro.py has already shifted into the live frame. A path argument overrides it.

    py -3 -I assets/legends/alife_sites/streets.py [streets.xml]
"""
import math
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[3] / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import lots_target  # noqa: E402

STREET = re.compile(r'<street name="([^"]*)" width="(\d+)">\s*<points>(.*?)</points>', re.S)
POINT = re.compile(r'x="(-?[\d.]+)" y="(-?[\d.]+)"')


def streets_path(override=None) -> Path:
    if override:
        return Path(override)
    return lots_target.lots_dir() / "streets.xml"


def load(path=None):
    """[(name, width, [(x, y), ...])] in live world tiles."""
    text = streets_path(path).read_text(encoding="utf-8")
    out = []
    for name, w, pts in STREET.findall(text):
        out.append((name, int(w), [(float(a), float(b)) for a, b in POINT.findall(pts)]))
    return out


def segs(streets):
    for name, w, pts in streets:
        for i in range(len(pts) - 1):
            yield name, w, pts[i], pts[i + 1]


def dist_pt_seg(p, a, b):
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    u = 0 if l2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / l2))
    cx, cy = ax + u * dx, ay + u * dy
    return math.hypot(px - cx, py - cy), (cx, cy)


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else None
    print(f"{len(load(arg))} streets in {streets_path(arg)}")
