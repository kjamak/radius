from __future__ import annotations

import pytest

from app.platforms import PLATFORMS, PlatformId, rules_document
from app.rules import check_platform, select_locations
from app.units import Unit, format_number, to_meters
from tests.conftest import FIXTURE_LOCATIONS, loc

META = PLATFORMS[PlatformId.META]
GOOGLE = PLATFORMS[PlatformId.GOOGLE]


def ids(locations: list) -> list[str]:  # type: ignore[type-arg]
    return [x.id for x in locations]


# --- units ---------------------------------------------------------------------------


def test_to_meters() -> None:
    assert to_meters(1, Unit.MI) == pytest.approx(1609.344)
    assert to_meters(2.5, Unit.KM) == 2500


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1.0, "1"), (0.63, "0.63"), (0.6300001, "0.63"), (1.5, "1.5"), (10, "10"), (0.0, "0")],
)
def test_format_number(value: float, expected: str) -> None:
    assert format_number(value) == expected


# --- selection -----------------------------------------------------------------------


def test_default_selection_skips_excluded() -> None:
    assert ids(select_locations(FIXTURE_LOCATIONS)) == ["a", "b", "c"]


def test_reincluding_a_reason_brings_those_back() -> None:
    got = ids(select_locations(FIXTURE_LOCATIONS, include=["closed", "duplicate"]))
    assert got == ["a", "b", "c", "closed1", "dup1"]


def test_manual_drop() -> None:
    assert ids(select_locations(FIXTURE_LOCATIONS, drop=["b"])) == ["a", "c"]


def test_thinning_uses_spread_threshold() -> None:
    # c's spread is 110 m: kept below a 110 m radius, removed above it.
    assert ids(select_locations(FIXTURE_LOCATIONS, thin=True, radius_m=110)) == ["a", "b", "c"]
    assert ids(select_locations(FIXTURE_LOCATIONS, thin=True, radius_m=111)) == ["a", "b"]
    assert ids(select_locations(FIXTURE_LOCATIONS, thin=True, radius_m=5000)) == ["a"]


def test_thinning_never_drops_reincluded_locations() -> None:
    got = select_locations(FIXTURE_LOCATIONS, include=["closed"], thin=True, radius_m=5000)
    assert ids(got) == ["a", "closed1"]


# --- platform limits at their edges --------------------------------------------------


@pytest.mark.parametrize("platform", [META, GOOGLE])
@pytest.mark.parametrize(
    ("radius", "unit", "ok"),
    [
        (0.63, Unit.MI, True),
        (0.62, Unit.MI, False),
        (1.0, Unit.KM, True),
        (0.99, Unit.KM, False),
    ],
)
def test_min_radius(platform, radius: float, unit: Unit, ok: bool) -> None:  # type: ignore[no-untyped-def]
    rules = {v.rule for v in check_platform(platform, radius, unit, 10)}
    assert ("min_radius" not in rules) is ok


@pytest.mark.parametrize(
    ("radius", "unit", "ok"),
    [(50, Unit.MI, True), (50.01, Unit.MI, False), (80, Unit.KM, True), (80.5, Unit.KM, False)],
)
def test_meta_max_radius(radius: float, unit: Unit, ok: bool) -> None:
    rules = {v.rule for v in check_platform(META, radius, unit, 10)}
    assert ("max_radius" not in rules) is ok


def test_google_has_no_documented_max_radius() -> None:
    assert check_platform(GOOGLE, 900, Unit.MI, 10) == []


@pytest.mark.parametrize(
    ("platform", "limit"),
    [(META, 200), (GOOGLE, 500)],
)
def test_max_locations_edge(platform, limit: int) -> None:  # type: ignore[no-untyped-def]
    assert check_platform(platform, 1, Unit.MI, limit) == []
    (violation,) = check_platform(platform, 1, Unit.MI, limit + 1)
    assert violation.rule == "max_locations"
    assert f"at most {limit} locations" in violation.message
    assert f"you have {limit + 1}" in violation.message
    assert violation.source and violation.source.startswith("https://")


def test_meta_limit_message_is_plain() -> None:
    (v,) = check_platform(META, 1, Unit.MI, 231)
    assert v.message.startswith("Meta allows at most 200 locations per ad set; you have 231.")


def test_empty_list_is_blocked() -> None:
    assert [v.rule for v in check_platform(META, 1, Unit.MI, 0)] == ["empty"]


def test_rules_document_matches_platforms() -> None:
    doc = rules_document()
    assert doc["platforms"]["meta"]["max_locations"] == 200
    assert doc["platforms"]["google"]["max_radius"] == {"mi": None, "km": None}
    assert doc["platforms"]["meta"]["min_radius"] == {"mi": 0.63, "km": 1.0}


def test_every_rule_has_a_source() -> None:
    for platform in PLATFORMS.values():
        assert set(platform.sources) == {"radius", "max_locations", "format"}
        assert all(url.startswith("https://") for url in platform.sources.values())


def test_location_helper() -> None:
    assert loc("x").status == "open"
