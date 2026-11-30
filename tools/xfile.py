"""Read the skinned mesh out of a DirectX text .x file (the game's own
body models) and write a new one that reuses the file's skeleton.

Matrices are kept exactly as the file stores them: 16 numbers, row-major,
row-vector convention (translation in the last row).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

NUM = re.compile(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?")


@dataclass
class Bone:
    name: str
    indices: np.ndarray
    weights: np.ndarray
    offset: np.ndarray          # 4x4, row-vector convention


@dataclass
class XMesh:
    text: str
    frame: str                  # name of the Frame that holds the mesh
    mesh_start: int             # offset of "Mesh <name> {"
    mesh_end: int               # offset just past the mesh's closing brace
    verts: np.ndarray
    faces: np.ndarray
    normals: np.ndarray
    uvs: np.ndarray
    bones: list[Bone] = field(default_factory=list)
    frames: dict = field(default_factory=dict)   # name -> (parent, local 4x4)

    def weights_matrix(self) -> tuple[list[str], np.ndarray]:
        names = [b.name for b in self.bones]
        w = np.zeros((len(self.verts), len(names)))
        for j, b in enumerate(self.bones):
            w[b.indices, j] = b.weights
        return names, w

    def bind_world(self) -> dict:
        """Bone name -> bind matrix in mesh space (inverse of the offset)."""
        return {b.name: np.linalg.inv(b.offset) for b in self.bones}


def _block_end(text: str, open_brace: int) -> int:
    depth = 0
    for i in range(open_brace, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
    raise ValueError("unbalanced braces")


def _numbers(s: str) -> list[float]:
    return [float(x) for x in NUM.findall(s)]


def _frames(text: str) -> dict:
    frames: dict = {}
    stack: list[tuple[str, int]] = []
    for m in re.finditer(r"\bFrame\s+(\w+)\s*\{|\{|\}", text[text.index("Frame "):]):
        pass
    start = text.index("\nFrame ")
    i = start
    token = re.compile(r"\bFrame\s+(\w+)\s*\{|\bFrameTransformMatrix\s*\{([^}]*)\}|\{|\}")
    depth = 0
    for m in token.finditer(text, start):
        if m.group(1):
            parent = stack[-1][0] if stack else None
            frames[m.group(1)] = [parent, np.eye(4)]
            depth += 1
            stack.append((m.group(1), depth))
        elif m.group(2) is not None:
            if stack:
                frames[stack[-1][0]][1] = np.array(_numbers(m.group(2))[:16]).reshape(4, 4)
        elif m.group(0) == "{":
            depth += 1
        else:
            if stack and stack[-1][1] == depth:
                stack.pop()
            depth -= 1
    return {k: (v[0], v[1]) for k, v in frames.items()}


def read(path) -> XMesh:
    text = open(path, encoding="latin-1").read()
    m = re.search(r"\n\s*Mesh\s+(\w*)\s*\{", text)
    mesh_start = m.start() + 1
    open_brace = m.end() - 1
    mesh_end = _block_end(text, open_brace)
    body = text[m.end():mesh_end - 1]
    # frame that owns the mesh
    owner = None
    for fm in re.finditer(r"\bFrame\s+(\w+)\s*\{", text[:mesh_start]):
        if _block_end(text, fm.end() - 1) >= mesh_end:
            owner = fm.group(1)

    first_sub = re.search(r"\b(MeshNormals|MeshMaterialList|MeshTextureCoords|XSkinMeshHeader|SkinWeights|VertexDuplicationIndices|DeclData|MeshVertexColors)\b", body)
    head = _numbers(body[:first_sub.start()])
    nv = int(head[0])
    verts = np.array(head[1:1 + nv * 3]).reshape(nv, 3)
    rest = head[1 + nv * 3:]
    nf = int(rest[0])
    faces = []
    p = 1
    for _ in range(nf):
        k = int(rest[p])
        idx = [int(x) for x in rest[p + 1:p + 1 + k]]
        p += 1 + k
        for t in range(1, k - 1):
            faces.append((idx[0], idx[t], idx[t + 1]))
    faces = np.array(faces, dtype=np.int64)

    def sub(name):
        sm = re.search(r"\b" + name + r"\b[^{]*\{", body)
        if not sm:
            return None
        end = _block_end(body, sm.end() - 1)
        return body[sm.end():end - 1]

    nb = sub("MeshNormals")
    normals = np.zeros((nv, 3))
    if nb:
        nn = _numbers(nb)
        cnt = int(nn[0])
        raw = np.array(nn[1:1 + cnt * 3]).reshape(cnt, 3)
        rest = nn[1 + cnt * 3:]
        nfa = int(rest[0])
        p = 1
        fi = 0
        # per-face normal indices follow the face layout; map back to vertices
        head_faces = _numbers(body[:first_sub.start()])[1 + nv * 3:]
        q = 1
        for _ in range(nfa):
            k = int(rest[p])
            nidx = [int(x) for x in rest[p + 1:p + 1 + k]]
            vk = int(head_faces[q])
            vidx = [int(x) for x in head_faces[q + 1:q + 1 + vk]]
            for a, b in zip(vidx, nidx):
                normals[a] = raw[b]
            p += 1 + k
            q += 1 + vk
            fi += 1
    tb = sub("MeshTextureCoords")
    uvs = np.zeros((nv, 2))
    if tb:
        tn = _numbers(tb)
        uvs = np.array(tn[1:1 + int(tn[0]) * 2]).reshape(-1, 2)

    bones = []
    for sm in re.finditer(r"\bSkinWeights\s*\{", body):
        end = _block_end(body, sm.end() - 1)
        blk = body[sm.end():end - 1]
        nm = re.search(r'"([^"]+)"', blk)
        nums = _numbers(blk[nm.end():])
        cnt = int(nums[0])
        idx = np.array(nums[1:1 + cnt], dtype=np.int64)
        wts = np.array(nums[1 + cnt:1 + 2 * cnt])
        off = np.array(nums[1 + 2 * cnt:1 + 2 * cnt + 16]).reshape(4, 4)
        bones.append(Bone(nm.group(1), idx, wts, off))
    return XMesh(text, owner, mesh_start, mesh_end, verts, faces, normals, uvs, bones, _frames(text))


def _f(x: float) -> str:
    return f"{x:.6f}"


def mesh_block(name: str, verts, faces, normals, uvs, bone_names, offsets, weights, material_block: str) -> str:
    """Text of a 'Mesh name { ... }' block. weights is (nverts, nbones)."""
    nv = len(verts)
    out = [f"Mesh {name} {{", f" {nv};"]
    out.append(",\n".join(" " + ";".join(_f(c) for c in v) + ";" for v in verts) + ";")
    out.append(f" {len(faces)};")
    face_lines = ",\n".join(f" 3;{a},{b},{c};" for a, b, c in faces) + ";"
    out.append(face_lines)
    out.append("")
    out.append(" MeshNormals {")
    out.append(f"  {nv};")
    out.append(",\n".join("  " + ";".join(_f(c) for c in n) + ";" for n in normals) + ";")
    out.append(f"  {len(faces)};")
    out.append(",\n".join(f"  3;{a},{b},{c};" for a, b, c in faces) + ";")
    out.append(" }")
    out.append("")
    out.append(material_block)
    out.append("")
    out.append(" MeshTextureCoords c1 {")
    out.append(f"  {nv};")
    out.append(",\n".join("  " + ";".join(_f(c) for c in t) + ";" for t in uvs) + ";")
    out.append(" }")
    out.append("")
    used = [j for j in range(len(bone_names)) if np.any(weights[:, j] > 0)]
    per_vertex = int((weights > 0).sum(axis=1).max())
    out.append(" XSkinMeshHeader {")
    out.append(f"  {per_vertex};")
    out.append(f"  {per_vertex * 3};")
    out.append(f"  {len(used)};")
    out.append(" }")
    for j in used:
        idx = np.nonzero(weights[:, j] > 0)[0]
        out.append("")
        out.append(" SkinWeights {")
        out.append(f'  "{bone_names[j]}";')
        out.append(f"  {len(idx)};")
        out.append(",\n".join(f"  {i}" for i in idx) + ";")
        out.append(",\n".join("  " + _f(weights[i, j]) for i in idx) + ";")
        out.append("  " + ",".join(_f(c) for c in offsets[j].reshape(-1)) + ";;")
        out.append(" }")
    out.append("}")
    return "\n".join(out)


def material_block(nfaces: int, texture: str) -> str:
    return "\n".join([
        " MeshMaterialList {",
        "  1;",
        f"  {nfaces};",
        ",\n".join("  0" for _ in range(nfaces)) + ";",
        "",
        "  Material {",
        "   1.000000;1.000000;1.000000;1.000000;;",
        "   0.000000;",
        "   0.000000;0.000000;0.000000;;",
        "   0.000000;0.000000;0.000000;;",
        "",
        "   TextureFilename {",
        f'    "{texture}";',
        "   }",
        "  }",
        " }",
    ])
