"""The committed data files must be exactly what the pipeline produces from the snapshot."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipeline import config
from pipeline.build import OUTPUT_FILES, ValidationError, build, validate


@pytest.mark.skipif(not config.RAW_PLACES.exists(), reason="no raw snapshot")
def test_build_reproduces_committed_files(tmp_path: Path) -> None:
    report = tmp_path / "quality-report.md"
    build(config.RAW_DIR, tmp_path, report)
    for name in OUTPUT_FILES:
        assert (tmp_path / name).read_bytes() == (config.OUT_DIR / name).read_bytes(), name
    assert report.read_text() == config.QUALITY_REPORT.read_text()


def _brand(bid: str) -> dict[str, object]:
    return {"id": bid}


def _row(pid: str, lon: float = -122.42, excluded: str | None = None) -> list[object]:
    return [pid, "X", lon, 37.77, None, 0.9, "open", "brand", excluded, None, None, "meta"]


def _valid() -> tuple[list[dict[str, object]], dict[str, list[list[object]]]]:
    brands = [_brand(f"b{i}") for i in range(60)]
    places = {f"b{i}": [_row(f"p{i}-{j}") for j in range(20)] for i in range(60)}
    return brands, places


def test_validate_accepts_sane_output() -> None:
    validate(*_valid())


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda b, p: b.pop(), "brands"),
        (lambda b, p: p["b0"].append(_row("p0-0")), "repeated id"),
        (lambda b, p: p["b0"].append(_row("far", lon=-120.0)), "outside the city"),
        (lambda b, p: p["b0"].append(_row("d", excluded="duplicate")), "no duplicate_of"),
        (lambda b, p: [p[k].clear() for k in p], "locations"),
    ],
)
def test_validate_fails_loudly(mutate, message: str) -> None:  # type: ignore[no-untyped-def]
    brands, places = _valid()
    mutate(brands, places)
    with pytest.raises(ValidationError, match=message):
        validate(brands, places)
