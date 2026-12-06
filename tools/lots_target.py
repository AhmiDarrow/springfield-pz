"""Where the Springfield lot tools read and write, and where the towns are.

Every post tool takes its folders from here, so one guard covers them all.

Folders
    SPRINGFIELD_LOTS       the map folder (X_Y.lotheader, world_X_Y.lotpack, objects.lua,
                           spawnpoints.lua ...) every lot tool reads and writes.
                           Metro map: REQUIRED (SystemExit when unset). The rebuild's is
                           output/metro/Springfield, Missouri/media/maps/Springfield, Missouri
                           in the worktree. Old map only: default the installed Workshop map.
    SPRINGFIELD_MOD        the mod folder side files go to (Lua, texture packs, models).
                           Metro map: required by tools whose job is the mod folder;
                           optional side copies are skipped when it is unset.
                           Old map only: default the Workshop mod.
    SPRINGFIELD_REBUILD=1  strict mode on the old map too.

    Strict mode (the metro map, i.e. tools/metro_region.json present, or
    SPRINGFIELD_REBUILD=1): a lots or mod folder inside the game folders
    (~/Zomboid, Steam's workshop or ProjectZomboid folders) or inside
    the main checkout is refused with SystemExit, whether it came from the
    environment or a --lots/--mod-root argument. SPRINGFIELD_MAIN names that
    checkout when these tools run from a copy that is not a git worktree of it.

Towns and frame
    tools/metro_region.json (written by make_metro_region.py, read through
    tools/metro_warp.py) places the towns of the one-region map. When it is
    absent the old stitched map's bounds/satellites.json (place_cell +
    origin_shift_cells) is used, so the tools still work on master's map.
    SPRINGFIELD_METRO_JSON points at another region file (tests).

All positions here are live world tiles unless a name says cells.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
KNOX = REPO / "tools" / "knoxmap" / "KnoxMap"
SATELLITES = REPO / "bounds" / "satellites.json"
METRO_JSON = TOOLS / "metro_region.json"
CELL = 256

# The city frame: city canvas tile (0, 0) is live world tile (40960, 39936),
# lot cell (160, 156), in the old map and the metro map alike.
CITY_OFFSET = (40960, 39936)
CITY_SHIFT_CELLS = (160, 156)
CITY_TILES = 21000
CITY_CELLS = (160, 156, 242, 238)          # inclusive: tiles 40960..61959, 39936..60935
# SpringfieldMO_info.json, the city's KnoxMap projection (identical in both maps).
CITY_INFO = {
    "bbox": {"south": 37.0887889, "west": -93.4132228, "north": 37.2769839, "east": -93.1784958},
    "rotation": 1.3131578246131976, "meters_per_tile": 1.0, "width_tiles": 21000, "height_tiles": 21000,
}
# SgfCaverns_info.json of the old stitched map, and where its cell 0,0 was
# placed (place_cell (15, -6) + origin shift (160, 156)). Only used to carry
# hand-placed cave coordinates from the old frame into the metro frame.
OLD_CAVERNS_INFO = {
    "bbox": {"south": 37.2827305066475, "west": -93.36633873502477,
             "north": 37.2937694933525, "east": -93.35066126497523},
    "rotation": 2.366721987159043, "meters_per_tile": 1.0, "width_tiles": 1500, "height_tiles": 1500,
}
OLD_CAVERNS_ORIGIN = (175 * CELL, 150 * CELL)
OLD_CAVERNS_BOX = (175 * CELL, 150 * CELL, 181 * CELL, 156 * CELL)

LEGACY_MOD = Path.home() / "Zomboid" / "Workshop" / "SpringfieldMO" / "Contents" / "mods" / "SpringfieldMO"
LEGACY_LOTS = LEGACY_MOD / "common" / "media" / "maps" / "Springfield, Missouri"
STEAM = Path(r"C:\Program Files (x86)\Steam\steamapps")
GAME_ROOTS = (
    Path.home() / "Zomboid",
    STEAM / "workshop",
    STEAM / "common" / "ProjectZomboid",
)


def main_checkout() -> Path:
    """The checkout these tools must not overwrite when run from somewhere else.

    SPRINGFIELD_MAIN if set. A linked git worktree uses that worktree's main
    checkout. Otherwise this repository.
    """
    env = os.environ.get("SPRINGFIELD_MAIN", "").strip()
    if env:
        return Path(env)
    git = REPO / ".git"
    if git.is_file():
        try:
            line = git.read_text(encoding="utf-8", errors="replace").splitlines()[0]
        except OSError:
            line = ""
        if line.startswith("gitdir:"):
            gitdir = Path(line.split(":", 1)[1].strip())
            if not gitdir.is_absolute():
                gitdir = (REPO / gitdir).resolve()
            # <main>/.git/worktrees/<name>
            if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                return gitdir.parent.parent.parent
    return REPO


# Read only for the metro rebuild when this process is not that checkout.
MAIN_CHECKOUT = main_checkout()
# Where the rebuild's map folder is (SPRINGFIELD_LOTS); only named in messages.
METRO_LOTS_HINT = REPO / "output" / "metro" / "Springfield, Missouri" / "media" / "maps" / "Springfield, Missouri"


# ---------------------------------------------------------------- folders

def rebuilding() -> bool:
    return os.environ.get("SPRINGFIELD_REBUILD", "").strip() == "1"


def strict() -> bool:
    """The metro map (metro_region.json present) or SPRINGFIELD_REBUILD=1: every
    target must be named explicitly and may not be a game folder or the main checkout."""
    return rebuilding() or is_metro()


def _local_hosts() -> set[str]:
    hosts = {"localhost", "::1", "[::1]", "0--1.ipv6-literal.net", "."}
    for name in (os.environ.get("COMPUTERNAME", ""), _hostname()):
        if name:
            hosts.add(name.lower())
    return hosts


def _hostname() -> str:
    try:
        import socket
        return socket.gethostname()
    except OSError:
        return ""


def _plain(path) -> str:
    """A Windows path spelled without the long-path or device prefix (\\\\?\\, \\\\.\\),
    and with a local admin share (\\\\localhost\\C$\\..., \\\\127.0.0.1\\C$, \\\\<this
    machine>\\C$) turned back into its drive (C:\\...), so the prefix compare sees
    the folder it really is."""
    s = os.fspath(path)
    if os.name != "nt":
        return s
    s = s.replace("/", "\\")
    low = s.lower()
    if low.startswith(("\\\\?\\unc\\", "\\\\.\\unc\\")):
        s = "\\\\" + s[8:]
    elif low.startswith(("\\\\?\\", "\\\\.\\")) and len(s) > 5 and s[5] == ":" and s[4].isalpha():
        s = s[4:]          # \\?\C:\... -> C:\...; a \\?\Volume{...}\ path is left to samefile
    if s.startswith("\\\\"):
        host, _, rest = s[2:].partition("\\")
        share, _, tail = rest.partition("\\")
        h = host.lower()
        if (len(share) == 2 and share[1] == "$" and share[0].isalpha()
                and (h in _local_hosts() or h.startswith("127."))):
            s = f"{share[0].upper()}:\\{tail}"
    return s


def _norm(path) -> str:
    s = _plain(path)
    try:
        p = Path(s).resolve(strict=False)
    except OSError:
        p = Path(os.path.abspath(s))
    return os.path.normcase(_plain(str(p))).rstrip("\\/")


def _existing_ancestor(path) -> Path | None:
    p = Path(_plain(path))
    if not p.is_absolute():
        p = Path(os.path.abspath(p))
    for q in (p, *p.parents):
        try:
            if q.exists():
                return q
        except OSError:
            continue
    return None


def _inside(path, root) -> bool:
    """path is root or inside it: by normalised spelling, then (for any other
    spelling: a junction, a subst drive, a volume GUID path, a share of this
    machine) by walking up from the nearest existing folder with os.path.samefile."""
    s, r = _norm(path), _norm(root)
    if s == r or s.startswith(r + os.sep):
        return True
    try:
        if not Path(root).exists():
            return False
    except OSError:
        return False
    a = _existing_ancestor(path)
    if a is None:
        return False
    for q in (a, *a.parents):
        try:
            if os.path.samefile(q, root):
                return True
        except OSError:
            continue
    return False


def in_game_folder(path) -> bool:
    """True for a path inside the game's user folder or a Steam game/workshop folder."""
    for root in GAME_ROOTS:
        if _inside(path, root):
            return True
    s = _norm(path)
    # split on both separators: a Windows path checked on Linux (tests, a Linux box) is one
    # "part" to PosixPath
    parts = [q.lower() for q in re.split(r"[\\/]+", s) if q]
    # Any Steam library: ...\steamapps\workshop\... or ...\steamapps\common\ProjectZomboid\...
    for i, q in enumerate(parts[:-1]):
        if q == "steamapps" and (parts[i + 1] == "workshop"
                                 or parts[i + 1:i + 3] == ["common", "projectzomboid"]):
            return True
    # ~/Zomboid, whatever the account: .../Users/<name>/Zomboid or .../home/<name>/Zomboid
    for i, q in enumerate(parts):
        if q == "zomboid" and i >= 2 and parts[i - 2] in ("users", "home"):
            return True
    return False


