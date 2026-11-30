"""The owner's rule (2026-11-24): no trace of the third-party tile mod anywhere in this project.

The generator used it by default whenever it was subscribed on the PC, and it was only ever
switched off or renamed away afterwards. Its support is gone; this keeps it gone."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORD = "eri" + "ka"
# The mod's tile, mod id and display name. A bare first name is not enough to fail: the map
# has two real streets of that name, from OpenStreetMap.
MARKS = (f"_{WORD}_", f"{WORD}s_tiles", f"{WORD}s tiles", f"{WORD}'s tiles", f"{WORD}’s tiles",
         f"{WORD}_ready", f'"{WORD}_', f"'{WORD}_", "3346506593")


def test_no_trace():
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert len(listed) > 300
    found = []
    for name in listed:
        path = ROOT / name
        if not path.is_file() or path == Path(__file__).resolve():
            continue
        if WORD in path.name.lower():
            found.append(name)
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore").lower()
        found += [f"{name}: {m}" for m in MARKS if m in text]
    assert not found, found[:20]
