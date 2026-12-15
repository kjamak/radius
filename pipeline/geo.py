"""Small, dependency-free geometry helpers (city scale, WGS84 lon/lat)."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Iterator

EARTH_RADIUS_M = 6_371_008.8


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance in meters."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


class GridIndex:
    """Uniform grid over a local equirectangular projection.

    Neighbour queries within `cell_m` meters only inspect the 3x3 block of cells
    around a point, so finding all close pairs is ~O(n) instead of O(n²).
    """

    def __init__(self, cell_m: float, ref_lat: float) -> None:
        self.cell_m = cell_m
        self._m_per_deg_lat = math.pi * EARTH_RADIUS_M / 180
        self._m_per_deg_lon = self._m_per_deg_lat * math.cos(math.radians(ref_lat))
        self._cells: dict[tuple[int, int], list[tuple[str, float, float]]] = defaultdict(list)

    def _cell(self, lon: float, lat: float) -> tuple[int, int]:
        x = lon * self._m_per_deg_lon
        y = lat * self._m_per_deg_lat
        return (math.floor(x / self.cell_m), math.floor(y / self.cell_m))

    def add(self, key: str, lon: float, lat: float) -> None:
        self._cells[self._cell(lon, lat)].append((key, lon, lat))

    def within(self, lon: float, lat: float, meters: float) -> Iterator[str]:
        """Keys of indexed points within `meters` (must be <= cell size)."""
        if meters > self.cell_m:
            raise ValueError("query radius larger than grid cell")
        cx, cy = self._cell(lon, lat)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for key, plon, plat in self._cells.get((cx + dx, cy + dy), ()):
                    if haversine_m(lon, lat, plon, plat) <= meters:
                        yield key


def mean_lat(lats: Iterable[float]) -> float:
    values = list(lats)
    return sum(values) / len(values) if values else 0.0
