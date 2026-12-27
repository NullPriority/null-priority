"""Authenticated Discord membership checks and the durable room invitation queue."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
import logging
import sqlite3
from time import time

from fastapi import HTTPException
from pydantic import StrictBool

from . import discord_invite_sender as sender, discord_private_threads as threads, discord_social
from .request_auth import StrictModel
from .store import ServerStore

Inbox = Callable[[sqlite3.Connection, str, str, str], list[dict]]
_MAX_ATTEMPTS = 5
_RETRY_WINDOW = 120
_LEASE = 60


class Preference(StrictModel):
    enabled: StrictBool


def initialize(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_invite_preferences (
            guest_id TEXT PRIMARY KEY NOT NULL REFERENCES guest_discord_identities(guest_id) ON DELETE CASCADE,
            provider_id TEXT UNIQUE NOT NULL REFERENCES guest_discord_identities(provider_id) ON DELETE CASCADE,
            next_post REAL NOT NULL DEFAULT 0
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_invite_queue (
            invite_id TEXT PRIMARY KEY NOT NULL REFERENCES room_player_invites(invite_id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            guest_id TEXT NOT NULL REFERENCES discord_invite_preferences(guest_id) ON DELETE CASCADE,
            attempts INTEGER NOT NULL DEFAULT 0,
            due REAL NOT NULL DEFAULT 0,
            first_attempt REAL
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS discord_invite_due ON discord_invite_queue(due)")
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_invite_delivery (
            singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
            available_at REAL NOT NULL DEFAULT 0
        )
    """)
    db.execute("INSERT OR IGNORE INTO discord_invite_delivery(singleton) VALUES (1)")


def _recipient(db: sqlite3.Connection, guest_id: str) -> sqlite3.Row | None:
    return db.execute("""
        SELECT d.provider_id, p.guest_id IS NOT NULL AS enabled
        FROM guest_discord_identities d JOIN guest_sessions g USING(guest_id)
        LEFT JOIN discord_invite_preferences p USING(guest_id, provider_id)
        WHERE d.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
    """, (guest_id,)).fetchone()


def _release_bot(db: sqlite3.Connection, lease: float, until: float) -> None:
    # Both routes spend the same bot token. A late response cannot shorten a newer lease.
    db.execute("""
        UPDATE discord_invite_delivery
        SET available_at = CASE WHEN available_at = ? THEN ? ELSE max(available_at, ?) END
    """, (lease, until, until))


