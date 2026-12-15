# Decisions

Short log of the choices that shaped Radius: what I picked, why, and what I rejected.

## Product

**San Francisco, clipped to the real city boundary.** It's Valid's home market and Overture's own example city. Places are clipped to the county `land` polygon from Overture's divisions theme. A bounding box would have pulled in Daly City and the bay, which a media buyer would never target as "SF". *Rejected:* a bbox, and several cities, since one city done properly beats three done roughly.

**"% of city covered" with a warning at 50%.** SF is small (about 122 km² of land), and Meta's minimum radius is 1 km. At 0.75 mi, Starbucks' 31 confirmed locations already cover 48% of the city. Past that point "conquesting" is just city targeting with extra steps, and the tool says so. *Rejected:* staying silent, which would ship a list that looks precise and isn't.

**Thinning reports the reach it costs.** "Thin out" shows how coverage changes (Starbucks at 0.75 mi: 31 circles to 15, reach 48% to 43%). The point of overlap handling is not to pay twice for the same people, and that trade-off is the number a media buyer needs.

## Data

**Brand matching: brand tag first, name-only matches off by default.** Overture's `brand` field misses many chain stores: for Starbucks, 34 locations carry the tag and 50 more carry only the exact name. I match both, but the store-locator spot-check found 8 of 9 name-only matches wrong, mostly closed stores that are still listed as open. So name-only matches are shown and explained, but excluded unless the user switches them on. *Rejected:* brand field only, which hides real stores without saying so, and name matching on by default, which inflates the list with dead stores.

**Brand tags whose place name doesn't mention the brand are excluded by default.** The spot-check found "Red Bay Coffee" and "Flywheel Coffee" tagged as Peet's. Across the city the rule flags 42 locations, such as "Vetri Garden" tagged as Victoria's Secret. AllThePlaces records are exempt, because store locators name stores by neighbourhood ("Sunset / Noriega").

**Merging by Wikidata ID works, but barely matters here.** Only 12% of branded SF places have a Wikidata ID, so union-find over Wikidata IDs and normalized brand names merged just 2 brands. The report says so instead of overstating it.

**Confidence threshold 0.5.** The distribution is bimodal: 72% of brand locations score 0.9 or higher. 0.5 removes the clear tail, where locations like "Starbucks Regional Office" sit at 0.35. The spot-check hinted that 0.9 is cleaner, but after the two rules above only one remaining sample row fell below 0.9. Raising the threshold would drop about 400 brand-tagged locations with no evidence they're wrong. The sensitivity table is in [data/quality-report.md](data/quality-report.md).

**Duplicate distance 30 m.** About one building. Counts are fairly flat across distances (97 at 10 m, 148 at 30 m, 171 at 50 m), and at the platforms' minimum radius of 1 km two pins 30 m apart target the same people. The better record is kept: open status, brand tag, name agrees with brand, then confidence. Found with a grid index (3×3 cell lookup), not all pairs.

**`operating_status` missing = open.** Most places have no status. Treating "not set" as closed would drop a quarter of the data. Confidence does not catch closures either: two Peet's stores that closed in January 2026 are still `open` at 0.99. The README says so.

**Thinning is precomputed as one number per location.** The pipeline orders each brand's locations by farthest-point traversal (Gonzalez) and stores each location's distance to the ones before it. Thinning at radius *r* is then `spread >= r`: kept centers are at least *r* apart, and every dropped location is within *r* of a kept one. The API and the UI apply the same comparison to the same stored number, so their results agree without duplicating the algorithm in TypeScript. *Rejected:* computing thinning in the browser, which would put business logic in two languages.

## Pipeline

**Two stages, and a committed snapshot.** `extract` (network) reads Overture's GeoParquet on S3 with DuckDB and writes a 3.7 MB parquet snapshot of SF. `build` (offline) turns it into the app's JSON. Overture keeps only two releases online, and the next one (2026-12-16) is a breaking schema release. Without the snapshot, "re-run the extraction" would stop working within two months. A test asserts that `build` reproduces the committed files byte for byte.

**JSON over FlatGeobuf/PMTiles.** About 3,100 points is 150 KB gzipped as column-ordered JSON. That's small enough to load in one request and needs no extra client library. PMTiles pays off at millions of features, not thousands.

## Architecture

**Static data + API split, for cold starts.** Render's free web services sleep after 15 minutes idle and take about a minute to wake. The map, search, rules and metrics all run from static files on a CDN, so the first view is instant even while the API sleeps. The page pings `/healthz` on load to start waking it. Export (the only API call) shows "waking up the export service…" with a 75 s timeout and a retry, never a blank screen.

**The API owns the rules; the frontend only previews them.** Platform limits live in `api/app/platforms.py` with a source link per value. The build writes `web/src/generated/rules.json` from it, and CI fails if the two drift. The frontend uses it for instant warnings, and the API re-validates every export and returns a 422 naming the rule broken.

**FastAPI + Pydantic.** Typed request validation and clear 422s for free, and small enough that the business logic stays in plain functions (`rules.py`, `export.py`) that are tested without HTTP. *Rejected:* Flask (manual validation) and Django (far too much for 3 endpoints).

**Vanilla TypeScript, no UI framework.** The UI is one panel and one map. A framework would be most of the bundle and none of the value. MapLibre is the heavy part (≈300 KB gzipped) and is unavoidable for a vector map.

**OpenFreeMap basemap.** Free, no API key, commercial use allowed. *Rejected:* Protomaps' hosted API (needs a key, non-commercial use only) and Overture's own PMTiles (Overture says they aren't a production basemap).

**No Kubernetes.** One stateless container and a static site. Docker + compose is enough to run it anywhere. Scaling is written up below instead of built.

**Meta export uses the API format, not an Ads Manager paste format.** Meta's Marketing API documents `custom_locations` (lat, long, radius, distance_unit, max 200). I couldn't verify the text format that Ads Manager's "Add locations in bulk" accepts for coordinates (the help pages wouldn't load), so I don't offer one. A format that looks right and fails on upload is worse than none.

## How I verified it

- **pytest (94 tests, 92% coverage):**
  - platform limits exactly at the edge and one over, in both units
  - golden-string exports
  - duplicate detection compared with a brute-force check
  - the thinning guarantee at several radii
  - every API error response
- **Playwright:**
  - the example on load, keyboard brand search, a rule blocking export, and a real CSV download
  - the shareable URL reproducing the view, and the failed-export and failed-load states
- **CI** runs all of that, plus ruff, strict mypy, lint, both Docker builds and a container health check.
- **Not done:** importing an export into live Google Ads Editor and Meta accounts, which needs ad accounts. The formats follow the documentation linked in `api/app/platforms.py`.

## How this would scale

- **Precompute** per city, or per tile for "anywhere", as a job that runs on each monthly Overture release. Read only the row groups the bbox needs, and use the GERS changelog to reprocess only the places that changed.
- **Serve** the output from object storage behind a CDN, versioned by release.
- **Keep the API stateless.** Exports are pure functions of (brand, release, settings), so they can be cached by that key.
- **Large brands:** split exports across ad sets or campaigns automatically to fit platform limits.
