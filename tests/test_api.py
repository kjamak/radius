from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.data import DataLoadError
from app.main import DEFAULT_DATA_DIR, create_app
from tests.conftest import FIXTURE_LOCATIONS, loc, write_dataset


def export_body(**kw: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "brand": "philz-coffee",
        "platform": "google",
        "radius": 1,
        "unit": "mi",
    }
    body.update(kw)
    return body


def test_healthz(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "release": "2026-11-18.0"}
    assert r.headers["x-request-id"]


def test_brands_and_locations(client: TestClient) -> None:
    (brand,) = client.get("/api/brands").json()
    assert brand["id"] == "philz-coffee"
    assert brand["count"] == 3
    locs = client.get("/api/brands/philz-coffee/locations").json()
    assert [x["id"] for x in locs] == [x.id for x in FIXTURE_LOCATIONS]


def test_unknown_brand_is_404(client: TestClient) -> None:
    assert client.get("/api/brands/nope/locations").status_code == 404
    r = client.post("/api/export", json=export_body(brand="nope"))
    assert r.status_code == 404
    assert "nope" in r.json()["detail"]


def test_export_google_csv(client: TestClient) -> None:
    r = client.post("/api/export", json=export_body())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["x-location-count"] == "3"
    assert 'filename="radius-philz-coffee-google-1mi.csv"' in r.headers["content-disposition"]
    lines = r.text.splitlines()
    assert lines[0] == "Campaign,Location"
    assert lines[1] == "Radius - Philz Coffee - San Francisco,(1mi:37.77493:-122.41942)"
    assert len(lines) == 4


def test_export_applies_choices(client: TestClient) -> None:
    r = client.post(
        "/api/export",
        json=export_body(
            include=["closed"],
            drop=["b"],
            thin=True,
            radius=0.1,
            unit="km",
            platform="meta",
            format="paste",
        ),
    )
    # 0.1 km is below Meta's minimum: blocked before anything else.
    assert r.status_code == 422
    assert r.json()["violations"][0]["rule"] == "min_radius"

    r = client.post(
        "/api/export",
        json=export_body(include=["closed"], drop=["b"], platform="meta", format="paste"),
    )
    assert r.status_code == 200
    assert r.headers["x-location-count"] == "3"  # a, c, closed1
    assert len(r.json()["custom_locations"]) == 3


def test_export_geojson(client: TestClient) -> None:
    r = client.post("/api/export", json=export_body(format="geojson"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/geo+json")
    assert len(r.json()["features"]) == 3


def test_blocked_export_explains_rule(client: TestClient) -> None:
    r = client.post("/api/export", json=export_body(radius=0.5))
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "platform_rule"
    assert body["message"] == (
        "Google Ads requires a radius of at least 0.63 mi; you chose 0.5 mi."
    )
    assert body["violations"][0]["source"].startswith("https://support.google.com/")


def test_over_location_limit_is_blocked(tmp_path: Path) -> None:
    many = [loc(f"p{i}", lon=-122.5 + i * 1e-4) for i in range(201)]
    write_dataset(tmp_path, many)
    with TestClient(create_app(tmp_path)) as c:
        r = c.post("/api/export", json=export_body(platform="meta"))
        assert r.status_code == 422
        assert r.json()["violations"][0]["rule"] == "max_locations"
        assert "you have 201" in r.json()["message"]
        assert c.post("/api/export", json=export_body(platform="google")).status_code == 200


def test_everything_dropped_is_blocked(client: TestClient) -> None:
    r = client.post("/api/export", json=export_body(drop=["a", "b", "c"]))
    assert r.status_code == 422
    assert r.json()["violations"][0]["rule"] == "empty"


@pytest.mark.parametrize(
    "bad",
    [
        {"radius": -1},
        {"unit": "ft"},
        {"platform": "tiktok"},
        {"include": ["everything"]},
        {"format": "xlsx"},
    ],
)
def test_invalid_request_is_422(client: TestClient, bad: dict[str, Any]) -> None:
    assert client.post("/api/export", json=export_body(**bad)).status_code == 422


def test_missing_data_fails_at_startup(tmp_path: Path) -> None:
    with pytest.raises(DataLoadError), TestClient(create_app(tmp_path / "missing")):
        pass


@pytest.mark.skipif(not (DEFAULT_DATA_DIR / "places.json").exists(), reason="no built data")
def test_real_data_loads_and_exports() -> None:
    with TestClient(create_app(DEFAULT_DATA_DIR)) as c:
        brands = c.get("/api/brands").json()
        assert len(brands) > 100
        top = brands[0]
        r = c.post("/api/export", json=export_body(brand=top["id"], platform="google"))
        assert r.status_code == 200
        assert int(r.headers["x-location-count"]) == top["count"]
