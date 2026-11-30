"""Swap Springfield's hand-drawn props for vanilla tiles in the lot headers.

Same name-table-only remap as remap_sgf_shelves.py (which it reuses), with a
wider table: house wall art, crates, plants, coolers and shelves all become
the vanilla pieces KnoxMap's own catalogue uses for those roles. Packs are
index-based and are not touched. Shop ad boards (props_sgf_01_12..21) and the
landmark signs (signs_sgf_01_*) carry Springfield lettering and are left alone.

    python tools/remap_sgf_props.py --check
    python tools/remap_sgf_props.py [--lots DIR] [--max-seconds N] [--start-after CELL]

Sheet order (knoxbuild/springfield_props.py): wall roles 0..21 are W then N
per role; floor props are W N E S. This map stores vanilla names unpadded.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import remap_sgf_shelves as base  # noqa: E402

MAP = dict(base.MAP)  # shelf 26..29 -> furniture_shelving_01_41/40/42/43
# Wall art 0..11 (six pictures, W then N) -> the vanilla painting.
for index in range(12):
    MAP[f"props_sgf_01_{index}"] = "walls_decoration_01_34" if index % 2 == 0 else "walls_decoration_01_35"
# Crate 22..25, plant 30..33, cooler 34..37: W N E S.
for first, targets in (
    (22, ("furniture_storage_02_16", "furniture_storage_02_17", "furniture_storage_02_18", "furniture_storage_02_19")),
    (30, ("d_plants_1_16", "d_plants_1_17", "d_plants_1_18", "d_plants_1_19")),
    (34, ("location_business_office_generic_01_48", "location_business_office_generic_01_49",
          "location_business_office_generic_01_56", "location_business_office_generic_01_57")),
):
    for offset, target in enumerate(targets):
        MAP[f"props_sgf_01_{first + offset}"] = target

base.MAP = MAP
base.QUICK = b"props_sgf_01_"

if __name__ == "__main__":
    sys.exit(base.main())
