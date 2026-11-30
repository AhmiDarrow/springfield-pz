"""Validate the Springfield print media the way the game reads it.

Run: python tests/test_print_media.py  (non-zero exit on failure)

- every Print_Media_*_info parses as PZAPI/ui/organisms/PrintMedia.lua splits it
  (on "<", ">", ",", ":"); no stray "<", ">", "%" in readable text;
- every texture: path exists in the game install or in the mod sources;
- every font: is one vanilla Print_Media.json uses, and has every glyph;
- Print_Media and Print_Text carry the same keys;
- every id stamped by SpringfieldPapers.lua / LegendLoot.lua has its keys,
  and every newspaper has a map pin in SpringfieldPrintMedia.lua;
- body copy fits on its page (measured with the game's own font metrics).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import print_media as pm  # noqa: E402
import sync_mod  # noqa: E402

TR = ROOT / "tools" / "translate" / "EN"
VANILLA_PM = pm.GAME / "media" / "lua" / "shared" / "Translate" / "EN" / "Print_Media.json"


def mod_sources() -> dict[str, Path]:
    """Mod-relative paths (without common/ or 42/) -> project source file."""
    pairs, _ = sync_mod.expand(ROOT)
    out = {}
    for src, rel in pairs:
        for prefix in ("common/", "42/"):
            if rel.startswith(prefix):
                out[rel[len(prefix):]] = src
    return out


def main() -> int:
    errors: list[str] = []
    media = json.loads((TR / "Print_Media.json").read_text(encoding="utf-8"))
    text = json.loads((TR / "Print_Text.json").read_text(encoding="utf-8"))
    vanilla = json.loads(VANILLA_PM.read_text(encoding="utf-8"))
    vfonts = set(re.findall(r"font:\s*(\w+)", " ".join(vanilla.values())))
    shipped = mod_sources()

    infos = {k: v for k, v in media.items() if k.endswith("_info")}
    if not infos:
        errors.append("no _info entries")
    textures = 0
    for key, blob in infos.items():
        if "%" in blob.replace("%%", ""):
            errors.append(f"{key}: lone '%'")
        try:
            els = pm.parse(blob)
        except pm.ParseError as exc:
            errors.append(f"{key}: {exc}")
            continue
        if not els or els[0].get("type") != "parent":
            errors.append(f"{key}: first element is not the parent")
        parent = els[0]
        pw, ph = float(parent.get("width", 0)), float(parent.get("height", 0))
        for el in els:
            kind = el.get("type")
            if kind not in ("parent", "text", "texture"):
                errors.append(f"{key}: unknown element type {kind!r}")
            for k, v in el.items():
                if k in ("type", "texture", "font", "_text"):
                    continue
                try:
                    float(v)
                except ValueError:
                    errors.append(f"{key}: {k}:{v} is not a number")
            if kind == "texture" and "texture" in el:
                textures += 1
                path = el["texture"]
                if not (pm.GAME / path).is_file() and path not in shipped:
                    errors.append(f"{key}: texture missing {path}")
            if kind == "text":
                name = el.get("font")
                if name not in vfonts:
                    errors.append(f"{key}: font {name} is not used by vanilla print media")
                    continue
                f = pm.font(name)
                missing = {c for c in el["_text"] if c != "^" and not f.has(c)}
                if missing:
                    errors.append(f"{key}: glyphs {sorted(missing)} missing from {name}")
                # body copy must stay on the page
                w, h = pm.text_box(el)
                top = float(el.get("y", 0)) - float(el.get("pivotY", 0)) * h
                if key.startswith("Print_Media_SgfNews_") and top + h > ph + 2:
                    errors.append(f"{key}: text runs off the page ({top + h:.0f} > {ph:.0f}): {el['_text'][:40]!r}")
                left = float(el.get("x", 0)) - float(el.get("pivotX", 0)) * w
                if left < -2 or left + w > pw + 2:
                    errors.append(f"{key}: text runs off the side: {el['_text'][:40]!r}")

    mkeys = {k.replace("Print_Media_", "", 1) for k in media}
    tkeys = {k.replace("Print_Text_", "", 1) for k in text}
    if mkeys != tkeys:
        errors.append(f"Print_Media/Print_Text key mismatch: {sorted(mkeys ^ tkeys)}")

    papers = (ROOT / "tools" / "SpringfieldPapers.lua").read_text(encoding="utf-8")
    pins = (ROOT / "tools" / "SpringfieldPrintMedia.lua").read_text(encoding="utf-8")
    pinned = set(re.findall(r'pin\("(\w+)"', pins))
    ids = re.findall(r'issue\("(\w+)", "(\w+)"', papers)
    for pid, key in ids:
        for k in (f"Print_Media_Sgf{key}_title", f"Print_Media_Sgf{key}_info"):
            if k not in media:
                errors.append(f"{pid}: {k} missing")
        if f"Print_Text_Sgf{key}_info" not in text:
            errors.append(f"{pid}: Print_Text_Sgf{key}_info missing")
        if pid not in pinned:
            errors.append(f"{pid}: no map pin")
    loot = (ROOT / "assets" / "legends" / "map_bundle" / "42" / "media" / "lua" / "server" / "SpringfieldLegends"
            / "LegendLoot.lua").read_text(encoding="utf-8")
    for k in re.findall(r'"(Print_(?:Media|Text)_\w+)"', loot):
        if k not in media and k not in text:
            errors.append(f"LegendLoot.lua names {k}, which no translation defines")
    script = (ROOT / "assets" / "legends" / "map_bundle" / "common" / "media" / "scripts"
              / "sgf_legend_loot.txt").read_text(encoding="utf-8")
    block = re.search(r"item SGF_LabReport\s*\{(.*?)\}", script, re.S)
    if not block or "base:literature" not in block.group(1) or "uninteresting" in block.group(1):
        errors.append("SGF_LabReport must be base:literature without the uninteresting tag")

    # every Legend has a headed story
    legends = {"Subject": "subject 7", "Graft": "hospital gowns", "The Kept": "chain drag",
               "Blue Man": "blue man", "Ratman": "like a rat's", "Gowrow": "gowrow", "Howler": "howler",
               "Snawfus": "snawfus"}
    news_text = " ".join(v for k, v in text.items() if "News_" in k).lower()
    for name, word in legends.items():
        if word not in news_text:
            errors.append(f"no newspaper story mentions {name}")

    for e in errors:
        print("FAIL", e)
    print(f"{len(infos)} layouts, {textures} texture refs, fonts {sorted(vfonts)}: "
          f"{'FAILED' if errors else 'ok'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