def running_from_main() -> bool:
    """These tools are the main checkout's own (not a worktree's)."""
    return _inside(REPO, MAIN_CHECKOUT)


def _old_map_projects() -> list[Path]:
    """The old stitched map's KnoxMap projects in this checkout: SpringfieldMO
    (the city) and the Sgf* towns and caverns. The metro build reads them."""
    out = KNOX / "output"
    found = [out / "SpringfieldMO"]
    try:
        found += [p for p in out.iterdir() if p.is_dir() and p.name.startswith("Sgf")]
    except OSError:
        pass
    return found


def in_old_map_project(path) -> bool:
    return any(_inside(path, p) for p in _old_map_projects())


def in_main_checkout(path) -> bool:
    """True for a path the metro tools may not write in the main checkout.

    Run from another checkout (a worktree), that is the whole main checkout. Run
    from the main checkout itself it is the workspace, and only the old map's
    KnoxMap projects in it stay read only (in_old_map_project)."""
    if running_from_main():
        return in_old_map_project(path)
    return _inside(path, MAIN_CHECKOUT)


def protected_why(path) -> str | None:
    """Why the metro tools may not write to path, or None."""
    if in_game_folder(path):
        return "inside the game folders"
    if in_main_checkout(path):
        return ("inside the old map's KnoxMap project (read only)" if running_from_main()
                else "inside the main checkout (read only)")
    return None


