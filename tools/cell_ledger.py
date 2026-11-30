"""One owner for every square of the metro map: the post steps cannot silently overwrite each other.

The build (place_metro) lays every cell; each post step after it may only ADD to what is
there, by these rules, checked after the step and before the next one runs:

  - open ground the build made (no room, no wall, roof, fence or railing on the square)
    may be changed by any step: the lake resort on grass, a farm's props in a yard;
  - outside rooms, a step may add tiles to any square the build made, keeping all that
    is there (a lamp on a wall's outer face): it adds, it takes nothing away;
  - a square another step made, or a room, wall or roof the build made, may be changed
    only by a step that declares it (post_metro.OWNERSHIP: "over" names the steps it
    builds on, "site" lets it replace the build's buildings where it stands, "below" the
    build's underground);
  - a room that was there may be removed or changed only under the same declaration;
  - the zombie-density part of a header only by a step that declares "density";
  - a step that declares "pack" may leave out a level-0 square with no room whose
    tiles are all plain natural ground (PLAIN), whoever made it, and nothing else;
  - no cell is deleted.

Any other change stops the run with the step, the square and its owner. A step that
changes nothing is checked too (the read-only gates prove they wrote nothing).

How: a shadow copy of the lots holds the map as of the last accepted step. After a step,
every lot file whose size or time differs from the shadow's record is diffed square by
square against the shadow (tiles by name, rooms by name and level); accepted changes are
copied into the shadow and their squares recorded as the step's (owners/<cell>.json).
At the end (seal) every cell is made read-only: written once, then never again.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import polish_house_lots as p  # noqa: E402

NONE = 0xFFFFFFFF
LOT = (".lotheader", ".lotpack")
STRUCTURE = ("walls_", "roofs_", "fencing_", "fixtures_railings", "fixtures_doors", "fixtures_windows",
             "walls_exterior_roofs")


def _lot_files(folder: Path) -> dict[str, tuple[int, int]]:
    out = {}
    with os.scandir(folder) as it:
        for e in it:
            if e.is_file() and e.name.endswith(LOT):
                st = e.stat()
                out[e.name] = (st.st_size, st.st_mtime_ns)
    return out


def _cell_of(name: str) -> str:
    stem = name.rsplit(".", 1)[0]
    return stem[6:] if stem.startswith("world_") else stem


class Ledger:
    def __init__(self, lots: Path, state: Path):
        self.lots, self.state = Path(lots), Path(state)
        self.shadow = self.state / "shadow"
        self.owners = self.state / "owners"
        self.record = self.state / "files.json"

    # ---------------------------------------------------------------- start
    def start(self) -> int:
        """The build's map is the base: copy it to the shadow, nobody owns anything yet."""
        if self.state.exists():
            shutil.rmtree(self.state)
        self.shadow.mkdir(parents=True)
        self.owners.mkdir()
        files = _lot_files(self.lots)
        for name in files:
            shutil.copy2(self.lots / name, self.shadow / name)
        self.record.write_text(json.dumps(_lot_files(self.lots)), encoding="utf-8")
        return len(files)

    # ---------------------------------------------------------------- check
    def changed_cells(self) -> tuple[list[str], list[str]]:
        before = json.loads(self.record.read_text(encoding="utf-8"))
        now = _lot_files(self.lots)
        gone = sorted(n for n in before if n not in now)
        cells = sorted({_cell_of(n) for n, s in now.items() if before.get(n) != list(s)})
        return cells, gone

    def check(self, step: str, rules: dict, procs: int = 4) -> list[str]:
        """The violations of `step`'s changes (empty: accepted, shadow and owners updated)."""
        cells, gone = self.changed_cells()
        problems = [f"{step}: deleted {n}" for n in gone]
        if cells:
            jobs = [(str(self.lots), str(self.shadow), str(self.owners), c, step, rules) for c in cells]
            with ProcessPoolExecutor(max_workers=max(1, procs)) as ex:
                for got in ex.map(_check_cell, jobs, chunksize=8):
                    problems += got
        if problems:
            return problems
        for c in cells:
            for name in (f"{c}.lotheader", f"world_{c}.lotpack"):
                if (self.lots / name).is_file():
                    shutil.copy2(self.lots / name, self.shadow / name)
        rec = json.loads(self.record.read_text(encoding="utf-8"))
        rec.update({n: list(s) for n, s in _lot_files(self.lots).items()})
        self.record.write_text(json.dumps(rec), encoding="utf-8")
        for c in cells:
            pend = self.owners / f"{c}.pending.json"
            if pend.is_file():
                os.replace(pend, self.owners / f"{c}.json")
        return []

    # ---------------------------------------------------------------- seal
    def seal(self) -> int:
        """Every cell read-only: the map is written once."""
        n = 0
        for name in _lot_files(self.lots):
            path = self.lots / name
            os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
            n += 1
        return n


