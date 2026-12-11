from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from urllib.parse import urlsplit


def origin_from_url(value: str, *, allow_path: bool = False) -> tuple[str, str, int] | None:
    if not value or any(character.isspace() or ord(character) < 32 for character in value):
        return None
    try:
        parsed = urlsplit(value)
        host, port = parsed.hostname, parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not host or "@" in parsed.netloc:
        return None
    if not allow_path and (parsed.path or "?" in value or "#" in value):
        return None
    return parsed.scheme, host, port if port is not None else (443 if parsed.scheme == "https" else 80)


@dataclass(frozen=True)
class AccountSettings:
    db_path: Path
    jwt_secret: str = field(repr=False)
    cookie_secure: bool = True
    public_origin: str | None = None

    def validate(self) -> None:
        if len(self.jwt_secret.strip()) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 characters")
        if self.public_origin is not None and origin_from_url(self.public_origin) is None:
            raise ValueError("ACCOUNT_PUBLIC_ORIGIN must be an HTTP(S) origin")

    @classmethod
    def from_env(cls) -> AccountSettings:
        cookie_secure = os.environ.get("COOKIE_SECURE", "true").strip().lower()
        if cookie_secure not in {"true", "1", "yes", "false", "0", "no"}:
            raise ValueError("COOKIE_SECURE must be a boolean")
        return cls(
            db_path=Path(os.environ.get("ACCOUNT_DB_PATH", "/data/accounts.sqlite")),
            jwt_secret=os.environ.get("JWT_SECRET", ""),
            cookie_secure=cookie_secure in {"true", "1", "yes"},
            public_origin=os.environ.get("ACCOUNT_PUBLIC_ORIGIN") or None,
        )