def guard(path, what: str = "lots folder") -> Path:
    """Return path; in strict mode (the metro map, or SPRINGFIELD_REBUILD=1) refuse it
    (SystemExit) inside the game folders or the main checkout."""
    path = Path(path)
    if strict():
        why = protected_why(path)
        if why:
            mode = "metro map" if is_metro() else "SPRINGFIELD_REBUILD=1"
            raise SystemExit(
                f"REFUSED: {mode}: the {what} {path} is {why}. "
                f"Point SPRINGFIELD_LOTS (and SPRINGFIELD_MOD) at the rebuild's output, "
                f"e.g. {METRO_LOTS_HINT}")
    return path


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def lots_dir() -> Path:
    """The map folder: SPRINGFIELD_LOTS. Required in strict mode (SystemExit when
    unset); only the old map falls back to the installed Workshop map. Guarded."""
    env = _env("SPRINGFIELD_LOTS")
    if not env:
        if strict():
            raise SystemExit(
                "REFUSED: metro map: SPRINGFIELD_LOTS is not set, and the tools never fall back "
                f"to the installed game map. Set it to the rebuild's map folder, e.g. {METRO_LOTS_HINT}")
        return LEGACY_LOTS
    return guard(Path(env), "lots folder")


def mod_dir() -> Path:
    """The mod folder: SPRINGFIELD_MOD. Required in strict mode (SystemExit when
    unset); only the old map falls back to the Workshop mod. Guarded."""
    env = _env("SPRINGFIELD_MOD")
    if not env:
        if strict():
            raise SystemExit(
                "REFUSED: metro map: SPRINGFIELD_MOD is not set, and the tools never fall back "
                "to the installed game mod. Set it to a mod folder outside the game folders.")
        return LEGACY_MOD
    return guard(Path(env), "mod folder")


