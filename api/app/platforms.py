"""Ad platform radius-targeting limits: the single source of truth.

Every value links to the official page it came from (checked 2026-12-15).
The frontend gets a copy via `python -m app.platforms` (writes web/src/generated/rules.json),
so it can warn instantly; the API re-checks everything on export.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from app.units import Unit


class PlatformId(StrEnum):
    META = "meta"
    GOOGLE = "google"


@dataclass(frozen=True, slots=True)
class Platform:
    id: PlatformId
    label: str
    min_radius: dict[Unit, float]
    max_radius: dict[Unit, float | None]  # None: the platform documents no maximum
    max_locations: int
    locations_scope: str  # what the location limit applies to
    sources: dict[str, str]


META_TARGETING_DOC = (
    "https://developers.facebook.com/docs/marketing-api/audiences/reference/basic-targeting"
)

PLATFORMS: dict[PlatformId, Platform] = {
    PlatformId.META: Platform(
        id=PlatformId.META,
        label="Meta",
        # custom_locations radius: "From 0.63 to 50 miles, or 1 to 80 kilometers."
        min_radius={Unit.MI: 0.63, Unit.KM: 1.0},
        max_radius={Unit.MI: 50.0, Unit.KM: 80.0},
        # custom_locations: "Limit: 200".
        max_locations=200,
        locations_scope="ad set",
        sources={
            "radius": META_TARGETING_DOC,
            "max_locations": META_TARGETING_DOC,
            "format": META_TARGETING_DOC,
        },
    ),
    PlatformId.GOOGLE: Platform(
        id=PlatformId.GOOGLE,
        label="Google Ads",
        # "Radius targeting requires setting a radius of at least 1 km around any
        # given location." 0.63 mi = 1.014 km; 0.62 mi would be below 1 km.
        min_radius={Unit.MI: 0.63, Unit.KM: 1.0},
        # Google Ads documents no maximum radius (only DV360 does); irrelevant at city scale.
        max_radius={Unit.MI: None, Unit.KM: None},
        # "10,500 location targets (up to 10,000 individual and 500 proximity targets)
        # per campaign".
        max_locations=500,
        locations_scope="campaign",
        sources={
            "radius": "https://support.google.com/google-ads/answer/1722043",
            "max_locations": "https://support.google.com/google-ads/answer/6372658",
            "format": "https://support.google.com/google-ads/editor/answer/30573",
        },
    ),
}

# Product rules (ours, not a platform's).
THIN_FACTOR = 1.0  # thin out circles whose centers are closer than radius x factor
COVERAGE_WARNING_SHARE = 0.5  # warn when circles cover this share of the city


def rules_document() -> dict[str, Any]:
    """Everything the frontend needs to warn without calling the API."""
    return {
        "platforms": {
            p.id.value: {
                "id": p.id.value,
                "label": p.label,
                "min_radius": {u.value: v for u, v in p.min_radius.items()},
                "max_radius": {u.value: v for u, v in p.max_radius.items()},
                "max_locations": p.max_locations,
                "locations_scope": p.locations_scope,
                "sources": p.sources,
            }
            for p in PLATFORMS.values()
        },
        "thin_factor": THIN_FACTOR,
        "coverage_warning_share": COVERAGE_WARNING_SHARE,
    }


def main() -> None:
    text = json.dumps(rules_document(), indent=2, sort_keys=True) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
