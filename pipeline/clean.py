"""Turn raw Overture places into clean, per-brand target lists.

Pure functions only: no I/O, no DuckDB. Each step is small enough to test alone.

Steps, per brand:
1. group_brands      merge brand-name variants that share a Wikidata ID (union-find)
2. match_by_name     claim unbranded places whose exact normalized name is a brand alias
3. base_exclusion    closed / low-confidence
4. find_duplicates   same brand within DUPLICATE_METERS (grid index)
5. trust check       brand tag whose place name doesn't mention the brand; name-only match
6. spread_distances  farthest-point order, so "thin out" is a single threshold

A store-locator spot-check (data/spot-check.md) found name-only matches and mismatched
brand tags were mostly wrong, so step 5 excludes them by default; users can re-include.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from pipeline.geo import GridIndex, haversine_m, mean_lat

CLOSED_STATUSES = frozenset({"permanently_closed", "temporarily_closed"})


class Exclusion(StrEnum):
    CLOSED = "closed"
    LOW_CONFIDENCE = "low_confidence"
    DUPLICATE = "duplicate"
    NAME_MISMATCH = "name_mismatch"  # brand tag, but the name doesn't mention the brand
    NAME_ONLY = "name_only"  # no brand tag; matched by name alone


class Match(StrEnum):
    BRAND = "brand"  # Overture's brand field
    NAME = "name"  # unbranded place whose name is a known alias of the brand


@dataclass(frozen=True, slots=True)
class RawPlace:
    id: str
    name: str | None
    brand_name: str | None
    brand_wikidata: str | None
    category: str | None
    confidence: float
    status: str | None
    address: str | None
    lon: float
    lat: float
    datasets: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Brand:
    id: str
    name: str
    wikidata: tuple[str, ...]
    variants: tuple[str, ...]  # every brand name merged into this brand


@dataclass(frozen=True, slots=True)
class Location:
    place: RawPlace
    brand_id: str
    match: Match
    excluded: Exclusion | None
    duplicate_of: str | None
    spread_m: int | None  # None = never removed by thinning


@dataclass(frozen=True, slots=True)
class Thresholds:
    min_confidence: float
    duplicate_m: float
    min_brand_locations: int


# --- names -------------------------------------------------------------------


def normalize_name(text: str) -> str:
    """'Peet\u2019s Coffee & Tea' -> 'peets coffee and tea'."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = ascii_only.lower().replace("&", " and ")
    lowered = re.sub("['`\u2019]", "", lowered)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", lowered).split())


def slugify(text: str) -> str:
    return normalize_name(text).replace(" ", "-")


# --- 1. brands -----------------------------------------------------------------


class _UnionFind:
    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self._parent.setdefault(x, x)
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Deterministic root regardless of insertion order.
            lo, hi = sorted((ra, rb))
            self._parent[hi] = lo


def _brand_nodes(place: RawPlace) -> list[str]:
    nodes = []
    if place.brand_wikidata:
        nodes.append(f"wd:{place.brand_wikidata}")
    if place.brand_name and normalize_name(place.brand_name):
        nodes.append(f"nm:{normalize_name(place.brand_name)}")
    return nodes


def group_brands(places: Iterable[RawPlace]) -> tuple[dict[str, Brand], dict[str, str]]:
    """Group branded places into brands.

    Two places are the same brand if they share a Wikidata ID or a normalized
    brand name, transitively. Returns (brands by id, brand id by place id).
    """
    uf = _UnionFind()
    branded: list[tuple[RawPlace, list[str]]] = []
    for place in places:
        nodes = _brand_nodes(place)
        if not nodes:
            continue
        for node in nodes[1:]:
            uf.union(nodes[0], node)
        uf.find(nodes[0])
        branded.append((place, nodes))

    members: dict[str, list[RawPlace]] = defaultdict(list)
    for place, nodes in branded:
        members[uf.find(nodes[0])].append(place)

    brands: dict[str, Brand] = {}
    brand_of: dict[str, str] = {}
    for root in sorted(members):
        group = members[root]
        names = Counter(p.brand_name for p in group if p.brand_name)
        wikidata = Counter(p.brand_wikidata for p in group if p.brand_wikidata)
        display = min(names, key=lambda n: (-names[n], n)) if names else root.removeprefix("wd:")
        brand_id = slugify(display) or root.removeprefix("wd:").lower()
        if brand_id in brands:  # two groups whose display names slugify alike
            brand_id = f"{brand_id}-{root.removeprefix('wd:').removeprefix('nm:')}"
            brand_id = slugify(brand_id)
        brands[brand_id] = Brand(
            id=brand_id,
            name=display,
            wikidata=tuple(sorted(wikidata)),
            variants=tuple(sorted(names)),
        )
        for p in group:
            brand_of[p.id] = brand_id
    return brands, brand_of