def side_mod_dir() -> Path | None:
    """The mod folder for an optional side copy (a Lua file sync_mod.py also copies).
    None (the copy is skipped) unless SPRINGFIELD_MOD is set, except on the old map
    with no SPRINGFIELD_LOTS either, where it is still the Workshop mod."""
    if _env("SPRINGFIELD_MOD"):
        return mod_dir()
    if strict() or _env("SPRINGFIELD_LOTS"):
        return None
    return LEGACY_MOD


def refuse_old_map_tool(name: str) -> None:
    """For the old stitched map's tools (stitch, rebase, shift, satellites): they are
    not part of the metro rebuild, so they refuse in strict mode."""
    if strict():
        raise SystemExit(f"REFUSED: {name} belongs to the old stitched map, not the metro "
                         "rebuild (tools/metro_region.json is present or SPRINGFIELD_REBUILD=1)")


def knox_project() -> Path:
    """The KnoxMap output folder of the map the lots came from: SPRINGFIELD_PROJECT
    when set (a rehearsal on a slice, tools/post_metro.py --project), else the map's own."""
    env = _env("SPRINGFIELD_PROJECT")
    if env:
        return Path(env)
    return KNOX / "output" / ("SpringfieldMetro" if is_metro() else "SpringfieldMO")


# ---------------------------------------------------------------- metro region

_SPEC: dict | None = None
_SPEC_PATH: str | None = None
_REGION = None


def metro_path() -> Path:
    env = os.environ.get("SPRINGFIELD_METRO_JSON")
    return Path(env) if env else METRO_JSON


def metro_spec() -> dict | None:
    """metro_region.json as a dict, or None for the old stitched map."""
    global _SPEC, _SPEC_PATH, _REGION
    path = metro_path()
    if _SPEC_PATH != str(path):
        _SPEC_PATH = str(path)
        _SPEC = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        _REGION = None
    return _SPEC


def is_metro() -> bool:
    return metro_spec() is not None


def metro():
    """metro_warp.Region for metro_region.json, or None for the old stitched map."""
    global _REGION
    if metro_spec() is None:
        return None
    if _REGION is None:
        if str(TOOLS) not in sys.path:
            sys.path.insert(0, str(TOOLS))
        import metro_warp
        _REGION = metro_warp.load(str(metro_path()))
    return _REGION


def _satellites() -> dict:
    return json.loads(SATELLITES.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Town:
    key: str            # nixa, ozark, ..., caverns
    title: str          # Nixa, ..., Fantastic Caverns
    map_name: str       # SgfNixa ...
    box: tuple          # live world tiles x0, y0, x1, y1 (x1, y1 exclusive)
    cells: tuple        # live lot cells cx0, cy0, cx1, cy1 (inclusive)
    scale: float
    # More of the town's real core off its box (metro_warp.town_extra_boxes): world boxes.
    extra: tuple = ()

    @property
    def caverns(self) -> bool:
        return self.key == "caverns"

    def holds(self, x: float, y: float) -> bool:
        """Live tile (x, y) is in the town: its box or one of its extra boxes."""
        return any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in (self.box,) + self.extra)

    def holds_cell(self, cx: int, cy: int) -> bool:
        """Lot cell (cx, cy) has a square of the town (its cells, or its extra boxes')."""
        return any(x0 // CELL <= cx <= (x1 - 1) // CELL and y0 // CELL <= cy <= (y1 - 1) // CELL
                   for x0, y0, x1, y1 in (self.box,) + self.extra)


def _key(title: str) -> str:
    t = title.lower()
    return "caverns" if "cavern" in t else t.replace(" ", "")


