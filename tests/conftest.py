"""pytest glue for the script-style tests (test_lot_tools, test_building_gaps,
test_drop_empty_rooms, test_room_fixes): their test functions take a fresh folder
as `tmp`, which their own main() gives them. Under pytest `tmp` is tmp_path, and a
test_samples* case is skipped when the module's sample lots are not there (main()
leaves it out the same way)."""
from __future__ import annotations

import pytest


@pytest.fixture
def tmp(request, tmp_path):
    mod = request.module
    if request.node.name.startswith("test_samples") and hasattr(mod, "SAMPLES"):
        cells = getattr(mod, "SAMPLE_CELLS", ())
        if mod.SAMPLES is None:
            pytest.skip("no sample lots folder for this machine (set SGF_SAMPLES to a folder of sample cells)")
        if not all((mod.SAMPLES / f"{c}.lotheader").exists() and (mod.SAMPLES / f"world_{c}.lotpack").exists()
                   for c in cells):
            pytest.skip(f"samples not found in {mod.SAMPLES}")
    return tmp_path
