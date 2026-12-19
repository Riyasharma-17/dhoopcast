import datetime as dt
import heapq
import json
import math
import os
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from sun import solar_position
from shadow import shadow_of, shade_fraction

CENTER_LAT = 16.45815
CENTER_LON = 80.53430
BBOX = (16.4559, 80.5318, 16.4604, 80.5368)  # south, west, north, east
BUFFER_M = 50.0
DATE = dt.date(2026, 12, 21)

WALKABLE_HIGHWAYS = {
    "footway", "path", "pedestrian", "service", "steps",
    "living_street", "residential", "unclassified",
    "tertiary", "secondary", "primary", "track", "cycleway",
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUILDINGS_PATH = os.path.join(BASE_DIR, "buildings.json")
ROADS_PATH = os.path.join(BASE_DIR, "roads.json")
OUT_PATH = os.path.join(BASE_DIR, "artifacts", "edges.json")
os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)


def to_local(lat, lon):
    x = (lon - CENTER_LON) * 111320.0 * math.cos(math.radians(CENTER_LAT))
    y = (lat - CENTER_LAT) * 110574.0
    return x, y


def load_buildings():
    with open(BUILDINGS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    buildings = []
    for el in data.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el:
            continue
        coords = [to_local(pt["lat"], pt["lon"]) for pt in el["geometry"]]
        if len(coords) < 4:
            continue
        poly = Polygon(coords).buffer(0)
        if poly.is_empty:
            continue
        tags = el.get("tags", {})
        if "height" in tags:
            try:
                h = float(str(tags["height"]).replace("m", "").strip())
            except ValueError:
                h = 9.0
        elif "building:levels" in tags:
            h = float(tags["building:levels"]) * 3.0
        else:
            h = 9.0
        buildings.append((poly, h))
    return buildings


def load_clipped_graph():
    south, west, north, east = BBOX
    x_min, y_min = to_local(south, west)
    x_max, y_max = to_local(north, east)
    clip_box = box(x_min - BUFFER_M, y_min - BUFFER_M, x_max + BUFFER_M, y_max + BUFFER_M)

    with open(ROADS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    nodes = {}
    edges = []
    for el in data.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el or "nodes" not in el:
            continue
        hw = el.get("tags", {}).get("highway", "")
        if hw not in WALKABLE_HIGHWAYS:
            continue

        nids = el["nodes"]
        geom = el["geometry"]
        for i in range(len(nids) - 1):
            lat1, lon1 = geom[i]["lat"], geom[i]["lon"]
            lat2, lon2 = geom[i + 1]["lat"], geom[i + 1]["lon"]
            p1, p2 = to_local(lat1, lon1), to_local(lat2, lon2)
            seg = LineString([p1, p2])

            # Keep segment only if both endpoints are inside zone + 50 m buffer
            if not (clip_box.contains(seg.boundary.geoms[0]) and clip_box.contains(seg.boundary.geoms[1])):
                continue
            if seg.length <= 0.1:
                continue

            u, v = str(nids[i]), str(nids[i + 1])
            nodes[u] = [round(lat1, 6), round(lon1, 6)]
            nodes[v] = [round(lat2, 6), round(lon2, 6)]
            edges.append({"u": u, "v": v, "highway": hw, "len_m": round(seg.length, 2), "line": seg})

    return nodes, edges


def dijkstra(adj, start, goal, slot_idx, shade_weight):
    pq = [(0.0, start, [start])]
    dist = {start: 0.0}
    while pq:
        cost, u, path = heapq.heappop(pq)
        if u == goal:
            return path
        if cost > dist.get(u, float("inf")):
            continue
        for v, len_m, shade_arr in adj[u]:
            w = len_m * (1.0 + shade_weight * (shade_arr[slot_idx] / 100.0))
            nc = cost + w
            if nc < dist.get(v, float("inf")):
                dist[v] = nc
                heapq.heappush(pq, (nc, v, path + [v]))
    return None


def route_stats(path, edge_lookup, slot_idx):
    total_len = 0.0
    shaded_len = 0.0
    for i in range(len(path) - 1):
        key = tuple(sorted((path[i], path[i + 1])))
        len_m, shade_arr = edge_lookup[key]
        total_len += len_m
        shaded_len += len_m * (shade_arr[slot_idx] / 100.0)
    pct_sun = ((total_len - shaded_len) / total_len * 100.0) if total_len else 0.0
    return total_len, pct_sun


def main():
    buildings = load_buildings()
    nodes, edges = load_clipped_graph()
    total_km = sum(e["len_m"] for e in edges) / 1000.0
    print(f"Clipped graph: {len(buildings)} buildings, {len(nodes)} nodes, {len(edges)} edges ({total_km:.2f} km)")

    if not edges:
        print("ERROR: No edges left after clipping! Re-pull roads.json from Overpass with footpaths.")
        return

    start = dt.datetime.combine(DATE, dt.time(8, 0))
    slots = []
    edge_shades = [[] for _ in edges]

    for i in range(35):
        ist_dt = start + dt.timedelta(minutes=15 * i)
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
        slots.append(ist_dt.strftime("%H:%M"))
        elev, az = solar_position(CENTER_LAT, CENTER_LON, utc_dt)

        shadows = None
        if elev >= 8.0:
            raw = [
                shadow_of(p, h, elev, az)
                for p, h in buildings
                if h / math.tan(math.radians(elev)) <= 120.0
            ]
            raw = [s for s in raw if s and not s.is_empty]
            if raw:
                shadows = unary_union(raw)

        for idx, e in enumerate(edges):
            if shadows is None:
                edge_shades[idx].append(0)
            else:
                sf = shade_fraction(e["line"], shadows)
                edge_shades[idx].append(round(sf * 100))

    # Stats
    ever_shaded = sum(1 for arr in edge_shades if any(s > 0 for s in arr))
    avg_shade = sum(sum(arr) for arr in edge_shades) / (len(edge_shades) * 35)
    print(f"Edges ever shaded: {ever_shaded}/{len(edges)} | Avg shade across all slots: {avg_shade:.1f}%")

    # Connected components
    adj = {n: [] for n in nodes}
    edge_lookup = {}
    for idx, e in enumerate(edges):
        u, v, lm, sh = e["u"], e["v"], e["len_m"], edge_shades[idx]
        adj[u].append((v, lm, sh))
        adj[v].append((u, lm, sh))
        edge_lookup[tuple(sorted((u, v)))] = (lm, sh)

    seen = set()
    comps = []
    for n in nodes:
        if n not in seen:
            st = [n]
            seen.add(n)
            comp = []
            while st:
                u = st.pop()
                comp.append(u)
                for v, _, _ in adj[u]:
                    if v not in seen:
                        seen.add(v)
                        st.append(v)
            comps.append(comp)
    comps.sort(key=len, reverse=True)
    print(f"Connected components: {len(comps)} | Sizes: {[len(c) for c in comps]}")

    # Search for >= 3 start/end pairs where shortest vs sunniest route differ (at 09:00 slot index 4)
    slot_idx = 4  # 09:00 IST
    main_comp = comps[0]
    found = []
    for i in range(len(main_comp)):
        for j in range(i + 1, len(main_comp)):
            s, g = main_comp[i], main_comp[j]
            p_short = dijkstra(adj, s, g, slot_idx, 0.0)
            p_sunny = dijkstra(adj, s, g, slot_idx, 2.5)
            if p_short and p_sunny and p_short != p_sunny:
                l_sh, sun_sh = route_stats(p_short, edge_lookup, slot_idx)
                l_su, sun_su = route_stats(p_sunny, edge_lookup, slot_idx)
                diff = sun_su - sun_sh
                if diff > 1.0:
                    found.append((diff, s, g, l_sh, sun_sh, l_su, sun_su))
    found.sort(reverse=True)
    print(f"\nContrasting route pairs at {slots[slot_idx]} IST (found {len(found)}):")
    for diff, s, g, l_sh, sun_sh, l_su, sun_su in found[:3]:
        print(f"  {s} -> {g}: shortest={l_sh:.0f}m ({sun_sh:.1f}% sun) | sunniest={l_su:.0f}m ({sun_su:.1f}% sun) | +{diff:.1f}% sun")

    south, west, north, east = BBOX


    out = {
        "zone": "amrita_amaravati",
        "center": [CENTER_LAT, CENTER_LON],
        "bbox_buffered": [round(south, 5), round(west, 5), round(north, 5), round(east, 5), BUFFER_M],
        "slots": slots,
        "nodes": nodes,
        "edges": [
            {"u": e["u"], "v": e["v"], "len_m": e["len_m"], "highway": e["highway"], "shade": edge_shades[idx]}
            for idx, e in enumerate(edges)
        ],
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f)
    print(f"\nWrote {OUT_PATH} ({os.path.getsize(OUT_PATH) / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
