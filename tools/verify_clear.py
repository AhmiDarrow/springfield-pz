"""Check a clear_orphans.py dry run (output/restamp/lots) against the live map, cell by cell.

    py -3 -I tools/verify_clear.py [--pictures N]

Independent of clear_orphans.py's own rules. Fails (exit 1) when, in any changed cell:
  - a room or building record differs
  - a square in a room (the cell's own or a neighbour's rectangles, or the pack) changed
  - a square within one tile of a room on the same level changed
  - anything below ground changed
  - a kept kind of tile was removed: plants and trees, fences (climbable), streets,
    curbs, sidewalks and other outdoor ground, outdoor lamps, Springfield's own sheets
  - anything other than lawn was added
Reports what was removed, by kind, and writes before/after pictures to output/fix/.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_map as am  # noqa: E402
import polish_house_lots as p  # noqa: E402
import restamp_lots as rl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "fix"
PLAN = OUT / "clear_plan.json"
NONE = 0xFFFFFFFF
MUST_KEEP = ("vegetation_", "jumbo_tree", "e_", "fencing_", "street_", "blends_street", "floors_exterior",
             "lighting_outdoor", "blends_natural", "signs_sgf", "props_sgf", "mallsigns_sgf", "square_sgf",
             "furniture_seating_outdoor", "industry_", "location_sewer")


def kind(t: str) -> str:
    if t.startswith(("roofs_", "walls_exterior_roofs")):
        return "roof"
    if t.startswith(("fixtures_doors",)):
        return "door"
    if t.startswith("fixtures_windows"):
        return "window"
    if t.startswith("walls_"):
        return "wall"
    if am.is_floor(t):
        return "floor"
    return "furniture and other"


def room_squares(folder, cx, cy, h, sq):
    out = {k for k, v in sq.items() if v and v[0] != NONE}
    out |= {k for k in am.room_squares(folder, cx, cy, h)}
    return out


def tiles(h, v):
    return [h["names"][i] for i in v[1:] if i < len(h["names"])] if v else []


def check_cell(args):
    """Compare one dry-run cell with the map it was made from. Returns counters."""
    cx, cy, letters, ring = args
    am.kind_of("walls_exterior_house_01_0")
    failures, info, removed, added, examples = Counter(), Counter(), Counter(), Counter(), {}
    changed = 0
    live, copy = am.load(p.LIVE, cx, cy), am.load(rl.COPY, cx, cy)
    if copy is None:
        failures["cell missing from the dry run"] += 1
        return failures, info, removed, added, examples, changed
    (lh, lsq), (ch, csq) = live, copy
    if lh["rooms"] != ch["rooms"] or lh["buildings"] != ch["buildings"]:
        failures["room or building records differ"] += 1
        examples.setdefault("room or building records differ", (cx, cy))
    roomed = room_squares(p.LIVE, cx, cy, lh, lsq)
    for key in set(lsq) | set(csq):
        a, b = tiles(lh, lsq.get(key)), tiles(ch, csq.get(key))
        if a == b and (lsq.get(key) or [None])[0] == (csq.get(key) or [None])[0]:
            continue
        changed += 1
        x, y, z = key
        here = (cx * 256 + x, cy * 256 + y, z)
        if z < 0:
            failures["below ground changed"] += 1
            examples.setdefault("below ground changed", here)
        if key in roomed:
            failures["square in a room changed"] += 1
            examples.setdefault("square in a room changed", here)
        elif any((x + dx, y + dy, z) in roomed for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
            failures["square beside a room changed"] += 1
            examples.setdefault("square beside a room changed", here)
        elif z > 0 and any((x + dx, y + dy, zz) in roomed for zz in range(z)
                           for dx in range(-3, 4) for dy in range(-3, 4)):
            failures["upper square over or near a room below changed"] += 1
            examples.setdefault("upper square over or near a room below changed", here)
        gone = Counter(a) - Counter(b)
        new = Counter(b) - Counter(a)
        street_left = any(s.startswith("blends_street") for s in b)
        for t, n in gone.items():
            removed[kind(t)] += n
            if t.startswith("fixtures_stairs") and z == 0 and any(lsq.get((x, y, zz)) for zz in range(-1, -8, -1)):
                failures["stairs down removed"] += n
                examples.setdefault("stairs down removed", here)
            curb_by_letters = t.startswith("street_curbs") and ((here[0], here[1]) in letters or (here[0], here[1]) in ring)
            if t.startswith(MUST_KEEP) and not t.startswith(("blends_natural", "blends_street")) and not curb_by_letters:
                label = f"kept kind removed: {t.rsplit('_', 1)[0]}"
                if z == 0:
                    failures[label] += n
                    examples.setdefault(label, here)
                else:
                    # Upper levels of a cleared roomless structure go whole (its flat
                    # roof, railings, wall lamps); the rule above fails any near a room.
                    info[label + " (upper level, with its structure)"] += n
            off_letters = (here[0], here[1]) not in letters
            if t.startswith("blends_street") and z == 0 and off_letters and not street_left:
                failures["street removed outside the lettering"] += n
                examples.setdefault("street removed outside the lettering", here)
            if am._PROPS.get(t, set()) & am.HOP:
                if z == 0:
                    failures["fence removed"] += n
                else:
                    info["railing removed (upper level, with its structure)"] += n
        for t, n in new.items():
            added[t.rsplit("_", 1)[0]] += n
            if not t.startswith("blends_natural_01"):
                failures[f"added something other than lawn: {t}"] += n
    return failures, info, removed, added, examples, changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pictures", type=int, default=12)
    ap.add_argument("--processes", type=int, default=6)
    args = ap.parse_args(argv)
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    cells = sorted({(x // 256, y // 256) for x, y in plan["ground"]} | {(x // 256, y // 256) for x, y, _ in plan["up"]}
                   | {(x // 256, y // 256) for x, y in plan["lettering"]})
    letters, rings = {}, {}
    for x, y in plan["lettering"]:
        letters.setdefault((x // 256, y // 256), set()).add((x, y))
    for x, y in plan.get("lettering_ring", []):
        rings.setdefault((x // 256, y // 256), set()).add((x, y))
    failures, info, removed, added, examples = Counter(), Counter(), Counter(), Counter(), {}
    changed_squares = 0
    from multiprocessing import Pool
    with Pool(args.processes) as pool:
        work = [(cx, cy, letters.get((cx, cy), set()), rings.get((cx, cy), set())) for cx, cy in cells]
        for f, i, r, a, e, c in pool.imap_unordered(check_cell, work, chunksize=4):
            failures.update(f)
            info.update(i)
            removed.update(r)
            added.update(a)
            for k, v in e.items():
                examples.setdefault(k, v)
            changed_squares += c
    report = {"cells": len(cells), "changed_squares": changed_squares, "removed_by_kind": dict(removed),
              "added": dict(added), "failures": dict(failures), "info": dict(info), "first_example": examples}
    (OUT / "verify_clear.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))
    pictures(plan, args.pictures)
    return 1 if failures else 0


def pictures(plan, n):
    """Before / after pairs of random cleared places, at ground and first floor."""
    random.seed(9)
    spots = random.sample(plan["ground"], min(n, len(plan["ground"])))
    S, PX = 40, 5
    sheet = Image.new("RGB", (len(spots) * (2 * S * PX + 14), S * PX + 16), (30, 30, 30))
    d0 = ImageDraw.Draw(sheet)
    for k, (X, Y) in enumerate(spots):
        for j, folder in enumerate((p.LIVE, rl.COPY)):
            img = Image.new("RGB", (S * PX, S * PX), (12, 12, 14))
            dr = ImageDraw.Draw(img)
            x0, y0 = X - S // 2, Y - S // 2
            cache = {}
            for x in range(x0, x0 + S):
                for y in range(y0, y0 + S):
                    ck = (x // 256, y // 256)
                    if ck not in cache:
                        cache[ck] = am.load(folder if (folder / f"{ck[0]}_{ck[1]}.lotheader").exists() else p.LIVE, *ck)
                    c = cache[ck]
                    if not c:
                        continue
                    h, sq = c
                    v = sq.get((x % 256, y % 256, 0))
                    ts = tiles(h, v)
                    col = None
                    if v and v[0] != NONE:
                        col = (215, 195, 160)
                    if any(t.startswith(("walls_", "fixtures_doors", "fixtures_windows")) for t in ts):
                        col = (15, 15, 15)
                    elif col is None and ts:
                        col = (105, 160, 85) if ts[0].startswith("blends_natural") else (
                            (115, 115, 120) if ts[0].startswith("blends_street") else
                            (190, 185, 170) if am.is_floor(ts[0]) else (160, 160, 150))
                        if any(t.startswith(("furniture_", "appliances_", "fixtures_")) for t in ts):
                            col = (235, 140, 40)
                    up = tiles(h, sq.get((x % 256, y % 256, 1)))
                    if up and col and not (v and v[0] != NONE):
                        col = tuple(int(c * 0.75) for c in col)
                    if col:
                        dr.rectangle([(x - x0) * PX, (y - y0) * PX, (x - x0 + 1) * PX - 1, (y - y0 + 1) * PX - 1], fill=col)
            sheet.paste(img, (k * (2 * S * PX + 14) + j * (S * PX + 4), 0))
        d0.text((k * (2 * S * PX + 14) + 2, S * PX + 2), f"before | after  {X},{Y}", fill=(230, 230, 230))
    sheet.save(OUT / "clear_before_after.png")


if __name__ == "__main__":
    sys.exit(main())
