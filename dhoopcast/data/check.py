import argparse
import csv
import datetime as dt
import json
import math
import os
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from sun import solar_position
from shadow import shadow_of

CENTER_LAT = 16.45815
CENTER_LON = 80.53430

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUILDINGS_PATH = os.path.join(BASE_DIR, "buildings.json")
OVERRIDES_PATH = os.path.join(BASE_DIR, "height_overrides.csv")
RESULTS_PATH = os.path.join(BASE_DIR, "..", "results", "accuracy.json")
os.makedirs(os.path.dirname(RESULTS_PATH), exist_ok=True)


def to_local(lat, lon):
    x = (lon - CENTER_LON) * 111320.0 * math.cos(math.radians(CENTER_LAT))
    y = (lat - CENTER_LAT) * 110574.0
    return x, y


def load_overrides():
    overrides = {}
    if not os.path.exists(OVERRIDES_PATH):
        return overrides
    with open(OVERRIDES_PATH, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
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
        if "height" in tags:
            try:
                h = float(str(tags["height"]).replace("m", "").strip())
            except ValueError:
                h = 9.0
        elif wid in overrides:
            h = overrides[wid]
        elif "building:levels" in tags:
            h = float(tags["building:levels"]) * 3.0
        else:
            h = 9.0
        buildings.append((poly, h))
    return buildings


def nearest_15min(hhmm):
    h, m = map(int, hhmm.strip().split(":"))
    total = h * 60 + m
    rounded = int(round(total / 15.0) * 15)
    return rounded // 60, rounded % 60


def main():
    parser = argparse.ArgumentParser(description="Evaluate DhoopCast against field.csv")
    parser.add_argument("--csv", required=True, help="Path to field.csv")
    parser.add_argument("--date", default="2026-12-18", help="Measurement date YYYY-MM-DD")
    args = parser.parse_args()

    date_obj = dt.date.fromisoformat(args.date)
    buildings = load_buildings()
    shadow_cache = {}

    def get_shadow_union(slot_h, slot_m):
        key = (slot_h, slot_m)
        if key in shadow_cache:
            return shadow_cache[key]
        ist_dt = dt.datetime.combine(date_obj, dt.time(slot_h, slot_m))
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
        elev, az = solar_position(CENTER_LAT, CENTER_LON, utc_dt)
        if elev < 8.0:
            shadow_cache[key] = (elev, None)
            return shadow_cache[key]
        raw = [
            shadow_of(p, h, elev, az)
            for p, h in buildings
            if h / math.tan(math.radians(elev)) <= 120.0
        ]
        raw = [s for s in raw if s and not s.is_empty]
        merged = unary_union(raw) if raw else None
        shadow_cache[key] = (elev, merged)
        return shadow_cache[key]

    rows_evaluated = 0
    correct_all = 0
    rows_no_tree = 0
    correct_no_tree = 0
    failures = []

    with open(args.csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            obs = str(row.get("observed", "")).strip().lower()
            if obs not in ("sun", "shade", "partial"):
                continue

            lat = float(row["lat"])
            lon = float(row["lon"])
            slot_h, slot_m = nearest_15min(row["time"])
            note = str(row.get("note", "")).strip().lower()
            is_tree = "tree" in note

            elev, shadows = get_shadow_union(slot_h, slot_m)
            pt = Point(to_local(lat, lon))
            in_shade = (elev < 8.0) or (shadows is not None and shadows.contains(pt))
            predicted = "shade" if in_shade else "sun"

            is_correct = (obs == predicted)
            rows_evaluated += 1
            if is_correct:
                correct_all += 1
            if not is_tree:
                rows_no_tree += 1
                if is_correct:
                    correct_no_tree += 1

            if not is_correct:
                failures.append({
                    "id": row.get("id", ""),
                    "time": row.get("time", ""),
                    "slot_used": f"{slot_h:02d}:{slot_m:02d}",
                    "observed": obs,
                    "predicted": predicted,
                    "note": row.get("note", ""),
                })

    out = {
        "zone": "amrita_amaravati",
        "date": args.date,
        "total_evaluated": rows_evaluated,
        "correct_overall": correct_all,
        "accuracy_overall_pct": round(correct_all / rows_evaluated * 100, 1) if rows_evaluated else 0.0,
        "total_excluding_trees": rows_no_tree,
        "correct_excluding_trees": correct_no_tree,
        "accuracy_excluding_trees_pct": round(correct_no_tree / rows_no_tree * 100, 1) if rows_no_tree else 0.0,
        "failures": failures,
    }
    with open(RESULTS_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    print(f"Overall: {correct_all}/{rows_evaluated} ({out['accuracy_overall_pct']}%)")
    print(f"Excl. trees: {correct_no_tree}/{rows_no_tree} ({out['accuracy_excluding_trees_pct']}%)")
    print(f"Wrote {RESULTS_PATH} ({len(failures)} failures)")


if __name__ == "__main__":
    main()
