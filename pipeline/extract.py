"""Stage 1 (network): snapshot San Francisco from Overture into data/raw/.

Reads the city's land polygon from the divisions theme and every place inside it
from the places theme, keeping only the columns later stages need.

    uv run python -m pipeline.extract

The snapshot is committed, so stage 2 (pipeline.build) stays reproducible after
Overture removes this release from its public bucket.
"""

from __future__ import annotations

import json
import logging

import duckdb

from pipeline import config

log = logging.getLogger("pipeline.extract")


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.sql("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs;")
    con.sql(f"SET s3_region = '{config.S3_REGION}';")
    # DuckDB 2.x: Overture geometries are lon/lat (OGC:CRS84).
    con.sql("SET geometry_always_xy = true;")
    return con


def load_city(con: duckdb.DuckDBPyConnection) -> str:
    """Create table `city` with exactly one polygon; return its Overture id."""
    f = config.CITY_FILTER
    con.execute(
        f"""
        CREATE TABLE city AS
        SELECT id, division_id, geometry
        FROM read_parquet('{config.DIVISION_AREAS_GLOB}')
        WHERE country = $country AND region = $region AND names.primary = $name
          AND subtype = $subtype AND class = $class
        """,
        {
            "country": f["country"],
            "region": f["region"],
            "name": f["name"],
            "subtype": f["subtype"],
            "class": f["class"],
        },
    )
    rows = con.sql("SELECT id FROM city").fetchall()
    if len(rows) != 1:
        raise SystemExit(f"Expected exactly one city polygon, found {len(rows)}")
    return str(rows[0][0])


def extract_places(con: duckdb.DuckDBPyConnection) -> int:
    xmin, ymin, xmax, ymax = config.CITY_BBOX
    con.sql(
        f"""
        CREATE TABLE places AS
        SELECT
            p.id,
            p.names.primary AS name,
            p.brand.names.primary AS brand_name,
            p.brand.wikidata AS brand_wikidata,
            p.basic_category AS category,
            p.confidence,
            p.operating_status AS status,
            p.addresses[1].freeform AS address,
            ST_X(p.geometry) AS lon,
            ST_Y(p.geometry) AS lat,
            list_sort(list_distinct([s.dataset FOR s IN p.sources])) AS datasets
        FROM read_parquet('{config.PLACES_GLOB}') AS p, city
        WHERE p.bbox.xmin BETWEEN {xmin} AND {xmax}
          AND p.bbox.ymin BETWEEN {ymin} AND {ymax}
          AND ST_Intersects(city.geometry, p.geometry)
        """
    )
    ((count,),) = con.sql("SELECT count(*) FROM places").fetchall()
    return int(count)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    con = connect()

    log.info("Reading %s boundary from release %s", config.CITY_NAME, config.RELEASE)
    city_id = load_city(con)

    log.info("Reading places inside the boundary (this scans remote GeoParquet)")
    n = extract_places(con)
    if n < 10_000:
        raise SystemExit(f"Only {n} places extracted; expected tens of thousands. Aborting.")

    con.sql(
        f"COPY (SELECT * FROM places ORDER BY id) TO '{config.RAW_PLACES}' "
        "(FORMAT parquet, COMPRESSION zstd)"
    )
    ((geojson,),) = con.sql("SELECT ST_AsGeoJSON(geometry) FROM city").fetchall()
    feature = {
        "type": "Feature",
        "properties": {"overture_id": city_id, "name": config.CITY_NAME},
        "geometry": json.loads(geojson),
    }
    config.RAW_CITY.write_text(json.dumps(feature, separators=(",", ":")) + "\n")

    manifest = {
        "release": config.RELEASE,
        "schema_version": config.SCHEMA_VERSION,
        "city": config.CITY_NAME,
        "city_division_area_id": city_id,
        "place_count": n,
    }
    config.RAW_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    log.info("Wrote %d places to %s", n, config.RAW_PLACES)


if __name__ == "__main__":
    main()
