"""tools/big_buildings_osm.json from Overpass building dumps (centres, tags).

    python tools/make_big_buildings_osm.py "<folder of Overpass JSON: b_*.json>"

Keeps only buildings whose tags give rebuild_big_buildings.py a purpose.
"""
import json, glob, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lots_target as lt
import rebuild_big_buildings as r
seen, out = set(), []
KEEP_B = {"warehouse", "industrial", "retail", "commercial", "manufacture", "storage", "supermarket", "hangar"}
for f in sorted(glob.glob(str(Path(sys.argv[1]) / 'b_*.json'))):
    try:
        els = json.load(open(f))['elements']
    except Exception:
        continue
    for e in els:
        if e['id'] in seen or 'center' not in e:
            continue
        t = e.get('tags', {})
        if not (t.get('building') in KEEP_B or 'shop' in t or 'name' in t or 'industrial' in t):
            continue
        tags = {k: v for k, v in t.items() if k in ('building', 'shop', 'name', 'industrial', 'landuse', 'craft')}
        if r.osm_purpose(tags) is None:
            continue
        seen.add(e['id'])
        x, y = lt.latlon_to_world(e['center']['lat'], e['center']['lon'])
        out.append({"x": round(x), "y": round(y), "tags": tags, "osm": e['id']})
out.sort(key=lambda f: (f['y'], f['x']))
json.dump({"source": "OpenStreetMap contributors (ODbL), Overpass API, 2026-12; building centres in world tiles",
           "features": out}, open(Path(__file__).resolve().parent / 'big_buildings_osm.json', 'w'), indent=0)
import collections
print(len(out), collections.Counter(r.osm_purpose(f['tags']) for f in out))
