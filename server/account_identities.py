"""Verified sign-in methods attached to the server's existing durable player.

The route authenticates the browser and the provider. A one-use claim joins
the two transactions across the provider exchange without holding a DB lock.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import sqlite3
from typing import TYPE_CHECKING
import uuid

from . import site_controls
from .store_errors import StoreConflict, StoreForbidden


_ISSUERS = {"google": "https://accounts.google.com", "apple": "https://appleid.apple.com"}
_WINDOW = timedelta(minutes=10)
_EXPIRED = "Sign-in expired or invalid. Start again."


class AccountRateLimited(StoreForbidden):
    """A bounded sign-in budget was exhausted."""


@dataclass(frozen=True, slots=True)
class AccountAttempt:
    provider: str
    tab_id: str
    link_guest_id: str | None
    claim: str = field(repr=False)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def initialize_account_identities(db: sqlite3.Connection) -> None:
    # Additive server-owned tables. Existing Discord ownership stays in its original table.
    db.execute("""CREATE TABLE IF NOT EXISTS guest_account_identities (
        provider TEXT NOT NULL CHECK(provider IN ('google', 'apple', 'email')),
        subject_hash TEXT NOT NULL,
        guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        PRIMARY KEY (provider, subject_hash), UNIQUE (guest_id, provider)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS guest_account_attempts (
        state_hash TEXT PRIMARY KEY NOT NULL, browser_hash TEXT NOT NULL, claim_hash TEXT UNIQUE,
        provider TEXT NOT NULL CHECK(provider IN ('google', 'apple', 'email')),
        tab_id TEXT UNIQUE NOT NULL, expires_at TEXT NOT NULL, config_fingerprint TEXT NOT NULL,
        email_hash TEXT, link_guest_id TEXT REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        link_credential_hash TEXT,
        CHECK ((provider = 'email') = (email_hash IS NOT NULL)),
        CHECK ((link_guest_id IS NULL) = (link_credential_hash IS NULL))
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS account_attempt_limits (
        bucket TEXT NOT NULL, at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS account_limits_bucket ON account_attempt_limits(bucket)")
    db.execute("CREATE INDEX IF NOT EXISTS account_limits_age ON account_attempt_limits(at)")
    db.execute("CREATE INDEX IF NOT EXISTS account_attempt_age ON guest_account_attempts(expires_at)")


def cancel_tab_attempts(db: sqlite3.Connection, tab_id: str) -> None:
    db.execute("DELETE FROM guest_account_attempts WHERE tab_id = ?", (tab_id,))
    db.execute("DELETE FROM discord_oauth_attempts WHERE tab_id = ?", (tab_id,))


def cancel_account_attempts(db: sqlite3.Connection, guest_id: str) -> None:
    # An outstanding login email can name an owner without having a link credential.
    db.execute("""DELETE FROM guest_account_attempts WHERE link_guest_id = ? OR email_hash IN (
        SELECT subject_hash FROM guest_account_identities WHERE provider = 'email' AND guest_id = ?
    )""", (guest_id, guest_id))


def create_linked_guest(db: sqlite3.Connection, now: datetime, display_name: str) -> str:
    from .store import token_hash

    site_controls.reserve(db, "account")
    guest_id = uuid.uuid4().hex
    # No primary bearer is issued for a player created through a verified method.
    db.execute("""INSERT INTO guest_sessions(guest_id, token_hash, display_name, created_at, expires_at)
                  VALUES (?, ?, ?, ?, ?)""",
               (guest_id, token_hash(secrets.token_urlsafe(32)), display_name, now.isoformat(), now.isoformat()))
    return guest_id


def issue_linked_session(
    db: sqlite3.Connection, now: datetime, guest_id: str, previous_hash: str | None,
) -> str:
    from .store import _revoke_session, token_hash

    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM guest_extra_sessions WHERE expires_at <= ?", (now.isoformat(),))
    db.execute("INSERT INTO guest_extra_sessions(token_hash, guest_id, expires_at) VALUES (?, ?, ?)",
               (token_hash(token), guest_id, (now + timedelta(days=7)).isoformat()))
    if previous_hash is not None:
        _revoke_session(db, previous_hash)
    return token


def _email_subject(email: str) -> str:
    # Use the exact mailbox verified by the sender. Provider metadata is never a mailbox proof.
    if (not isinstance(email, str) or not email.isascii() or not email.isprintable()
            or " " in email or email.count("@") != 1 or len(email) > 254):
        raise StoreForbidden(_EXPIRED)
    local, domain = email.split("@")
    if not local or not domain or len(local) > 64:
        raise StoreForbidden(_EXPIRED)
    return _hash("email\0" + local + "@" + domain.lower())


def _identity_hash(row: sqlite3.Row, issuer: str | None, subject: str | None) -> str:
    if row["provider"] == "email":
        if subject is not None or issuer is not None:
            raise StoreForbidden(_EXPIRED)
        return row["email_hash"]
    if (issuer != _ISSUERS[row["provider"]] or not isinstance(subject, str)
            or not 1 <= len(subject) <= 255 or not subject.isascii()
            or not subject.isprintable() or subject != subject.strip()):
        raise StoreForbidden(_EXPIRED)
    return _hash(issuer + "\0" + subject)


def _resolve_owner(db: sqlite3.Connection, row: sqlite3.Row, identity: str) -> tuple[str | None, bool]:
    from .store import _active_session

    link = row["link_guest_id"]
    if link is not None and _active_session(db, row["link_credential_hash"])["guest_id"] != link:
        raise StoreForbidden(_EXPIRED)
    existing = db.execute(
        "SELECT guest_id FROM guest_account_identities WHERE provider = ? AND subject_hash = ?",
        (row["provider"], identity),
    ).fetchone()
    if existing is not None and link is not None and link != existing["guest_id"]:
        raise StoreConflict("Already linked to another player. Sign out first to use that account.")
    guest_id = existing["guest_id"] if existing is not None else link
    if guest_id is not None:
        if not db.execute(
            "SELECT 1 FROM guest_sessions WHERE guest_id = ? AND revoked_at IS NULL AND is_system_account = 0",
            (guest_id,),
        ).fetchone():
            raise StoreForbidden("This player is unavailable.")
        if existing is None and db.execute(
            "SELECT 1 FROM guest_account_identities WHERE guest_id = ? AND provider = ?",
            (guest_id, row["provider"]),
        ).fetchone():
            raise StoreConflict("This player already has a different login for that method.")
    return guest_id, existing is not None


class AccountIdentityStore:
    """Uses ServerStore's BEGIN IMMEDIATE owner for all admission and rotation."""

    if TYPE_CHECKING:
        def _connection(self, *, write: bool = False) -> AbstractContextManager[sqlite3.Connection]: ...

    def linked_methods(self, guest_id: str) -> list[str]:
        with self._connection() as db:
            rows = db.execute("""SELECT 'discord' FROM guest_discord_identities WHERE guest_id = ?
                                 UNION ALL SELECT provider FROM guest_account_identities WHERE guest_id = ?""",
                              (guest_id, guest_id))
            methods = {row[0] for row in rows}
        return [key for key in ("discord", "google", "apple", "email") if key in methods]

    def reserve_account_attempt(
        self, *, action: str, client_ip: str, tab_id: str, email: str | None = None,
    ) -> None:
        if action not in ("start", "verify") or not client_ip or not tab_id:
            raise StoreForbidden(_EXPIRED)
        limits = [("ip", client_ip, 60 if action == "start" else 120),
                  ("tab", tab_id, 15 if action == "start" else 30)]
        if email is not None:
            limits.append(("email", email.casefold(), 5 if action == "start" else 12))
        # Separate committed reservation. A failed proof must still count against its budgets.
        with self._connection(write=True) as db:
            now = _now()
            db.execute("DELETE FROM account_attempt_limits WHERE at <= ?", ((now - _WINDOW).isoformat(),))
            for kind, value, limit in limits:
                bucket = _hash(f"{action}\0{kind}\0{value}")
                count = db.execute("SELECT COUNT(*) FROM account_attempt_limits WHERE bucket = ?", (bucket,)).fetchone()[0]
                if count >= limit:
                    raise AccountRateLimited("Too many attempts. Please try again later.")
                db.execute("INSERT INTO account_attempt_limits VALUES (?, ?)", (bucket, now.isoformat()))

    def create_account_attempt(
        self, *, provider: str, tab_id: str, link_credential: str | None,
        email: str | None = None, config_fingerprint: str = "",
    ) -> tuple[str, str]:
        from .store import _active_session, token_hash

        if (not tab_id or provider not in (*_ISSUERS, "email")
                or (provider == "email") != (email is not None)):
            raise StoreForbidden(_EXPIRED)
        state, proof = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        email_hash = _email_subject(email) if email is not None else None
        with self._connection(write=True) as db:
            now = _now()
            guest_id = credential_hash = None
            if link_credential is not None:
                credential_hash = token_hash(link_credential)
                guest_id = _active_session(db, credential_hash)["guest_id"]
            db.execute("DELETE FROM guest_account_attempts WHERE expires_at <= ?", (now.isoformat(),))
            cancel_tab_attempts(db, tab_id)
            db.execute("""INSERT INTO guest_account_attempts(
                state_hash, browser_hash, provider, tab_id, expires_at, config_fingerprint,
                email_hash, link_guest_id, link_credential_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (_hash(state), _hash(proof), provider, tab_id, (now + _WINDOW).isoformat(),
                        config_fingerprint, email_hash, guest_id, credential_hash))
        return state, proof

    def account_attempt_tab(self, state: str, *, provider: str) -> str | None:
        with self._connection() as db:
            row = db.execute("""SELECT tab_id FROM guest_account_attempts
                WHERE state_hash = ? AND provider = ? AND claim_hash IS NULL AND expires_at > ?""",
                             (_hash(state), provider, _now().isoformat())).fetchone()
        return row["tab_id"] if row else None

    def consume_account_attempt(
        self, state: str, *, provider: str, browser_proof: str, tab_id: str, config_fingerprint: str = "",
    ) -> AccountAttempt:
        with self._connection(write=True) as db:
            row = db.execute("""SELECT browser_hash, link_guest_id FROM guest_account_attempts
                WHERE state_hash = ? AND provider = ? AND tab_id = ? AND config_fingerprint = ?
                  AND claim_hash IS NULL AND expires_at > ?""",
                             (_hash(state), provider, tab_id, config_fingerprint, _now().isoformat())).fetchone()
            if row is None or not browser_proof or not hmac.compare_digest(row["browser_hash"], _hash(browser_proof)):
                raise StoreForbidden(_EXPIRED)
            claim = secrets.token_urlsafe(32)
            db.execute("UPDATE guest_account_attempts SET claim_hash = ? WHERE state_hash = ?",
                       (_hash(claim), _hash(state)))
        return AccountAttempt(provider, tab_id, row["link_guest_id"], claim)

    def account_guest(
        self, *, attempt: AccountAttempt, subject: str | None = None, issuer: str | None = None,
    ) -> str:
        """Complete after server-side OIDC verification, or the stored mailbox challenge."""
        with self._connection(write=True) as db:
            now = _now()
            row = db.execute("""DELETE FROM guest_account_attempts
                WHERE claim_hash = ? AND provider = ? AND tab_id = ? AND link_guest_id IS ?
                RETURNING *""", (_hash(attempt.claim), attempt.provider, attempt.tab_id, attempt.link_guest_id)).fetchone()
            if row is None:
                raise StoreForbidden(_EXPIRED)
            try:
                if datetime.fromisoformat(row["expires_at"]) <= now:
                    raise StoreForbidden(_EXPIRED)
                identity = _identity_hash(row, issuer, subject)
                owner, exists = _resolve_owner(db, row, identity)
            except (StoreForbidden, StoreConflict) as exc:
                failure = exc  # Commit consumption even when the verified link conflicts.
            else:
                if owner is None:
                    owner = create_linked_guest(db, now, "Player " + secrets.token_hex(3))
                if not exists:
                    db.execute("INSERT INTO guest_account_identities(provider, subject_hash, guest_id) VALUES (?, ?, ?)",
                               (attempt.provider, identity, owner))
                return issue_linked_session(db, now, owner, row["link_credential_hash"])
        raise failure
