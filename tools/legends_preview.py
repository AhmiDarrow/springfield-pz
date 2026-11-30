"""Pose a rebound Legend with a vanilla animation and draw it.

Used by rebind_legends.py --preview. It skins the mesh the way the game
does (vertex * bone offset * animated bone transform), so a wrong bind
shows up here before it shows up in game.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np

import xfile

ROOT = Path(__file__).resolve().parent.parent
TEXTURES = ROOT / "assets" / "legends" / "map_bundle" / "common" / "media" / "textures"
EXTRA_ANIMS = {"Gowrow": ("anims_X", "Zombie", "Zombie_Crawl.X")}


def animations(text: str) -> dict:
    """{set name: {bone: {key type: [(time, values)]}}}"""
    sets = {}
    for sm in re.finditer(r"\bAnimationSet\s+(\w+)\s*\{", text):
        end = xfile._block_end(text, sm.end() - 1)
        body = text[sm.end():end - 1]
        bones = {}
        for am in re.finditer(r"\bAnimation\s*\w*\s*\{", body):
            aend = xfile._block_end(body, am.end() - 1)
            blk = body[am.end():aend - 1]
            nm = re.search(r"\{\s*(\w+)\s*\}", blk)
            if not nm:
                continue
            keys = {}
            for km in re.finditer(r"\bAnimationKey\s*\w*\s*\{", blk):
                kend = xfile._block_end(blk, km.end() - 1)
                nums = xfile._numbers(blk[km.end():kend - 1])
                ktype, count = int(nums[0]), int(nums[1])
                p, rows = 2, []
                for _ in range(count):
                    n = int(nums[p + 1])
                    rows.append((nums[p], nums[p + 2:p + 2 + n]))
                    p += 2 + n
                keys[ktype] = rows
            bones[nm.group(1)] = keys
        sets[sm.group(1)] = bones
    return sets


def quat_matrix(w, x, y, z) -> np.ndarray:
    """Row-vector rotation matrix for a .x rotation key."""
    n = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y)],
        [2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x)],
        [2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y)],
    ]).T


def key_at(rows, fraction: float):
    return rows[min(len(rows) - 1, int(fraction * (len(rows) - 1) + 0.5))][1]


def pose(frames: dict, anim: dict | None, fraction: float) -> dict:
    """Bone name -> world matrix (row-vector convention)."""
    world = {}

    def local(name):
        keys = anim.get(name) if anim else None
        base = frames[name][1]
        if not keys:
            return base
        if 4 in keys:
            return np.array(key_at(keys[4], fraction)).reshape(4, 4)
        m = np.eye(4)
        if 1 in keys:
            m[:3, :3] = np.diag(key_at(keys[1], fraction)[:3])
        if 0 in keys:
            m[:3, :3] = m[:3, :3] @ quat_matrix(*key_at(keys[0], fraction))
        else:
            m[:3, :3] = base[:3, :3]
        m[3, :3] = key_at(keys[2], fraction)[:3] if 2 in keys else base[3, :3]
        return m

    def solve(name):
        if name in world:
            return world[name]
        parent = frames[name][0]
        m = local(name)
        world[name] = m if parent is None else m @ solve(parent)
        return world[name]

    for name in frames:
        solve(name)
    return world


def skin(verts, names, weights, offsets, world) -> np.ndarray:
    hom = np.concatenate([verts, np.ones((len(verts), 1))], axis=1)
    out = np.zeros((len(verts), 3))
    for j, n in enumerate(names):
        sel = weights[:, j] > 0
        if not sel.any():
            continue
        m = offsets[n] @ world[n]
        out[sel] += (hom[sel] @ m)[:, :3] * weights[sel, j:j + 1]
    return out


def bind_error(tpl) -> float:
    """How far (offset * bind world) is from identity for the vanilla file:
    a check on the matrix conventions used here."""
    world = pose(tpl.frames, None, 0)
    return max(float(np.abs(b.offset @ world[b.name] - np.eye(4)).max()) for b in tpl.bones)


def stretch(verts_a, verts_b, tris) -> float:
    def edges(v):
        return np.linalg.norm(v[tris[:, 0]] - v[tris[:, 1]], axis=1)
    a, b = edges(verts_a), edges(verts_b)
    ok = a > 1e-6
    return float(np.percentile(np.abs(b[ok] / a[ok] - 1), 95))


def texture_for(name: str):
    from PIL import Image
    for sub in ("legends", "Body"):
        for cand in (name.lower(), name):
            p = TEXTURES / sub / f"{cand}.png"
            if p.exists():
                return np.asarray(Image.open(p).convert("RGB"), dtype=float) / 255
    return None


def draw(ax, verts, tris, uvs, tex, yaw: float, title: str) -> None:
    from matplotlib.collections import PolyCollection
    c, s = math.cos(yaw), math.sin(yaw)
    x = verts[:, 0] * c + verts[:, 2] * s
    depth = -verts[:, 0] * s + verts[:, 2] * c
    p = np.stack([x, verts[:, 1]], axis=1)
    cam = np.stack([x, verts[:, 1], depth], axis=1)
    a, b, d = cam[tris[:, 0]], cam[tris[:, 1]], cam[tris[:, 2]]
    n = np.cross(b - a, d - a)
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    facing = np.abs(n[:, 2])
    light = 0.45 + 0.55 * np.clip(np.abs(n @ np.array([0.3, 0.5, -0.8])), 0, 1)
    if tex is not None:
        uv = uvs[tris].mean(axis=1)
        h, w = tex.shape[:2]
        col = tex[np.clip((uv[:, 1] * h).astype(int), 0, h - 1), np.clip((uv[:, 0] * w).astype(int), 0, w - 1)]
    else:
        col = np.full((len(tris), 3), 0.7)
    col = np.clip(col * 1.6 * light[:, None] + 0.04, 0, 1)
    order = np.argsort(-cam[tris].mean(axis=1)[:, 2])
    order = order[facing[order] > 1e-4]
    ax.add_collection(PolyCollection(p[tris[order]], facecolors=col[order], edgecolors=col[order], linewidths=0.2))
    ax.set_xlim(x.min() - 0.05, x.max() + 0.05)
    ax.set_ylim(verts[:, 1].min() - 0.05, verts[:, 1].max() + 0.05)
    ax.set_aspect("equal")
    ax.set_facecolor("#3a3a3f")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title(title, fontsize=9)


def render(r: dict, game: Path, out_dir: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tpl = r["template"]
    out_dir.mkdir(parents=True, exist_ok=True)
    offsets = {b.name: b.offset for b in tpl.bones}
    sets = animations(tpl.text)
    extra = EXTRA_ANIMS.get(r["name"])
    if extra:
        path = game.joinpath("media", *extra)
        if path.exists():
            sets = animations(open(path, encoding="latin-1").read())
    tex = texture_for(r["name"])
    poses = [("bind", None, 0.0)]
    for set_name, anim in list(sets.items())[:1]:
        poses += [(f"{set_name} {int(f * 100)}%", anim, f) for f in (0.15, 0.4, 0.65, 0.9)]
    fig, axes = plt.subplots(3, len(poses), figsize=(4.2 * len(poses), 13), squeeze=False)
    tnames, tw = tpl.weights_matrix()
    for c, (label, anim, frac) in enumerate(poses):
        world = pose(tpl.frames, anim, frac)
        posed = skin(r["verts"], r["names"], r["weights"], offsets, world)
        vanilla = skin(tpl.verts, tnames, tw, offsets, world)
        note = ""
        if anim is not None:
            note = (f"\nedge stretch p95: ours {stretch(r['verts'], posed, r['tris']):.2f}, "
                    f"vanilla {stretch(tpl.verts, vanilla, tpl.faces):.2f}")
        draw(axes[0][c], posed, r["tris"], r["uvs"], tex, math.radians(35), f"{r['name']} {label}{note}")
        draw(axes[1][c], posed, r["tris"], r["uvs"], tex, math.radians(90), "side")
        draw(axes[2][c], vanilla, tpl.faces, tpl.uvs, None, math.radians(90), "vanilla body, same pose")
    fig.suptitle(f"{r['name']} on {tpl.frame} skeleton (bind check {bind_error(tpl):.4f})", fontsize=10)
    fig.tight_layout()
    fig.savefig(out_dir / f"{r['name']}.png", dpi=70, facecolor="#2b2b30")
    plt.close(fig)
