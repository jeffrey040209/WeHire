"""Opaque cookie authentication. Identity comes only from a verified DB session."""
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import ipaddress
import secrets
import socket
import time

from email_validator import validate_email
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.passwords import SHA256PasswordHasher
from app.db.session import get_db_session
from app.models import AuthSession, LoginRateLimit, Role, User, UserRole

COOKIE_NAME = "wehire_session"
password_hasher = SHA256PasswordHasher()
# Equal-cost verification for unknown accounts; never a usable account credential.
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))


def now() -> datetime:
    return datetime.now(UTC)


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def normalize_email(value: str) -> str:
    return validate_email(value.strip(), check_deliverability=False).normalized.casefold()


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def csrf_token(session_token: str) -> str:
    return hmac.new(session_token.encode(), b"wehire-csrf-v1", hashlib.sha256).hexdigest()


def verify_password(encoded: str, password: str) -> bool:
    return password_hasher.verify(encoded, password)


def role_names(db: Session, user_id: int) -> frozenset[str]:
    return frozenset(db.scalars(select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(UserRole.user_id == user_id)))


def is_administrator(db: Session, user_id: int) -> bool:
    """HR is the highest access level and runs Administration; there is no separate administrator flag."""
    return "hr" in role_names(db, user_id)


@dataclass
class AuthContext:
    user: User
    session: AuthSession
    roles: frozenset[str]
    token: str = field(repr=False)
    is_admin: bool = False


def get_current_auth(request: Request, db: Session = Depends(get_db_session)) -> AuthContext:
    token = request.cookies.get(COOKIE_NAME, "")
    if len(token) != 43:
        raise HTTPException(401, "Authentication required")
    record = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if record is None or record.deleted_at is not None or record.revoked_at is not None or aware(record.expires_at) <= now():
        raise HTTPException(401, "Authentication required")
    user = db.get(User, record.user_id)
    if user is None or user.deleted_at is not None or not user.is_active:
        raise HTTPException(401, "Authentication required")
    return AuthContext(user, record, role_names(db, user.id), token, is_administrator(db, user.id))


def require_trusted_origin(request: Request) -> None:
    # Exact browser Origin validation also protects login against login-CSRF.
    # Never derive trusted origins from client-controlled Host/Forwarded headers.
    if request.headers.get("origin") not in get_settings().cors_origins:
        raise HTTPException(403, "Untrusted request origin")


def require_csrf(request: Request, auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    require_trusted_origin(request)
    submitted = request.headers.get("x-csrf-token", "")
    if len(submitted) != 64 or not submitted.isascii() or not hmac.compare_digest(submitted, csrf_token(auth.token)):
        raise HTTPException(403, "Invalid CSRF token")
    return auth


_PROXY_DNS_SECONDS = 30
_proxy_dns: dict[str, tuple[float, frozenset]] = {}


def _resolve_proxy(host: str) -> frozenset:
    """Addresses of a trusted proxy hostname, briefly cached (container IPs can change)."""
    cached = _proxy_dns.get(host)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    addresses = set()
    try:
        for info in socket.getaddrinfo(host, None):
            try:
                addresses.add(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue
    except OSError:
        pass
    found = frozenset(addresses)
    _proxy_dns[host] = (time.monotonic() + _PROXY_DNS_SECONDS, found)
    return found


def _trusted_proxy(peer: str, proxies: list[str]) -> bool:
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return False
    for entry in proxies:
        try:
            if address in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            if address in _resolve_proxy(entry):
                return True
    return False


def client_ip(request: Request) -> str:
    """Client address for rate limits.

    Forwarded headers are honoured only when the direct peer is a configured trusted proxy
    (the Next.js /api rewrite). Cloudflare overwrites CF-Connecting-IP with the visitor's
    address; the right-most X-Forwarded-For entry is the fallback. Anything else, or a
    malformed value, falls back to the socket peer, so clients cannot pick their own bucket.
    """
    peer = request.client.host if request.client else "unknown"
    proxies = get_settings().trusted_proxies
    if not proxies or not _trusted_proxy(peer, proxies):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1]
    for candidate in (request.headers.get("cf-connecting-ip", ""), forwarded):
        try:
            return str(ipaddress.ip_address(candidate.strip()))
        except ValueError:
            continue
    return peer


def _consume_rate_limits(db: Session, buckets: list[tuple[str, int]], seconds: int, message: str) -> None:
    """Atomic fixed-window counters shared by all backend processes."""
    current = now()
    window = int(current.timestamp()) // seconds
    expires = datetime.fromtimestamp((window + 1) * seconds, UTC)
    keys = sorted((hash_token(f"{key}:{window}"), limit) for key, limit in buckets)
    # SQLite is used only by focused unit tests.
    insert = postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    db.execute(update(LoginRateLimit).where(LoginRateLimit.expires_at < current - timedelta(days=1)).values(deleted_at=current))
    limited = False
    for key, limit in keys:
        stmt = insert(LoginRateLimit).values(bucket_hash=key, attempts=1, expires_at=expires)
        stmt = stmt.on_conflict_do_update(
            index_elements=[LoginRateLimit.bucket_hash],
            set_={"attempts": LoginRateLimit.attempts + 1, "updated_at": current},
        ).returning(LoginRateLimit.attempts)
        limited = db.scalar(stmt) > limit or limited
    # Persist successful, failed and throttled attempts across workers.
    db.commit()
    if limited:
        retry = max(1, int((expires - current).total_seconds()))
        raise HTTPException(429, message, headers={"Retry-After": str(retry)})


def consume_login_limits(db: Session, email: str, ip: str) -> None:
    settings = get_settings()
    _consume_rate_limits(db, [
        (f"account:{email}", settings.auth_login_account_limit),
        (f"ip:{ip}", settings.auth_login_ip_limit),
    ], settings.auth_login_window_seconds, "Too many sign-in attempts. Try again later.")


def limit_registration_ip(request: Request, db: Session = Depends(get_db_session)) -> None:
    # A dependency also counts valid-JSON requests whose fields fail validation.
    settings = get_settings()
    ip = client_ip(request)
    _consume_rate_limits(db, [(f"register:ip:{ip}", settings.auth_register_ip_limit)],
                        settings.auth_register_window_seconds, "Too many registration attempts. Try again later.")


def limit_registration_email(db: Session, email: str) -> None:
    settings = get_settings()
    _consume_rate_limits(db, [(f"register:email:{email}", settings.auth_register_email_limit)],
                        settings.auth_register_window_seconds, "Too many registration attempts. Try again later.")
