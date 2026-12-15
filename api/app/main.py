"""Radius API: serves the prebuilt city data and validates + renders exports.

The map and brand search work from static files alone; this service owns the
platform rules and the export formats.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import export
from app.data import Dataset, load_dataset
from app.logs import configure_logging
from app.platforms import PLATFORMS, PlatformId
from app.rules import check_platform, select_locations
from app.units import Unit, format_number, to_meters

log = logging.getLogger("radius.api")

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "web" / "public" / "data"
Reason = Literal["closed", "low_confidence", "duplicate", "name_mismatch", "name_only"]


class ExportRequest(BaseModel):
    brand: str = Field(min_length=1, max_length=200)
    platform: PlatformId
    radius: float = Field(gt=0, le=1000)
    unit: Unit
    include: list[Reason] = Field(default_factory=list, max_length=5)
    drop: list[str] = Field(default_factory=list, max_length=5000)
    thin: bool = False
    format: Literal["csv", "paste", "geojson"] = "csv"
    campaign: str | None = Field(default=None, max_length=120)


class ExportBlockedError(Exception):
    def __init__(self, violations: list[dict[str, Any]]) -> None:
        self.violations = violations


def create_app(data_dir: Path | None = None) -> FastAPI:
    directory = data_dir or Path(os.environ.get("RADIUS_DATA_DIR", DEFAULT_DATA_DIR))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
        # Fail fast: a broken data file should fail the health check, not requests.
        app.state.dataset = load_dataset(directory)
        log.info(
            "data loaded",
            extra={"release": app.state.dataset.meta["release"], "dir": str(directory)},
        )
        yield

    app = FastAPI(title="Radius API", version="0.1.0", lifespan=lifespan)
    origins = [o for o in os.environ.get("RADIUS_ALLOWED_ORIGINS", "*").split(",") if o]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        expose_headers=["Content-Disposition", "X-Location-Count"],
    )

    @app.middleware("http")
    async def request_log(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        log.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )
        return response

    @app.exception_handler(ExportBlockedError)
    async def blocked(_: Request, exc: ExportBlockedError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": "platform_rule",
                "message": exc.violations[0]["message"],
                "violations": exc.violations,
            },
        )

    def dataset(request: Request) -> Dataset:
        ds: Dataset = request.app.state.dataset
        return ds

    @app.get("/healthz")
    def healthz(request: Request) -> dict[str, str]:
        return {"status": "ok", "release": dataset(request).meta["release"]}

    @app.get("/api/brands")
    def brands(request: Request) -> list[dict[str, Any]]:
        return [_as_dict(b) for b in dataset(request).brands]

    @app.get("/api/brands/{brand_id}/locations")
    def locations(request: Request, brand_id: str) -> list[dict[str, Any]]:
        ds = dataset(request)
        if brand_id not in ds.locations:
            raise HTTPException(404, f"Unknown brand '{brand_id}'")
        return [_as_dict(loc) for loc in ds.locations[brand_id]]

    @app.post("/api/export")
    def export_targets(request: Request, body: ExportRequest) -> Response:
        ds = dataset(request)
        brand = ds.brand(body.brand)
        if brand is None:
            raise HTTPException(404, f"Unknown brand '{body.brand}'")
        platform = PLATFORMS[body.platform]
        selected = select_locations(
            ds.locations[brand.id],
            include=body.include,
            drop=body.drop,
            thin=body.thin,
            radius_m=to_meters(body.radius, body.unit),
        )
        violations = check_platform(platform, body.radius, body.unit, len(selected))
        if violations:
            log.info("export blocked", extra={"rules": [v.rule for v in violations]})
            raise ExportBlockedError([_as_dict(v) for v in violations])

        city = ds.meta["city"]["name"]
        campaign = body.campaign or f"Radius - {brand.name} - {city}"
        content, media_type = export.render(
            body.format,
            body.platform,
            selected,
            body.radius,
            body.unit,
            brand=brand.name,
            campaign=campaign,
        )
        ext = {"csv": "csv", "paste": "txt", "geojson": "geojson"}[body.format]
        filename = (
            f"radius-{brand.id}-{body.platform.value}-"
            f"{format_number(body.radius)}{body.unit.value}.{ext}"
        )
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Location-Count": str(len(selected)),
            },
        )

    return app


def _as_dict(obj: Any) -> dict[str, Any]:
    return {name: getattr(obj, name) for name in obj.__dataclass_fields__}


app = create_app()
