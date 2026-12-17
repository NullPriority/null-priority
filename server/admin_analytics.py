"""Read-only administrator reporting from retained account, library and game records."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import sqlite3

from .deck_discovery import LIBRARY_MEMBERSHIP_SQL

# Membership alone includes spectators and automated seats. Count each person
# once per game, even in an old room with multiple seats for one player.
_PLAYERS = """
    SELECT DISTINCT s.guest_id, g.game_id, g.status, g.created_at, g.updated_at, r.owner_guest_id
    FROM games g JOIN rooms r USING(room_id)
    JOIN room_seats s USING(room_id)
    JOIN guest_sessions u ON u.guest_id=s.guest_id
    WHERE u.revoked_at IS NULL AND u.is_system_account=0
      AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=g.room_id)
      AND NOT EXISTS (SELECT 1 FROM room_codex_seats c WHERE c.room_id=g.room_id AND c.seat=s.seat)
"""


def player_statistics(db: sqlite3.Connection, guest_id: str | None = None) -> dict[str, dict]:
    """One aggregate query for the entire player list. No per-user lookups."""
    rows = db.execute(f"""
        WITH played AS ({_PLAYERS} AND (:guest_id IS NULL OR s.guest_id=:guest_id)),
        games_by_user AS (
            SELECT guest_id, COUNT(*) AS games, SUM(status='complete') AS completed,
                SUM(status='aborted') AS abandoned, SUM(guest_id=owner_guest_id) AS hosted,
                MAX(created_at) AS last_game
            FROM played GROUP BY guest_id
        ),
        library AS (
            SELECT d.owner_guest_id AS guest_id, MAX(d.library_public) AS published
            FROM decks d JOIN guest_sessions u ON u.guest_id=d.owner_guest_id
            WHERE u.revoked_at IS NULL AND u.is_system_account=0
              AND (:guest_id IS NULL OR d.owner_guest_id=:guest_id) AND {LIBRARY_MEMBERSHIP_SQL}
            GROUP BY d.owner_guest_id, d.definition_json
        ),
        deck_totals AS (
            SELECT guest_id, COUNT(*) AS decks, SUM(published) AS published FROM library GROUP BY guest_id
        )
        SELECT u.guest_id, COALESCE(d.decks,0) AS decks, COALESCE(d.published,0) AS published,
            COALESCE(g.games,0) AS games, COALESCE(g.completed,0) AS completed,
            COALESCE(g.abandoned,0) AS abandoned, COALESCE(g.hosted,0) AS hosted, g.last_game,
            (SELECT COUNT(*) FROM public_deck_follows f WHERE f.guest_id=u.guest_id) AS following,
            (SELECT COUNT(*) FROM public_deck_likes l WHERE l.guest_id=u.guest_id) AS liked
        FROM guest_sessions u LEFT JOIN games_by_user g USING(guest_id)
        LEFT JOIN deck_totals d USING(guest_id)
        WHERE u.is_system_account=0 AND u.revoked_at IS NULL AND (:guest_id IS NULL OR u.guest_id=:guest_id)
    """, {"guest_id": guest_id})
    result = {}
    for row in rows:
        metrics = dict(row)
        result[metrics.pop("guest_id")] = metrics
    return result


def analytics(db: sqlite3.Connection) -> dict:
    """A bounded, zero-filled UTC series. Each widget reads the same snapshot."""
    now = datetime.now(timezone.utc)
    start = now.date() - timedelta(days=89)
    days = {
        (start + timedelta(days=offset)).isoformat(): dict(
            games=0, players=0, completed=0, abandoned=0, decks=0, revisions=0, accounts=0, lobbies=0,
        )
        for offset in range(90)
    }
    rows = db.execute(f"""
        WITH played AS ({_PLAYERS} AND (g.created_at>=:start OR g.updated_at>=:start)),
        matches AS (SELECT DISTINCT game_id, status, updated_at FROM played),
        saves AS (
            SELECT date(d.created_at) AS day, json_extract(d.preflight_json, '$.library_draft.revision') AS revision
            FROM decks d JOIN guest_sessions u ON u.guest_id=d.owner_guest_id
            WHERE d.created_at>=:start AND u.is_system_account=0 AND u.revoked_at IS NULL
              AND json_type(d.preflight_json, '$.library_draft.revision')='integer'
        )
        SELECT date(created_at) AS day, 'games', COUNT(DISTINCT game_id) FROM played GROUP BY day
        UNION ALL SELECT date(created_at) AS day, 'players', COUNT(DISTINCT guest_id) FROM played GROUP BY day
        UNION ALL SELECT date(updated_at) AS day, 'completed', COUNT(*) FROM matches WHERE status='complete' GROUP BY day
        UNION ALL SELECT date(updated_at) AS day, 'abandoned', COUNT(*) FROM matches WHERE status='aborted' GROUP BY day
        UNION ALL SELECT day, 'decks', COUNT(*) FROM saves WHERE revision=1 GROUP BY day
        UNION ALL SELECT day, 'revisions', COUNT(*) FROM saves WHERE revision>1 GROUP BY day
        UNION ALL SELECT date(created_at) AS day, 'accounts', COUNT(*) FROM guest_sessions
            WHERE created_at>=:start AND is_system_account=0 AND revoked_at IS NULL GROUP BY day
        UNION ALL SELECT date(r.created_at) AS day, 'lobbies', COUNT(*) FROM rooms r
            JOIN guest_sessions u ON u.guest_id=r.owner_guest_id
            WHERE r.created_at>=:start AND u.is_system_account=0 AND u.revoked_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=r.room_id)
            GROUP BY day
    """, {"start": start.isoformat()})
    for day, metric, count in rows:
        if day in days:
            days[day][metric] = count
    return {"as_of": now.isoformat(), "days": [{"date": day, **metrics} for day, metrics in days.items()]}
