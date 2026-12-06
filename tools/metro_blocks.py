"""Build and compile the Springfield metro block by block, after the generate stages.

tools/generate_metro.py makes the map up to finalize: one global pass (roads,
building placement, ids: decided map-wide, or seams appear) and the sections.
From there this runs the buildings and the compile in 12 x 12 lot-cell blocks
(--block-cells), downtown first and then outward by distance from the city
centre, so a failure costs one block, not a long run:

  plan      GLOBAL, once (knoxbuild --block-phase plan). Every building's
            decisions in build order from one random stream: footprint
            placement against everything placed before it, kind, storeys,
            style, party walls, basements. Writes each block's buildings
            (<project>/blocks_build/jobs_<id>.pkl) and the state for finish.
  prewarm   GLOBAL, once (knoxbuild.sections prewarm): the room solver's
            cache for every house, one pool, one cache file.
  layout    PER BLOCK (knoxbuild.sections block): the block's buildings laid
            out and their .tbx (and basement .tbx) written. A building belongs
            to the block holding its lot's north-west corner, the square whose
            cell header lists it: exactly one owner, never split or repeated.
  finish    GLOBAL, once (knoxbuild --block-phase finish): every block's
            results read back in build order; the save-buffer thinning (its
            share is map-wide; when due, the blocks remake those buildings,
            block-thin, and finish runs again); the yards (in sections, as
            before); pumps, graves, fences, zones, the paper map, the spawn
            map, the .pzw and the placements. These read the laid-out
            buildings (storeys, doors, basements) and make one choice in
            order over the whole map, so they run once, between the layout
            and the compile, and are checkpointed.
  compile   PER BLOCK (compile_bands.py --worker, a block): the block's lot
            cells, with its room tables made whole, into <project>/lots.
  audit     PER BLOCK: tools/audit_metro_sections.py --section on the block,
            --bitmap the project's ground BMP; run again once its neighbours
            are compiled (the road-seam check looks across the edge).

Each block's stamp (<project>/blocks_build/stamps.json) holds the hashes of its
inputs: a block whose stamp is fresh is skipped on a rerun, a failed block is
retried alone. Run the whole thing again after any failure; only what is due
runs. Results per block: <report dir>/<id>.json and <report dir>/STATUS.md
(default output/metro/blocks).

Blocks run at once as RAM allows: free RAM is read before each start, 4 GB
(--headroom-gb) is kept free, every job is a process tree under a memwatch cap
(--layout-cap-gb, --compile-cap-gb, --audit-cap-gb), and the global steps
under --build-cap-gb (14 GB).

    py -3 -I tools/metro_blocks.py                        # every stage due
    py -3 -I tools/metro_blocks.py --stage layout --only b06_05
    py -3 -I tools/metro_blocks.py --status               # write STATUS.md, run nothing
    py -3 -I tools/metro_blocks.py --dry-run              # say what would run

The output is byte for byte what generate_metro.py --stage buildings and
--stage compile make (output/metro/blocktest: the proof). place_metro.py reads
<project>/lots as before.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import generate_metro as GM  # noqa: E402

WT = GM.WT
KNOX = GM.KNOX
REPORT = WT / "output" / "metro" / "blocks"
BLOCKS = "blocks_build"
SIDE = 256
MARGIN = 8               # tools/map_source.py MARGIN
GB = 2**30
STAGES = ("plan", "prewarm", "layout", "finish", "compile", "audit")
# A first guess at each kind of job's peak, before one has been measured
# (then 1.2 x the largest measured).
FIRST_GUESS_GB = {"layout": 0.8, "thin": 0.8, "compile": 2.5, "audit": 1.0}
# Seconds between progress lines while jobs run (Runner.progress).
PROGRESS_S = 60.0
# What compile hashes of the code: map_source.py and what it imports.
COMPILE_CODE = ["tools/map_source.py", "tools/terrain_source.py", "knoxbuild/bitmaps.py",
                "knoxbuild/blends.py", "knoxbuild/buildheader.py", "knoxbuild/buildtiles.py",
                "knoxbuild/kcell.py", "knoxbuild/rules.py", "knoxbuild/terrain.py",
                "knoxbuild/tbx.py", "knoxbuild/catalog.py"]


def log(msg: str) -> None:
    GM.log("blocks: " + msg)


class Failed(RuntimeError):
    pass


# ---- hashes ----------------------------------------------------------------------

def _h(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


_FILE_HASHES: dict = {}


def file_hash(path: Path) -> str | None:
    """Content hash, remembered per (path, size, mtime) for this run."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    got = _FILE_HASHES.get(key)
    if got is None:
        h = hashlib.blake2b(digest_size=16)
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 22), b""):
                h.update(chunk)
        got = _FILE_HASHES[key] = h.hexdigest()
    return got


def code_hash(files: list[Path]) -> str:
    return _h([(p.name, file_hash(p)) for p in files])


# knoxbuild modules only the finish reads (props, pumps, fences, the maps, the
# spawn map...): an edit to one makes the finish due, not the plan or a block.
FINISH_ONLY = {"props.py", "springfield_props.py", "pumps.py", "fences.py", "worldmap.py",
               "worldmap_bin.py", "population.py", "guns.py", "structures.py", "picture.py",
               "layout_preview.py", "mapstate.py", "share.py", "credit_ground.py", "credits.py",
               "test_credit_lettering.py"}


def build_code(finish: bool = False) -> str:
    """knoxbuild's code (as build._code_fingerprint, its subpackages too): every
    .py and the room solver's programmes; without FINISH_ONLY unless `finish`."""
    here = KNOX / "knoxbuild"
    files = sorted(p for p in here.rglob("*")
                   if (p.suffix == ".py" or p.name == "room_solver.json")
                   and "__pycache__" not in p.parts
                   and (finish or p.name not in FINISH_ONLY or p.parent != here))
    return code_hash(files)


def bmp_window_hash(path: Path, x0: int, y0: int, x1: int, y1: int) -> str | None:
    """Hash of a 24/8-bit BMP's pixels in [x0, x1) x [y0, y1), clipped to it."""
    try:
        fh = path.open("rb")
    except OSError:
        return None
    with fh:
        head = fh.read(54)
        offset = struct.unpack_from("<I", head, 10)[0]
        w, h = struct.unpack_from("<ii", head, 18)
        bpp = struct.unpack_from("<H", head, 28)[0] // 8
        bottom_up, h = h > 0, abs(h)
        stride = (w * bpp + 3) // 4 * 4
        x0, x1, y0, y1 = max(0, x0), min(w, x1), max(0, y0), min(h, y1)
        out = hashlib.blake2b(digest_size=16)
        out.update(struct.pack("<iiii", x0, y0, x1, y1))
        for y in range(y0, y1):
            row = h - 1 - y if bottom_up else y
            fh.seek(offset + row * stride + x0 * bpp)
            out.update(fh.read((x1 - x0) * bpp))
        return out.hexdigest()


