import argparse
import csv
import datetime as dt
import json
import math
import os
import struct
import urllib.parse
import urllib.request
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from sun import solar_position
from shadow import shadow_of, shade_fraction

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BBOX = "16.4559,80.5318,16.4604,80.5368"  # south,west,north,east (Amrita Amaravati)
DEFAULT_DATE = "2026-12-21"
CELL_SIZE_M = 2.0


def parse_bbox(bbox_str):
    parts = [float(x.strip()) for x in bbox_str.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be 'south,west,north,east'")
    return tuple(parts)


def fetch_overpass(query, out_path):
    url = "https://overpass-api.de/api/interpreter"
    data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "DhoopCast/1.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read().decode("utf-8")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(raw)
    return json.loads(raw)


def load_json_or_fetch(path, query, fetch):
    if fetch or not os.path.exists(path):
        print(f"Fetching from Overpass -> {os.path.basename(path)} ...")
        return fetch_overpass(query, path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="Build all DhoopCast artifacts for a zone.")
    parser.add_argument("--bbox", default=DEFAULT_BBOX, help="south,west,north,east")
    parser.add_argument("--date", default=DEFAULT_DATE, help="YYYY-MM-DD (default: 2026-12-21)")
    parser.add_argument("--zone", default="amrita_amaravati", help="Zone name label")
    parser.add_argument("--fetch", action="store_true", help="Re-fetch buildings & roads from Overpass")
    args = parser.parse_args()

    south, west, north, east = parse_bbox(args.bbox)
    center_lat = (south + north) / 2.0
    center_lon = (west + east) / 2.0
    date_obj = dt.date.fromisoformat(args.date)

    out_shadows = os.path.join(BASE_DIR, "..", "web", "shadows")
    out_artifacts = os.path.join(BASE_DIR, "artifacts")
    out_results = os.path.join(BASE_DIR, "..", "results")
    for d in (out_shadows, out_artifacts, out_results):
        os.makedirs(d, exist_ok=True)

    def to_local(lat, lon):
        x = (lon - center_lon) * 111320.0 * math.cos(math.radians(center_lat))
        y = (lat - center_lat) * 110574.0
        return x, y

    def to_latlon(x, y):
        lat = center_lat + y / 110574.0
        lon = center_lon + x / (111320.0 * math.cos(math.radians(center_lat)))
        return round(lon, 6), round(lat, 6)

    def geom_to_geojson(geom):
        if geom.is_empty:
            return None
        s = geom.simplify(0.5, preserve_topology=True)
        if s.geom_type == "Polygon":
            return {"type": "Polygon", "coordinates": [[to_latlon(x, y) for x, y in s.exterior.coords]]}
        if s.geom_type == "MultiPolygon":
            return {"type": "MultiPolygon", "coordinates": [[[to_latlon(x, y) for x, y in p.exterior.coords]] for p in s.geoms]}
        return None

    # 1. Load buildings & overrides
    b_query = f'[out:json][timeout:60];(way["building"]({south},{west},{north},{east}););out body geom;'
    r_query = f'[out:json][timeout:60];(way["highway"]({south},{west},{north},{east}););out body geom;'
    b_data = load_json_or_fetch(os.path.join(BASE_DIR, "buildings.json"), b_query, args.fetch)
    r_data = load_json_or_fetch(os.path.join(BASE_DIR, "roads.json"), r_query, args.fetch)

    overrides = {}
    ov_path = os.path.join(BASE_DIR, "height_overrides.csv")
    if os.path.exists(ov_path):
        with open(ov_path, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                wid, hv = str(row.get("id", "")).strip(), str(row.get("height_m", "")).strip()
                if wid and hv:
                    try:
                        overrides[wid] = float(hv)
                    except ValueError:
                        pass

    buildings = []
    counts = {"measured": 0, "surveyed": 0, "estimated": 0, "assumed": 0}
    for el in b_data.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el:
            continue
        coords = [to_local(pt["lat"], pt["lon"]) for pt in el["geometry"]]
        if len(coords) < 4:
            continue
        poly = Polygon(coords).buffer(0)
        if poly.is_empty:
            continue
        wid = str(el["id"])
        tags = el.get("tags", {})
        if "height" in tags:
            try:
                h, hc = float(str(tags["height"]).replace("m", "").strip()), "measured"
            except ValueError:
                h, hc = 9.0, "assumed"
        elif wid in overrides:
            h, hc = overrides[wid], "surveyed"
        elif "building:levels" in tags:
            h, hc = float(tags["building:levels"]) * 3.0, "estimated"
        else:
            h, hc = 9.0, "assumed"
        counts[hc] += 1
        buildings.append((wid, poly, h, hc))

    total_b = len(buildings)
    with open(os.path.join(out_results, "height_stats.json"), "w", encoding="utf-8") as f:
        json.dump({
            "zone": args.zone,
            "total_buildings": total_b,
            "counts": counts,
            "percentages": {k: round((v / total_b * 100.0) if total_b else 0.0, 1) for k, v in counts.items()},
        }, f, indent=2)

    # 2. Load road graph
    nodes, edges = {}, []
    for el in r_data.get("elements", []):
        if el.get("type") != "way" or "geometry" not in el or "nodes" not in el:
            continue
        nids, geom = el["nodes"], el["geometry"]
        for i in range(len(nids) - 1):
            u, v = str(nids[i]), str(nids[i + 1])
            nodes[u] = [round(geom[i]["lat"], 6), round(geom[i]["lon"], 6)]
            nodes[v] = [round(geom[i + 1]["lat"], 6), round(geom[i + 1]["lon"], 6)]
            seg = LineString([to_local(geom[i]["lat"], geom[i]["lon"]), to_local(geom[i + 1]["lat"], geom[i + 1]["lon"])])
            if seg.length > 0.1:
                edges.append({"u": u, "v": v, "len_m": round(seg.length, 2), "line": seg})

    # 3. Prepare 2m sungrid
    bldg_union = unary_union([p for _, p, _, _ in buildings]) if buildings else None
    x_min, y_min = to_local(south, west)
    x_max, y_max = to_local(north, east)
    nx = int(math.ceil((x_max - x_min) / CELL_SIZE_M))
    ny = int(math.ceil((y_max - y_min) / CELL_SIZE_M))
    n_cells = nx * ny
    points, inside_bldg = [], []
    for iy in range(ny):
        cy = y_min + (iy + 0.5) * CELL_SIZE_M
        for ix in range(nx):
            pt = Point(x_min + (ix + 0.5) * CELL_SIZE_M, cy)
            points.append(pt)
            inside_bldg.append(bldg_union.contains(pt) if bldg_union else False)

    start = dt.datetime.combine(date_obj, dt.time(8, 0))
    slots = []
    edge_shades = [[] for _ in edges]
    buf = bytearray((35 * n_cells + 7) // 8)

    print(f"Building zone '{args.zone}' ({args.date}): {total_b} buildings, {len(nodes)} nodes, {len(edges)} edges, {nx}x{ny} grid")

    for s_idx in range(35):
        ist_dt = start + dt.timedelta(minutes=15 * s_idx)
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
        slot_str = ist_dt.strftime("%H:%M")
        slots.append(slot_str)
        elev, az = solar_position(center_lat, center_lon, utc_dt)

        features = []
        raw_shadows = []
        if elev >= 8.0:
            for wid, poly, h, hc in buildings:
                if h / math.tan(math.radians(elev)) > 120.0:
                    continue
                sh = shadow_of(poly, h, elev, az)
                if sh and not sh.is_empty:
                    raw_shadows.append(sh)
                    gj = geom_to_geojson(sh)
                    if gj:
                        features.append({
                            "type": "Feature",
                            "properties": {
                                "id": wid,
                                "slot": slot_str,
                                "elevation": round(elev, 1),
                                "azimuth": round(az, 1),
                                "height_m": round(h, 1),
                                "height_class": hc,
                            },
                            "geometry": gj,
                        })

        with open(os.path.join(out_shadows, f"shadows_{ist_dt.strftime('%H%M')}.geojson"), "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": features}, f)

        merged = unary_union(raw_shadows) if raw_shadows else None
        for idx, e in enumerate(edges):
            edge_shades[idx].append(0 if merged is None else round(shade_fraction(e["line"], merged) * 100))

        base_bit = s_idx * n_cells
        for c_idx, pt in enumerate(points):
            if not inside_bldg[c_idx] and elev >= 8.0 and (merged is None or not merged.contains(pt)):
                bp = base_bit + c_idx
                buf[bp >> 3] |= 1 << (bp & 7)

    # 4. Write edges.json & sungrid.bin
    with open(os.path.join(out_artifacts, "edges.json"), "w", encoding="utf-8") as f:
        json.dump({
            "zone": args.zone,
            "center": [round(center_lat, 5), round(center_lon, 5)],
            "slots": slots,
            "nodes": nodes,
            "edges": [{"u": e["u"], "v": e["v"], "len_m": e["len_m"], "shade": edge_shades[i]} for i, e in enumerate(edges)],
        }, f)

    header = json.dumps({
        "zone": args.zone,
        "center": [round(center_lat, 5), round(center_lon, 5)],
        "origin_m": [round(x_min, 3), round(y_min, 3)],
        "cell_size_m": CELL_SIZE_M,
        "nx": nx,
        "ny": ny,
        "slots": slots,
    }).encode("utf-8")
    with open(os.path.join(out_artifacts, "sungrid.bin"), "wb") as f:
        f.write(struct.pack("<I", len(header)))
        f.write(header)
        f.write(buf)

    print("Done! Regenerated 35 shadows, height_stats.json, edges.json, and sungrid.bin.")


if __name__ == "__main__":
    main()
