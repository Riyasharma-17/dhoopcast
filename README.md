# DhoopCast

Where is the winter sun on my street, which path keeps me in it, and when will it reach my bench?

Built for Winter Hacks 2026 (WeMakeDevs x AWS Builder Center).

**Video:** _TODO_  |  **Live demo:** _TODO_

## What it does
1. Shadow map with a time slider (08:00-16:30)
2. Sunlit route vs shortest route
3. Spot sun-window plus email alert (SNS)

## Architecture
_TODO: diagram_ (Amplify, API Gateway, Lambda, S3, DynamoDB, EventBridge, SNS)

## Reproduce
_TODO: `python data/build_zone.py ...` and `sam deploy`_

## Accuracy
_TODO: field check results from results/accuracy.json_

## Limits
Models buildings only (no trees or awnings). Some heights are assumed (shown hatched). One zone, winter model.

## Credits
- Map data (c) OpenStreetMap contributors, ODbL
- Weather: Open-Meteo.com (CC BY 4.0)
- Leaflet (BSD-2), shapely, numpy
- Solar position: NOAA solar equations, own implementation

## AI tools used
_TODO: list every AI coding tool used_

## Team
_TODO_
