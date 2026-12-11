"""Account authentication and session verification."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import sqlite3
import time
from typing import Annotated, Literal, Self
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
import jwt
from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator

from user_account_service.config import AccountSettings, origin_from_url
from user_account_service.db import connect, now_iso, write

_ISSUER = "canastape-account"
_COOKIE = "canastape_session"
_SESSION_SECONDS = 7 * 24 * 60 * 60
_PASSWORD_HASHER = PasswordHasher()
_DUMMY_HASH = _PASSWORD_HASHER.hash("unused login timing placeholder")
_BEARER = HTTPBearer(scheme_name="BearerAuth", auto_error=False)
_SESSION_COOKIE = APIKeyCookie(name=_COOKIE, scheme_name="CookieAuth", auto_error=False)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class User(BaseModel):
    user_id: str
    email: EmailStr
    display_name: str | None
    created_at: datetime
    updated_at: datetime


class LoginInput(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=256)]

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, result: object) -> object:
        return result.strip().lower() if isinstance(result, str) else result


class RegisterInput(LoginInput):
    password: Annotated[str, Field(min_length=12, max_length=256)]
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None


class Session(BaseModel):
    user: User
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class AccountError(BaseModel):
    detail: str


ORIGIN_REQUIREMENT = (
    "Send a matching Origin or Referer. When neither header is present, send "
    "X-Requested-With: fetch. Cross-site browser requests are rejected."
)
CSRF_PARAMETER = {
    "parameters": [
        {
            "name": "X-Requested-With",
            "in": "header",
            "required": False,
            "description": "Alternative when both Origin and Referer are absent.",
            "schema": {"type": "string", "enum": ["fetch"]},
        }
    ]
}


@dataclass(frozen=True)
class Principal:
    user: User
    jti: str
    expires_at: int

    @property
    def user_id(self) -> str:
        return self.user.user_id

    @classmethod
    def from_row(cls, user: sqlite3.Row, jti: str, expires_at: int) -> Self:
        return cls(User.model_validate(dict(user)), jti, expires_at)


def _settings(request: Request) -> AccountSettings:
    settings: AccountSettings = request.app.state.settings
    return settings


def _unauthorized(detail: str = "Invalid session") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def _check_csrf(request: Request, settings: AccountSettings) -> None:
    if request.headers.get("sec-fetch-site") != "cross-site":
        if settings.public_origin is not None:
            target = origin_from_url(settings.public_origin)
        else:
            target = origin_from_url(f"{request.url.scheme}://{request.url.netloc}")
        if "origin" in request.headers:
            source = origin_from_url(request.headers["origin"])
        elif "referer" in request.headers:
            source = origin_from_url(request.headers["referer"], allow_path=True)
        else:
            if request.headers.get("x-requested-with") == "fetch":
                return
            source = None
        if source is not None and source == target:
            return
    raise HTTPException(403, "Request origin is not allowed")


def authenticated_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(_BEARER)],
    cookie: Annotated[str | None, Security(_SESSION_COOKIE)],
) -> Principal:
    settings = _settings(request)
    if "authorization" in request.headers:
        token = credentials.credentials if credentials is not None else None
    else:
        token = cookie
        if token is not None and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            _check_csrf(request, settings)
    if not token:
        raise _unauthorized()
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            issuer=_ISSUER,
            options={"require": ["sub", "email", "iss", "iat", "exp", "jti"]},
        )
    except jwt.InvalidTokenError:
        raise _unauthorized() from None

    with closing(connect(settings.db_path)) as connection:
        row = connection.execute(
            """
            SELECT user_id, email, display_name, created_at, updated_at
            FROM users WHERE user_id = ? AND email = ?
              AND NOT EXISTS (SELECT 1 FROM revoked_sessions WHERE jti = ?)
            """,
            (claims["sub"], claims["email"], claims["jti"]),
        ).fetchone()
    if row is None:
        raise _unauthorized()
    return Principal.from_row(row, claims["jti"], int(claims["exp"]))


def _issue_session(user: User, settings: AccountSettings, response: Response) -> Session:
    issued_at = int(time.time())
    token = jwt.encode(
        {
            "sub": user.user_id,
            "email": user.email,
            "iss": _ISSUER,
            "iat": issued_at,
            "exp": issued_at + _SESSION_SECONDS,
            "jti": uuid4().hex,
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    response.set_cookie(
        _COOKIE,
        token,
        max_age=_SESSION_SECONDS,
        path="/",
        samesite="lax",
        httponly=True,
        secure=settings.cookie_secure,
    )
    return Session(user=user, access_token=token)


@router.post(
    "/register",
    status_code=201,
    operation_id="registerAccount",
    description=ORIGIN_REQUIREMENT,
    openapi_extra=CSRF_PARAMETER,
    responses={403: {"model": AccountError}, 409: {"model": AccountError}, 429: {"description": "Rate limit exceeded"}},
)
def register(body: RegisterInput, request: Request, response: Response) -> Session:
    settings = _settings(request)
    _check_csrf(request, settings)
    user_id = uuid4().hex
    timestamp = now_iso()
    password_hash = _PASSWORD_HASHER.hash(body.password)
    try:
        with closing(connect(settings.db_path)) as connection, write(connection):
            connection.execute(
                "INSERT INTO users (user_id,email,password_hash,display_name,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                (user_id, body.email, password_hash, body.display_name, timestamp, timestamp),
            )
    except sqlite3.IntegrityError as error:
        if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise HTTPException(409, "Email is already registered") from None
        raise
    user = User(
        user_id=user_id,
        email=body.email,
        display_name=body.display_name,
        created_at=datetime.fromisoformat(timestamp),
        updated_at=datetime.fromisoformat(timestamp),
    )
    return _issue_session(user, settings, response)


@router.post(
    "/login",
    operation_id="loginAccount",
    description=ORIGIN_REQUIREMENT,
    openapi_extra=CSRF_PARAMETER,
    responses={401: {"model": AccountError}, 403: {"model": AccountError}, 429: {"description": "Rate limit exceeded"}},
)
def login(body: LoginInput, request: Request, response: Response) -> Session:
    settings = _settings(request)
    _check_csrf(request, settings)
    with closing(connect(settings.db_path)) as connection:
        record = connection.execute(
            "SELECT user_id,email,password_hash,display_name,created_at,updated_at FROM users WHERE email = ?",
            (body.email,),
        ).fetchone()
    try:
        correct: bool = _PASSWORD_HASHER.verify(
            record["password_hash"] if record is not None else _DUMMY_HASH, body.password
        )
    except (InvalidHashError, VerificationError):
        correct = False
    if record is None or not correct:
        raise _unauthorized("Invalid email or password")
    return _issue_session(User.model_validate(dict(record)), settings, response)


@router.post(
    "/logout",
    status_code=204,
    operation_id="logoutAccount",
    description=f"Cookie-authenticated logout requires an origin check. {ORIGIN_REQUIREMENT}",
    openapi_extra=CSRF_PARAMETER,
    responses={401: {"model": AccountError}, 403: {"model": AccountError}},
)
def logout(request: Request, principal: Annotated[Principal, Depends(authenticated_user)]) -> Response:
    settings = _settings(request)
    with closing(connect(settings.db_path)) as connection, write(connection):
        connection.execute("DELETE FROM revoked_sessions WHERE expires_at <= ?", (int(time.time()),))
        connection.execute(
            "INSERT OR IGNORE INTO revoked_sessions (jti, expires_at) VALUES (?, ?)",
            (principal.jti, principal.expires_at),
        )
    response = Response(status_code=204)
    response.delete_cookie(_COOKIE, path="/", samesite="lax", httponly=True, secure=settings.cookie_secure)
    return response


@router.get("/me", operation_id="getAccountUser", responses={401: {"model": AccountError}})
def me(principal: Annotated[Principal, Depends(authenticated_user)]) -> User:
    return principal.user
