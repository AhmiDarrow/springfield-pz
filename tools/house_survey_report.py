import json, statistics as st
from collections import Counter
from pathlib import Path
S = Path(__file__).resolve().parents[1] / "output"

def q(v):
    v = sorted(v)
    if not v: return "-"
    f = lambda k: v[min(len(v) - 1, int(k * len(v)))]
    return f"p10={f(.1):.3g} med={f(.5):.3g} p90={f(.9):.3g}"

for which in ("vanilla", "realusa", "ours"):
    H = json.loads((S / f"{which}_houses.json").read_text())
    print(f"\n===== {which}: {len(H)} houses")
    for k in ("area", "fill", "corners", "storeys", "rooms", "ground_rooms", "gap"):
        print(f"{k:13s} {q([h.get(k, 99) for h in H])}")
    print("w/h short", q([min(h['bbox'][2:]) for h in H]), " long", q([max(h['bbox'][2:]) for h in H]))
    print("aspect", q([max(h['bbox'][2:]) / min(h['bbox'][2:]) for h in H]))
    print("rectangular (fill==1)", sum(h['fill'] == 1 for h in H) / len(H))
    print("basement", sum(h['basement'] for h in H) / len(H))
    rk = Counter(n for h in H for n in set(h['names']))
    print("rooms present in % houses:", {k: round(v / len(H) * 100) for k, v in rk.most_common(18)})
    per = {}
    for h in H:
        for n, a, nr in h['room_areas']:
            per.setdefault(n, []).append(a)
    for n in ("bedroom", "kitchen", "livingroom", "bathroom", "hall", "diningroom", "garagestorage", "laundry", "closet"):
        if n in per: print(f"  area {n:13s} {q(per[n])}")
    multi = [nr for h in H for _, _, nr in h['room_areas']]
    print("rects per room", q(multi), "L/irregular rooms", round(sum(m > 1 for m in multi) / len(multi), 2))
    P = [h for h in H if 'pack' in h]
    print("pack sample", len(P))
    print(" door tiles", q([h['pack'].get('door_tiles', 0) for h in P]))
    print(" windows/house", q([h['pack'].get('windows', 0) for h in P]),
          " per 10 tiles perim", q([h['pack'].get('windows', 0) / (2 * sum(h['bbox'][2:])) * 10 for h in P]))
    print(" roof tiles per footprint tile", q([h['pack'].get('roof', 0) / h['area'] for h in P]))
    roofs = Counter(); ext = Counter()
    for h in P:
        for k, v in h['pack'].items():
            if k.startswith('roofset:'): roofs[k[8:]] += v
            if k.startswith('extwall:'): ext[k[8:]] += v
    print(" roof sets", roofs.most_common(8))
    print(" ext wall sets", ext.most_common(10))
    ring = Counter()
    has = Counter()
    for h in P:
        for k, v in h['ring'].items():
            ring[k] += v; has[k] += 1
    print(" within 6 tiles outside (share of houses having):", {k: round(v / len(P) * 100) for k, v in has.most_common()})
    print(" road distance (tiles from wall)", q([h['road_d'] for h in P]))
