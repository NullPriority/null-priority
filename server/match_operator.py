"""Direct loopback-only match operations. Codex is never a browser principal."""

from __future__ import annotations

from hashlib import sha256
import hmac
import os
import re
import sqlite3

from fastapi import APIRouter, FastAPI, HTTPException, Request

from quorune.persistence import GAME_ID_RE
from quorune.runtime import GameActorClosed, GameActorUnavailable, GameLifecycleConflict

from .admin_matches import MATCH_CONTROLS, match_preview, match_rows
from .request_auth import SHA256_HEX_RE, _runtime, private_json
from .site_controls import require_resumable
from .store import StoreConflict, StoreForbidden, StoreNotFound, utc_now

_PREFIX = "/api/v1/operator/matches"
_CONFIG = "MTG_MATCH_OPERATOR_SHA256"
_HEADERS = {
    b"host", b"authorization", b"accept", b"accept-encoding", b"user-agent",
    b"content-type", b"content-length", b"connection", b"cache-control", b"pragma",
}
_AUDIT_LIMIT = 512


def _configured() -> str:
    digest = os.environ.get(_CONFIG, "")
    if not SHA256_HEX_RE.fullmatch(digest):
        raise HTTPException(404, "Not found")
    return digest


def _authorize(digest: str) -> None:
    # This also runs at the actor boundary, after any queue or pilot handoff.
    if not hmac.compare_digest(_configured(), digest):
        raise HTTPException(401, "Operator authorization required")


def _credential(request: Request) -> str:
    _configured()
    scope = request.scope
    server = scope.get("server")
    if (not server or server[0] != "127.0.0.1" or not server[1] or scope.get("scheme") != "http"
            or request.client is None or request.client.host != "127.0.0.1"):
        raise HTTPException(403, "Direct local transport required")
    # Accept the narrow client vocabulary, rejecting all forwarding hints,
    # browser context, cookies and guest selectors, including empty values.
    headers: dict[bytes, bytes] = {}
    for name, value in scope["headers"]:
        name = name.lower()
        if name not in _HEADERS or name in headers:
            raise HTTPException(403, "Unexpected operator headers")
        headers[name] = value
    if headers.get(b"host") != f"127.0.0.1:{server[1]}".encode("ascii"):
        raise HTTPException(403, "Direct local authority required")
    match = re.fullmatch(rb"Bearer ([0-9a-f]{64})", headers.get(b"authorization", b""))
    if match is None:
        raise HTTPException(401, "Operator authorization required")
    digest = sha256(match[1]).hexdigest()
    _authorize(digest)
    return digest


async def _input(request: Request, action: str, game_id: str | None) -> str | None:
    if game_id is not None and not GAME_ID_RE.fullmatch(game_id):
        raise HTTPException(404, "Match not found")
    query = request.scope["query_string"]
    if query and (action != "spectate" or not re.fullmatch(rb"since=[0-9a-f]{64}", query)):
        raise HTTPException(403, "Unexpected operator query")
    if request.method == "POST":
        if request.headers.get("content-type", "").lower() != "application/json":
            raise HTTPException(422, "An empty JSON object is required")
        if request.headers.get("content-length") != "2" or await request.body() != b"{}":
            raise HTTPException(422, "An empty JSON object is required")
    elif request.headers.get("content-length", "0") != "0" or await request.body():
        raise HTTPException(422, "Unexpected operator request body")
    return query[6:].decode("ascii") if query else None


def _audit(store, action: str, game_id: str | None, digest: str) -> int:
    # Commit admission before dispatch. No key, headers, body, names, request
    # target or caller-supplied identifiers are written to the audit table.
    with store._connection(write=True) as db:
        _authorize(digest)
        if game_id is not None and not db.execute("SELECT 1 FROM games WHERE game_id=?", (game_id,)).fetchone():
            raise HTTPException(404, "Match not found")
        db.execute("""
            CREATE TABLE IF NOT EXISTS match_operator_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL,
                actor TEXT NOT NULL CHECK(actor='Codex'),
                operation TEXT NOT NULL CHECK(operation IN ('list','detail','spectate','stop','resume','abandon')),
                game_id TEXT,
                response_status INTEGER
            )
        """)
        event = db.execute("""
            INSERT INTO match_operator_events(occurred_at, actor, operation, game_id)
            VALUES (?, 'Codex', ?, ?)
        """, (utc_now(), action, game_id))
        db.execute("""
            DELETE FROM match_operator_events WHERE event_id <= (
                SELECT event_id FROM match_operator_events ORDER BY event_id DESC LIMIT 1 OFFSET ?
            )
        """, (_AUDIT_LIMIT,))
        return event.lastrowid


