"""Put the original underground back where the 2026-11-15 restamp cleared it.

    py -3 -I tools/restore_underground.py --check     count, per cell, what would be restored
    py -3 -I tools/restore_underground.py --write     restore into the live Workshop map

The restamp cleared every level under a replaced lot, so cave rock, tunnel and
bunker squares that ran under a yard went with the house. This restores, from
the copy of the map taken before each cell was first changed:
  * every square below ground (z < 0) that was in an sgf_ room or in no room
    at all (cave rock and floor, tunnels, the bunker's surroundings);
  * with its room id mapped onto the same sgf_ room in the live header, and
    its tile names onto the live name table.
KnoxMap house basements (squares in other rooms below ground) went with their
houses on purpose and stay gone. Where a stamped vanilla basement now sits on
squares being restored, the original underground wins: that stamp's
basement rooms are removed and their remaining squares cleared.

Originals, in order: the test-cell backup (output/lot_backups/restamp/
20261115-183832), the pre-mall backup (20261115-193301_mall), then the city
backup (city_20261115-203500). Each changed cell is backed up to
output/lot_backups/underground_<stamp>/ first and verified after.
"""
from __future__ import annotations

import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / "output" / "lot_backups"
ORIGINALS = [B / "restamp" / "20261115-183832", B / "restamp" / "20261115-193301_mall",
             B / "city_20261115-203500"]
NONE = 0xFFFFFFFF
PADDED = __import__("re").compile(r"_0\d\d$")


def original_dir(stem: str) -> Path | None:
    for d in ORIGINALS:
        if (d / f"{stem}.lotheader").exists():
            return d
    return None


def load(folder: Path, stem: str):
    h = p.read_header(folder / f"{stem}.lotheader")
    sq = p.read_pack(folder / f"world_{stem}.lotpack", h["lo"], h["hi"])
    v = sq.pop("__version__")
    return h, sq, v


def room_at(h) -> dict:
    out = {}
    for i, r in enumerate(h["rooms"]):
        for x, y in p.cells_of(r["rects"]):
            out.setdefault((x, y, r["z"]), i)
    return out


def key(r) -> tuple:
    return (r["name"], r["z"], tuple(map(tuple, r["rects"])))


