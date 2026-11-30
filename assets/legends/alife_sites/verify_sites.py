"""Read-only check that A-Life arrival sites sit on road tiles of the map's lots.

The lots are SPRINGFIELD_LOTS (tools/lots_target.py: required on the metro map, game
folders and the main checkout refused; with it unset nothing is read or written).
Each needed lot is copied to %TEMP% and exported with knoxlots; the map is never
written. A site passes when every 4th tile along its line is a street tile
(blends_street / floors_exterior_street) with no wall, fence or tree on it, and it
lies inside the map's region (lots_target.region_world).

    py -3 -I assets/legends/alife_sites/verify_sites.py [IN] [OUT] [--lua]

IN defaults to output/metro/alife_sites/sites_raw.json (gen_sites.py), OUT to
sites_checked.json beside it. --lua writes the passing sites (each kept site at
least 40 tiles from the last kept one of its town) as M.SITES into the shipped
patch and its work copy here.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "tools"))

RAW = REPO / "output" / "metro" / "alife_sites" / "sites_raw.json"
SHIPPED = REPO / "assets" / "legends" / "map_bundle" / "42" / "media" / "lua" / "server" / "SpringfieldCompat" / "ALifeSpringfield.lua"
WORK_COPY = HERE / "ALifeSpringfield.lua"
TMP = Path(os.environ.get("TEMP", ".")) / "sgf_alife_sites"


def target() -> Path:
    """The map folder whose lots are read: SPRINGFIELD_LOTS, through tools/lots_target.py."""
    import lots_target
    return lots_target.lots_dir()


class Lots:
    def __init__(self):
        import add_underground as u
        self.u = u
        self.folder = target()
        self.cache = {}

    def cell(self, cx, cy):
        if (cx, cy) in self.cache:
            return self.cache[(cx, cy)]
        u = self.u
        orig = TMP / f"o_{cx}_{cy}"
        src = TMP / f"s_{cx}_{cy}"
        orig.mkdir(parents=True)
        ok = True
        for name in (f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack"):
            p = self.folder / name
            if not p.exists():
                ok = False
                break
            shutil.copy2(p, orig / name)
        c = None
        if ok:
            subprocess.run([str(u.KNOXLOTS), "export", str(orig), str(src), "--keep-zombie"],
                           check=True, capture_output=True, text=True)
            c = u.parse_kcell((src / f"cell_{cx}_{cy}.kcell").read_bytes())
        self.cache[(cx, cy)] = c
        return c

    def names(self, x, y):
        x, y = int(math.floor(x)), int(math.floor(y))
        c = self.cell(x // 256, y // 256)
        if c is None:
            return None
        sq = c.squares.get((0, x % 256, y % 256))
        return [] if sq is None else [c.names[i] for i in sq[1]]


def road(ns):
    return ns is not None and any(n.startswith(("blends_street", "floors_exterior_street")) for n in ns)


def blocked(ns):
    return ns is not None and any(n.startswith(("walls_", "fencing_", "e_", "vegetation_trees",
                                                "location_", "furniture_")) for n in ns)


def check(sites):
    import lots_target
    x0, y0, x1, y1 = lots_target.region_world()
    if TMP.exists():
        shutil.rmtree(TMP)
    lots = Lots()
    out = []
    try:
        for s in sites:
            h = math.radians(s["heading"])
            ux, uy = math.cos(h), math.sin(h)
            bad, good, total = [], 0, 0
            inside = x0 <= s["x"] < x1 and y0 <= s["y"] < y1
            for t in range(0, int(s["len"]) + 1, 4):
                x, y = s["x"] + ux * t, s["y"] + uy * t
                ns = lots.names(x, y) if inside else None
                total += 1
                if road(ns) and not blocked(ns):
                    good += 1
                else:
                    bad.append((t, (ns or [])[:3]))
            start = lots.names(s["x"], s["y"]) if inside else None
            s2 = dict(s)
            s2.update(startTiles=start[:4] if start else start, good=good, total=total, bad=bad[:4],
                      inRegion=inside)
            out.append(s2)
            print(f"{s['town']:12} {s['x']:6} {s['y']:6} h={s['heading']:3} len={s['len']:3} "
                  f"road {good}/{total} start={(start or [])[:2]}")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    return out


def lua_table(sites) -> str:
    """M.SITES body: passing sites by town, Springfield first, at least 40 tiles apart."""
    by_town = {}
    for s in sites:
        by_town.setdefault(s["town"], []).append(s)
    order = sorted(by_town, key=lambda t: (t not in ("Springfield", "Downtown"), t))
    lines = ["M.SITES = {"]
    for town in order:
        kept = []
        for s in sorted(by_town[town], key=lambda r: (r["y"], r["x"])):
            if all(math.hypot(s["x"] - k["x"], s["y"] - k["y"]) > 40 for k in kept):
                kept.append(s)
        lines.append(f"    -- {town}")
        for s in kept:
            note = str(s.get("street") or s.get("note") or "").replace('"', "'")
            lines.append(f'    {{ town = "{town}", x = {s["x"]}, y = {s["y"]}, heading = {s["heading"]}, '
                         f'len = {s["len"]}, note = "{note}" }},')
    lines.append("}")
    return "\n".join(lines)


SITES_BLOCK = re.compile(r"^M\.SITES = \{\n.*?^\}\n", re.S | re.M)


def write_lua(sites, paths=(SHIPPED, WORK_COPY)) -> None:
    body = lua_table(sites) + "\n"
    for path in paths:
        with open(path, encoding="utf-8", newline="") as fh:
            raw = fh.read()
        crlf = "\r\n" in raw
        text = raw.replace("\r\n", "\n")
        if len(SITES_BLOCK.findall(text)) != 1:
            raise SystemExit(f"{path}: no single M.SITES block")
        text = SITES_BLOCK.sub(lambda _m: body, text)
        if crlf:
            text = text.replace("\n", "\r\n")
        path.write_text(text, encoding="utf-8", newline="")
        print(f"wrote M.SITES ({body.count('town =')} sites) into {path}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw", nargs="?", type=Path, default=RAW)
    ap.add_argument("out", nargs="?", type=Path, default=None)
    ap.add_argument("--lua", action="store_true", help="write the passing sites as M.SITES")
    args = ap.parse_args(argv)
    target()    # SPRINGFIELD_LOTS: refuse before anything is read or written
    out_path = args.out or args.raw.with_name("sites_checked.json")
    checked = check(json.loads(args.raw.read_text(encoding="utf-8")))
    out_path.write_text(json.dumps(checked, indent=1), encoding="utf-8")
    passing = [s for s in checked if s["inRegion"] and s["total"] and s["good"] == s["total"]]
    print(f"{len(passing)} of {len(checked)} sites pass -> {out_path}")
    if args.lua:
        write_lua(passing)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
