"""Which locations go into a target list, and whether a platform accepts it. Pure functions."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from app.data import Location
from app.platforms import THIN_FACTOR, Platform
from app.units import Unit, format_number


def select_locations(
    locations: Iterable[Location],
    *,
    include: Iterable[str] = (),
    drop: Iterable[str] = (),
    thin: bool = False,
    radius_m: float = 0.0,
) -> list[Location]:
    """Apply the user's choices to a brand's locations (kept in pipeline order).

    include: exclusion reasons the user switched back on ("closed", ...)
    drop:    ids the user removed by hand
    thin:    drop locations closer than radius x THIN_FACTOR to a better one. Uses the
             pipeline's precomputed spread distance; None means never thinned (the
             brand's anchor location, or a location the user re-included).
    """
    reasons, dropped = set(include), set(drop)
    threshold = radius_m * THIN_FACTOR
    selected = []
    for loc in locations:
        if loc.id in dropped or (loc.excluded and loc.excluded not in reasons):
            continue
        if thin and loc.spread_m is not None and loc.spread_m < threshold:
            continue
        selected.append(loc)
    return selected


@dataclass(frozen=True, slots=True)
class Violation:
    rule: str
    message: str
    source: str | None = None


def check_platform(platform: Platform, radius: float, unit: Unit, count: int) -> list[Violation]:
    """Hard rules: the platform would reject the upload."""
    violations: list[Violation] = []
    lo, hi = platform.min_radius[unit], platform.max_radius[unit]
    if radius < lo:
        violations.append(
            Violation(
                "min_radius",
                f"{platform.label} requires a radius of at least {format_number(lo)} {unit}; "
                f"you chose {format_number(radius)} {unit}.",
                platform.sources["radius"],
            )
        )
    if hi is not None and radius > hi:
        violations.append(
            Violation(
                "max_radius",
                f"{platform.label} allows a radius of at most {format_number(hi)} {unit}; "
                f"you chose {format_number(radius)} {unit}.",
                platform.sources["radius"],
            )
        )
    if count > platform.max_locations:
        violations.append(
            Violation(
                "max_locations",
                f"{platform.label} allows at most {platform.max_locations} locations per "
                f"{platform.locations_scope}; you have {count}. Turn on thinning, raise the "
                f"radius, or split the list across {platform.locations_scope}s.",
                platform.sources["max_locations"],
            )
        )
    if count == 0:
        violations.append(Violation("empty", "There are no locations to export."))
    return violations
