"""Application factory for the onboarding workspace."""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.auth import bootstrap, bootstrap_super_admin, bootstrap_test_hr, current_user
from app.core.config import ROOT, MissingDatabaseConfiguration, Settings
from app.core.middleware import RequestSecurity
from app.extraction.pipeline import DocumentPipeline
from app.repositories.database import initialize
from app.schemas.responses import ErrorResponse

load_dotenv(ROOT / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("aido")


def create_app():
    settings = Settings.load()

    @asynccontextmanager
    async def lifespan(app):
        os.umask(0o077)
        app.state.setup_required = False
        try:
            settings.validate()
        except MissingDatabaseConfiguration:
            app.state.setup_required = True
            log.error("Persistent PostgreSQL is not configured. Set DATABASE_URL and redeploy.")
            yield
            return
        from app.engine.storage import initialize as initialize_engine

        initialize_engine()
        initialize()
        from app.repositories.feature_schema import initialize as initialize_features

        initialize_features()
        from app.services.context_index import initialize as initialize_context_index

        initialize_context_index()
        from app.engine.storage import columns
        from app.repositories.database import connection

        with connection() as db:
            if "account_version" not in columns(db, "users"):
                db.execute(
                    "ALTER TABLE users ADD COLUMN account_version INTEGER NOT NULL DEFAULT 1"
                )
            from app.engine.records import ensure

            ensure(db)
        bootstrap_super_admin()
        if not os.getenv("SUPER_ADMIN_EMAIL"):
            bootstrap()
        bootstrap_test_hr()
        app.state.pipeline = DocumentPipeline(settings)
        app.state.pipeline.ready()
        import asyncio
        from contextlib import suppress

        from app.engine.delivery import install as install_delivery
        from app.engine.domain import install as install_domain
        from app.engine.jobs import worker

        install_delivery()
        install_domain()
        background = asyncio.create_task(worker())
        context_background = None
        if os.getenv("QDRANT_URL", "").strip():
            from app.services.context_index import worker as context_worker

            context_background = asyncio.create_task(context_worker())
        try:
            yield
        finally:
            tasks = [background] + ([context_background] if context_background else [])
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        title="AI.DO Agentic",
        version="4.0.0",
        description="Agent-only onboarding with catalog tools and one reviewed action pipeline.",
        lifespan=lifespan,
        responses={
            code: {"model": ErrorResponse}
            for code in (401, 403, 404, 409, 413, 415, 422, 429, 500, 502, 503, 504)
        },
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.setup_required = False

    @app.middleware("http")
    async def require_storage(request, call_next):
        if app.state.setup_required:
            if request.url.path == "/health/live":
                return JSONResponse({"status": "running", "ready": False})
            if request.url.path == "/":
                return FileResponse(ROOT / "app/static/server_setup.html", status_code=503)
            return JSONResponse(
                {
                    "detail": "Server setup required. Configure DATABASE_URL in Render Environment and redeploy."
                },
                status_code=503,
            )
        return await call_next(request)

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(settings.trusted_hosts),
        www_redirect=False,
    )
    app.add_middleware(RequestSecurity, settings=settings)
    from app.api import agent_records, agent_v2, auth, conversations

    for router in (auth.router, conversations.router, agent_v2.router, agent_records.router):
        app.include_router(router)
    from app.core.features import flags

    if flags()["FEATURE_GOOGLE_LOGIN"]:
        from app.api.google_login import router as google_router

        app.include_router(google_router)

    @app.get("/api/features", include_in_schema=False)
    def feature_flags():
        return flags()

    @app.get("/login", include_in_schema=False)
    def invited_login():
        built = ROOT / "app/static/react/index.html"
        return (
            FileResponse(built)
            if built.is_file()
            else HTMLResponse("frontend not built", status_code=503)
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse(
            {
                "detail": exc.detail,
                "request_id": getattr(request.state, "request_id", ""),
            },
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValidationError)
    async def validation(request, exc):
        errors = [
            {"field": ".".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()
        ]
        return JSONResponse(
            {
                "detail": "Check the supplied fields.",
                "errors": errors,
                "request_id": getattr(request.state, "request_id", ""),
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected(request, exc):
        rid = getattr(request.state, "request_id", "")
        log.error("request_id=%s error_type=%s", rid, type(exc).__name__)
        return JSONResponse(
            {
                "detail": "The request could not be completed. Use the request ID to contact the operator.",
                "request_id": rid,
            },
            status_code=500,
        )

    @app.get("/", include_in_schema=False)
    def index():
        built = ROOT / "app/static/react/index.html"
        if not built.is_file():
            return HTMLResponse("frontend not built", status_code=503)
        return FileResponse(built)

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(ROOT / "app/static/favicon.svg", media_type="image/svg+xml")

    @app.get("/health/live", tags=["Health"], summary="Check that the application is running")
    def live():
        return {"status": "ok"}

    @app.get(
        "/health/ready",
        tags=["Health"],
        summary="Check local database/configuration and OCR readiness",
    )
    def ready():
        from app.repositories.database import connection

        with connection() as db:
            db.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    @app.get("/api/system/status", tags=["System"])
    def status(user=Depends(current_user)):
        return {
            "document_mode": settings.document_mode,
            "classifier": settings.classifier,
            "single_server": True,
        }

    @app.get("/openapi.json", include_in_schema=False)
    def schema(user=Depends(current_user)):
        if not settings.api_docs:
            raise HTTPException(404, "API docs are disabled.")
        return JSONResponse(app.openapi())

    @app.get("/docs", include_in_schema=False)
    def docs(user=Depends(current_user)):
        if not settings.api_docs:
            raise HTTPException(404, "API docs are disabled.")
        return HTMLResponse(
            '<!doctype html><html><head><title>AI.DO API</title><link rel="stylesheet" href="/assets/api-docs/swagger-ui.css"></head><body><div id="swagger-ui"></div><script src="/assets/api-docs/swagger-ui-bundle.js"></script><script src="/assets/api-docs/init.js"></script></body></html>'
        )

    original_openapi = app.openapi

    def documented_openapi():
        schema = original_openapi()
        for path in schema.get("paths", {}).values():
            for operation in path.values():
                if isinstance(operation, dict):
                    for parameter in operation.get("parameters", []):
                        if parameter.get("name") == "X-CSRF-Token":
                            parameter["required"] = True
        return schema

    app.openapi = documented_openapi
    app.mount(
        "/assets/react",
        StaticFiles(directory=ROOT / "app/static/react", check_dir=False),
        name="react-assets",
    )
    app.mount(
        "/assets/api-docs",
        StaticFiles(directory=ROOT / "app/static/api-docs"),
        name="api-docs-assets",
    )

    @app.get("/assets/favicon.svg", include_in_schema=False)
    def asset_favicon():
        return FileResponse(ROOT / "app/static/favicon.svg", media_type="image/svg+xml")

    return app


app = create_app()
