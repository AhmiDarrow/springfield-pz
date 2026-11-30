"""Springfield's own shop posters. Everything else is a vanilla tile,
because Viewpoint already has 3D models for those and the game's art is
better than ours was. Generic lettering only, no real business names.

Sprite order is the sheet written by tools/make_springfield_props.py.
"""
from __future__ import annotations

SHEET = "props_sgf_01"

ART = (
    "sgf_art_hills",
    "sgf_art_stone",
    "sgf_art_plaza",
    "sgf_art_shield",
    "sgf_art_market",
    "sgf_art_diner",
)
ADS = (
    "sgf_ad_emporium",
    "sgf_ad_outfitter",
    "sgf_ad_theatre",
    "sgf_ad_mall",
    "sgf_ad_cheese",
)
PROPS = (
    "sgf_crate",
    "sgf_shelf",
    "sgf_plant",
    "sgf_cooler",
)

# What the furnisher may place. Only the shop posters are still ours. The
# hand-drawn wall art, plant, shelf, crate and cooler were retired: an empty
# tuple here makes the furnisher keep the vanilla piece for that slot. ART
# and PROPS above stay only so the poster sprites keep their sheet numbers.
WALL_ART: tuple = ()
SHOP_ADS = ADS
PLANTS: tuple = ()
SHELVES: tuple = ()
CRATES: tuple = ()
COOLERS: tuple = ()


def cells():
    """Sheet order: wall pieces are west then north, floor pieces are W N E S."""
    i = 0
    for role in ART + ADS:
        for facing in ("W", "N"):
            yield i, role, facing
            i += 1
    for role in PROPS:
        for facing in ("W", "N", "E", "S"):
            yield i, role, facing
            i += 1


def sprite(index: int) -> str:
    return f"{SHEET}_{index}"


def install(catalog) -> None:
    """Add our roles to the furniture catalogue. Safe to call once."""
    if ADS[0] in catalog.FURNITURE:
        return
    roles: dict[str, dict] = {}
    for index, role, facing in cells():
        if role in ADS:
            roles.setdefault(role, {})[facing] = {"0,0": sprite(index)}
    catalog.FURNITURE.update(roles)
    catalog.FURNITURE_LAYERS.update({role: "WallFurniture" for role in roles})
