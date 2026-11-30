"""Leave plain natural ground to Build 42's world generator, and give it biome maps.

    py -3 -I tools/pack_ground.py --write [--jobs N] [--mode squares|chunks]
    py -3 -I tools/pack_ground.py --check [--jobs N]

The last writer of the post pipeline (docs/MAP_SIZE_PLAN.md). Vanilla stores every
ground square; the map is 6.8 times vanilla's cells, so 24.9 GB. The game generates
the ground of any square a lot pack leaves empty, from maps/biomemap_X_Y.png
(media/lua/server/metazones/BiomeMapConfig.lua: grey level -> biome and foraging
zone). This tool, per cell:

  1. writes the cell's biome map from the cell as it is (before anything is left
     out): per 8x8 chunk, from the share of water, built, crop and tree squares in
     it and the chunks round it, the grey level vanilla uses for that mix
     (BIOME_BY_TREES, measured on 400 vanilla cells);
  2. leaves out every level-0 square that is plain natural (cell_ledger.PLAIN: grass
     blends, grass overlays, trees, foliage, bushes; no room) and is not next to a
     square that stays (doors, walls' outer faces and road edges keep their ground).
     With --mode chunks only whole chunks with nothing kept go (RealUSA's way).

Nothing that stays is changed: kept squares keep their tiles and room, byte for
byte. --check reads every cell back: no plain square left that should have gone
(a cell missed), the biome map there, and the map folder under SIZE_LIMIT_GB.

Idempotent: output/metro/pack_ground/written.json holds each packed cell's hash;
a cell with its recorded hash is skipped (its biome map came from the full cell).
A cell whose hash differs was rewritten since (a rerun of an earlier step): it is
packed again.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cell_ledger  # noqa: E402
import lots_target  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "output" / "metro" / "pack_ground"
NONE = 0xFFFFFFFF
CHUNK = 8
SIZE_LIMIT_GB = 7.62          # RealUSA's whole install in GiB (Windows "GB"), measured 2026-11-22 (docs/MAP_SIZE_PLAN.md)

TREE = ("e_", "jumbo_tree", "vegetation_trees")
WATER = ("blends_natural_02",)
FARM = ("vegetation_farm",)
# Grey levels (BiomeMapConfig.lua) and vanilla's measured tree share of each.
WATER_PX, TOWN_PX, FARM_PX = 0, 115, 141
BIOME_BY_TREES = [(0.04, 141), (0.095, 204), (0.15, 153), (0.21, 243), (0.26, 255), (1.01, 217)]


def biome_px(water: float, built: float, farm: float, trees: float) -> int:
    """The grey level for a chunk's mix of squares (shares 0..1)."""
    if water >= 0.5:
        return WATER_PX
    if built >= 0.3:
        return TOWN_PX
    if farm >= 0.05:
        return FARM_PX
    return next(px for top, px in BIOME_BY_TREES if trees < top)


def classify(h: dict, sq: dict):
    """256x256 arrays for level 0: plain (may go), water, built, farm, tree, and anchor
    (rooms, walls, doors, windows, fences: the squares whose ring of ground stays)."""
    names = h["names"]
    plain = np.zeros((256, 256), bool)
    water = np.zeros((256, 256), bool)
    built = np.zeros((256, 256), bool)
    farm = np.zeros((256, 256), bool)
    tree = np.zeros((256, 256), bool)
    anchor = np.zeros((256, 256), bool)
    for (x, y, z), v in sq.items():
        if z != 0:
            continue
        ts = [names[i] for i in v[1:] if i < len(names)]
        if not ts:
            continue
        pl = v[0] == NONE and cell_ledger.plain(ts)
        plain[y, x] = pl
        water[y, x] = any(t.startswith(WATER) for t in ts)
        farm[y, x] = any(t.startswith(FARM) for t in ts)
        tree[y, x] = any(t.startswith(TREE) for t in ts)
        built[y, x] = not pl and not water[y, x] and not farm[y, x]
        anchor[y, x] = any(t.startswith(cell_ledger.STRUCTURE) for t in ts)
    for r in h["rooms"]:
        if r["z"] != 0:
            continue
        for rx, ry, w, hh in r["rects"]:
            plain[ry:ry + hh, rx:rx + w] = False
            built[ry:ry + hh, rx:rx + w] = True
            anchor[ry:ry + hh, rx:rx + w] = True
    return plain, water, built, farm, tree, anchor


