"""Remove room definitions that have no rectangles and renumber the rest.

A lot header lists rooms; a building is a list of room indexes, and each
pack square with tiles starts with a room index (0xFFFFFFFF for none). A
room with no rectangles covers no square. The game gives every such room in
a cell the same metaID and logs `duplicate RoomDef.metaID`, and each one
still costs a record in the save's map_meta.bin.

This tool drops those rooms from the header and rewrites the indexes in the
header's building lists and in the pack. A cell is only changed when no
building and no square refers to an empty room. Record sizes do not change,
so the pack keeps its length and chunk offsets. Both new files are verified
in memory, both originals are backed up outside the map folder, and each
file is written to a temp file and swapped in with os.replace. If the pack
cannot be replaced the header is put back.

    python tools/drop_empty_rooms.py --check
    python tools/drop_empty_rooms.py --cells 158_160 158_161
    python tools/drop_empty_rooms.py --max-seconds 240
    python tools/drop_empty_rooms.py --max-seconds 240 --start-after 41_77

Exit codes: 0 done, nothing wrong; 1 cells with empty rooms found (--check)
or a cell failed (verify, referenced, locked, unreadable, missing);
2 refused (game running, bad arguments); 3 stopped early by --max-seconds
with no failure (resume with the printed --start-after).
"""
from __future__ import annotations

import argparse
import os
import struct
import sys
import time
from array import array
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fix_room_only_squares as fx  # noqa: E402
import lots_target  # noqa: E402
import polish_house_lots as ph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BACKUP = ROOT / "output" / "lot_backups" / "empty_rooms"
NONE = 0xFFFFFFFF
PROGRESS_EVERY = 250


class CellError(Exception):
    pass


def parse_header(data: bytes, label: str) -> dict:
    """polish_house_lots.read_header on bytes, with its exits turned into CellError."""
    try:
        header = _read_header_bytes(data)
    except (struct.error, ValueError, IndexError) as exc:
        raise CellError(f"header does not parse ({exc})") from exc
    if ph.write_header(header) != data:
        raise CellError("header does not round-trip byte for byte")
    return header


def _read_header_bytes(data: bytes) -> dict:
    if data[:4] != b"LOTH":
        raise ValueError(f"bad magic {data[:4]!r}")
    pos = 4
    version, count = struct.unpack_from("<2I", data, pos)
    pos += 8
    names = []
    for _ in range(count):
        end = data.index(b"\n", pos)
        names.append(data[pos:end].decode("latin-1"))
        pos = end + 1
    field_a, field_b, lo, hi = struct.unpack_from("<2I2i", data, pos)
    pos += 16
    nrooms = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    rooms = []
    for _ in range(nrooms):
        end = data.index(b"\n", pos)
        name = data[pos:end].decode("latin-1")
        pos = end + 1
        z, nrect = struct.unpack_from("<iI", data, pos)
        pos += 8
        rects = [struct.unpack_from("<4I", data, pos + 16 * i) for i in range(nrect)]
        pos += 16 * nrect
        nobj = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        objects = [struct.unpack_from("<3I", data, pos + 12 * i) for i in range(nobj)]
        pos += 12 * nobj
        rooms.append({"name": name, "z": z, "rects": rects, "objects": objects})
    nb = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    buildings = []
    for _ in range(nb):
        k = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        buildings.append(list(struct.unpack_from(f"<{k}I", data, pos)))
        pos += 4 * k
    if len(data) - pos != 1024:
        raise ValueError(f"tail is {len(data) - pos} bytes, expected 1024")
    return {
        "version": version, "names": names, "field_a": field_a, "field_b": field_b,
        "lo": lo, "hi": hi, "rooms": rooms, "buildings": buildings,
        "chunks": bytearray(data[pos:]),
    }


def empty_rooms(header: dict) -> list[int]:
    return [i for i, room in enumerate(header["rooms"]) if not room["rects"]]


def pack_words(data: bytes):
    """(count, mutable u32 words, ranges). Raises CellError on a bad pack."""
    try:
        _version, count, _w, ranges = fx.layout(data)
    except fx.PackError as exc:
        raise CellError(f"pack: {exc}") from exc
    if sys.byteorder != "little" or array("I").itemsize != 4:
        raise CellError("needs a little-endian machine with 32-bit unsigned int")
    words = array("I")
    words.frombytes(data)
    return count, words, ranges


