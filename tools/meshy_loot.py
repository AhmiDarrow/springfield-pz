"""Turn the Legend loot concept plates into meshes with Meshy image-to-3D.

    set MESHY_API_KEY=...          (never written to disk by this script)
    python tools/meshy_loot.py --balance
    python tools/meshy_loot.py              # every plate without a .glb
    python tools/meshy_loot.py club         # one (add --force to redo)

Reads assets/legends/loot/<id>/<id>.png and writes <id>.glb next to it,
plus <id>.meshy.json (task id and what was asked for, no key).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOT = ROOT / "assets" / "legends" / "loot"
API = "https://api.meshy.ai/openapi/v1"
TARGET_TRIS = 3000
MODEL = "meshy-6-lite"


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    key = os.environ.get("MESHY_API_KEY")
    if not key:
        raise SystemExit("MESHY_API_KEY is not set")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}


def make(item: str, force: bool) -> bool:
    folder = LOOT / item
    png, glb, note = folder / f"{item}.png", folder / f"{item}.glb", folder / f"{item}.meshy.json"
    if glb.exists() and not force:
        print(f"{item}: already made")
        return True
    ask = {
        "image_url": "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode(),
        "should_remesh": True,
        "topology": "triangle",
        "target_polycount": TARGET_TRIS,
        "should_texture": True,
        "enable_pbr": False,
        "ai_model": MODEL,
    }
    status, body = call("POST", "/image-to-3d", ask)
    task = body.get("result")
    if status not in (200, 202) or not task:
        print(f"{item}: request refused ({status}) {body.get('message') or body}")
        return False
    start = time.time()
    while True:
        time.sleep(8)
        status, body = call("GET", f"/image-to-3d/{task}")
        state = body.get("status")
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELED", "EXPIRED") or time.time() - start > 900:
            print(f"{item}: {state or 'timed out'} {body.get('task_error') or ''}")
            return False
    url = (body.get("model_urls") or {}).get("glb")
    if not url:
        print(f"{item}: finished without a glb")
        return False
    urllib.request.urlretrieve(url, glb)
    ask.pop("image_url")
    note.write_text(json.dumps({"task": task, "asked": ask, "seconds": int(time.time() - start)}, indent=1),
                    encoding="utf-8")
    print(f"{item}: ok, {glb.stat().st_size // 1024} KB in {int(time.time() - start)} s", flush=True)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("items", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--balance", action="store_true")
    args = ap.parse_args(argv)
    if args.balance:
        status, body = call("GET", "/balance")
        print(status, body)
        return 0 if status == 200 else 1
    items = args.items or sorted(p.name for p in LOOT.iterdir() if (p / f"{p.name}.png").exists())
    failed = sum(0 if make(i, args.force) else 1 for i in items)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
