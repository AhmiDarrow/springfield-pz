"""Bind the Local Legends meshes to the game's own skeletons.

    python tools/rebind_legends.py            # write the eight .x models
    python tools/rebind_legends.py --check    # report only
    python tools/rebind_legends.py --preview DIR   # also write posed pictures

Why: the game skins a clothing or animal mesh with the bone offset matrices
stored in the mesh file, against bone transforms animated on the vanilla
skeleton. The first Legend files were FBX exports bound to a rebuilt copy
of the skeleton (mirrored, different bone axes, plus an armature node the
game reads as a second root bone), so every vertex was thrown off and the
animation player failed with "parentBone is null".

Each output is a DirectX text .x file made from a vanilla body file
(MaleBody.x, FarmPig_BoarBody.x, DeerStag.x): the skeleton and offset
matrices are copied from it unchanged and only the mesh block is replaced.
Skin weights are carried over from the vanilla body's surface, so the
Legends bend where the vanilla bodies bend.

Sources: assets/legends/src_fbx/<Name>.fbx (geometry and UVs only; read
with Blender through tools/legends_extract_mesh.py, cached in
output/legends_src/).
"""
from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import xfile  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC_FBX = ROOT / "assets" / "legends" / "src_fbx"
CACHE = ROOT / "output" / "legends_src"
OUT = ROOT / "assets" / "legends" / "map_bundle" / "common" / "media" / "models_X" / "Skinned" / "Legends"
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
MAX_INFLUENCES = 4      # the game keeps the first four weights of a vertex


# ---------------------------------------------------------------- geometry

