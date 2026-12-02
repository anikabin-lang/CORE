"""Security primitives: passwords, opaque tokens, CSRF tokens, e-mail normalisation.

Nothing here logs. Raw tokens and passwords exist only in memory and in the
HTTP exchange with the client; the database stores SHA-256 hashes of tokens
and Argon2id hashes of passwords.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
from dataclasses import dataclass

import anyio
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

TOKEN_BYTES = 32  # 256 bits of entropy for session and invitation tokens
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")  # base64url of 32 bytes, unpadded
_CSRF_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 1024


# --------------------------------------------------------------------- tokens


def new_token() -> str:
    """A fresh opaque token (256 bits, base64url, no padding)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(TOKEN_BYTES)).rstrip(b"=").decode()


def is_token_shaped(value: str) -> bool:
    return bool(_TOKEN_PATTERN.match(value))


def token_hash(token: str) -> bytes:
    """SHA-256 of a token: what the database stores and looks up."""
    return hashlib.sha256(token.encode("ascii")).digest()


def csrf_token_for_session(session_token: str) -> str:
    """The CSRF token bound to a session.

    Derived from the (HttpOnly, unreadable) session token, so a page that can
    plant a cookie but cannot read the session cookie cannot forge it.
    """
    digest = hashlib.sha256(b"core-csrf-v1:" + session_token.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def is_csrf_shaped(value: str) -> bool:
    return bool(_CSRF_PATTERN.match(value))


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ------------------------------------------------------------------- e-mail

# The database CHECK is: lower-case, trimmed, 3-320 chars, one "@" with no
# whitespace on either side. This accepts a strict, ASCII-only subset of that
# so Python's and PostgreSQL's lower() can never disagree.
_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")


class InvalidEmailError(ValueError):
    pass


def normalize_email(value: str) -> str:
    """Trim and lower-case an e-mail address, or raise ``InvalidEmailError``."""
    email = value.strip()
    if not email.isascii() or not 3 <= len(email) <= 320 or not _EMAIL_PATTERN.match(email):
        raise InvalidEmailError("not a supported e-mail address")
    return email.lower()


# ---------------------------------------------------------------- passwords


@dataclass(frozen=True)
class PasswordHashing:
    """Argon2id hashing, run in a worker thread so it never blocks the event loop."""

    hasher: PasswordHasher
    dummy_hash: str  # verified against when there is no real hash: equal work on every path

    @classmethod
    def from_settings(cls, settings: Settings) -> PasswordHashing:
        hasher = PasswordHasher(
            time_cost=settings.password_hash_time_cost,
            memory_cost=settings.password_hash_memory_kib,
            parallelism=settings.password_hash_parallelism,
            type=Type.ID,
        )
        return cls(hasher, hasher.hash(secrets.token_urlsafe(32)))

    async def hash(self, password: str) -> str:
        return await anyio.to_thread.run_sync(self.hasher.hash, password)

    async def verify(self, password_hash: str | None, password: str) -> bool:
        """True only for a real hash that matches. Always runs exactly one verification."""
        target = password_hash if password_hash is not None else self.dummy_hash

        def _verify() -> bool:
            try:
                return self.hasher.verify(target, password)
            except VerifyMismatchError, VerificationError, InvalidHashError:
                return False

        matched = await anyio.to_thread.run_sync(_verify)
        return matched and password_hash is not None

    def needs_rehash(self, password_hash: str) -> bool:
        try:
            return self.hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True


# --------------------------------------------------------------- client info


def client_ip(host: str | None) -> str | None:
    """The peer address if it is an IP address (TestClient reports "testclient").

    This is the direct peer. Behind a reverse proxy it is the proxy's address,
    so trusted forwarding headers must be configured when one is deployed.
    """
    if not host:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def clip_user_agent(value: str | None) -> str | None:
    return value[:512] if value else None
