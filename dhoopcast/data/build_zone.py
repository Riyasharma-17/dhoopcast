import csv
import datetime as dt
import json
import math
import os
from shapely.geometry import Polygon

from sun import solar_position
from shadow import shadow_of

# Locked hero zone: Amrita Vishwa Vidyapeetham, Amaravati
CENTER_LAT = 16.45815
CENTER_LON = 80.53430
DATE = dt.date(2026, 12, 21)  # Winter solstice model

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUILDINGS_PATH = os.path.join(BASE_DIR, "buildings.json")
OVERRIDES_PATH = os.path.join(BASE_DIR, "height_overrides.csv")
OUT_DIR = os.path.join(BASE_DIR, "..", "web", "shadows")
RESULTS_DIR = os.path.join(BASE_DIR, "..", "results")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)


def to_local(lat, lon):
    x = (lon - CENTER_LON) * 111320.0 * math.cos(math.radians(CENTER_LAT))
    y = (lat - CENTER_LAT) * 110574.0
    return x, y


def to_latlon(x, y):
    lat = CENTER_LAT + y / 110574.0
    lon = CENTER_LON + x / (111320.0 * math.cos(math.radians(CENTER_LAT)))
    return round(lon, 6), round(lat, 6)  # GeoJSON order: [lon, lat]


def load_overrides():
    overrides = {}
    if not os.path.exists(OVERRIDES_PATH):
        return overrides
    with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            wid = str(row.get("id", "")).strip()
            h_val = str(row.get("height_m", "")).strip()
            if wid and h_val:
                try:
                    overrides[wid] = float(h_val)
                except ValueError:
                    pass
    return overrides


def load_buildings():
    overrides = load_overrides()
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

        wid = str(el["id"])
        tags = el.get("tags", {})

        # Priority ladder from blueprint
        if "height" in tags:
            try:
                height_m = float(str(tags["height"]).replace("m", "").strip())
                h_class = "measured"
            except ValueError:
                height_m, h_class = 9.0, "assumed"
        elif wid in overrides:
            height_m = overrides[wid]
            h_class = "surveyed"
        elif "building:levels" in tags:
            height_m = float(tags["building:levels"]) * 3.0
            h_class = "estimated"
        else:
            height_m, h_class = 9.0, "assumed"

        buildings.append((wid, poly, height_m, h_class))
    return buildings


def geom_to_geojson_coords(geom):
    if geom.is_empty:
        return None
    simplified = geom.simplify(0.5, preserve_topology=True)
    if simplified.geom_type == "Polygon":
        ext = [to_latlon(x, y) for x, y in simplified.exterior.coords]
        return {"type": "Polygon", "coordinates": [ext]}
    if simplified.geom_type == "MultiPolygon":
        polys = []
        for p in simplified.geoms:
            ext = [to_latlon(x, y) for x, y in p.exterior.coords]
            polys.append([ext])
        return {"type": "MultiPolygon", "coordinates": polys}
    return None


def main():
    buildings = load_buildings()
    total = len(buildings)
    print(f"Loaded {total} buildings from buildings.json")

    # Write results/height_stats.json
    counts = {"measured": 0, "surveyed": 0, "estimated": 0, "assumed": 0}
    for _, _, _, h_class in buildings:
        counts[h_class] += 1

    stats = {
        "zone": "amrita_amaravati",
        "total_buildings": total,
        "counts": counts,
        "percentages": {
            k: round((v / total * 100.0) if total else 0.0, 1)
            for k, v in counts.items()
        },
    }
    stats_path = os.path.join(RESULTS_DIR, "height_stats.json")
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)
    print(f"Wrote {stats_path}: {stats['percentages']}")

    # Generate 35 slots from 08:00 to 16:30 IST every 15 minutes
    start = dt.datetime.combine(DATE, dt.time(8, 0))
    for i in range(35):
        ist_dt = start + dt.timedelta(minutes=15 * i)
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
        slot_label = ist_dt.strftime("%H%M")
        elev, az = solar_position(CENTER_LAT, CENTER_LON, utc_dt)

        features = []
        if elev >= 8.0:
            for wid, poly, h, h_class in buildings:
                if h / math.tan(math.radians(elev)) > 120.0:
                    continue
                s = shadow_of(poly, h, elev, az)
                if s and not s.is_empty:
                    gj_geom = geom_to_geojson_coords(s)
                    if gj_geom:
                        features.append({
                            "type": "Feature",
                            "properties": {
                                "id": wid,
                                "slot": ist_dt.strftime("%H:%M"),
                                "elevation": round(elev, 1),
                                "azimuth": round(az, 1),
                                "height_m": round(h, 1),
                                "height_class": h_class,
                            },
                            "geometry": gj_geom,
                        })

        out_path = os.path.join(OUT_DIR, f"shadows_{slot_label}.geojson")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": features}, f)

    print("Regenerated all 35 shadow GeoJSON files with height_class!")


if __name__ == "__main__":
    main()
