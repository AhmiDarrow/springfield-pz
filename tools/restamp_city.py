"""Run restamp_lots and curbs_sidewalks over the whole map, in parallel, resumably.

    py -3 -I tools/restamp_city.py --dry 60            plan 60 random cells, write nothing, report
    py -3 -I tools/restamp_city.py --live              the full run on SPRINGFIELD_LOTS (required on the metro map)
    py -3 -I tools/restamp_city.py --live --workers 6 --hold "209-213,203-207;201-203,184-186"
    py -3 -I tools/restamp_city.py --live --backup none   no lot backups (or: changed, the default; all)
    py -3 -I tools/restamp_city.py --verify            read every live cell back

A cell edits only its own 3x3 block, so cells three or more apart never touch
the same files. The run takes the nine colour classes (cx mod 3, cy mod 3) in
turn and works one class in parallel. Every restamp finishes before any curbs
are laid, so new drives exist when curb cuts are decided.

--live backs up into output/lot_backups/city_<stamp>/ (--backup changed, the
default: each cell a write changes is copied there once, before the run first
writes it; --backup all: every lot file up front, as before; --backup none),
then appends each finished cell to output/restamp/city_done.jsonl (one line
per cell, so saving progress costs the same at the last cell as at the first),
so a stopped run resumes where it left off. city_done.json keeps only the run's
settings (the backup folder); an older city_done.json that still lists the
cells is read and carried into the journal once. It stops when Project Zomboid starts. Cells whose block touches a
--hold rectangle (x0-x1,y0-y1) are left for later, so another tool working
there is not overwritten. The cells already written by hand are seeded as
done, because running a cell twice would restamp its new houses again.

On the metro map (tools/metro_region.json) the run covers every lot cell of
the region (region_cells), city, towns and country alike; nothing is seeded
(the map is fresh) and progress goes to output/restamp/city_done_metro.json.
The mall and the Square are held by default on both maps.
"""
from __future__ import annotations

import json
import random
import shutil
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target  # noqa: E402
import polish_house_lots as p  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
METRO = lots_target.is_metro()
DONE = ROOT / "output" / "restamp" / ("city_done_metro.json" if METRO else "city_done.json")
JOURNAL = DONE.with_suffix(".jsonl")      # one line per finished cell and phase
PHASES = ("restamp", "curbs")
BACKUP_MODES = ("changed", "all", "none")
LOG = ROOT / "output" / "restamp" / ("city_metro.log" if METRO else "city.log")
BACKUPS = ROOT / "output" / "lot_backups"
# Written by hand on 2026-11-15 on the old stitched map (restamp and curbs both
# ran on these). The metro map is generated fresh: nothing is seeded.
SEED = [] if METRO else ["189_190", "195_190", "191_186", "188_186", "190_186", "199_187", "179_183",
                         "167_196", "157_170"]
# (x0, x1, y0, y1) cells. Battlefield Mall (tools/build_mall.py) and the Square
# (tools/build_square.py, cells 201..203 x 184..186). City cells: the same on both maps.
DEFAULT_HOLD = [(209, 213, 203, 207), (201, 203, 184, 186)]
import os  # noqa: E402
# The game is often running on the same PC; tools/post_metro.py sets SPRINGFIELD_PROCS.
WORKERS = int(os.environ.get("SPRINGFIELD_PROCS", "6"))


def game_blocks() -> bool:
    """True when the game is running and the target is the installed map. A
    working copy (SPRINGFIELD_LOTS outside the game folder) may be written
    while the game runs, as add_rooms.am_running allows."""
    if not lots_target.in_game_folder(p.LIVE):
        return False
    import add_underground as ug
    return ug.pz_running()


def all_cells() -> list[tuple[int, int]]:
    """Every lot cell of the map: on the metro map the region's cells (region_cells)
    that have a lot header, on the old map every header in the folder."""
    out = []
    for hp in p.LIVE.glob("*.lotheader"):
        a, _, b = hp.stem.partition("_")
        if a.lstrip("-").isdigit() and b.lstrip("-").isdigit():
            cell = (int(a), int(b))
            if METRO and not lots_target.in_region_cell(*cell):
                continue
            out.append(cell)
    return sorted(out)


