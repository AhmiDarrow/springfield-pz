"""Blender script: dump a Legend source mesh to .npz for rebind_legends.py.

    blender -b --python tools/legends_extract_mesh.py -- OUT_DIR a.fbx b.fbx ...

Writes OUT_DIR/<name>.npz with world-space vertices (Blender axes, Z up,
metres), triangles, and one UV and normal per vertex (vertices are split at
UV seams). The armature in the source file is ignored.

A mesh over MAX_TRIS triangles is decimated first. The game loads a .x mesh
with three vertices per triangle, and The Kept at 5,858 triangles (17,574
vertices) drew with holes while every mesh under 4,500 drew whole.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

MAX_TRIS = 5000

args = sys.argv[sys.argv.index("--") + 1:]
out_dir = Path(args[0])
out_dir.mkdir(parents=True, exist_ok=True)

for path in args[1:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=path)
    obj = next(o for o in bpy.data.objects if o.type == "MESH")
    count = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    if count > MAX_TRIS:
        bpy.context.view_layer.objects.active = obj
        for mod in list(obj.modifiers):
            obj.modifiers.remove(mod)
        dec = obj.modifiers.new("fit", "DECIMATE")
        dec.ratio = (MAX_TRIS - 50) / count
        bpy.ops.object.modifier_apply(modifier=dec.name)
    me = obj.data
    me.calc_loop_triangles()
    uv = me.uv_layers.active.data
    world = obj.matrix_world
    normal_m = world.to_3x3().inverted().transposed()
    key_to_index: dict = {}
    verts, uvs, normals, source = [], [], [], []
    tris = []
    for tri in me.loop_triangles:
        face = []
        for loop_index in tri.loops:
            loop = me.loops[loop_index]
            u, v = uv[loop_index].uv
            key = (loop.vertex_index, round(u, 5), round(v, 5))
            index = key_to_index.get(key)
            if index is None:
                index = len(verts)
                key_to_index[key] = index
                vert = me.vertices[loop.vertex_index]
                verts.append(tuple(world @ vert.co))
                normals.append(tuple((normal_m @ vert.normal).normalized()))
                uvs.append((u, v))
                source.append(loop.vertex_index)
            face.append(index)
        tris.append(face)
    name = Path(path).stem
    np.savez(out_dir / f"{name}.npz", verts=np.array(verts, dtype=np.float64),
             tris=np.array(tris, dtype=np.int32), uvs=np.array(uvs, dtype=np.float64),
             normals=np.array(normals, dtype=np.float64), source=np.array(source, dtype=np.int32))
    print(f"EXTRACT {name}: {len(verts)} verts, {len(tris)} tris")
