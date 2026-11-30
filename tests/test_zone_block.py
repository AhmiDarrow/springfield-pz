"""tools/zone_block.py: the tools' blocks in objects.lua stay one valid Lua table, in any order
of runs, and a file an older splice broke (the comma on an end marker) is mended."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from lupa import lua51

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import zone_block as zb  # noqa: E402

LIFE = ("  -- springfield-life", "  -- /springfield-life")
LAKE = ("  -- springfield-lake-resort", "  -- /springfield-lake-resort")
RURAL = ("  -- springfield-rural-life", "  -- /springfield-rural-life")


def zone(name, extra=""):
    return f'  {{ name = "{name}", type = "ParkingStall", x = 1, y = 2, z = 0, width = 3, height = 4{extra} }}'


def names(path):
    lua = lua51.LuaRuntime()
    lua.execute(path.read_text(encoding="utf-8"))          # a syntax error raises here
    return [z["name"] for z in lua.globals().objects.values()]


def test_blocks_join_and_replace(tmp_path):
    f = tmp_path / "objects.lua"
    f.write_text("objects = {\n" + zone("town1") + ",\n" + zone("town2") + "\n}\n", encoding="utf-8")
    zb.splice(f, *LIFE, [zone("life1"), zone("life2", ', properties = { Direction = "N" }')])
    zb.splice(f, *LAKE, [zone("lake1")])
    zb.splice(f, *RURAL, [zone("rural1"), zone("rural2")])
    assert names(f) == ["town1", "town2", "life1", "life2", "lake1", "rural1", "rural2"]
    zb.splice(f, *LAKE, [zone("lake2")])                    # a rerun replaces its own block only
    assert names(f) == ["town1", "town2", "life1", "life2", "rural1", "rural2", "lake2"]
    zb.splice(f, *LIFE, [])                                 # no zones: the block goes
    assert names(f) == ["town1", "town2", "rural1", "rural2", "lake2"]
    assert "springfield-life" not in f.read_text(encoding="utf-8")


def test_empty_table(tmp_path):
    f = tmp_path / "objects.lua"
    f.write_text("objects = {\n}\n", encoding="utf-8")
    zb.splice(f, *LIFE, [zone("a")])
    assert names(f) == ["a"]


def test_mends_the_comma_on_a_marker(tmp_path):
    """The installed map of 2026-11-22: 'life2 }' / '-- /springfield-life,' / '-- springfield-lake-resort'."""
    f = tmp_path / "objects.lua"
    f.write_text("objects = {\n" + zone("town") + ",\n" + LIFE[0] + "\n" + zone("life1") + ",\n" + zone("life2")
                 + "\n" + LIFE[1] + ",\n" + LAKE[0] + "\n" + zone("lake1") + "\n" + LAKE[1] + ",\n"
                 + RURAL[0] + "\n" + zone("rural1") + "\n" + RURAL[1] + "\n}\n", encoding="utf-8")
    with pytest.raises(Exception):
        names(f)                                            # as the game: it does not parse
    zb.splice(f, *RURAL, [zone("rural2")])                  # one tool's rerun mends every join
    assert names(f) == ["town", "life1", "life2", "lake1", "rural2"]
