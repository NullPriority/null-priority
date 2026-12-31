"""Read-only operations dashboard and bounded, numeric game-pilot metering."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from hashlib import sha256
import json
import logging
from pathlib import Path
import sqlite3

from .codex_seat_config import LOCAL_AI_MODEL, local_ai_difficulty
from .personal_seats import PERSONAL_MODEL

ONLINE_SECONDS = 90
PILOT_CONTEXT_LIMIT = 64_000
BENCHMARK = (
    "Provider totals include cached input. Uncached = total minus cached input, including output. "
    "Per turn divides by all turns at the table, including opponents’ turns. Calls include reservations "
    "and retries. Where usage is missing, estimates use one token per four UTF-8 bytes of prompt, "
    "schema and reply, excluding conversation history. Historical turns without a prompt use recorded "
    "decision context and response only. Estimates are not billing records."
)


def initialize_dashboard(db):
    from .admin_animations import initialize as initialize_animations
    initialize_animations(db)
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_activity (
        guest_id TEXT PRIMARY KEY REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        last_login TEXT, last_seen TEXT NOT NULL)""")
    # Missing row = pre-tracking account. Never infer its first session from later activity.
    # Verified sign-ups start with an expired placeholder until issue_linked_session succeeds.
    db.execute("""CREATE TABLE IF NOT EXISTS dashboard_first_session (
        guest_id TEXT PRIMARY KEY REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
        first_login TEXT)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS dashboard_first_guest AFTER INSERT ON guest_sessions
        WHEN NEW.is_system_account = 0 AND NEW.revoked_at IS NULL BEGIN
        INSERT INTO dashboard_first_session(guest_id, first_login)
        VALUES (NEW.guest_id, CASE WHEN NEW.expires_at > NEW.created_at
            AND julianday(NEW.expires_at) > julianday('now') THEN NEW.created_at END);
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS dashboard_first_linked AFTER INSERT ON guest_extra_sessions
        WHEN julianday(NEW.expires_at) > julianday('now') BEGIN
        UPDATE dashboard_first_session SET first_login=strftime('%Y-%m-%dT%H:%M:%f+00:00','now')
        WHERE guest_id=NEW.guest_id AND first_login IS NULL;
        END""")
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_context (
        thread_key TEXT PRIMARY KEY, context_tokens INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_usage (
        game_id TEXT REFERENCES games(game_id) ON DELETE CASCADE,
        seat TEXT, kind TEXT NOT NULL, label TEXT NOT NULL, at TEXT NOT NULL,
        thread_key TEXT NOT NULL, model TEXT NOT NULL, effort TEXT NOT NULL, fast INTEGER NOT NULL,
        measured INTEGER NOT NULL, cached INTEGER, output INTEGER, reports INTEGER, estimate INTEGER NOT NULL,
        PRIMARY KEY(thread_key, model, effort, fast))""")
    db.execute("CREATE INDEX IF NOT EXISTS pilot_usage_game ON pilot_usage(game_id,seat)")

    db.execute("""CREATE TRIGGER IF NOT EXISTS dashboard_new_user AFTER INSERT ON guest_sessions
        WHEN NEW.is_system_account = 0 BEGIN
        INSERT INTO dashboard_activity VALUES (NEW.guest_id,NEW.created_at,NEW.created_at);
        END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS dashboard_new_login AFTER INSERT ON guest_extra_sessions BEGIN
        INSERT INTO dashboard_activity VALUES (NEW.guest_id,strftime('%Y-%m-%dT%H:%M:%f+00:00','now'),
            strftime('%Y-%m-%dT%H:%M:%f+00:00','now'))
        ON CONFLICT(guest_id) DO UPDATE SET last_login=excluded.last_login,last_seen=excluded.last_seen;
        END""")


def note_presence(store, guest_id):
    now = datetime.now(timezone.utc)
    with store._connection() as db:
        previous = db.execute("SELECT last_seen FROM dashboard_activity WHERE guest_id=?", (guest_id,)).fetchone()
    if previous and previous[0] > (now - timedelta(seconds=20)).isoformat():
        return
    with store._connection(write=True) as db:
        db.execute("""INSERT INTO dashboard_activity(guest_id,last_seen)
            SELECT guest_id, ? FROM guest_sessions WHERE guest_id=? AND revoked_at IS NULL
            ON CONFLICT(guest_id) DO UPDATE SET last_seen=MAX(last_seen,excluded.last_seen)""",
            (now.isoformat(), guest_id))


def reserve_pilot_turn(db, game_id, seat):
    """Rotate only at a reservation boundary, after checking host access under the same write lock."""
    row = db.execute("""
        UPDATE room_codex_seats SET calls_used = calls_used + 1
        WHERE room_id = (SELECT room_id FROM games WHERE game_id = ? AND status = 'active')
          AND seat = ?
        RETURNING thread_id, calls_used, ultrafast, thread_generation, room_id
        """, (game_id, seat)).fetchone()
    if row is None:
        return None
    thread, used, fast, generation, room = tuple(row)
    if thread:
        key = sha256(thread.encode()).hexdigest()
        load = db.execute("SELECT context_tokens FROM pilot_context WHERE thread_key=?", (key,)).fetchone()
        if load and load[0] >= PILOT_CONTEXT_LIMIT:
            db.execute("""UPDATE room_codex_seats SET thread_id=NULL, thread_generation=thread_generation+1
                          WHERE room_id=? AND seat=?""", (room, seat))
            return None, used, bool(fast), generation + 1
    return thread, used, bool(fast), generation


def record_usage(store, conversation, thread_id, total, estimate, *, model, effort, fast, kind, context_size=None,
                 at=None, reports=1, historical=False, label=None):
    """Accumulate only increments of each thread total, including resumes and speed changes."""
    game, seat, _ = conversation or (None, None, None)
    key = sha256(thread_id.encode()).hexdigest()
    measured = total.get("totalTokens", 0)
    cached, output = total.get("cachedInputTokens"), total.get("outputTokens")
    if (any(type(v) is not int or not 0 <= v < 10**15 for v in (measured, cached or 0, output or 0))
            or (cached or 0) + (output or 0) > measured):
        measured, cached, output = 0, None, None
    now = at or datetime.now(timezone.utc).isoformat()
    with store._connection(write=True) as db:
        # Provider totals sum every request, including cached context. Only the
        # last request tells us how large the next conversation would be.
        if game and not historical:
            if type(context_size) is int and 0 < context_size < 10**9:
                db.execute("INSERT OR REPLACE INTO pilot_context VALUES (?,?)", (key, context_size))
            else:
                db.execute("""INSERT INTO pilot_context VALUES (?,?)
                    ON CONFLICT(thread_key) DO UPDATE SET context_tokens=context_tokens+excluded.context_tokens""",
                    (key, estimate))
        previous = db.execute("""SELECT SUM(measured),SUM(cached),SUM(output),COUNT(*)
            FROM pilot_usage WHERE thread_key=?""", (key,)).fetchone()
        if historical and previous[3]:
            # A later import may supply the cache breakdown for a total-only
            # entry. Never add the same thread twice or replace live counters.
            if previous[3] == 1 and previous[0] == measured and cached is not None:
                return bool(db.execute("""UPDATE pilot_usage SET cached=?,output=?,reports=?
                    WHERE thread_key=? AND cached IS NULL AND estimate=0""",
                    (cached, output, reports, key)).rowcount)
            return False
        delta = max(0, measured - (previous[0] or 0))
        def increment(value, index):
            if not delta:
                return 0
            return max(0, value - (previous[index] or 0)) if value is not None else None

        db.execute("""INSERT INTO pilot_usage VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(thread_key,model,effort,fast) DO UPDATE SET
              reports=reports+excluded.reports, cached=cached+excluded.cached, output=output+excluded.output,
              measured=measured+excluded.measured,estimate=estimate+excluded.estimate""",
            (game, seat, kind, label or {"game":"Game pilot", "primer":"Deck primer", "review":"Deck review"}[kind],
             now, key, model, effort, -1 if fast is None else int(fast), delta, increment(cached, 1),
             increment(output, 2), reports if delta else 0, estimate))
        return True


def meter(store, conversation, thread, total, estimate, **settings):
    try:
        record_usage(store, conversation, thread, total, estimate, **settings)
    except (sqlite3.Error, ValueError, OSError):
        logging.getLogger(__name__).warning("Pilot usage unavailable for this decision")


def activity_rows(db):
    result = []
    for row in db.execute("""SELECT game_id,seat,kind,label,at,model,effort AS reasoning_effort,fast,
            measured AS measured_tokens,cached AS cached_input_tokens,output AS output_tokens,
            reports AS measured_calls,estimate AS estimated_tokens FROM pilot_usage ORDER BY at DESC"""):
        data = dict(row)
        fast = data.pop("fast")
        data["ultrafast"] = None if fast < 0 else bool(fast)
        data["matched"] = data["kind"] != "game" or bool(data["game_id"])
        data["measured_tokens"] = row["measured_tokens"] or None
        data["uncached_tokens"] = (row["measured_tokens"] - row["cached_input_tokens"]
                                   if row["measured_tokens"] and row["cached_input_tokens"] is not None else None)
        result.append(data)
    return result


@lru_cache(maxsize=256)
def _summary(path: Path, revision: int):
    # Only completed records are read. Never cache, send or log their contents.
    turns, sizes = 0, defaultdict(int)
    try:
        with path.open("rb") as decisions:
            for line in decisions:
                item = json.loads(line)
                turns = max(turns, int(item.get("turn") or 0))
                size = len(json.dumps([item.get("decision_context"), item.get("payload")],
                                      ensure_ascii=False, separators=(",", ":")).encode())
                sizes[item.get("seat")] += (size + 3) // 4
    except (OSError, ValueError, TypeError, AttributeError):
        return 0, {}
    return turns, dict(sizes)


def usage_rows(db, root):
    records = db.execute("""WITH recent AS (
        SELECT g.game_id,g.room_id,g.updated_at,g.state_revision FROM games g
        WHERE g.status='complete' AND EXISTS (SELECT 1 FROM room_codex_seats s WHERE s.room_id=g.room_id AND s.model NOT IN (?,?))
        AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=g.room_id)
        ORDER BY g.updated_at DESC LIMIT 100)
        SELECT g.*,s.seat,s.model,s.reasoning_effort,s.ultrafast,s.calls_used,COUNT(DISTINCT u.thread_key) AS threads,
               SUM(u.measured) AS measured,
               CASE WHEN COUNT(u.cached)=COUNT(u.thread_key) THEN SUM(u.cached) END AS cached,
               CASE WHEN COUNT(u.output)=COUNT(u.thread_key) THEN SUM(u.output) END AS output,
               SUM(u.reports) AS reports,SUM(u.estimate) AS estimate
        FROM recent g JOIN room_codex_seats s USING(room_id)
        LEFT JOIN pilot_usage u ON u.game_id=g.game_id AND u.seat=s.seat
        WHERE s.model NOT IN (?,?)
        GROUP BY g.game_id,s.seat ORDER BY g.updated_at DESC,s.seat""", (LOCAL_AI_MODEL, PERSONAL_MODEL) * 2).fetchall()
    games = {}
    for row in records:
        gid = row["game_id"]
        path = (root / gid / "decisions.jsonl").resolve()
        if path.parent.parent != root or path.parent.name != gid:
            continue
        turns, fallback = _summary(path, row["state_revision"])
        entry = games.setdefault(gid, dict(game_id=gid, ended_at=row["updated_at"], turns=turns, seats=[]))
        measured = row["measured"] or None
        estimate = row["estimate"] or fallback.get(row["seat"], 0)
        entry["seats"].append(dict(
            seat=row["seat"], model=row["model"], reasoning_effort=row["reasoning_effort"], ultrafast=bool(row["ultrafast"]),
            calls=row["calls_used"], threads=row["threads"],
            measured_tokens=measured, cached_input_tokens=row["cached"], output_tokens=row["output"],
            measured_calls=row["reports"] or 0, estimated_tokens=estimate,
            uncached_tokens=measured-row["cached"] if measured and row["cached"] is not None else None,
            tokens_per_turn=round((measured or estimate)/turns, 1) if turns else 0))
    for entry in games.values():
        seats = entry["seats"]
        for key in ("estimated_tokens", "cached_input_tokens", "output_tokens", "measured_calls"):
            entry[key] = sum(row[key] for row in seats) if all(row[key] is not None for row in seats) else None
        for key in ("measured_tokens", "uncached_tokens"):
            entry[key] = (sum(row[key] or 0 for row in seats)
                          if all(row[key] is not None or not row["calls"] for row in seats) else None)
        total = entry["measured_tokens"] or entry["estimated_tokens"]
        entry["tokens_per_turn"] = round(total / entry["turns"], 1) if entry["turns"] else 0
    return list(games.values())

def dashboard(db, game_root):
    from .admin_analytics import player_statistics

    now = datetime.now(timezone.utc)
    threshold = (now - timedelta(seconds=ONLINE_SECONDS)).isoformat()
    users = [dict(row) for row in db.execute("""
        SELECT g.guest_id, p.public_id AS profile, g.display_name AS name, f.first_login, a.last_login, a.last_seen,
               EXISTS(SELECT 1 FROM guest_discord_identities d WHERE d.guest_id=g.guest_id) AS discord_linked,
               COALESCE(a.last_seen >= ? AND (g.expires_at > ? OR EXISTS (
                   SELECT 1 FROM guest_extra_sessions e WHERE e.guest_id=g.guest_id AND e.expires_at > ?
               )),0) AS online
        FROM guest_sessions g LEFT JOIN dashboard_activity a USING(guest_id) LEFT JOIN profile_social p USING(guest_id)
        LEFT JOIN dashboard_first_session f USING(guest_id)
        WHERE g.is_system_account=0 AND g.revoked_at IS NULL
        ORDER BY online DESC,last_seen DESC,name""", (threshold, now.isoformat(), now.isoformat()))]
    stats = player_statistics(db)
    for user in users:
        user["stats"] = stats.get(user.pop("guest_id"))
        user["online"] = bool(user["online"])
        user["discord_linked"] = bool(user["discord_linked"])
    games = [dict(row) for row in db.execute("""
        SELECT g.game_id AS id, g.status,r.format_profile AS format,r.seat_count AS seats,
            g.updated_at,g.state_revision AS revision,
            (SELECT COUNT(*) FROM room_codex_seats c WHERE c.room_id=r.room_id) AS ai_seats,
            (SELECT COUNT(*) FROM room_codex_seats c WHERE c.room_id=r.room_id AND c.model=?) AS personal_seats,
            (SELECT json_group_object(c.seat,c.reasoning_effort) FROM room_codex_seats c
             WHERE c.room_id=r.room_id AND c.model=?) AS local_ai_seats
        FROM games g JOIN rooms r USING(room_id)
        WHERE g.status IN ('active','paused')
        AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=g.room_id)
        ORDER BY g.updated_at DESC""", (PERSONAL_MODEL, LOCAL_AI_MODEL))]
    for game in games:
        game["local_ai_seats"] = {
            seat: local_ai_difficulty(profile) for seat, profile in json.loads(game["local_ai_seats"]).items()
        }
    lobbies = [dict(row) for row in db.execute("""
        SELECT r.room_id AS id,CASE WHEN g.is_system_account = 0 THEN g.display_name ELSE '—' END AS host,r.format_profile AS format,r.visibility,
            r.seat_count AS seats,r.created_at,
            (SELECT COUNT(*) FROM room_seats s WHERE s.room_id=r.room_id AND s.guest_id IS NOT NULL) AS occupied
        FROM rooms r JOIN guest_sessions g ON g.guest_id=r.owner_guest_id
        JOIN room_lobby_leases l USING(room_id)
        WHERE r.status='open' AND l.expires_at > ?
        AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=r.room_id)
        ORDER BY r.created_at DESC""", (now.isoformat(),))]
    closed = dict(db.execute("""SELECT status,COUNT(*) FROM games g
        WHERE updated_at>=? AND status IN ('complete','aborted')
        AND NOT EXISTS (SELECT 1 FROM practice_rooms p WHERE p.room_id=g.room_id)
        GROUP BY status""", ((now - timedelta(days=1)).isoformat(),)))
    totals = dict(accounts=len(users), online=sum(u["online"] for u in users),
                  active=sum(g["status"] == "active" for g in games),
                  paused=sum(g["status"] == "paused" for g in games), lobbies=len(lobbies),
                  completed_24h=closed.get("complete", 0), aborted_24h=closed.get("aborted", 0))
    return dict(as_of=now.isoformat(), online_window_seconds=ONLINE_SECONDS, users=users,
                totals=totals, games=games, lobbies=lobbies, usage=usage_rows(db, game_root.resolve()),
                ai_activity=activity_rows(db), benchmark=BENCHMARK)
