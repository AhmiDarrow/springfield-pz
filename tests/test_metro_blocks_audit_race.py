"""metro_blocks compile/audit: a block's audit that a neighbour's compile overtakes
(the neighbour's cells land while the audit runs) is not stamped and runs again
(full run 2026-11-22: shells, floorless rooms and road breaks at block seams, all read
before the neighbour's cells were there)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import metro_blocks as MB  # noqa: E402


class _Proj(MB.Project):
    def __init__(self, root: Path):
        self.dir = root
        self.name = "P"
        self.bdir = root / "blocks_build"
        self.bdir.mkdir()
        self.stamps = {}

    def save_stamps(self):
        pass

    def blocks(self):
        return [{"id": "A", "bx": 0, "by": 0, "cells": (0, 0, 1, 1)},
                {"id": "B", "bx": 1, "by": 0, "cells": (1, 0, 2, 1)}]


class _Status:
    def __init__(self):
        self.s = {}

    def set(self, bid, **kw):
        self.s.setdefault(bid, {"state": "pending"}).update(kw)

    def block(self, bid):
        return self.s.setdefault(bid, {"state": "pending"})

    def write_block_json(self, bid, **kw):
        pass


def test_overtaken_audit_runs_again(tmp_path, monkeypatch):
    proj, status = _Proj(tmp_path), _Status()
    runs = []

    class Runner:
        def __init__(self, args, started, ended):
            self.started, self.ended = started, ended

        def finish(self, job, more):
            if job.kind == "audit":
                runs.append(job.block)
                job.out.write_text(json.dumps({"sections": [{"counts": {}}]}))
            assert self.ended(job, 0, 1.0)
            return more(job)

        def run(self, queue, more=None):
            comp_a, comp_b = queue
            self.started(comp_a)
            (audit_a,) = self.finish(comp_a, more)
            self.started(audit_a)                     # A's audit reads B's cells: not there yet
            self.started(comp_b)
            rest = self.finish(comp_b, more)          # B lands while A's audit runs
            assert [j.block for j in rest] == ["B"]   # A's audit is running: not queued twice
            rest += self.finish(audit_a, more)        # overtaken: queued again
            while rest:
                job = rest.pop(0)
                self.started(job)
                rest += self.finish(job, more)
            return []

    monkeypatch.setattr(MB, "Runner", Runner)
    monkeypatch.setattr(MB, "CompileInputs", lambda args, p: SimpleNamespace(key=lambda c: f"k{c}"))
    monkeypatch.setattr(MB, "knox_env", lambda args: {})
    monkeypatch.setattr(MB, "cells_done", lambda lots, cells: True)
    args = SimpleNamespace(only=None, dry_run=False, force_stage=lambda s: False, knox_python="py",
                           row_workers=1, knoxlots=Path("k"), logs=tmp_path / "logs",
                           compile_cap_gb=1, audit_procs=1, audit_cap_gb=1)
    assert MB.stage_compile_audit(args, proj, status)
    assert sorted(runs) == ["A", "A", "B"]
    by_id = {b["id"]: b for b in proj.blocks()}
    for bid in ("A", "B"):
        assert proj.fresh("audit", MB.audit_key(proj, by_id, bid), bid), bid
        assert status.block(bid)["state"] == "audited-clean"
