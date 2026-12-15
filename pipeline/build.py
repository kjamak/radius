"""Stage 2 (offline, deterministic): data/raw/ -> web/public/data/*.json + quality report.

    uv run python -m pipeline.build

Same input always produces byte-identical output: stable sorts, fixed rounding,
no timestamps. The output is validated and the build fails loudly if it looks wrong.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import duckdb

from pipeline import config
from pipeline.clean import CleanResult, RawPlace, Thresholds, clean
from pipeline.report import render_report

log = logging.getLogger("pipeline.build")

PLACE_FIELDS = (
    "id",
    "name",
    "lon",
    "lat",
    "address",
    "confidence",
    "status",
    "match",
    "excluded",
    "duplicate_of",
    "spread_m",
    "sources",
)

# Overture attribution, per https://docs.overturemaps.org/attribution/
ATTRIBUTION = {
    "places": (
        "Places: Overture Maps Foundation (overturemaps.org), release {release}. "
        "Data from Meta, Microsoft, BrightQuery, PinMeTo, DAC, Birdeye, Uberall and "
        "OpenTravel Alliance under CDLA Permissive 2.0; Foursquare under Apache 2.0; "
        "AllThePlaces under CC0 1.0."
    ),
    "divisions": (
        "City boundary: Overture Maps divisions theme, © OpenStreetMap contributors, "
        "available under the Open Database License (ODbL)."
    ),
}


class ValidationError(RuntimeError):
    pass


def load_places(path: Path) -> list[RawPlace]:
    con = duckdb.connect()
    rows = con.sql(
        "SELECT id, name, brand_name, brand_wikidata, category, confidence, status, "
        f"address, lon, lat, datasets FROM read_parquet('{path}') ORDER BY id"
    ).fetchall()
    return [
        RawPlace(
            id=r[0],
            name=r[1],
            brand_name=r[2],
            brand_wikidata=r[3],
            category=r[4],
            confidence=float(r[5] or 0.0),
            status=r[6],
            address=r[7],
            lon=float(r[8]),
            lat=float(r[9]),
            datasets=tuple(r[10] or ()),
        )
        for r in rows
    ]


def simplify_city(path: Path) -> dict[str, Any]:
    """Simplified boundary (~10 m tolerance) for drawing and coverage sampling."""
    feature = json.loads(path.read_text())
    con = duckdb.connect()
    con.sql("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    rows = con.execute(
        "SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_GeomFromGeoJSON($g), 0.0001)), "
        "ST_Area_Spheroid(ST_GeomFromGeoJSON($g))",
        {"g": json.dumps(feature["geometry"])},
    ).fetchall()
    geometry, area_m2 = rows[0]
    return {
        "type": "Feature",
        "properties": {
            "name": config.CITY_NAME,
            "overture_id": feature["properties"]["overture_id"],
            "area_km2": round(float(area_m2) / 1e6, 2),
        },
        "geometry": _round_coords(json.loads(geometry)),
    }


def _round_coords(geometry: dict[str, Any]) -> dict[str, Any]:
    def r(value: Any) -> Any:
        if isinstance(value, list):
            return [r(v) for v in value]
        return round(float(value), config.COORD_DECIMALS)

    return {"type": geometry["type"], "coordinates": r(geometry["coordinates"])}


def location_rows(result: CleanResult) -> dict[str, list[list[Any]]]:
    d = config.COORD_DECIMALS
    out: dict[str, list[list[Any]]] = {}
    for bid in sorted(result.locations):
        out[bid] = [
            [
                loc.place.id,
                loc.place.name,
                round(loc.place.lon, d),
                round(loc.place.lat, d),
                loc.place.address,
                round(loc.place.confidence, 2),
                loc.place.status,
                loc.match.value,
                loc.excluded.value if loc.excluded else None,
                loc.duplicate_of,
                loc.spread_m,
                "+".join(loc.place.datasets),
            ]
            for loc in result.locations[bid]
        ]
    return out


def brand_rows(result: CleanResult) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for bid, brand in result.brands.items():
        locs = result.locations[bid]
        rows.append(
            {
                "id": bid,
                "name": brand.name,
                "wikidata": list(brand.wikidata),
                "variants": list(brand.variants),
                "count": sum(1 for loc in locs if not loc.excluded),
                "total": len(locs),
            }
        )
    rows.sort(key=lambda b: (-b["count"], b["name"].lower(), b["id"]))
    return rows


def validate(brands: list[dict[str, Any]], places: dict[str, list[list[Any]]]) -> None:
    xmin, ymin, xmax, ymax = config.CITY_BBOX
    if not 50 <= len(brands) <= 5_000:
        raise ValidationError(f"{len(brands)} brands is outside the sane range 50..5000")
    total = sum(len(rows) for rows in places.values())
    if not 1_000 <= total <= 50_000:
        raise ValidationError(f"{total} locations is outside the sane range 1000..50000")
    if {b["id"] for b in brands} != set(places):
        raise ValidationError("brands.json and places.json disagree on brand ids")
    ids: set[str] = set()
    for bid, rows in places.items():
        for row in rows:
            rec = dict(zip(PLACE_FIELDS, row, strict=True))
            if not rec["id"] or rec["id"] in ids:
                raise ValidationError(f"missing or repeated id in brand {bid}")
            ids.add(rec["id"])
            if rec["lon"] is None or rec["lat"] is None:
                raise ValidationError(f"null geometry for {rec['id']}")
            if not (xmin <= rec["lon"] <= xmax and ymin <= rec["lat"] <= ymax):
                raise ValidationError(f"{rec['id']} lies outside the city bbox")
            if rec["excluded"] == "duplicate" and rec["duplicate_of"] is None:
                raise ValidationError(f"duplicate {rec['id']} has no duplicate_of")


def write_json(path: Path, data: Any) -> int:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8")
    return path.stat().st_size


OUTPUT_FILES = ("meta.json", "brands.json", "places.json", "city.json")


def build(raw_dir: Path, out_dir: Path, report_path: Path) -> dict[str, int]:
    """Run stage 2. Returns output file sizes in bytes."""
    manifest = json.loads((raw_dir / config.RAW_MANIFEST.name).read_text())
    if manifest["release"] != config.RELEASE:
        raise SystemExit(
            f"Snapshot is release {manifest['release']} but config pins {config.RELEASE}; "
            "re-run pipeline.extract"
        )
    thresholds = Thresholds(
        min_confidence=config.MIN_CONFIDENCE,
        duplicate_m=config.DUPLICATE_METERS,
        min_brand_locations=config.MIN_BRAND_LOCATIONS,
    )
    places = load_places(raw_dir / config.RAW_PLACES.name)
    result = clean(places, thresholds)
    brands = brand_rows(result)
    rows = location_rows(result)
    validate(brands, rows)
    city = simplify_city(raw_dir / config.RAW_CITY.name)

    meta = {
        "release": config.RELEASE,
        "schema_version": config.SCHEMA_VERSION,
        "city": city["properties"],
        "thresholds": {
            "min_confidence": config.MIN_CONFIDENCE,
            "duplicate_m": config.DUPLICATE_METERS,
            "min_brand_locations": config.MIN_BRAND_LOCATIONS,
        },
        "attribution": {k: v.format(release=config.RELEASE) for k, v in ATTRIBUTION.items()},
        "place_fields": list(PLACE_FIELDS),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    contents = dict(zip(OUTPUT_FILES, (meta, brands, rows, city), strict=True))
    sizes = {name: write_json(out_dir / name, data) for name, data in contents.items()}
    report_path.write_text(render_report(places, result, thresholds, manifest))
    log.info("%d brands, %d locations", len(brands), sum(len(r) for r in rows.values()))
    return sizes


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sizes = build(config.RAW_DIR, config.OUT_DIR, config.QUALITY_REPORT)
    for name, size in sizes.items():
        log.info("%-12s %8.1f KB", name, size / 1024)


if __name__ == "__main__":
    main()
