"""Save one Imagine still using the Grok session. Never prints the bearer."""

from __future__ import annotations

import argparse
import base64
import importlib.util
import json
import sys
import urllib.request
from pathlib import Path

THREE_D = Path.home() / ".grok" / "bundled" / "skills" / "game-assets" / "scripts" / "three_d.py"


def load_api():
    spec = importlib.util.spec_from_file_location("three_d", THREE_D)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt-file", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--aspect", default="2:3")
    parser.add_argument("--model", default="grok-imagine-image-2.0")
    parser.add_argument("--image", default="")
    args = parser.parse_args()

    mod = load_api()
    api = mod.Api("https://api.x.ai/v1")
    prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    body = {
        "model": args.model,
        "prompt": prompt,
        "aspect_ratio": args.aspect,
        "response_format": "b64_json",
        "resolution": "1k",
    }
    path = "/images/generations"
    if args.image:
        raw = Path(args.image).read_bytes()
        mime = "image/png" if args.image.lower().endswith(".png") else "image/jpeg"
        body["image"] = {
            "url": f"data:{mime};base64,{base64.b64encode(raw).decode()}",
            "type": "image_url",
        }
        path = "/images/edits"

    status, payload = api.request("POST", path, body)
    if status != 200:
        # Drop any image bytes before printing.
        safe = {k: payload.get(k) for k in ("error", "code", "message") if k in payload or True}
        if isinstance(payload.get("error"), dict):
            safe = {"error": {k: payload["error"].get(k) for k in ("code", "message", "type")}}
        print(json.dumps({"http": status, "body": safe}), file=sys.stderr)
        sys.exit(1)

    data = (payload.get("data") or [None])[0] or {}
    b64 = data.get("b64_json")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if b64:
        out.write_bytes(base64.b64decode(b64))
    elif data.get("url"):
        urllib.request.urlretrieve(data["url"], out)
    else:
        print(json.dumps({"error": "no image in response", "keys": list(data.keys())}), file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"out": str(out), "bytes": out.stat().st_size, "model": payload.get("model") or args.model}))


if __name__ == "__main__":
    main()
