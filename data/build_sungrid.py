import datetime as dt
import json
import math
import os
import struct
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from sun import solar_position
from shadow import shadow_of

# Locked hero zone: Amrita Vishwa Vidyapeetham, Amaravati
CENTER_LAT = 16.45815
CENTER_LON = 80.53430
BBOX = (16.4559, 80.5318, 16.4604, 80.5368)  # south, west, north, east
DATE = dt.date(2026, 12, 21)
CELL_SIZE_M = 2.0

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BUILDINGS_PATH = os.path.join(BASE_DIR, "buildings.json")
OUT_PATH = os.path.join(BASE_DIR, "artifacts", "sungrid.bin")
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


def main():
    buildings = load_buildings()
    bldg_union = unary_union([p for p, _ in buildings]) if buildings else None

    south, west, north, east = BBOX
    x_min, y_min = to_local(south, west)
    x_max, y_max = to_local(north, east)

    nx = int(math.ceil((x_max - x_min) / CELL_SIZE_M))
    ny = int(math.ceil((y_max - y_min) / CELL_SIZE_M))
    n_cells = nx * ny

    start = dt.datetime.combine(DATE, dt.time(8, 0))
    slots = [(start + dt.timedelta(minutes=15 * i)).strftime("%H:%M") for i in range(35)]
    n_slots = len(slots)

    print(f"Grid: {nx} x {ny} = {n_cells} cells ({CELL_SIZE_M} m) x {n_slots} slots")

    # Precompute cell centres and mark cells inside buildings as never sunlit
    points = []
    inside_bldg = []
    for iy in range(ny):
        cy = y_min + (iy + 0.5) * CELL_SIZE_M
        for ix in range(nx):
            cx = x_min + (ix + 0.5) * CELL_SIZE_M
            pt = Point(cx, cy)
            points.append(pt)
            inside_bldg.append(bldg_union.contains(pt) if bldg_union else False)

    # Bit-pack: 1 bit per (slot, cell) -> row-major by slot then cell index
    total_bits = n_slots * n_cells
    buf = bytearray((total_bits + 7) // 8)

    for s_idx in range(n_slots):
        ist_dt = start + dt.timedelta(minutes=15 * s_idx)
        utc_dt = ist_dt - dt.timedelta(hours=5, minutes=30)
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

        base_bit = s_idx * n_cells
        sunlit_count = 0
        for c_idx, pt in enumerate(points):
            if inside_bldg[c_idx]:
                sunlit = False
            elif elev < 8.0:
                sunlit = False
            elif shadows is not None and shadows.contains(pt):
                sunlit = False
            else:
                sunlit = True
                sunlit_count += 1

            if sunlit:
                bit_pos = base_bit + c_idx
                buf[bit_pos >> 3] |= 1 << (bit_pos & 7)

        if s_idx % 8 == 0 or s_idx == n_slots - 1:
            pct = sunlit_count / max(1, n_cells) * 100.0
            print(f"  Slot {slots[s_idx]}: elev={elev:.1f}° | {pct:.1f}% sunlit")

    header = {
        "zone": "amrita_amaravati",
        "center": [CENTER_LAT, CENTER_LON],
        "origin_m": [round(x_min, 3), round(y_min, 3)],
        "cell_size_m": CELL_SIZE_M,
        "nx": nx,
        "ny": ny,
        "slots": slots,
    }
    header_bytes = json.dumps(header).encode("utf-8")

    # Binary format: [4-byte uint32 little-endian header length][UTF-8 JSON header][bit-packed data]
    with open(OUT_PATH, "wb") as f:
        f.write(struct.pack("<I", len(header_bytes)))
        f.write(header_bytes)
        f.write(buf)

    size_kb = os.path.getsize(OUT_PATH) / 1024.0
    print(f"Wrote {OUT_PATH} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
