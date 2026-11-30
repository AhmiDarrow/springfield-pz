"""Mall sign sprites past 512 live on a second tileset: one tileset holds at most 512 tiles."""
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import build_mall  # noqa: E402
import make_mall_signs as ms  # noqa: E402


def test_names_split_at_512_and_agree():
    assert ms.sprite_name(511) == "mallsigns_sgf_01_511"
    assert ms.sprite_name(512) == "mallsigns_sgf_02_0"
    for i in range(1024):
        assert ms.sprite_index(ms.sprite_name(i)) == i
        assert build_mall.mallsign_name(i) == ms.sprite_name(i)
    try:
        ms.sprite_name(1024)
    except SystemExit as e:
        assert "add a sheet" in str(e)
    else:
        raise AssertionError("sign 1024 needs a third sheet")


def test_tile_definition_has_no_tileset_over_512():
    signs = [{"label": "X", "orient": "N", "sprites": [ms.sprite_name(i) for i in range(550)]}]
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "SpringfieldMallSigns.tiles"
        ms.write_tiles(signs, path)
        data = path.read_bytes()
    p = 4
    _version, n = struct.unpack_from("<ii", data, p)
    p += 8
    seen = []
    for _ in range(n):
        name = data[p:data.index(b"\n", p)]
        p += len(name) + 1
        p = data.index(b"\n", p) + 1
        cols, rows, tid, total = struct.unpack_from("<iiii", data, p)
        p += 16
        assert total <= 512 and total == cols * rows
        seen.append((name.decode(), tid, total))
        for _ in range(total):
            (props,) = struct.unpack_from("<i", data, p)
            p += 4
            for _ in range(props * 2):
                p = data.index(b"\n", p) + 1
    assert p == len(data)
    assert seen == [("mallsigns_sgf_01", 1, 512), ("mallsigns_sgf_02", 2, 40)]
