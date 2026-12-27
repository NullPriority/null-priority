"""Durable archive work for verified, bot-created private Discord threads only."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import os
import re
import sqlite3
from time import time

from . import discord_invite_sender as sender
from .store import ServerStore


_DEFAULT_TTL = 7 * 24 * 60 * 60
_SCAN = 16
_POLL = 10
Inbox = Callable[[sqlite3.Connection, str, str, str], list[dict]]
Archive = Callable[[str, str, str, str], sender.DeliveryResult]


def initialize(db: sqlite3.Connection) -> None:
    # A queue row, invite, friendship or preference may disappear mid-delivery.
    # A removed link invalidates this notification even if it is later restored.
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_notice_threads (
            thread_id TEXT PRIMARY KEY NOT NULL,
            guild_id TEXT NOT NULL,
            parent_id TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            event_id TEXT NOT NULL,
            recipient_id TEXT REFERENCES guest_discord_identities(provider_id)
                ON DELETE SET NULL ON UPDATE SET NULL,
            friend_request INTEGER NOT NULL CHECK(friend_request IN (0, 1)),
            posted INTEGER NOT NULL DEFAULT 0 CHECK(posted IN (0, 1)),
            deadline REAL NOT NULL,
            due REAL NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS discord_notice_due ON discord_notice_threads(due)")


def _ttl() -> int:
    raw = os.environ.get("MTG_DISCORD_NOTICE_TTL_SECONDS", "")
    if re.fullmatch(r"[0-9]{1,10}", raw) and int(raw) > 0:
        return int(raw)
    return _DEFAULT_TTL


def remember(
    store: ServerStore, event: sender.InviteEvent, guild: str, parent: str, thread_id: str, owner_id: str,
) -> bool:
    """Record the verified create result before any member is added. This grants no send authority."""
    if (not all(map(sender.valid_snowflake, (guild, parent, thread_id, owner_id, event.recipient_id)))
            or thread_id in (parent, guild) or owner_id in (event.sender_id, event.recipient_id)
            or type(event.friend_request) is not bool
            or not isinstance(event.invite_id, str) or not re.fullmatch("[a-f0-9]{32}", event.invite_id)):
        return False
    try:
        expires = datetime.fromisoformat(event.expires_at)
        if expires.utcoffset() != timedelta(0):
            return False
        expiry = expires.timestamp()
    except (TypeError, ValueError, OSError, OverflowError):
        return False

    now = time()
    with store._connection(write=True) as db:
        # Keep an orphan cleanup row even if unlink raced the create response.
        inserted = db.execute("""
            INSERT INTO discord_notice_threads
                (thread_id, guild_id, parent_id, owner_id, event_id, recipient_id, friend_request, deadline, due)
            VALUES (?, ?, ?, ?, ?, (SELECT provider_id FROM guest_discord_identities WHERE provider_id = ?), ?, ?, ?)
            ON CONFLICT(thread_id) DO NOTHING
        """, (thread_id, guild, parent, owner_id, event.invite_id, event.recipient_id,
              event.friend_request, min(expiry, now + _ttl()), now))
        return inserted.rowcount == 1


def delivered(store: ServerStore, event: sender.InviteEvent, thread_id: str) -> None:
    """Only a confirmed post can wait for a response. Never undo an archive claim."""
    with store._connection(write=True) as db:
        db.execute("""
            UPDATE discord_notice_threads SET posted = 1
            WHERE thread_id = ? AND event_id = ? AND recipient_id = ? AND friend_request = ?
              AND attempts = 0 AND posted = 0
        """, (thread_id, event.invite_id, event.recipient_id, event.friend_request))


def _pending(db: sqlite3.Connection, row: sqlite3.Row, inbox: Inbox, now: float) -> bool:
    if not row["posted"] or row["attempts"] or now >= row["deadline"]:
        return False
    recipient = db.execute("""
        SELECT d.guest_id FROM guest_discord_identities d JOIN guest_sessions g USING(guest_id)
        WHERE d.provider_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
    """, (row["recipient_id"],)).fetchone()
    if recipient is None:
        return False
    key, guest = row["event_id"], recipient[0]
    if not row["friend_request"]:
        items = inbox(db, guest, datetime.fromtimestamp(now, UTC).isoformat(), key)
        return len(items) == 1 and items[0]["id"] == key

    from .discord_social import request_expiry

    pending = db.execute("""
        SELECT f.requested_at FROM profile_friendships f
        JOIN guest_sessions g ON g.guest_id = f.requester_guest_id
        WHERE f.friendship_id = ? AND f.accepted_at IS NULL
          AND g.revoked_at IS NULL AND g.is_system_account = 0
          AND ? IN (f.first_guest_id, f.second_guest_id) AND f.requester_guest_id <> ?
    """, (key, guest, guest)).fetchone()
    if pending is None:
        return False
    try:
        expiry = datetime.fromisoformat(request_expiry(pending[0]))
        return expiry.utcoffset() == timedelta(0) and expiry.timestamp() > now
    except (TypeError, ValueError, OSError, OverflowError):
        return False


def _claim(store: ServerStore, inbox: Inbox) -> tuple[sqlite3.Row, float] | None:
    from .discord_invites import _LEASE

    with store._connection(write=True) as db:
        now = time()
        rows = db.execute("""
            SELECT n.* FROM discord_notice_threads n JOIN discord_invite_delivery d ON d.singleton = 1
            WHERE n.due <= ? AND d.available_at <= ?
            ORDER BY n.due, n.rowid LIMIT ?
        """, (now, now, _SCAN)).fetchall()
        for row in rows:
            if _pending(db, row, inbox, now):
                # Rotate live rows out of the due set. Never spin on a pending head.
                db.execute("UPDATE discord_notice_threads SET due = min(deadline, ?) WHERE thread_id = ?",
                           (now + _POLL, row["thread_id"]))
                continue
            lease = now + _LEASE
            db.execute("UPDATE discord_invite_delivery SET available_at = ? WHERE singleton = 1", (lease,))
            db.execute("UPDATE discord_notice_threads SET attempts = attempts + 1, due = ? WHERE thread_id = ?",
                       (lease, row["thread_id"]))
            return row, lease
    return None


def cleanup_one(store: ServerStore, inbox: Inbox, archive: Archive) -> bool:
    """Attempt at most one archive without holding a DB transaction across transport."""
    from .discord_invites import _release_bot

    claim = _claim(store, inbox)
    if claim is None:
        return False
    row, lease = claim
    try:
        result = archive(row["guild_id"], row["parent_id"], row["thread_id"], row["owner_id"])
    except Exception:
        # Do not log a provider exception or lose the job after an ambiguous response.
        result = sender.DeliveryResult("retry")
    attempt = row["attempts"] + 1
    with store._connection(write=True) as db:
        now = time()
        _release_bot(db, lease, now + result.retry_after)
        key = (row["thread_id"], lease, attempt)
        if result.status == "retry":
            delay = max(result.retry_after, min(3600, 2 ** min(attempt, 12)))
            db.execute("""
                UPDATE discord_notice_threads SET due = ?
                WHERE thread_id = ? AND due = ? AND attempts = ?
            """, (now + delay, *key))
        else:
            # Success or permanent refusal. Only remove local tracking for our own lease.
            db.execute("""
                DELETE FROM discord_notice_threads WHERE thread_id = ? AND due = ? AND attempts = ?
            """, key)
    return True