def plan_cell(stem: str, write: bool, backup_dir: str | None):
    od = original_dir(stem)
    if od is None:
        return stem, None
    try:
        h0, s0, _ = load(od, stem)
        h1, s1, ver = load(p.LIVE, stem)
    except Exception as e:
        return stem, {"error": str(e)}
    if h0["lo"] >= 0:
        return stem, None
    n0, n1 = h0["names"], h1["names"]
    ra0 = room_at(h0)
    live_index = {key(r): i for i, r in enumerate(h1["rooms"])}
    old_keys = {key(r) for r in h0["rooms"]}
    # Ours below ground, and only ours, comes back. A square is ours when it
    # is in an sgf_ room, or carries a tile written by add_underground /
    # add_cave_links / add_deep_leg (they write zero-padded names such as
    # industry_01_000 and carpentry_02_056; KnoxMap writes industry_01_0), or
    # is an unroomed square within two tiles of an sgf_ room (its walls).
    # KnoxMap house basements under replaced houses stay gone.
    sgf_sq = set()
    for r in h0["rooms"]:
        if r["z"] < 0 and r["name"].startswith("sgf_"):
            sgf_sq |= {(x, y, r["z"]) for x, y in p.cells_of(r["rects"])}
    near_sgf = {(x + dx, y + dy, z) for x, y, z in sgf_sq for dx in range(-2, 3) for dy in range(-2, 3)}
    restore = {}
    missing_room = 0
    for (x, y, z), v in s0.items():
        if z >= 0:
            continue
        ri = ra0.get((x, y, z))
        name = h0["rooms"][ri]["name"] if ri is not None else None
        tiles = [n0[i] for i in v[1:] if i < len(n0)]
        ours = (name is not None and name.startswith("sgf_")) or any(PADDED.search(t) for t in tiles) or (
            name is None and (x, y, z) in near_sgf)
        if not ours:
            continue
        live = s1.get((x, y, z))
        live_tiles = [n1[i] for i in live[1:] if i < len(n1)] if live else None
        if live_tiles == tiles:
            continue
        rid = NONE
        if name is not None:
            rid = live_index.get(key(h0["rooms"][ri]), NONE)
            if rid == NONE:
                missing_room += 1
        restore[(x, y, z)] = (rid, tiles)
    if not restore:
        return stem, None
    # Stamped basements (rooms below ground that the original did not have)
    # that overlap what is coming back give way.
    ra1 = room_at(h1)
    clash = set()
    for sqk in restore:
        ri = ra1.get(sqk)
        if ri is not None and key(h1["rooms"][ri]) not in old_keys:
            clash.add(ri)
    stats = {"restore": len(restore), "levels": sorted({k[2] for k in restore}),
             "stamped_basement_rooms_removed": len(clash), "sgf_room_missing": missing_room}
    if not write:
        return stem, stats
    if backup_dir:
        for n in (f"{stem}.lotheader", f"world_{stem}.lotpack"):
            shutil.copy2(p.LIVE / n, Path(backup_dir) / n)
    lookup = {n: i for i, n in enumerate(n1)}

    def idx(t):
        if t not in lookup:
            lookup[t] = len(n1)
            n1.append(t)
        return lookup[t]
    if clash:
        for ri in clash:
            for x, y in p.cells_of(h1["rooms"][ri]["rects"]):
                s1.pop((x, y, h1["rooms"][ri]["z"]), None)
        keep = [i for i in range(len(h1["rooms"])) if i not in clash]
        remap = {old: new for new, old in enumerate(keep)}
        h1["rooms"] = [h1["rooms"][i] for i in keep]
        h1["buildings"] = [b for b in ([remap[i] for i in ids if i in remap] for ids in h1["buildings"]) if b]
        for v in s1.values():
            if v and v[0] != NONE:
                v[0] = remap.get(v[0], NONE)
        live_index = {key(r): i for i, r in enumerate(h1["rooms"])}
        restore = {k: ((live_index.get(key(h0["rooms"][ra0[k]]), NONE) if ra0.get(k) is not None else NONE), t)
                   for k, (_, t) in restore.items()}
    for (x, y, z), (rid, tiles) in restore.items():
        if tiles:
            s1[(x, y, z)] = [rid] + [idx(t) for t in tiles]
        else:
            s1.pop((x, y, z), None)
    h1["lo"] = min(h1["lo"], min(k[2] for k in restore))
    p.save_bytes(p.LIVE / f"{stem}.lotheader", p.write_header(h1))
    p.write_pack(p.LIVE / f"world_{stem}.lotpack", ver, h1["lo"], h1["hi"], s1)
    import restamp_lots as rl
    stats["problems"] = rl.verify_cell(p.LIVE, *map(int, stem.split("_")))
    return stem, stats


def _work(args):
    return plan_cell(*args)


def main(argv: list[str]) -> int:
    write = "--write" in argv
    if not write and "--check" not in argv:
        print(__doc__)
        return 0
    if write:
        import add_underground as ug
        if ug.pz_running():
            raise SystemExit("Project Zomboid is running; nothing written")
        # One-shot: it compares against the map from before 2026-11-15. The
        # breaches and caverns built since change those same cave squares on
        # purpose (they open leg walls to join new passages), so a second
        # write would undo them.
        for hp in p.LIVE.glob("*.lotheader"):
            if b"sgf_cavern\n" in hp.read_bytes():
                raise SystemExit("the caverns are built (sgf_cavern rooms exist); this restore ran once on "
                                 "2026-11-16 and must not run again - it would undo them")
    stems = sorted(hp.stem for hp in p.LIVE.glob("*.lotheader"))
    bdir = None
    if write:
        bdir = B / ("underground_" + time.strftime("%Y%m%d-%H%M%S"))
        bdir.mkdir(parents=True)
    total = 0
    cells = 0
    problems = 0
    removed = 0
    with ProcessPoolExecutor(6) as ex:
        for stem, st in ex.map(_work, [(s, write, str(bdir) if bdir else None) for s in stems], chunksize=8):
            if not st:
                continue
            if "error" in st:
                print(stem, "ERROR", st["error"])
                problems += 1
                continue
            cells += 1
            total += st["restore"]
            removed += st["stamped_basement_rooms_removed"]
            if st.get("problems") or st["sgf_room_missing"]:
                problems += 1
                print(stem, st)
    print(f"cells: {cells}, underground squares {'restored' if write else 'to restore'}: {total}, "
          f"stamped basement rooms removed: {removed}, cells with problems: {problems}"
          + (f", backup {bdir}" if bdir else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
