"""Move mall signs 512 and up to their own sheet in the lot headers.

The Batterfield Mall has 550 sign sprites. The game numbers a sprite
file * 512 * 512 + tileset * 512 + tile, so one tileset holds at most 512
tiles, and it refused the whole SpringfieldMallSigns tile definition (552
tiles) at every load: no mall sign showed. tools/make_mall_signs.py now writes
two tilesets; this renames mallsigns_sgf_01_512.. to mallsigns_sgf_02_0.. in
the lot headers' name tables, the same name-table-only edit as
remap_sgf_shelves.py (packs are index-based and are not touched). Backups go
to output/lot_backups/mallsigns/.

    python tools/split_mall_signs.py --check
    python tools/split_mall_signs.py [--lots DIR] [--cells X_Y ...]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_mall_signs as ms  # noqa: E402
import remap_sgf_shelves as base  # noqa: E402

# Generous upper bound: a rerun of build_mall.py may number a few more signs.
base.MAP = {f"{ms.SHEETS[0]}_{n}": ms.sprite_name(n) for n in range(ms.PER_SHEET, 2 * ms.PER_SHEET)}
base.QUICK = b"mallsigns_sgf_01_5"
base.DEFAULT_BACKUP = base.ROOT / "output" / "lot_backups" / "mallsigns"

if __name__ == "__main__":
    sys.exit(base.main())
