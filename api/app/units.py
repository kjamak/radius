from __future__ import annotations

from enum import StrEnum


class Unit(StrEnum):
    MI = "mi"
    KM = "km"


METERS_PER_UNIT = {Unit.MI: 1609.344, Unit.KM: 1000.0}


def to_meters(value: float, unit: Unit) -> float:
    return value * METERS_PER_UNIT[unit]


def format_number(value: float, decimals: int = 2) -> str:
    """1.0 -> '1', 0.630 -> '0.63', 1.255 -> '1.25' (fixed decimals, trailing zeros cut)."""
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return text or "0"