# --- 2. name matching ---------------------------------------------------------------


def is_trusted(place: RawPlace, min_confidence: float) -> bool:
    return place.status not in CLOSED_STATUSES and place.confidence >= min_confidence


def name_aliases(
    places: Iterable[RawPlace],
    brands: dict[str, Brand],
    brand_of: dict[str, str],
    min_confidence: float,
) -> dict[str, str]:
    """Normalized names that unambiguously identify one brand.

    An alias is a brand name itself, or the name of a trusted branded place that
    starts with the brand name ('starbucks coffee company'). Aliases claimed by
    more than one brand are dropped rather than guessed.
    """
    claims: dict[str, set[str]] = defaultdict(set)
    brand_names = {bid: {normalize_name(v) for v in b.variants} - {""} for bid, b in brands.items()}
    for bid, names in brand_names.items():
        for n in names:
            claims[n].add(bid)
    for place in places:
        owner = brand_of.get(place.id)
        if owner is None or not place.name or not is_trusted(place, min_confidence):
            continue
        n = normalize_name(place.name)
        if any(n == b or n.startswith(b + " ") for b in brand_names[owner]):
            claims[n].add(owner)
    return {alias: next(iter(bids)) for alias, bids in claims.items() if len(bids) == 1}


def match_by_name(
    places: Iterable[RawPlace], brand_of: dict[str, str], aliases: dict[str, str]
) -> dict[str, str]:
    """Brand id by place id for unbranded places whose name is an exact alias."""
    matched: dict[str, str] = {}
    for place in places:
        if place.id in brand_of or not place.name or _brand_nodes(place):
            continue
        bid = aliases.get(normalize_name(place.name))
        if bid is not None:
            matched[place.id] = bid
    return matched


# Words too generic to show that a place name mentions a brand.
GENERIC_WORDS = frozenset(
    {
        "a",
        "and",
        "the",
        "of",
        "co",
        "company",
        "inc",
        "llc",
        "store",
        "stores",
        "shop",
        "coffee",
        "cafe",
        "tea",
        "bank",
        "atm",
        "grill",
        "mexican",
        "pharmacy",
        "market",
        "restaurant",
        "bar",
        "kitchen",
        "center",
        "services",
        "service",
        "insurance",
    }
)
# AllThePlaces scrapes brands' own store locators, which often name a store by its
# neighbourhood ("Sunset / Noriega"), so its names are not checked.
SELF_NAMED_SOURCES = frozenset({"AllThePlaces"})


def name_mentions_brand(place_name: str | None, brand_variants: Iterable[str]) -> bool:
    """'Starbucks Coffee Company' mentions 'Starbucks'; 'Red Bay Coffee' doesn't mention
    "Peet's Coffee". Compares distinctive words, also with spaces removed ('Mc Donalds')."""
    name = normalize_name(place_name or "")
    words, squashed = set(name.split()), name.replace(" ", "")
    for variant in brand_variants:
        tokens = [t for t in normalize_name(variant).split() if t not in GENERIC_WORDS]
        if not tokens:  # brand name is all generic words: compare it whole
            tokens = [normalize_name(variant).replace(" ", "")]
        if any(t in words or t in squashed for t in tokens):
            return True
    return False


def is_name_mismatch(place: RawPlace, match: Match, brand: Brand) -> bool:
    return (
        match is Match.BRAND
        and not SELF_NAMED_SOURCES.intersection(place.datasets)
        and not name_mentions_brand(place.name, brand.variants)
    )


# --- 3-6. per-brand cleaning -----------------------------------------------------------


def base_exclusion(place: RawPlace, min_confidence: float) -> Exclusion | None:
    if place.status in CLOSED_STATUSES:
        return Exclusion.CLOSED
    if place.confidence < min_confidence:
        return Exclusion.LOW_CONFIDENCE
    return None


def rank_key(
    place: RawPlace, match: Match, mismatch: bool = False
) -> tuple[bool, bool, bool, float, str]:
    """Best record first: confirmed open, brand-field match, name agrees, confidence, id."""
    return (place.status != "open", match != Match.BRAND, mismatch, -place.confidence, place.id)


