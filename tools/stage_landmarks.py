"""Build both landmark packs into the installer's local staging tree."""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_cave_tiles as caves
import make_square_props as square


def stage_packs(stage: Path):
    # These three packs depend on the original city build and tenant list.
    # Ship their checked-in exports alongside the two procedurally built packs.
    for name in ("springfield_props", "springfield_signs", "springfield_mallsigns"):
        source = ROOT / "assets" / "viewpoint" / name
        shutil.copytree(source, stage / "42" / "media" / "modelpacks" / name, dirs_exist_ok=True)
    for pack in (square, caves):
        sprites, _, _, models = pack.build_pack(stage)
        print(f"{pack.PACK_NAME}: {len(sprites)} sprites, {models} models")


def main():
    stage = ROOT / "output" / "metro" / "install" / "SpringfieldMO"
    if stage.resolve() != stage:
        raise SystemExit("Expected the normal local install staging directory")
    stage_packs(stage)


if __name__ == "__main__":
    main()
