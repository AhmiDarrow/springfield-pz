"""Generate the Legend loot models: one concept plate, then one mesh, each.

    python tools/gen_legend_loot.py            # everything not made yet
    python tools/gen_legend_loot.py club       # one item (add --force to redo)

Uses the Grok session on this PC (assets/legends/gen_image.py for the
plate, the game-assets three_d.py for the mesh). Each mesh costs one 3D
generation. Output: assets/legends/loot/<id>/<id>.png, .prompt.txt, .glb
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOT = ROOT / "assets" / "legends" / "loot"
ANCHOR = ROOT / "assets" / "legends" / "ref" / "subject.png"
GEN_IMAGE = ROOT / "assets" / "legends" / "gen_image.py"
THREE_D = Path.home() / ".grok" / "bundled" / "skills" / "game-assets" / "scripts" / "three_d.py"

STYLE = ("Keep this exact inked grimy watercolor rendering, the flat pure magenta background, and the even "
         "lighting. Replace the figure with {what} Three-quarter view from slightly above, the whole object inside "
         "the frame with space around it, one single object, no hands, no ground, no shadow. Stylized grimy "
         "isometric game prop in the dirty 1993 rural-horror look of Project Zomboid's Knox County: chunky readable "
         "silhouette, muted stained colors, worn painterly texture.")

ITEMS = {
    "club": "a single heavy wooden war club cut from a knotted tree limb, thick gnarled head, narrow grip wrapped "
            "in strips of dark hide, old dried stains, lying straight and horizontal.",
    "shackle": "a single rusted iron shackle cuff with a short length of heavy broken chain of six thick links "
               "hanging from it, pitted orange-brown rust.",
    "kept_hide": "a single rolled bundle of very thick pale grey-pink scarred hide, hairless, with old stitched "
                 "scars, rolled like a bedroll and tied with two loops of cord.",
    "gowrow_hide": "a single rolled bundle of olive-brown reptile hide covered in ridged bony scutes and scales, "
                   "pale belly edge showing, rolled like a bedroll and tied with two loops of cord.",
    "gowrow_claws": "a small bundle of three long curved dark reptile claws and two pale pointed teeth tied "
                    "together at the base with a leather thong.",
    "gowrow_jaw": "a single long crocodile-like lizard lower and upper jawbone, bare yellowed bone, rows of "
                  "pointed teeth, mouth slightly open, no flesh.",
    "howler_pelt": "a single rolled bundle of thick shaggy matted black fur pelt, rolled like a bedroll and tied "
                   "with two loops of cord.",
    "howler_horns": "a single pair of short thick curved dark grey-green horns joined at the base by a rough "
                    "piece of bare skull cap bone.",
    "snawfus_antlers": "a single pair of brown antlers shaped like branching dogwood twigs, with five white "
                       "four-petal dogwood blossoms growing on the tips, joined at the base by a piece of bare "
                       "skull cap bone.",
    "snawfus_hide": "a single rolled bundle of short clean white deer hide with a few pale tan patches, rolled "
                    "like a bedroll and tied with two loops of cord.",
    "hoard_pouch": "a single small bulging drawstring pouch stitched from dirty grey-brown rat hide, tied shut "
                   "with twine, one tarnished ring and two coins caught in the mouth of it.",
    "surgical_kit": "a single stained canvas surgical tool roll, rolled up and buckled with one leather strap, "
                    "the handles of scalpels and forceps sticking out of one end, old blood stains.",
    "claw_knife": "a single crude knife: one long curved dark reptile claw as the blade, lashed with twine to a "
                  "short pale wooden handle, lying straight and horizontal.",
}


def run(cmd: list) -> int:
    print("  $", " ".join(str(c) for c in cmd[:4]), "...", flush=True)
    return subprocess.run(cmd).returncode


def make(item: str, force: bool) -> bool:
    folder = LOOT / item
    folder.mkdir(parents=True, exist_ok=True)
    prompt, png, glb = folder / f"{item}.prompt.txt", folder / f"{item}.png", folder / f"{item}.glb"
    prompt.write_text(STYLE.format(what=ITEMS[item]) + "\n", encoding="utf-8")
    if force or not png.exists():
        if run([sys.executable, str(GEN_IMAGE), "--prompt-file", str(prompt), "--out", str(png),
                "--aspect", "1:1", "--image", str(ANCHOR)]) != 0:
            print(f"{item}: plate failed", flush=True)
            return False
    if force or not glb.exists():
        if run([sys.executable, str(THREE_D), "generate", "--image", str(png), "--out", str(glb)]) != 0:
            print(f"{item}: mesh failed", flush=True)
            return False
    print(f"{item}: ok ({glb.stat().st_size // 1024} KB)", flush=True)
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("items", nargs="*")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--plates-only", action="store_true", help="stop after the concept plates")
    args = ap.parse_args(argv)
    failed = 0
    for item in args.items or list(ITEMS):
        if args.plates_only:
            folder = LOOT / item
            folder.mkdir(parents=True, exist_ok=True)
            prompt, png = folder / f"{item}.prompt.txt", folder / f"{item}.png"
            prompt.write_text(STYLE.format(what=ITEMS[item]) + "\n", encoding="utf-8")
            if args.force or not png.exists():
                failed += run([sys.executable, str(GEN_IMAGE), "--prompt-file", str(prompt), "--out", str(png),
                               "--aspect", "1:1", "--image", str(ANCHOR)]) != 0
        elif not make(item, args.force):
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
