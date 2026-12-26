"""Authenticated unanimous human rewind votes and durable timeline replacement."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
import json
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from fastapi import Depends, FastAPI, Query, Request
from pydantic import Field

from quorune.carddb import CardDatabase
from quorune.record import _atomic_json
from quorune.record_rewind import prepare_rewind, public_resolution_labels, rewind_boundaries
from quorune.record_trust import VerifiedRecordRulesCache

from .request_auth import HexId32, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound, utc_now


class GameRewinds:
    def __init__(self, store: ServerStore) -> None:
        self.store = store
        with store._connection(write=True) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS game_rewinds (
                    game_id TEXT PRIMARY KEY REFERENCES games(game_id) ON DELETE CASCADE,
                    data TEXT NOT NULL
                )
            """)
            self._known = {row["game_id"]: json.loads(row["data"])
                           for row in db.execute("SELECT game_id,data FROM game_rewinds")}
            for game_id, vote in self._known.items():
                if vote["status"] == "freezing":
                    vote["status"] = "failed"
                    self._write(db, game_id, vote)

    def _write(self, db, game_id: str, data: dict[str, Any]) -> None:
        db.execute("""
            INSERT INTO game_rewinds(game_id,data) VALUES (?,?)
            ON CONFLICT(game_id) DO UPDATE SET data=excluded.data
        """, (game_id, json.dumps(data)))

    def public_state(self, game_id: str, active_seats: Sequence[str] | None = None) -> dict[str, Any] | None:
        current = self._known.get(game_id)
        if active_seats is None or current is None or current["status"] != "pending":
            return current
        return {**current, "voters": [voter for voter in current["voters"] if voter["seat"] in active_seats]}

    def pending(self, game_id: str) -> bool:
        return (self.public_state(game_id) or {}).get("status") in {"freezing", "pending", "applying"}

    def voters(self, game_id: str, guest_id: str, active_seats: Sequence[str] | None = None) -> tuple[str, list[dict[str, str]]]:
        with self.store._connection() as db:
            rows = db.execute("""
                SELECT s.seat, s.guest_id, g.display_name FROM games match
                JOIN room_seats s ON s.room_id = match.room_id
                JOIN guest_sessions g ON g.guest_id = s.guest_id
                WHERE match.game_id = ? AND g.is_system_account = 0 AND g.revoked_at IS NULL
                  AND NOT EXISTS (SELECT 1 FROM room_codex_seats b WHERE b.room_id=s.room_id AND b.seat=s.seat)
                ORDER BY s.seat
            """, (game_id,)).fetchall()
        seat = next((row["seat"] for row in rows if row["guest_id"] == guest_id), None)
        if seat is None or (active_seats is not None and seat not in active_seats):
            raise StoreForbidden("Only human players still in this match can vote")
        eligible = rows if active_seats is None else [row for row in rows if row["seat"] in active_seats]
        return seat, [{"seat": row["seat"], "name": row["display_name"]} for row in eligible] if len(rows) >= 2 else []

    def targets(self, directory: Path, *, offset: int = 0) -> list[dict[str, Any]]:
        return rewind_boundaries(directory, offset=offset)

    def propose(self, game_id: str, guest_id: str, target: dict[str, Any], lifecycle: dict[str, Any]) -> dict[str, Any]:
        seat, voters = self.voters(game_id, guest_id, lifecycle["active_seats"])
        if not voters:
            raise StoreConflict("Rewind is available for matches with multiple human seats")
        if self.pending(game_id):
            raise StoreConflict("A rewind vote is already open")
        previous = self.public_state(game_id) or {}
        data = {
            "id": uuid4().hex, "status": "freezing", "from_revision": lifecycle["state_revision"],
            "timeline_id": previous.get("timeline_id"),
            "from_turn": lifecycle["turn_sequence"], "proposer": seat, "target": target,
            "voters": voters, "votes": {seat: True},
        }
        with self.store._connection(write=True) as db:
            self._write(db, game_id, data)
        self._known[game_id] = data
        return data

    def vote(self, game_id: str, guest_id: str, proposal_id: str, allow: bool, lifecycle: dict[str, Any]) -> dict[str, Any]:
        seat, voters = self.voters(game_id, guest_id, lifecycle["active_seats"])
        current = self.public_state(game_id)
        if not current or current["id"] != proposal_id or current["status"] != "pending":
            raise StoreConflict("This rewind vote has closed")
        if lifecycle["status"] != "paused" or lifecycle["state_revision"] != current["from_revision"]:
            raise StoreConflict("The table changed after the rewind vote opened")
        if allow and (not voters or not {row["seat"] for row in voters} <= {row["seat"] for row in current["voters"]}):
            raise StoreConflict("The human seats changed. Start a new rewind vote.")
        votes = {**current["votes"], seat: allow}
        status = ("declined" if not allow else "applying"
                  if all(votes.get(row["seat"]) is True for row in voters) else "pending")
        return self._status(game_id, current, status, voters=voters, votes=votes)

    def _status(self, game_id: str, current: dict[str, Any], status: str, **changes) -> dict[str, Any]:
        next_state = {**current, **changes, "status": status}
        with self.store._connection(write=True) as db:
            self._write(db, game_id, next_state)
        self._known[game_id] = next_state
        return next_state

    def mark_ready(self, game_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        ready = all(proposal["votes"].get(voter["seat"]) is True for voter in proposal["voters"])
        return self._status(game_id, proposal, "applying" if ready else "pending")

    def fail(self, game_id: str) -> None:
        if current := self.public_state(game_id):
            self._status(game_id, current, "failed")

    def restore(
        self, game_id: str, directory: Path, database_for_game: Callable[[], CardDatabase],
        *, rules_cache: VerifiedRecordRulesCache | None = None,
    ) -> None:
        """Rotate the verified paused record and finalize the vote after the swap."""
        current = self.public_state(game_id)
        if not current or current["status"] != "applying":
            return
        root = directory.parent.resolve(strict=True)
        backup = (root / ".rewinds" / game_id / current["id"]).resolve()
        if not backup.is_relative_to(root) or directory.parent != root:
            raise ValueError("Invalid rewind archive location")
        backup.mkdir(parents=True, exist_ok=True)
        previous = backup / "original"
        ready = backup / "prepared.json"
        if not ready.exists():
            if previous.exists() or not directory.is_dir():
                raise ValueError("Missing prepared rewind record")
            # Interrupted preparation can be repeated in an independent directory.
            prepared = backup / ("prepared-" + uuid4().hex)
            discarded = prepare_rewind(
                directory, prepared, database_for_game(), current["target"], current["from_revision"],
                rules_cache=rules_cache,
            )
            manifest = json.loads((prepared / "manifest.json").read_bytes())
            manifest["rewind_vote_id"] = current["id"]
            _atomic_json(prepared / "manifest.json", manifest)
            _atomic_json(ready, {"prepared": prepared.name, "discarded": discarded})
        receipt = json.loads(ready.read_bytes())
        prepared = (backup / receipt["prepared"]).resolve()
        if prepared.parent != backup:
            raise ValueError("Invalid prepared rewind location")

        with self.store._connection(write=True) as db:
            row = db.execute("SELECT status,state_revision FROM games WHERE game_id=?", (game_id,)).fetchone()
            if tuple(row) != ("paused", current["from_revision"]):
                raise ValueError("The pause no longer matches this rewind vote")
            if not previous.exists():
                directory.rename(previous)
            if not directory.exists():
                prepared.rename(directory)
            manifest = json.loads((directory / "manifest.json").read_bytes())
            if manifest.get("rewind_vote_id") != current["id"]:
                raise ValueError("The switched record does not match the vote")
            target = current["target"]
            db.execute("UPDATE games SET state_revision=?,updated_at=? WHERE game_id=?", (target["revision"], utc_now(), game_id))
            db.executemany("DELETE FROM idempotency_records WHERE game_id=? AND command_id=?",
                           ((game_id, command) for command in receipt["discarded"]))
            db.execute("DELETE FROM game_response_times WHERE game_id=? AND state_revision>?", (game_id, target["revision"]))
            completed = {**current, "status": "complete", "timeline_id": current["id"]}
            self._write(db, game_id, completed)
        self._known[game_id] = completed


class RewindProposal(StrictModel):
    revision: int = Field(ge=0)
    command: int = Field(ge=0)


class RewindVote(StrictModel):
    proposal_id: HexId32
    approve: bool


def find_target(directory: Path, command: int, count: int) -> dict[str, Any] | None:
    return next((target for target in rewind_boundaries(directory, limit=count) if target["command"] == command), None)


def _identify_rewind_voter(runtime, request: Request, game_id: str, guest: dict[str, Any]):
    caller = runtime.store.authenticate(_bearer(request) or "")
    if caller["guest_id"] != guest["guest_id"]:
        raise StoreForbidden("The guest session changed")
    return runtime.rewinds.voters(game_id, caller["guest_id"])


async def _freeze_rewind_proposal(
    runtime,
    actor,
    request: Request,
    game_id: str,
    body: RewindProposal,
    guest: dict[str, Any],
    lifecycle: dict[str, Any],
    directory: Path,
    target: dict[str, Any],
) -> dict[str, Any]:
    def admit():
        seat, _ = _identify_rewind_voter(runtime, request, game_id, guest)
        if actor.service.session.state.revision != body.revision:
            raise StoreConflict("The table changed before the rewind vote could open")
        if seat not in actor.service.session.state.active_seats():
            raise StoreForbidden("Only human players still in this match can vote")

    candidate = {key: value for key, value in target.items() if key != "resolved_refs"}
    proposal = runtime.rewinds.propose(game_id, guest["guest_id"], candidate, lifecycle)
    try:
        if lifecycle["status"] == "active":
            await actor.pause("A rewind vote is open", admit=admit)
        else:
            admit()
        if target.get("resolved_refs"):
            def labels():
                with runtime.records._record_lock(game_id):
                    return public_resolution_labels(
                        directory, runtime._database_for_game(game_id), target, rules_cache=runtime.records.rules_cache,
                    )
            candidate = {**candidate, "resolved": await asyncio.to_thread(labels)}
        proposal = runtime.rewinds.mark_ready(game_id, {**proposal, "target": candidate})
        if proposal["status"] == "applying":
            runtime.spawn(runtime.apply_game_rewind(game_id), name=f"game-rewind:{game_id}")
    except (StoreForbidden, StoreConflict, RuntimeError, ValueError):
        runtime.rewinds.fail(game_id)
        raise
    finally:
        runtime.hub.notify(game_id)
    return {"proposal": proposal}


def register_rewind_routes(app: FastAPI) -> None:
    @app.get("/api/v1/games/{game_id}/rewind")
    async def rewind_choices(
        game_id: str, request: Request, offset: int = Query(default=0, ge=0),
        guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            _, voters = _identify_rewind_voter(runtime, request, game_id, guest)
            if not voters:
                return {"enabled": False, "targets": []}
            actor = await runtime.actor(game_id)
            lifecycle = await actor.inspect()
            if lifecycle["status"] not in {"active", "paused"}:
                return {"enabled": False, "targets": []}
            _, voters = runtime.rewinds.voters(game_id, guest["guest_id"], lifecycle["active_seats"])
            directory = runtime.records.game_directory(game_id)
            def read():
                with runtime.records._record_lock(game_id):
                    return [
                        {key: value for key, value in target.items() if key != "resolved_refs"}
                        for target in runtime.rewinds.targets(directory, offset=offset)
                    ]
            return {
                "enabled": True, "revision": lifecycle["state_revision"], "turn": lifecycle["turn_sequence"],
                "voters": voters, "targets": await asyncio.to_thread(read),
            }
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/games/{game_id}/rewind", dependencies=[Depends(_csrf)])
    async def propose_rewind(
        game_id: str, body: RewindProposal, request: Request, guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            _identify_rewind_voter(runtime, request, game_id, guest)
            actor = await runtime.actor(game_id)
            lifecycle = await actor.inspect()
            if lifecycle["status"] not in {"active", "paused"} or lifecycle["state_revision"] != body.revision:
                raise StoreConflict("The table changed. Open Rewind to pick a current boundary.")
            directory = runtime.records.game_directory(game_id)
            def find():
                with runtime.records._record_lock(game_id):
                    return find_target(directory, body.command, lifecycle["commands"])
            target = await asyncio.to_thread(find)
            if target is None or target["revision"] >= body.revision:
                raise StoreConflict("That decision is no longer available")
            completion = asyncio.create_task(
                _freeze_rewind_proposal(runtime, actor, request, game_id, body, guest, lifecycle, directory, target),
            )
            try:
                return await asyncio.shield(completion)
            except asyncio.CancelledError:
                await asyncio.gather(completion, return_exceptions=True)
                raise
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/games/{game_id}/rewind/vote", dependencies=[Depends(_csrf)])
    async def vote_rewind(
        game_id: str, body: RewindVote, request: Request, guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            _identify_rewind_voter(runtime, request, game_id, guest)
            actor = await runtime.actor(game_id)
            lifecycle = await actor.inspect()
            # Mark the vote durably before doing the slower replay.
            result = runtime.rewinds.vote(game_id, guest["guest_id"], body.proposal_id, body.approve, lifecycle)
            runtime.hub.notify(game_id)
            if result["status"] == "applying":
                runtime.spawn(runtime.apply_game_rewind(game_id), name=f"game-rewind:{game_id}")
            return {"proposal": result}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
