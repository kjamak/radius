from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.data import Location
from app.main import create_app

FIELDS = list(Location.__dataclass_fields__)


def loc(pid: str, **kw: Any) -> Location:
    base: dict[str, Any] = {
        "id": pid,
        "name": "Philz Coffee",
        "lon": -122.42,
        "lat": 37.77,
        "address": "1 Main St",
        "confidence": 0.95,
        "status": "open",
        "match": "brand",
        "excluded": None,
        "duplicate_of": None,
        "spread_m": None,
        "sources": "meta",
    }
    base.update(kw)
    return Location(**base)


FIXTURE_LOCATIONS = [
    loc("a", lon=-122.41942, lat=37.77493, spread_m=None),
    loc("b", lon=-122.40000, lat=37.79000, spread_m=2400, name="Philz, Mission"),
    loc("c", lon=-122.40100, lat=37.79050, spread_m=110),
    loc("closed1", status="permanently_closed", excluded="closed"),
    loc("doubt1", confidence=0.3, excluded="low_confidence"),
    loc("dup1", excluded="duplicate", duplicate_of="a"),
]


def write_dataset(directory: Path, locations: list[Location]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    meta = {
        "release": "2026-11-18.0",
        "city": {"name": "San Francisco", "area_km2": 122.0},
        "place_fields": FIELDS,
    }
    brands = [
        {
            "id": "philz-coffee",
            "name": "Philz Coffee",
            "wikidata": [],
            "variants": ["Philz Coffee"],
            "count": sum(1 for x in locations if not x.excluded),
            "total": len(locations),
        }
    ]
    places = {"philz-coffee": [[getattr(x, f) for f in FIELDS] for x in locations]}
    (directory / "meta.json").write_text(json.dumps(meta))
    (directory / "brands.json").write_text(json.dumps(brands))
    (directory / "places.json").write_text(json.dumps(places))


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    write_dataset(tmp_path, FIXTURE_LOCATIONS)
    with TestClient(create_app(tmp_path)) as c:
        yield c
