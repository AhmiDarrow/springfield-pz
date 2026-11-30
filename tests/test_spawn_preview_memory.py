"""The spawn picker's picture is made from a small copy of the map preview,
read a strip at a time, never from the whole preview decoded at once
(KnoxMap tools/small_preview.py; used by tools/make_map_mod.py
write_spawn_pyramid, which place_metro runs, and tools/spawn_map_icons.py).

    py -3 -I -m pytest -q -p no:cacheprovider tests/test_spawn_preview_memory.py

The 1.6 G-pixel metro preview, decoded whole, converted and resized, peaked at
about 13 GB; streamed, a synthetic 43800 x 36900 PNG peaks at 0.6 GB. These
tests check the streamed picture is the same picture, that no strip is bigger
than the budget, and that the cache is reused only for the same preview.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
KNOX = REPO / "tools" / "knoxmap" / "KnoxMap"
VENV_PY = KNOX / ".venv" / "Scripts" / "python.exe"


def _load():
    spec = importlib.util.spec_from_file_location(
        "small_preview_under_test", KNOX / "tools" / "small_preview.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SP = _load()


def _picture(w: int, h: int, seed: int = 3) -> np.ndarray:
    """Smooth with noise, so Pillow's adaptive filter picks every filter type."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    a = np.stack([(xx * 7 + yy) % 256, (yy * 5) % 256, (xx ^ yy) % 256], axis=-1)
    a = a + rng.integers(0, 9, size=a.shape)
    return (a % 256).astype(np.uint8)


@pytest.fixture
def tmp():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


@pytest.fixture
def small_strips(monkeypatch):
    # A few rows a strip, so every picture here crosses many strip edges.
    monkeypatch.setattr(SP, "STRIP_BYTES", 2000)


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "LA", "P"])
def test_streamed_decode_matches_whole_decode(tmp, small_strips, mode):
    base = Image.fromarray(_picture(157, 83))
    image = base.convert(mode) if mode != "P" else base.quantize(64)
    path = tmp / "m_preview.png"
    image.save(path, format="PNG")                 # Pillow's adaptive filters
    got, size = SP.stream_reduce(str(path), 1)
    assert size == (157, 83)
    with Image.open(path) as src:
        want = src.convert("RGB")
    assert np.array_equal(np.asarray(got), np.asarray(want))


@pytest.mark.parametrize("factor", [2, 3, 5])
def test_streamed_reduce_matches_image_reduce(tmp, small_strips, factor):
    path = tmp / "m_preview.png"
    Image.fromarray(_picture(211, 97)).save(path, format="PNG")
    got, _ = SP.stream_reduce(str(path), factor)
    with Image.open(path) as src:
        want = src.convert("RGB").reduce(factor)
    assert got.size == want.size
    assert np.array_equal(np.asarray(got), np.asarray(want))


