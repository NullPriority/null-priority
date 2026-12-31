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
from . import discord_notice_lifecycle as lifecycle, discord_presence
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
            next_post REAL NOT NULL DEFAULT 0,
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1))
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_invite_queue (
            invite_id TEXT PRIMARY KEY NOT NULL REFERENCES room_player_invites(invite_id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            guest_id TEXT NOT NULL REFERENCES discord_invite_preferences(guest_id) ON DELETE CASCADE,
            attempts INTEGER NOT NULL DEFAULT 0,
            due REAL NOT NULL DEFAULT 0,
            first_attempt REAL,
            reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved IN (0, 1))
        )
    """)
    if not any(row[1] == "reserved" for row in db.execute("PRAGMA table_info(discord_invite_queue)")):
        db.execute("""ALTER TABLE discord_invite_queue
            ADD COLUMN reserved INTEGER NOT NULL DEFAULT 0 CHECK(reserved IN (0, 1))""")
        # An old build may have posted before losing its acknowledgement. Do not replay those attempts.
        db.execute("UPDATE discord_invite_queue SET reserved = 1 WHERE attempts > 0")
    if not any(row[1] == "enabled" for row in db.execute("PRAGMA table_info(discord_invite_preferences)")):
        db.execute("""ALTER TABLE discord_invite_preferences
            ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0, 1))""")
    db.execute("CREATE INDEX IF NOT EXISTS discord_invite_due ON discord_invite_queue(due)")
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_invite_delivery (
            singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
            available_at REAL NOT NULL DEFAULT 0
        )
    """)
    db.execute("INSERT OR IGNORE INTO discord_invite_delivery(singleton) VALUES (1)")
    lifecycle.initialize(db)