LOT_LINE = re.compile(r'<lot x="(\d+)" y="(\d+)" level="(-?\d+)" width="(\d+)" height="(\d+)" '
                      r'map="buildings/([^"]+)\.tbx"')
CELL_LINE = re.compile(r'\s*<cell x="(\d+)" y="(\d+)"')


def read_lots(pzw: Path) -> list[tuple]:
    """tools/map_source.read_lots: (name, tile x, tile y, level, w, h) in project order."""
    lots, cell = [], None
    for line in pzw.read_text(encoding="utf-8").splitlines():
        m = CELL_LINE.match(line)
        if m:
            cell = (int(m[1]), int(m[2]))
        m = LOT_LINE.search(line)
        if m and cell:
            lots.append((m[6], cell[0] * 300 + int(m[1]), cell[1] * 300 + int(m[2]),
                         int(m[3]), int(m[4]), int(m[5])))
    return lots


# ---- free memory -------------------------------------------------------------------

class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _proc_meminfo_available() -> int:
    """Linux: MemAvailable from /proc/meminfo, in bytes (0 when unreadable)."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def free_bytes() -> int:
    if not hasattr(ctypes, "windll"):
        return _proc_meminfo_available()
    st = _MemStatus()
    st.dwLength = ctypes.sizeof(_MemStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        return 0
    return int(st.ullAvailPhys)


_CPU = {"at": 0.0, "idle": 0, "total": 0, "busy": 0.0}
CPU_SAMPLE_S = 3.0


def cpu_busy() -> float:
    """The whole PC's CPU use, 0..1, over the last CPU_SAMPLE_S or more
    (GetSystemTimes; kernel time includes idle). 0.0 until two samples exist."""
    now = time.time()
    if now - _CPU["at"] < CPU_SAMPLE_S:
        return _CPU["busy"]
    if hasattr(ctypes, "windll"):
        idle, kern, user = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern),
                                                      ctypes.byref(user)):
            return 0.0
        idle_now, total = idle.value, kern.value + user.value
    else:                          # Linux: the first line of /proc/stat (idle + iowait idle)
        try:
            ticks = [int(v) for v in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
        except (OSError, ValueError):
            return 0.0
        idle_now, total = ticks[3] + (ticks[4] if len(ticks) > 4 else 0), sum(ticks)
    if _CPU["total"] and total > _CPU["total"]:
        _CPU["busy"] = 1.0 - (idle_now - _CPU["idle"]) / (total - _CPU["total"])
    _CPU.update(at=now, idle=idle_now, total=total)
    return _CPU["busy"]


def tree_ws(pid: int) -> int:
    try:
        return int(GM._memwatch().tree_working_set(pid))
    except Exception:              # noqa: BLE001
        return 0


def kill_tree(pid: int) -> None:
    try:
        GM._memwatch().kill_tree(pid)
    except Exception:              # noqa: BLE001
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


# ---- the project's blocks ------------------------------------------------------------

class Project:
    def __init__(self, args):
        self.args = args
        self.dir = args.project.resolve()
        self.name = self.dir.name
        self.bdir = self.dir / BLOCKS
        self.stamps_path = self.bdir / "stamps.json"
        self.stamps = GM._read_json(self.stamps_path, {}) or {}
        self.report = args.report_dir.resolve()

    def save_stamps(self) -> None:
        GM._write_json(self.stamps_path, self.stamps)

    def stamp(self, kind: str, key: str, **extra) -> None:
        self.stamps.setdefault(kind, {})
        self.stamps[kind] = {"key": key, "at": time.strftime("%Y-%m-%d %H:%M:%S"), **extra}
        self.save_stamps()

    def block_stamp(self, kind: str, block: str, key: str, **extra) -> None:
        self.stamps.setdefault(kind, {})[block] = {
            "key": key, "at": time.strftime("%Y-%m-%d %H:%M:%S"), **extra}
        self.save_stamps()

    def fresh(self, kind: str, key: str, block: str | None = None) -> bool:
        got = self.stamps.get(kind) or {}
        if block is not None:
            got = got.get(block) or {}
        return got.get("key") == key

    def manifest(self) -> dict:
        return GM._read_json(self.bdir / "manifest.json", {}) or {}

    def blocks(self) -> list[dict]:
        """The blocks, downtown first, then by distance from the city centre."""
        man = self.manifest()
        blocks = man.get("blocks") or []
        region = GM._read_json(self.args.region, {}) or {}
        sys.path.insert(0, str(TOOLS))
        try:
            from lots_target import CITY_CELLS
            centre = ((CITY_CELLS[0] + CITY_CELLS[2] + 1) / 2, (CITY_CELLS[1] + CITY_CELLS[3] + 1) / 2)
        except Exception:          # noqa: BLE001
            centre = None
        rc = region.get("region_cells")
        if centre and rc:
            cx, cy = centre[0] - rc[0], centre[1] - rc[1]
        else:
            w, h = man.get("width", 0) / SIDE, man.get("height", 0) / SIDE
            cx, cy = w / 2, h / 2

        def dist(b):
            x0, y0, x1, y1 = b["cells"]
            return ((x0 + x1) / 2 - cx) ** 2 + ((y0 + y1) / 2 - cy) ** 2

        return sorted(blocks, key=lambda b: (dist(b), b["id"]))


# ---- running jobs: as many as RAM allows -----------------------------------------------

class Job:
    def __init__(self, name, kind, cmd, cwd, env, log_path, cap_gb, block=None):
        self.name, self.kind, self.cmd, self.cwd, self.env = name, kind, cmd, cwd, env
        self.log_path, self.cap = log_path, int(cap_gb * GB)
        self.block = block
        self.proc = None
        self.fh = None
        self.ws = self.peak = 0
        self.weight = 1            # processes it runs (a block's worker pool)
        self.t0 = 0.0
        self.tries = 0
        self.alone = False
        self.over = False
        # Tail widening (Runner): when fewer jobs are queued than there are free
        # processes, a job that can run more workers gets a share of them.
        # widen(n) rewrites its command for n workers; output is the same either way.
        self.widen = None
        self.widest = 1

    def widenable(self, widest: int, apply) -> None:
        base_w, base_cap = self.weight, self.cap

        def widen(n: int) -> None:
            n = max(base_w, min(widest, n))
            apply(n)
            self.weight = n
            self.cap = int(base_cap * n / base_w)   # each worker brings its own memory
        self.widen, self.widest = widen, widest


class Runner:
    """Jobs started while free RAM, less what the running ones are still
    expected to take, leaves --headroom-gb; each killed above its cap; when
    free RAM falls under half the headroom the newest is stopped and queued
    again. A failed job is tried again, alone."""

    def __init__(self, args, on_start=None, on_end=None):
        self.args = args
        self.on_start, self.on_end = on_start, on_end
        self.peaks: dict = {}

    def estimate(self, kind: str) -> int:
        seen = self.peaks.get(kind)
        guess = int(FIRST_GUESS_GB.get(kind, 1.0) * GB)
        return int(seen * 1.2) if seen else guess

    def run(self, queue: list[Job], more=None) -> list[Job]:
        """Run every job (and what `more(job, code)` adds); returns the failed."""
        args = self.args
        headroom = int(args.headroom_gb * GB)
        running: list[Job] = []
        failed: list[Job] = []
        last_start = 0.0
        # Progress: a line at least every PROGRESS_S while jobs run (done of
        # all, the rate, each running job's time and memory), so a stall or
        # a slow rate shows in the log at once.
        t0 = said = time.time()
        total = {}
        done = {}
        for job in queue:
            total[job.kind] = total.get(job.kind, 0) + 1
        while queue or running:
            if time.time() - said >= PROGRESS_S:
                said = time.time()
                self.progress(running, queue, done, total, t0)
            for job in list(running):
                code = job.proc.poll()
                if code is None:
                    job.ws = tree_ws(job.proc.pid)
                    job.peak = max(job.peak, job.ws)
                    if job.cap and job.ws > job.cap:
                        job.over = True
                        log(f"{job.name}: {job.ws / GB:.2f} GB is over its {job.cap / GB:.1f} GB "
                            f"cap; stopped")
                        kill_tree(job.proc.pid)
                        job.proc.wait()
                        code = -1
                    else:
                        continue
                running.remove(job)
                job.fh.close()
                secs = time.time() - job.t0
                if code == 0 or (job.kind == "audit" and code == 1):
                    self.peaks[job.kind] = max(self.peaks.get(job.kind, 0), job.peak)
                ok = self.on_end(job, code, secs) if self.on_end else (code == 0)
                if ok:
                    done[job.kind] = done.get(job.kind, 0) + 1
                    if more:
                        added = more(job) or []
                        for j in added:
                            total[j.kind] = total.get(j.kind, 0) + 1
                        queue[:0] = added
                    continue
                job.tries += 1
                if job.tries <= args.retries:
                    log(f"{job.name}: failed (exit {code}); tried again later, alone")
                    job.alone = True
                    job.peak = job.ws = 0
                    job.over = False
                    queue.append(job)
                else:
                    log(f"{job.name}: FAILED after {job.tries} tries; see {job.log_path}")
                    failed.append(job)
                    done[job.kind] = done.get(job.kind, 0) + 1
            # Short of RAM: stop the newest and run it again later.
            free = free_bytes()
            if len(running) > 1 and free < headroom // 2:
                job = running.pop()
                log(f"{job.name}: stopped, {free / GB:.1f} GB free is under half the headroom; "
                    f"queued again")
                kill_tree(job.proc.pid)
                job.proc.wait()
                job.fh.close()
                job.peak = job.ws = 0
                queue.insert(0, job)
            while queue and sum(r.weight for r in running) + queue[0].weight <= max(
                    args.max_procs, queue[0].weight if not running else 0):
                job = queue[0]
                if job.alone and running:
                    break
                if running and any(r.alone for r in running):
                    break
                if job.widen is not None and not job.alone:
                    # The tail of a stage: the free processes shared by what is left.
                    spare = args.max_procs - sum(r.weight for r in running)
                    job.widen(spare // len(queue))
                free = free_bytes()
                reserved = sum(max(0, self.estimate(r.kind) * r.weight - r.ws) for r in running)
                if running and free - reserved < headroom + self.estimate(job.kind) * job.weight:
                    break
                # A moment between starts, so the last one's growth is seen.
                if running and time.time() - last_start < 1.5:
                    break
                # The PC's CPU use under --cpu-max (the user's limit is by use, not count).
                if running and args.cpu_max < 100 and cpu_busy() * 100 >= args.cpu_max:
                    break
                queue.pop(0)
                self._start(job)
                running.append(job)
                last_start = time.time()
                if self.on_start:
                    self.on_start(job)
            time.sleep(0.5)
        if time.time() - t0 >= PROGRESS_S:
            self.progress(running, queue, done, total, t0)
        return failed

    @staticmethod
    def progress(running, queue, done, total, t0) -> None:
        secs = max(1e-6, time.time() - t0)
        parts = []
        for kind in sorted(total):
            d, n = done.get(kind, 0), total[kind]
            rate = d / secs * 3600
            left = f", ~{(n - d) / (d / secs) / 60:.0f} min left" if d and d < n else ""
            parts.append(f"{kind} {d} of {n} ({rate:.1f}/h{left})")
        now = time.time()
        run = ", ".join(f"{j.name} {now - j.t0:.0f}s {j.ws / GB:.2f} GB"
                        + (f" x{j.weight}" if j.weight > 1 else "") for j in running)
        log(f"progress: {'; '.join(parts)}; {secs:.0f}s; running {len(running)} "
            f"({sum(j.weight for j in running)} processes)"
            + (f": {run}" if run else "") + f"; {len(queue)} queued; "
            f"{free_bytes() / GB:.1f} GB free")
        if len(running) == 1:
            # A global step: its own last word, from its log.
            last = last_line(running[0].log_path)
            if last:
                log(f"  {running[0].name} says: {last}")

    def _start(self, job: Job) -> None:
        job.log_path.parent.mkdir(parents=True, exist_ok=True)
        job.fh = job.log_path.open("a", encoding="utf-8")
        job.fh.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(map(str, job.cmd))}\n")
        job.fh.flush()
        job.t0 = time.time()
        job.proc = subprocess.Popen([str(c) for c in job.cmd], cwd=str(job.cwd), env=job.env,
                                    stdout=job.fh, stderr=subprocess.STDOUT)


def last_line(path: Path, size: int = 8192) -> str:
    """The last non-empty line of a log (its last `size` bytes), shortened."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - size))
            lines = [ln.strip() for ln in fh.read().decode("utf-8", "replace").splitlines()]
    except OSError:
        return ""
    lines = [ln for ln in lines if ln]
    return lines[-1][:200] if lines else ""