class MembershipLookup:
    """Short-lived per-app answers. Access is serialized under the store's write transaction."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str, str], tuple[float, str]] = {}

    def status(self, store: ServerStore, guest_id: str) -> str:
        with store._connection(write=True) as db:
            row = _recipient(db, guest_id)
            if row is None:
                eligible = db.execute("""
                    SELECT 1 FROM guest_sessions WHERE guest_id = ? AND revoked_at IS NULL AND is_system_account = 0
                """, (guest_id,)).fetchone()
                return "unlinked" if eligible else "unknown"
            guild = sender.configured_guild()
            provider = row["provider_id"]
            if not guild or not sender.valid_snowflake(provider):
                return "unknown"
            key = (guest_id, guild, provider)
            now = time()
            cached = self._cache.get(key)
            if cached and cached[0] > now:
                return cached[1]
            lease = now + _LEASE
            claimed = db.execute("""
                UPDATE discord_invite_delivery SET available_at = ? WHERE available_at <= ?
            """, (lease, now))
            if not claimed.rowcount:
                return "unknown"

        result = sender.check_membership(guild, provider)
        with store._connection(write=True) as db:
            now = time()
            _release_bot(db, lease, now + result.retry_after)
            row = _recipient(db, guest_id)
            if row is None or row["provider_id"] != provider or guild != sender.configured_guild():
                return "unknown"
            if len(self._cache) >= 512:
                self._cache.pop(next(iter(self._cache)))
            ttl = 5 if result.status == "unknown" else 30
            self._cache[key] = (now + ttl, result.status)
            return result.status


def preference(store: ServerStore, guest_id: str, enabled: bool | None = None) -> dict[str, bool]:
    with store._connection(write=enabled is not None) as db:
        row = _recipient(db, guest_id)
        available = bool(row and sender.valid_snowflake(row["provider_id"]) and sender.configured())
        if enabled is False:
            db.execute("DELETE FROM discord_invite_preferences WHERE guest_id = ?", (guest_id,))
        elif enabled is True:
            if not available or row is None:
                raise HTTPException(403, "Discord notifications are unavailable for this account.")
            db.execute("""
                INSERT INTO discord_invite_preferences(guest_id, provider_id) VALUES (?, ?)
                ON CONFLICT(guest_id) DO NOTHING
            """, (guest_id, row["provider_id"]))
        else:
            enabled = bool(row and row["enabled"])
        return {"available": available, "enabled": enabled}


def _discard(db: sqlite3.Connection, invite_id: str) -> None:
    db.execute("DELETE FROM discord_invite_queue WHERE invite_id = ?", (invite_id,))


def enqueue(db: sqlite3.Connection, invite_id: str, guest_id: str) -> None:
    # Replacing a stale invitation cascades its primary key. Never inherit a pending retry.
    _discard(db, invite_id)
    if not sender.configured():
        return
    row = _recipient(db, guest_id)
    if row and row["enabled"] and sender.valid_snowflake(row["provider_id"]):
        db.execute("INSERT INTO discord_invite_queue(invite_id, guest_id) VALUES (?, ?)", (invite_id, guest_id))


def _claim(store: ServerStore, inbox: Inbox) -> tuple[sender.InviteEvent, int, float] | None:
    with store._connection(write=True) as db:
        now = time()
        row = db.execute("""
            SELECT q.* FROM discord_invite_queue q
            JOIN discord_invite_preferences p USING(guest_id)
            JOIN room_player_invites i ON i.invite_id = q.invite_id AND i.offline_friendship_id IS NULL
            JOIN discord_invite_delivery d ON d.singleton = 1
            WHERE q.due <= ? AND p.next_post <= ? AND d.available_at <= ?
            ORDER BY q.due, q.rowid LIMIT 1
        """, (now, now, now)).fetchone()
        if not row:
            return None
        invite_id, guest = row["invite_id"], row["guest_id"]
        recipient = _recipient(db, guest)
        stamp = datetime.fromtimestamp(now, timezone.utc).isoformat()
        matches = inbox(db, guest, stamp, invite_id)
        invitation = matches[0] if len(matches) == 1 and matches[0]["id"] == invite_id else None
        url = sender.lobby_url(invite_id)
        if (not invitation or not recipient or not recipient["enabled"] or not url
                or not sender.valid_snowflake(recipient["provider_id"])
                or row["attempts"] >= _MAX_ATTEMPTS
                or row["first_attempt"] is not None and now - row["first_attempt"] >= _RETRY_WINDOW):
            _discard(db, invite_id)
            return None
        # BEGIN IMMEDIATE serializes claims. A crash leaves a bounded lease and a stable nonce.
        db.execute("UPDATE discord_invite_delivery SET available_at = ?", (now + _LEASE,))
        db.execute("""
            UPDATE discord_invite_queue SET attempts = attempts + 1, first_attempt = coalesce(first_attempt, ?),
                due = ? WHERE invite_id = ?
        """, (now, now + _LEASE, invite_id))
        event = sender.InviteEvent(recipient["provider_id"], url, invite_id, invitation["expires_at"])
        return event, row["attempts"] + 1, now + _LEASE


def _check_pair(first: str, second: str) -> sender.DeliveryResult:
    guild = sender.configured_guild()
    if not guild or not all(map(sender.valid_snowflake, (first, second))):
        return sender.DeliveryResult("failed")
    for provider in (first, second):
        result = sender.check_membership(guild, provider)
        if result.status == "not_member":
            return sender.DeliveryResult("failed", result.retry_after)
        if result.status != "member" or result.retry_after:
            return sender.DeliveryResult("retry", result.retry_after)
    return sender.DeliveryResult("sent")


def require_members(store: ServerStore, pair: sqlite3.Row) -> tuple[str, str]:
    """Do not keep an application transaction open during a guild lookup."""
    with store._connection(write=True) as db:
        now = time()
        lease = now + _LEASE
        if not db.execute("UPDATE discord_invite_delivery SET available_at = ? WHERE available_at <= ?",
                          (lease, now)).rowcount:
            raise HTTPException(503, "Membership check busy. Try again shortly.")
    providers = (pair["sender_id"], pair["recipient_id"])
    result = _check_pair(*providers)
    with store._connection(write=True) as db:
        _release_bot(db, lease, time() + result.retry_after)
    if result.status == "retry":
        raise HTTPException(503, "Could not verify membership. Try again shortly.")
    if result.status != "sent":
        raise HTTPException(404, "Invitation unavailable.")
    return providers


def _claim_private(store: ServerStore, inbox: Inbox) -> tuple[sender.InviteEvent, int, float] | None:
    with store._connection(write=True) as db:
        now = time()
        row = db.execute("""
            SELECT q.* FROM discord_social_queue q
            JOIN discord_social_preferences p ON p.provider_id = q.recipient_id
            JOIN discord_invite_delivery d ON d.singleton = 1
            WHERE q.due <= ? AND p.next_post <= ? AND d.available_at <= ?
            ORDER BY q.due, q.rowid LIMIT 1
        """, (now, now, now)).fetchone()
        if not row:
            return None
        key = row["event_id"]
        event = discord_social.pending_event(db, key, inbox)
        if (not event or row["reserved"] or row["attempts"] >= _MAX_ATTEMPTS
                or row["first_attempt"] is not None and now - row["first_attempt"] >= _RETRY_WINDOW):
            db.execute("DELETE FROM discord_social_queue WHERE event_id = ?", (key,))
            return None
        lease = now + _LEASE
        db.execute("UPDATE discord_invite_delivery SET available_at = ?", (lease,))
        db.execute("""
            UPDATE discord_social_queue SET attempts = attempts + 1, first_attempt = coalesce(first_attempt, ?),
                due = ? WHERE event_id = ?
        """, (now, lease, key))
        return event, row["attempts"] + 1, lease


def _deliver_private(store: ServerStore, inbox: Inbox, event: sender.InviteEvent, attempt: int, lease: float) -> None:
    key = event.invite_id

    def validate(*, reserve: bool = False) -> bool:
        with store._connection(write=reserve) as db:
            if not reserve:
                db.execute("BEGIN")
            if time() >= lease or discord_social.pending_event(db, key, inbox) != event:
                return False
            if not db.execute("SELECT 1 FROM discord_social_queue WHERE event_id = ? AND due = ?", (key, lease)).fetchone():
                return False
            if reserve:
                # A crash after this commit must never create a second private thread.
                reserved = db.execute("""
                    UPDATE discord_social_queue SET reserved = 1 WHERE event_id = ? AND reserved = 0
                """, (key,))
                if not reserved.rowcount:
                    return False
                db.execute("UPDATE discord_social_preferences SET next_post = ? WHERE provider_id = ?",
                           (time() + 30, event.recipient_id))
            return True

    result = _check_pair(event.sender_id, event.recipient_id)
    if result.status == "sent" and validate():
        result = threads.send(event, validate, lambda: validate(reserve=True))
    with store._connection(write=True) as db:
        now = time()
        _release_bot(db, lease, now + result.retry_after)
        if result.status == "retry" and attempt < _MAX_ATTEMPTS:
            if db.execute("""
                UPDATE discord_social_queue SET due = ?
                WHERE event_id = ? AND due = ? AND reserved = 0
            """, (now + max(2 ** attempt, result.retry_after), key, lease)).rowcount:
                return
        db.execute("DELETE FROM discord_social_queue WHERE event_id = ? AND due = ?", (key, lease))


def deliver_one(store: ServerStore, inbox: Inbox) -> None:
    if threads.configured() and (private := _claim_private(store, inbox)):
        _deliver_private(store, inbox, *private)
        return
    claim = _claim(store, inbox)
    if claim is None:
        return
    event, attempt, lease = claim
    result = sender.send_invite(event)  # No transaction or game lock across the network.
    with store._connection(write=True) as db:
        now = time()
        _release_bot(db, lease, now + result.retry_after)
        if result.status == "retry" and attempt < _MAX_ATTEMPTS:
            db.execute("UPDATE discord_invite_queue SET due = ? WHERE invite_id = ?",
                       (now + max(2 ** attempt, result.retry_after), event.invite_id))
        else:
            if result.status == "sent":
                db.execute("UPDATE discord_invite_preferences SET next_post = ? WHERE provider_id = ?",
                           (now + 30, event.recipient_id))
            _discard(db, event.invite_id)


async def run(store: ServerStore, inbox: Inbox) -> None:
    while sender.configured() or threads.configured():
        try:
            await asyncio.to_thread(deliver_one, store, inbox)
        except Exception:
            # Never log request data or provider exceptions. Leased work recovers after timeout.
            logging.getLogger(__name__).warning("Discord invitation worker could not complete a delivery cycle.")
        await asyncio.sleep(2)
