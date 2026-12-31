"""Read-only administrative match directory and public board preview."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from quorune.persistence import _SAVE_RECOVERY_DIRECTORY
from quorune.record import verify_record_integrity
from quorune.runtime import GameActorClosed, GameActorUnavailable
from quorune.session import CommanderSession

from .admin_dashboard import ONLINE_SECONDS
from .codex_seat_config import LOCAL_AI_MODEL, local_ai_account, local_ai_difficulty
from .guided_practice import COURSES
from .lesson_positions import RECIPES, TOPICS
from .permissions import effective_permissions
from .personal_seats import PERSONAL_MODEL
from .request_auth import _bearer, _guest, _runtime, private_json
from .store import StoreForbidden, require_session

MATCH_CONTROLS = {"match.pause", "match.resume", "match.abandon"}
_DASHBOARD = {"admin.manage_roles", "account.read"}
_UNAVAILABLE = "No verified public board is available for this match right now."


def _access(db, store, guest_id: str, request: Request, game_id: str | None = None) -> set[str]:
    db.execute("BEGIN")
    try:
        require_session(db, guest_id, _bearer(request) or "")
    except StoreForbidden as exc:
        raise HTTPException(401, "The session is no longer available") from exc
    return effective_permissions(db, store, guest_id, game_id)


def _participants(db, games: dict[str, dict], *, account_details: bool) -> None:
    """Use the recorded seats, even when every participant has left the room."""
    if not games:
        return
    now = datetime.now(timezone.utc)
    recent = now - timedelta(seconds=ONLINE_SECONDS)
    rows = db.execute("""
        SELECT g.game_id, s.seat, u.display_name, r.owner_guest_id = s.guest_id AS host, bot.model AS pilot_model,
               bot.reasoning_effort AS profile, d.guest_id IS NOT NULL AS departed,
               CASE WHEN bot.seat IS NOT NULL THEN 'codex'
                    WHEN u.is_system_account THEN 'system'
                    WHEN u.revoked_at IS NOT NULL THEN 'deleted'
                    WHEN NOT ? THEN 'player'
                    WHEN EXISTS (SELECT 1 FROM guest_discord_identities WHERE guest_id=s.guest_id)
                      OR EXISTS (SELECT 1 FROM guest_account_identities WHERE guest_id=s.guest_id) THEN 'player'
                    ELSE 'guest' END AS kind,
               CASE WHEN ? THEN a.last_seen >= ? AND (u.expires_at > ? OR EXISTS (
                   SELECT 1 FROM guest_extra_sessions extra WHERE extra.guest_id=s.guest_id AND extra.expires_at > ?
               )) END AS online
        FROM games g JOIN rooms r USING (room_id)
        JOIN room_seats s ON s.room_id=r.room_id
        JOIN guest_sessions u ON u.guest_id=s.guest_id
        LEFT JOIN dashboard_activity a ON ? AND a.guest_id=s.guest_id
        LEFT JOIN game_room_departures d ON d.game_id=g.game_id AND d.guest_id=s.guest_id
        LEFT JOIN room_codex_seats bot ON bot.room_id=s.room_id AND bot.seat=s.seat
        WHERE g.game_id IN (SELECT value FROM json_each(?))
        ORDER BY g.game_id,s.seat
    """, (account_details, account_details, recent.isoformat(), now.isoformat(), now.isoformat(),
          account_details, json.dumps(list(games))))
    for row in rows:
        kind = row["kind"]
        name = row["display_name"]
        if kind == "deleted":
            name = "Deleted player"
        elif kind == "codex" and row["pilot_model"] == PERSONAL_MODEL:
            kind, name = "personal_pilot", f"Personal pilot {row['seat']}"
        elif kind == "codex" and row["pilot_model"] == LOCAL_AI_MODEL:
            kind, name = "local_ai", f"Local AI {row['seat']}"
        elif kind == "codex":
            name = f"Codex {row['seat']}"
        elif kind == "system":
            name = "Practice opponent" if games[row["game_id"]]["practice"] else "System player"
        participant = {
            "seat": row["seat"], "name": name, "kind": kind,
            "host": bool(row["host"]), "departed": bool(row["departed"]),
        }
        if kind == "local_ai":
            participant.update(system_account=local_ai_account(row["profile"]),
                               local_ai_difficulty=local_ai_difficulty(row["profile"]))
        if account_details:
            online = row["online"]
            participant["online"] = bool(online) if kind in {"guest", "player"} and online is not None else None
        games[row["game_id"]]["participants"].append(participant)


def _available(runtime, game_id: str, status: str, blocked: bool) -> bool:
    if (blocked or status not in {"active", "paused"} or game_id in runtime.resident_commands
            or game_id in runtime._invalid_recovery or game_id in runtime._recovering_games
            or runtime.rewinds.pending(game_id)):
        return False
    actor = runtime._game_actor(game_id)
    return actor is None or not actor.requires_recovery


def match_rows(
    db, runtime, guest_id: str | None, game_id: str | None = None, *, dashboard: bool, moderation: bool = False,
) -> dict[str, dict]:
    """Project the authorized directory. A service reader has no guest or seat."""
    permitted = dashboard or moderation
    if game_id is not None and not permitted:
        raise HTTPException(403, "Match administration access required")
    rows = db.execute("""
        SELECT g.game_id, g.status, g.state_revision, g.created_at, g.updated_at,
               r.visibility, r.format_profile, r.seat_count, setup.opponent_recipe,
               delay.room_id IS NOT NULL OR admission.decision IS 'ban' AS blocked
        FROM games g JOIN rooms r USING (room_id)
        LEFT JOIN practice_rooms p ON p.room_id=r.room_id
        LEFT JOIN practice_setups setup ON setup.setup_id=p.setup_id
        LEFT JOIN room_spectator_delay delay ON delay.room_id=r.room_id
        LEFT JOIN room_guest_admission admission ON admission.room_id=r.room_id AND admission.guest_id=?
        WHERE ((? IS NULL AND g.status IN ('active', 'paused')) OR g.game_id=?)
          AND (? OR EXISTS (
              SELECT 1 FROM access_grants a JOIN access_roles role USING (role_id)
              JOIN guest_sessions u USING (guest_id) JOIN json_each(role.permissions_json) permission
              WHERE a.guest_id=? AND a.game_scope=g.game_id AND u.revoked_at IS NULL AND u.is_system_account=0
                AND permission.value IN ('match.pause', 'match.resume', 'match.abandon')
          ))
        ORDER BY g.updated_at DESC, g.game_id LIMIT 60
    """, (guest_id, game_id, game_id, permitted, guest_id)).fetchall()
    if not permitted and not rows:
        raise HTTPException(403, "Match administration access required")
    games = {}
    for row in rows:
        key = row["game_id"]
        game = games[key] = {"game_id": key, "status": row["status"]}
        if not dashboard:
            continue
        recipe = row["opponent_recipe"]
        topic = TOPICS.get(RECIPES.get(recipe)) or {"duel": "Duel", "table": "Four players"}.get(COURSES.get(recipe))
        game.update({field: row[field] for field in (
            "created_at", "updated_at", "format_profile", "visibility", "seat_count", "state_revision",
        )})
        game.update(
            kind="tutorial" if topic else "practice" if recipe else "match",
            topic=topic, practice=recipe is not None, participants=[],
            can_spectate=_available(runtime, key, row["status"], row["blocked"]),
        )
        if guest_id is not None:
            game["online_window_seconds"] = ONLINE_SECONDS
    if dashboard:
        # The local service can inspect a match, never account activity or sign-in methods.
        _participants(db, games, account_details=guest_id is not None)
    return games


def _detail(request, runtime, guest_id, game_id, *, preview=False):
    with runtime.store._connection() as db:
        keys = _access(db, runtime.store, guest_id, request, game_id)
        if preview and not _DASHBOARD <= keys:
            raise HTTPException(403, "Dashboard access required")
        game = match_rows(db, runtime, guest_id, game_id, dashboard=_DASHBOARD <= keys,
                          moderation=bool(keys & MATCH_CONTROLS)).get(game_id)
        if game is None:
            raise HTTPException(404, "Match not found")
        if preview and not game["can_spectate"]:
            raise HTTPException(409, _UNAVAILABLE)
        return game, sorted(keys & MATCH_CONTROLS)


def _card(card, definitions):
    if card.get("fd") or card.get("n") == "?":
        return {"fd": 1, "n": "?", **({"tap": 1} if card.get("tap") else {})}
    source = definitions.get(card.get("cid"), {})
    result = {field: card[field] for field in ("n", "cid", "face", "tok", "tap", "dmg", "cmd") if field in card}
    for field in ("t", "p", "q"):
        value = card.get(field, source.get(field))
        if value is not None:
            result[field] = value
    if card.get("ctr"):
        result["ctr"] = dict(list(card["ctr"].items())[:12])
    return result


def _public_board(packet: dict, game: dict) -> dict:
    # Never serialize the full capture, replay history, private zones, raw
    # object handles, action forms, definitions or public reveal supplements.
    if (packet["principal"] != "spectator" or packet["mode"] != "full" or packet.get("decision") is not None
            or packet["view_revision"] != game["state_revision"]):
        raise HTTPException(409, _UNAVAILABLE)
    state = packet["state"]
    if state["game"]["id"] != game["game_id"] or state["game"]["over"]:
        raise HTTPException(409, _UNAVAILABLE)
    defs = {item["cid"]: item for item in packet.get("defs", [])}
    players = {}
    for seat, source in state["players"].items():
        player = {key: source[key] for key in ("life", "poison", "energy", "in", "hand_n", "lib_n")}
        player.update({key + "_n": len(source[key]) for key in ("bf", "gy", "ex", "cmd")})
        for zone, limit in (("bf", 96), ("cmd", 8)):
            player[zone] = [_card(card, defs) for card in source[zone][:limit]]
        players[seat] = player
    turn = {key: state["turn"][key] for key in ("seq", "active", "phase", "step", "priority", "number")}
    game.update(turn_sequence=turn["seq"], active_player=turn["active"], phase=turn["phase"], step=turn["step"])
    stack = [{key: item[key] for key in ("kind", "ctl", "label")} for item in state["stack"][:12]]
    return {
        "principal": "spectator", "mode": "full", "decision": None, "view_revision": packet["view_revision"],
        "state": {"players": players, "turn": turn, "stack": stack, "stack_n": len(state["stack"])},
    }


def _saved_packet(runtime, game_id, expected_status):
    """Read a cold checkpoint without starting a writer, pilot or practice runner."""
    records = runtime.records
    directory = records.game_directory(game_id)
    with records._record_lock(game_id):
        # The ordinary persistence loader can repair interrupted writes. A
        # preview must never repair, publish, replay or advance a saved match.
        if (directory / _SAVE_RECOVERY_DIRECTORY).exists():
            raise ValueError("Uncommitted record")
        db = runtime._database_for_game(game_id)
        if not verify_record_integrity(directory, db, replay=False)["ok"]:
            raise ValueError("Unverified record")
        session = CommanderSession.load(db, directory, verify_rules=True, rules_cache=records.rules_cache)
        status = "active" if session.record_status in {"created", "in_progress"} else session.record_status
        if session.state.game_id != game_id or status != expected_status or session.state.game_over:
            raise ValueError("Record changed")
        return session.packet("spectator", full=True, cursor_key="network:admin-board")


async def _preview_packet(runtime, game, actor):
    game_id = game["game_id"]
    if actor is not None:
        # The actor owns this ephemeral full projection and always drops its
        # cursor inside the mailbox. No stream, player presence or clock hook.
        capture = await actor.capture_delayed_spectator()
        if capture["lifecycle"]["status"] != game["status"]:
            raise HTTPException(409, _UNAVAILABLE)
        return capture["packet"]
    async with runtime._game_load_scope(game_id):
        if runtime._game_actor(game_id) is not None:
            raise HTTPException(409, _UNAVAILABLE)
        reading = asyncio.create_task(asyncio.to_thread(_saved_packet, runtime, game_id, game["status"]))
        try:
            return await asyncio.shield(reading)
        except asyncio.CancelledError:
            await asyncio.gather(reading, return_exceptions=True)
            raise


def _snapshot_id(game):
    identity = (game["game_id"], game["status"], game["state_revision"], game["updated_at"])
    return sha256(json.dumps(identity).encode()).hexdigest()


def register_admin_match_routes(router: APIRouter) -> None:
    @router.get("/matches")
    def _admin_matches(request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        with runtime.store._connection() as db:
            guest_id = guest["guest_id"]
            keys = _access(db, runtime.store, guest_id, request)
            games = match_rows(db, runtime, guest_id, dashboard=_DASHBOARD <= keys,
                               moderation=bool(keys & MATCH_CONTROLS))
            return private_json({"games": list(games.values())})

    @router.get("/matches/{game_id}")
    def _admin_read_match(game_id: str, request: Request, guest=Depends(_guest), runtime=Depends(_runtime)):
        game, controls = _detail(request, runtime, guest["guest_id"], game_id)
        return private_json({"game": game, "permissions": controls})

    @router.get("/matches/{game_id}/spectate")
    async def _admin_spectate(
        game_id: str, request: Request, since: str | None = Query(default=None, max_length=64),
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        guest_id = guest["guest_id"]

        def authorized_game():
            return _detail(request, runtime, guest_id, game_id, preview=True)[0]

        return await match_preview(runtime, game_id, since, authorized_game)


async def match_preview(runtime, game_id, since, authorized_game):
    # The two transports share one limit, never a cached image or a packet.
    in_flight = runtime.match_preview_requests
    game = authorized_game()
    snapshot_id = _snapshot_id(game)
    if since == snapshot_id:
        return private_json({"game": game, "snapshot_id": snapshot_id, "unchanged": True})
    if game_id in in_flight or len(in_flight) >= 2:
        raise HTTPException(429, "A board preview is already in progress. Try again shortly.",
                            headers={"Retry-After": "2"})
    in_flight.add(game_id)
    try:
        actor = runtime._game_actor(game_id)
        try:
            packet = await _preview_packet(runtime, game, actor)
        except (GameActorClosed, GameActorUnavailable, KeyError, OSError, ValueError, sqlite3.DatabaseError):
            raise HTTPException(409, _UNAVAILABLE) from None
        # Do not hold a read transaction while waiting for the actor or
        # disk. A concurrent logout, demotion or timeline swap wins.
        current = authorized_game()
        if runtime._game_actor(game_id) is not actor or _snapshot_id(current) != snapshot_id:
            raise HTTPException(409, _UNAVAILABLE)
        board = _public_board(packet, current)
        return private_json({"game": current, "snapshot_id": snapshot_id, "packet": board})
    finally:
        in_flight.discard(game_id)