def run_one(args, name: str, cmd: list, env: dict, cap_gb: float, logs: Path) -> tuple[int, int, float]:
    """One global step under its cap: (exit, peak bytes, seconds)."""
    job = Job(name, name, cmd, KNOX, env, logs / f"{name}.log", cap_gb)
    out = {}

    def end(j, code, secs):
        out.update(code=code, peak=j.peak, secs=secs)
        return True

    Runner(args, on_end=end).run([job])
    log(f"{name}: exit {out['code']}, peak {out['peak'] / GB:.2f} GB, {out['secs']:.0f}s")
    return out["code"], out["peak"], out["secs"]


# ---- status ---------------------------------------------------------------------------

class Status:
    def __init__(self, proj: Project):
        self.proj = proj
        self.path = proj.bdir / "status.json"
        self.data = GM._read_json(self.path, {}) or {}
        self.data.setdefault("blocks", {})
        self.data.setdefault("global", {})

    def block(self, bid: str) -> dict:
        return self.data["blocks"].setdefault(bid, {"state": "pending"})

    def set(self, bid: str, **kw) -> None:
        b = self.block(bid)
        for k, v in kw.items():
            if isinstance(v, dict) and isinstance(b.get(k), dict):
                b[k].update(v)
            else:
                b[k] = v
        self.write()

    def set_global(self, stage: str, **kw) -> None:
        self.data["global"].setdefault(stage, {}).update(kw)
        self.write()

    def write(self) -> None:
        GM._write_json(self.path, self.data)
        self.proj.report.mkdir(parents=True, exist_ok=True)
        lines = ["# Springfield metro: block pipeline status", "",
                 f"Project `{self.proj.dir}`, updated {time.strftime('%Y-%m-%d %H:%M:%S')}.",
                 "Written by `tools/metro_blocks.py`; each block's details are in `<id>.json` here.",
                 "", "## Global steps", "", "| Step | State | Peak GB | Seconds | At |",
                 "|---|---|---|---|---|"]
        for stage in ("plan", "prewarm", "finish"):
            g = self.data["global"].get(stage, {})
            lines.append(f"| {stage} | {g.get('state', 'pending')} | "
                         f"{g.get('peak_gb', '')} | {g.get('seconds', '')} | {g.get('at', '')} |")
        order = [b["id"] for b in self.proj.blocks()] or sorted(self.data["blocks"])
        counts: dict = {}
        rows = []
        for bid in order:
            b = self.block(bid)
            counts[b["state"]] = counts.get(b["state"], 0) + 1
            lay, com, aud = b.get("layout", {}), b.get("compile", {}), b.get("audit", {})
            defects = ", ".join(f"{k} {v}" for k, v in sorted((aud.get("counts") or {}).items()) if v)
            rows.append(f"| {bid} | {','.join(map(str, b.get('cells', [])))} | {b['state']} | "
                        f"{b.get('buildings', '')} | {lay.get('peak_gb', '')} | {lay.get('seconds', '')} | "
                        f"{com.get('peak_gb', '')} | {com.get('seconds', '')} | {defects} |")
        lines += ["", "## Blocks", "",
                  "States: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())), "",
                  "Downtown first, then by distance from the city centre. Cells are lot cells "
                  "x0,y0,x1,y1 of the project (x1, y1 exclusive).", "",
                  "| Block | Cells | State | Buildings | Layout GB | Layout s | Compile GB | "
                  "Compile s | Audit defects |", "|---|---|---|---|---|---|---|---|---|"] + rows
        tmp = self.proj.report / "STATUS.md.part"
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, self.proj.report / "STATUS.md")

    def write_block_json(self, bid: str, audit_report: dict | None = None) -> None:
        b = dict(self.block(bid))
        b["block"] = bid
        if audit_report is not None:
            b["audit_report"] = audit_report
        else:
            old = GM._read_json(self.proj.report / f"{bid}.json", {}) or {}
            if "audit_report" in old and b.get("state") in ("audited-clean", "defects"):
                b["audit_report"] = old["audit_report"]
        GM._write_json(self.proj.report / f"{bid}.json", b)


