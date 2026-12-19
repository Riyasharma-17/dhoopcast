import glob
import json
import os

# 1. Check all 35 shadow files
files = sorted(glob.glob("web/shadows/shadows_*.geojson"))
sizes = [(os.path.basename(f), os.path.getsize(f) / 1024.0) for f in files]
print(f"Shadow files: {len(files)}")
if sizes:
    max_f, max_kb = max(sizes, key=lambda x: x[1])
    min_f, min_kb = min(sizes, key=lambda x: x[1])
    print(f"  Min size: {min_f} ({min_kb:.1f} KB)")
    print(f"  Max size: {max_f} ({max_kb:.1f} KB)")

# 2. Check 09:00, 12:00, 16:00 elevation/azimuth
for slot in ("0900", "1200", "1600"):
    path = f"web/shadows/shadows_{slot}.geojson"
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    props = d["features"][0]["properties"] if d["features"] else {}
    print(f"  Slot {slot}: features={len(d['features'])}, props={props}")

# 3. Check edges.json
with open("data/artifacts/edges.json", "r", encoding="utf-8") as f:
    e = json.load(f)

nodes = set(e["nodes"].keys())
edges = e["edges"]
adj = {n: set() for n in nodes}
for x in edges:
    adj[x["u"]].add(x["v"])
    adj[x["v"]].add(x["u"])

seen = set()
comps = []
for n in nodes:
    if n not in seen:
        stack = [n]
        seen.add(n)
        size = 0
        while stack:
            u = stack.pop()
            size += 1
            for v in adj[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        comps.append(size)

varying = sum(1 for x in edges if len(set(x["shade"])) > 1)
always_0 = sum(1 for x in edges if all(s == 0 for s in x["shade"]))
always_100 = sum(1 for x in edges if all(s == 100 for s in x["shade"]))

print(f"\nedges.json:")
print(f"  Nodes: {len(nodes)}, Edges: {len(edges)}")
print(f"  Connected components: {len(comps)} | Sizes: {sorted(comps, reverse=True)}")
print(f"  Edges with changing shade: {varying}/{len(edges)}")
print(f"  Always 0%: {always_0}, Always 100%: {always_100}")
