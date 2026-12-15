from __future__ import annotations

import json

from app import export
from app.units import Unit
from tests.conftest import loc

LOCS = [
    loc("08f1", name="Philz Coffee", address="3101 24th St", lon=-122.4134, lat=37.75274),
    loc("08f2", name='Philz "Mission", SF', address=None, lon=-122.42, lat=37.7),
]


def test_google_csv_golden() -> None:
    got = export.google_csv(LOCS, 1, Unit.MI, "Radius - Philz Coffee - San Francisco")
    assert got == (
        "Campaign,Location\r\n"
        "Radius - Philz Coffee - San Francisco,(1mi:37.75274:-122.41340)\r\n"
        "Radius - Philz Coffee - San Francisco,(1mi:37.70000:-122.42000)\r\n"
    )


def test_google_location_with_decimal_km() -> None:
    assert export.google_location(LOCS[0], 1.5, Unit.KM) == "(1.5km:37.75274:-122.41340)"


def test_google_paste_golden() -> None:
    assert export.google_paste(LOCS, 0.63, Unit.MI) == (
        "(0.63mi:37.75274:-122.41340)\n(0.63mi:37.70000:-122.42000)\n"
    )


def test_meta_csv_golden_and_quoting() -> None:
    got = export.meta_csv(LOCS, 1.5, Unit.KM)
    assert got == (
        "name,address,latitude,longitude,radius,distance_unit,overture_id\r\n"
        "Philz Coffee,3101 24th St,37.75274,-122.41340,1.5,kilometer,08f1\r\n"
        '"Philz ""Mission"", SF",,37.70000,-122.42000,1.5,kilometer,08f2\r\n'
    )


def test_meta_paste_is_custom_locations_json() -> None:
    body = json.loads(export.meta_paste(LOCS[:1], 1, Unit.MI))
    assert body == {
        "custom_locations": [
            {"latitude": 37.75274, "longitude": -122.4134, "radius": 1.0, "distance_unit": "mile"}
        ]
    }


def test_geojson_points_carry_radius() -> None:
    fc = export.geojson(LOCS, 1, Unit.MI, "Philz Coffee")
    assert fc["type"] == "FeatureCollection"
    first = fc["features"][0]
    assert first["geometry"] == {"type": "Point", "coordinates": [-122.4134, 37.75274]}
    assert first["properties"]["radius_m"] == 1609.3
    assert first["properties"]["overture_id"] == "08f1"


def test_render_picks_format_per_platform() -> None:
    from app.platforms import PlatformId

    kw = {"brand": "Philz Coffee", "campaign": "C"}
    assert export.render("csv", PlatformId.GOOGLE, LOCS, 1, Unit.MI, **kw)[1] == "text/csv"
    assert export.render("paste", PlatformId.META, LOCS, 1, Unit.MI, **kw)[1] == (
        "application/json"
    )
    assert export.render("geojson", PlatformId.META, LOCS, 1, Unit.MI, **kw)[1] == (
        "application/geo+json"
    )