# ---- the steps ---------------------------------------------------------------------------

def build_sets(args) -> list[str]:
    sets = ["credit_lettering=0", f"metro_warp={args.region.resolve()}", *GM.barn_library_sets(),
            f"save_budget_mb={GM.SAVE_BUDGET_MB}", "pz_scale=1"]
    if args.room_solver is not None:
        sets.append(f"room_solver={args.room_solver}")
    return sets


def knox_env(args, extra: dict | None = None) -> dict:
    gm_args = GM.parse(["--knox-python", args.knox_python, "--knoxlots", str(args.knoxlots)])
    return GM.knox_env(gm_args, extra)


def global_env(args) -> dict:
    """The plan's and finish's environment: the build process and its yard
    sections together under the build cap (knoxbuild/sections.fit_yards)."""
    return knox_env(args, {
        "KNOXBUILD_WORKERS": "1", "KNOX_ROOM_SOLVER_PROCESSES": str(args.solver_processes),
        "KNOXBUILD_SECTION_JOBS": str(args.yard_jobs),
        "KNOXBUILD_TREE_CAP_GB": f"{args.build_cap_gb:g}",
        "KNOXBUILD_SECTION_TILES": str(args.yard_tiles), "KNOXBUILD_SECTION_MARGIN": "512"})


def plan_inputs(proj: Project) -> list:
    n = proj.name
    names = [f"{n}_info.json", f"{n}_buildings.geojson", f"{n}_areas.geojson",
             f"{n}_places.json", f"{n}_knoxdata.json", f"{n}_zones.json",
             f"{n}_road_hierarchy.bmp", f"{n}_ground_base.bmp"]
    out = []
    for name in names:
        p = proj.dir / name
        try:
            st = p.stat()
            out.append([name, st.st_size, st.st_mtime_ns])
        except OSError:
            out.append([name, None, None])
    return out


