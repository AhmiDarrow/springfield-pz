"""Blender script: dump a loot .glb to arrays and a texture for make_legend_loot.py.

    blender -b --python tools/loot_extract_mesh.py -- OUT_DIR a.glb b.glb ...

Writes OUT_DIR/<name>.npz (vertices in Blender axes, Z up; triangles; one UV
and normal per vertex, split at UV seams) and OUT_DIR/<name>.png, the base
colour texture scaled to 256.
"""
import sys
from pathlib import Path

import bpy
import numpy as np

TEXTURE = 256
MAX_TRIS = 1400     # a world item is small on screen; the source meshes are about 3,000
args = sys.argv[sys.argv.index("--") + 1:]
out_dir = Path(args[0])
out_dir.mkdir(parents=True, exist_ok=True)

for path in args[1:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    count = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    if count > MAX_TRIS:
        dec = obj.modifiers.new("fit", "DECIMATE")
        dec.ratio = MAX_TRIS / count
        bpy.ops.object.modifier_apply(modifier=dec.name)
    me = obj.data
    me.calc_loop_triangles()
    uv = me.uv_layers.active.data
    world = obj.matrix_world
    normal_m = world.to_3x3().inverted().transposed()
    index_of: dict = {}
    verts, uvs, normals, tris = [], [], [], []
    for tri in me.loop_triangles:
        face = []
        for li in tri.loops:
            loop = me.loops[li]
            u, v = uv[li].uv
            key = (loop.vertex_index, round(u, 5), round(v, 5))
            i = index_of.get(key)
            if i is None:
                i = len(verts)
                index_of[key] = i
                vert = me.vertices[loop.vertex_index]
                verts.append(tuple(world @ vert.co))
                normals.append(tuple((normal_m @ vert.normal).normalized()))
                uvs.append((u, v))
            face.append(i)
        tris.append(face)
    name = Path(path).stem
    np.savez(out_dir / f"{name}.npz", verts=np.array(verts), tris=np.array(tris, dtype=np.int32),
             uvs=np.array(uvs), normals=np.array(normals))
    image = None
    for mat in me.materials:
        if mat and mat.use_nodes:
            for node in mat.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image is not None:
                    image = node.image
                    break
        if image:
            break
    if image:
        image.scale(TEXTURE, TEXTURE)
        image.filepath_raw = str(out_dir / f"{name}.png")
        image.file_format = "PNG"
        image.save()
    print(f"EXTRACT {name}: {len(verts)} verts, {len(tris)} tris, texture {'yes' if image else 'NO'}")
