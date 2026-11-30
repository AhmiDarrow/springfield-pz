"""The sites later features lay whole, as rectangles the metro build keeps clear.

    py -3 -I tools/feature_sites.py           write output/metro/keep_clear.json and say what is in it

The mall (build_mall.OUTLINE_RECTS) and the lake sites (tools/lake_*.json) used to
take down the generated buildings standing where they go, after the build: the
patchwork the metro rebuild does away with. Instead the build is told where they will
be (knoxbuild setting keep_clear) and places nothing there; build_mall and
add_lake_resort then find their ground empty, and stop if it is not.

Everything here is read from the features' own fixed geometry (no map is needed), in
world tiles, then moved into the KnoxMap project's frame (world - region_world x0, y0)
and written as [x0, y0, x1, y1], ends exclusive. Each piece has a margin: a building's
walls stand one square past its rooms, and the mall cleared two squares round itself.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
OUT = ROOT / "output" / "metro" / "keep_clear.json"
LIB_INDEX = ROOT / "output" / "vanilla_library" / "index.json"
MALL_MARGIN = 3        # build_mall cleared its footprint, the walls past it and two squares round
BUILDING_MARGIN = 6    # a vanilla lot's porch, walls and the yard it brings
PIECE_MARGIN = 2       # surfaces, campsites, beach, props


def mall_rects() -> list[tuple[int, int, int, int]]:
    """build_mall.OUTLINE_RECTS (world, inclusive), read from its source: importing the
    tool would need the lots it writes to."""
    tree = ast.parse((TOOLS / "build_mall.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "OUTLINE_RECTS" for t in node.targets):
            rects = ast.literal_eval(node.value)
            m = MALL_MARGIN
            return [(x0 - m, y0 - m, x1 + 1 + m, y1 + 1 + m) for x0, y0, x1, y1 in rects]
    raise SystemExit("build_mall.py has no OUTLINE_RECTS")


def lake_rects(site: dict, lots: dict) -> list[tuple[int, int, int, int]]:
    ax, ay = site["anchor"]
    out = []

    def box(x, y, w, h, m):
        out.append((ax + x - m, ay + y - m, ax + x + w + m, ay + y + h + m))

    def lot(entry):
        if entry not in lots:
            raise SystemExit(f"{site.get('name')}: library entry {entry} is not in {LIB_INDEX}")
        return lots[entry]

    for b in site.get("buildings", []):
        w, h = lot(b["entry"])
        box(b["at"][0], b["at"][1], w, h, BUILDING_MARGIN)
    for row in site.get("rows", []):
        for i, entry in enumerate(row["entries"]):
            w, h = lot(entry)
            x = row["x0"] + i * row["pitch"]
            box(x, row["line"] - h, w, 2 * h, BUILDING_MARGIN)       # either side of its line
    for s in site.get("surfaces", []):
        box(*(s.get("rect") or s["loop"]), PIECE_MARGIN)     # a loop road: its whole ring box
    for key in ("campsites", "beach"):
        if site.get(key):
            box(*site[key]["rect"], PIECE_MARGIN)
    for pr in site.get("piers", []):
        box(pr["root"][0], pr["root"][1], 1, 1, BUILDING_MARGIN)       # the landing; the pier is on water
    for pr in site.get("props", []):
        box(pr["at"][0], pr["at"][1], 1, 1, PIECE_MARGIN + 2)
    pads = site.get("rv_pads")
    if pads:
        loop = next((s for s in site.get("surfaces", []) if s["name"] == pads["loop"]), None)
        if loop is None:
            raise SystemExit(f"{site.get('name')}: rv_pads loop '{pads['loop']}' is not a surface")
        box(*(loop.get("rect") or loop["loop"]), pads["length"] + PIECE_MARGIN)
    return out


def sites() -> dict[str, list]:
    index = json.loads(LIB_INDEX.read_text(encoding="utf-8"))
    lots = {e["id"]: tuple(e["lot"]) for e in index}
    out = {"mall": mall_rects()}
    for path in sorted(TOOLS.glob("lake_*.json")):
        site = json.loads(path.read_text(encoding="utf-8"))
        out[site.get("name") or path.stem] = lake_rects(site, lots)
    return out


def main() -> int:
    sys.path.insert(0, str(TOOLS))
    spec = json.loads((TOOLS / "metro_region.json").read_text(encoding="utf-8"))
    ox, oy = spec["region_world"][0], spec["region_world"][1]
    all_rects = []
    for name, rects in sites().items():
        print(f"{name}: {len(rects)} rectangles")
        all_rects += [[x0 - ox, y0 - oy, x1 - ox, y1 - oy] for x0, y0, x1, y1 in rects]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(all_rects), encoding="utf-8")
    print(f"wrote {len(all_rects)} rectangles (project tiles) to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