def plan(header_data: bytes, pack_data: bytes, label: str):
    """(new_header, new_pack, dropped) or (None, None, 0) when the cell is clean."""
    header = parse_header(header_data, label)
    gone = empty_rooms(header)
    if not gone:
        return None, None, 0
    rooms = header["rooms"]
    gone_set = set(gone)
    remap = []
    nxt = 0
    for i in range(len(rooms)):
        if i in gone_set:
            remap.append(NONE)
        else:
            remap.append(nxt)
            nxt += 1
    for b, ids in enumerate(header["buildings"]):
        for i in ids:
            if i >= len(rooms):
                raise CellError(f"building {b} lists room {i} of {len(rooms)}")
            if i in gone_set:
                raise CellError(f"building {b} lists empty room {i}")
    _count, words, ranges = pack_words(pack_data)
    nrooms = len(rooms)
    skip = fx.SKIP
    for a, b in ranges:
        p = a
        while p < b:
            n = words[p]
            if n == skip:
                p += 2
                continue
            if p + 1 + n > b:
                raise CellError("pack: record runs past its chunk")
            if n >= 1:
                room = words[p + 1]
                if room != NONE:
                    if room >= nrooms:
                        raise CellError(f"pack: square in room {room} of {nrooms}")
                    new = remap[room]
                    if new == NONE:
                        raise CellError(f"pack: square in empty room {room}")
                    if new != room:
                        words[p + 1] = new
            p += 1 + n
    new_header = dict(header)
    new_header["rooms"] = [room for i, room in enumerate(rooms) if i not in gone_set]
    new_header["buildings"] = [[remap[i] for i in ids] for ids in header["buildings"]]
    return ph.write_header(new_header), words.tobytes(), len(gone)


def verify(old_h: bytes, old_p: bytes, new_h: bytes, new_p: bytes, label: str) -> str | None:
    """None when the new pair says the same thing as the old pair without the
    empty rooms: every building holds the same rooms, every square the same
    room and tiles."""
    try:
        h0 = parse_header(old_h, label)
        h1 = parse_header(new_h, label)
        c0, w0, r0 = pack_words(old_p)
        c1, w1, r1 = pack_words(new_p)
    except CellError as exc:
        return f"re-parse failed: {exc}"
    for key in ("version", "names", "field_a", "field_b", "lo", "hi", "chunks"):
        if h0[key] != h1[key]:
            return f"header field {key} changed"
    if empty_rooms(h1):
        return "empty rooms left"
    rooms0, rooms1 = h0["rooms"], h1["rooms"]
    if rooms1 != [room for room in rooms0 if room["rects"]]:
        return "kept rooms differ or changed order"
    if len(h0["buildings"]) != len(h1["buildings"]):
        return "building count changed"
    for b, (ids0, ids1) in enumerate(zip(h0["buildings"], h1["buildings"])):
        if len(ids0) != len(ids1):
            return f"building {b}: room count changed"
        for i0, i1 in zip(ids0, ids1):
            if i1 >= len(rooms1) or rooms0[i0] is None or rooms0[i0] != rooms1[i1]:
                return f"building {b}: room {i0} -> {i1} is a different room"
    if len(old_p) != len(new_p) or c0 != c1 or r0 != r1:
        return "pack layout changed"
    if old_p[:12 + 8 * c0] != new_p[:12 + 8 * c0]:
        return "pack head changed"
    skip = fx.SKIP
    for a, b in r0:
        p = a
        while p < b:
            n = w0[p]
            if w1[p] != n:
                return f"pack word {p}: count changed"
            if n == skip:
                if w0[p + 1] != w1[p + 1]:
                    return f"pack word {p}: skip length changed"
                p += 2
                continue
            if n >= 1:
                x, y = w0[p + 1], w1[p + 1]
                if x == NONE or y == NONE:
                    if x != y:
                        return f"pack word {p}: room {x} -> {y}"
                elif y >= len(rooms1) or rooms0[x] != rooms1[y]:
                    return f"pack word {p}: room {x} -> {y} is a different room"
                if n > 1 and w0[p + 2:p + 1 + n] != w1[p + 2:p + 1 + n]:
                    return f"pack word {p}: tiles changed"
            p += 1 + n
    return None


