# Radius

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)

**Pick a competitor brand in San Francisco and get a clean, ready-to-upload list of Meta or Google Ads radius targets around every one of its open locations, with every exclusion explained.**

Live: **DEPLOYED_URL** (the export service runs on a free tier and may take up to a minute to wake up; the map works immediately)

![Radius showing Starbucks' 31 confirmed San Francisco locations with 0.75 mi targeting circles](docs/screenshot.png)

## Why this

Valid buys performance media for consumer brands. A standard tactic in that work is **geo-conquesting**: showing ads to people near a competitor's stores. Building that location list by hand is slow and error-prone. You copy addresses out of a store locator, geocode them, paste them into Ads Manager, and hope none of the stores closed.

Overture's places data has what this needs: a `brand` field, an `operating_status` field and a `confidence` score for every place. Radius turns that into an ad-ready list, and it is honest about where the data is wrong. Overture's own example ships San Francisco's places as a file. Radius turns them into targeting.

## How to use it

1. **Pick a competitor.** Type a chain name; the list shows how many SF locations each has.
2. **Pick a platform and radius.** Meta or Google Ads. The platform's real limits are applied as you type, and the panel shows overlap and how much of the city you're covering.
3. **Export.** Download the platform's upload file, copy it, or take GeoJSON. Every setting is in the URL, so a copied link reproduces the view.

Locations left out (closed, low confidence, duplicate, mismatched brand tag, name-only match) are listed with the reason and a switch to include them again. Click any point to see why it's in or out, or to remove it by hand.

## Data pipeline

```
Overture S3 (GeoParquet) --extract--> data/raw/sf_places.parquet --build--> web/public/data/*.json
  places + divisions       DuckDB      3.7 MB snapshot, committed    offline     + data/quality-report.md
```

- **Release:** `2026-11-18.0` (schema 2.0.0), pinned in [`pipeline/config.py`](pipeline/config.py) and recorded in `meta.json`.
- **Boundary:** the SF county *land* polygon from Overture's divisions theme (122 km²; excludes the bay and the Farallon Islands). SF has no separate city polygon in Overture.
- **Re-run:** `uv sync`, then `make extract` (network, ~20 s) and `make build` (offline, ~3 s).
- **Reproducible:** `build` is deterministic (stable sorts, coordinates rounded to 5 decimals, no timestamps). A test rebuilds from the snapshot and checks the committed files byte for byte. The snapshot is committed because Overture keeps only the last two releases online.
- **Self-checking:** `build` fails loudly if brand or location counts are outside sane ranges, a geometry is null or outside the city, ids repeat, or the files disagree with each other.

| Output | Raw | Gzipped |
|---|---:|---:|
| `places.json` (3,102 locations, 622 brands) | 523 KB | 150 KB |
| `brands.json` | 71 KB | 15 KB |
| `city.json` (simplified boundary) | 4 KB | 1 KB |

## Data quality findings

Full numbers are in [data/quality-report.md](data/quality-report.md), and the store-locator check is in [data/spot-check.md](data/spot-check.md).

- **The brand field is sparse.** Of 76,025 places in SF, 3,105 (4%) have a brand. Only 12% of those have a Wikidata ID, so merging brand variants by Wikidata changed just 2 brands.
- **Many chain stores have no brand tag.** 989 untagged places carry a chain's exact name; for Starbucks it's 34 tagged plus 50 name-only.
- **Name-only matches are mostly stale.** In the spot-check, 8 of 9 were closed stores or not on the brand's own list, so they're off by default and one switch away.
- **Some brand tags are wrong.** "Red Bay Coffee" tagged as Peet's is one example. 42 locations whose names don't mention their brand are off by default.
- **Exclusions by default:**
  - 85 closed
  - 108 with confidence below 0.5
  - 148 duplicates within 30 m
  - 42 brand-tag mismatches
  - 863 name-only matches
- **Included by default:** 1,856 locations.
- **Spot-check against store locators** (Trader Joe's, Chipotle, Peet's; 31 official stores):

  | Rules | Precision | Recall |
  |---|---:|---:|
  | Initial | 69% | 94% |
  | Final | 90% | 90% |

  The final numbers are in-sample, because the rules were designed after looking at these same rows.
- **What the data can't do:** two Peet's stores closed in January 2026 are still listed as `open` with confidence 0.99. Overture's status lags reality, so a buyer should sanity-check a big list.

## Platform rules

All values come from official documentation (checked 2026-12-15) and are kept in one module, [`api/app/platforms.py`](api/app/platforms.py), with a source link for each.

| | Meta | Google Ads |
|---|---|---|
| Radius | 0.63–50 mi / 1–80 km ([source](https://developers.facebook.com/docs/marketing-api/audiences/reference/basic-targeting)) | at least 1 km (0.63 mi); no documented maximum ([source](https://support.google.com/google-ads/answer/1722043)) |
| Locations | 200 `custom_locations` per ad set ([source](https://developers.facebook.com/docs/marketing-api/audiences/reference/basic-targeting)) | 500 proximity targets per campaign ([source](https://support.google.com/google-ads/answer/6372658)) |
| Export | CSV with the `custom_locations` fields (latitude, longitude, radius, distance_unit); Copy gives the targeting-spec JSON | Google Ads Editor CSV: `Campaign,Location` with `(1mi:37.78134:-122.41697)` ([source](https://support.google.com/google-ads/editor/answer/30573)) |

**Not verified:** the text format of Meta Ads Manager's "Add locations in bulk" for coordinates. Meta's help pages would not load for me, so Radius does not offer that format (see [DECISIONS.md](DECISIONS.md)).

## Architecture

```
pipeline/ (Python, DuckDB) ──► web/public/data/*.json ──► static site (CDN): map, search, rules preview, metrics
                                         │
                                         └──► api/ (FastAPI, Docker): owns the rules, validates and renders exports
api/app/platforms.py ──generates──► web/src/generated/rules.json (CI fails if they drift)
```

- **`pipeline/`:** extraction, cleaning (pure functions in `clean.py`) and the quality report.
- **`api/`:** FastAPI app. `GET /healthz`, `GET /api/brands`, `GET /api/brands/{id}/locations`, `POST /api/export`.
  - A broken rule returns 422 with the rule, a plain message and a source link.
  - Logs are one JSON line per request, with a request id.
  - The data is loaded once at startup, and startup fails fast if it's broken.
- **`web/`:** Vite + strict TypeScript + MapLibre (OpenFreeMap basemap, no key).
  - It contains no business rules. It previews the rules from `rules.json` and applies the pipeline's precomputed thinning order.
- **Cold starts:** the free API sleeps when idle. Everything except export runs on static files, the page wakes the API on load, and export shows a clear waking-up state with retry.

## How I verified it works

- **94 pytest tests, 92% line coverage:**
  - platform limits at their edges (exactly at the limit and one over, both units)
  - golden-string CSV/JSON exports, including quoting
  - duplicate detection against a brute-force reference
  - the thinning guarantee at several radii
  - brand merging and name matching
  - API happy paths and every error response
- **Playwright smoke test:**
  - load with the example, keyboard brand search, a rule blocking export, a real CSV download through the API, URL round-trip
  - designed states for a failed export and failed data load
- **CI:** every push runs ruff, mypy (strict), pytest, web typecheck, lint and build, the e2e test, and both Docker builds with a container health check.
- **Spot-check:** compared 3 brands with their official store locators, by hand (above).
- **Performance** (production build via `docker compose`, headless Chromium with software rendering):
  - panel ready in 0.2–0.5 s and map in 0.6–1.4 s on warm loads
  - about 3 s on a fully cold first load, mostly basemap tiles
  - the largest brand with every location switched on (112) renders in 1.6 s
  - JS is 313 KB gzipped, almost all MapLibre
- **Not yet done:** importing an export into a live Google Ads Editor and a Meta ad account. That needs ad accounts; the formats follow the official docs linked above.

## Trade-offs and cuts

- **Cut on purpose:**
  - market-sizing / budget allocation map (considered; out of scope)
  - an AI ad-copy generator as the product (a thin LLM wrapper, not a data product)
  - whole-planet or live querying
  - user accounts, saved projects, a database
  - pushing straight to ad platform APIs (export files only)
- **One city.** Precision over breadth. The pipeline is parameterized by boundary and release, so another city is a config change plus a re-run.
- **Name-only matches are excluded by default.** This buys precision at the cost of some real stores (Trader Joe's Hayes Valley is untagged in Overture).
- **Coverage is estimated on a 120 m grid,** accurate to about a percentage point, which is plenty for a warning.

**Next:** verify both exports by importing them into real ad accounts; add Meta Ads Manager's bulk-paste format once confirmed; category search ("all gyms") for conquesting categories, not just chains; a second city.

## How this would scale

- **Precompute** per city (or per H3/quadkey tile for "anywhere") as a scheduled job on each monthly Overture release. Read only the needed row groups from the partitioned GeoParquet (bbox filter), and use Overture's GERS changelog to reprocess only places that changed.
- **Serve** the outputs from object storage behind a CDN, versioned by release, so the web app's data never touches the API.
- **Keep the API stateless** (it already is) and scale it horizontally in containers. Exports are pure functions of (brand, release, settings), so they can be cached by that key.
- **For nationwide brands with thousands of locations,** split exports across ad sets or campaigns automatically to fit the platform limits, and move duplicate detection into the batch job (already grid-indexed).

## Run it locally

```sh
docker compose up --build        # everything, on http://localhost:8080
```

Or without Docker (needs uv and Node 22): `make setup`, then `make api` and `make web` (http://localhost:5173). Checks: `make lint test e2e`.

## Attribution and license

- **Places:** © [Overture Maps Foundation](https://overturemaps.org), release 2026-11-18.0, licensed per source ([attribution](https://docs.overturemaps.org/attribution/)):
  - Meta, Microsoft, BrightQuery, PinMeTo, DAC, Birdeye, Uberall and OpenTravel Alliance under CDLA Permissive 2.0
  - Foursquare under Apache 2.0
  - AllThePlaces under CC0 1.0
- **City boundary:** Overture divisions theme, © OpenStreetMap contributors, ODbL.
- **Basemap:** [OpenFreeMap](https://openfreemap.org) © OpenMapTiles, data from OpenStreetMap.

The app footer shows the same attribution. The code in this repository is MIT-licensed.
