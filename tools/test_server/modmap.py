"""Where each mod of the owner's list lives on disk (id -> mod folder), for the server's mods folder."""
import json
import re
import sys
from pathlib import Path

HOME = Path.home() / "Zomboid"
ROOTS = [
    ("local", HOME / "mods"),
    ("local-workshop", HOME / "Workshop"),
    ("steam", Path("C:/Program Files (x86)/Steam/steamapps/workshop/content/108600")),
    ("game", Path("C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid/mods")),
]


def mod_dirs():
    for kind, root in ROOTS:
        if not root.is_dir():
            continue
        if kind in ("local", "game"):
            for d in root.iterdir():
                if d.is_dir():
                    yield kind, None, d
        elif kind == "local-workshop":
            for item in root.iterdir():
                for d in (item / "Contents" / "mods").glob("*"):
                    if d.is_dir():
                        yield kind, None, d
        else:
            for item in root.iterdir():
                for d in (item / "mods").glob("*"):
                    if d.is_dir():
                        yield kind, item.name, d


def ids_of(d: Path) -> set[str]:
    out = set()
    infos = [d / "mod.info"] + [s / "mod.info" for s in d.iterdir() if s.is_dir()]
    for f in infos:
        if f.is_file():
            m = re.search(r"^\s*id\s*=\s*(.+?)\s*$", f.read_text(encoding="utf-8", errors="replace"), re.M)
            if m:
                out.add(m.group(1))
    return out


wanted = re.findall(r"^\s*mod = \\?(.+?),\s*$", (HOME / "mods" / "default.txt").read_text(encoding="utf-8"), re.M)
found: dict[str, list] = {}
for kind, item, d in mod_dirs():
    for i in ids_of(d):
        found.setdefault(i, []).append((kind, item, str(d).replace("\\", "/")))

rows, missing, twice = [], [], []
for w in wanted:
    hits = found.get(w, [])
    if not hits:
        missing.append(w)
        continue
    if len(hits) > 1:
        twice.append((w, hits))
    rows.append({"id": w, "kind": hits[0][0], "item": hits[0][1], "dir": hits[0][2]})
Path(sys.argv[1]).write_text(json.dumps(rows, indent=1), encoding="utf-8")
print(len(wanted), "wanted;", len(rows), "found;", "missing:", missing)
for w, hits in twice:
    print("twice:", w, [(k, i, Path(p).name) for k, i, p in hits])
names = [Path(r["dir"]).name for r in rows]
print("folder names used twice:", sorted({n for n in names if names.count(n) > 1}))
print("kinds:", {k: sum(r["kind"] == k for r in rows) for k in {r["kind"] for r in rows}})