def process(cell, args, stats, names: Counter) -> None:
    label = f"{cell[0]}_{cell[1]}"
    hpath = args.lots / f"{label}.lotheader"
    ppath = args.lots / f"world_{label}.lotpack"
    try:
        hstat, pstat = hpath.stat(), ppath.stat()
        hdata, pdata = hpath.read_bytes(), ppath.read_bytes()
    except FileNotFoundError as exc:
        print(f"MISSING  {label}: {exc.filename}")
        stats["missing"] += 1
        return
    except OSError as exc:
        print(f"ERROR    {label}: cannot read ({exc})")
        stats["error"] += 1
        return
    if args.check:
        try:
            header = parse_header(hdata, label)
        except CellError as exc:
            print(f"ERROR    {label}: {exc}")
            stats["error"] += 1
            return
        gone = empty_rooms(header)
        if gone:
            stats["offending"] += 1
            stats["rooms"] += len(gone)
            for i in gone:
                names[header["rooms"][i]["name"]] += 1
            if args.verbose:
                print(f"EMPTY    {label}: {len(gone)} of {len(header['rooms'])} rooms")
        else:
            stats["clean"] += 1
        return
    try:
        new_h, new_p, dropped = plan(hdata, pdata, label)
    except CellError as exc:
        print(f"ERROR    {label}: {exc}; not written")
        stats["error"] += 1
        return
    if new_h is None:
        stats["clean"] += 1
        return
    problem = verify(hdata, pdata, new_h, new_p, label)
    if problem:
        print(f"VERIFY   {label}: {problem}; not written")
        stats["verify"] += 1
        return
    try:
        hback, _ = fx.backup(hpath, args.backup_dir)
        fx.backup(ppath, args.backup_dir)
    except OSError as exc:
        print(f"ERROR    {label}: backup failed ({exc}); not written")
        stats["error"] += 1
        return
    result = fx.replace_file(hpath, new_h, hstat)
    if result != "ok":
        print(f"{'LOCKED ' if result == 'locked' else 'CHANGED'}  {label}: header not replaced; skipped")
        stats["locked" if result == "locked" else "error"] += 1
        return
    if new_p != pdata:
        result = fx.replace_file(ppath, new_p, pstat)
        if result != "ok":
            # Put the old header back so header and pack still agree.
            undo = fx.replace_file(hpath, hdata, hpath.stat())
            state = "header restored" if undo == "ok" else f"HEADER NOT RESTORED, copy it from {hback}"
            print(f"{'LOCKED ' if result == 'locked' else 'CHANGED'}  {label}: pack not replaced; {state}")
            stats["locked" if result == "locked" else "error"] += 1
            return
    if hpath.read_bytes() != new_h or ppath.read_bytes() != new_p:
        print(f"ERROR    {label}: read-back differs after replace; backups in {args.backup_dir}")
        stats["error"] += 1
        return
    stats["repaired"] += 1
    stats["rooms"] += dropped
    if args.verbose:
        print(f"FIXED    {label}: {dropped} empty rooms dropped")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lots", type=Path, default=None, help="map folder with X_Y.lotheader and world_X_Y.lotpack "
                    "(default: SPRINGFIELD_LOTS)")
    ap.add_argument("--check", action="store_true", help="read only; count cells with empty rooms")
    ap.add_argument("--cells", nargs="+", metavar="X_Y", help="only these cells")
    ap.add_argument("--list", metavar="FILE", help="file of cell names, one per line")
    ap.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    ap.add_argument("--max-seconds", type=float, default=None,
                    help="stop cleanly after this long (at least one cell per call)")
    ap.add_argument("--start-after", metavar="X_Y", help="resume after this cell (sorted order)")
    ap.add_argument("--verbose", action="store_true", help="one line per changed or offending cell")
    ap.add_argument("--force", action="store_true", help="skip the game-running refusal")
    args = ap.parse_args(argv)
    # SPRINGFIELD_LOTS unless --lots is given; either way guarded (tools/lots_target.py:
    # required on the metro map, game folders and the main checkout refused).
    args.lots = lots_target.guard(args.lots) if args.lots else lots_target.lots_dir()

    if not args.lots.is_dir():
        print(f"no such folder: {args.lots}")
        return 2
    if not args.check:
        if fx.inside(args.backup_dir, args.lots):
            print(f"backup dir {args.backup_dir} is inside the map folder; refusing")
            return 2
        if os.name == "nt" and not args.force and fx.pz_running():
            print("ProjectZomboid64 is running; refusing to modify lots (use --force to override)")
            return 2
    cells = fx.cell_list(args)
    mode = "check" if args.check else "repair"
    print(f"{mode}: {len(cells)} cells in {args.lots}")
    stats = dict(clean=0, offending=0, repaired=0, rooms=0, verify=0, locked=0, error=0, missing=0)
    names: Counter = Counter()
    t0 = time.monotonic()
    done = 0
    last = None
    stopped = False
    for cell in cells:
        if args.max_seconds is not None and done and time.monotonic() - t0 >= args.max_seconds:
            stopped = True
            break
        process(cell, args, stats, names)
        done += 1
        last = cell
        if done % PROGRESS_EVERY == 0:
            print(f"progress: {done}/{len(cells)} cells, {time.monotonic() - t0:.1f}s", flush=True)
    elapsed = time.monotonic() - t0
    if args.check:
        top = ", ".join(f"{name} {n}" for name, n in names.most_common(8)) or "none"
        print(f"summary: {done} cells scanned in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['offending']} with empty rooms ({stats['rooms']} rooms: {top}), "
              f"{stats['error']} unreadable, {stats['missing']} missing")
    else:
        print(f"summary: {done} cells in {elapsed:.2f}s, {stats['clean']} clean, "
              f"{stats['repaired']} repaired ({stats['rooms']} empty rooms dropped), "
              f"{stats['verify']} verify failures, {stats['locked']} locked, "
              f"{stats['error']} errors, {stats['missing']} missing")
    if stopped:
        print(f"STOPPED: time limit after {done} of {len(cells)} cells; "
              f"resume with --start-after {last[0]}_{last[1]}")
    failed = stats["offending"] + stats["verify"] + stats["locked"] + stats["error"] + stats["missing"]
    if failed:
        return 1
    return 3 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
