"""Admin authentication with server-side sessions.

Accounts exist only after an operator creates them with the admin CLI; there is
no default or hard-coded password. Passwords are stored as scrypt hashes. The
session cookie is HttpOnly, SameSite=Strict, scoped to /v1/admin and Secure over
HTTPS. State-changing requests also need the X-AUttar-Admin header, which a
cross-site form or script cannot send without a CORS grant.
"""

import base64
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import scrypt, sha256
import hmac
import os
import re
import secrets
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.responses import Response

from backend.app.adapters.storage.sqlite_util import iso, utc_now

COOKIE = 'auttar_admin'
COOKIE_PATH = '/v1/admin'
CSRF_HEADER = 'X-AUttar-Admin'
IDLE_TIMEOUT = timedelta(minutes=30)
ABSOLUTE_TIMEOUT = timedelta(hours=8)
USERNAME = re.compile(r'[a-z0-9][a-z0-9._-]{2,63}')
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256
PRIVATE = {'Cache-Control': 'no-store'}
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1


def hash_password(password: str, *, n=SCRYPT_N) -> str:
    salt = secrets.token_bytes(16)
    digest = scrypt(password.encode('utf-8'), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P,
                    maxmem=128 * 1024 * 1024, dklen=32)
    encode = lambda raw: base64.b64encode(raw).decode('ascii')  # noqa: E731
    return f'scrypt${n}${SCRYPT_R}${SCRYPT_P}${encode(salt)}${encode(digest)}'


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt, expected = encoded.split('$')
        if scheme != 'scrypt':
            return False
        digest = scrypt(password.encode('utf-8'), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                        maxmem=128 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(digest, base64.b64decode(expected))
    except (ValueError, TypeError):
        return False


def password_problem(password: str):
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return f'Use {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.'
    if len(set(password)) < 6:
        return 'Use a less repetitive password.'
    return None


def token_digest(token: str) -> str:
    return sha256(token.encode('ascii')).hexdigest()


class RateLimiter:
    """Sliding-window counters kept in memory for one API process."""

    def __init__(self):
        self._events = defaultdict(deque)
        self._lock = Lock()

    def hit(self, key, limit, window_seconds):
        """Record an event; False once the window already holds the limit."""
        now = monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > window_seconds:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            return True

    def blocked(self, key, limit, window_seconds):
        now = monotonic()
        with self._lock:
            events = self._events[key]
            while events and now - events[0] > window_seconds:
                events.popleft()
            return len(events) >= limit

    def clear(self, key):
        with self._lock:
            self._events.pop(key, None)


@dataclass(frozen=True)
class Identity:
    username: str
    token_hash: str
    expires_at: str


def same_origin(request: Request):
    if request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none'):
        raise HTTPException(403, 'same_origin_required', headers=PRIVATE)


class AdminAuth:
    def __init__(self, store, *, limiter: RateLimiter, environment: str):
        self.store = store
        self.limiter = limiter
        forced = (os.environ.get('AUTTAR_ADMIN_COOKIE_SECURE') or '').strip().lower() == 'true'
        self.force_secure = forced or environment == 'production'
        # Unknown usernames still pay for one scrypt check, so timing does not reveal accounts.
        self._decoy = hash_password(secrets.token_urlsafe(24))

    def _client(self, request: Request):
        return request.client.host if request.client else 'unknown'

    def login(self, request: Request, username: str, password: str) -> Response:
        same_origin(request)
        if request.headers.get(CSRF_HEADER) != '1':
            raise HTTPException(403, 'csrf_header_required', headers=PRIVATE)
        username = username.strip().lower()
        client = self._client(request)
        if (self.limiter.blocked(('login-user', username), 5, 900)
                or not self.limiter.hit(('login-client', client), 20, 900)
                or not self.limiter.hit('login-global', 120, 60)):
            self.store.audit(username or '-', 'login_rate_limited')
            raise HTTPException(429, 'too_many_attempts', headers={**PRIVATE, 'Retry-After': '900'})
        user = self.store.user(username) if USERNAME.fullmatch(username) else None
        valid = verify_password(password, user['password_hash'] if user else self._decoy)
        if not user or user['disabled'] or not valid:
            self.limiter.hit(('login-user', username), 5, 900)
            self.store.audit(username if user else '-', 'login_failed')
            raise HTTPException(401, 'invalid_credentials', headers=PRIVATE)
        self.limiter.clear(('login-user', username))
        token = secrets.token_urlsafe(32)
        self.store.create_session(token_digest(token), username)
        self.store.audit(username, 'login')
        response = Response(status_code=204, headers=PRIVATE)
        response.set_cookie(COOKIE, token, max_age=int(ABSOLUTE_TIMEOUT.total_seconds()), httponly=True,
                            samesite='strict', secure=self.force_secure or request.url.scheme == 'https',
                            path=COOKIE_PATH)
        return response

    def logout(self, request: Request) -> Response:
        identity = self.writer(request)
        self.store.delete_session(identity.token_hash)
        self.store.audit(identity.username, 'logout')
        response = Response(status_code=204, headers=PRIVATE)
        response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite='strict',
                               secure=self.force_secure or request.url.scheme == 'https')
        return response

    def identity(self, request: Request) -> Identity:
        same_origin(request)
        token = request.cookies.get(COOKIE) or ''
        if not TOKEN.fullmatch(token):
            raise HTTPException(401, 'authentication_required', headers=PRIVATE)
        digest = token_digest(token)
        session = self.store.session(digest)
        now = utc_now()
        if session is None:
            raise HTTPException(401, 'authentication_required', headers=PRIVATE)
        created = datetime.fromisoformat(session['created_at'])
        seen = datetime.fromisoformat(session['last_seen_at'])
        if now - created > ABSOLUTE_TIMEOUT or now - seen > IDLE_TIMEOUT:
            self.store.delete_session(digest)
            raise HTTPException(401, 'session_expired', headers=PRIVATE)
        if now - seen > timedelta(seconds=30):
            self.store.touch_session(digest)
            seen = now
        expires = min(created + ABSOLUTE_TIMEOUT, seen + IDLE_TIMEOUT)
        return Identity(session['username'], digest, iso(expires))

    def writer(self, request: Request) -> Identity:
        """Identity for a state-changing request, which must also carry the CSRF header."""
        identity = self.identity(request)
        if request.headers.get(CSRF_HEADER) != '1':
            raise HTTPException(403, 'csrf_header_required', headers=PRIVATE)
        return identity

    def prune(self):
        now = utc_now()
        self.store.prune_sessions(iso(now - ABSOLUTE_TIMEOUT), iso(now - IDLE_TIMEOUT))
