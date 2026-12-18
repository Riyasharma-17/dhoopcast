# DhoopCast Data Format Specification

Hero zone: **Amrita Vishwa Vidyapeetham, Amaravati** (Academic Block area)
- **Center (lat, lon):** `16.45815, 80.53430`
- **Bounding box (S, W, N, E):** `16.4559, 80.5318, 16.4604, 80.5368`
- **Model date:** `2026-12-21` (winter solstice model)
- **Slots:** 35 slots from `08:00` to `16:30` IST every 15 minutes (`08:00`, `08:15`, ..., `16:30`)

---

## 1. Shadow GeoJSON Files (`web/shadows/`)

- **Filename pattern:** `shadows_HHMM.geojson` (e.g. `shadows_0900.geojson`, `shadows_1200.geojson`, `shadows_1630.geojson`)
- **Total files:** 35 (all `0.8 KB` – `2.2 KB`)
- **Coordinate order:** Standard GeoJSON `[lon, lat]` rounded to 6 decimals
- **Structure:** Standard `FeatureCollection` containing the merged shadow polygon for that slot:

```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "properties": {
        "slot": "09:00",
        "elevation": 29.6,
        "azimuth": 130.1
      },
      "geometry": {
        "type": "MultiPolygon",
        "coordinates": [ ... ]
      }
    }
  ]
}
