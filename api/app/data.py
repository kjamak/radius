"""Load the pipeline's prebuilt files (web/public/data) into memory once at startup."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class Location:
    id: str
    name: str | None
    lon: float
    lat: float
    address: str | None
    confidence: float
    status: str | None
    match: str
    excluded: str | None
    duplicate_of: str | None
    spread_m: int | None
    sources: str


@dataclass(frozen=True, slots=True)
class BrandSummary:
    id: str
    name: str
    wikidata: list[str]
    variants: list[str]
    count: int
    total: int


@dataclass(frozen=True, slots=True)
class Dataset:
    meta: dict[str, Any]
    brands: list[BrandSummary]
    locations: dict[str, list[Location]]

    def brand(self, brand_id: str) -> BrandSummary | None:
        return next((b for b in self.brands if b.id == brand_id), None)


class DataLoadError(RuntimeError):
    pass


def load_dataset(data_dir: Path) -> Dataset:
    try:
        meta = json.loads((data_dir / "meta.json").read_text())
        brands_raw = json.loads((data_dir / "brands.json").read_text())
        places_raw = json.loads((data_dir / "places.json").read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise DataLoadError(f"Cannot load data from {data_dir}: {exc}") from exc

    fields = meta["place_fields"]
    if fields != list(Location.__dataclass_fields__):
        raise DataLoadError(f"places.json fields {fields} do not match the API's Location")
    locations = {
        bid: [Location(**dict(zip(fields, row, strict=True))) for row in rows]
        for bid, rows in places_raw.items()
    }
    brands = [BrandSummary(**b) for b in brands_raw]
    return Dataset(meta=meta, brands=brands, locations=locations)
