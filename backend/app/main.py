import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import models  # noqa: F401  (registers tables on Base.metadata)
from .config import Settings
from .db import Base, make_engine, make_session_factory
from .errors import AppError
from .routers import auth, encounters, recordings, reports, results, users
from .services.ml_client import MLClient
from .services.processing import Worker
from .services.storage import LocalObjectStore

log = logging.getLogger("tb.api")
API_PREFIX = "/api/v1"


def _problem(request: Request, status: int, title: str, detail) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "type": "about:blank",
            "title": title,
            "status": status,
            "detail": detail,
            "request_id": request.state.request_id,
        },
        media_type="application/problem+json",
    )


def create_app(settings: Settings | None = None, ml: MLClient | None = None,
               create_tables: bool = True) -> FastAPI:
    settings = settings or Settings()
    db_path = settings.database_url.removeprefix("sqlite:///")
    if settings.database_url.startswith("sqlite"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = make_engine(settings.database_url)
    if create_tables:
        # Development bootstrap only. Production uses Alembic migrations (SPEC §15).
        Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)
    ml_client = ml or MLClient(settings.ml_base_url, settings.ml_timeout_s)
    store = LocalObjectStore(settings.storage_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        worker = None
        if settings.worker_enabled:
            worker = Worker(session_factory, ml_client, store, settings)
            worker.start()
        yield
        if worker:
            worker.stop()

    app = FastAPI(title="TB screening API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.ml = ml_client
    app.state.store = store

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(AppError)
    async def domain_error(request: Request, exc: AppError):
        if isinstance(exc.detail, dict):
            body = dict(exc.detail)
            title = body.pop("title", exc.title)
            return _problem(request, exc.status_code, title, body)
        return _problem(request, exc.status_code, exc.title, exc.detail)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict):
            body = dict(exc.detail)
            title = body.pop("title", "request failed")
            return _problem(request, exc.status_code, title, body)
        return _problem(request, exc.status_code, str(exc.detail), str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return _problem(request, 422, "validation failed", exc.errors())

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error request_id=%s", request.state.request_id)
        return _problem(request, 500, "internal error", "see server log with this request_id")

    @app.get(f"{API_PREFIX}/health")
    def health():
        return {"status": "ok"}

    for router in (auth.router, users.router, encounters.router, recordings.router,
                   results.router, reports.router):
        app.include_router(router, prefix=API_PREFIX)

    return app


