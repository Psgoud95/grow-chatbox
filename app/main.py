"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import router
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging, get_logger, log_event, trace_id_var
from app.core.runtime import prepare_filesystem
from app.services.orchestrator import Orchestrator

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    # Serverless hosts mount the bundle read-only; stage the index in /tmp first.
    staged = prepare_filesystem()
    configure_logging("INFO", settings.data_dir / "logs" / "app.log")
    if staged:
        log_event(logger, "filesystem_staged", **staged)
    try:
        app.state.orchestrator = await asyncio.to_thread(Orchestrator)
    except Exception as exc:  # noqa: BLE001 - health endpoint reports degraded mode
        app.state.orchestrator = None
        app.state.startup_error = str(exc)
        log_event(logger, "startup_failed", error=str(exc)[:300])
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Groww MF FAQ — HDFC Mutual Fund",
        description="Facts-only FAQ assistant over five official Groww pages.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.startup_error = None

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        trace_id_var.set(uuid.uuid4().hex[:12])
        length = request.headers.get("content-length")
        if length and int(length) > 4096:
            return JSONResponse(status_code=413, content={"code": "too_large", "message": "Request is too large."})
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id_var.get()
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return JSONResponse(
                status_code=404,
                content={"code": "not_found", "message": "That endpoint does not exist."},
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": "http_error", "message": str(exc.detail)},
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception):  # pragma: no cover - safety net
        return JSONResponse(
            status_code=500,
            content={"code": "internal_error", "message": "Something went wrong. Please try again."},
        )

    app.include_router(router)

    if settings.web_dist.exists():
        app.mount("/", StaticFiles(directory=str(settings.web_dist), html=True), name="web")
    else:
        @app.get("/")
        async def root():
            return {
                "app": settings.app_name,
                "message": "Frontend build not found. Run `npm install && npm run build` in web/ or use the dev server.",
                "docs": "/docs",
                "health": "/api/health",
            }

    return app


app = create_app()
