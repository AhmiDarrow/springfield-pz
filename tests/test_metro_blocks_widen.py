"""metro_blocks tail widening: a job given spare processes rewrites its command for
that many workers, scales its memory cap, stays within its stage's widest, and never
drops below the workers it was made with."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import metro_blocks as MB  # noqa: E402


def _job(weight=1):
    j = MB.Job("audit b00_00", "audit", ["py", "audit.py", "--procs", str(weight)], ".", {}, Path("x.log"), 4.0)
    j.weight = weight
    j.widenable(8, lambda n: j.cmd.__setitem__(j.cmd.index("--procs") + 1, str(n)))
    return j


def test_widen_shares_spare_within_widest():
    j = _job()
    j.widen(5)
    assert j.weight == 5 and j.cmd[-1] == "5" and j.cap == int(4.0 * MB.GB * 5)
    j.widen(40)                    # capped at the stage's widest
    assert j.weight == 8 and j.cmd[-1] == "8"


def test_widen_never_below_base():
    j = _job(weight=2)
    j.widen(0)                     # no spare: keeps what it was made with
    assert j.weight == 2 and j.cmd[-1] == "2" and j.cap == int(4.0 * MB.GB)


def test_plain_job_not_widened():
    j = MB.Job("x", "compile", ["py"], ".", {}, Path("x.log"), 8.0)
    assert j.widen is None


def test_cpu_busy_is_a_fraction():
    import time
    MB._CPU.update(at=0.0, idle=0, total=0, busy=0.0)
    MB.cpu_busy()
    MB._CPU["at"] -= MB.CPU_SAMPLE_S          # as if the sample period had passed
    sum(i * i for i in range(200000))
    time.sleep(0.05)
    got = MB.cpu_busy()
    assert 0.0 <= got <= 1.0


def test_cpu_max_flag():
    args = MB.parse(["--cpu-max", "85"])
    assert args.cpu_max == 85.0 and MB.parse([]).cpu_max == 100.0