def held(cell, holds) -> bool:
    cx, cy = cell
    return any(x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1 for x0, x1, y0, y1 in holds)


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_done() -> dict:
    """Progress: the small settings file (DONE) plus the journal (JOURNAL), with the
    hand-written SEED cells counted as done. An older DONE that holds the cells
    themselves is moved into the journal once and cut down to its settings."""
    done = {ph: {c: "seed" for c in SEED} for ph in PHASES}
    state = json.loads(DONE.read_text()) if DONE.exists() else {}
    legacy = {ph: state[ph] for ph in PHASES if isinstance(state.get(ph), dict)}
    if legacy:
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        with JOURNAL.open("a", encoding="utf-8") as f:
            for ph, cells in legacy.items():
                for key, r in cells.items():
                    f.write(json.dumps({"phase": ph, "cell": key, "r": r}) + "\n")
    done["backup"] = state.get("backup")
    done["backup_mode"] = state.get("backup_mode")
    if JOURNAL.exists():
        with JOURNAL.open(encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue            # a line cut short when a run was stopped
                if isinstance(rec, dict) and rec.get("phase") in PHASES:
                    done[rec["phase"]][rec["cell"]] = rec.get("r")
    if legacy:
        save_done(done)
    return done


def save_done(done: dict) -> None:
    """Write the settings only (a few hundred bytes); the cells are in the journal."""
    DONE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DONE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"backup": done.get("backup"), "backup_mode": done.get("backup_mode"),
                               "journal": JOURNAL.name}))
    tmp.replace(DONE)


def record(done: dict, phase: str, key: str, r) -> None:
    """One finished cell: kept in memory and appended to the journal."""
    done[phase][key] = r
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"phase": phase, "cell": key, "r": r}) + "\n")


# ---------------------------------------------------------------- workers

def _restamp(cell, backup_dir=None):
    import restamp_lots as rl
    t = time.time()
    try:
        out = rl.write(cell[0], cell[1], live=True, backup=False, backup_dir=backup_dir)
        r = out["report"]
        return cell, {"ok": not out["problems"], "s": round(time.time() - t, 1), "lots": r["lots"],
                      "stamped": r["stamped"], "kept": r["kept"], "farms": r["farms"],
                      "trailers": r["trailer_lots"], "changed": out["changed"], "problems": out["problems"]}
    except SystemExit as e:
        return cell, {"ok": False, "error": str(e)}
    except Exception:
        return cell, {"ok": False, "error": traceback.format_exc(limit=3)}


def _curbs(cell, backup_dir=None):
    import curbs_sidewalks as cs
    t = time.time()
    try:
        out = cs.write(cell[0], cell[1], live=True, backup=False, backup_dir=backup_dir)
        return cell, {"ok": not out["problems"], "s": round(time.time() - t, 1), "curb": out.get("curb", 0),
                      "walk": out.get("walk", 0), "problems": out["problems"]}
    except SystemExit as e:
        return cell, {"ok": False, "error": str(e)}
    except Exception:
        return cell, {"ok": False, "error": traceback.format_exc(limit=3)}


def _verify(cell):
    import restamp_lots as rl
    try:
        return cell, rl.verify_cell(p.LIVE, *cell)
    except Exception as e:
        return cell, [f"unreadable: {e}"]


def verify(workers: int) -> int:
    """Read every live cell back with restamp_lots.verify_cell."""
    cells = all_cells()
    bad = {}
    with ProcessPoolExecutor(workers) as ex:
        for c, probs in ex.map(_verify, cells, chunksize=20):
            if probs:
                bad[c] = probs
    print(f"cells read back: {len(cells)}, with problems: {len(bad)}")
    for c, pr in list(bad.items())[:20]:
        print(" ", c, pr[:3])
    return 1 if bad else 0


def _dry(cell):
    import restamp_lots as rl
    t = time.time()
    try:
        r = rl.report(rl.plan(*cell))
        r["s"] = round(time.time() - t, 1)
        return cell, r
    except Exception:
        return cell, {"error": traceback.format_exc(limit=3)}


# ---------------------------------------------------------------- runs

