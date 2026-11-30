"""tools/post_metro.py: the post pipeline's fixed order and commands.

- every tool that only writes when told to carries its flag (a tool run
  without it plans or prints help and exits 0, and would be stamped done);
- every script named exists;
- the order keeps the documented constraints:
  cave_squares before pentagram, cleanup before the lake sites, lake sites
  before rural life before street life, zombie density after every room
  writer and before the final audit;
- tools that import KnoxMap's code run in its venv;
- it refuses without SPRINGFIELD_LOTS / SPRINGFIELD_MOD / SPRINGFIELD_REBUILD.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import post_metro as PM  # noqa: E402


def _plan():
    return PM.steps(4, 3)


def test_flags_present():
    for name, _docs, cmd in _plan():
        if name.endswith("_plan"):
            continue                 # the read-only planning half
        script = Path(cmd[2]).stem
        flag = PM.FLAGGED.get(script)
        if flag:
            assert flag in cmd, f"{name}: {script} needs {flag}"
    # the plain-write tools carry --write
    by_name = {n: c for n, _d, c in _plan()}
    for n in ("lake_sites", "rural_life", "street_life", "zombie_density", "move_starts"):
        assert "--write" in by_name[n], n


def test_scripts_exist():
    for name, _docs, cmd in _plan():
        assert Path(cmd[2]).is_file(), (name, cmd[2])


def test_order_constraints():
    names = [n for n, _d, _c in _plan()]
    pos = {n: i for i, n in enumerate(names)}
    assert pos["add_life"] == pos["place_metro"] + 1
    assert pos["cave_squares"] < pos["pentagram"] < pos["add_breaches"]
    assert pos["add_life"] < pos["add_underground"] and pos["cave_walk"] < pos["build_square"]
    assert pos["build_square"] < pos["check_room_only_squares"] < pos["vanilla_gates"] < pos["lake_sites"]
    assert "check_ghost_rooms" not in pos       # a rate in vanilla_gates (vanilla has 322)
    assert not {"check_building_gaps", "check_room_floors", "check_missing_beds"} & set(pos)
    assert pos["lake_sites"] < pos["rural_life"] < pos["street_life"]
    assert pos["town_stations"] < pos["zombie_density"] < pos["final_audit"]
    assert pos["zombie_density_check"] < pos["pack_ground"] < pos["pack_ground_check"] < pos["final_audit"]
    assert names[-1] == "final_audit"


def test_venv_tools():
    by_name = {n: c for n, _d, c in _plan()}
    for n in ("add_life", "write_town_spawns"):
        assert by_name[n][0].endswith("python.exe") and ".venv" in by_name[n][0], n


def test_refuses_without_targets():
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPRINGFIELD_")}
    proc = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "post_metro.py")],
                          capture_output=True, text=True, env=env, cwd=ROOT)
    assert proc.returncode == 2 and "REFUSED" in proc.stdout


def test_from_with_skip_keeps_every_later_step():
    """--from with --skip runs every later step not skipped (it once started
    two steps late when the skipped ones came before it)."""
    proc = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "post_metro.py"), "--dry-run",
                           "--from", "make_square_props", "--skip", "build_mall", "make_mall_signs"],
                          capture_output=True, text=True, cwd=ROOT)
    rows = [l.split()[1] for l in proc.stdout.splitlines() if l[:4].strip() and not l.startswith("skipping")]
    assert rows[0] == "make_square_props" and rows[1] == "build_square", rows[:3]
    assert "build_mall" not in rows and "vanilla_gates" in rows


def test_no_restamp_and_repairs_only_check():
    """Restamp is gone; the repair tools run read only (--check) as gates."""
    repairs = {"fix_room_only_squares", "drop_empty_rooms"}
    gone = {"restamp_city", "restamp_lots", "curbs_sidewalks", "trim_room_overlaps", "add_rooms",
            "clear_orphans", "verify_clear"}
    seen = set()
    for name, _d, cmd in _plan():
        script = Path(cmd[2]).stem
        assert script not in gone, name
        if script in repairs:
            seen.add(script)
            assert "--check" in cmd and not {"--live", "--apply", "--write"} & set(cmd), name
    assert seen == repairs


def test_state_belongs_to_one_lots_folder(tmp_path, monkeypatch):
    """Stamps and tool records made for one lots folder refuse another, until
    --archive-state moves them aside (a rehearsal's restamp journal would have
    made the real run skip its cells)."""
    a, b = tmp_path / "stateA", tmp_path / "stateB"
    monkeypatch.setattr(PM, "STATE_DIRS", (a, b))
    monkeypatch.setattr(PM, "ROOT", tmp_path)
    lots1, lots2 = tmp_path / "lots1", tmp_path / "lots2"
    lots1.mkdir(); lots2.mkdir()
    assert PM.claim_state(lots1, False) is None              # fresh: claimed
    (b / "city_done_metro.jsonl").write_text("x", encoding="utf-8")
    assert PM.claim_state(lots1, False) is None              # same lots: fine
    msg = PM.claim_state(lots2, False)
    assert msg and msg.startswith("REFUSED") and "lots1" in msg
    assert PM.claim_state(lots2, True) is None               # archived, then claimed
    assert not (b / "city_done_metro.jsonl").exists()
    archived = list((tmp_path / "output" / "metro" / "state_archive").glob("*/stateB/city_done_metro.jsonl"))
    assert len(archived) == 1


def test_unmarked_state_is_refused(tmp_path, monkeypatch):
    a = tmp_path / "state"
    a.mkdir()
    (a / "old.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(PM, "STATE_DIRS", (a,))
    lots = tmp_path / "lots"
    lots.mkdir()
    assert PM.claim_state(lots, False).startswith("REFUSED")


def test_post_refuses_a_block_build_that_is_not_clean(tmp_path):
    """metro_blocks marks a block with defects and goes on: the post pipeline must not."""
    import json
    bdir = tmp_path / "blocks_build"
    bdir.mkdir()
    (bdir / "manifest.json").write_text(json.dumps({"blocks": [{"id": "b00_00"}, {"id": "b00_01"}]}))
    status = {"blocks": {"b00_00": {"state": "audited-clean"},
                         "b00_01": {"state": "defects", "audit": {"counts": {"shell": 3, "overlap": 0}}}}}
    (bdir / "status.json").write_text(json.dumps(status))
    why = PM.blocks_clean(tmp_path)
    assert why and "1 of 2" in why and "shell" in why and "b00_01" in why
    status["blocks"]["b00_01"] = {"state": "audited-clean"}
    (bdir / "status.json").write_text(json.dumps(status))
    assert PM.blocks_clean(tmp_path) is None
    del status["blocks"]["b00_01"]                       # never audited
    (bdir / "status.json").write_text(json.dumps(status))
    assert "pending" in PM.blocks_clean(tmp_path)
    assert "no block build" in PM.blocks_clean(tmp_path / "nowhere")


def test_final_audit_reads_the_bitmap(tmp_path):
    cmd = dict((n, c) for n, _d, c in PM.steps(4, 3, project=tmp_path / "Proj", origin=(31232, 33536)))["final_audit"]
    assert cmd[cmd.index("--bitmap") + 1] == str(tmp_path / "Proj" / "Proj.bmp")
    assert cmd[cmd.index("--bitmap-origin") + 1] == "31232,33536"      # the placed lots are in the live frame


def test_fresh_moves_this_lots_state_aside(tmp_path, monkeypatch):
    dirs = (tmp_path / "post", tmp_path / "rural_life")
    monkeypatch.setattr(PM, "STATE_DIRS", dirs)
    monkeypatch.setattr(PM, "ROOT", tmp_path)
    lots = tmp_path / "lots"
    lots.mkdir()
    assert PM.claim_state(lots, False) is None
    (dirs[1] / "written.json").write_text("{}", encoding="utf-8")
    assert PM.claim_state(lots, False) is None                  # same lots: kept
    assert (dirs[1] / "written.json").is_file()
    assert PM.claim_state(lots, False, fresh=True) is None
    assert not (dirs[1] / "written.json").exists()              # fresh: archived
    assert list((tmp_path / "output" / "metro" / "state_archive").glob("*/rural_life/written.json"))