def _recipient(db: sqlite3.Connection, guest_id: str) -> sqlite3.Row | None:
    return db.execute("""
        SELECT d.provider_id, COALESCE(p.enabled, 1) AS enabled,
               COALESCE(s.notifications_enabled, 1) AS notices
        FROM guest_discord_identities d JOIN guest_sessions g USING(guest_id)
        LEFT JOIN discord_invite_preferences p USING(guest_id, provider_id)
        LEFT JOIN discord_social_preferences s USING(guest_id, provider_id)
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
        available = bool(row and threads.recipient_configured(row["provider_id"]))
        if enabled is not None:
            if not row or not sender.valid_snowflake(row["provider_id"]):
                raise HTTPException(403, "Link Discord before changing this preference.")
            db.execute("""
                INSERT INTO discord_invite_preferences(guest_id, provider_id, enabled) VALUES (?, ?, ?)
                ON CONFLICT(guest_id) DO UPDATE SET enabled = excluded.enabled
            """, (guest_id, row["provider_id"], enabled))
            if not enabled:
                db.execute("DELETE FROM discord_invite_queue WHERE guest_id = ?", (guest_id,))
        else:
            enabled = bool(row and row["enabled"])
        return {"available": available, "enabled": enabled}


def _discard(db: sqlite3.Connection, invite_id: str) -> None:
    db.execute("DELETE FROM discord_invite_queue WHERE invite_id = ?", (invite_id,))


def enqueue(db: sqlite3.Connection, invite_id: str, guest_id: str) -> None:
    # Replacing a stale invitation cascades its primary key. Never inherit a pending retry.
    _discard(db, invite_id)
    if not threads.configured():
        return
    row = _recipient(db, guest_id)
    if row and row["enabled"] and row["notices"] and sender.valid_snowflake(row["provider_id"]):
        db.execute("INSERT OR IGNORE INTO discord_invite_preferences(guest_id, provider_id) VALUES (?, ?)",
                   (guest_id, row["provider_id"]))
        db.execute("INSERT INTO discord_invite_queue(invite_id, guest_id) VALUES (?, ?)", (invite_id, guest_id))


def _pending_online(db: sqlite3.Connection, key: str, inbox: Inbox) -> sender.InviteEvent | None:
    row = db.execute("""
        SELECT q.guest_id FROM discord_invite_queue q
        JOIN room_player_invites i ON i.invite_id = q.invite_id AND i.target_guest_id = q.guest_id
        WHERE q.invite_id = ? AND i.offline_friendship_id IS NULL
    """, (key,)).fetchone()
    if not row:
        return None
    recipient = _recipient(db, row["guest_id"])
    if (not recipient or not recipient["enabled"] or not recipient["notices"]
            or not threads.recipient_configured(recipient["provider_id"])):
        return None
    stamp = datetime.fromtimestamp(time(), timezone.utc).isoformat()
    # Recheck the original seated sender, room, target, admission, seat and deadline.
    matches = inbox(db, row["guest_id"], stamp, key)
    url = sender.lobby_url(key)
    if not url or len(matches) != 1 or matches[0]["id"] != key:
        return None
    return sender.InviteEvent(recipient["provider_id"], url, key, matches[0]["expires_at"], online=True)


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
        invite_id = row["invite_id"]
        event = _pending_online(db, invite_id, inbox)
        if (not event or row["reserved"]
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
        return event, row["attempts"] + 1, now + _LEASE


def _check_members(*providers: str) -> sender.DeliveryResult:
    guild = sender.configured_guild()
    if not guild or not all(map(sender.valid_snowflake, providers)):
        return sender.DeliveryResult("failed")
    for provider in providers:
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
    result = _check_members(*providers)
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


def _reachable(store: ServerStore, db: sqlite3.Connection, event: sender.InviteEvent) -> bool:
    """Do not ping a player who has gone unavailable since the invitation was queued."""
    if event.friend_request:
        return True
    row = db.execute("""
        SELECT EXISTS(
            SELECT 1 FROM room_player_presence p LEFT JOIN profile_social profile USING(guest_id)
            WHERE p.guest_id = i.target_guest_id AND p.expires_at > ?
              AND (p.allow_private_profile = 1 OR profile.is_public = 1)
        ) AS app, EXISTS(
            SELECT 1 FROM discord_offline_friends f
            WHERE f.inviter = i.inviter_guest_id AND f.recipient = i.target_guest_id
              AND f.recipient_id = d.provider_id
        ) AS friend
        FROM room_player_invites i
        JOIN guest_discord_identities d ON d.guest_id = i.target_guest_id
        WHERE i.invite_id = ? AND d.provider_id = ?
    """, (datetime.now(timezone.utc).isoformat(), event.invite_id, event.recipient_id)).fetchone()
    return bool(row and (row["app"] or (
        row["friend"] and discord_presence.configured() and store.discord_presence.online(event.recipient_id) is True
    )))


def _deliver_private(store: ServerStore, inbox: Inbox, event: sender.InviteEvent, attempt: int, lease: float) -> None:
    key = event.invite_id
    # The table names come exclusively from the queue that produced this event.
    if event.online:
        queue, column, prefs = "discord_invite_queue", "invite_id", "discord_invite_preferences"
        pending = _pending_online
    else:
        queue, column, prefs = "discord_social_queue", "event_id", "discord_social_preferences"
        pending = discord_social.pending_event
    created: str | None = None

    def validate(*, reserve: bool = False) -> bool:
        with store._connection(write=reserve) as db:
            if not reserve:
                db.execute("BEGIN")
            if time() >= lease or pending(db, key, inbox) != event or not _reachable(store, db, event):
                return False
            row = db.execute(f"SELECT reserved FROM {queue} WHERE {column} = ? AND due = ?", (key, lease)).fetchone()
            if not row:
                return False
            if reserve:
                # No ambiguous POST may ever produce a second thread, even after a crash.
                result = db.execute(f"UPDATE {queue} SET reserved = 1 WHERE {column} = ? AND due = ? AND reserved = 0",
                                    (key, lease))
                if not result.rowcount:
                    return False
                db.execute(f"UPDATE {prefs} SET next_post = ? WHERE provider_id = ?",
                           (time() + 30, event.recipient_id))
            return True

    def remember(guild: str, parent: str, thread: str, owner: str) -> bool:
        nonlocal created
        if created or not lifecycle.remember(store, event, guild, parent, thread, owner):
            return False
        created = thread
        return True

    # Online hosts need only their seat. For a social event validate the other linked
    # member too. The transport checks the recipient and actual parent permissions.
    result = sender.DeliveryResult("sent") if event.online else _check_members(event.sender_id)
    if result.status == "sent" and validate():
        result = threads.send(event, validate, lambda: validate(reserve=True), remember)
        if result.status == "sent" and created:
            lifecycle.delivered(store, event, created)
    with store._connection(write=True) as db:
        now = time()
        _release_bot(db, lease, now + result.retry_after)
        if result.status == "retry" and attempt < _MAX_ATTEMPTS:
            if db.execute(f"UPDATE {queue} SET due = ? WHERE {column} = ? AND due = ? AND reserved = 0",
                          (now + max(2 ** attempt, result.retry_after), key, lease)).rowcount:
                return
        db.execute(f"DELETE FROM {queue} WHERE {column} = ? AND due = ?", (key, lease))


def deliver_one(store: ServerStore, inbox: Inbox) -> None:
    if not threads.configured():
        return
    claim = _claim_private(store, inbox) or _claim(store, inbox)
    if claim:
        _deliver_private(store, inbox, *claim)


async def run(store: ServerStore, inbox: Inbox) -> None:
    while threads.configured():
        try:
            await asyncio.to_thread(deliver_one, store, inbox)
            await asyncio.to_thread(lifecycle.cleanup_one, store, inbox, threads.archive)
        except Exception:
            # Never log request data or provider exceptions. Leased work recovers after timeout.
            logging.getLogger(__name__).warning("Discord notification processing was interrupted.")
        await asyncio.sleep(2)