def dry(n: int, workers: int) -> None:
    random.seed(11)
    cells = random.sample(all_cells(), n)
    res = {}
    with ProcessPoolExecutor(workers) as ex:
        for fut in as_completed([ex.submit(_dry, c) for c in cells]):
            c, r = fut.result()
            res[c] = r
    ok = [r for r in res.values() if "error" not in r]
    lots = sum(r["lots"] for r in ok)
    stamped = sum(r["stamped"] for r in ok)
    secs = sorted(r["s"] for r in ok)
    rules = Counter()
    for r in ok:
        rules.update(r["rules"])
    print(json.dumps({
        "cells": n, "errors": len(res) - len(ok), "lots": lots, "stamped": stamped,
        "share_stamped": round(stamped / max(1, lots), 3), "rules": dict(rules),
        "farms": sum(r["farms"] for r in ok), "barns": sum(r["barns"] for r in ok),
        "trailer_lots": sum(r["trailer_lots"] for r in ok),
        "seconds_median": secs[len(secs) // 2] if secs else None, "seconds_max": secs[-1] if secs else None,
        "est_hours_all_cells_10_workers": round(sum(secs) / max(1, len(secs)) * len(all_cells()) / 10 / 3600, 1),
    }, indent=1))
    for c, r in res.items():
        if "error" in r:
            print("error", c, r["error"][-400:])


def backup_all(done: dict) -> None:
    if done.get("backup"):
        log(f"backup already taken: {done['backup']}")
        return
    dest = BACKUPS / ("city_" + time.strftime("%Y%m%d-%H%M%S"))
    dest.mkdir(parents=True)
    n = 0
    for f in p.LIVE.iterdir():
        if f.suffix in (".lotheader", ".lotpack"):
            shutil.copy2(f, dest / f.name)
            n += 1
    done["backup"] = str(dest)
    done["backup_mode"] = "all"
    save_done(done)
    log(f"backed up {n} lot files to {dest}")


def prepare_backup(done: dict, mode: str) -> str | None:
    """The folder the workers copy changed cells into (mode "changed"), or None.
    A resumed run keeps the folder it started with, so each cell's copy is the
    cell as it was before this run first wrote it."""
    if mode == "none":
        log("no lot backups (--backup none)")
        return None
    if mode == "all":
        backup_all(done)
        return None
    if done.get("backup") and done.get("backup_mode") in (None, "all"):
        log(f"full backup already taken: {done['backup']}")
        return None
    if not done.get("backup"):
        done["backup"] = str(BACKUPS / ("city_" + time.strftime("%Y%m%d-%H%M%S")))
        done["backup_mode"] = "changed"
        save_done(done)
    log(f"changed cells backed up to {done['backup']} before their first write")
    return done["backup"]


def run(phase: str, work, done: dict, holds, workers: int, backup_dir: str | None = None) -> bool:
    import add_underground as ug
    cells = [c for c in all_cells() if f"{c[0]}_{c[1]}" not in done[phase]]
    later = [c for c in cells if held(c, holds)]
    cells = [c for c in cells if not held(c, holds)]
    log(f"{phase}: {len(cells)} cells to do, {len(later)} held for later")
    t0 = time.time()
    finished = 0
    totals = Counter()
    for colour in [(i, j) for i in range(3) for j in range(3)]:
        batch = [c for c in cells if (c[0] % 3, c[1] % 3) == colour]
        if not batch:
            continue
        if game_blocks():
            log("Project Zomboid is running; stopping. Run again to resume.")
            return False
        with ProcessPoolExecutor(workers) as ex:
            for fut in as_completed([ex.submit(work, c, backup_dir) for c in batch]):
                c, r = fut.result()
                key = f"{c[0]}_{c[1]}"
                if r.get("error") and "running" in r["error"]:
                    log(f"{phase} {key}: {r['error']}")
                    continue
                record(done, phase, key, r)
                finished += 1
                totals["failed"] += not r.get("ok")
                for k in ("stamped", "kept", "farms", "trailers", "curb", "walk"):
                    totals[k] += r.get(k, 0) or 0
                if not r.get("ok"):
                    log(f"{phase} {key} FAILED: {r.get('error') or r.get('problems')}")
                if finished % 50 == 0:
                    rate = finished / max(1, time.time() - t0)
                    log(f"{phase} {finished}/{len(cells)} ({rate * 3600:.0f}/h, "
                        f"~{(len(cells) - finished) / max(rate, 1e-6) / 3600:.1f} h left) {dict(totals)}")
        log(f"{phase} colour {colour} done: {finished}/{len(cells)}")
    log(f"{phase} finished: {dict(totals)}")
    return True


def main(argv: list[str]) -> None:
    workers = int(argv[argv.index("--workers") + 1]) if "--workers" in argv else WORKERS
    holds = list(DEFAULT_HOLD)
    if "--hold" in argv:
        holds = []
        for part in argv[argv.index("--hold") + 1].split(";"):
            xs, ys = part.split(",")
            x0, x1 = map(int, xs.split("-"))
            y0, y1 = map(int, ys.split("-"))
            holds.append((x0, x1, y0, y1))
    if "--dry" in argv:
        dry(int(argv[argv.index("--dry") + 1]), workers)
        return
    if "--verify" in argv:
        raise SystemExit(verify(workers))
    if "--live" not in argv:
        print(__doc__)
        return
    if game_blocks():
        raise SystemExit("Project Zomboid is running; nothing written")
    mode = argv[argv.index("--backup") + 1] if "--backup" in argv else "changed"
    if mode not in BACKUP_MODES:
        raise SystemExit(f"--backup {mode}: one of {', '.join(BACKUP_MODES)}")
    done = load_done()
    backup_dir = prepare_backup(done, mode)
    if run("restamp", _restamp, done, holds, workers, backup_dir):
        run("curbs", _curbs, done, holds, workers, backup_dir)


if __name__ == "__main__":
    main(sys.argv[1:])
