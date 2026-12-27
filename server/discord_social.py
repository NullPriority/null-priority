"""Opt-in social preferences and private Discord notification candidates."""

from datetime import UTC, datetime, timedelta
import sqlite3

from fastapi import HTTPException
from pydantic import StrictBool

from . import discord_invite_sender as sender, discord_private_threads as threads
from .request_auth import StrictModel
from .store import ServerStore

_REQUEST_TTL = timedelta(days=7)


class Preferences(StrictModel):
    offline_invites: StrictBool
    friend_requests: StrictBool


def request_cutoff() -> str:
    return (datetime.now(UTC) - _REQUEST_TTL).isoformat()


def request_expiry(requested_at: str) -> str:
    return (datetime.fromisoformat(requested_at) + _REQUEST_TTL).isoformat()


def initialize(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_social_preferences (
            guest_id TEXT PRIMARY KEY REFERENCES guest_discord_identities(guest_id) ON DELETE CASCADE,
            provider_id TEXT UNIQUE NOT NULL REFERENCES guest_discord_identities(provider_id) ON DELETE CASCADE,
            offline_invites INTEGER NOT NULL DEFAULT 0 CHECK(offline_invites IN (0, 1)),
            friend_requests INTEGER NOT NULL DEFAULT 0 CHECK(friend_requests IN (0, 1)),
            next_post REAL NOT NULL DEFAULT 0
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS discord_social_queue (
            event_id TEXT PRIMARY KEY,
            friendship_id TEXT NOT NULL REFERENCES profile_friendships(friendship_id) ON DELETE CASCADE,
            sender_id TEXT NOT NULL REFERENCES guest_discord_identities(provider_id) ON DELETE CASCADE,
            recipient_id TEXT NOT NULL REFERENCES discord_social_preferences(provider_id) ON DELETE CASCADE,
            due REAL NOT NULL DEFAULT 0,
            first_attempt REAL,
            reserved INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS discord_social_due ON discord_social_queue(due)")
    db.execute("""
        CREATE VIEW IF NOT EXISTS discord_offline_friends AS
        SELECT f.friendship_id, a.guest_id AS inviter, b.guest_id AS recipient,
               a.provider_id AS sender_id, b.provider_id AS recipient_id, target.display_name
        FROM profile_friendships f
        JOIN guest_discord_identities a ON a.guest_id IN (f.first_guest_id, f.second_guest_id)
        JOIN discord_social_preferences b ON b.guest_id = CASE WHEN a.guest_id = f.first_guest_id
            THEN f.second_guest_id ELSE f.first_guest_id END
        JOIN guest_discord_identities y ON y.guest_id = b.guest_id AND y.provider_id = b.provider_id
        JOIN guest_sessions source ON source.guest_id = a.guest_id
        JOIN guest_sessions target ON target.guest_id = b.guest_id
        WHERE b.offline_invites = 1 AND f.accepted_at IS NOT NULL
          AND source.revoked_at IS NULL AND source.is_system_account = 0
          AND target.revoked_at IS NULL AND target.is_system_account = 0
    """)


def preferences(store: ServerStore, guest: str, body: Preferences | None = None) -> dict[str, bool]:
    with store._connection(write=body is not None) as db:
        row = db.execute("""
            SELECT d.provider_id, p.offline_invites, p.friend_requests
            FROM guest_discord_identities d JOIN guest_sessions g USING(guest_id)
            LEFT JOIN discord_social_preferences p USING(guest_id, provider_id)
            WHERE d.guest_id = ? AND g.revoked_at IS NULL AND g.is_system_account = 0
        """, (guest,)).fetchone()
        if not row or not sender.valid_snowflake(row["provider_id"]):
            raise HTTPException(403, "Discord social settings unavailable.")
        provider = row["provider_id"]
        available = bool(sender.configured_guild())
        notices = threads.recipient_configured(provider)
        if body is not None:
            if ((body.offline_invites and not row["offline_invites"] and not available)
                    or (body.friend_requests and not row["friend_requests"] and not notices)):
                raise HTTPException(403, "Discord social settings unavailable.")
            db.execute("""
                INSERT INTO discord_social_preferences(guest_id, provider_id, offline_invites, friend_requests)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(guest_id) DO UPDATE SET offline_invites = excluded.offline_invites,
                    friend_requests = excluded.friend_requests
            """, (guest, provider, body.offline_invites, body.friend_requests))
            if not body.offline_invites:
                db.execute("""
                    DELETE FROM room_player_invites WHERE offline_friendship_id IS NOT NULL
                      AND target_guest_id = ?
                """, (guest,))
                db.execute("""
                    DELETE FROM discord_social_queue WHERE event_id <> friendship_id AND recipient_id = ?
                """, (provider,))
            if not body.friend_requests:
                db.execute("DELETE FROM discord_social_queue WHERE event_id = friendship_id AND recipient_id = ?", (provider,))
        return {
            "offline_invites": body.offline_invites if body else bool(row["offline_invites"]),
            "friend_requests": body.friend_requests if body else bool(row["friend_requests"]),
            "available": available, "private_notices": notices,
        }


def enqueue_request(db: sqlite3.Connection, key: str, viewer: str, target: str) -> None:
    pair = db.execute("""
        SELECT a.provider_id AS sender_id, b.provider_id AS recipient_id
        FROM guest_discord_identities a JOIN guest_discord_identities b
        JOIN discord_social_preferences p ON p.guest_id = b.guest_id AND p.provider_id = b.provider_id
        WHERE a.guest_id = ? AND b.guest_id = ? AND p.friend_requests = 1
    """, (viewer, target)).fetchone()
    if pair:
        enqueue(db, key, key, pair)


def enqueue(db: sqlite3.Connection, event: str, friendship: str, pair: sqlite3.Row) -> None:
    if sender.valid_snowflake(pair["sender_id"]) and threads.recipient_configured(pair["recipient_id"]):
        db.execute("""
            INSERT INTO discord_social_queue(event_id, friendship_id, sender_id, recipient_id)
            VALUES (?, ?, ?, ?) ON CONFLICT(event_id) DO NOTHING
        """, (event, friendship, pair["sender_id"], pair["recipient_id"]))


def pending_event(db: sqlite3.Connection, key: str, inbox) -> sender.InviteEvent | None:
    row = db.execute("""
        SELECT q.*, f.requested_at, f.accepted_at, f.requester_guest_id, a.guest_id AS inviter,
               b.guest_id AS recipient, p.friend_requests
        FROM discord_social_queue q JOIN profile_friendships f USING(friendship_id)
        JOIN guest_discord_identities a ON a.provider_id = q.sender_id
        JOIN guest_discord_identities b ON b.provider_id = q.recipient_id
        JOIN discord_social_preferences p ON p.guest_id = b.guest_id AND p.provider_id = b.provider_id
        JOIN guest_sessions x ON x.guest_id = a.guest_id AND x.revoked_at IS NULL AND x.is_system_account = 0
        JOIN guest_sessions y ON y.guest_id = b.guest_id AND y.revoked_at IS NULL AND y.is_system_account = 0
        WHERE q.event_id = ? AND f.first_guest_id = MIN(a.guest_id, b.guest_id)
          AND f.second_guest_id = MAX(a.guest_id, b.guest_id)
    """, (key,)).fetchone()
    if not row or not threads.recipient_configured(row["recipient_id"]):
        return None
    request = row["event_id"] == row["friendship_id"]
    if request:
        if (not row["friend_requests"] or row["requester_guest_id"] != row["inviter"]
                or row["accepted_at"] is not None or row["requested_at"] <= request_cutoff()):
            return None
        expiry = request_expiry(row["requested_at"])
    else:
        invitation = db.execute("""
            SELECT 1 FROM room_player_invites
            WHERE invite_id = ? AND offline_friendship_id = ? AND inviter_guest_id = ? AND target_guest_id = ?
        """, (key, row["friendship_id"], row["inviter"], row["recipient"])).fetchone()
        live = inbox(db, row["recipient"], datetime.now(UTC).isoformat(), key)
        if not invitation or len(live) != 1 or live[0]["id"] != key:
            return None
        expiry = live[0]["expires_at"]
    return sender.InviteEvent(row["recipient_id"], sender.lobby_url(key, request=request), key, expiry,
                              sender_id=row["sender_id"], friend_request=request)
