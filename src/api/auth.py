from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import HTTPException, Request, Response, status

from src.config import Settings, get_settings

DEMO_AUTH_COOKIE_NAME = "lime_demo_auth"
COOKIE_MAX_AGE_SECONDS = 30 * 24 * 3600


def get_request_settings(request: Request) -> Settings:
    """Return Settings attached to app state or fall back to cached env settings."""
    app_state_settings: object = getattr(request.app.state, "settings", None)
    if isinstance(app_state_settings, Settings):
        return app_state_settings
    return get_settings()


def _signing_key(settings: Settings) -> bytes:
    """Derive an HMAC-SHA256 signing key bound to cookie_secret and current passphrase."""
    base_secret = settings.cookie_secret or settings.demo_access_password
    material = f"lime-connect-demo-auth:{base_secret}:{settings.demo_access_password}"
    return hashlib.sha256(material.encode("utf-8")).digest()


def verify_password(candidate: str, settings: Settings | None = None) -> bool:
    """Verify a candidate passphrase against DEMO_ACCESS_PASSWORD in constant time."""
    cfg = settings if settings is not None else get_settings()
    expected = cfg.demo_access_password
    if not expected:
        return True
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def create_auth_token(settings: Settings, *, now: int | None = None) -> str:
    """Create a signed, expiring session token for the demo auth cookie."""
    current_ts = int(time.time()) if now is None else now
    expires_at = str(current_ts + COOKIE_MAX_AGE_SECONDS)
    signature = hmac.new(
        _signing_key(settings),
        expires_at.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{expires_at}.{signature}"


def verify_auth_token(token: str, settings: Settings, *, now: int | None = None) -> bool:
    """Validate an HMAC-SHA256 signed demo auth cookie token and its expiration."""
    if not settings.demo_access_password:
        return True
    parts = token.split(".")
    if len(parts) != 2:
        return False
    expires_str, provided_sig = parts
    try:
        expires_at = int(expires_str)
    except ValueError:
        return False
    current_ts = int(time.time()) if now is None else now
    if expires_at < current_ts:
        return False
    expected_sig = hmac.new(
        _signing_key(settings),
        expires_str.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


def _is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    first_proto = forwarded_proto.split(",")[0].strip().lower()
    return first_proto == "https" or request.url.scheme == "https"


def set_auth_cookie(response: Response, request: Request, token: str) -> None:
    """Attach the 30-day HttpOnly signed demo auth cookie to a response."""
    response.set_cookie(
        key=DEMO_AUTH_COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE_SECONDS,
        path="/",
        secure=_is_https_request(request),
        httponly=True,
        samesite="lax",
    )


def is_authenticated(request: Request, settings: Settings) -> bool:
    """Return True if auth is disabled or the request carries a valid header/cookie."""
    if not settings.demo_access_password:
        return True

    header_password = request.headers.get("X-Demo-Password")
    if header_password and verify_password(header_password, settings):
        return True

    cookie_token = request.cookies.get(DEMO_AUTH_COOKIE_NAME)
    return bool(cookie_token and verify_auth_token(cookie_token, settings))


def require_demo_auth(request: Request) -> None:
    """Enforce demo passphrase auth when DEMO_ACCESS_PASSWORD is configured."""
    settings = get_request_settings(request)
    if settings.demo_access_password and not is_authenticated(request, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
