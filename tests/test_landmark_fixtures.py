"""Regression checks for the two camera views of Springfield landmarks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import make_cave_tiles as caves
import make_square_props as square
from springfield_viewpoint_models import Mesh
from stage_landmarks import stage_packs


def test_rock_walls_reach_the_ceiling():
    for site in ("cave", "mine"):
        for direction in ("w", "n", "nw", "se"):
            name = f"{site}_wall_{direction}"
            caves.draw(name)
            boxes = [box for box, _ in caves.BOXES[name]]
            assert boxes and all(b[2] == 0 and b[5] == caves.H for b in boxes)
            for axis in ("x" if "n" in direction else "", "y" if "w" in direction else ""):
                if axis:
                    i = 0 if axis == "x" else 1
                    intervals = sorted((b[i], b[i + 3]) for b in boxes)
                    edge = -0.5
                    for start, end in intervals:
                        assert start <= edge
                        edge = max(edge, end)
                    assert edge == 0.5


def test_viewpoint_height_and_decal_winding():
    mesh = Mesh()
    mesh.add_box(-0.1, -0.2, 0, 0.1, 0.2, 2.4)
    assert mesh.v[6] == (0.1, 0.2, 2.4)
    mesh.add_decal(
        [(-1, 0.21, 1), (1, 0.21, 1), (1, 0.21, 2), (-1, 0.21, 2)], [(0, 0), (1, 0), (1, 1), (0, 1)]
    )
    a, b, c, _ = [mesh.v[v - 1] for v, _ in mesh.faces[-1]]
    assert (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]) > 0
    for v, t in mesh.faces[-1]:
        assert mesh.vt[t - 1][0] == (mesh.v[v - 1][0] + 1) / 2


def test_landmark_pack_install(tmp_path):
    stage_packs(tmp_path)
    folders = tmp_path / "42/media/modelpacks"
    for pack in ("square", "caves", "mallsigns", "signs", "props"):
        folder = folders / ("springfield_" + pack)
        entries = dict(
            line.split("=", 1)
            for line in (folder / "pack.properties").read_text().splitlines()
            if "=" in line
        )
        bindings = {k[5:]: v.split(",")[0] for k, v in entries.items() if k.startswith("bind.")}
        assert bindings
        for model in set(bindings.values()):
            path = folder / entries["model." + model]
            lines = path.read_text().splitlines()
            vertices = [tuple(map(float, l.split()[1:])) for l in lines if l.startswith("v ")]
            assert min(z for x, y, z in vertices) >= 0, model
            if pack == "mallsigns":
                assert max(z for x, y, z in vertices) > 1, model
            mtl = folder / next(l.split()[1] for l in lines if l.startswith("mtllib "))
            assert (
                folder / next(l.split()[1] for l in mtl.read_text().splitlines() if l.startswith("map_Kd "))
            ).is_file()
        if pack == "square":
            assert bindings["square_sgf_01_0"] == "square_ledge_high"
            assert bindings["square_sgf_01_10"] == "square_flag_bare"
            for name in square.FIXTURES:
                assert bindings[square.name(name)] == "square_" + name
    for pack in (square, caves):
        raw = (tmp_path / "common/media/texturepacks" / (pack.PACK_NAME + ".pack")).read_bytes()
        assert raw[16 : 16 + len(pack.SHEET)] == pack.SHEET.encode()