def smoothstep(a: float, b: float, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def rot_matrix(axis: int, angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    m = np.eye(3)
    i, j = [(1, 2), (2, 0), (0, 1)][axis]
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


def bend(mesh: dict, mask, pivot, axis: int, angle: float) -> None:
    """Rotate the masked part (0..1 per vertex) about an axis through pivot.
    Partly masked vertices get a partial angle, so the joint stays smooth."""
    v, n = mesh["verts"], mesh["normals"]
    pivot = np.asarray(pivot, dtype=float)
    for level in np.unique(np.round(mask, 2)):
        if level <= 0:
            continue
        sel = np.round(mask, 2) == level
        r = rot_matrix(axis, angle * level)
        v[sel] = (v[sel] - pivot) @ r.T + pivot
        n[sel] = n[sel] @ r.T


def scale_about(mesh: dict, factors, origin=(0, 0, 0)) -> None:
    f = np.asarray(factors, dtype=float)
    o = np.asarray(origin, dtype=float)
    mesh["verts"] = (mesh["verts"] - o) * f + o
    n = mesh["normals"] / f
    mesh["normals"] = n / np.linalg.norm(n, axis=1, keepdims=True)


def feet(mesh: dict, front: bool) -> np.ndarray:
    """Centre of the ground contact of the front or hind feet (animal
    meshes: x across, y along with the head at -y, z up)."""
    v = mesh["verts"]
    low = v[v[:, 2] < 0.04 * v[:, 2].max() + 0.01]
    mid = (low[:, 1].min() + low[:, 1].max()) / 2
    part = low[low[:, 1] < mid] if front else low[low[:, 1] >= mid]
    return part.mean(axis=0)


# ------------------------------------------------------------ preparation
# Every prep leaves the mesh in "body space": x across (the body's left at
# +x), y front to back (front at -y), z up, in the units of the vanilla
# body file. That is the vanilla .x mesh space with y and z swapped.

def prep_plain(mesh: dict, tpl) -> None:
    pass


def prep_scaled(divisor: float):
    def run(mesh: dict, tpl) -> None:
        # The first export baked the creature's size into the mesh. A body
        # worn by a zombie has to fit the standard skeleton.
        scale_about(mesh, (1 / divisor,) * 3)
    return run


def prep_ratman(mesh: dict, tpl) -> None:
    scale_about(mesh, (1 / 0.72,) * 3)
    v = mesh["verts"]
    # Arms hang about 35 degrees below the T-pose the skeleton is bound in.
    for side in (1, -1):
        pivot = (0.12 * side, 0.02, 0.775)
        along = v[:, 0] * side
        mask = smoothstep(0.10, 0.19, along) * (v[:, 2] > 0.30)
        bend(mesh, mask, pivot, 1, math.radians(-33.0) * side)


def prep_gowrow(mesh: dict, tpl) -> None:
    # A lizard lying along y (snout at -y). The crawler zombie's skeleton is
    # bound standing, so stand the lizard up: snout to the top, belly to the
    # front. Front legs land on the shoulders, hind legs on the thighs.
    v, n = mesh["verts"], mesh["normals"]
    front_y = feet(mesh, True)[1]
    s = 0.85
    shoulder_z = 0.768
    new_v = np.stack([v[:, 0] * s, (v[:, 2] - 0.06) * s + 0.02, shoulder_z - (v[:, 1] - front_y) * s], axis=1)
    new_n = np.stack([n[:, 0], n[:, 2], -n[:, 1]], axis=1)
    mesh["verts"], mesh["normals"] = new_v, new_n


def back_height(v: np.ndarray, front_y: float, hind_y: float) -> float:
    """Top of the back over the middle third between the feet."""
    a = front_y + (hind_y - front_y) / 3
    b = front_y + (hind_y - front_y) * 2 / 3
    return float(np.percentile(v[(v[:, 1] > a) & (v[:, 1] < b)][:, 2], 99))


def prep_quadruped(front_bone: str, hind_bone: str):
    """Stretch the animal so its feet stand where the vanilla animal's feet
    stand and its back is as high as the vanilla back."""
    def run(mesh: dict, tpl) -> None:
        bind = tpl.bind_world()
        # vanilla feet in body space (y = file z)
        vf = (bind[front_bone.replace("?", "L")][3, 2] + bind[front_bone.replace("?", "R")][3, 2]) / 2
        vh = (bind[hind_bone.replace("?", "L")][3, 2] + bind[hind_bone.replace("?", "R")][3, 2]) / 2
        # centre on the feet, not the bounding box (antlers are lopsided)
        v = mesh["verts"]
        low = v[v[:, 2] < 0.04 * v[:, 2].max() + 0.01]
        v[:, 0] -= (low[:, 0].min() + low[:, 0].max()) / 2
        f, h = feet(mesh, True), feet(mesh, False)
        sy =(vh - vf) / (h[1] - f[1])
        v = mesh["verts"]
        sz = back_height(tpl.verts[:, [0, 2, 1]], vf, vh) / back_height(v, f[1], h[1])
        sx = (sy * sz) ** 0.5 if sy * sz < 1.21 else 1.1
        scale_about(mesh, (sx, sy, sz))
        mesh["verts"][:, 1] += vf - f[1] * sy
    return run


def prep_snawfus(mesh: dict, tpl) -> None:
    prep_quadruped("Bip01_?_Finger0", "Bip01_?_Toe0")(mesh, tpl)
    bind = tpl.bind_world()
    neck = bind["Bip01_Neck"][3, :3]
    head = bind["Bip01_Head"][3, :3]
    v = mesh["verts"]
    # This deer was modelled looking over its left shoulder, neck upright.
    # Turn the head to face forward, then tip the neck and head forward to
    # the stag's bind pose.
    pivot = np.array([0.0, neck[2] + 0.07, neck[1] - 0.02])
    mask = smoothstep(0.62, 0.76, v[:, 2]) * smoothstep(-0.20, -0.30, v[:, 1])
    head_part = v[mask > 0.99]
    lower = head_part[head_part[:, 2] < np.median(head_part[:, 2])]
    out = np.hypot(lower[:, 0] - pivot[0], lower[:, 1] - pivot[1])
    nose = lower[np.argsort(out)[-30:]].mean(axis=0)
    bend(mesh, mask, pivot, 2, -math.atan2(nose[0] - pivot[0], -(nose[1] - pivot[1])))
    v = mesh["verts"]
    centre = v[mask > 0.99].mean(axis=0)
    have = math.atan2(centre[2] - pivot[2], -(centre[1] - pivot[1]))
    want = math.atan2(head[1] + 0.05 - pivot[2], -(head[2] - pivot[1]))
    bend(mesh, mask, pivot, 0, have - want - math.radians(12))


# ----------------------------------------------------------------- weights

def surface_samples(tpl, per_edge: int = 8):
    """Points spread over the vanilla body's triangles, in body space, with
    the skin weights at each point."""
    names, w = tpl.weights_matrix()
    v = tpl.verts[:, [0, 2, 1]]
    f = tpl.faces
    bary = [(i / per_edge, j / per_edge, 1 - (i + j) / per_edge)
            for i in range(per_edge + 1) for j in range(per_edge + 1 - i)]
    b = np.array(bary)
    pts = np.einsum("kc,fcd->fkd", b, v[f]).reshape(-1, 3)
    wts = np.einsum("kc,fcb->fkb", b, w[f]).reshape(-1, w.shape[1])
    return names, pts, wts


def weld(mesh: dict):
    """Vertices are split at UV seams; weights are worked out once per
    original vertex. Returns (unique positions, map vertex -> unique)."""
    src = mesh["source"]
    uniq, inverse = np.unique(src, return_inverse=True)
    pos = np.zeros((len(uniq), 3))
    pos[inverse] = mesh["verts"]
    return pos, inverse


def smooth(w: np.ndarray, tris: np.ndarray, inverse: np.ndarray, rounds: int) -> np.ndarray:
    n = len(w)
    t = inverse[tris]
    edges = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    edges = np.concatenate([edges, edges[:, ::-1]])
    edges = np.unique(edges[edges[:, 0] != edges[:, 1]], axis=0)
    deg = np.bincount(edges[:, 0], minlength=n).astype(float)
    deg[deg == 0] = 1
    for _ in range(rounds):
        acc = np.zeros_like(w)
        np.add.at(acc, edges[:, 0], w[edges[:, 1]])
        w = 0.5 * w + 0.5 * acc / deg[:, None]
    return w


def limit(w: np.ndarray) -> np.ndarray:
    order = np.argsort(-w, axis=1)
    keep = np.zeros_like(w, dtype=bool)
    np.put_along_axis(keep, order[:, :MAX_INFLUENCES], True, axis=1)
    w = np.where(keep & (w > 0.02), w, 0.0)
    return w / w.sum(axis=1, keepdims=True)


LOWER_LEG = ("Forearm", "Hand", "Finger", "Calf", "Foot", "Toe")
UPPER_LEG = {"Forearm": "UpperArm", "Hand": "UpperArm", "Finger": "UpperArm",
             "Calf": "Thigh", "Foot": "Thigh", "Toe": "Thigh"}


def keep_legs_off_the_trunk(pos: np.ndarray, names: list, w: np.ndarray) -> np.ndarray:
    """Four-legged animals: the vanilla animal's elbows and stifles stand
    out from its trunk, and this animal's chest and belly sit where they
    are. Without this, a lifted leg drags part of the belly with it. Above
    the belly line the lower-leg bones give their weight to the upper leg."""
    low = pos[pos[:, 2] < 0.04 * pos[:, 2].max() + 0.01]
    front, hind = low[:, 1].min(), low[:, 1].max()
    mid = (pos[:, 1] > front + (hind - front) / 3) & (pos[:, 1] < front + (hind - front) * 2 / 3)
    belly = float(np.percentile(pos[mid & (np.abs(pos[:, 0]) < 0.04)][:, 2], 2))
    trunk = smoothstep(belly - 0.04, belly + 0.02, pos[:, 2])
    w = w.copy()
    for j, n in enumerate(names):
        part = next((k for k in LOWER_LEG if k in n), None)
        if part is None:
            continue
        upper = n[:n.index(part)] + UPPER_LEG[part]
        moved = w[:, j] * trunk
        w[:, j] -= moved
        w[:, names.index(upper)] += moved
    return w


def weights_from_body(mesh: dict, tpl, rounds: int = 3, adjust=None):
    names, pts, wts = surface_samples(tpl)
    pos, inverse = weld(mesh)
    # Each side of the creature reads only its own side of the vanilla
    # body, so a left leg never picks up weight from the right leg.
    w = np.zeros((len(pos), wts.shape[1]))
    band = 0.012
    for part, pool in ((pos[:, 0] > band, pts[:, 0] > -1e-6), (pos[:, 0] < -band, pts[:, 0] < 1e-6),
                       (np.abs(pos[:, 0]) <= band, np.ones(len(pts), dtype=bool))):
        if not part.any():
            continue
        dist, idx = cKDTree(pts[pool]).query(pos[part], k=6)
        k = 1.0 / (dist + 1e-4) ** 2
        w[part] = np.einsum("nk,nkb->nb", k, wts[pool][idx]) / k.sum(axis=1, keepdims=True)
    if adjust is not None:
        w = adjust(pos, names, w)
    w = smooth(w, mesh["tris"], inverse, rounds)
    return names, limit(w)[inverse]


def weights_quadruped(mesh: dict, tpl):
    return weights_from_body(mesh, tpl, rounds=2, adjust=keep_legs_off_the_trunk)


def weights_howler(mesh: dict, tpl):
    """A boar walks on the tips of its hooves and the hoof bones swing a
    long way. A bear's paw is long and flat, so it follows the lower leg
    and does not flip up."""
    def adjust(pos, names, w):
        w = keep_legs_off_the_trunk(pos, names, w)
        for tip, base in (("Finger0", "Hand"), ("Toe0", "Foot")):
            for side in ("L", "R"):
                a, b = names.index(f"Bip01_{side}_{tip}"), names.index(f"Bip01_{side}_{base}")
                w[:, b] += w[:, a]
                w[:, a] = 0
        return w
    return weights_from_body(mesh, tpl, rounds=2, adjust=adjust)


def weights_gowrow(mesh: dict, tpl):
    names, _ = tpl.weights_matrix()
    pos, inverse = weld(mesh)
    x, z = pos[:, 0], pos[:, 2]
    col = {n: i for i, n in enumerate(names)}
    w = np.zeros((len(pos), len(names)))
    # Along the body: hat functions centred on the spine joints. Below the
    # hips the tail follows both legs equally, so it trails between them.
    centres = [(0.86, ("Bip01_Head",)), (0.80, ("Bip01_Neck",)), (0.70, ("Bip01_Spine1",)),
               (0.58, ("Bip01_Spine",)), (0.47, ("Bip01_Pelvis",)),
               (0.30, ("Bip01_L_Thigh", "Bip01_R_Thigh")), (0.10, ("Bip01_L_Calf", "Bip01_R_Calf"))]
    zs = [c[0] for c in centres]
    for i, (zc, bones) in enumerate(centres):
        if i == 0:
            hat = smoothstep(zs[1], zs[0], z)
        elif i == len(centres) - 1:
            hat = smoothstep(zs[-2], zs[-1], z)
        else:
            hat = np.minimum(smoothstep(zs[i + 1], zc, z), smoothstep(zs[i - 1], zc, z))
        for b in bones:
            w[:, col[b]] += hat / len(bones)
    # Legs stick out sideways: front pair on the upper arms, hind pair on
    # the thighs, blended into the trunk at the root.
    for side, tag in ((1, "L"), (-1, "R")):
        out = smoothstep(0.055, 0.095, x * side)
        front = out * smoothstep(0.62, 0.68, z) * smoothstep(0.90, 0.84, z)
        hind = out * smoothstep(0.30, 0.36, z) * smoothstep(0.60, 0.54, z)
        for part, bone in ((front, f"Bip01_{tag}_UpperArm"), (hind, f"Bip01_{tag}_Thigh")):
            w *= (1 - part)[:, None]
            w[:, col[bone]] += part
    w = smooth(w, mesh["tris"], inverse, 1)
    return names, limit(w)[inverse]


# ------------------------------------------------------------------- table

LEGENDS = {
    "Subject": dict(template="MaleBody.x", prep=prep_plain),
    "Graft":   dict(template="MaleBody.x", prep=prep_plain),
    "Kept":    dict(template="MaleBody.x", prep=prep_scaled(1.25)),
    "BlueMan": dict(template="MaleBody.x", prep=prep_scaled(1.10)),
    "Ratman":  dict(template="MaleBody.x", prep=prep_ratman),
    "Gowrow":  dict(template="MaleBody.x", prep=prep_gowrow, weights=weights_gowrow),
    "Howler":  dict(template="FarmPig_BoarBody.x", prep=prep_quadruped("Bip01_?_Finger0", "Bip01_?_Toe0"),
                    weights=weights_howler),
    "Snawfus": dict(template="DeerStag.x", prep=prep_snawfus, weights=weights_quadruped),
}


# ------------------------------------------------------------------- build

def load_source(name: str) -> dict:
    npz = CACHE / f"{name}.npz"
    fbx = SRC_FBX / f"{name}.fbx"
    if not npz.exists() or (fbx.exists() and fbx.stat().st_mtime > npz.stat().st_mtime):
        blender = shutil.which("blender")
        if blender is None:
            raise SystemExit("Blender is needed to read the source FBX files (scoop install blender)")
        CACHE.mkdir(parents=True, exist_ok=True)
        subprocess.run([blender, "-b", "--python", str(ROOT / "tools" / "legends_extract_mesh.py"),
                        "--", str(CACHE), str(fbx)], check=True, capture_output=True)
    d = np.load(npz)
    return {k: d[k].copy() for k in ("verts", "tris", "uvs", "normals", "source")}


def strip_animation(text: str) -> str:
    """Drop AnimationSet / AnimTicksPerSecond blocks: a worn mesh has none."""
    out, i = [], 0
    for m in re.finditer(r"\n(AnimTicksPerSecond|AnimationSet)\b[^{]*\{", text):
        if m.start() < i:
            continue
        end = xfile._block_end(text, m.end() - 1)
        out.append(text[i:m.start()])
        i = end
    out.append(text[i:])
    return "".join(out)


def build(name: str, game: Path) -> dict:
    cfg = LEGENDS[name]
    tpl = xfile.read(game / "media" / "models_X" / "Skinned" / cfg["template"])
    mesh = load_source(name)
    cfg["prep"](mesh, tpl)
    names, w = cfg.get("weights", weights_from_body)(mesh, tpl)
    # body space -> file space (swap y and z); that is a mirror, so the
    # triangle order flips to keep faces pointing out.
    verts = mesh["verts"][:, [0, 2, 1]]
    normals = mesh["normals"][:, [0, 2, 1]]
    tris = mesh["tris"][:, [0, 2, 1]]
    a, b, c = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    ta, tb, tc = (tpl.verts[tpl.faces[:, i]] for i in range(3))
    ours = np.einsum("ij,ij->i", a, np.cross(b, c)).sum()
    theirs = np.einsum("ij,ij->i", ta, np.cross(tb, tc)).sum()
    if (ours > 0) != (theirs > 0):
        tris = tris[:, [0, 2, 1]]
    uvs = np.stack([mesh["uvs"][:, 0], 1.0 - mesh["uvs"][:, 1]], axis=1)
    offsets = [next(bn.offset for bn in tpl.bones if bn.name == n) for n in names]
    old = tpl.text[tpl.mesh_start:tpl.mesh_end]
    ref = re.search(r"MeshMaterialList\s*\{.*?(\{\s*[^{}\s]+\s*\})\s*\}", old, re.S)
    material = "\n".join([" MeshMaterialList {", "  1;", f"  {len(tris)};",
                          ",\n".join("  0" for _ in tris) + ";", f"  {ref.group(1)}", " }"])
    mesh_name = re.search(r"Mesh\s+(\w*)", old).group(1)
    block = xfile.mesh_block(mesh_name, verts, tris, normals, uvs, names, offsets, w, material)
    text = strip_animation(tpl.text[:tpl.mesh_start] + block + tpl.text[tpl.mesh_end:])
    return dict(name=name, text=text, template=tpl, verts=verts, tris=tris, uvs=uvs, names=names,
                weights=w, body=mesh)


def describe(r: dict) -> str:
    w = r["weights"]
    used = [n for j, n in enumerate(r["names"]) if np.any(w[:, j] > 0)]
    v = r["verts"]
    size = (v.max(axis=0) - v.min(axis=0)).round(2)
    return (f"{r['name']:8s} {len(v):5d} vertices, {len(r['tris']):5d} triangles, {len(used):2d} of "
            f"{len(r['template'].bones)} bones, size {size[0]} x {size[1]} x {size[2]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--game", type=Path, default=GAME)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--check", action="store_true", help="build in memory and compare with the files on disk")
    ap.add_argument("--preview", type=Path, help="write posed pictures of each Legend to this folder")
    ap.add_argument("names", nargs="*", help="Legends to build (default: all)")
    args = ap.parse_args(argv)
    names = args.names or list(LEGENDS)
    stale = 0
    for name in names:
        r = build(name, args.game)
        path = args.out / f"{name}.x"
        same = path.exists() and path.read_text(encoding="latin-1") == r["text"]
        print(describe(r) + ("" if same else "  [differs from disk]" if args.check else ""))
        if args.check:
            stale += 0 if same else 1
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            path.write_text(r["text"], encoding="latin-1", newline="\n")
            old = args.out / f"{name}.fbx"
            if old.exists():
                old.unlink()
        if args.preview:
            import legends_preview
            legends_preview.render(r, args.game, args.preview)
    if args.check:
        print(f"{len(names) - stale} of {len(names)} up to date")
        return 1 if stale else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
