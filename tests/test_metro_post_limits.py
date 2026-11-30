"""Full-scale limits of the metro post tools.

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_metro_post_limits.py

- cave_squares.py writes output/restamp/cave_squares.json (nothing did before)
- audit_map.py and add_rooms.py take --list FILE (a lot block's names overrun
  the Windows command line through --cells)
- restamp_city.py appends progress to a journal instead of rewriting a growing
  json, and backs up only the cells a write changes (or all, or none)
- pentagram.py reads only the city cells and never reuses another map's
  house_points.json
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import polish_house_lots as ph  # noqa: E402

NONE = 0xFFFFFFFF


def room(name: str, rects=(), z: int = 0) -> dict:
    return {"name": name, "z": z, "rects": [tuple(r) for r in rects], "objects": []}


def make_cell(lots: Path, cx: int, cy: int, rooms: list, buildings: list, squares: dict,
              lo: int = 0, hi: int = 1, names=("floor_a", "wall_b", "rock_c")) -> None:
    header = {"version": 1, "names": list(names), "field_a": 8, "field_b": 8, "lo": lo, "hi": hi,
              "rooms": rooms, "buildings": buildings, "chunks": bytearray(1024)}
    lots.mkdir(parents=True, exist_ok=True)
    (lots / f"{cx}_{cy}.lotheader").write_bytes(ph.write_header(header))
    ph.write_pack(lots / f"world_{cx}_{cy}.lotpack", 1, lo, hi, dict(squares))


# ---------------------------------------------------------------- 4. cave_squares

def cave_lots(tmp_path: Path) -> Path:
    lots = tmp_path / "lots"
    # Cell 200_190: a cave leg (sgf_caveleg, z=-3), a house basement (z=-1) and a
    # rock wall square with no room at z=-3.
    make_cell(lots, 200, 190,
              [room("sgf_caveleg", [(10, 10, 2, 1)], z=-3), room("basement", [(50, 50, 1, 1)], z=-1),
               room("kitchen", [(5, 5, 1, 1)], z=0)],
              [[0], [1, 2]],
              {(10, 10, -3): [0, 0], (11, 10, -3): [0, 0, 2], (12, 10, -3): [NONE, 2],
               (50, 50, -1): [1, 0], (5, 5, 0): [2, 0]}, lo=-3, hi=1)
    # Cell 201_190: only a basement, no sgf_ room at all.
    make_cell(lots, 201, 190, [room("basement", [(1, 1, 1, 1)], z=-1)], [[0]],
              {(1, 1, -1): [0, 0]}, lo=-1, hi=0)
    # Cell 202_190: above ground only.
    make_cell(lots, 202, 190, [room("kitchen", [(1, 1, 1, 1)])], [[0]], {(1, 1, 0): [0, 0]})
    return lots


def test_cave_squares_takes_sgf_rooms_below_ground(tmp_path):
    import cave_squares as cs
    lots = cave_lots(tmp_path)
    pts = cs.collect(lots)
    assert pts == [[200 * 256 + 10, 190 * 256 + 10, -3], [200 * 256 + 11, 190 * 256 + 10, -3]]


def test_cave_squares_all_takes_every_square_below_ground(tmp_path):
    import cave_squares as cs
    lots = cave_lots(tmp_path)
    pts = cs.collect(lots, every=True)
    assert pts == sorted(pts)
    assert [200 * 256 + 12, 190 * 256 + 10, -3] in pts          # the roomless rock square
    assert [200 * 256 + 50, 190 * 256 + 50, -1] in pts          # the basement
    assert [201 * 256 + 1, 190 * 256 + 1, -1] in pts
    assert all(z < 0 for _, _, z in pts) and len(pts) == 5


def test_cave_squares_main_writes_the_file_its_readers_expect(tmp_path, monkeypatch):
    import cave_squares as cs
    lots = cave_lots(tmp_path)
    monkeypatch.setattr(cs.p, "live", lambda: lots)
    out = tmp_path / "restamp" / "cave_squares.json"
    assert cs.main(["--out", str(out), "--processes", "1"]) == 0
    data = json.loads(out.read_text())
    # pentagram: np.array(data) of [x, y, z]; add_breaches and cave_caverns: x, y, z in data.
    assert all(len(row) == 3 for row in data)
    assert [(x, y) for x, y, z in data if z == -3] == [(200 * 256 + 10, 190 * 256 + 10),
                                                         (200 * 256 + 11, 190 * 256 + 10)]
    # The same lots give the same bytes, parallel or not.
    again = tmp_path / "again.json"
    many = [f for f in range(70)]
    for i in many:                     # enough cells for the process pool to start
        make_cell(lots, 100 + i, 100, [room("kitchen", [(1, 1, 1, 1)])], [[0]], {(1, 1, 0): [0, 0]})
    assert cs.main(["--out", str(again), "--processes", "3"]) == 0
    assert again.read_bytes() == out.read_bytes()


def test_cave_squares_refuses_without_lots(monkeypatch):
    import cave_squares as cs
    monkeypatch.delenv("SPRINGFIELD_LOTS", raising=False)
    if not cs.p.lots_target.is_metro():
        pytest.skip("not the metro worktree")
    with pytest.raises(SystemExit):
        cs.main(["--out", os.devnull])


# ---------------------------------------------------------------- 5. --list

def test_cell_args_reads_a_list_file(tmp_path):
    import audit_map as am
    f = tmp_path / "cells.txt"
    f.write_text("# block 3,4\n162_170\n\nworld_163_170.lotpack\n 164_170.lotheader \n162_170\n")
    assert am.cell_args(["1_2"], f) == [(1, 2), (162, 170), (163, 170), (164, 170)]
    assert am.cell_args(None, None) is None
    assert am.cell_args([], None) is None
    bad = tmp_path / "bad.txt"
    bad.write_text("162-170\n")
    with pytest.raises(SystemExit):
        am.cell_args(None, bad)


def test_list_of_a_whole_region_needs_no_command_line(tmp_path):
    import audit_map as am
    cells = [(x, y) for x in range(126, 298) for y in range(134, 279)]      # 24,940 cells
    f = tmp_path / "region.txt"
    f.write_text("\n".join(f"{x}_{y}" for x, y in cells))
    assert len(" ".join(f"{x}_{y}" for x, y in cells)) > 32767              # too long for --cells
    assert am.cell_args(None, f) == cells


class Reached(Exception):
    pass


def test_audit_map_main_takes_list(tmp_path, monkeypatch):
    import audit_map as am
    f = tmp_path / "cells.txt"
    f.write_text("160_156\n161_156\n")
    got = {}
    real = am.cell_args

    def spy(cells, list_file):
        got["cells"] = real(cells, list_file)
        return got["cells"]

    def stop():
        raise Reached
    monkeypatch.setattr(am, "cell_args", spy)
    monkeypatch.setattr(am, "known_sprites", stop)
    monkeypatch.setattr(am.lots_target, "guard", lambda path: Path(path))
    with pytest.raises(Reached):
        am.main(["--lots", str(tmp_path), "--list", str(f)])
    assert got["cells"] == [(160, 156), (161, 156)]


def test_add_rooms_plan_takes_list(tmp_path, monkeypatch):
    import add_rooms as ar
    f = tmp_path / "cells.txt"
    f.write_text("160_156\n161_157\n")
    got = {}

    def fake_plan(folder, cells, processes):
        got["cells"] = cells
        return {"rooms": [], "squares": 0, "buildings": 0, "by_name": {}}
    monkeypatch.setattr(ar, "plan", fake_plan)
    monkeypatch.setattr(ar.am, "known_sprites", lambda: None)
    monkeypatch.setitem(vars(ar.p), "LIVE", tmp_path)
    monkeypatch.setattr(ar, "FIX", tmp_path / "fix")
    monkeypatch.setattr(ar, "PLAN", tmp_path / "fix" / "rooms_plan.json")
    assert ar.main(["--plan", "--list", str(f)]) == 0
    assert got["cells"] == [(160, 156), (161, 157)]


# ---------------------------------------------------------------- 6. restamp_city

@pytest.fixture
def rc(tmp_path, monkeypatch):
    import restamp_city as rc
    monkeypatch.setattr(rc, "DONE", tmp_path / "city_done_metro.json")
    monkeypatch.setattr(rc, "JOURNAL", tmp_path / "city_done_metro.jsonl")
    monkeypatch.setattr(rc, "LOG", tmp_path / "city.log")
    monkeypatch.setattr(rc, "BACKUPS", tmp_path / "lot_backups")
    monkeypatch.setattr(rc, "SEED", [])
    return rc


def test_progress_is_appended_and_the_state_file_stays_small(rc):
    done = rc.load_done()
    assert done["restamp"] == {} and done["curbs"] == {}
    rc.save_done(done)
    small = rc.DONE.stat().st_size
    for i in range(3000):
        rc.record(done, "restamp", f"{126 + i % 172}_{134 + i // 172}", {"ok": True, "s": 1.0, "changed": ["1_1"]})
    rc.record(done, "curbs", "126_134", {"ok": True})
    assert rc.DONE.stat().st_size == small                  # never rewritten per cell
    lines = rc.JOURNAL.read_text().splitlines()
    assert len(lines) == 3001
    again = rc.load_done()
    assert len(again["restamp"]) == 3000 and again["curbs"] == {"126_134": {"ok": True}}


def test_a_cut_short_journal_line_is_skipped(rc):
    done = rc.load_done()
    rc.record(done, "restamp", "130_140", {"ok": True})
    with rc.JOURNAL.open("a") as f:
        f.write('{"phase": "restamp", "cell": "131_1')        # the run was stopped mid-line
    again = rc.load_done()
    assert again["restamp"] == {"130_140": {"ok": True}}


def test_an_old_done_file_is_carried_into_the_journal_once(rc):
    rc.DONE.write_text(json.dumps({"restamp": {"1_1": {"ok": True}, "2_2": "seed"}, "curbs": {"1_1": {"ok": True}},
                                   "backup": "C:/backups/city_1"}))
    done = rc.load_done()
    assert set(done["restamp"]) == {"1_1", "2_2"} and set(done["curbs"]) == {"1_1"}
    assert done["backup"] == "C:/backups/city_1"
    state = json.loads(rc.DONE.read_text())
    assert "restamp" not in state and state["backup"] == "C:/backups/city_1"
    rc.load_done()                                           # a second load adds nothing
    assert len(rc.JOURNAL.read_text().splitlines()) == 3


def test_backup_modes(rc, tmp_path, monkeypatch):
    lots = tmp_path / "lots"
    lots.mkdir()
    (lots / "a.lotheader").write_bytes(b"h")
    monkeypatch.setitem(vars(rc.p), "LIVE", lots)
    done = rc.load_done()
    assert rc.prepare_backup(done, "none") is None and not rc.BACKUPS.exists()
    folder = rc.prepare_backup(done, "changed")
    assert folder and done["backup_mode"] == "changed" and not Path(folder).exists()   # nothing copied yet
    assert rc.prepare_backup(rc.load_done(), "changed") == folder                      # a resumed run keeps it
    done2 = {"restamp": {}, "curbs": {}, "backup": None, "backup_mode": None}
    rc.prepare_backup(done2, "all")
    assert done2["backup_mode"] == "all" and (Path(done2["backup"]) / "a.lotheader").exists()


def test_backup_first_touch_keeps_the_cell_as_it_was_before_the_run(tmp_path):
    import restamp_lots as rl
    lots, dest = tmp_path / "lots", tmp_path / "backup"
    lots.mkdir()
    (lots / "5_6.lotheader").write_bytes(b"before")
    (lots / "world_5_6.lotpack").write_bytes(b"pack before")
    rl.backup_first_touch(lots, dest, (5, 6))
    (lots / "5_6.lotheader").write_bytes(b"after restamp")
    rl.backup_first_touch(lots, dest, (5, 6))                # curbs on the same cell later
    assert (dest / "5_6.lotheader").read_bytes() == b"before"
    assert (dest / "world_5_6.lotpack").read_bytes() == b"pack before"
    assert sorted(p.name for p in dest.iterdir()) == ["5_6.lotheader", "world_5_6.lotpack"]
    rl.backup_first_touch(lots, dest, (7, 7))                # a cell with no files: nothing
    assert len(list(dest.iterdir())) == 2


def test_workers_pass_the_backup_folder(rc, monkeypatch, tmp_path):
    import curbs_sidewalks as cs
    import restamp_lots as rl
    seen = {}

    def fake_rl(cx, cy, live, backup=True, backup_dir=None):
        seen["rl"] = (backup, backup_dir)
        return {"problems": {}, "changed": [], "report": {"lots": 0, "stamped": 0, "kept": 0, "farms": 0,
                                                          "trailer_lots": 0}}

    def fake_cs(cx, cy, live, backup=True, backup_dir=None):
        seen["cs"] = (backup, backup_dir)
        return {"problems": {}}
    monkeypatch.setattr(rl, "write", fake_rl)
    monkeypatch.setattr(cs, "write", fake_cs)
    assert rc._restamp((1, 1), "X")[1]["ok"] and rc._curbs((1, 1), "X")[1]["ok"]
    assert seen == {"rl": (False, "X"), "cs": (False, "X")}


# ---------------------------------------------------------------- 7. pentagram

def house_rooms():
    # A bedroom house of 7 x 7 = 49 ground squares (40..400 qualifies).
    return [room("bedroom", [(10, 10, 7, 7)]), room("kitchen", [(10, 20, 2, 2)])], [[0, 1]]


def pent_lots(tmp_path: Path) -> Path:
    lots = tmp_path / "lots"
    rooms, buildings = house_rooms()
    make_cell(lots, 170, 170, rooms, buildings, {(10, 10, 0): [0, 0]})       # city
    make_cell(lots, 242, 238, rooms, buildings, {(10, 10, 0): [0, 0]})       # city corner (inclusive)
    make_cell(lots, 140, 150, rooms, buildings, {(10, 10, 0): [0, 0]})       # a town / the country
    make_cell(lots, 243, 238, rooms, buildings, {(10, 10, 0): [0, 0]})       # just east of the city
    return lots


def test_pentagram_reads_only_city_cells(tmp_path):
    import pentagram as pg
    lots = pent_lots(tmp_path)
    assert [h.stem for h in pg.city_headers(lots)] == ["170_170", "242_238"]
    hs = pg.houses(lots, tmp_path / "house_points.json")
    assert sorted((int(c), int(d)) for _, _, c, d in hs) == [(170, 170), (242, 238)]
    assert all(c * 256 <= x < (c + 1) * 256 and d * 256 <= y < (d + 1) * 256 for x, y, c, d in hs)


def test_pentagram_cache_is_keyed_to_the_map(tmp_path, monkeypatch):
    import pentagram as pg
    lots = pent_lots(tmp_path)
    cache = tmp_path / "house_points.json"
    # The first format: a bare list from an old map. Never used.
    cache.write_text(json.dumps([[1.0, 2.0, 3, 4]]))
    hs = pg.houses(lots, cache)
    assert len(hs) == 2 and isinstance(json.loads(cache.read_text()), dict)
    # The same map again: the cache is used (reading a header would fail).
    monkeypatch.setattr(pg.p, "read_header", lambda path: (_ for _ in ()).throw(AssertionError("read")))
    assert len(pg.houses(lots, cache)) == 2
    monkeypatch.undo()
    # Another map folder with the same cells: read again.
    other = tmp_path / "other"
    rooms, buildings = house_rooms()
    make_cell(other, 171, 171, rooms, buildings, {(10, 10, 0): [0, 0]})
    hs = pg.houses(other, cache)
    assert [(int(c), int(d)) for _, _, c, d in hs] == [(171, 171)]
    # An edited header in the same folder: read again.
    pg.houses(lots, cache)
    make_cell(lots, 170, 170, [room("kitchen", [(1, 1, 1, 1)])], [[0]], {(1, 1, 0): [0, 0]})
    os.utime(lots / "170_170.lotheader", ns=(1, 1))
    hs = pg.houses(lots, cache)
    assert [(int(c), int(d)) for _, _, c, d in hs] == [(242, 238)]


def test_pentagram_with_no_houses_gives_an_empty_table(tmp_path):
    import pentagram as pg
    lots = tmp_path / "lots"
    make_cell(lots, 170, 170, [room("kitchen", [(1, 1, 1, 1)])], [[0]], {(1, 1, 0): [0, 0]})
    hs = pg.houses(lots, tmp_path / "hp.json")
    assert hs.shape == (0, 4)