def stage_plan(args, proj: Project, status: Status) -> bool:
    # The vanilla barns and houses are chosen in the plan and copied in the layout: a new
    # cut of them is a new plan (the blocks follow from the plan's jobs).
    # Every design file, not the index alone: a recut can change a .tbx and not its record
    # (the gable caps a lot lost at the curb, 2026-11-22).
    barns = code_hash([GM.BARN_LIBRARY / "index.json"] + sorted(GM.BARN_LIBRARY.glob("*.tbx")))
    houses = code_hash([GM.HOUSE_LIBRARY / "index.json"] + sorted(GM.HOUSE_LIBRARY.glob("*.tbx")))
    keep = file_hash(GM.KEEP_CLEAR)
    key = _h("plan", build_sets(args), args.block_cells, build_code(), plan_inputs(proj), barns,
             houses, keep)
    if (proj.fresh("plan", key) and (proj.bdir / "state.pkl").is_file()
            and (proj.bdir / "manifest.json").is_file() and not args.force_stage("plan")):
        log("plan: up to date")
        return True
    if args.dry_run:
        log("plan: would run knoxbuild --block-phase plan")
        return True
    for need in (f"{proj.name}_info.json", f"{proj.name}_buildings.geojson"):
        if not (proj.dir / need).is_file():
            raise Failed(f"plan needs {proj.dir / need}; run generate_metro.py to finalize first")
    cmd = [args.knox_python, "-u", "-m", "knoxbuild", proj.dir]
    for item in build_sets(args):
        cmd += ["--set", item]
    cmd += ["--block-phase", "plan", "--block-cells", str(args.block_cells)]
    status.set_global("plan", state="running")
    code, peak, secs = run_one(args, "plan", cmd, global_env(args), args.build_cap_gb, args.logs)
    status.set_global("plan", state="done" if code == 0 else f"failed (exit {code})",
                      peak_gb=round(peak / GB, 2), seconds=round(secs), at=time.strftime("%H:%M:%S"))
    if code != 0:
        raise Failed(f"plan exited {code}; see {args.logs / 'plan.log'}")
    proj.stamp("plan", key)
    proj.stamps.pop("prewarm", None)
    proj.stamps.pop("finish", None)
    proj.save_stamps()
    return True


def jobs_hashes(proj: Project) -> dict:
    return {b["id"]: file_hash(proj.bdir / f"jobs_{b['id']}.pkl") for b in proj.manifest()["blocks"]}


def stage_prewarm(args, proj: Project, status: Status) -> bool:
    key = _h("prewarm", sorted(jobs_hashes(proj).items()), args.room_solver, build_code())
    if proj.fresh("prewarm", key) and not args.force_stage("prewarm"):
        log("prewarm: up to date")
        return True
    if args.dry_run:
        log("prewarm: would solve the room solver's footprints for every block's houses")
        return True
    cmd = [args.knox_python, "-u", "-m", "knoxbuild.sections", "prewarm", proj.dir]
    status.set_global("prewarm", state="running")
    code, peak, secs = run_one(args, "prewarm", cmd, global_env(args), args.build_cap_gb, args.logs)
    status.set_global("prewarm", state="done" if code == 0 else f"failed (exit {code})",
                      peak_gb=round(peak / GB, 2), seconds=round(secs), at=time.strftime("%H:%M:%S"))
    if code != 0:
        raise Failed(f"prewarm exited {code}; see {args.logs / 'prewarm.log'}")
    proj.stamp("prewarm", key)
    return True


