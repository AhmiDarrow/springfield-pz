"""Compile a KnoxMap project in lot-cell row bands.

One band is one Python process. That process reads only the buildings that
reach those rows, so a 21000-tile city does not have to sit in RAM at once.
The parent kills the band if its process tree crosses the cap (default 28 GB,
inside a 44 GB budget).

Lot headers and packs are copied into the staging folder (--staging; with
--move they are moved, which is atomic on one drive). The compiler's blank
chunkdata is not kept. Each band works in its own folder, under --work-root
(default %TEMP%), which is deleted as soon as the band has been staged.

A block (--block, tools/metro_blocks.py) is a band cut across as well: only its
cells are written, and its room tables are made whole (tools/map_source.py
_block_lots), so each cell is the one a compile of the whole map writes.

    python compile_bands.py --only 29:31
    python compile_bands.py --block 12:24,0:12      # one block of lot cells, x0:x1,y0:y1
    python compile_bands.py --rows-per-band 2 --cap-gb 28
    python compile_bands.py --project <dir> --staging <dir>/lots --move \
        --work-root <dir>/.bandwork/run-1 --knoxlots <knoxlots.exe>
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOX = ROOT / "tools" / "knoxmap" / "KnoxMap"
PROJECT = KNOX / "output" / "SpringfieldMO"
STAGING = PROJECT / ".bandlots"
KNOXLOTS = KNOX / "knoxlots.exe"
# A git worktree has no build of its own: the main checkout's compiler is the
# same Rust code (knoxlots is not edited by the rebuild).
sys.path.insert(0, str(ROOT / "tools"))
from lots_target import MAIN_CHECKOUT  # noqa: E402

MAIN_KNOX = MAIN_CHECKOUT / "tools" / "knoxmap" / "KnoxMap"
MAIN_KNOXLOTS = MAIN_KNOX / "knoxlots.exe"
PY = KNOX / ".venv" / "Scripts" / "python.exe"
CAP_GB = 28.0


_LOG_LOCK = threading.Lock()


def _log(msg: str) -> None:
    with _LOG_LOCK:
        print(msg, flush=True)


def main_config_env() -> dict:
    """PZ_MAPPING_TOOLS and PZ_INSTALL from the main checkout's
    knoxmap_config.json. A worktree has no config or vendor/ of its own
    (both are git-ignored), and without them map_source cannot find
    Rules.txt. Only read; an environment variable already set wins."""
    import json

    out = {}
    config = {}
    # The worktree's own config first (copied in for the metro, pre-flight P8),
    # then the main checkout's.
    for where in (KNOX, MAIN_KNOX):
        try:
            config = json.loads((where / "knoxmap_config.json").read_text(encoding="utf-8"))
            break
        except (OSError, ValueError):
            continue
    for env, key in (("PZ_MAPPING_TOOLS", "mapping_tools"), ("PZ_INSTALL", "pz_install")):
        value = os.environ.get(env) or config.get(key)
        if value:
            out[env] = str(value)
    return out


def default_knoxlots() -> Path:
    env = os.environ.get("KNOXLOTS", "").strip()
    if env:
        return Path(env)
    return KNOXLOTS if KNOXLOTS.exists() else MAIN_KNOXLOTS


def default_python() -> str:
    env = os.environ.get("KNOX_PYTHON", "").strip()
    if env:
        return env
    return str(PY if PY.exists() else sys.executable)


_MEMWATCH: list = []


def _memwatch():
    """KnoxMap's generator/memwatch.py, loaded by path (standard library only)."""
    if not _MEMWATCH:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "compile_bands_memwatch", str(KNOX / "generator" / "memwatch.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MEMWATCH.append(module)
    return _MEMWATCH[0]


def tree_bytes(root_pid: int) -> int:
    """Working set of a process and everything it started, in bytes."""
    try:
        return int(_memwatch().tree_working_set(root_pid))
    except Exception:              # noqa: BLE001 - the CIM query below
        return _tree_bytes_cim(root_pid)


def _tree_bytes_cim(root_pid: int) -> int:
    """tree_bytes through one PowerShell CIM query (slow: a process a reading)."""
    script = (
        f"$root = {int(root_pid)}; "
        "$all = Get-CimInstance Win32_Process | "
        "Select-Object ProcessId,ParentProcessId,WorkingSetSize; "
        "$ids = New-Object 'System.Collections.Generic.HashSet[int]'; "
        "[void]$ids.Add($root); $grow = $true; "
        "while ($grow) { $grow = $false; foreach ($p in $all) { "
        "$id = [int]$p.ProcessId; $par = [int]$p.ParentProcessId; "
        "if ($ids.Contains($par) -and -not $ids.Contains($id)) { "
        "[void]$ids.Add($id); $grow = $true } } }; "
        "$sum = [int64]0; foreach ($p in $all) { "
        "if ($ids.Contains([int]$p.ProcessId)) { $sum += [int64]$p.WorkingSetSize } }; "
        "$sum"
    )
    try:
        out = subprocess.run(
            ["pwsh", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    text = (out.stdout or "").strip().splitlines()
    if not text:
        return 0
    try:
        return int(text[-1].strip())
    except ValueError:
        return 0


def _cell_span(project: Path) -> tuple[list[int], list[int]]:
    sys.path.insert(0, str(KNOX))
    from knoxbuild.bitmaps import _bmp_header
    from knoxbuild.kcell import SIDE
    from tools.terrain_source import project_origin
    name = project.name
    w, h = _bmp_header(str(project / f"{name}.bmp"))[:2]
    ox, oy = project_origin(str(project))
    xs = list(range(ox // SIDE, (ox + w - 1) // SIDE + 1))
    ys = list(range(oy // SIDE, (oy + h - 1) // SIDE + 1))
    return xs, ys


def _cell_rows(project: Path) -> list[int]:
    return _cell_span(project)[1]


def _band_complete(staging: Path, xs: list[int], y0: int, y1: int) -> bool:
    """True when every cell in these rows already has a header and a pack."""
    if not staging.is_dir():
        return False
    for y in range(y0, y1):
        for x in xs:
            header = staging / f"{x}_{y}.lotheader"
            pack = staging / f"world_{x}_{y}.lotpack"
            if (not header.is_file() or not pack.is_file()
                    or header.stat().st_size == 0 or pack.stat().st_size == 0):
                return False
    return True


def _free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 2**30


def _band_dir(work_root: Path | None, y0: int, y1: int,
              cols: tuple[int, int] | None = None) -> Path:
    tag = f"{y0}_{y1}" if cols is None else f"block_{cols[0]}_{cols[1]}_{y0}_{y1}"
    if work_root is None:
        return Path(os.environ.get("TEMP", ".")) / f"sgf_band_{tag}"
    return work_root / (f"band_{tag}" if cols is None else tag)


def _block_complete(staging: Path, x0: int, x1: int, y0: int, y1: int) -> bool:
    return _band_complete(staging, list(range(x0, x1)), y0, y1)


def _run_band(project: Path, staging: Path, y0: int, y1: int, cap: int,
              work_root: Path | None = None, knoxlots: Path | None = None,
              python: str | None = None, move: bool = False,
              cols: tuple[int, int] | None = None, row_workers: int = 1,
              stats: dict | None = None) -> int:
    """One band (or, with `cols`, one block) in its own process, killed when
    its process tree passes `cap` bytes. `stats` gets its peak and seconds."""
    for _ in range(40):
        free = _free_gb(project)
        if free >= 6:
            break
        _log(f"wait disk {free:.1f} GB before rows {y0}:{y1}")
        time.sleep(15)
    else:
        _log(f"FAILED disk {free:.1f} GB free, under 6 GB")
        return 1
    src = _band_dir(work_root, y0, y1, cols)
    what = f"{y0}:{y1}" if cols is None else f"block {cols[0]}:{cols[1]},{y0}:{y1}"
    t0 = time.time()
    if src.exists():
        shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    staging.mkdir(parents=True, exist_ok=True)
    cmd = [
        python or default_python(), "-u", str(Path(__file__).resolve()),
        "--worker", "--project", str(project),
        "--y0", str(y0), "--y1", str(y1),
        "--src", str(src), "--staging", str(staging),
        "--knoxlots", str(knoxlots or default_knoxlots()),
    ]
    if move:
        cmd.append("--move")
    if cols is not None:
        cmd += ["--x0", str(cols[0]), "--x1", str(cols[1])]
    if row_workers > 1:
        cmd += ["--row-workers", str(row_workers)]
    _log(f"BAND {what} start in {src}")
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1)
    over = {"hit": False, "bytes": 0}

    def watch() -> None:
        while proc.poll() is None:
            ws = tree_bytes(proc.pid)
            over["bytes"] = max(over["bytes"], ws)
            if ws > cap:
                over["hit"] = True
                _log(f"FAILED_RAM band {what} at {ws / 2**30:.2f} GB")
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True)
                return
            time.sleep(2)

    threading.Thread(target=watch, daemon=True).start()
    assert proc.stdout is not None
    for line in proc.stdout:
        _log(line.rstrip())
    code = proc.wait()
    _log(f"BAND {what} peak {over['bytes'] / 2**30:.2f} GB exit {code}")
    if stats is not None:
        stats.update(peak_bytes=over["bytes"], seconds=round(time.time() - t0, 1),
                     over_cap=over["hit"], exit=code)
    # The band's own folder goes once its cells are staged (or it failed).
    shutil.rmtree(src, ignore_errors=True)
    if over["hit"]:
        return 42
    return code


def _place(src: Path, dest: Path, move: bool) -> None:
    """Into the staging folder whole: a part file renamed, so a crash never
    leaves a short file that _band_complete would take for a finished one."""
    part = dest.with_name(dest.name + ".part")
    if move:
        try:
            os.replace(src, part)
        except OSError:                     # another drive: copy instead
            shutil.copy2(src, part)
    else:
        shutil.copy2(src, part)
    os.replace(part, dest)


def _worker(project: Path, y0: int, y1: int, src: Path, staging: Path,
            knoxlots: Path, move: bool = False, cols: tuple[int, int] | None = None,
            row_workers: int = 1) -> int:
    sys.path.insert(0, str(KNOX))
    os.chdir(KNOX)
    from tools.map_source import make_map_source
    _log(f"worker rows {y0}:{y1}" + (f" columns {cols[0]}:{cols[1]}" if cols else ""))
    n = make_map_source(
        str(project), str(src), seams=True, workers=max(1, row_workers),
        cell_rows=(y0, y1), cell_cols=cols)
    _log(f"worker wrote {n} cell sources")
    if n <= 0:
        _log("FAILED no cell sources")
        return 1
    if not knoxlots.is_file():
        _log(f"FAILED no knoxlots at {knoxlots}")
        return 1
    out = src / "out"
    out.mkdir(parents=True, exist_ok=True)
    cmd = [str(knoxlots), "compile", str(src), str(out), "--threads", "1"]
    _log(f"{time.strftime('%H:%M:%S')} knoxlots compile of {n} cell sources")
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    _log((proc.stdout or "").strip())
    _log(f"{time.strftime('%H:%M:%S')} knoxlots: exit {proc.returncode} in {time.time() - t0:.0f}s")
    if proc.returncode != 0:
        _log((proc.stderr or "").strip()[-2000:])
        _log(f"FAILED knoxlots exit {proc.returncode}")
        return proc.returncode or 1
    staging.mkdir(parents=True, exist_ok=True)
    headers = list(out.glob("*_*.lotheader"))
    # chunkdata and world_ packs also match a loose glob; lot headers are
    # "<x>_<y>.lotheader" and do not start with "world_" or "chunkdata_".
    headers = [p for p in headers if not p.name.startswith(("world_", "chunkdata_"))]
    copied = 0
    for header in headers:
        pack = out / f"world_{header.name[:-len('.lotheader')]}.lotpack"
        if not pack.exists() or header.stat().st_size == 0 or pack.stat().st_size == 0:
            _log(f"FAILED missing pack for {header.name}")
            return 1
    for header in headers:
        pack = out / f"world_{header.name[:-len('.lotheader')]}.lotpack"
        # Pack first, header last: the header is what marks a cell done.
        _place(pack, staging / pack.name, move)
        _place(header, staging / header.name, move)
        copied += 1
    _log(f"worker staged {copied} cells")
    return 0 if copied == n else 1


def guard_paths(args) -> str | None:
    """Why this run may not go ahead, or None: the compile writes into --staging,
    --src and --work-root, and --staging defaults into --project, so none of
    them may be inside the main checkout (read only) or the game's folders
    (tools/lots_target.py's rule). Always, not only on the metro map."""
    sys.path.insert(0, str(ROOT / "tools"))
    from lots_target import protected_why

    for name in ("project", "staging", "src", "work_root"):
        path = getattr(args, name, None)
        if path is None:
            continue
        why = protected_why(path)
        if why:
            return f"REFUSED: --{name.replace('_', '-')} {path} is {why}"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", type=Path, default=PROJECT)
    ap.add_argument("--staging", type=Path, default=STAGING,
                    help="where finished cells go (for example the project's lots/)")
    ap.add_argument("--rows-per-band", type=int, default=2)
    ap.add_argument("--cap-gb", type=float, default=CAP_GB,
                    help="per band: kill the band's process tree above this")
    ap.add_argument("--jobs", type=int, default=1,
                    help="how many row groups to compile at once")
    ap.add_argument("--only", help="one band as y0:y1, for example 29:31")
    ap.add_argument("--block", help="one block of cells as x0:x1,y0:y1 (exclusive ends), "
                                    "for example 12:24,0:12")
    ap.add_argument("--row-workers", type=int, default=1,
                    help="rows of a band or block made at once inside its process")
    ap.add_argument("--fresh", action="store_true",
                    help="delete the staging folder before the first band")
    ap.add_argument("--work-root", type=Path, default=None,
                    help="folder for the bands' working copies (default %%TEMP%%)")
    ap.add_argument("--knoxlots", type=Path, default=None,
                    help="knoxlots.exe (default: KNOXLOTS env, this KnoxMap's, "
                         "else the main checkout's)")
    ap.add_argument("--python", default=None,
                    help="Python for the band workers (default: KNOX_PYTHON env, "
                         "the KnoxMap venv, else this one)")
    ap.add_argument("--move", action="store_true",
                    help="move the compiled cells into --staging instead of copying")
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--y0", type=int)
    ap.add_argument("--y1", type=int)
    ap.add_argument("--x0", type=int)
    ap.add_argument("--x1", type=int)
    ap.add_argument("--src", type=Path)
    args = ap.parse_args(argv)
    refused = guard_paths(args)
    if refused:
        _log(refused)
        return 2
    knoxlots = args.knoxlots or default_knoxlots()
    for env, value in main_config_env().items():
        os.environ.setdefault(env, value)      # the band workers inherit it

    if args.worker:
        if args.y0 is None or args.y1 is None or args.src is None:
            _log("FAILED worker needs --y0 --y1 --src")
            return 2
        cols = (args.x0, args.x1) if args.x0 is not None and args.x1 is not None else None
        return _worker(args.project, args.y0, args.y1, args.src, args.staging,
                       knoxlots, args.move, cols, args.row_workers)

    cap = int(args.cap_gb * 2**30)
    if args.cap_gb > 44:
        _log("FAILED cap is above the 44 GB budget")
        return 2
    if not knoxlots.is_file():
        _log(f"FAILED no knoxlots at {knoxlots}")
        return 2
    if args.fresh and args.staging.exists():
        shutil.rmtree(args.staging)
    if args.block:
        xs_s, ys_s = args.block.split(",")
        x0, x1 = (int(v) for v in xs_s.split(":"))
        y0, y1 = (int(v) for v in ys_s.split(":"))
        if _block_complete(args.staging, x0, x1, y0, y1):
            _log(f"block {args.block} already compiled in {args.staging}")
            return 0
        code = _run_band(args.project, args.staging, y0, y1, cap, work_root=args.work_root,
                         knoxlots=knoxlots, python=args.python, move=args.move,
                         cols=(x0, x1), row_workers=args.row_workers)
        if code != 0:
            _log(f"FAILED block {args.block} exit {code}")
            return code
        _log(f"DONE block {args.block} into {args.staging}")
        return 0
    if args.only:
        y0_s, y1_s = args.only.split(":")
        bands = [(int(y0_s), int(y1_s))]
    else:
        rows = _cell_rows(args.project)
        step = max(1, args.rows_per_band)
        bands = [(rows[i], rows[min(i + step, len(rows)) - 1] + 1)
                 for i in range(0, len(rows), step)]
    xs = _cell_span(args.project)[0]
    pending = [(y0, y1) for y0, y1 in bands if not _band_complete(args.staging, xs, y0, y1)]
    skipped = len(bands) - len(pending)
    jobs = max(1, args.jobs)
    _log(f"bands {len(bands)} skip {skipped} left {len(pending)} jobs {jobs} "
         f"cap {args.cap_gb:.0f} GB knoxlots {knoxlots}")
    run = dict(work_root=args.work_root, knoxlots=knoxlots,
               python=args.python, move=args.move)
    failed: list[tuple[int, int, int]] = []
    if jobs == 1:
        for y0, y1 in pending:
            code = _run_band(args.project, args.staging, y0, y1, cap, **run)
            if code != 0:
                _log(f"FAILED band {y0}:{y1} exit {code}")
                failed.append((y0, y1, code))
                break
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(_run_band, args.project, args.staging, y0, y1, cap, **run): (y0, y1)
                for y0, y1 in pending
            }
            for fut in as_completed(futures):
                y0, y1 = futures[fut]
                code = fut.result()
                if code != 0:
                    failed.append((y0, y1, code))
                    _log(f"FAILED band {y0}:{y1} exit {code}")
    if args.work_root is not None:
        try:
            args.work_root.rmdir()          # only when every band cleaned up
        except OSError:
            pass
    if failed:
        return failed[0][2]
    _log(f"DONE {len(bands)} bands into {args.staging}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
