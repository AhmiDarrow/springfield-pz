# Research summary (2026-11-09)

## Why KnoxMap

For a **Google-accurate 1:1** Springfield on **Build 42**, KnoxMap is the shortest path from real streets to a playable mod:

- OSM streets, footprints, water, parks, rails
- Furnished interiors by building use (pharmacy loot in pharmacies, etc.)
- Population-based zombie heatmap
- Compile + Install as a Workshop-style map mod
- Scale default **1 m/tile** matches community 1:1 convention

Alternatives (still useful later):

| Tool | Role |
| --- | --- |
| Unjammer PZ Mapping Tools | Hand edit / polish after generate |
| Community Edition (Crater) | Alternate B42 WorldEd/TileZed fork |
| Knoxify (older) | Terrain BMPs only; KnoxMap supersedes for full playable towns |
| Manual Paint.NET + WorldEd | Full control; too slow for a whole city |

## Scale and cells

- Community consensus: **~1 tile ≈ 1 meter** (door width = 1 tile).
- KnoxMap/knoxify: `0.5 / 1.0 / 2.0 / 4.0` m per tile; **1.0 recommended**.
- B41 cells: 300×300. B42 runtime cells: **256×256**. Tools often author 300 and export.

## Springfield geography

- **Origin of the street grid:** Park Central Square (Wild Bill Hickok–Davis Tutt site; Route 66 birthplace lore).
- Downtown CID (DSA): Chestnut Expressway (N), Elm (S), Douglas (W), east of Kimbrough (E).
- City land ~83 sq mi — phase the map; do not one-shot the metro.

## Viewpoint

User request “compatible with … viewpoint” = **Project Viewpoint** (B42 3D camera via ZombieBuddy), not a generic camera note. This PC already has the loader and shader packs. Map strategy: vanilla tiles first, complete building shells, self-contained cells.

## Sources

- https://pzwiki.net/wiki/Mapping
- https://github.com/spytheeuclidean-a11y/knoxmap
- https://github.com/Unjammer/PZ_Mapping_Tools
- Downtown bounds: Springfield News-Leader Answer Man / DSA
- Square coords: USGS/GNIS Park Central Square 37.2089372, -93.2924099