def block_workers(args, buildings: int) -> int:
    """Processes for one block's buildings: --block-workers, or (0, auto) one
    per BUILDINGS_PER_WORKER up to 4, so a downtown block is not one long
    single-core tail. Same files either way (build._make_all)."""
    if args.block_workers > 0:
        return min(args.block_workers, args.max_procs)
    # At most half of --max-procs, so two blocks always run side by side: a
    # block's pool spends its first seconds starting (each worker reads the
    # room solver's cache) and its last on a few big buildings, and with one
    # block holding every process those were idle cores (the rehearsal's
    # layout and thin passes averaged ~3.3 of 4 busy).
    most = max(1, args.max_procs // 2)
    return max(1, min(4, most, -(-int(buildings) // BUILDINGS_PER_WORKER)))


BUILDINGS_PER_WORKER = 1500


def block_env(args, proj: Project, workers: int = 1) -> dict:
    pre = GM._read_json(proj.bdir / "prewarm.json", {}) or {}
    extra = {"KNOXBUILD_WORKERS": str(workers)}
    if pre.get("prepared"):
        # As build._make_all's pool: the cache only, nothing solved in a block.
        extra["KNOXMAP_ROOMS_PREPARED"] = "1"
    return knox_env(args, extra)


def selected(args, blocks: list[dict]) -> list[dict]:
    if not args.only:
        return blocks
    want = set(args.only.split(","))
    return [b for b in blocks if b["id"] in want]


def stage_layout(args, proj: Project, status: Status, thin: list[str] | None = None) -> bool:
    """Every block's buildings (or, with `thin`, those blocks' remakes)."""
    kind = "thin" if thin is not None else "layout"
    code = build_code()
    queue = []
    blocks = proj.blocks()
    for b in blocks:
        status.set(b["id"], cells=b["cells"], buildings=b.get("buildings", 0))
    for b in (blocks if thin is not None else selected(args, blocks)):
        bid = b["id"]
        if thin is not None and bid not in thin:
            continue
        src = proj.bdir / f"{'thin' if thin is not None else 'jobs'}_{bid}.pkl"
        key = _h(kind, file_hash(src), code)
        res = proj.bdir / f"{'thinres' if thin is not None else 'results'}_{bid}.pkl"
        if proj.fresh(kind, key, bid) and res.is_file() and not args.force_stage(kind):
            if thin is None and status.block(bid)["state"] in ("pending", "building", "failed: layout"):
                status.set(bid, state="built")
            continue
        sub = "block-thin" if thin is not None else "block"
        workers = block_workers(args, b.get("buildings", 0))
        job = Job(f"{kind} {bid}", kind,
                  [args.knox_python, "-u", "-m", "knoxbuild.sections", sub, proj.dir, bid],
                  KNOX, block_env(args, proj, workers), args.logs / kind / f"{bid}.log",
                  args.layout_cap_gb, block=bid)
        job.weight = workers
        job.widenable(4, lambda n, job=job: setattr(job, "env", block_env(args, proj, n)))
        job.key = key
        queue.append(job)
    if not queue:
        log(f"{kind}: every block up to date")
        return True
    if args.dry_run:
        log(f"{kind}: would lay out {len(queue)} blocks: {' '.join(j.block for j in queue[:30])}")
        return True
    log(f"{kind}: {len(queue)} blocks to lay out, downtown first")

    def started(job):
        if kind == "layout":
            status.set(job.block, state="building")

    def ended(job, rc, secs):
        if rc != 0:
            status.set(job.block, state=f"failed: {kind}")
            return False
        got = {"peak_gb": round(job.peak / GB, 2), "seconds": round(secs, 1)}
        proj.block_stamp(kind, job.block, job.key, peak_gb=got["peak_gb"], seconds=got["seconds"])
        if kind == "layout":
            status.set(job.block, state="built", layout=got)
        else:
            status.set(job.block, thin=got)
        status.write_block_json(job.block)
        return True

    failed = Runner(args, started, ended).run(queue)
    if failed:
        raise Failed(f"{kind}: {len(failed)} blocks failed: {' '.join(j.block for j in failed)}")
    return True


def results_key(proj: Project) -> str:
    parts = [("state", file_hash(proj.bdir / "state.pkl"))]
    for b in proj.manifest()["blocks"]:
        for stem in ("results", "thinres"):
            p = proj.bdir / f"{stem}_{b['id']}.pkl"
            if p.exists():
                parts.append((p.name, file_hash(p)))
    return _h("finish", parts, build_code(finish=True), args_key_finish(proj.args))


def args_key_finish(args) -> list:
    return [build_sets(args)]


def code_snapshot() -> dict:
    """Hashes of every piece of code a stage runs: knoxbuild (finish's modules
    too), the compiler's, the audit and this driver. Taken at the start and
    checked before each stage (pre-flight B9: an edit mid-run made the blocks'
    stamps disagree and mixed two versions in one map)."""
    snap = {"knoxbuild": build_code(finish=True),
            "compile": code_hash([KNOX / p for p in COMPILE_CODE] + [TOOLS / "compile_bands.py"]),
            "audit": file_hash(TOOLS / "audit_metro_sections.py"),
            "driver": file_hash(Path(__file__).resolve())}
    snap["id"] = _h(snap)[:12]
    return snap


def thin_count(proj: Project) -> int:
    return int((GM._read_json(proj.bdir / "thin.json", {}) or {}).get("buildings") or 0)


def stage_finish(args, proj: Project, status: Status) -> bool:
    for _round in range(3):
        key = results_key(proj)
        outputs = [proj.dir / f"{proj.name}.pzw", proj.dir / f"{proj.name}_placements.csv"]
        if (proj.fresh("finish", key) and all(p.is_file() for p in outputs)
                and not args.force_stage("finish")):
            log("finish: up to date")
            return True
        if args.dry_run:
            log("finish: would thin (if due), then yards, pumps, graves, fences, zones, "
                "paper map, spawn map and the .pzw")
            return True
        cmd = [args.knox_python, "-u", "-m", "knoxbuild", proj.dir]
        for item in build_sets(args):
            cmd += ["--set", item]
        cmd += ["--block-phase", "finish"]
        status.set_global("finish", state="running")
        code, peak, secs = run_one(args, "finish", cmd, global_env(args), args.build_cap_gb, args.logs)
        status.set_global("finish", peak_gb=round(peak / GB, 2), seconds=round(secs),
                          at=time.strftime("%H:%M:%S"))
        if code == 3:
            due = (GM._read_json(proj.bdir / "thin.json", {}) or {}).get("due") or []
            log(f"finish: WARNING the save-buffer room budget was missed despite the plan's "
                f"limits: thinning {thin_count(proj)} buildings again in {len(due)} blocks "
                f"(fallback, blocks in parallel up to --max-procs; see finish.log)")
            status.set_global("finish", state=f"thinning {len(due)} blocks")
            stage_layout(args, proj, status, thin=due)
            continue
        if code != 0:
            status.set_global("finish", state=f"failed (exit {code})")
            raise Failed(f"finish exited {code}; see {args.logs / 'finish.log'}")
        status.set_global("finish", state="done")
        proj.stamp("finish", results_key(proj))
        return True
    raise Failed("finish: thinning still due after three rounds")


# ---- compile and audit -------------------------------------------------------------------

class CompileInputs:
    """What one block's cells are made of, hashed: the lots reaching it (the
    .pzw lines and each .tbx), the ground and vegetation bitmaps round it, the
    spawn map and the compiler's code."""

    def __init__(self, args, proj: Project):
        self.proj = proj
        n = proj.name
        self.lots = read_lots(proj.dir / f"{n}.pzw")
        # Each .tbx by its size and time, from one listing: opening 200k files
        # to hash them cost ~27 ms each here (the virus scanner), hours a run.
        # A finish run again rewrites the loose lots (props, fences, lights),
        # so their blocks compile again.
        self.tbx = {}
        with os.scandir(proj.dir / "buildings") as it:
            for e in it:
                if e.name.endswith(".tbx"):
                    st = e.stat()
                    self.tbx[e.name[:-4]] = (st.st_size, st.st_mtime_ns)
        # The lots' boxes as arrays: each block picks its own from them (a
        # list walked once per block was ~200 x 300k lots).
        import numpy as np
        self._np = np
        box = np.array([lot[1:] for lot in self.lots], dtype=np.int64).reshape(-1, 5)
        self.lx, self.ly, self.lw, self.lh = box[:, 0], box[:, 1], box[:, 3], box[:, 4]
        self.code = code_hash([KNOX / p for p in COMPILE_CODE] + [TOOLS / "compile_bands.py"])
        self.knoxlots = [args.knoxlots.name, *(lambda s: (s.st_size, s.st_mtime_ns))(args.knoxlots.stat())]
        self.spawn = file_hash(proj.dir / f"{n}_ZombieSpawnMap.bmp")

    def key(self, cells) -> str:
        x0, y0, x1, y1 = cells
        # two cells past the block: the lots map_source reads, with room for a
        # building group it follows further (tools/map_source._block_lots)
        lo_x, hi_x = (x0 - 2) * SIDE - MARGIN, (x1 + 2) * SIDE + MARGIN
        lo_y, hi_y = (y0 - 2) * SIDE - MARGIN, (y1 + 2) * SIDE + MARGIN
        pick = self._np.nonzero((self.lx < hi_x) & (self.lx + self.lw > lo_x)
                                & (self.ly < hi_y) & (self.ly + self.lh > lo_y))[0]
        lots = [(self.lots[k], self.tbx.get(self.lots[k][0])) for k in pick.tolist()]
        n = self.proj.name
        box = (x0 * SIDE - 1, y0 * SIDE - 1, x1 * SIDE + 1, y1 * SIDE + 1)
        return _h("compile", cells, lots, self.code, self.knoxlots, self.spawn,
                  bmp_window_hash(self.proj.dir / f"{n}.bmp", *box),
                  bmp_window_hash(self.proj.dir / f"{n}_veg.bmp", *box))


def cells_done(lots: Path, cells) -> bool:
    x0, y0, x1, y1 = cells
    for y in range(y0, y1):
        for x in range(x0, x1):
            h, p = lots / f"{x}_{y}.lotheader", lots / f"world_{x}_{y}.lotpack"
            if not (h.is_file() and p.is_file() and h.stat().st_size and p.stat().st_size):
                return False
    return True


def neighbours(blocks: dict, bid: str) -> list[str]:
    b = blocks[bid]
    out = []
    for o in blocks.values():
        if o["id"] != bid and abs(o["bx"] - b["bx"]) <= 1 and abs(o["by"] - b["by"]) <= 1:
            out.append(o["id"])
    return sorted(out)


def audit_key(proj: Project, by_id: dict, bid: str) -> str:
    comp = proj.stamps.get("compile") or {}
    parts = [(n, (comp.get(n) or {}).get("key")) for n in [bid] + neighbours(by_id, bid)]
    return _h("audit", parts, file_hash(TOOLS / "audit_metro_sections.py"))


def stage_compile_audit(args, proj: Project, status: Status, do_compile=True, do_audit=True) -> bool:
    blocks = proj.blocks()
    by_id = {b["id"]: b for b in blocks}
    lots = proj.dir / "lots"
    lots.mkdir(exist_ok=True)
    inputs = CompileInputs(args, proj) if do_compile else None
    env = knox_env(args)
    queue = []
    work = proj.bdir / "work"
    py_audit = sys.executable
    # Blocks with an audit queued or running: one writer per report.
    auditing: set[str] = set()

    def audit_job(bid: str) -> Job:
        auditing.add(bid)
        b = by_id[bid]
        x0, y0, x1, y1 = b["cells"]
        out = proj.bdir / "audit" / f"{bid}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        job = Job(f"audit {bid}", "audit",
                  [py_audit, "-I", TOOLS / "audit_metro_sections.py", "--section",
                   f"{x0},{y0},{x1},{y1}", "--lots", lots, "--json", out,
                   "--bitmap", proj.dir / f"{proj.name}.bmp", "--bitmap-origin", "0,0",
                   "--procs", str(args.audit_procs)],
                  WT, dict(os.environ), args.logs / "audit" / f"{bid}.log", args.audit_cap_gb, block=bid)
        job.key = audit_key(proj, by_id, bid)
        job.out = out
        # Its pool's processes, each busy (the parent waits on them).
        job.weight = max(1, args.audit_procs)
        job.widenable(8, lambda n: job.cmd.__setitem__(job.cmd.index("--procs") + 1, str(n)))
        return job

    for b in selected(args, blocks):
        bid = b["id"]
        status.set(bid, cells=b["cells"], buildings=b.get("buildings", 0))
        if do_compile:
            key = inputs.key(b["cells"])
            if (proj.fresh("compile", key, bid) and cells_done(lots, b["cells"])
                    and not args.force_stage("compile")):
                if status.block(bid)["state"] in ("pending", "building", "built", "compiling",
                                                   "failed: compile"):
                    status.set(bid, state="compiled")
            else:
                x0, y0, x1, y1 = b["cells"]
                src = work / bid
                job = Job(f"compile {bid}", "compile",
                          [args.knox_python, "-u", TOOLS / "compile_bands.py", "--worker",
                           "--project", proj.dir, "--y0", y0, "--y1", y1, "--x0", x0, "--x1", x1,
                           "--src", src, "--staging", lots, "--knoxlots", args.knoxlots, "--move",
                           "--row-workers", args.row_workers],
                          KNOX, env, args.logs / "compile" / f"{bid}.log", args.compile_cap_gb, block=bid)
                job.key, job.src = key, src
                job.weight = max(1, args.row_workers)
                # A block's 12 rows of cells, made at once (map_source: each row on its own).
                job.widenable(6, lambda n, job=job: job.cmd.__setitem__(
                    job.cmd.index("--row-workers") + 1, n))
                queue.append(job)
                continue
        if do_audit and not (proj.fresh("audit", audit_key(proj, by_id, bid), bid)
                             and not args.force_stage("audit")):
            if cells_done(lots, b["cells"]):
                queue.append(audit_job(bid))
    if not queue:
        log("compile, audit: every block up to date")
        return True
    if args.dry_run:
        log(f"compile, audit: would run {len(queue)} jobs: "
            + " ".join(j.name.replace(' ', ':') for j in queue[:30]))
        return True
    n_comp = sum(1 for j in queue if j.kind == "compile")
    log(f"compile, audit: {n_comp} blocks to compile, {len(queue) - n_comp} to audit")

    def started(job):
        if job.kind == "compile":
            src = job.src
            if src.exists():
                shutil.rmtree(src, ignore_errors=True)
            src.mkdir(parents=True)
            status.set(job.block, state="compiling")
        else:
            # The neighbours' cells as they are now, not when it was queued.
            job.key = audit_key(proj, by_id, job.block)
            # Exit 1 is "defects" and also a crash: only a report this run
            # wrote counts as an audit.
            try:
                job.out.unlink()
            except OSError:
                pass
            status.set(job.block, state="auditing")

    def ended(job, rc, secs):
        got = {"peak_gb": round(job.peak / GB, 2), "seconds": round(secs, 1)}
        if job.kind == "compile":
            shutil.rmtree(job.src, ignore_errors=True)
            b = by_id[job.block]
            if rc != 0 or not cells_done(lots, b["cells"]):
                status.set(job.block, state="failed: compile",
                           compile={**got, "exit": rc, "over_cap": job.over})
                return False
            x0, y0, x1, y1 = b["cells"]
            proj.block_stamp("compile", job.block, job.key, **got)
            status.set(job.block, state="compiled", compile={**got, "cells": (x1 - x0) * (y1 - y0)})
            status.write_block_json(job.block)
            return True
        report = GM._read_json(job.out, {}) or {}
        if rc not in (0, 1) or not report.get("sections"):
            status.set(job.block, state="failed: audit", audit={**got, "exit": rc})
            return False
        auditing.discard(job.block)
        if job.key != audit_key(proj, by_id, job.block):
            # A neighbour compiled while it ran (full run 2026-11-22: 26 shells, 63 rooms
            # without floor and 4 road breaks at block seams, all of them read before the
            # neighbour's cells were there): not an audit of these cells; more() runs it again.
            status.set(job.block, state="compiled")
            return True
        sec = report["sections"][0]
        counts = sec.get("counts") or {}
        defects = {k: v for k, v in counts.items() if v}
        proj.block_stamp("audit", job.block, job.key, **got)
        status.set(job.block, state="defects" if defects else "audited-clean",
                   audit={**got, "counts": counts})
        status.write_block_json(job.block, audit_report=sec)
        return True

    def more(job):
        """After a compile: the block's audit, and its compiled neighbours'
        again (their road-seam check now sees across into it). After an
        audit that a neighbour's compile overtook: that audit again."""
        if not do_audit:
            return []
        if job.kind == "audit":
            stale = (job.block not in auditing
                     and not proj.fresh("audit", audit_key(proj, by_id, job.block), job.block))
            return [audit_job(job.block)] if stale else []
        out = [] if job.block in auditing else [audit_job(job.block)]
        for n in neighbours(by_id, job.block):
            st = status.block(n)["state"]
            if (n not in auditing and st in ("audited-clean", "defects")
                    and cells_done(lots, by_id[n]["cells"])):
                if not proj.fresh("audit", audit_key(proj, by_id, n), n):
                    out.append(audit_job(n))
        return out

    failed = Runner(args, started, ended).run(queue, more=more)
    try:
        work.rmdir()
    except OSError:
        pass
    if failed:
        raise Failed(f"compile/audit: {len(failed)} jobs failed: {' '.join(j.name for j in failed)}")
    if do_compile and not args.only:
        want = [b["cells"] for b in blocks]
        if all(cells_done(lots, c) for c in want):
            n = sum((c[2] - c[0]) * (c[3] - c[1]) for c in want)
            GM._write_json(lots / ".metro_compile_done.json",
                           {"cells": n, "blocks": len(want), "by": "tools/metro_blocks.py",
                            "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    return True


# ---- main ----------------------------------------------------------------------------------

def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", type=Path, default=GM.PROJECT)
    ap.add_argument("--region", type=Path, default=GM.REGION)
    ap.add_argument("--stage", choices=STAGES + ("all",), default="all",
                    help="run this step only (with what it needs up to date)")
    ap.add_argument("--only", default="", help="comma list of block ids (b06_05,...) for "
                                               "layout, compile and audit")
    ap.add_argument("--force", action="store_true", help="run the --stage again even if fresh")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true", help="write STATUS.md and exit")
    ap.add_argument("--block-cells", type=int, default=12)
    ap.add_argument("--room-solver", type=int, choices=(0, 1), default=None)
    ap.add_argument("--solver-processes", type=int, default=8,
                    help="room solver processes in the prewarm")
    ap.add_argument("--build-cap-gb", type=float, default=14.0,
                    help="plan, prewarm and finish: the whole process tree (finish fits its yard "
                         "sections beside the build process under it)")
    ap.add_argument("--yard-jobs", type=int, default=12, help="finish: yard sections at once")
    ap.add_argument("--yard-tiles", type=int, default=3000, help="finish: yard section core side")
    ap.add_argument("--layout-cap-gb", type=float, default=4.0)
    ap.add_argument("--compile-cap-gb", type=float, default=8.0)
    ap.add_argument("--audit-cap-gb", type=float, default=4.0)
    ap.add_argument("--audit-procs", type=int, default=2)
    ap.add_argument("--block-workers", type=int, default=0,
                    help="processes laying out one block's buildings (KNOXBUILD_WORKERS); "
                         "0: one per 1500 buildings, up to 4")
    ap.add_argument("--row-workers", type=int, default=1,
                    help="rows of a block compiled at once inside its process")
    ap.add_argument("--headroom-gb", type=float, default=4.0, help="RAM always left free")
    ap.add_argument("--cpu-max", type=float, default=100.0,
                    help="no new job while the PC's CPU use is at or over this percent")
    ap.add_argument("--max-procs", type=int, default=18, help="jobs at once, at most")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--report-dir", type=Path, default=REPORT)
    ap.add_argument("--logs", type=Path, default=None,
                    help="default <report dir>/logs")
    ap.add_argument("--knox-python", default=os.environ.get("KNOX_PYTHON") or str(GM.DEFAULT_PYTHON))
    ap.add_argument("--knoxlots", type=Path,
                    default=Path(os.environ.get("KNOXLOTS") or (GM.KNOX / "knoxlots.exe" if (GM.KNOX / "knoxlots.exe").is_file() else GM.MAIN_KNOX / "knoxlots.exe")))
    args = ap.parse_args(argv)
    args.logs = (args.logs or (args.report_dir / "logs")).resolve()
    # --max-procs holds for every stage: the global steps' own pools (the room
    # solver's processes in the prewarm, the yard sections in the finish) and
    # a block's workers or audit pool, not only the jobs the Runner starts.
    args.max_procs = max(1, args.max_procs)
    args.clamped = []
    for name in ("solver_processes", "yard_jobs", "block_workers", "audit_procs"):
        value = getattr(args, name)
        if value > args.max_procs:
            setattr(args, name, args.max_procs)
            args.clamped.append(f"--{name.replace('_', '-')} {value} clamped to --max-procs "
                                f"{args.max_procs}")
    # --force reruns the --stage named (thin goes with layout)
    args.force_stage = lambda st: bool(args.force) and args.stage in (st, "layout" if st == "thin" else st)
    return args


def main(argv=None) -> int:
    args = parse(argv)
    GM.set_logs(args.logs)
    proj = Project(args)
    status = Status(proj)
    if args.status:
        status.write()
        print(proj.report / "STATUS.md")
        return 0
    if not proj.dir.is_dir():
        log(f"FAILED no project {proj.dir}")
        return 1
    if (proj.dir / ".metro_lock").exists():
        log(f"FAILED {proj.dir / '.metro_lock'} exists: generate_metro.py is running on it "
            f"(delete the file if not)")
        return 1
    lock = proj.dir / ".metro_blocks_lock"
    if not args.dry_run:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
        except FileExistsError:
            log(f"FAILED {lock} exists: another run is active (delete it if not)")
            return 1
    proj.bdir.mkdir(exist_ok=True)
    want = STAGES if args.stage == "all" else (args.stage,)
    t0 = time.time()
    log(f"start {proj.dir} stages {','.join(want)}, {free_bytes() / GB:.1f} GB free, "
        f"headroom {args.headroom_gb:g} GB, at most {args.max_procs} processes")
    for note in args.clamped:
        log(f"note: {note}")
    frozen = code_snapshot()
    log(f"code {frozen['id']}: an edit to it during the run stops the run before its next stage")

    def unchanged(stage: str) -> None:
        now = code_snapshot()
        if now != frozen:
            changed = sorted(k for k in frozen if k != "id" and frozen[k] != now.get(k))
            raise Failed(f"the code changed during the run ({', '.join(changed)}): stopped before "
                         f"{stage}, so no stage mixes two versions; run again when the edits "
                         f"are done (what is up to date is kept)")

    try:
        if "plan" in want:
            stage_plan(args, proj, status)
        if not (proj.bdir / "manifest.json").is_file():
            raise Failed("no block plan yet: run --stage plan")
        if "prewarm" in want:
            unchanged("prewarm")
            stage_prewarm(args, proj, status)
        if "layout" in want:
            unchanged("layout")
            stage_layout(args, proj, status)
        if "finish" in want:
            unchanged("finish")
            stage_finish(args, proj, status)
        if "compile" in want or "audit" in want:
            if not (proj.dir / f"{proj.name}.pzw").is_file():
                raise Failed("no .pzw yet: run --stage finish")
            unchanged("compile and audit")
            stage_compile_audit(args, proj, status, do_compile="compile" in want,
                                do_audit="audit" in want)
    except Failed as exc:
        log(f"FAILED {exc}")
        status.write()
        return 1
    finally:
        if not args.dry_run:
            try:
                lock.unlink()
            except OSError:
                pass
    status.write()
    log(f"OK {','.join(want)} in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
