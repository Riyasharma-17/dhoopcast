import datetime as dt
import json
import math
import os
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from sun import solar_position
from shadow import shadow_of, shade_fraction

CENTER_LAT = 16.45815
CENTER_LON = 80.53430
DATE = dt.date(2026, 12, 21)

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


def load_graph():
    with open(ROADS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    nodes = {}      # node_id -> [lat, lon]
    edges = []      # {u, v, len_m, line}
    for el in data.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el or "nodes" not in el:
            continue
        nids = el["nodes"]
        geom = el["geometry"]
        for i in range(len(nids) - 1):
            u, v = str(nids[i]), str(nids[i + 1])
            lat1, lon1 = geom[i]["lat"], geom[i]["lon"]
            lat2, lon2 = geom[i + 1]["lat"], geom[i + 1]["lon"]
            nodes[u] = [round(lat1, 6), round(lon1, 6)]
            nodes[v] = [round(lat2, 6), round(lon2, 6)]
            p1, p2 = to_local(lat1, lon1), to_local(lat2, lon2)
            seg = LineString([p1, p2])
            if seg.length > 0.1:
                edges.append({"u": u, "v": v, "len_m": round(seg.length, 2), "line": seg})
    return nodes, edges


def main():
    buildings = load_buildings()
    nodes, edges = load_graph()
    print(f"Loaded {len(buildings)} buildings, {len(nodes)} nodes, {len(edges)} edges")

    start = dt.datetime.combine(DATE, dt.time(8, 0))
    slots = []
    edge_shades = [[] for _ in edges]

    for i in range(35):
        ist_dt = start + dt.timedelta(minutes=15 * i)
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
        slot_str = ist_dt.strftime("%H:%M")
        slots.append(slot_str)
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

    out = {
        "zone": "amrita_amaravati",
        "center": [CENTER_LAT, CENTER_LON],
        "slots": slots,
        "nodes": nodes,
        "edges": [
            {"u": e["u"], "v": e["v"], "len_m": e["len_m"], "shade": edge_shades[idx]}
            for idx, e in enumerate(edges)
        ],
    }

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f)
    size_kb = os.path.getsize(OUT_PATH) / 1024
    print(f"Wrote {OUT_PATH} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