def _load(folder: Path, cell: str):
    hp, pp = folder / f"{cell}.lotheader", folder / f"world_{cell}.lotpack"
    if not hp.is_file():
        return None
    h = p.read_header(hp)
    sq = p.read_pack(pp, h["lo"], h["hi"]) if pp.is_file() else {}
    sq.pop("__version__", None)
    rooms = [(r["name"], r["z"], tuple(map(tuple, r["rects"]))) for r in h["rooms"]]
    out = {}
    for key, vals in sq.items():
        rid = vals[0]
        room = rooms[rid][:2] if rid != NONE and rid < len(rooms) else None
        out[key] = (room, tuple(h["names"][v] for v in vals[1:] if v < len(h["names"])))
    return {"squares": out, "rooms": set(rooms), "chunks": bytes(h["chunks"])}


# Plain natural ground: a level-0 square with no room and only these may be left out
# for the game's world generator (pack_ground, docs/MAP_SIZE_PLAN.md).
PLAIN = ("blends_natural_01", "blends_grassoverlays_01", "e_", "jumbo_tree", "vegetation_trees",
         "vegetation_foliage", "vegetation_groundcover", "f_bushes")


def plain(tiles) -> bool:
    return bool(tiles) and all(t.startswith(PLAIN) for t in tiles)


def _open_ground(sq) -> bool:
    room, tiles = sq
    return room is None and not any(t.startswith(STRUCTURE) for t in tiles)


def _added_only(b, a) -> bool:
    """Every tile that was there is still there, in its order, under the same room: the
    step only added (a lamp or sign on a wall's outer face, litter on a walk)."""
    return b[0] == a[0] and a[1][:len(b[1])] == b[1]


def _check_cell(job) -> list[str]:
    lots, shadow, owners_dir, cell, step, rules = job
    lots, shadow, owners_dir = Path(lots), Path(shadow), Path(owners_dir)
    mine = rules.get(step, {})
    over, site, below = set(mine.get("over", ())), mine.get("site", False), mine.get("below", False)
    before, after = _load(shadow, cell), _load(lots, cell)
    out = []
    if after is None:
        return [f"{step}: cell {cell} header removed"]
    of = owners_dir / f"{cell}.json"
    owners = json.loads(of.read_text(encoding="utf-8")) if of.is_file() else {}
    if before is None:                       # a new cell: wholly the step's
        before = {"squares": {}, "rooms": set(), "chunks": after["chunks"]}
    if before["chunks"] != after["chunks"] and not mine.get("density"):
        out.append(f"{step}: cell {cell}: changed the zombie density, which only a density step may")
    for room in before["rooms"] - after["rooms"]:
        who = owners.get(f"room:{room[0]}:{room[1]}:{room[2]}", "build")
        if not (who == step or who in over or (who == "build" and (site or (below and room[1] < 0)))):
            out.append(f"{step}: cell {cell}: removed or changed room {room[0]} z{room[1]} owned by {who}")
    keys = set(before["squares"]) | set(after["squares"])
    for key in keys:
        b, a = before["squares"].get(key, (None, ())), after["squares"].get(key, (None, ()))
        if a == b:
            continue
        sk = f"{key[0]},{key[1]},{key[2]}"
        who = owners.get(sk, "build")
        if mine.get("pack"):
            # The pack step only leaves out plain natural squares; it changes nothing else.
            ok = key[2] == 0 and a == (None, ()) and b[0] is None and plain(b[1])
        else:
            ok = (who == step or who in over
                  or (who == "build" and (_open_ground(b) or site or (below and key[2] < 0)
                                          or (b[0] is None and _added_only(b, a)))))
        if not ok:
            if len(out) < 20:
                out.append(f"{step}: cell {cell} square {key}: {who}'s {'room ' + b[0][0] if b[0] else 'square'} "
                           f"{list(b[1])[:4]} -> {list(a[1])[:4]}")
            continue
        owners[sk] = step
    for room in after["rooms"] - before["rooms"]:
        owners[f"room:{room[0]}:{room[1]}:{room[2]}"] = step
    if not out:
        (owners_dir / f"{cell}.pending.json").write_text(json.dumps(owners), encoding="utf-8")
    return out
