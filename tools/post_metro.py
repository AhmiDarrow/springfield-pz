"""Run the Springfield metro post pipeline in one fixed order (pre-flight P2).

Everything after the block build (tools/metro_blocks.py): place the compiled
lots in the live frame, then every post tool, in the order docs/METRO_REBUILD.md
gives, each as its own process with its own log.

    py -3 -I tools/post_metro.py --dry-run            # the steps and their commands
    py -3 -I tools/post_metro.py                      # everything not done yet
    py -3 -I tools/post_metro.py --from lake_sites    # from one step on
    py -3 -I tools/post_metro.py --only rural_life    # one step (even if done)

The lots and mod targets come from the environment, as every post tool reads
them (tools/lots_target.py): SPRINGFIELD_LOTS, SPRINGFIELD_MOD and
SPRINGFIELD_REBUILD=1 must be set by the caller; this refuses without them.

Each step:
- runs only if its done-stamp is missing or was made by other code (the git
  commit, plus uncommitted changes, is part of the stamp), or with --only/--force;
- is refused when free disk on the lots' drive is under MIN_FREE_GB;
- gets SPRINGFIELD_PROCS=--procs (default 4, the user's limit) and the
  matching --processes/--jobs option where the tool has one;
- logs to output/metro/post/logs/<step>.log, and the run stops at the first
  step that exits non-zero (its stamp is not written).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cell_ledger  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
ALIFE = ROOT / "assets" / "legends" / "alife_sites"
STATE = ROOT / "output" / "metro" / "post"
MIN_FREE_GB = 30.0
PY = [sys.executable, "-I"]
KNOX_PY = [str(ROOT / "tools" / "knoxmap" / "KnoxMap" / ".venv" / "Scripts" / "python.exe"), "-I"]
# Every tool here writes only when told to (--write, --live, --apply, --lua);
# without its flag it prints help or plans and exits 0, which this driver would
# have stamped done. FLAGGED lists each such tool and the flag it must carry.
FLAGGED = {"build_mall": "--live", "build_square": "--live",
           "add_breaches": "--write", "cave_caverns": "--write", "add_lake_resort": None,
           "rural_life": None, "street_life": None, "zombie_density": None,
           "move_starts": "--write", "verify_sites": "--lua", "pack_ground": None}


# Who may change what the build or another step made (tools/cell_ledger.py). Anything not
# declared here may only add to open ground; a step that breaks that stops the run.
CAVES = ("add_underground", "add_deep_leg", "add_cave_links", "pentagram", "add_breaches",
         "vanilla_camps", "cave_caverns", "cave_walk")
OWNERSHIP = {
    "add_underground": {"below": True},
    **{c: {"below": True, "over": CAVES} for c in CAVES[1:]},
    "build_mall": {"site": True, "below": True},
    "make_mall_signs": {"over": ("build_mall",)},
    "build_square": {"site": True, "over": ("make_square_props",)},
    "zombie_density": {"density": True},
    "pack_ground": {"pack": True},
}
LEDGER = STATE / "ledger"


def steps(procs: int, jobs_density: int, place: list[str] | None = None,
          project: Path | None = None, origin: tuple[int, int] = (0, 0)) -> list[tuple[str, str, list[str]]]:
    """(name, docs step, command) in run order. project: the KnoxMap project, whose
    landscape bitmap the final audit reads as the block audits do (metro_blocks.audit_job);
    origin: the live square of its pixel 0,0 (lots_target.project_origin: the placed
    lots are in the live frame, the block audits' in the project's)."""
    t = lambda name, *a: PY + [str(TOOLS / f"{name}.py"), *a]   # noqa: E731
    # KnoxMap's own Python for the tools that import its code (pyproj and the rest).
    k = lambda name, *a: KNOX_PY + [str(TOOLS / f"{name}.py"), *a]   # noqa: E731
    p = str(procs)
    return [
        ("place_metro", "5", t("place_metro", *(place or []))),
        ("add_life", "6", k("add_life")),
        # The underground chain round-trips its cells through knoxlots and refuses
        # a cell another tool rewrote (mall, Square, restamp, repairs): it runs on
        # the cells as the compile wrote them (post rehearsal 2026-11-19).
        ("add_underground", "10", t("add_underground")),
        ("add_deep_leg", "10", t("add_deep_leg")),
        ("add_cave_links", "10", t("add_cave_links")),
        ("cave_squares", "10", t("cave_squares", "--processes", p)),
        ("pentagram", "10", t("pentagram")),
        ("add_breaches", "10", t("add_breaches", "--write")),
        ("vanilla_camps", "10", t("vanilla_camps")),
        ("cave_caverns", "10", t("cave_caverns", "--write")),
        ("cave_walk", "10", t("cave_walk")),
        ("build_mall", "7", t("build_mall", "--write", "--live")),
        ("make_mall_signs", "7", t("make_mall_signs")),
        ("make_square_props", "7", t("make_square_props")),
        ("build_square", "7", t("build_square", "--write", "--live")),
        # Restamp and the repairs after it are gone (docs/METRO_HANDOFF.md, decisions
        # 2026-11-19): the build stamps vanilla houses itself. What the repairs fixed
        # is now a gate: each runs read only and fails the run on any finding,
        # which is a bug at its source, not something to patch here.
        ("check_room_only_squares", "9", t("fix_room_only_squares", "--check")),
        ("check_empty_rooms", "9", t("drop_empty_rooms", "--check")),
        # Beds, floors, roof ends and ghost rooms: vanilla KY is not at zero on these (322
        # ghost rooms), so the map's rates
        # are held to vanilla's, measured the same way (vanilla_gates.py --vanilla first).
        ("vanilla_gates", "11", t("vanilla_gates", "--procs", p)),
        ("lake_sites", "11b", t("add_lake_resort", "--write")),
        ("lake_sites_check", "11b", t("add_lake_resort", "--check")),
        ("rural_life", "11c", t("rural_life", "--write", "--jobs", p)),
        ("rural_life_check", "11c", t("rural_life", "--check", "--jobs", p)),
        ("street_life", "11d", t("street_life", "--write", "--jobs", p)),
        ("street_life_check", "11d", t("street_life", "--check", "--jobs", p)),
        ("town_stations", "12", t("town_stations")),
        ("write_town_spawns", "12", k("write_town_spawns")),
        ("move_starts", "12", t("move_starts", "--write")),
        ("springfield_signs", "12", t("make_springfield_signs")),
        ("alife_gen_sites", "12", PY + [str(ALIFE / "gen_sites.py")]),
        ("alife_verify_sites", "12", PY + [str(ALIFE / "verify_sites.py"), "--lua"]),
        ("zombie_density", "12b", t("zombie_density", "--write", "--jobs", str(jobs_density))),
        ("zombie_density_check", "12b", t("zombie_density", "--check")),
        # The last writer: plain natural ground is left to the game's world generator,
        # which gets biome maps; the check holds the map under RealUSA's size
        # (docs/MAP_SIZE_PLAN.md).
        ("pack_ground", "12c", t("pack_ground", "--write", "--jobs", p)),
        ("pack_ground_check", "12c", t("pack_ground", "--check", "--jobs", p)),
        # With the bitmap, a road that ends at a section edge in the map itself is the
        # map's, not a seam (full post run 2026-11-22: 23 such, the block audits had it).
        ("final_audit", "13", t("audit_metro_sections", "--grid", "8", "--audit",
                                "--procs", p, "--json", str(STATE / "final_audit.json"),
                                *(["--bitmap", str(project / f"{project.name}.bmp"), "--bitmap-origin", f"{origin[0]},{origin[1]}"]
                                  if project else []))),
    ]


TOOL_STATE = ROOT / "output" / "restamp"
# The cleanup tools plan into output/fix and read output/audit: state too.
# The tools that rerun from their own backups keep their records and backups here too.
STATE_DIRS = (STATE, TOOL_STATE, ROOT / "output" / "fix", ROOT / "output" / "audit",
              *(ROOT / "output" / "metro" / t for t in ("rural_life", "street_life", "zombie_density", "pack_ground")),
              ROOT / "output" / "lot_backups")
MARKER = "post_lots.json"


def claim_state(lots: Path, archive: bool, fresh: bool = False) -> str | None:
    """None when the state folders are this lots folder's (or new); else why not.
    With archive, another lots folder's state is moved to output/metro/state_archive/
    <stamp>/ first. With fresh, this lots folder's state is moved there too: the run
    starts again from the block build, and records of the old map would make the
    tools refuse or rerun from backups of it (full post run 2026-11-22)."""
    want = os.path.normcase(str(lots.resolve()))
    owners = {}
    for d in STATE_DIRS:
        m = d / MARKER
        if m.is_file():
            owners[d] = json.loads(m.read_text(encoding="utf-8")).get("lots", "")
        elif d.is_dir() and any(d.iterdir()):
            owners[d] = "(unknown: state with no marker)"
    other = owners if fresh else {d: o for d, o in owners.items() if os.path.normcase(o) != want}
    if other and not (archive or fresh):
        lines = "; ".join(f"{d} holds {o}" for d, o in other.items())
        return (f"REFUSED: post state belongs to other lots ({lines}). Its stamps and records "
                f"would make tools skip or refuse cells of {lots}. Run again with --archive-state "
                f"to move it to output/metro/state_archive/.")
    if other:
        dest = ROOT / "output" / "metro" / "state_archive" / time.strftime("%Y%m%d-%H%M%S")
        for d in other:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.move(str(d), str(dest / d.name))
            print(f"archived {d} -> {dest / d.name}")
    for d in STATE_DIRS:
        d.mkdir(parents=True, exist_ok=True)
        (d / MARKER).write_text(json.dumps({"lots": str(lots.resolve()),
                                            "at": time.strftime("%Y-%m-%d %H:%M:%S")}),
                                encoding="utf-8")
    return None


def blocks_clean(project: Path) -> str | None:
    """None when every block of the build (manifest.json) audited clean (status.json,
    tools/metro_blocks.py), else why not. metro_blocks marks a block with defects and
    goes on; the post pipeline must not start on such a map."""
    bdir = project / "blocks_build"
    try:
        manifest = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
        status = json.loads((bdir / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return f"no block build to check in {bdir} ({e})"
    ids = [b["id"] for b in manifest.get("blocks", [])]
    if not ids:
        return f"{bdir / 'manifest.json'} lists no blocks"
    bad = {}
    for bid in ids:
        b = status.get("blocks", {}).get(bid, {})
        if b.get("state") != "audited-clean":
            counts = {k: v for k, v in ((b.get("audit") or {}).get("counts") or {}).items() if v}
            bad[bid] = f"{b.get('state', 'pending')} {counts or ''}".strip()
    if bad:
        first = "; ".join(f"{k}: {v}" for k, v in list(bad.items())[:10])
        return f"{len(bad)} of {len(ids)} blocks are not audited clean ({first})"
    return None


def code_version() -> str:
    """The commit, and whether the tools have uncommitted changes."""
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                          capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "tools", "assets"], cwd=ROOT,
                           capture_output=True, text=True).stdout.strip()
    return head + ("+dirty" if dirty else "")


def free_gb(path: Path) -> float:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(probe).free / 1e9


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from", dest="start", help="start at this step")
    ap.add_argument("--only", help="run just this step")
    ap.add_argument("--force", action="store_true", help="run steps even if stamped done")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--density-jobs", type=int, default=3)
    # A rehearsal on a slice of the map: its own project and region file. The region
    # also reaches every tool through SPRINGFIELD_METRO_JSON (tools/lots_target.py).
    ap.add_argument("--skip", nargs="+", default=[], metavar="STEP",
                    help="leave these steps out (a rehearsal slice without their site); never for the real map")
    ap.add_argument("--archive-state", action="store_true",
                    help="move another lots folder's post state aside first (see claim_state)")
    ap.add_argument("--fresh", action="store_true",
                    help="start again from place_metro: move all post state aside, this lots folder's too")
    ap.add_argument("--project", type=Path, help="place_metro --project")
    ap.add_argument("--region", type=Path, help="place_metro --region and SPRINGFIELD_METRO_JSON")
    args = ap.parse_args(argv)

    place = []
    if args.project:
        place += ["--project", str(args.project)]
    if args.region:
        place += ["--region", str(args.region)]
    if os.environ.get("SPRINGFIELD_LOTS"):
        place += ["--dest", os.environ["SPRINGFIELD_LOTS"], "--replace"]
    sys.path.insert(0, str(TOOLS))
    import generate_metro as GM
    import lots_target
    plan = steps(args.procs, args.density_jobs, place, args.project or GM.PROJECT,
                 lots_target.project_origin() if os.environ.get("SPRINGFIELD_LOTS") else (0, 0))
    names = [n for n, _s, _c in plan]
    for want in (args.start, args.only):
        if want and want not in names:
            print(f"unknown step {want!r}; steps: {', '.join(names)}")
            return 2
    bad = [n for n in args.skip if n not in names]
    if bad:
        print(f"unknown step(s) to skip: {bad}")
        return 2
    if args.skip:
        print(f"skipping {', '.join(args.skip)} (rehearsal; the real map runs every step)")
        plan = [s for s in plan if s[0] not in args.skip]
    if args.only:
        plan = [s for s in plan if s[0] == args.only]
    elif args.start:
        # From the step's place in the full order: everything after it that is
        # not skipped. (Indexing the filtered list by the full list's position
        # once started two steps late and left the Square out without a word.)
        after = set(names[names.index(args.start):])
        plan = [s for s in plan if s[0] in after]

    if args.dry_run:
        for name, docs, cmd in plan:
            print(f"{docs:>4}  {name:22} {' '.join(cmd[2:])}")
        return 0

    missing = [v for v in ("SPRINGFIELD_LOTS", "SPRINGFIELD_MOD") if not os.environ.get(v)]
    if missing or os.environ.get("SPRINGFIELD_REBUILD") != "1":
        print(f"REFUSED: set SPRINGFIELD_LOTS, SPRINGFIELD_MOD and SPRINGFIELD_REBUILD=1 "
              f"(missing: {', '.join(missing) or 'SPRINGFIELD_REBUILD'})")
        return 2
    lots = Path(os.environ["SPRINGFIELD_LOTS"])
    # The post tools keep progress outside the lots: this driver's stamps
    # (output/metro/post) and the tools' own records (output/restamp:
    # restamp_city's done-journal, the lake sites' written hashes, cave and
    # pentagram files...). Run against other lots, they would skip cells or
    # refuse. Both folders belong to one lots folder; another one is refused
    # until --archive-state moves them aside.
    if any(n == "place_metro" for n, _d, _c in plan):
        # The post steps start from the block build: only from one that audited clean.
        sys.path.insert(0, str(TOOLS))
        import generate_metro as GM
        why = blocks_clean(args.project or GM.PROJECT)
        if why:
            print(f"REFUSED: {why}")
            return 2
    if args.fresh and (args.only or args.start not in (None, "place_metro")):
        print("REFUSED: --fresh starts at place_metro; it takes no --from or --only")
        return 2
    refused = claim_state(lots, args.archive_state, args.fresh)
    if refused:
        print(refused)
        return 2
    logs = STATE / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    version = code_version()
    env = dict(os.environ, SPRINGFIELD_PROCS=str(args.procs), PYTHONHASHSEED="0")
    if args.region:
        env["SPRINGFIELD_METRO_JSON"] = str(args.region.resolve())
    if args.project:
        # Every tool that reads the KnoxMap project (lots_target.knox_project).
        env["SPRINGFIELD_PROJECT"] = str(args.project.resolve())
    t_all = time.time()
    for name, docs, cmd in plan:
        stamp = STATE / f"{name}.done.json"
        if stamp.is_file() and not (args.force or args.only):
            got = json.loads(stamp.read_text(encoding="utf-8"))
            if got.get("code") == version:
                print(f"{time.strftime('%H:%M:%S')} {name}: done ({got.get('seconds')}s), skipped")
                continue
        gb = free_gb(lots)
        if gb < MIN_FREE_GB:
            print(f"{time.strftime('%H:%M:%S')} STOP before {name}: {gb:.0f} GB free on the lots' "
                  f"drive, under {MIN_FREE_GB:.0f}")
            return 3
        print(f"{time.strftime('%H:%M:%S')} {name} (step {docs}): {' '.join(cmd[2:])}", flush=True)
        t0 = time.time()
        with open(logs / f"{name}.log", "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {version} {' '.join(cmd)}\n")
            fh.flush()
            proc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT)
        secs = round(time.time() - t0, 1)
        if proc.returncode != 0:
            print(f"{time.strftime('%H:%M:%S')} FAILED {name} exit {proc.returncode} after {secs}s; "
                  f"log {logs / (name + '.log')}")
            return 1
        # The step's changes, square by square, against what it may change (cell_ledger).
        led = cell_ledger.Ledger(lots, LEDGER)
        if name == "place_metro":
            print(f"{time.strftime('%H:%M:%S')} ledger: {led.start()} lot files are the build's", flush=True)
        else:
            if not led.record.is_file():
                print(f"STOP before accepting {name}: no ledger (run from place_metro)")
                return 1
            bad = led.check(name, OWNERSHIP, args.procs)
            if bad:
                print(f"{time.strftime('%H:%M:%S')} REFUSED {name}: it changed what it does not own "
                      f"({len(bad)} findings, first ones):")
                for line in bad[:20]:
                    print("   ", line)
                return 1
        if name == "final_audit":
            print(f"{time.strftime('%H:%M:%S')} ledger: sealed {led.seal()} lot files read-only", flush=True)
        stamp.write_text(json.dumps({"code": version, "seconds": secs, "free_gb": round(gb, 1),
                                     "at": time.strftime("%Y-%m-%d %H:%M:%S")}),
                         encoding="utf-8")
        print(f"{time.strftime('%H:%M:%S')} {name}: OK in {secs}s", flush=True)
    print(f"{time.strftime('%H:%M:%S')} post pipeline done in {time.time() - t_all:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