def find_duplicates(ranked: Sequence[RawPlace], meters: float) -> dict[str, str]:
    """Map duplicate place id -> id of the better-ranked place it duplicates.

    `ranked` must be best-first. A place is a duplicate if it lies within
    `meters` of a place already kept. Uses a grid index, not all pairs.
    """
    if not ranked:
        return {}
    index = GridIndex(cell_m=meters, ref_lat=mean_lat(p.lat for p in ranked))
    order = {p.id: i for i, p in enumerate(ranked)}
    duplicates: dict[str, str] = {}
    for place in ranked:
        near = list(index.within(place.lon, place.lat, meters))
        if near:
            duplicates[place.id] = min(near, key=order.__getitem__)
        else:
            index.add(place.id, place.lon, place.lat)
    return duplicates


def spread_distances(ranked: Sequence[RawPlace]) -> dict[str, int | None]:
    """Farthest-point (Gonzalez) order: each place's distance to the places before it.

    Keeping every place whose spread is >= d gives a set where no two centers are
    closer than d and every dropped place is within d of a kept one. So thinning
    at any radius is one comparison, done identically by the API and the UI.
    The first place (best-ranked) is never removed: spread None.
    """
    if not ranked:
        return {}
    result: dict[str, int | None] = {ranked[0].id: None}
    first = ranked[0]
    remaining = {p.id: (p, haversine_m(first.lon, first.lat, p.lon, p.lat)) for p in ranked[1:]}
    order = {p.id: i for i, p in enumerate(ranked)}
    while remaining:
        pid = max(remaining, key=lambda k: (remaining[k][1], -order[k]))
        chosen, dist = remaining.pop(pid)
        result[pid] = int(dist)
        for k, (p, d) in remaining.items():
            nd = haversine_m(chosen.lon, chosen.lat, p.lon, p.lat)
            if nd < d:
                remaining[k] = (p, nd)
    return result


def exclusion_for(
    place: RawPlace,
    match: Match,
    *,
    base: Exclusion | None,
    duplicate: bool,
    mismatch: bool,
) -> Exclusion | None:
    """One reason per location, most fundamental first."""
    if base is not None:
        return base
    if duplicate:
        return Exclusion.DUPLICATE
    if mismatch:
        return Exclusion.NAME_MISMATCH
    if match is Match.NAME:
        return Exclusion.NAME_ONLY
    return None


def clean_brand(
    brand: Brand, members: Sequence[tuple[RawPlace, Match]], t: Thresholds
) -> list[Location]:
    mismatch = {p.id: is_name_mismatch(p, m, brand) for p, m in members}
    ranked = sorted(members, key=lambda m: rank_key(m[0], m[1], mismatch[m[0].id]))
    base = {p.id: base_exclusion(p, t.min_confidence) for p, _ in ranked}
    # Duplicates are found among every plausible record, so re-including name-only
    # matches later does not bring back copies of stores that are already in.
    candidates = [p for p, _ in ranked if base[p.id] is None]
    duplicates = find_duplicates(candidates, t.duplicate_m)
    excluded = {
        p.id: exclusion_for(
            p, m, base=base[p.id], duplicate=p.id in duplicates, mismatch=mismatch[p.id]
        )
        for p, m in ranked
    }
    spread = spread_distances([p for p, _ in ranked if excluded[p.id] is None])

    locations = []
    for place, match in ranked:
        locations.append(
            Location(
                place=place,
                brand_id=brand.id,
                match=match,
                excluded=excluded[place.id],
                duplicate_of=duplicates.get(place.id),
                spread_m=spread.get(place.id),
            )
        )
    return locations


@dataclass(frozen=True, slots=True)
class CleanResult:
    brands: dict[str, Brand]
    locations: dict[str, list[Location]]  # by brand id, best-ranked first
    aliases: dict[str, str]


def clean(places: Sequence[RawPlace], t: Thresholds) -> CleanResult:
    brands, brand_of = group_brands(places)
    aliases = name_aliases(places, brands, brand_of, t.min_confidence)
    by_name = match_by_name(places, brand_of, aliases)

    members: dict[str, list[tuple[RawPlace, Match]]] = defaultdict(list)
    for place in places:
        if place.id in brand_of:
            members[brand_of[place.id]].append((place, Match.BRAND))
        elif place.id in by_name:
            members[by_name[place.id]].append((place, Match.NAME))

    locations: dict[str, list[Location]] = {}
    for bid in sorted(members):
        cleaned = clean_brand(brands[bid], members[bid], t)
        if len(cleaned) >= t.min_brand_locations and any(not loc.excluded for loc in cleaned):
            locations[bid] = cleaned
    kept_brands = {bid: brands[bid] for bid in locations}
    return CleanResult(brands=kept_brands, locations=locations, aliases=aliases)
