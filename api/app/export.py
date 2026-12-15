"""Build platform-ready files from a list of locations. Pure functions, no I/O.

Formats (sources in app/platforms.py):
- Google Ads Editor CSV: a "Location" column holding "(<radius><mi|km>:<lat>:<lon>)",
  e.g. "(10mi:33.728536:-118.084102)", one row per target, with the campaign name.
- Meta: Marketing API `custom_locations` entries {latitude, longitude, radius,
  distance_unit} with distance_unit "mile" or "kilometer". The CSV uses the same
  field names. (Ads Manager's bulk-paste text format could not be verified; see README.)
- GeoJSON: one Point per location with the radius in its properties.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from typing import Any

from app.data import Location
from app.platforms import PlatformId
from app.units import Unit, format_number, to_meters

META_UNITS = {Unit.MI: "mile", Unit.KM: "kilometer"}


def _coord(value: float) -> str:
    return f"{value:.5f}"


def _csv(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def google_location(loc: Location, radius: float, unit: Unit) -> str:
    return f"({format_number(radius)}{unit.value}:{_coord(loc.lat)}:{_coord(loc.lon)})"


def google_csv(locations: Sequence[Location], radius: float, unit: Unit, campaign: str) -> str:
    rows = [[campaign, google_location(loc, radius, unit)] for loc in locations]
    return _csv(["Campaign", "Location"], rows)


def google_paste(locations: Sequence[Location], radius: float, unit: Unit) -> str:
    return "".join(google_location(loc, radius, unit) + "\n" for loc in locations)


def meta_custom_locations(
    locations: Sequence[Location], radius: float, unit: Unit
) -> list[dict[str, Any]]:
    return [
        {
            "latitude": float(_coord(loc.lat)),
            "longitude": float(_coord(loc.lon)),
            "radius": float(format_number(radius)),
            "distance_unit": META_UNITS[unit],
        }
        for loc in locations
    ]


def meta_csv(locations: Sequence[Location], radius: float, unit: Unit) -> str:
    header = ["name", "address", "latitude", "longitude", "radius", "distance_unit", "overture_id"]
    rows = [
        [
            loc.name or "",
            loc.address or "",
            _coord(loc.lat),
            _coord(loc.lon),
            format_number(radius),
            META_UNITS[unit],
            loc.id,
        ]
        for loc in locations
    ]
    return _csv(header, rows)


def meta_paste(locations: Sequence[Location], radius: float, unit: Unit) -> str:
    body = {"custom_locations": meta_custom_locations(locations, radius, unit)}
    return json.dumps(body, indent=2) + "\n"


def geojson(locations: Sequence[Location], radius: float, unit: Unit, brand: str) -> dict[str, Any]:
    radius_m = round(to_meters(radius, unit), 1)
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": loc.id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(_coord(loc.lon)), float(_coord(loc.lat))],
                },
                "properties": {
                    "brand": brand,
                    "name": loc.name,
                    "address": loc.address,
                    "overture_id": loc.id,
                    "radius": float(format_number(radius)),
                    "unit": unit.value,
                    "radius_m": radius_m,
                },
            }
            for loc in locations
        ],
    }


def render(
    fmt: str,
    platform: PlatformId,
    locations: Sequence[Location],
    radius: float,
    unit: Unit,
    *,
    brand: str,
    campaign: str,
) -> tuple[str, str]:
    """Return (body, media type) for an export format."""
    if fmt == "geojson":
        body = json.dumps(geojson(locations, radius, unit, brand), indent=2) + "\n"
        return body, "application/geo+json"
    if platform is PlatformId.GOOGLE:
        if fmt == "paste":
            return google_paste(locations, radius, unit), "text/plain"
        return google_csv(locations, radius, unit, campaign), "text/csv"
    if fmt == "paste":
        return meta_paste(locations, radius, unit), "application/json"
    return meta_csv(locations, radius, unit), "text/csv"