def biome_map(water, built, farm, tree) -> np.ndarray:
    """256x256 grey levels, one per 8x8 chunk, from the chunk and its 8 neighbours."""
    def shares(a):
        c = a.reshape(32, CHUNK, 32, CHUNK).sum(axis=(1, 3)).astype(float)
        pad = np.pad(c, 1)
        return sum(pad[1 + dy:33 + dy, 1 + dx:33 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1))
    n = shares(np.ones((256, 256), bool))
    w, b, f, t = (shares(a) / n for a in (water, built, farm, tree))
    out = np.zeros((32, 32), np.uint8)
    for cy in range(32):
        for cx in range(32):
            out[cy, cx] = biome_px(w[cy, cx], b[cy, cx], f[cy, cx], t[cy, cx])
    return np.kron(out, np.ones((CHUNK, CHUNK), np.uint8))


def levels_mask(sq: dict) -> np.ndarray:
    """32x32: the chunks that hold a square with tiles above or below the ground."""
    out = np.zeros((32, 32), bool)
    for (x, y, z), v in sq.items():
        if z != 0 and v and len(v) > 1:
            out[y >> 3, x >> 3] = True
    return out


def drop_mask(plain: np.ndarray, present: np.ndarray, mode: str, margin: int = 1,
              anchor: np.ndarray | None = None, levels: np.ndarray | None = None) -> np.ndarray:
    """Level-0 squares to leave out: plain, present, and not within `margin` of an anchor
    (a building or fence: no generated tree outside a door; roads and fields need no ring).

    Nothing goes from a chunk in `levels` (levels_mask): the game grows a chunk with an empty
    ground square as wilderness and first clears every other level of it
    (WorldGenChunk.genRandomChunk: setMinMaxLevel(0, 0)), the roof and the storeys over the
    ground and the cave under it. The map packed on 2026-11-22 lost them in 939,413 chunks
    (tools/whole_chunks.py)."""
    near = (present & ~plain) if anchor is None else anchor.copy()
    for _ in range(margin):
        grow = near.copy()
        grow[1:, :] |= near[:-1, :]
        grow[:-1, :] |= near[1:, :]
        grow[:, 1:] |= near[:, :-1]
        grow[:, :-1] |= near[:, 1:]
        near = grow
    drop = present & plain & ~near
    if mode == "chunks":
        stays = (present & ~drop).reshape(32, CHUNK, 32, CHUNK).any(axis=(1, 3))
        drop = present & ~np.kron(stays, np.ones((CHUNK, CHUNK), bool))
    if levels is not None:
        drop &= ~np.kron(levels, np.ones((CHUNK, CHUNK), bool))
    return drop


def save_biome(path: Path, grey: np.ndarray) -> None:
    """8-bit palette PNG with a grey palette, as vanilla's maps/biomemap_*.png."""
    from PIL import Image
    im = Image.fromarray(grey, "P")
    im.putpalette([v for i in range(256) for v in (i, i, i)])
    tmp = path.with_suffix(".tmp.png")
    im.save(tmp, optimize=True)
    os.replace(tmp, path)


def cell_sha(lots: Path, stem: str) -> str:
    h = hashlib.sha256()
    for n in (f"{stem}.lotheader", f"world_{stem}.lotpack"):
        h.update((lots / n).read_bytes())
    return h.hexdigest()


