# DhoopCast Data Format Specification

Hero zone: **Amrita Vishwa Vidyapeetham, Amaravati** (widened campus + Kuragallu area)
- **Center (lat, lon):** `16.45815, 80.53425`
- **Bounding box (S, W, N, E):** `16.4535, 80.5290, 16.4628, 80.5395`
- **Buildings:** `58` (`0.0%` measured, `0.0%` surveyed, `8.6%` estimated / 5 buildings, `91.4%` assumed / 53 buildings at default `9 m`)
- **Model date:** `2026-12-21` (winter solstice model)
- **Slots:** 35 slots from `08:00` to `16:30` IST every 15 minutes (`08:00`, `08:15`, ..., `16:30`)

---

## 1. Shadow GeoJSON Files (`web/shadows/`)

- **Filename pattern:** `shadows_HHMM.geojson` (e.g. `shadows_0900.geojson`, `shadows_1200.geojson`, `shadows_1630.geojson`)
- **Total files:** 35 (`20.2 KB` – `22.9 KB` each)
- **Coordinate order:** Standard GeoJSON `[lon, lat]` rounded to 6 decimals
- **Structure:** `FeatureCollection` with **one feature per building shadow** (not merged), so the frontend can style `height_class == "assumed"` differently (e.g. hatched). Slots with sun elevation `< 8°` have an empty `features` array; buildings with shadow length `> 120 m` are skipped.

```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "properties": {
        "id": "123456789",
        "slot": "09:00",
        "elevation": 29.6,
        "azimuth": 130.1,
        "height_m": 9.0,
        "height_class": "assumed"
      },
      "geometry": {
        "type": "Polygon",
        "coordinates": [ ... ]
      }
    }
  ]
}
```

### Property reference
- `id`: OSM way ID (string).
- `slot`: Time slot in `"HH:MM"` IST.
- `elevation`, `azimuth`: Sun angles in degrees.
- `height_m`: Extruded building height in metres.
- `height_class`: One of `"measured"`, `"surveyed"`, `"estimated"`, or `"assumed"`.

---

## 2. Routing Graph (`data/artifacts/edges.json`)

- **Size:** `50.5 KB`
- **Counts:** `231` nodes, `244` edges
- **Coordinate order in `nodes`:** `[lat, lon]` (matches Leaflet directly)

### Schema
```json
{
  "zone": "amrita_amaravati",
  "center": [16.45815, 80.53425],
  "slots": ["08:00", "08:15", "...", "16:30"],
  "nodes": {
    "123456789": [16.457315, 80.534024]
  },
  "edges": [
    {
      "u": "123456789",
      "v": "987654321",
      "len_m": 42.15,
      "shade": [0, 0, 18, 45, "... (35 ints, 0 to 100)"]
    }
  ]
}
```

### Field reference
- `slots`: Array of 35 `"HH:MM"` IST strings. To look up a slot index in Lambda: `slot_idx = data["slots"].index(slot_str)`.
- `nodes`: Dictionary mapping OSM node ID (string) → `[lat, lon]`.
- `edges`: Treat as **undirected** in Dijkstra (add both `u -> v` and `v -> u` to the adjacency list):
  - `u`, `v`: Node ID strings matching keys in `nodes`.
  - `len_m`: Segment length in metres (float).
  - `shade`: Array of 35 integers (`0` = fully sunlit, `100` = fully shaded) aligned by index with `slots`.
  - Cost formula: `cost = len_m * (1.0 + w * (shade[slot_idx] / 100.0))` (shortest: `w = 0.0`, sunniest: `w = 2.5`).

---

## 3. Sun Grid (`data/artifacts/sungrid.bin`)

- **Size:** `1234.8 KB`
- **Grid dimensions:** `nx = 561`, `ny = 515` (`288,915` cells total)
- **Cell size:** `2.0 m`
- **Slots:** 35 (`08:00` to `16:30` IST every 15 minutes)

### Binary layout
1. **Bytes `0..3`:** 4-byte unsigned little-endian integer (`struct.unpack("<I", raw[:4])[0]`) giving `header_len`.
2. **Bytes `4 .. 4 + header_len - 1`:** UTF-8 JSON header:

```json
{
  "zone": "amrita_amaravati",
  "center": [16.45815, 80.53425],
  "origin_m": [-561.23, -514.89],
  "cell_size_m": 2.0,
  "nx": 561,
  "ny": 515,
  "slots": ["08:00", "08:15", "...", "16:30"]
}
```

3. **Remaining bytes:** Bit-packed payload (`ceil((35 * nx * ny) / 8)` bytes).

### Bit order & lookup
- **Ordering:** Row-major by slot first, then cell row (`iy`), then cell column (`ix`):
  - `c_idx = iy * nx + ix`
  - `bit_pos = slot_idx * (nx * ny) + c_idx`
- **Bit encoding (LSB-first):**
  - `byte = payload[bit_pos >> 3]`
  - `is_sunlit = bool((byte >> (bit_pos & 7)) & 1)`
  - `1` = direct sun, `0` = shaded (or inside a building footprint, or sun elevation `< 8°`).
- **Lat/lon to grid index (local metres relative to `center`):**
  - `x = (lon - center_lon) * 111320.0 * cos(radians(center_lat))`
  - `y = (lat - center_lat) * 110574.0`
  - `ix = int((x - origin_m[0]) / cell_size_m)`
  - `iy = int((y - origin_m[1]) / cell_size_m)`
