# Spot-check against brand store locators

- Date checked: 2026-12-15
- Overture release: 2026-11-18.0
- Scope: San Francisco city/county only (no South SF, Daly City, Oakland)

## Method

For three brands I pulled each brand's own list of San Francisco stores from the web and compared it by hand, address by address, against our pipeline's output for the same brand. "Included" means rows with no exclusion reason. A row counts as a match when the street address names the same store; one corner-building case is noted below. Precision = matched / our included; recall = matched / official. Philz and Blue Bottle locators returned HTTP 403, and the Walgreens and Starbucks locators load their store lists with JavaScript, so none of those four is scored. The Peet's locator also loads with JavaScript. For Peet's I used the peets.com per-store pages that search engines index and removed stores that news reports confirm closed in January 2026. That list may be incomplete and may include stale pages, so the Peet's numbers are approximate.

## Summary

| Brand | Official SF stores | Ours included | Matched | Precision | Recall | Source |
|---|---|---|---|---|---|---|
| Trader Joe's | 7 | 7 | 7 | 100% | 100% | https://locations.traderjoes.com/ca/san-francisco/ |
| Chipotle | 9 | 12 | 8 | 67% | 89% | https://locations.chipotle.com/ca/san-francisco |
| Peet's (secondary source) | 15 | 23 | 14 | 61% | 93% | peets.com/pages/store/* (indexed pages) + https://sfstandard.com/2026/01/20/peets-coffee-closures-san-francisco-coffee-shops/ |
| Total | 31 | 42 | 29 | 69% | 94% | |

## Trader Joe's

- Misses: none.
- False positives: none.
- Hayes Valley: the locator lists 788 Laguna St, and we have 555 Fulton St. Both addresses belong to the same corner building (the store opened in May 2024, and press coverage uses both), so I counted it as a match. Matching on address alone would have missed it.
- Exclusions were correct. The duplicate 401 Bay St row was about 7 m from the kept row. 16 Prescott Ct (confidence 0.44, excluded as low_confidence) is not on the locator.

## Chipotle

- Missed: Mission Rock, 365 Toni Stone Xing Unit C. It is not in our data at all, so this is an Overture gap, not something we excluded.
- Possible false positives (included by us, not on the locator):
  - 865 Market St Spc C10 (Westfield Centre): status=None, conf 0.99, name match
  - 232 O'Farrell St: status=None, conf 0.77, name match
  - 333 Jefferson St Ste 104: status=open, conf 0.92, name match
  - 126 New Montgomery St: status=open, conf 0.92, name match
- All four false positives came from name matching. All eight matched stores came from brand matching, with confidence 0.96 or higher.

## Peet's (secondary source, approximate)

- Missed: 595 Market St Suite 143. It is not in our data at all.
- Included by us but confirmed closed (SF Standard, January 2026):
  - 2257 Market St: Overture has status=open, conf 0.99
  - 2139 Polk St: Overture has status=open, conf 0.99. Its peets.com page is still live, so the brand's own pages can be stale too.
- Included by us but a different business (they matched on brand):
  - Red Bay Coffee, 220 Montgomery St (conf 0.99)
  - Flywheel Coffee, 22 Battery St (conf 0.77)
- Included by us, but I found no peets.com page (unverified, counted as false positives):
  - 160 Jefferson St (0.99)
  - 1400 Mission St (0.99)
  - 121 Spear St (0.92)
  - 101 Post St (0.55)
  - Pier 39 Space 5-Q (status=None, 0.80)
- Some of these unverified rows may be real stores whose pages search engines did not index, so the true precision for Peet's is likely somewhat higher than 61%.
- 919 Cole St also closed in January 2026. Its peets.com page is still live, but it is not in our data, so it does not affect the score.

## Patterns relevant to thresholds

- Confidence below 0.9: in the three scored brands, 4 included rows fall below 0.9 and all 4 are false positives or unverified (Flywheel 0.77, Peet's 101 Post 0.55, Peet's Pier 39 0.80, Chipotle 232 O'Farrell 0.77). No matched store falls below 0.92.
- Missing operating status: 3 of 3 included rows with status=None are false positives or unverified (Chipotle 865 Market and 232 O'Farrell, Peet's Pier 39). No matched store has status=None.
- Confidence does not detect closures. Two Peet's stores closed about 10 months before this release are still status=open at 0.99.
- Brand tags can be wrong. Red Bay and Flywheel were tagged as Peet's.
- Duplicates: the one duplicate in the scored brands (Trader Joe's, 401 Bay St, about 7 m apart) was a real duplicate. I found no case where the 30 m rule merged two distinct stores.

## Conclusion

Recall is high (about 94% pooled); the two misses are stores that are not in Overture at all. Precision is the weak side (about 69% pooled). The false positives are mostly name-matched or brand-mismatched rows, rows with no operating status, and stores that have closed but Overture still lists as open. Caveats:
- The sample is three brands and 42 included rows.
- The Peet's reference list is a secondary source and may be incomplete.
- Store locators change, and the Overture release is about a month older than this check.
- All matching was done by hand on street addresses.

## What changed because of this check

Two rules were added to the pipeline after this check:

- **name_mismatch:** a place tagged with the brand whose name does not mention the brand is excluded by default. This catches Red Bay Coffee and Flywheel Coffee tagged as Peet's. On the full city it flags 42 locations, such as "Vetri Garden" tagged as Victoria's Secret. AllThePlaces records are exempt, because store locators often name a store after its neighbourhood.
- **name_only:** a place matched only by its name, with no brand tag, is excluded by default. In the three brands, 1 of 9 such places was a real, open store. The others were stores that had closed or were not on the locator.

The confidence threshold (0.5) and duplicate distance (30 m) were left unchanged. Once the two rules are applied, one included row in the sample has confidence below 0.9 (Peet's Pier 39). Raising the threshold would remove about 400 brand-tagged locations across the city, and this sample gives no evidence that those are wrong.

Re-scored on the same sample with the new defaults:

| Brand | Official | Included | Matched | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Trader Joe's | 7 | 6 | 6 | 100% | 86% |
| Chipotle | 9 | 8 | 8 | 100% | 89% |
| Peet's (approximate) | 15 | 17 | 14 | 82% | 93% |
| **Total** | 31 | 31 | 28 | **90%** | **90%** |

Caveats on these numbers:

- They are in-sample: the rules were designed after looking at these same rows, so the result is optimistic. A fair test would score other brands.
- The one store lost is Trader Joe's Hayes Valley (555 Fulton St). Overture has it only as an untagged place with the right name.
- Users can switch name-only matches back on per brand.
