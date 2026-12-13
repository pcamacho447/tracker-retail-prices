"""FastAPI entry point for CanastaPE accounts."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, closing
import sqlite3

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, generate_latest
from pydantic import BaseModel
from starlette.routing import BaseRoute

from user_account_service import account, identity
from user_account_service.config import AccountSettings
from user_account_service.db import connect, migrate

PRIVATE_HEADERS = {"Cache-Control": "no-store, private"}


class HealthResponse(BaseModel):
    status: str = "ok"


def create_app(settings: AccountSettings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        resolved = settings if settings is not None else AccountSettings.from_env()
        resolved.validate()
        migrate(resolved.db_path)
        application.state.settings = resolved
        yield

    application = FastAPI(
        title="CanastaPE User Accounts",
        version="1.0.0",
        lifespan=lifespan,
        redirect_slashes=False,
        description=(
            "Authentication uses a bearer token or the HttpOnly canastape_session cookie. "
            "Cookie-authenticated POST, PUT, PATCH and DELETE requests require an origin check. "
            f"{identity.ORIGIN_REQUIREMENT}"
        ),
    )
    registry = CollectorRegistry()
    requests = Counter(
        "account_http_requests_total",
        "HTTP requests to the account service",
        ("route", "method", "status"),
        registry=registry,
    )

    @application.middleware("http")
    async def account_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        if request.url.path.startswith(("/api/v1/auth", "/api/v1/account")):
            response.headers["Cache-Control"] = PRIVATE_HEADERS["Cache-Control"]
            route = request.scope.get("route")
            path = str(getattr(route, "path", "unmatched")) if isinstance(route, BaseRoute) else "unmatched"
            method = request.method if request.method in {"GET", "POST", "PUT", "PATCH", "DELETE"} else "other"
            requests.labels(route=path, method=method, status=str(response.status_code)).inc()
        return response

    @application.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's raw input can include credentials or private account data.
        detail = [{"loc": error["loc"], "msg": "Invalid input", "type": error["type"]} for error in exc.errors()]
        return JSONResponse({"detail": detail}, status_code=422, headers=PRIVATE_HEADERS)

    @application.exception_handler(sqlite3.Error)
    async def storage_unavailable(_request: Request, _exc: sqlite3.Error) -> JSONResponse:
        return JSONResponse({"detail": "Account storage unavailable"}, status_code=503, headers=PRIVATE_HEADERS)

    @application.exception_handler(Exception)
    async def internal_error(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Internal server error"}, status_code=500, headers=PRIVATE_HEADERS)

    @application.get("/api/v1/account/health", operation_id="getAccountHealth")
    def health(request: Request) -> HealthResponse:
        account_settings: AccountSettings = request.app.state.settings
        with closing(connect(account_settings.db_path)) as connection:
            connection.execute("SELECT version FROM schema_migrations LIMIT 1").fetchone()
        return HealthResponse()

    @application.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    application.include_router(identity.router)
    application.include_router(account.router)
    return application


app = create_app()
