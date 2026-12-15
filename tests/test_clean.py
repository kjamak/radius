from __future__ import annotations

import itertools
from dataclasses import replace

import pytest

from pipeline.clean import (
    Exclusion,
    Match,
    RawPlace,
    Thresholds,
    base_exclusion,
    clean,
    find_duplicates,
    group_brands,
    is_name_mismatch,
    name_mentions_brand,
    normalize_name,
    spread_distances,
)
from pipeline.geo import haversine_m

T = Thresholds(min_confidence=0.5, duplicate_m=30.0, min_brand_locations=2)
_ids = itertools.count()

# ~0.00027 degrees of latitude is ~30 m
DEG_PER_M = 1 / 111_195


def place(
    *,
    name: str | None = "Starbucks",
    brand: str | None = "Starbucks",
    wikidata: str | None = None,
    lon: float = -122.42,
    lat: float = 37.77,
    confidence: float = 0.9,
    status: str | None = "open",
    pid: str | None = None,
) -> RawPlace:
    return RawPlace(
        id=pid or f"p{next(_ids):04d}",
        name=name,
        brand_name=brand,
        brand_wikidata=wikidata,
        category="coffee_shop",
        confidence=confidence,
        status=status,
        address=None,
        lon=lon,
        lat=lat,
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Peet's Coffee", "peets coffee"),
        ("Peet\u2019s Coffee & Tea", "peets coffee and tea"),
        ("  McDONALD'S  ", "mcdonalds"),
        ("7-Eleven", "7 eleven"),
        ("Café Réveille", "cafe reveille"),
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


def test_group_brands_merges_by_wikidata_and_normalized_name() -> None:
    places = [
        place(brand="Joe & The Juice", wikidata="Q26221514"),
        place(brand="JOE & THE JUICE", wikidata="Q26221514"),
        place(brand="JOE & THE JUICE"),  # no Wikidata, same normalized name
        place(brand="Blue Bottle Coffee"),
    ]
    brands, brand_of = group_brands(places)
    assert len(brands) == 2
    joe = brands[brand_of[places[0].id]]
    assert joe.wikidata == ("Q26221514",)
    assert set(joe.variants) == {"Joe & The Juice", "JOE & THE JUICE"}
    assert brand_of[places[2].id] == joe.id


def test_group_brands_links_names_transitively_through_wikidata() -> None:
    places = [
        place(brand="CVS", wikidata="Q2078880"),
        place(brand="CVS Pharmacy", wikidata="Q2078880"),
        place(brand="CVS Pharmacy"),
    ]
    brands, _ = group_brands(places)
    assert len(brands) == 1


def test_group_brands_display_name_is_most_common_variant() -> None:
    places = [place(brand="Labcorp"), place(brand="labCorp"), place(brand="labCorp")]
    brands, _ = group_brands(places)
    (brand,) = brands.values()
    assert brand.name == "labCorp"
    assert brand.id == "labcorp"


def test_unbranded_place_matched_by_alias_from_branded_names() -> None:
    places = [
        place(name="Starbucks Coffee Company", brand="Starbucks"),
        place(name="Starbucks", brand="Starbucks", lon=-122.40),
        place(name="Starbucks Coffee Company", brand=None, lon=-122.45),  # alias
        place(name="Starbucks Regional Office", brand=None, lon=-122.46),  # not an alias
    ]
    result = clean(places, T)
    locs = result.locations["starbucks"]
    by_id = {loc.place.id: loc for loc in locs}
    assert by_id[places[2].id].match is Match.NAME
    assert by_id[places[2].id].excluded is Exclusion.NAME_ONLY  # found, but off by default
    assert places[3].id not in by_id


def test_alias_from_untrusted_place_is_ignored() -> None:
    places = [
        place(brand="Starbucks"),
        place(brand="Starbucks", lon=-122.40),
        place(name="Starbucks Regional Office", brand="Starbucks", confidence=0.2, lon=-122.41),
        place(name="Starbucks Regional Office", brand=None, lon=-122.44),
    ]
    result = clean(places, T)
    assert places[3].id not in {loc.place.id for loc in result.locations["starbucks"]}


def test_ambiguous_alias_is_dropped() -> None:
    # "chase center" is both a branded Chase place name and another brand's name.
    places = [
        place(name="Chase Center", brand="Chase"),
        place(name="Chase", brand="Chase", lon=-122.40),
        place(name="Chase Center", brand="Chase Center", lon=-122.39),
        place(name="Chase Center", brand="Chase Center", lon=-122.38),
        place(name="Chase Center", brand=None, lon=-122.44),
        place(name="Chase", brand=None, lon=-122.45),
    ]
    result = clean(places, T)
    brand_by_place = {loc.place.id: bid for bid, locs in result.locations.items() for loc in locs}
    assert places[4].id not in brand_by_place  # ambiguous: not guessed
    assert brand_by_place[places[5].id] == "chase"  # unambiguous: matched


@pytest.mark.parametrize(
    ("status", "confidence", "expected"),
    [
        ("permanently_closed", 0.0, Exclusion.CLOSED),
        ("temporarily_closed", 0.9, Exclusion.CLOSED),
        ("open", 0.49, Exclusion.LOW_CONFIDENCE),
        ("open", 0.5, None),  # exactly at the threshold is kept
        (None, 0.9, None),  # missing status is treated as open
    ],
)
def test_base_exclusion(status: str | None, confidence: float, expected: Exclusion | None) -> None:
    assert base_exclusion(place(status=status, confidence=confidence), 0.5) is expected


def test_find_duplicates_keeps_best_ranked() -> None:
    a = place(pid="a", lat=37.77)
    b = place(pid="b", lat=37.77 + 20 * DEG_PER_M)  # 20 m from a
    c = place(pid="c", lat=37.77 + 45 * DEG_PER_M)  # 25 m from b, 45 m from a
    d = place(pid="d", lat=37.78)  # far away
    assert find_duplicates([a, b, c, d], 30.0) == {"b": "a"}


def test_find_duplicates_boundary() -> None:
    a = place(pid="a")
    near = place(pid="near", lat=a.lat + 29.9 * DEG_PER_M)
    far = place(pid="far", lat=a.lat + 30.2 * DEG_PER_M)
    assert find_duplicates([a, near], 30.0) == {"near": "a"}
    assert find_duplicates([a, far], 30.0) == {}


def test_find_duplicates_matches_brute_force() -> None:
    # Regular lattice with 25 m spacing so many pairs sit near the 30 m boundary.
    pts = [
        place(pid=f"g{i}", lat=37.77 + (i // 7) * 25 * DEG_PER_M, lon=-122.42 + (i % 7) * 0.0002)
        for i in range(49)
    ]
    got = find_duplicates(pts, 30.0)
    kept: list[RawPlace] = []
    expected: dict[str, str] = {}
    for p in pts:
        near = [k for k in kept if haversine_m(p.lon, p.lat, k.lon, k.lat) <= 30.0]
        if near:
            expected[p.id] = near[0].id
        else:
            kept.append(p)
    assert got == expected


def test_spread_distances_gives_a_net_at_every_threshold() -> None:
    pts = [
        place(pid=f"s{i}", lon=-122.50 + 0.003 * (i % 9), lat=37.72 + 0.004 * (i // 9))
        for i in range(40)
    ]
    spread = spread_distances(pts)
    assert spread[pts[0].id] is None
    for threshold in (100, 300, 600, 1200):
        kept = [p for p in pts if spread[p.id] is None or spread[p.id] >= threshold]  # type: ignore[operator]
        dropped = [p for p in pts if p not in kept]
        for a, b in itertools.combinations(kept, 2):
            assert haversine_m(a.lon, a.lat, b.lon, b.lat) >= threshold - 1
        for p in dropped:
            assert min(haversine_m(p.lon, p.lat, k.lon, k.lat) for k in kept) < threshold


def test_clean_marks_every_reason_and_skips_tiny_brands() -> None:
    places = [
        place(pid="ok"),
        place(pid="closed", status="permanently_closed", lon=-122.40),
        place(pid="doubt", confidence=0.3, lon=-122.41),
        place(pid="dup", lat=37.77 + 10 * DEG_PER_M, confidence=0.8),
        place(pid="solo", brand="One Off Cafe", name="One Off Cafe"),
    ]
    places += [
        place(pid="redbay", name="Red Bay Coffee", lon=-122.39),
        place(pid="byname", brand=None, lon=-122.38),
    ]
    result = clean(places, T)
    assert set(result.locations) == {"starbucks"}
    reasons = {loc.place.id: loc.excluded for loc in result.locations["starbucks"]}
    assert reasons == {
        "ok": None,
        "closed": Exclusion.CLOSED,
        "doubt": Exclusion.LOW_CONFIDENCE,
        "dup": Exclusion.DUPLICATE,
        "redbay": Exclusion.NAME_MISMATCH,
        "byname": Exclusion.NAME_ONLY,
    }
    dup = next(loc for loc in result.locations["starbucks"] if loc.place.id == "dup")
    assert dup.duplicate_of == "ok"


@pytest.mark.parametrize(
    ("name", "variants", "expected"),
    [
        ("Starbucks Coffee Company", ["Starbucks"], True),
        ("Peet's Coffee", ["Peet's Coffee"], True),
        ("Red Bay Coffee", ["Peet's Coffee"], False),  # 'coffee' alone proves nothing
        ("Chipotle", ["Chipotle Mexican Grill"], True),
        ("Mc Donald's", ["McDonald's"], True),
        ("Rodeway Inn Civic Center", ["Choice Hotels"], False),
        ("Chase ATM", ["Chase"], True),
        (None, ["Chase"], False),
        ("The Bank", ["The Bank"], True),  # brand made only of generic words
    ],
)
def test_name_mentions_brand(name: str | None, variants: list[str], expected: bool) -> None:
    assert name_mentions_brand(name, variants) is expected


def test_self_named_sources_are_not_checked() -> None:
    brands, _ = group_brands([place(brand="Walgreens")])
    (walgreens,) = brands.values()
    store = place(name="Sunset / Noriega", brand="Walgreens")
    scraped = replace(store, datasets=("AllThePlaces",))
    assert is_name_mismatch(store, Match.BRAND, walgreens)
    assert not is_name_mismatch(scraped, Match.BRAND, walgreens)


def test_mismatched_record_is_not_kept_over_a_real_one() -> None:
    real = place(pid="real", name="Peet's Coffee", brand="Peet's Coffee", confidence=0.9)
    wrong = place(
        pid="wrong",
        name="Red Bay Coffee",
        brand="Peet's Coffee",
        confidence=0.99,
        lat=real.lat + 5 * DEG_PER_M,
    )
    other = place(pid="other", name="Peet's Coffee", brand="Peet's Coffee", lon=-122.3)
    result = clean([real, wrong, other], T)
    reasons = {loc.place.id: loc.excluded for loc in result.locations["peets-coffee"]}
    assert reasons["real"] is None
    assert reasons["wrong"] is Exclusion.DUPLICATE
