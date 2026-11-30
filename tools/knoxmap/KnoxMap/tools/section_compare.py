"""Compare two builds of one map file by file: the sectioned-generation proof.

    python tools/section_compare.py <map folder A> <map folder B> [--json out.json]

Every file both folders hold is compared byte for byte (the section plans,
logs and stage stamps excepted: they say how a folder was made, not what it
is). A JSON file that differs is compared again as data, and the keys that
differ are listed; BMPs that differ get a count of differing pixels and their
bounding box. Exit 0 when every compared file is identical, apart from the
`ignore` keys (default: the "sections" record in <map>_info.json, which says
how many sections drew the map).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

SKIP_DIRS = {"sections", "sections_build", "logs", ".bandwork", "__pycache__"}
SKIP_FILES = {"metro_stages.json", "metro_generate_request.json", "metro_generate_reply.json",
              ".metro_lock", ".metro_compile_started.json", ".metro_compile_done.json",
              "knoxbuild_cache.json", "knoxmap_map.json"}
IGNORE_KEYS = {"_info.json": {"sections"}}
TEXT = (".pzw", ".xml", ".lua", ".txt", ".csv", ".json", ".geojson")


def _without_root(path: str, root: str) -> bytes | None:
    """A text file with its own folder's path taken out (a WorldEd project
    names its export folders in full)."""
    if not path.endswith(TEXT):
        return None
    with open(path, "rb") as fh:
        data = fh.read()
    root = os.path.abspath(root)
    for form in {root, root.replace(os.sep, "/"), root.replace("/", os.sep)}:
        data = data.replace(form.encode("utf-8"), b"<FOLDER>")
    return data


def _files(root: str) -> dict:
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            if f in SKIP_FILES or f.endswith((".part", ".log")):
                continue
            p = os.path.join(dirpath, f)
            out[os.path.relpath(p, root).replace("\\", "/")] = p
    return out


def _digest(path: str) -> str:
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_diff(a, b, path="") -> list[str]:
    if type(a) is not type(b):
        return [path or "/"]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append(f"{path}/{k}")
            else:
                out += _json_diff(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{path}[len {len(a)} vs {len(b)}]"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _json_diff(x, y, f"{path}[{i}]")
            if len(out) > 20:
                break
        return out
    return [] if a == b else [path or "/"]


def _bmp_diff(pa: str, pb: str) -> dict:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import numpy as np

    from knoxbuild.bitmaps import _bmp_header, read_window
    ha, hb = _bmp_header(pa), _bmp_header(pb)
    if ha is None or hb is None or ha[:2] != hb[:2]:
        return {"why": "header or size"}
    w, h = ha[0], ha[1]
    count, box = 0, None
    for top in range(0, h, 1024):
        a = read_window(pa, 0, top, w, min(h, top + 1024))
        b = read_window(pb, 0, top, w, min(h, top + 1024))
        d = a != b
        if d.ndim == 3:
            d = d.any(axis=2)
        if d.any():
            ys, xs = np.nonzero(d)
            count += int(d.sum())
            bb = [int(xs.min()), int(ys.min()) + top, int(xs.max()), int(ys.max()) + top]
            box = bb if box is None else [min(box[0], bb[0]), min(box[1], bb[1]),
                                          max(box[2], bb[2]), max(box[3], bb[3])]
    return {"pixels": count, "box": box}


def compare(a: str, b: str) -> dict:
    fa, fb = _files(a), _files(b)
    report = {"only_a": sorted(set(fa) - set(fb)), "only_b": sorted(set(fb) - set(fa)),
              "same": 0, "differ": {}, "ignored_differences": {}}
    for rel in sorted(set(fa) & set(fb)):
        pa, pb = fa[rel], fb[rel]
        if os.path.getsize(pa) == os.path.getsize(pb) and _digest(pa) == _digest(pb):
            report["same"] += 1
            continue
        ta, tb = _without_root(pa, a), _without_root(pb, b)
        if ta is not None and ta == tb:
            report["ignored_differences"][rel] = ["only the folder's own path"]
            continue
        if rel.endswith(".json"):
            try:
                ja = json.load(open(pa, encoding="utf-8"))
                jb = json.load(open(pb, encoding="utf-8"))
                keys = _json_diff(ja, jb)
                ignore = next((v for k, v in IGNORE_KEYS.items() if rel.endswith(k)), set())
                real = [k for k in keys if k.split("/")[1].split("[")[0] not in ignore]
                if not real:
                    report["ignored_differences"][rel] = keys
                    continue
                report["differ"][rel] = {"json_keys": real[:20]}
                continue
            except ValueError:
                pass
        entry = {"size": [os.path.getsize(pa), os.path.getsize(pb)]}
        if rel.endswith(".bmp"):
            entry.update(_bmp_diff(pa, pb))
        report["differ"][rel] = entry
    report["identical"] = not report["differ"] and not report["only_a"] and not report["only_b"]
    return report


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = None
    if "--json" in argv:
        i = argv.index("--json")
        out = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) != 2:
        print(__doc__)
        return 2
    report = compare(argv[0], argv[1])
    text = json.dumps(report, indent=1)
    print(text)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0 if report["identical"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
