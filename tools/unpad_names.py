"""Tile names in lot headers in the game's own spelling: carpentry_02_056 -> carpentry_02_56.

The game names a sprite <sheet>_<index> with no leading zeros (IsoWorld.LoadTileDefinitions)
and looks a lot's tile names up exactly (IsoCell.PlaceLot: IsoSpriteManager.namedMap.get; a
miss logs "Missing tile definition" and the tile is left out). The underground tools write
zero-padded names, and tell their own squares from KnoxMap's by them, so in the game every
cave floor, rock wall, tunnel stair and bunker door they laid was missing (installed map
2026-11-22: 26 names in 337 cells, 1.38 million squares).

This rewrites the name table of each header that holds such a name. Packs store indices only
and are not touched. Run it on the copy the game reads, not on the build's lots: the
underground tools still read the padded names there. tools/install_metro.ps1 runs it on the
new map before swapping it in.

    py -3 -I tools/unpad_names.py DIR             count, exit 1 if any (changes nothing)
    py -3 -I tools/unpad_names.py DIR --write --backup DIR2
"""
from __future__ import annotations

import argparse
import os
import shutil
import stat
import struct
import sys
from collections import Counter
from pathlib import Path


def plain(name: str) -> str:
    head, _, tail = name.rpartition("_")
    if head and tail.isdigit() and len(tail) > 1 and tail[0] == "0":
        return f"{head}_{int(tail)}"
    return name


def unpad(data: bytes) -> tuple[bytes, list[str]]:
    """(the header with its names unpadded, the names that changed)."""
    if data[:4] != b"LOTH":
        raise ValueError("not a lot header")
    count = struct.unpack_from("<I", data, 8)[0]
    pos, names = 12, []
    for _ in range(count):
        end = data.index(b"\n", pos)
        names.append(data[pos:end].decode("latin-1"))
        pos = end + 1
    changed = [n for n in names if plain(n) != n]
    if not changed:
        return data, []
    table = b"".join(plain(n).encode("latin-1") + b"\n" for n in names)
    return data[:12] + table + data[pos:], changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("lots", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--backup", type=Path, help="with --write: the changed headers as they were go here")
    a = ap.parse_args(argv)
    if a.write and not a.backup:
        print("REFUSED: --write needs --backup DIR")
        return 2
    names, cells = Counter(), 0
    for f in sorted(a.lots.glob("*.lotheader")):
        new, changed = unpad(f.read_bytes())
        if not changed:
            continue
        cells += 1
        names.update(changed)
        if a.write:
            a.backup.mkdir(parents=True, exist_ok=True)
            if not (a.backup / f.name).exists():      # a second run keeps the first backup
                shutil.copy2(f, a.backup / f.name)
            mode = f.stat().st_mode
            os.chmod(f, mode | stat.S_IWRITE)         # the build seals its lots read-only
            tmp = f.with_suffix(".lotheader.tmp")
            tmp.write_bytes(new)
            os.replace(tmp, f)
            os.chmod(f, mode)
    print(f"{cells} headers {'rewritten' if a.write else 'hold padded names'}: {dict(names.most_common())}")
    return 0 if a.write or not cells else 1


if __name__ == "__main__":
    sys.exit(main())