def _read(runtime, digest, game_id=None):
    with runtime.store._connection() as db:
        db.execute("BEGIN")
        _authorize(digest)
        rows = match_rows(db, runtime, None, game_id, dashboard=True)
        if game_id is None:
            return list(rows.values())
        if game_id not in rows:
            raise HTTPException(404, "Match not found")
        return rows[game_id]


async def _control(runtime, digest: str, game_id: str, action: str) -> dict:
    def current():
        _authorize(digest)
        if game_id in runtime.resident_commands:
            raise HTTPException(409, "The match is managed by another writer")
        with runtime.store._connection() as db:
            if action == "resume":
                if runtime.rewinds.pending(game_id):
                    raise GameLifecycleConflict("Finish the rewind vote before resuming")
                require_resumable(db)
            row = db.execute("SELECT status,state_revision FROM games WHERE game_id=?", (game_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Match not found")
            return tuple(row)

    expected = current()
    if expected[0] not in {"stop": {"active"}, "resume": {"paused"}, "abandon": {"active", "paused"}}[action]:
        raise GameLifecycleConflict("Match status changed")

    def admit():
        if current() != expected:
            raise GameLifecycleConflict("Match changed while the action was pending")

    if action == "stop":
        result = await runtime.pause_game(game_id, "Match paused by Codex", admit=lambda _actor: admit())
        status = result["status"]
    elif action == "resume":
        actor = await runtime.resume_game(game_id, admit=admit)
        status = (await actor.inspect())["status"]
    else:
        await runtime.abandon_game(game_id, "Match abandoned by Codex", admit=admit)
        status = "aborted"
    return {"game": {"game_id": game_id, "status": status}}


async def _dispatch(runtime, digest, game_id, action, since):
    if action == "list":
        return private_json({"games": _read(runtime, digest)})
    if action == "detail":
        return private_json({"game": _read(runtime, digest, game_id), "permissions": sorted(MATCH_CONTROLS)})
    if action == "spectate":
        def authorized_game():
            game = _read(runtime, digest, game_id)
            if not game["can_spectate"]:
                raise HTTPException(409, "Match preview unavailable")
            return game

        return await match_preview(runtime, game_id, since, authorized_game)
    return private_json(await _control(runtime, digest, game_id, action))


async def _request(request: Request, action: str, game_id: str | None = None):
    request.state.private_response = True
    try:
        digest = _credential(request)
        since = await _input(request, action, game_id)
        runtime = _runtime(request)
        event = _audit(runtime.store, action, game_id, digest)
        code = 503
        try:
            response = await _dispatch(runtime, digest, game_id, action, since)
            _authorize(digest)
            code = response.status_code
            return response
        except HTTPException as exc:
            code = exc.status_code
            raise
        except (GameLifecycleConflict, StoreConflict, StoreForbidden, StoreNotFound):
            code = 409
            raise HTTPException(409, "Match control unavailable") from None
        finally:
            with runtime.store._connection(write=True) as db:
                db.execute("UPDATE match_operator_events SET response_status=? WHERE event_id=?", (code, event))
    except HTTPException as exc:
        # Never echo framework validation inputs or internal record diagnostics.
        return private_json({"detail": "Operator request declined"}, status=exc.status_code)
    except (GameActorClosed, GameActorUnavailable, sqlite3.Error, OSError, ValueError, KeyError):
        return private_json({"detail": "Operator request could not be confirmed"}, status=503)


def register_match_operator_routes(app: FastAPI) -> None:
    router = APIRouter(prefix=_PREFIX, include_in_schema=False)

    @router.get("")
    async def list_matches(request: Request):
        return await _request(request, "list")

    @router.get("/{game_id}")
    async def match_detail(game_id: str, request: Request):
        return await _request(request, "detail", game_id)

    @router.get("/{game_id}/spectate")
    async def spectate(game_id: str, request: Request):
        return await _request(request, "spectate", game_id)

    @router.post("/{game_id}/stop")
    async def stop(game_id: str, request: Request):
        return await _request(request, "stop", game_id)

    @router.post("/{game_id}/resume")
    async def resume(game_id: str, request: Request):
        return await _request(request, "resume", game_id)

    @router.post("/{game_id}/abandon")
    async def abandon(game_id: str, request: Request):
        return await _request(request, "abandon", game_id)

    app.include_router(router)
