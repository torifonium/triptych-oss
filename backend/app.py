"""Collector: thin FastAPI proxy for triptych.

Stateless aside from the SQLite response cache.
Serves the built frontend (`dist/`) alongside `/api/*` for a same-origin setup.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Awaitable, Callable, Optional

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import errors, features
from .dto import FeaturesInfo, HealthResponse
from .watch import notifier

BACKEND_DIR = Path(__file__).resolve().parent
DIST_DIR = BACKEND_DIR.parent / "dist"

TOKEN_ENV_VAR = "TRIPTYCH_TOKEN"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787
LOOPBACK = ("127.0.0.1", "::1")


def get_auth_token() -> Optional[str]:
    """Reads the bearer token requirement from the environment at call time.

    Read lazily (not at import time) so tests can set/unset the env var
    per-case without reloading the module.
    """
    token = os.environ.get(TOKEN_ENV_VAR)
    return token or None


def _from_this_machine(request: Request) -> bool:
    """A caller on this machine, under one of its own names, that is not a page of another site.

    The name: a foreign one can be pointed at 127.0.0.1 (DNS rebinding). Sec-Fetch-Site: a page may post a
    form to any address without asking it first, and only the browser knows whose page it was.
    """
    name = request.url.hostname or ""
    return (
        request.client is not None
        and request.client.host in LOOPBACK
        and (name in ("localhost", *LOOPBACK) or name.endswith(".localhost"))
        and request.headers.get("sec-fetch-site", "none") in ("none", "same-origin")
    )


@asynccontextmanager
async def _lifespan(_: FastAPI):
    task = None
    if notifier.should_run():
        task = asyncio.create_task(notifier.loop())
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def create_app() -> FastAPI:
    from .api import catalog, catalog_jobs, kakuyomu, narou, ndl, openbd, search, stations, watch

    app = FastAPI(title="triptych collector", lifespan=_lifespan, openapi_url=None)
    if features.anilist_enabled():
        from .api import anilist

        app.include_router(anilist.router)
    if features.syoboi_enabled():
        from .api import syoboi

        app.include_router(syoboi.router)
    for module in (narou, openbd, ndl, kakuyomu, search, catalog, catalog_jobs, stations, watch):
        app.include_router(module.router)

    @app.middleware("http")
    async def api_guard_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # the routed path: request.url is put together from the Host header, which the caller writes
        if request.scope["path"].startswith("/api"):
            token = get_auth_token()
            if token is None and not _from_this_machine(request):
                return JSONResponse(
                    status_code=403, content={"detail": f"only this machine may call the API unless {TOKEN_ENV_VAR} is set"}
                )
            header = request.headers.get("authorization", "")
            if token and not secrets.compare_digest(header.encode("latin-1"), f"Bearer {token}".encode()):
                return JSONResponse(
                    status_code=401, content={"detail": "unauthorized"}
                )
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        # Routers record failures via `errors.record_adapter_error`; read the
        # module attribute at request time rather than binding it at import.
        return HealthResponse(
            status="ok",
            errors=dict(errors.last_adapter_errors),
            features=FeaturesInfo(anilist=features.anilist_enabled(), syoboi=features.syoboi_enabled()),
        )

    if DIST_DIR.is_dir():
        app.mount(
            "/", StaticFiles(directory=str(DIST_DIR), html=True), name="frontend"
        )

    return app


app = create_app()


def main() -> None:
    import uvicorn

    host = os.environ.get("TRIPTYCH_HOST", DEFAULT_HOST)
    port = int(os.environ.get("TRIPTYCH_PORT", str(DEFAULT_PORT)))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
