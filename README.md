# Radius

[![CI](https://github.com/kjamak/radius/actions/workflows/ci.yml/badge.svg)](https://github.com/kjamak/radius/actions/workflows/ci.yml)

**Pick a competitor brand in San Francisco and get a ready-to-upload list of Meta or Google Ads radius targets around every one of its open locations, with every exclusion explained.**

Live: **https://radius-9hs7.onrender.com** (the map loads instantly; the export service is on a free tier and can take up to a minute to wake up)

![Radius showing Starbucks' 31 San Francisco locations with 0.75 mi circles](docs/screenshot.png)

## Why this

Geo-conquesting (showing ads to people near a competitor's stores) is a standard tactic in performance media. Today the target list is built by hand: copy addresses from a store locator, geocode them, paste them into Ads Manager, and hope none of the stores have closed. Overture's places data has a brand, an operating status and a confidence score for each place, which is what this needs. Overture's own example shows SF's places; Radius turns them into targeting a buyer can upload.

## What I found in the data

- **The brand tag is sparse.** 4% of SF places have one, and only 12% of those have a Wikidata ID.
- **Matching by store name adds real stores, but mostly stale ones.** When I checked against store locators, 8 of 9 name-only matches were closed or missing from the brand's own list. They're listed, but off by default.
- **Status lags reality.** Two Peet's that closed in January 2026 are still marked `open` at 0.99 confidence.
- **Store-locator check** (Trader Joe's, Chipotle, Peet's): 90% precision and 90% recall, up from 69% and 94%. The rules were tuned on this same sample, so treat these numbers as optimistic.

Full numbers: [data/quality-report.md](data/quality-report.md) and [data/spot-check.md](data/spot-check.md).

## Trade-offs and cuts

- **SF is small.** At Meta's 1 km minimum radius, a big chain covers most of the city, so Radius shows "% of city covered" and warns when the targeting is close to all of SF.
- **Precision over recall.** Closed, low-confidence, duplicate and doubtful matches are excluded by default, each with its reason and a switch to bring it back.
- **Platform limits are enforced, with sources** (Meta: 0.63–50 mi and 200 locations; Google: 1 km minimum and 500 locations). I couldn't verify Meta Ads Manager's bulk-paste format, so Radius doesn't offer it.
- **Static data, small API.** The map runs on 150 KB of static JSON, so it works while the free-tier API sleeps. The Python API owns the rules and builds the exports.
- **Cut:** other cities, market sizing, AI ad copy, accounts and saved projects, pushing straight to ad platforms.

Every decision and how it would scale: [DECISIONS.md](DECISIONS.md).

## Run it

```sh
docker compose up --build        # http://localhost:8080
```

Without Docker (needs uv and Node 22): `make setup`, then `make api` and `make web`. Checks: `make lint test e2e`. To rebuild the data: `make extract build` (Overture release `2026-11-18.0`).

## Attribution

Places: © [Overture Maps Foundation](https://docs.overturemaps.org/attribution/), licensed by source: CDLA Permissive 2.0, Apache 2.0 (Foursquare), CC0 (AllThePlaces). City boundary: © OpenStreetMap contributors, ODbL. Basemap: [OpenFreeMap](https://openfreemap.org), © OpenMapTiles. Code: MIT.