def towns(include_caverns: bool = True) -> list[Town]:
    """The towns outside the city. Metro: metro_region.json (Battlefield is city there).
    Old map: bounds/satellites.json."""
    out = []
    spec = metro_spec()
    if spec is not None:
        if str(TOOLS) not in sys.path:
            sys.path.insert(0, str(TOOLS))
        from metro_warp import town_extra_boxes
        extras = town_extra_boxes(spec)
        for t in spec["towns"]:
            x0, y0, x1, y1 = (int(v) for v in t["world_box"])
            key = t.get("key") or _key(t["name"])
            title = t.get("name") or key.title()
            if key == "caverns" and "cavern" not in title.lower():
                title = "Fantastic Caverns"
            out.append(Town(key, title, t.get("map_name", ""), (x0, y0, x1, y1),
                            (x0 // CELL, y0 // CELL, (x1 - 1) // CELL, (y1 - 1) // CELL),
                            float(t.get("scale", 1.0)),
                            tuple(tuple(b) for b in extras.get(t.get("key"), ()))))
    else:
        data = _satellites()
        sx, sy = data.get("origin_shift_cells", CITY_SHIFT_CELLS)
        for t in data["towns"]:
            px, py = t["place_cell"]
            cx0, cy0 = px + sx, py + sy
            cw, ch = t["cells"]
            tw, th = t["tiles"]
            out.append(Town(_key(t["title"]), t["title"], t["map"],
                            (cx0 * CELL, cy0 * CELL, cx0 * CELL + tw, cy0 * CELL + th),
                            (cx0, cy0, cx0 + cw - 1, cy0 + ch - 1), float(t.get("scale", 1.0))))
    return [t for t in out if include_caverns or not t.caverns]


def town_cell_rects(include_caverns: bool = False) -> dict[str, tuple[int, int, int, int]]:
    """{title: (cx0, cy0, cx1, cy1)} inclusive live cells (polish_house_lots.sat_rects)."""
    return {t.title: t.cells for t in towns(include_caverns)}


def town_at(x: float, y: float, include_caverns: bool = True) -> Town | None:
    """The town whose box holds live tile (x, y); None in the city or open country."""
    for t in towns(include_caverns):
        if t.holds(x, y):
            return t
    return None


def town_of_cell(cx: int, cy: int, include_caverns: bool = False) -> Town | None:
    for t in towns(include_caverns):
        if t.holds_cell(cx, cy):
            return t
    return None


def region_world() -> tuple[int, int, int, int]:
    """Live tiles x0, y0, x1, y1 (exclusive) of the whole map."""
    spec = metro_spec()
    if spec is not None:
        return tuple(int(v) for v in spec["region_world"])
    cx0, cy0, cx1, cy1 = region_cells()
    return cx0 * CELL, cy0 * CELL, cx1 * CELL, cy1 * CELL


def region_cells() -> tuple[int, int, int, int]:
    """Live lot cells cx0, cy0, cx1, cy1 (exclusive) of the whole map."""
    spec = metro_spec()
    if spec is not None:
        return tuple(int(v) for v in spec["region_cells"])
    xs0, ys0, xs1, ys1 = [CITY_CELLS[0]], [CITY_CELLS[1]], [CITY_CELLS[2]], [CITY_CELLS[3]]
    for t in towns():
        xs0.append(t.cells[0])
        ys0.append(t.cells[1])
        xs1.append(t.cells[2])
        ys1.append(t.cells[3])
    return min(xs0), min(ys0), max(xs1) + 1, max(ys1) + 1


def in_region_cell(cx: int, cy: int) -> bool:
    """A lot cell of this map. Metro: inside region_cells. Old map: the city or a town."""
    if is_metro():
        x0, y0, x1, y1 = region_cells()
        return x0 <= cx < x1 and y0 <= cy < y1
    c = CITY_CELLS
    if c[0] <= cx <= c[2] and c[1] <= cy <= c[3]:
        return True
    return town_of_cell(cx, cy, include_caverns=True) is not None


def project_origin() -> tuple[int, int]:
    """Live tile of the KnoxMap project's tile (0, 0): region_world x0, y0 for
    SpringfieldMetro, the city offset for the old SpringfieldMO."""
    if is_metro():
        x0, y0, _, _ = region_world()
        return x0, y0
    return CITY_OFFSET


# ---------------------------------------------------------------- projection

def city_projector():
    """KnoxMap's city Projector (osm_areas.Proj) from the city's info, no output folder needed."""
    import osm_areas
    return osm_areas.Proj(CITY_INFO)


def latlon_to_world(lat: float, lon: float) -> tuple[float, float]:
    """Live world tile of a real place. Metro: the warped region (right in and out of
    the city). Old map: the city projection, right inside the city only."""
    r = metro()
    if r is not None:
        x, y = r.latlon_to_world(lat, lon)
        return float(x), float(y)
    x, y = city_projector().px(lat, lon)
    return x + CITY_OFFSET[0], y + CITY_OFFSET[1]


def world_to_latlon(x: float, y: float) -> tuple[float, float] | None:
    """Real place of a live tile (metro only; None on the old map)."""
    r = metro()
    if r is None:
        return None
    cx, cy = x - CITY_OFFSET[0], y - CITY_OFFSET[1]
    if 0 <= cx <= CITY_TILES and 0 <= cy <= CITY_TILES and hasattr(r, "city_latlon"):
        lat, lon = r.city_latlon(cx, cy)      # the warp is the identity on the city canvas
        return float(lat), float(lon)
    lat, lon = r.world_to_latlon(x, y)
    return float(lat), float(lon)


def _inverse_px(proj, x: float, y: float) -> tuple[float, float]:
    """(lat, lon) with proj.px(lat, lon) == (x, y), by Newton steps."""
    b = proj.bbox
    lat, lon = (b["south"] + b["north"]) / 2, (b["west"] + b["east"]) / 2
    for _ in range(30):
        fx, fy = proj.px(lat, lon)
        ex, ey = x - fx, y - fy
        if abs(ex) < 1e-4 and abs(ey) < 1e-4:
            break
        h = 1e-5
        ax, ay = proj.px(lat + h, lon)
        bx, by = proj.px(lat, lon + h)
        j11, j21 = (ax - fx) / h, (ay - fy) / h
        j12, j22 = (bx - fx) / h, (by - fy) / h
        det = j11 * j22 - j12 * j21
        lat += (j22 * ex - j12 * ey) / det
        lon += (-j21 * ex + j11 * ey) / det
    return lat, lon


def old_caverns_latlon(x: float, y: float) -> tuple[float, float]:
    """Real place of a live tile of the old stitched map's Fantastic Caverns."""
    import osm_areas
    proj = osm_areas.Proj(OLD_CAVERNS_INFO)
    proj.bbox = OLD_CAVERNS_INFO["bbox"]
    return _inverse_px(proj, x - OLD_CAVERNS_ORIGIN[0], y - OLD_CAVERNS_ORIGIN[1])


def from_old_caverns(x: float, y: float) -> tuple[int, int]:
    """A tile hand-placed in the old map's Fantastic Caverns, in this map's frame.
    Old map: unchanged. Metro: through the real place it stands on."""
    if not is_metro():
        return int(x), int(y)
    lat, lon = old_caverns_latlon(x, y)
    X, Y = latlon_to_world(lat, lon)
    return int(math.floor(X)), int(math.floor(Y))


def picture_origin() -> tuple[int, int, int, int]:
    """Live tiles x0, y0, width, height an overview picture of the whole map covers."""
    if is_metro():
        x0, y0, x1, y1 = region_world()
        return x0, y0, x1 - x0, y1 - y0
    return 150 * CELL, 150 * CELL, 24000, 24000


if __name__ == "__main__":
    try:
        print("lots", lots_dir())
    except SystemExit as exc:
        print("lots", exc)
    print("metro", is_metro(), metro_path())
    print("region cells", region_cells(), "world", region_world())
    for t in towns():
        print(f"  {t.key:12} {t.title:18} {t.map_name:15} box {t.box} cells {t.cells}")