def test_no_strip_exceeds_the_budget(tmp, monkeypatch):
    w, h = 900, 700
    path = tmp / "m_preview.png"
    Image.fromarray(_picture(w, h)).save(path, format="PNG")
    monkeypatch.setattr(SP, "STRIP_BYTES", 40_000)
    seen = []
    real = SP._decode_rows

    def spy(w_, colour, extra, prev, raw, rows):
        seen.append(len(raw))
        return real(w_, colour, extra, prev, raw, rows)
    monkeypatch.setattr(SP, "_decode_rows", spy)
    SP.stream_reduce(str(path), 4)
    assert len(seen) > 10
    stride = 1 + w * 3
    per = (40_000 // stride) // 4 * 4
    assert max(seen) <= per * stride <= 40_000


def test_small_picture_is_what_the_old_code_made(tmp):
    """At most twice max_px across, nothing is box-reduced first: the picture
    is exactly the old convert + LANCZOS resize."""
    path = tmp / "m_preview.png"
    Image.fromarray(_picture(300, 190)).save(path, format="PNG")
    got, size = SP.small_preview(str(path), 128, cache=False)
    with Image.open(path) as src:
        want = src.convert("RGB").resize(SP.target_size(300, 190, 128), Image.LANCZOS)
    assert size == (300, 190)
    assert np.array_equal(np.asarray(got), np.asarray(want))


def test_large_picture_size_and_closeness(tmp):
    path = tmp / "m_preview.png"
    Image.fromarray(_picture(1301, 977)).save(path, format="PNG")
    got, size = SP.small_preview(str(path), 100, cache=False)
    assert SP.reduction(1301, 977, 100) == 6
    assert size == (1301, 977) and got.size == SP.target_size(1301, 977, 100) == (100, 75)
    with Image.open(path) as src:
        old = src.convert("RGB").resize(got.size, Image.LANCZOS)
    diff = np.abs(np.asarray(old, int) - np.asarray(got, int))
    assert diff.mean() < 6


def test_cache_is_reused_only_for_the_same_preview(tmp, monkeypatch):
    path = tmp / "m_preview.png"
    Image.fromarray(_picture(400, 300)).save(path, format="PNG")
    first, size = SP.small_preview(str(path), 64)
    cached = Path(SP.cache_path(str(path), 64))
    assert cached.exists()

    def boom(*a, **k):
        raise AssertionError("decoded again although cached")
    monkeypatch.setattr(SP, "stream_reduce", boom)
    again, size2 = SP.small_preview(str(path), 64)
    assert size2 == size and np.array_equal(np.asarray(first), np.asarray(again))
    # A new preview (another map, or a new generate) is never read from the old copy.
    monkeypatch.undo()
    Image.fromarray(_picture(410, 300, seed=9)).save(path, format="PNG")
    os.utime(path, ns=(1, 1))
    fresh, size3 = SP.small_preview(str(path), 64)
    assert size3 == (410, 300)
    want, _ = SP.small_preview(str(path), 64, cache=False)
    assert np.array_equal(np.asarray(fresh), np.asarray(want))
    assert not np.array_equal(np.asarray(fresh)[:, :60], np.asarray(first)[:, :60])
    # Another size has its own copy.
    _, _ = SP.small_preview(str(path), 32)
    assert Path(SP.cache_path(str(path), 32)).exists()


def test_unstreamable_png_still_works(tmp):
    path = tmp / "m_preview.png"
    # A 16-bit PNG (like an interlaced one) is not streamed: Pillow reads it.
    Image.fromarray(_picture(240, 160)[..., 0].astype(np.uint16) * 257).save(path)
    assert SP._header(str(path)) is None
    got, size = SP.small_preview(str(path), 64, cache=False)
    assert size == (240, 160) and got.mode == "RGB" and got.size == (64, 43)


def test_readers_use_the_small_preview():
    """Neither reader decodes the whole preview any more."""
    mmm = (KNOX / "tools" / "make_map_mod.py").read_text(encoding="utf-8")
    body = mmm.split("def write_spawn_pyramid", 1)[1].split("\ndef ", 1)[0]
    assert "small_preview(preview, SPAWN_PICTURE_MAX_PX)" in body
    assert ".convert(" not in body and "Image.open" not in body
    icons = (REPO / "tools" / "spawn_map_icons.py").read_text(encoding="utf-8")
    main = icons.split("def main", 1)[1]
    assert "load_preview(PREVIEW, MAX_PX)" in main and "Image.open(PREVIEW)" not in main


@pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
def test_write_spawn_pyramid_end_to_end(tmp):
    project = tmp / "Town"
    project.mkdir()
    Image.fromarray(_picture(1000, 700)).save(project / "Town_preview.png", format="PNG")
    out = tmp / "map"
    out.mkdir()
    code = ("import sys; sys.path.insert(0, sys.argv[1]);"
            "from tools.make_map_mod import write_spawn_pyramid as w;"
            "sys.exit(0 if w(sys.argv[2], sys.argv[3]) else 1)")
    subprocess.run([str(VENV_PY), "-I", "-c", code, str(KNOX), str(project), str(out)],
                   check=True, cwd=str(tmp))
    with zipfile.ZipFile(out / "spawnSelectImagePyramid.zip") as z:
        info = z.read("pyramid.txt").decode()
        assert "bounds=0 0 1000 700" in info and "imageSize=1000 700" in info
        assert "0/tile0x0.png" in z.namelist()
    assert (project / "Town_preview_small4096.png").exists()


@pytest.mark.skipif(not VENV_PY.exists(), reason="KnoxMap venv not present")
def test_spawn_map_icons_loader_reads_the_same_cache(tmp):
    project = tmp / "Town"
    project.mkdir()
    preview = project / "Town_preview.png"
    Image.fromarray(_picture(500, 400)).save(preview, format="PNG")
    SP.small_preview(str(preview), 4096)
    # Only the loader: importing the whole tool resolves the KnoxMap project.
    src = (REPO / "tools" / "spawn_map_icons.py").read_text(encoding="utf-8")
    start = src.index("def load_preview")
    end = src.index("\ndef ", start + 1)
    scope = {"Path": Path, "MAX_PX": 4096,
             "SMALL_PREVIEW": KNOX / "tools" / "small_preview.py"}
    exec(src[start:end], scope)
    image, size = scope["load_preview"](preview, 4096)
    assert size == (500, 400) and image.size == (500, 400)
