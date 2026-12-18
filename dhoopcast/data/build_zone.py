"""OWNER: A. Builds all model artifacts for one zone. See docs blueprint, Appendix A.
Outline only, not implemented yet:
 1. load buildings from data/raw/buildings.json (Overpass), apply height_overrides.csv
 2. for each 15-min slot 08:00-16:30: sun position (sun.py), shadows (shadow.py)
 3. write web/shadows/shadows_HHMM.geojson, data/artifacts/edges.json, sungrid.bin
"""