def pack_cell(job) -> dict:
    lots, stem, write, mode = Path(job["lots"]), job["stem"], job["write"], job["mode"]
    if job.get("sha") and cell_sha(lots, stem) == job["sha"]:
        return {"stem": stem, "squares": 0, "dropped": 0, "sha": job["sha"], "skipped": True}
    h = p.read_header(lots / f"{stem}.lotheader")
    sq = p.read_pack(lots / f"world_{stem}.lotpack", h["lo"], h["hi"])
    version = sq.pop("__version__")
    plain, water, built, farm, tree, anchor = classify(h, sq)
    present = np.zeros((256, 256), bool)
    for (x, y, z) in sq:
        if z == 0:
            present[y, x] = True
    drop = drop_mask(plain, present, mode, job.get("margin", 1), anchor, levels_mask(sq))
    out = {"stem": stem, "squares": int(present.sum()), "dropped": int(drop.sum())}
    if write:
        save_biome(lots / "maps" / f"biomemap_{stem}.png", biome_map(water, built, farm, tree))
        if drop.any():
            ys, xs = np.nonzero(drop)
            for x, y in zip(xs.tolist(), ys.tolist()):
                del sq[(x, y, 0)]
            p.write_pack(lots / f"world_{stem}.lotpack", version, h["lo"], h["hi"], sq)
        out["sha"] = cell_sha(lots, stem)
    return out


def check_cell(job) -> list[str]:
    lots, stem, mode = Path(job["lots"]), job["stem"], job["mode"]
    problems = []
    if not (lots / "maps" / f"biomemap_{stem}.png").is_file():
        problems.append(f"{stem}: no biome map")
    h = p.read_header(lots / f"{stem}.lotheader")
    sq = p.read_pack(lots / f"world_{stem}.lotpack", h["lo"], h["hi"])
    sq.pop("__version__")
    plain, *_, anchor = classify(h, sq)
    present = np.zeros((256, 256), bool)
    for (x, y, z) in sq:
        if z == 0:
            present[y, x] = True
    left = int(drop_mask(plain, present, mode, job.get("margin", 1), anchor, levels_mask(sq)).sum())
    if left:
        problems.append(f"{stem}: {left} plain squares not left out")
    return problems


def folder_gb(folder: Path) -> float:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 2 ** 30   # GiB, as RealUSA was measured


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--mode", choices=("squares", "chunks"), default="squares")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--margin", type=int, default=1, help="plain squares kept round built ground (default 1)")
    ap.add_argument("--state", type=Path, default=STATE)
    a = ap.parse_args(argv)
    lots = lots_target.lots_dir()
    (lots / "maps").mkdir(exist_ok=True)
    stems = sorted(f.stem for f in lots.glob("*.lotheader"))
    written_path = a.state / "written.json"
    written = json.loads(written_path.read_text(encoding="utf-8")) if written_path.is_file() else {}
    if a.check:
        jobs = [{"lots": str(lots), "stem": s, "mode": a.mode, "margin": a.margin} for s in stems]
        with ProcessPoolExecutor(max(1, a.jobs)) as ex:
            bad = [x for got in ex.map(check_cell, jobs, chunksize=16) for x in got]
        mod = lots_target.mod_dir()
        gb = folder_gb(mod)
        print(f"{len(stems)} cells, {len(bad)} problems; {mod} is {gb:.2f} GB (limit {SIZE_LIMIT_GB})")
        for line in bad[:30]:
            print("  ", line)
        if gb >= SIZE_LIMIT_GB:
            print(f"FAIL: {gb:.2f} GB is not under {SIZE_LIMIT_GB} GB")
            return 1
        return 1 if bad else 0
    jobs = [{"lots": str(lots), "stem": s, "write": True, "mode": a.mode, "margin": a.margin, "sha": written.get(s)}
            for s in stems]
    sq = dropped = skipped = 0
    a.state.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max(1, a.jobs)) as ex:
        for i, r in enumerate(ex.map(pack_cell, jobs, chunksize=16), 1):
            written[r["stem"]] = r["sha"]
            skipped += r.get("skipped", False)
            sq += r["squares"]
            dropped += r["dropped"]
            if i % 2000 == 0:
                print(f"{i} of {len(jobs)} cells", flush=True)
                written_path.write_text(json.dumps(written, indent=0, sort_keys=True), encoding="utf-8")
    written_path.write_text(json.dumps(written, indent=0, sort_keys=True), encoding="utf-8")
    print(f"packed {len(jobs) - skipped} cells ({skipped} already); level-0 squares left out "
          f"{dropped} of {sq} ({dropped / max(1, sq):.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
