# DhoopCast

**Where is the winter sun on my street, which path keeps me in it, and when will it reach my bench?**

Built for Winter Hacks 2026 (WeMakeDevs x AWS Builder Center).

**Video:** <PASTE YOUTUBE LINK> | **Live demo:** https://dhoopcast.amplify.app/

![screenshot](docs/screenshot.png)  <!-- add a screenshot at docs/screenshot.png, or delete this line -->

## The problem
A weather app says "Sunny, 14°C", but the lane you walk through can sit in a building's shadow for hours. DhoopCast is built around one person: an older relative planning a morning walk who wants a path and a bench that are actually in the sun.

## What it does
1. **Shadow map with a time slider** (08:00 to 16:30, every 15 minutes) for one real campus zone. Shadows with an assumed building height are drawn dashed.
2. **Sunlit route vs shortest route.** Pick a start and an end. The app returns both routes with real length, walking time (assumes 1.1 m/s) and percent in direct sun. If the shortest route is already about as sunny, it says so. The sunny route is capped at 40% longer than the shortest.
   - Example from `results/route_demo_pairs.json` (09:00): shortest 304.6 m, 57.3% sun; sunniest 398.8 m, 100% sun.
3. **Spot sun-window + email alert.** Tap a spot to see when direct sun reaches it. "Alert me" sends an email 15 minutes before the first sun (confirm the SNS subscription once).
4. A big-text mode for older users.

## How it works
Heavy geometry runs **offline once**. AWS only looks things up at runtime.

```mermaid
flowchart LR
  OSM[OpenStreetMap buildings + paths] --> BZ[build_zone.py<br/>sun position, shadows,<br/>edge shade, sun grid]
  BZ -->|shadows geojson| S3[(S3)]
  BZ -->|edges.json, sungrid.bin| S3
  U[Browser<br/>Amplify static site] -->|shadows| S3
  U -->|POST /route, GET /spot, POST /subscribe| APIGW[API Gateway]
  APIGW --> LR[Lambda: route]
  APIGW --> LS[Lambda: spot + subscribe]
  LR --> S3
  LS --> S3
  LS --> DDB[(DynamoDB: Subscriptions)]
  LS --> SNS[SNS topic, email]
  EB[EventBridge rate 5 min] --> LN[Lambda: notifier]
  LN --> DDB
  LN --> OM[Open-Meteo fog / cloud note]
  LN --> SNS
  SNS --> MAIL[User's inbox]
```

| AWS service | Job |
|---|---|
| Amplify | Hosts the static web app |
| S3 | Shadow GeoJSON, `edges.json` (street graph + shade per time slot), `sungrid.bin` (sun/shade bit grid) |
| API Gateway (HTTP API) + Lambda (Python 3.12) | `/route` (shade-weighted Dijkstra), `/spot` (sun windows), `/subscribe` |
| DynamoDB | Subscriptions (email, spot, first-sun time, last notified) |
| EventBridge | Runs the notifier every 5 minutes |
| SNS | Emails the 15-minute heads-up |

**Model.** Sun position from the NOAA solar equations (own implementation, `data/sun.py`). A building's shadow is its footprint united with the swept quad of each footprint edge, with length `h / tan(elevation)` (`data/shadow.py`). Street edges store the percent of their length in shadow per 15-minute slot, and routing minimises `length x (1 + w x shade)`. The sun grid is 2 m cells x 35 slots. Formats are in `docs/DATA_FORMAT.md`.

## Data
- Zone: Amrita Amaravati campus area (about 16.458 N, 80.534 E), 58 buildings and footpaths from OpenStreetMap.
- **Building heights are mostly assumed:** 0 measured, 0 surveyed, 5 estimated from OSM levels (8.6%), 53 on the 9 m default (91.4%). See `results/height_stats.json`.
- One date is modelled (21 Dec, the winter solstice) and used for all days; solar geometry changes slowly in winter.

## Accuracy (field check, honest version)
We checked 30 marked points on campus on 19 Dec 2026, between 11:39 and 13:38 IST (`data/field.csv`, `results/accuracy.json`). Each point was compared with the model for the nearest 15-minute slot.

| | Model said sun | Model said shade |
|---|---|---|
| **Observed sun (23)** | 23 | 0 |
| **Observed shade (7)** | 7 | 0 |

- `check.py` reports 23/30 (76.7%), or 23/27 (85.2%) excluding the 3 tree points. **A model that always says "sun" would score exactly the same,** so these numbers show no skill by themselves.
- The model predicted sun at all 30 points and missed all 7 shade points. In every case the shade came from something the model does not include: 3 trees (P02, P22, P23) and 4 portico, shed, gate or loading-bay roofs (P01, P06, P13, P24; P13 and P24 may also be buildings missing from OpenStreetMap). See `results/failure_analysis.md`.
- This round was at midday, when the sun is high and building shadows are short, so it did **not** test the model's building shadows. A morning test of points the model predicts to be in shadow is still needed. We treat that as future work, not a result.
- In this zone about 97% of grid cells are sunlit at any slot (from `sungrid.bin`), so the biggest gains are near the few taller buildings.

## Limits
- Models **buildings only**: no trees, awnings, sheds, walls or hills.
- Most building heights are assumed, so shadow lengths are approximate.
- One zone, one modelled date (21 Dec), walking time at a fixed 1.1 m/s.
- Email only (SMS to Indian numbers needs DLT registration). A new subscriber must click the SNS confirmation link once.
- The route gain is large only for some start/end pairs. The app says so when the shortest route is already about as sunny.

## Reproduce
```bash
pip install -r requirements.txt
# rebuild every artifact for a zone (add --fetch to re-pull OpenStreetMap)
python data/build_zone.py --bbox <south,west,north,east> --date 2026-12-21 --zone my_zone
# score the model against field readings
python data/check.py --csv data/field.csv --date 2026-12-19
```
The four Lambda handlers are in `backend/` (`route`, `spot`, `subscribe`, `notifier`). We deployed them from the AWS console (Python 3.12). Environment: `DATA_BUCKET`, `TABLE`, `TOPIC_ARN`. `backend/template.yaml` is only a stub. Local web test: `cd web && python -m http.server 8000`.

## Credits and licences
- Map data and tiles: (c) OpenStreetMap contributors, ODbL
- Weather note: Open-Meteo.com (CC BY 4.0)
- Leaflet (BSD-2), shapely and numpy (BSD)
- Solar equations: NOAA Global Monitoring Laboratory. Our code is original.
- Code licence: MIT (see `LICENSE`)

## AI tools used
- **Claude (Anthropic):** project planning and the build blueprint, starter repo, a first version of the web page, the `route`, `spot`/`subscribe` and `notifier` Lambda code, and review of the data and field results. The team ran, tested, changed and deployed it.
- <ADD ANY OTHER AI TOOLS THE TEAM USED, e.g. an AI IDE>

## Team
- Riya Sharma: data pipeline and AWS backend
- Harika Reddy: field validation
- Sai Bhavya Dannana: frontend
- <FOURTH TEAMMATE AND ROLE>