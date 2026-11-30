"""Test tools/place_metro.py on a tiny fake project (2 x 2 lot cells).

Run with the KnoxMap Python (shapely, PIL), from anywhere:

    <knox python> tools/test_place_metro.py

The fake project is made in a temporary folder; the placed copy goes to
output/metro/_place_test (inside the guard) and is deleted afterwards.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place_metro as pm  # noqa: E402

CELLS = (100, 120, 102, 122)                       # cx0, cy0, cx1, cy1
WORLD = (100 * 256, 120 * 256, 102 * 256, 122 * 256)
DX, DY = WORLD[0], WORLD[1]
TEST_ROOT = pm.METRO_ROOT / "_place_test"
DEST = TEST_ROOT / "Springfield, Missouri" / "media" / "maps" / "Springfield, Missouri"
# The shipped mod's map.info (SpringfieldMO common/media/maps/Springfield, Missouri),
# byte for byte, LF endings.
SHIPPED_MAP_INFO = (
    b"title=Springfield, MO\nfixed2x=true\n"
    b"description=Springfield, Missouri, one meter a tile. Map data (c) "
    b"OpenStreetMap contributors (ODbL).\n"
    b"zoomX=51740\nzoomY=47543\nzoomS=14\n")


def make_project(root: Path, origin=(0, 0)) -> Path:
    from PIL import Image

    p = root / "SpringfieldMetro"
    (p / "lots").mkdir(parents=True)
    for x in range(2):
        for y in range(2):
            (p / "lots" / f"{x}_{y}.lotheader").write_bytes(f"H{x}{y}".encode() * 7)
            (p / "lots" / f"world_{x}_{y}.lotpack").write_bytes(f"P{x}{y}".encode() * 11)
            (p / "lots" / f"chunkdata_{x}_{y}.bin").write_bytes(f"C{x}{y}".encode() * 3)
    (p / "placement.json").write_text(json.dumps({"cell_x": 0, "cell_y": 0, "standalone": True}))
    (p / "SpringfieldMetro.pzw").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<world>\n'
        f' <worldOrigin origin="{origin[0]},{origin[1]}"/>\n'
        ' <cell x="0" y="0">\n'
        '  <object group="ParkingStall" x="5" y="6" level="0" width="3" height="5"/>\n'
        ' </cell>\n <cell x="1" y="1">\n'
        '  <object type="TownZone" name="Nixa!" x="10" y="20" level="0" width="40" height="30"/>\n'
        ' </cell>\n</world>\n', encoding="utf-8")
    # Three features: inside cell 0,0; inside cell 1,1; one whose first point is
    # in cell 0,0 near its edge. Each named so they can be found again.
    def feat(name, pts):
        rows = "\n".join(f'     <point x="{x}" y="{y}"/>' for x, y in pts)
        return (f"  <feature>\n   <geometry type=\"Polygon\">\n    <coordinates>\n{rows}\n"
                f"    </coordinates>\n   </geometry>\n   <properties>\n"
                f'    <property name="name" value="{name}"/>\n   </properties>\n  </feature>')
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<world version="1.0">',
           ' <cell x="0" y="0">',
           feat("a", [(10, 10), (40, 10), (40, 40), (10, 40)]),
           feat("c", [(290, 280), (320, 280), (320, 310), (290, 310)]),
           ' </cell>', ' <cell x="1" y="1">',
           feat("b", [(5, 5), (25, 5), (25, 25), (5, 25)]),
           ' </cell>', '</world>']
    (p / "worldmap.xml").write_text("\n".join(xml) + "\n", encoding="utf-8")
    (p / "streets.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<streets version="1">\n'
        '    <street name="Main" width="6">\n        <points>\n'
        '            <point x="12.0" y="34.0"/>\n            <point x="500.5" y="300.0"/>\n'
        '        </points>\n    </street>\n</streets>\n', encoding="utf-8")
    (p / "worldmap-annotations.lua").write_text(
        'return function(mapUI)\n\tlocal symbol\n'
        '\tsymbol = symbolsAPI:addUntranslatedText("Nixa High School", "text-building", 403, 361)\n'
        '\tsymbol = symbolsAPI:addUntranslatedText("Map data (c) OpenStreetMap", "text-note", 7, 8)\n'
        'end\n', encoding="utf-8")
    Image.new("RGB", (512, 512), (40, 90, 40)).save(p / "SpringfieldMetro_preview.png")
    return p


def make_region(root: Path, cells=CELLS, canvas=None, name="metro_region.json") -> Path:
    path = root / name
    data = {"region_cells": list(cells), "region_world": [c * 256 for c in cells]}
    if canvas:
        data["knoxmap_canvas"] = list(canvas)
    path.write_text(json.dumps(data))
    return path


def world_points(xml_path: Path) -> dict[str, list[tuple[float, float]]]:
    out = {}
    for cell in ET.parse(xml_path).getroot().iter("cell"):
        cx, cy = int(cell.get("x")) * 300, int(cell.get("y")) * 300
        for f in cell.iter("feature"):
            name = next(p.get("value") for p in f.iter("property") if p.get("name") == "name")
            out[name] = [(cx + float(p.get("x")), cy + float(p.get("y"))) for p in f.iter("point")]
    return out


def expect_refused(fn, what: str) -> None:
    try:
        fn()
    except pm.Refused as exc:
        print(f"ok  refused {what}: {str(exc)[:110]}")
        return
    raise AssertionError(f"not refused: {what}")


def main() -> int:
    shutil.rmtree(TEST_ROOT, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp())
    try:
        project = make_project(tmp)
        region = make_region(tmp)
        info_src = tmp / "map.info"
        info_src.write_text("title=Springfield, MO\nfixed2x=true\ndescription=Desc here.\n"
                            "zoomX=51740\nzoomY=47543\nzoomS=14\n", encoding="utf-8")
        report = pm.place(project, region, DEST, map_info=info_src)
        print(json.dumps(report))

        # 1. Lots renamed X_Y -> (X+100)_(Y+120), bytes unchanged.
        for x in range(2):
            for y in range(2):
                for src, dst in ((f"{x}_{y}.lotheader", f"{x + 100}_{y + 120}.lotheader"),
                                 (f"world_{x}_{y}.lotpack", f"world_{x + 100}_{y + 120}.lotpack"),
                                 (f"chunkdata_{x}_{y}.bin", f"chunkdata_{x + 100}_{y + 120}.bin")):
                    assert (DEST / dst).read_bytes() == (project / "lots" / src).read_bytes(), dst
        names = sorted(f.name for f in DEST.iterdir() if pm.LOT_FILE.match(f.name))
        assert len(names) == 12 and not (DEST / "0_0.lotheader").exists(), names
        print("ok  lots renamed:", ", ".join(n for n in names if n.endswith(".lotheader")))

        # 2. Paper map: every point moved by exactly (DX, DY), re-filed by cell.
        before, after = world_points(project / "worldmap.xml"), world_points(DEST / "worldmap.xml")
        for name, pts in before.items():
            assert after[name] == [(x + DX, y + DY) for x, y in pts], name
        cells = sorted((c.get("x"), c.get("y")) for c in ET.parse(DEST / "worldmap.xml").getroot().iter("cell"))
        print("ok  worldmap shifted; cells", cells)
        sys.path.insert(0, str(pm.KNOX))
        from knoxbuild.worldmap_bin import read_bin
        bin_cells = sorted(read_bin(str(DEST / "worldmap.xml.bin")))
        assert bin_cells and all(100 <= x < 102 and 120 <= y < 122 for x, y in bin_cells), bin_cells
        print("ok  worldmap.xml.bin cells", bin_cells, "features", report["worldmap_bin_features"])

        # 3. Streets, annotations, objects.
        pts = re.findall(r'<point x="([\d.]+)" y="([\d.]+)"/>', (DEST / "streets.xml").read_text())
        assert pts == [(f"{12 + DX:.1f}", f"{34 + DY:.1f}"), (f"{500.5 + DX:.1f}", f"{300 + DY:.1f}")], pts
        print("ok  streets", pts)
        ann = (DEST / "worldmap-annotations.lua").read_text()
        assert f'"text-building", {403 + DX}, {361 + DY})' in ann, ann
        assert f'"text-note", {7 + DX}, {8 + DY})' in ann, ann   # the paper-map credit stays, moved
        print("ok  annotations shifted (credit line kept)")
        obj = (DEST / "objects.lua").read_text()
        assert f'type = "ParkingStall", x = {5 + DX}, y = {6 + DY}, z = 0, width = 3, height = 5' in obj, obj
        assert f'name = "Nixa", type = "TownZone", x = {300 + 10 + DX}, y = {300 + 20 + DY}' in obj, obj
        print("ok  objects.lua absolute")

        # 4. map.info and the spawn picture.
        info = (DEST / "map.info").read_bytes().decode()
        assert info == ("title=Springfield, MO\nfixed2x=true\n"
                        "description=Desc here.\nzoomX=51740\nzoomY=47543\nzoomS=14\n"), info
        assert "lots=" not in info
        print("ok  map.info (title Springfield, MO; no lots= line; LF)")
        # The shipped map.info's bytes are pinned here, so the check runs whether or not
        # the main checkout's work copy (place_metro's default source) still exists.
        pm.write_map_info(DEST, tmp / "no_such_map.info")          # FALLBACK_INFO
        assert (DEST / "map.info").read_bytes() == SHIPPED_MAP_INFO, (DEST / "map.info").read_bytes()
        print("ok  map.info from the fallback is byte-identical to the shipped one")
        if pm.MAIN_MAP_INFO.is_file():   # the main checkout's work copy, read only
            pm.write_map_info(DEST, pm.MAIN_MAP_INFO)
            assert (DEST / "map.info").read_bytes() == SHIPPED_MAP_INFO, (DEST / "map.info").read_bytes()
            print("ok  map.info from", pm.MAIN_MAP_INFO, "is byte-identical to the shipped one")
        else:
            print("note", pm.MAIN_MAP_INFO, "is absent; place_metro uses its fallback (checked above)")
        assert pm.DEST.parts[-3:] == ("media", "maps", "Springfield, Missouri"), pm.DEST
        print("ok  default dest", pm.DEST)
        with zipfile.ZipFile(DEST / "spawnSelectImagePyramid.zip") as z:
            text = z.read("pyramid.txt").decode()
            assert f"bounds={DX} {DY} {DX + 512} {DY + 512}" in text, text
            assert "0/tile0x0.png" in z.namelist()
        print("ok  pyramid", text.splitlines()[1])

        # 5. Refusals.
        expect_refused(lambda: pm.place(project, region, DEST, map_info=info_src),
                       "lots already there without --replace")
        report2 = pm.place(project, region, DEST, replace=True, map_info=info_src)
        assert report2["cells"] == 4
        print("ok  --replace places again")
        expect_refused(lambda: pm.place(project, region, pm.MAIN / "output" / "x",
                                        map_info=info_src), "a dest outside output/metro")
        expect_refused(lambda: pm.guard(pm.METRO_ROOT / ".." / "evil.txt"), "a .. escape")
        small = make_region(tmp / "small" if (tmp / "small").mkdir() is None else tmp,
                            (100, 120, 101, 121))
        expect_refused(lambda: pm.place(project, small, DEST, replace=True, map_info=info_src),
                       "a lot outside region_cells")
        # A 300-tile KnoxMap canvas compiles 2 x 2 lot cells: a 2 x 2 region takes
        # them all (edge cell included), a 1 x 1 region is refused up front.
        fits = make_region(tmp, CELLS, canvas=(300, 300), name="fits.json")
        assert pm.place(project, fits, DEST, replace=True, map_info=info_src)["cells"] == 4
        print("ok  region_cells covering knoxmap_canvas: every compiled cell placed")
        narrow = make_region(tmp, (100, 120, 101, 121), canvas=(300, 300), name="narrow.json")
        expect_refused(lambda: pm.load_region(narrow), "region_cells narrower than knoxmap_canvas")
        # The real sizes, read from tools/metro_region.json (never hard-coded): its
        # knoxmap_canvas compiles lots 0..nx-1 x 0..ny-1, which must land on the
        # region's first and last lot cells.
        real = json.loads(pm.REGION.read_text(encoding="utf-8"))
        kw, kh = (int(v) for v in real["knoxmap_canvas"])
        rc = [int(v) for v in real["region_cells"]]
        nx, ny = -(-kw // 256), -(-kh // 256)
        edge = tmp / "edge" / "lots"
        edge.mkdir(parents=True)
        for x, y in ((0, 0), (nx - 1, 0), (0, ny - 1), (nx - 1, ny - 1)):
            (edge / f"{x}_{y}.lotheader").write_bytes(b"h")
            (edge / f"world_{x}_{y}.lotpack").write_bytes(b"p")
        wide = pm.load_region(make_region(tmp, rc, canvas=(kw, kh), name="wide.json"))
        names = sorted(n for _f, n in pm.plan_lots(edge, wide) if n.endswith(".lotheader"))
        want = sorted(f"{rc[0] + x}_{rc[1] + y}.lotheader"
                      for x, y in ((0, 0), (nx - 1, 0), (0, ny - 1), (nx - 1, ny - 1)))
        assert names == want, (names, want)
        assert (rc[0] + nx, rc[1] + ny) == (rc[2], rc[3]), ("region_cells is not exactly the canvas", rc, nx, ny)
        print(f"ok  real region {rc}, canvas {kw}x{kh} = {nx}x{ny} lots: edge lots land at {want}")
        narrower = make_region(tmp, (rc[0], rc[1], rc[2] - 1, rc[3]), canvas=(kw, kh), name="old.json")
        expect_refused(lambda: pm.load_region(narrower), "a region one cell narrower than the real canvas")
        loaded = pm.load_region(pm.REGION)
        print("ok  the real metro_region.json loads, region_cells", loaded["cells"])
        bad = tmp / "bad"
        bad.mkdir()
        moved = make_project(bad, origin=(1, 0))
        expect_refused(lambda: pm.place(moved, region, DEST, replace=True, map_info=info_src),
                       "a project not at worldOrigin 0,0")
        print("ALL OK")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(TEST_ROOT, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
