import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.deps import BACKGROUND_HEADER, CSRF_HEADER
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.services.auth import AuthService
from app.services.rate_limit import LoginRateLimiter
from app.storage import FileStorage

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent.parent

API_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    # SAMEORIGIN (not DENY): the app embeds its own PDFs in an <iframe>.
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}

# The SPA is first-party only: no third-party scripts, styles, fonts or connections.
# 'unsafe-inline' for styles is needed by Recharts/React inline style attributes.
SPA_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; "
    "img-src 'self' data: blob:; "
    "connect-src 'self'; "
    "frame-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'self'"
)


def _resolve(path_value: str) -> Path:
    p = Path(path_value)
    return p if p.is_absolute() else BACKEND_DIR / p


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(
        title="Kitchen Order System",
        version="1.0.0",
        docs_url="/docs" if settings.app_env != "production" else None,
        openapi_url="/openapi.json" if settings.app_env != "production" else None,
        redoc_url=None,
    )
    install_error_handlers(app)

    app.state.settings = settings
    app.state.storage = FileStorage(_resolve(settings.storage_dir))
    app.state.auth_service = AuthService(
        settings,
        LoginRateLimiter(
            settings.login_max_attempts, settings.login_window_seconds, settings.login_lockout_max_seconds
        ),
    )

    # Restrictive CORS: only the configured origins, with credentials for the cookie session.
    # In production the SPA is served from this same origin, so CORS is rarely exercised at all.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", CSRF_HEADER, BACKGROUND_HEADER],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/") or request.url.path in ("/docs", "/openapi.json"):
            for name, value in API_SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
        else:
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "same-origin")
            response.headers.setdefault("Content-Security-Policy", SPA_CSP)
        return response

    app.include_router(api_router, prefix="/api/v1")

    if settings.frontend_dist:
        _mount_frontend(app, _resolve(settings.frontend_dist))
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built single-page app from the same origin as the API.

    - `/assets/*` are content-hashed Vite bundles: cached for a year.
    - Any other non-API path returns `index.html` (client-side routing) with `no-store`,
      or the matching static file from the build (fonts, favicon) when one exists.
    - Nothing under the private storage directory is ever reachable from here.
    """
    index = dist / "index.html"
    if not index.is_file():
        logger.warning("FRONTEND_DIST=%s has no index.html; the API runs without the UI", dist)
        return

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"code": "not_found", "message": "לא נמצא"})
        candidate = (dist / full_path).resolve() if full_path else index
        if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
            headers = {"Cache-Control": "public, max-age=86400"}
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-store"}, media_type="text/html")

    # Long-lived cache for hashed assets.
    @app.middleware("http")
    async def asset_cache(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/assets/") and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


app = create_app()
