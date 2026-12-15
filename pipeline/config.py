"""Every pinned value of the data pipeline lives here.

Change RELEASE to move to a newer Overture release; everything else is derived.
"""

from __future__ import annotations

from pathlib import Path

# Overture keeps only the last two releases in the public bucket
# (https://docs.overturemaps.org/release-calendar/). Pinned on purpose.
RELEASE = "2026-11-18.0"
SCHEMA_VERSION = "2.0.0"
S3_REGION = "us-west-2"
S3_BASE = f"s3://overturemaps-us-west-2/release/{RELEASE}"
PLACES_GLOB = f"{S3_BASE}/theme=places/type=place/*"
DIVISION_AREAS_GLOB = f"{S3_BASE}/theme=divisions/type=division_area/*"

# San Francisco is a consolidated city-county. Overture has no polygon for the
# locality, so we use the county's *land* area (122 km², no Farallon Islands, no bay).
CITY_NAME = "San Francisco"
CITY_FILTER = {
    "country": "US",
    "region": "US-CA",
    "name": "San Francisco",
    "subtype": "county",
    "class": "land",
}
# Coarse pre-filter so DuckDB only reads row groups near SF (lon/lat).
CITY_BBOX = (-122.54, 37.70, -122.32, 37.87)

# Cleaning thresholds; reasoning in DECISIONS.md and data/quality-report.md.
MIN_CONFIDENCE = 0.5
DUPLICATE_METERS = 30.0
MIN_BRAND_LOCATIONS = 2
COORD_DECIMALS = 5  # ~1.1 m; keeps output small and deterministic

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
RAW_PLACES = RAW_DIR / "sf_places.parquet"
RAW_CITY = RAW_DIR / "sf_boundary.geojson"
RAW_MANIFEST = RAW_DIR / "manifest.json"
OUT_DIR = ROOT / "web" / "public" / "data"
QUALITY_REPORT = ROOT / "data" / "quality-report.md"
