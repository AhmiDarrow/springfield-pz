"""Generate, build and compile the Springfield metro region as one KnoxMap map.

The whole KnoxMap pipeline for map "SpringfieldMetro", without the HTTP server
and without install (docs/METRO_REBUILD.md, steps 2-4):

    placement   placement.json: standalone, cell 0,0 (lots come out at 0,0;
                tools/place_metro.py renames them into the live frame)
    generate    POST /api/generate through the Flask app's test client, with
                the real city's bbox; settings = the main checkout's
                output/SpringfieldMO/settings.json plus metro_warp,
                credit_lettering=0, align_streets=0 and the city's exact
                rotate_degrees. OSM is read from the local Missouri PBF
                (KNOXMAP_OSM_SOURCE=extract, KNOXMAP_PBF_FILE), never Overpass.
                Microsoft roofprints (fill_gaps) come from the local caches
                when they cover the box. The region is drawn in sections
                (generator/sectioned.py): this stage is the global pass only
                (every vector decision, and a plan per section).
    sections    each section drawn in its own process (python -m
                generator.sectioned window), --section-jobs at a time, each
                killed above --section-cap-gb; a finished section is kept, so
                a rerun only draws what is left
    finalize    the preview, the sections' bridge tiles, <map>_info.json
    buildings   python -m knoxbuild <project>, KNOXBUILD_WORKERS and
                KNOX_ROOM_SOLVER_PROCESSES from the arguments (its front paths
                and yards are drawn in sections too, up to
                --build-section-jobs at a time, sized and capped to fit
                beside the build process under the stage's cap:
                KNOXBUILD_TREE_CAP_GB, knoxbuild/sections.fit_yards)
    compile     tools/compile_bands.py (Rust knoxlots) into <project>/lots,
                each band in its own folder under <project>/.bandwork/run-*,
                deleted once its cells are moved into lots/

The buildings and compile stages here run the whole map in one go. After
finalize, tools/metro_blocks.py runs the same two stages block by block
(12 x 12 lot cells, downtown first; a failed block is redone alone) and
writes the same files.

Memory: every stage, all its processes together (a venv python.exe is a
launcher with the real interpreter as its child, so always the process
tree), is killed above --stage-cap-gb (default 8 GB: docs/METRO_REBUILD.md,
a job stays under ~8 GB). Inside it the parts share it:
  * generate sections: together under the stage cap less 0.5 GB for the
    runner; past it the newest is stopped and drawn again later with one
    job fewer. One section alone fails above --section-cap-gb (default: that
    whole budget).
  * yard sections (buildings): sized and run to fit beside the build process
    (KNOXBUILD_TREE_CAP_GB); --section-cap-gb also caps each, if given.
  * compile bands: --cap-gb each (default stage cap / --compile-jobs).
--generate-cap-gb and --build-cap-gb override the stage cap for those stages
(--build-cap-gb defaults to 14 GB: the metro's build process alone is
extrapolated at 7-10 GB).

Each stage is skipped when its outputs exist and are newer than its inputs
(and were made with the same parameters); --force reruns it. Logs go to
<logs>/<stage>.log and <logs>/generate_metro.log (--logs, default
output/metro/logs).

    py -3 -I tools/generate_metro.py                     # every stage due
    py -3 -I tools/generate_metro.py --stage compile     # one stage
    py -3 -I tools/generate_metro.py --dry-run           # say what would run

--project may be any folder: KnoxMap writes the map into the project's parent
folder (as its output folder) under the project's name.

The stages run in a KnoxMap Python (--knox-python, default the worktree's
KnoxMap .venv); this script itself only needs the standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
TOOLS = WT / "tools"
KNOX = TOOLS / "knoxmap" / "KnoxMap"
sys.path.insert(0, str(TOOLS))
from lots_target import MAIN_CHECKOUT  # noqa: E402

MAIN = MAIN_CHECKOUT
MAIN_KNOX = MAIN / "tools" / "knoxmap" / "KnoxMap"
MAP_NAME = "SpringfieldMetro"
PROJECT = KNOX / "output" / MAP_NAME
REGION = TOOLS / "metro_region.json"
LOGS = WT / "output" / "metro" / "logs"
# The old city build's settings.json, frozen in the repo (the old build's output is gone).
SOURCE_SETTINGS = TOOLS / "metro_settings.json"
PBF = KNOX / "cache" / "extracts" / "us_missouri.osm.pbf"
DEFAULT_PYTHON = KNOX / ".venv" / "Scripts" / "python.exe"
# Vanilla Kentucky's barns as .tbx files (tools/vanilla_barns.py), for the farms.
BARN_LIBRARY = WT / "output" / "vanilla_library" / "barns"
# And her detached houses (tools/vanilla_houses.py), for the house plots.
HOUSE_LIBRARY = WT / "output" / "vanilla_library" / "houses"
# Sites the mall and the lake resorts lay whole (tools/feature_sites.py): kept clear.
KEEP_CLEAR = WT / "output" / "metro" / "keep_clear.json"
ROOF_CACHES = [WT / "output" / "metro" / "SpringfieldMetro_microsoft.json.gz",
               WT / "output" / "metro" / "roofcache" / "_metro_microsoft.json.gz",
               WT / "output" / "metro" / "roofcache" / "SpringfieldMO_microsoft.json.gz"]

# The real city, exactly as SpringfieldMO_info.json has it. The warp setting
# decides the canvas; this box only anchors the city's projection.
CITY_BBOX = {"south": 37.0887889, "west": -93.4132228,
             "north": 37.2769839, "east": -93.1784958}
# SpringfieldMO_info.json "rotation". generation.py computes
#   rotation = (-dominant_road_angle if align_streets) + rotate_degrees
# so align_streets=0 and rotate_degrees=this gives the city's turn exactly;
# align_streets=1 would measure a new angle from the region's roads.
CITY_ROTATION = 1.3131578246131976
LOT = 256
STAGES = ("placement", "generate", "sections", "finalize", "buildings", "compile")
# What the PC can spare while the user plays on it: processes at once.
MAX_PROCESSES = 6
# ... and memory: what one stage (all its processes) may hold, in GB
# (docs/METRO_REBUILD.md: about 16 GB is free; a job stays under ~8 GB).
STAGE_CAP_GB = 8.0
# Kept out of the section caps for the process that runs the sections.
RUNNER_GB = 0.5
# The buildings stage's cap: the metro's build process is extrapolated at
# 7-10 GB, with its yard sections fitted beside it.
BUILD_CAP_GB = 14.0
STAMPS = "metro_stages.json"


# ---- logging -------------------------------------------------------------------

def log(msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
    print(line, flush=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    with (LOGS / "generate_metro.log").open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def set_logs(path: Path) -> None:
    global LOGS
    LOGS = Path(path)


class StageFailed(RuntimeError):
    pass


# ---- stamps and freshness ------------------------------------------------------

def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(part, path)


def _key(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def fresh(project: Path, stage: str, key: str, inputs: list[Path],
          outputs: list[Path]) -> tuple[bool, str]:
    """(skip?, why): outputs all there, newer than every input, same key."""
    stamp = (_read_json(project / STAMPS, {}) or {}).get(stage)
    if not stamp:
        return False, "never finished"
    if stamp.get("key") != key:
        return False, "parameters changed"
    out_times = [_mtime(p) for p in outputs]
    if any(t is None for t in out_times):
        missing = [p.name for p, t in zip(outputs, out_times) if t is None]
        return False, f"missing {', '.join(missing)}"
    in_times = [_mtime(p) for p in inputs]
    if any(t is None for t in in_times):
        missing = [p.name for p, t in zip(inputs, in_times) if t is None]
        return False, f"input missing {', '.join(missing)}"
    newest_in = max(in_times, default=0.0)
    oldest_out = min(min(out_times), float(stamp.get("finished", 0)))
    if oldest_out < newest_in:
        return False, "an input is newer than the outputs"
    return True, "up to date"


def mark(project: Path, stage: str, key: str) -> None:
    stamps = _read_json(project / STAMPS, {}) or {}
    stamps[stage] = {"key": key, "finished": time.time(),
                     "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    # Later stages are made from this one: forget them.
    for later in STAGES[STAGES.index(stage) + 1:]:
        stamps.pop(later, None)
    _write_json(project / STAMPS, stamps)


def invalidate(project: Path, stage: str) -> None:
    """A stage is about to change its outputs: until it finishes (mark), it
    and every later stage are not up to date, whatever happens to this run."""
    stamps = _read_json(project / STAMPS, {}) or {}
    gone = [s for s in STAGES[STAGES.index(stage):] if s in stamps]
    if gone:
        for s in gone:
            stamps.pop(s)
        _write_json(project / STAMPS, stamps)


# ---- the KnoxMap Python ----------------------------------------------------------

def knox_env(args, extra: dict | None = None) -> dict:
    env = dict(os.environ)
    # The worktree has no knoxmap_config.json or vendor/ (git-ignored): the map
    # tools (Rules.txt) and the game folder come from the main checkout's config.
    sys.path.insert(0, str(TOOLS))
    from compile_bands import main_config_env
    for name, value in main_config_env().items():
        env.setdefault(name, value)
    paths = [p for p in (args.knox_pythonpath or "").split(os.pathsep) if p]
    if paths:
        env["PYTHONPATH"] = os.pathsep.join(paths + [env.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    env.update({"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
                "KNOXMAP_NO_MOD_TILES": "1", "KNOX_PYTHON": args.knox_python,
                # KnoxMap iterates sets of strings in places; a fixed hash seed
                # makes every run (and every section process) take one order.
                "PYTHONHASHSEED": "0"})
    # The road and rail searches (knoxroute) are not built in a worktree: the
    # main checkout's binary is the same code, only run.
    # The build plans basements only when it sees the Rust compiler
    # (tools/compile_map.default_backend): the one the compile stage uses.
    if "KNOXLOTS" not in env and Path(args.knoxlots).is_file():
        env["KNOXLOTS"] = str(args.knoxlots)
    if "KNOXROUTE" not in env and not (KNOX / "knoxroute.exe").exists():
        main_route = MAIN_KNOX / "knoxroute.exe"
        if main_route.exists():
            env["KNOXROUTE"] = str(main_route)
    env.update(extra or {})
    return env


def preflight(args, modules: list[str]) -> None:
    """The KnoxMap Python starts and imports what the stage needs."""
    probe = "import " + ", ".join(modules)
    try:
        proc = subprocess.run([args.knox_python, "-c", probe], cwd=str(KNOX),
                              env=knox_env(args), capture_output=True, text=True,
                              timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StageFailed(f"KnoxMap Python {args.knox_python} did not start: {exc}")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise StageFailed(
            f"KnoxMap Python {args.knox_python} cannot `{probe}`: {' | '.join(tail)}. "
            f"Pass --knox-python (and --knox-pythonpath for its site-packages), "
            f"or set KNOX_PYTHON / KNOX_PYTHONPATH.")


def run_logged(args, stage: str, cmd: list[str], env: dict, cwd: Path,
               cap_gb: float | None = None) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    path = LOGS / f"{stage}.log"
    log(f"{stage}: {' '.join(cmd)}  (log {path})")
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(cmd)}\n")
        fh.flush()
        proc = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdout=fh,
                                stderr=subprocess.STDOUT)
        peak = 0
        while proc.poll() is None:
            if cap_gb:
                ws = tree_working_set(proc.pid)
                peak = max(peak, ws)
                if ws > cap_gb * 2**30:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True)
                    proc.wait()
                    raise StageFailed(f"{stage} passed the {cap_gb:g} GB cap "
                                      f"({ws / 2**30:.1f} GB); killed")
            time.sleep(2)
    if peak:
        log(f"{stage}: peak {peak / 2**30:.2f} GB (process tree, cap {cap_gb:g} GB)")
    if proc.returncode != 0:
        raise StageFailed(f"{stage} exited {proc.returncode}; see {path}")


_MEMWATCH = None


def _memwatch():
    """KnoxMap's generator/memwatch.py (standard library only), loaded by
    path so this plain Python does not import KnoxMap's packages."""
    global _MEMWATCH
    if _MEMWATCH is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "metro_memwatch", str(KNOX / "generator" / "memwatch.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MEMWATCH = module
    return _MEMWATCH


def tree_working_set(pid: int) -> int:
    """Working set of a process and everything it started (bytes)."""
    try:
        return _memwatch().tree_working_set(pid)
    except Exception:              # noqa: BLE001 - fall back to the CIM query
        sys.path.insert(0, str(TOOLS))
        from compile_bands import tree_bytes
        return tree_bytes(pid)


def stage_cap(args, own: float | None = None) -> float:
    """The cap of a stage: its own option if given, else --stage-cap-gb."""
    return float(own) if own else float(args.stage_cap_gb)


def section_budget(args) -> float:
    """What the generate sections running at once may hold together: the
    stage's cap less the runner's share. Past it the runner stops the newest
    section and draws it again later with one job fewer
    (generator/sectioned.run_sections), so the stage stays under its cap."""
    return round(max(0.5, args.stage_cap_gb - RUNNER_GB), 2)


def section_cap(args) -> float:
    """The cap of one generate section, which fails the run: --section-cap-gb,
    else the whole budget (a section running alone may use it all)."""
    if args.section_cap_gb:
        return min(float(args.section_cap_gb), section_budget(args))
    return section_budget(args)


def band_cap(args) -> float:
    """compile_bands' cap per band: --cap-gb, else the stage's cap shared by
    the bands compiled at once."""
    if args.cap_gb:
        return float(args.cap_gb)
    return round(max(0.5, args.stage_cap_gb / max(1, args.compile_jobs)), 2)


# ---- stage: placement ------------------------------------------------------------

def placement_wanted() -> dict:
    # The same file knoxbuild/placement.py save(..., (0, 0), standalone_flag=True) writes.
    return {"cell_x": 0, "cell_y": 0, "standalone": True}


def stage_placement(args, project: Path) -> None:
    path = project / "placement.json"
    if _read_json(path) == placement_wanted() and not args.force:
        log("placement: up to date (standalone, cell 0,0)")
        return
    pzw = project / f"{project.name}.pzw"
    if pzw.exists():
        head = pzw.read_text(encoding="utf-8", errors="replace")[:4096]
        if '<worldOrigin origin="0,0"/>' not in head:
            raise StageFailed(f"{pzw} is placed elsewhere; delete the project or "
                              f"move it to 0,0 first")
    if args.dry_run:
        log(f"placement: would write {path}")
        return
    project.mkdir(parents=True, exist_ok=True)
    _write_json(path, placement_wanted())
    mark(project, "placement", "standalone-0-0")
    log(f"placement: wrote {path}")


# ---- stage: generate -------------------------------------------------------------

def generate_settings(args) -> dict:
    base = _read_json(SOURCE_SETTINGS)
    if not isinstance(base, dict):
        raise StageFailed(f"cannot read {SOURCE_SETTINGS}")
    settings = dict(base)
    settings.update({
        "metro_warp": str(args.region.resolve()),
        "credit_lettering": 0,
        "align_streets": 0,
        "rotate_degrees": CITY_ROTATION,
    })
    return settings


def generate_request(args, project: Path) -> dict:
    return {"mapName": project.name, **CITY_BBOX, "metersPerTile": 1,
            "kindOfPlace": "city", "settings": generate_settings(args)}


def section_env(args) -> dict:
    """How the region is cut into sections (generator/sectioned.py)."""
    env = {"KNOXMAP_SECTIONS_EXTERNAL": "1",
           "KNOXMAP_SECTION_MARGIN": str(args.section_margin)}
    if args.section_grid:
        env["KNOXMAP_SECTION_GRID"] = args.section_grid
    else:
        env["KNOXMAP_SECTION_TILES"] = str(args.section_tiles)
    return env


def section_key(args) -> dict:
    return {"grid": args.section_grid or None,
            "tiles": None if args.section_grid else args.section_tiles,
            "margin": args.section_margin}


def generate_io(args, project: Path):
    name = project.name
    inputs = [args.region, SOURCE_SETTINGS, args.pbf]
    outputs = [project / "sections" / "manifest.json", project / f"{name}.bmp",
               project / f"{name}_veg.bmp", project / f"{name}_buildings.geojson",
               project / "settings.json"]
    return inputs, outputs


# ---- stages: sections, finalize ------------------------------------------------------

def sections_left(project: Path) -> tuple[list[int], int]:
    """(indexes of the sections not drawn yet, how many there are)."""
    man = _read_json(project / "sections" / "manifest.json", {}) or {}
    want = [int(s["index"]) for s in man.get("sections") or []]
    return [i for i in want if not (project / "sections" / f"done_{i}.json").is_file()], len(want)


def stage_sections(args, project: Path) -> None:
    """Every section not drawn yet; a section already done is kept. Drawing
    any rewrites <map>.bmp and _veg.bmp (the build's paths and drives go), so
    finalize, buildings and compile are due again afterwards."""
    manifest = project / "sections" / "manifest.json"
    cap = section_cap(args)
    if args.dry_run:
        left, total = sections_left(project)
        if args.force:
            left = list(range(total))
        log(f"sections: would draw {len(left)} of {total} sections of {manifest}, "
            f"up to {args.section_jobs} at a time, {section_budget(args):g} GB together, "
            f"cap {cap:g} GB each (stage cap {stage_cap(args):g} GB)")
        return
    if not manifest.is_file():
        raise StageFailed(f"no {manifest}; run --stage generate")
    if args.force:
        for done in (project / "sections").glob("done_*.json"):
            done.unlink()
    left, total = sections_left(project)
    if not left:
        log(f"sections: all {total} drawn")
        return
    # From here the bitmaps change: what was made from them is stale even if
    # this run fails.
    invalidate(project, "sections")
    preflight(args, ["numpy", "PIL", "shapely", "pyproj"])
    cmd = [args.knox_python, "-u", "-m", "generator.sectioned", "run", str(project),
           f"--jobs={args.section_jobs}", f"--cap-gb={cap:g}",
           f"--budget-gb={section_budget(args):g}"]
    # The runner watches each section's process tree (killed over its cap)
    # and keeps the sections together under the budget; the whole stage is
    # capped too, as the last word.
    run_logged(args, "sections", cmd, knox_env(args), KNOX, cap_gb=stage_cap(args))
    left, total = sections_left(project)
    if left:
        raise StageFailed(f"sections finished with {len(left)} of {total} not drawn: {left[:10]}")
    mark(project, "sections", _key({"sections": section_key(args), "total": total}))
    log(f"sections: all {total} drawn")


def stage_finalize(args, project: Path) -> None:
    info = project / f"{project.name}_info.json"
    stamp = (_read_json(project / STAMPS, {}) or {}).get("finalize")
    # A section drawn after the last finalize (by any run) makes it stale.
    drawn = [_mtime(p) or 0.0 for p in (project / "sections").glob("done_*.json")]
    newer = bool(stamp) and max(drawn, default=0.0) > float(stamp.get("finished", 0))
    if stamp and info.exists() and not newer and not args.force:
        log("finalize: up to date")
        return
    if args.dry_run:
        log("finalize: would write the preview, structures.json and _info.json"
            + (" (a section was drawn after the last one)" if newer else ""))
        return
    invalidate(project, "finalize")
    preflight(args, ["numpy", "PIL"])
    cmd = [args.knox_python, "-u", "-m", "generator.sectioned", "finalize", str(project)]
    run_logged(args, "finalize", cmd, knox_env(args), KNOX, cap_gb=stage_cap(args))
    check_generated(args, project)
    mark(project, "finalize", "sections")
    log("finalize: done")


# generator/pz_colors.py SPAWN_MAP_SCALE: the spawn map is a pixel to 10 x 10 tiles.
SPAWN_MAP_SCALE = 10
# Disk kept free past the bitmaps (generator/sectioned.DISK_SPARE).
DISK_SPARE_GB = 4.0


def bitmap_bytes(width: int, height: int) -> int:
    """What generator/sectioned.prepare's full bitmaps take on disk: four
    24-bit (ground, ground base, veg, veg base), the 8-bit road classes and
    the spawn map (knoxbuild/bitmaps.create_bmp)."""
    def bmp(w, h, bpp, palette=0):
        return 54 + palette + (w * bpp + 3) // 4 * 4 * h
    return (4 * bmp(width, height, 3) + bmp(width, height, 1, 1024)
            + bmp(width // SPAWN_MAP_SCALE, height // SPAWN_MAP_SCALE, 3))


def canvas_problems(args, project: Path) -> list[str]:
    """Why the region's canvas cannot be generated here, found in seconds
    rather than after the global pass: no knoxmap_canvas, a side no BMP can
    hold, or too little disk for the bitmaps."""
    region = _read_json(args.region, {}) or {}
    canvas = region.get("knoxmap_canvas")
    if not canvas:
        return [f"{args.region} has no knoxmap_canvas"]
    w, h = int(canvas[0]), int(canvas[1])
    if not (0 < w <= 0x7FFFFFFF and 0 < h <= 0x7FFFFFFF):
        return [f"knoxmap_canvas {w}x{h}: no BMP holds it"]
    need = bitmap_bytes(w, h)
    old = sum(p.stat().st_size for p in project.glob("*.bmp") if p.is_file())
    folder = project if project.exists() else project.parent
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    free = shutil.disk_usage(str(folder)).free
    want = max(0, need - old) + DISK_SPARE_GB * 2**30
    if free < want:
        return [f"knoxmap_canvas {w}x{h}: the bitmaps take {need / 2**30:.1f} GB; "
                f"{free / 2**30:.1f} GB is free on the disk of {folder} "
                f"({want / 2**30:.1f} GB wanted)"]
    log(f"generate: canvas {w}x{h}, bitmaps {need / 2**30:.1f} GB, "
        f"{free / 2**30:.0f} GB free")
    return []


def stage_generate(args, project: Path) -> None:
    request = generate_request(args, project)
    key = _key({"request": request, "sections": section_key(args)})
    inputs, outputs = generate_io(args, project)
    ok, why = fresh(project, "generate", key, inputs, outputs)
    if ok and not args.force:
        log(f"generate: {why}")
        return
    log(f"generate: due ({'forced' if args.force else why})")
    problems = []
    if not args.region.is_file():
        problems.append(f"no {args.region}: without metro_warp KnoxMap would "
                        f"generate the city alone")
    if not args.pbf.is_file():
        problems.append(f"no OSM extract at {args.pbf}")
    problems += canvas_problems(args, project)
    osm_cached = (project / f"{project.name}_turned_osm.json.gz").exists()
    modules = ["flask", "numpy", "pyproj", "shapely", "PIL"]
    if not osm_cached:
        modules.append("osmium")         # generator/extract.py reads the PBF with it
    if args.dry_run:
        for problem in problems:
            log(f"generate: WOULD FAIL - {problem}")
        log(f"generate: would POST /api/generate {json.dumps(request)}")
        return
    if problems:
        raise StageFailed("; ".join(problems))
    preflight(args, modules)
    if _read_json(project / "placement.json") != placement_wanted():
        raise StageFailed("placement.json is not standalone 0,0; run --stage placement")
    request_path = project / "metro_generate_request.json"
    reply_path = project / "metro_generate_reply.json"
    _write_json(request_path, request)
    if reply_path.exists():
        reply_path.unlink()
    env = knox_env(args, {"KNOXMAP_OSM_SOURCE": "extract",
                          "KNOXMAP_PBF_FILE": str(args.pbf), **section_env(args)})
    cmd = [args.knox_python, "-u", str(Path(__file__).resolve()), "--_generate-worker",
           str(request_path), str(reply_path), "--_output-dir", str(project.parent)]
    for cache in args.roof_cache:
        cmd += ["--roof-cache", str(cache)]
    if args.offline_roofs:
        cmd.append("--offline-roofs")
    invalidate(project, "generate")
    run_logged(args, "generate", cmd, env, KNOX, cap_gb=stage_cap(args, args.generate_cap_gb))
    reply = _read_json(reply_path, {}) or {}
    if reply.get("status", 500) >= 400:
        raise StageFailed(f"generate answered {reply.get('status')}: {reply.get('body')}")
    body = reply.get("body") or {}
    if request["settings"].get("fill_gaps") and body.get("overtureError"):
        raise StageFailed(f"generate lost the roofprints: {body['overtureError']}")
    if not (project / "sections" / "manifest.json").is_file():
        raise StageFailed("generate wrote no section plan (sections/manifest.json)")
    mark(project, "generate", key)
    log(f"generate: done {body.get('width')}x{body.get('height')} tiles, "
        f"{body.get('featureCount')} features, rotation {body.get('rotation')}")


def check_generated(args, project: Path) -> None:
    saved = _read_json(project / "settings.json", {}) or {}
    if saved.get("credit_lettering") != 0:
        raise StageFailed("settings.json lost credit_lettering=0 (knoxbuild/settings.py?)")
    if not saved.get("metro_warp"):
        raise StageFailed("settings.json lost metro_warp (knoxbuild/settings.py?)")
    info = _read_json(project / f"{project.name}_info.json", {}) or {}
    rotation = info.get("rotation")
    if rotation is None or abs(float(rotation) - CITY_ROTATION) > 1e-12:
        raise StageFailed(f"info rotation {rotation} is not the city's {CITY_ROTATION}")
    region = _read_json(args.region, {}) or {}
    canvas = region.get("knoxmap_canvas")
    if canvas:
        got = [info.get("width_tiles", 0), info.get("height_tiles", 0)]
        if got != [int(canvas[0]), int(canvas[1])]:
            raise StageFailed(f"canvas {got[0]}x{got[1]} is not the region's knoxmap_canvas "
                              f"{canvas[0]}x{canvas[1]}: the warp was not applied")


def _covered(box, boxes, steps: int = 41) -> bool:
    """Every point of a (south, west, north, east) box lies in one of `boxes`
    (sampled on a grid that includes the edges)."""
    s, w, n, e = box
    for i in range(steps):
        lat = s + (n - s) * i / (steps - 1)
        for j in range(steps):
            lon = w + (e - w) * j / (steps - 1)
            if not any(b[0] <= lat <= b[2] and b[1] <= lon <= b[3] for b in boxes):
                return False
    return True


def local_roofs(box, roof_caches: list[str]) -> list[dict] | None:
    """Microsoft roofprints for (south, west, north, east) from the local
    caches (generator/msbuildings.py format), or None when together they do
    not cover the box. Same rows, same corner-inside rule as a download."""
    import gzip

    from generator import msbuildings

    south, west, north, east = box
    found = []
    for path in roof_caches:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError):
            continue
        bbox = payload.get("bbox")
        if isinstance(bbox, list) and len(bbox) == 4:
            found.append((path, bbox, payload.get("buildings") or []))
    if not found or not _covered(box, [b for _p, b, _r in found]):
        return None
    rows, seen = [], set()
    for _path, _bbox, cached in found:
        for row in cached:
            shape = row.get("geometry") or {}
            if not msbuildings._touches(shape, south, west, north, east):
                continue
            sig = json.dumps(shape, sort_keys=True)
            if sig in seen:
                continue
            seen.add(sig)
            rows.append(row)
    print(f"roofprints: {len(rows)} from local caches "
          f"{[os.path.basename(p) for p, _b, _r in found]} for {box}", flush=True)
    return rows


def _generate_worker(request_path: str, reply_path: str, roof_caches: list[str],
                     offline: bool, output_dir: str | None = None) -> int:
    """Runs inside the KnoxMap Python, cwd KnoxMap: the Flask app in-process."""
    # The repo's tools/ folder must not shadow KnoxMap's own modules.
    sys.path[:] = [p for p in sys.path if p and Path(p).resolve() != TOOLS]
    sys.path.insert(0, str(KNOX))
    os.chdir(KNOX)
    request = json.loads(Path(request_path).read_text(encoding="utf-8"))

    if output_dir:
        # The map goes where --project says: its parent is KnoxMap's output.
        from web import common
        out = Path(output_dir).resolve()
        out.mkdir(parents=True, exist_ok=True)
        common.OUTPUT_DIR = out

    from generator import msbuildings, overture
    original_fetch = msbuildings.fetch
    if offline:
        # Offline means offline: Overture (a DuckDB download) is never the
        # fallback when the local roofprint caches fall short.
        def no_overture(*_a, **_k):
            raise RuntimeError("offline roofprints: no Overture download")
        overture.add_missing = no_overture

    def local_fetch(south, west, north, east, should_stop=None):
        rows = local_roofs((south, west, north, east), roof_caches)
        if rows is not None:
            return rows
        if offline:
            raise RuntimeError(f"no local roofprint cache covers {(south, west, north, east)}")
        print("roofprints: local caches do not cover the box; downloading", flush=True)
        return original_fetch(south, west, north, east, should_stop=should_stop)

    msbuildings.fetch = local_fetch

    import app as knox_app
    client = knox_app.app.test_client()
    t0 = time.time()
    resp = client.post("/api/generate", json=request)
    body = resp.get_json(silent=True)
    if body is None:
        body = resp.get_data(as_text=True)[:4000]
    reply = {"status": resp.status_code, "seconds": round(time.time() - t0, 1),
             "body": body}
    Path(reply_path).write_text(json.dumps(reply, indent=2), encoding="utf-8")
    print(f"generate status {resp.status_code} in {reply['seconds']}s", flush=True)
    return 0 if resp.status_code < 400 else 1


# ---- stage: buildings ------------------------------------------------------------

def buildings_io(project: Path):
    name = project.name
    inputs = [project / f"{name}_info.json", project / f"{name}_buildings.geojson"]
    # A section drawn again rewrote the ground the build drew its paths on.
    inputs += sorted((project / "sections").glob("done_*.json"))
    outputs = [project / f"{name}.pzw", project / f"{name}_placements.csv"]
    return inputs, outputs


def barn_library_sets() -> list[str]:
    """The vanilla barns the farms stamp (tools/vanilla_barns.py), when they
    have been cut: without them every barn is generated."""
    return ([f"barn_library={BARN_LIBRARY}"] if (BARN_LIBRARY / "index.json").is_file()
            else []) + ([f"house_library={HOUSE_LIBRARY}"]
                        if (HOUSE_LIBRARY / "index.json").is_file() else []) + [
        f"keep_clear={KEEP_CLEAR}"]      # required: the build stops if the file is missing


# Springfield ships SpringfieldSave.jar (ZombieBuddy, required), which makes the
# game's save buffer 64 MiB; the build may fill 56 MB of it (knoxbuild
# save_budget), not the stock 9 MB, so it never thins interiors to fit a
# buffer the map does not have.
SAVE_BUDGET_MB = 56


def build_sets(args) -> list[str]:
    sets = ["credit_lettering=0", f"metro_warp={args.region.resolve()}", *barn_library_sets(),
            f"save_budget_mb={SAVE_BUDGET_MB}", "pz_scale=1"]
    if args.room_solver is not None:
        sets.append(f"room_solver={args.room_solver}")
    return sets


def stage_buildings(args, project: Path) -> None:
    key = _key({"sets": build_sets(args), "sections": section_key(args)})
    inputs, outputs = buildings_io(project)
    ok, why = fresh(project, "buildings", key, inputs, outputs)
    if ok and not args.force:
        log(f"buildings: {why}")
        return
    log(f"buildings: due ({'forced' if args.force else why})")
    cmd = [args.knox_python, "-u", "-m", "knoxbuild", str(project)]
    for item in build_sets(args):
        cmd += ["--set", item]
    cap = stage_cap(args, args.build_cap_gb)
    extra = {"KNOXBUILD_WORKERS": str(args.workers),
             "KNOX_ROOM_SOLVER_PROCESSES": str(args.solver_processes),
             "KNOXBUILD_SECTION_JOBS": str(args.build_section_jobs),
             # The build process and its yard sections together: the yards
             # are sized and run so they fit beside it (sections.fit_yards).
             "KNOXBUILD_TREE_CAP_GB": f"{cap:g}",
             **{k.replace("KNOXMAP_", "KNOXBUILD_"): v
                for k, v in section_env(args).items()
                if k != "KNOXMAP_SECTIONS_EXTERNAL"}}
    if args.section_cap_gb:
        extra["KNOXBUILD_SECTION_CAP_GB"] = f"{args.section_cap_gb:g}"
    env = knox_env(args, extra)
    if args.dry_run:
        log(f"buildings: would run {' '.join(cmd)} with KNOXBUILD_WORKERS={args.workers} "
            f"KNOX_ROOM_SOLVER_PROCESSES={args.solver_processes} "
            f"KNOXBUILD_TREE_CAP_GB={cap:g} (stage cap {cap:g} GB)")
        return
    for path in inputs:
        if not path.exists():
            raise StageFailed(f"buildings needs {path}; run --stage generate")
    saved = _read_json(project / "settings.json", {}) or {}
    if saved.get("credit_lettering") != 0 or not saved.get("metro_warp"):
        raise StageFailed("settings.json is not the metro's (credit_lettering 0, metro_warp)")
    solver = args.room_solver if args.room_solver is not None else saved.get("room_solver", 1)
    preflight(args, ["numpy", "pyproj", "shapely", "PIL"] + (["ortools"] if solver else []))
    invalidate(project, "buildings")
    run_logged(args, "buildings", cmd, env, KNOX, cap_gb=cap)
    for path in outputs:
        if not path.exists():
            raise StageFailed(f"buildings finished without {path.name}")
    mark(project, "buildings", key)
    log("buildings: done")


# ---- stage: compile --------------------------------------------------------------

def _bmp_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as fh:
        head = fh.read(26)
    if head[:2] != b"BM":
        raise StageFailed(f"{path} is not a BMP")
    w, h = struct.unpack("<ii", head[18:26])
    return w, abs(h)


def expected_cells(project: Path) -> list[tuple[int, int]]:
    """Lot cells of a map placed at 0,0: ceil(w/256) x ceil(h/256)."""
    w, h = _bmp_size(project / f"{project.name}.bmp")
    return [(x, y) for y in range(-(-h // LOT)) for x in range(-(-w // LOT))]


def compile_io(project: Path):
    name = project.name
    inputs = [project / f"{name}.pzw", project / f"{name}_placements.csv",
              project / f"{name}.bmp", project / f"{name}_veg.bmp"]
    outputs = [project / "lots" / ".metro_compile_done.json"]
    return inputs, outputs


def _fingerprint(paths: list[Path]) -> list:
    return [[p.name, _mtime(p), p.stat().st_size if p.exists() else None] for p in paths]


def stage_compile(args, project: Path) -> None:
    inputs, outputs = compile_io(project)
    key = _key({"rows": args.rows_per_band})
    ok, why = fresh(project, "compile", key, inputs, outputs)
    if ok and not args.force:
        log(f"compile: {why}")
        return
    log(f"compile: due ({'forced' if args.force else why})")
    lots = project / "lots"
    run_root = project / ".bandwork" / f"run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    cmd = [args.knox_python, "-u", str(TOOLS / "compile_bands.py"),
           "--project", str(project), "--staging", str(lots), "--move",
           "--work-root", str(run_root), "--cap-gb", f"{band_cap(args):g}",
           "--jobs", str(args.compile_jobs), "--rows-per-band", str(args.rows_per_band),
           "--knoxlots", str(args.knoxlots), "--python", args.knox_python]
    if args.dry_run:
        log(f"compile: would run {' '.join(cmd)} (stage cap {stage_cap(args):g} GB)")
        return
    for path in inputs:
        if not path.exists():
            raise StageFailed(f"compile needs {path}; run --stage buildings")
    if not args.knoxlots.is_file():
        raise StageFailed(f"no knoxlots at {args.knoxlots}")
    preflight(args, ["numpy", "PIL"])
    invalidate(project, "compile")
    # Resume only a compile of these same inputs; anything else starts clean.
    started = lots / ".metro_compile_started.json"
    print_ = _fingerprint(inputs)
    if args.force or (_read_json(started) or {}).get("inputs") != print_:
        removed = 0
        if lots.is_dir():
            for f in lots.iterdir():
                if f.is_file() and (f.suffix in (".lotheader", ".lotpack", ".part")
                                    or f.name.startswith("chunkdata_")
                                    or f.name.startswith(".metro_compile")):
                    f.unlink()
                    removed += 1
        log(f"compile: fresh start, cleared {removed} files from {lots}")
        _write_json(started, {"inputs": print_, "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    else:
        log("compile: resuming; finished bands are kept")
    # Working folders of a run that died; this run gets its own.
    for old in (project / ".bandwork").glob("run-*"):
        shutil.rmtree(old, ignore_errors=True)
    run_logged(args, "compile", cmd, knox_env(args), KNOX, cap_gb=stage_cap(args))
    want = expected_cells(project)
    missing = [c for c in want
               if not (lots / f"{c[0]}_{c[1]}.lotheader").is_file()
               or not (lots / f"world_{c[0]}_{c[1]}.lotpack").is_file()]
    if missing:
        raise StageFailed(f"compile left {len(missing)} of {len(want)} cells missing, "
                          f"first {missing[:5]}")
    shutil.rmtree(project / ".bandwork", ignore_errors=True)
    _write_json(outputs[0], {"cells": len(want), "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    mark(project, "compile", key)
    log(f"compile: done, {len(want)} cells in {lots}")


# ---- main ------------------------------------------------------------------------

def _lock(project: Path):
    project.mkdir(parents=True, exist_ok=True)
    path = project / ".metro_lock"
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise StageFailed(f"{path} exists: another run is active (delete it if not)")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return path


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stage", choices=STAGES + ("all",), default="all")
    ap.add_argument("--force", action="store_true", help="rerun the stage(s) even if fresh")
    ap.add_argument("--dry-run", action="store_true", help="say what would run; change nothing")
    ap.add_argument("--project", type=Path, default=PROJECT)
    ap.add_argument("--region", type=Path, default=REGION)
    ap.add_argument("--pbf", type=Path, default=PBF)
    ap.add_argument("--knox-python", default=os.environ.get("KNOX_PYTHON") or str(DEFAULT_PYTHON))
    ap.add_argument("--knox-pythonpath", default=os.environ.get("KNOX_PYTHONPATH", ""),
                    help="extra PYTHONPATH entries for the KnoxMap Python")
    ap.add_argument("--workers", type=int, default=4, help="KNOXBUILD_WORKERS")
    ap.add_argument("--solver-processes", type=int, default=2,
                    help="KNOX_ROOM_SOLVER_PROCESSES")
    ap.add_argument("--stage-cap-gb", type=float, default=STAGE_CAP_GB,
                    help="kill any stage whose processes together pass this working set; "
                         "the per-section and per-band caps default to their share of it")
    ap.add_argument("--build-cap-gb", type=float, default=BUILD_CAP_GB,
                    help="the buildings stage's cap instead (all its processes; its yard "
                         "sections are fitted beside the build process under it)")
    ap.add_argument("--build-section-jobs", type=int, default=2,
                    help="front-path and yard sections drawn at once by the buildings stage")
    ap.add_argument("--room-solver", type=int, choices=(0, 1), default=None,
                    help="override the settings' room_solver for the buildings stage")
    ap.add_argument("--cap-gb", type=float, default=None,
                    help="compile: memory cap per band (compile_bands --cap-gb; default "
                         "the stage cap / --compile-jobs)")
    ap.add_argument("--compile-jobs", type=int, default=2)
    ap.add_argument("--rows-per-band", type=int, default=2)
    ap.add_argument("--knoxlots", type=Path,
                    default=Path(os.environ.get("KNOXLOTS") or (KNOX / "knoxlots.exe" if (KNOX / "knoxlots.exe").is_file() else MAIN_KNOX / "knoxlots.exe")))
    ap.add_argument("--roof-cache", type=Path, action="append", default=None,
                    help="Microsoft roofprint caches to serve fill_gaps from (repeatable)")
    ap.add_argument("--offline-roofs", action="store_true",
                    help="fail rather than download roofprints the caches lack")
    ap.add_argument("--_generate-worker", nargs=2, metavar=("REQUEST", "REPLY"),
                    help=argparse.SUPPRESS)
    ap.add_argument("--_output-dir", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--logs", type=Path, default=LOGS, help="where the logs go")
    ap.add_argument("--generate-cap-gb", type=float, default=None,
                    help="the generate stage's (global pass's) cap instead of --stage-cap-gb")
    ap.add_argument("--section-tiles", type=int, default=6000,
                    help="core side of a section in tiles (whole 300-tile cells)")
    ap.add_argument("--section-grid", default="",
                    help="cut the canvas into this many sections instead, e.g. 2x2")
    ap.add_argument("--section-margin", type=int, default=512,
                    help="tiles each section draws past its core")
    ap.add_argument("--section-jobs", type=int, default=2, help="sections drawn at once")
    ap.add_argument("--section-cap-gb", type=float, default=None,
                    help="fail a section (or a build yard section) whose process tree "
                         "passes this working set (default: a generate section the whole "
                         "sections budget, a yard section its fitted share)")
    args = ap.parse_args(argv)
    if args.roof_cache is None:
        args.roof_cache = list(ROOF_CACHES)
    return args


def clamp(args) -> list[str]:
    """Keep the process counts inside MAX_PROCESSES (the user plays on this PC)."""
    said = []
    if args.section_jobs < 1 or args.section_jobs > MAX_PROCESSES:
        args.section_jobs = max(1, min(MAX_PROCESSES, args.section_jobs))
        said.append(f"--section-jobs clamped to {args.section_jobs}")
    if args.solver_processes > 2:
        args.solver_processes = 2
        said.append("--solver-processes clamped to 2")
    if args.workers + args.solver_processes > MAX_PROCESSES:
        args.workers = max(1, MAX_PROCESSES - args.solver_processes)
        said.append(f"--workers clamped to {args.workers} (workers + solver processes "
                    f"<= {MAX_PROCESSES})")
    if 2 * args.compile_jobs > MAX_PROCESSES:
        args.compile_jobs = max(1, MAX_PROCESSES // 2)
        said.append(f"--compile-jobs clamped to {args.compile_jobs} (a band is two processes)")
    if args.build_section_jobs < 1 or args.build_section_jobs > MAX_PROCESSES:
        args.build_section_jobs = max(1, min(MAX_PROCESSES, args.build_section_jobs))
        said.append(f"--build-section-jobs clamped to {args.build_section_jobs}")
    # Memory: explicit caps past the stage's budget are kept, but said.
    for name in ("generate_cap_gb", "build_cap_gb"):
        value = getattr(args, name)
        if value and value > args.stage_cap_gb:
            said.append(f"--{name.replace('_', '-')} {value:g} is above --stage-cap-gb "
                        f"{args.stage_cap_gb:g}")
    if args.section_cap_gb and args.section_cap_gb > args.stage_cap_gb - RUNNER_GB:
        said.append(f"--section-cap-gb {args.section_cap_gb:g} is above the sections' budget "
                    f"({args.stage_cap_gb - RUNNER_GB:g} GB): the budget holds")
    if args.cap_gb and args.cap_gb * args.compile_jobs > args.stage_cap_gb:
        said.append(f"--cap-gb {args.cap_gb:g} x {args.compile_jobs} bands passes "
                    f"--stage-cap-gb {args.stage_cap_gb:g}: the stage cap may stop the compile")
    return said


def main(argv=None) -> int:
    args = parse(argv)
    if args._generate_worker:
        return _generate_worker(args._generate_worker[0], args._generate_worker[1],
                                [str(p) for p in args.roof_cache], args.offline_roofs,
                                args._output_dir)
    set_logs(args.logs)
    for warning in clamp(args):
        log(f"note: {warning}")
    project = args.project.resolve()
    if project.name != MAP_NAME:
        log(f"note: project folder {project.name} (map name follows the folder)")
    stages = STAGES if args.stage == "all" else (args.stage,)
    runners = {"placement": stage_placement, "generate": stage_generate,
               "sections": stage_sections, "finalize": stage_finalize,
               "buildings": stage_buildings, "compile": stage_compile}
    lock = None
    try:
        if not args.dry_run:
            lock = _lock(project)
        for stage in stages:
            t0 = time.time()
            runners[stage](args, project)
            if time.time() - t0 > 1:
                log(f"{stage}: {time.time() - t0:.0f}s")
    except StageFailed as exc:
        log(f"FAILED {exc}")
        return 1
    finally:
        if lock is not None:
            try:
                lock.unlink()
            except OSError:
                pass
    log(f"OK {', '.join(stages)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
