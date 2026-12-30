"""Authenticated unanimous human rewind votes and durable timeline replacement."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from fastapi import Depends, FastAPI, Query, Request
from pydantic import Field

from quorune.carddb import CardDatabase
from quorune.record import _atomic_json
from quorune.record_rewind import prepare_rewind, public_resolution_labels, rewind_boundaries
from quorune.record_trust import VerifiedRecordRulesCache

from .permissions import effective_permissions, has_permission
from .request_auth import HexId32, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import ServerStore, StoreConflict, StoreForbidden, StoreNotFound, token_hash, utc_now


@dataclass(frozen=True, slots=True)
class InterruptedGame:
    proposal_id: str
    guest_id: str
    credential_hash: str


class GameRewinds:
    def __init__(self, store: ServerStore) -> None:
        self.store = store
        # Resume only a pause actually taken by this process. A server restart,
        # explicit stop or hold leaves the verified boundary paused.
        self._interrupted: dict[str, InterruptedGame] = {}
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

    def hold(self, game_id: str) -> None:
        self._interrupted.pop(game_id, None)

    def interrupted(self, game_id: str, proposal_id: str, guest_id: str, token: str) -> None:
        self._interrupted[game_id] = InterruptedGame(proposal_id, guest_id, token_hash(token))

    def resume_candidate(self, game_id: str) -> InterruptedGame | None:
        return self._interrupted.get(game_id)

    def _write(self, db, game_id: str, data: dict[str, Any]) -> None:
        db.execute("""
            INSERT INTO game_rewinds(game_id,data) VALUES (?,?)
            ON CONFLICT(game_id) DO UPDATE SET data=excluded.data
        """, (game_id, json.dumps(data)))

    def public_state(self, game_id: str, active_seats: Sequence[str] | None = None) -> dict[str, Any] | None:
        current = self._known.get(game_id)
        if current is None:
            return None
        public = {key: value for key, value in current.items() if key != "_electorate"}
        if active_seats is not None and public["status"] == "pending":
            public["voters"] = [voter for voter in public["voters"] if voter["seat"] in active_seats]
        return public

    def _public_proposal(self, game_id: str) -> dict[str, Any]:
        proposal = self.public_state(game_id)
        assert proposal is not None
        return proposal

    def pending(self, game_id: str) -> bool:
        return (self.public_state(game_id) or {}).get("status") in {"freezing", "pending", "applying"}

    @staticmethod
    def _humans(db, game_id: str):
        return db.execute("""
            SELECT s.seat, s.guest_id, g.display_name FROM games match
            JOIN room_seats s ON s.room_id = match.room_id
            JOIN room_members m ON m.room_id=s.room_id AND m.guest_id=s.guest_id AND m.spectator=0
            JOIN guest_sessions g ON g.guest_id = s.guest_id
            WHERE match.game_id = ? AND g.is_system_account = 0 AND g.revoked_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM room_codex_seats b WHERE b.room_id=s.room_id AND b.seat=s.seat)
              AND NOT EXISTS (SELECT 1 FROM room_guest_admission a
                              WHERE a.room_id=s.room_id AND a.guest_id=s.guest_id AND a.decision='ban')
            ORDER BY s.seat
        """, (game_id,)).fetchall()

    def voters(self, game_id: str, guest_id: str, active_seats: Sequence[str] | None = None) -> tuple[str, list[dict[str, str]]]:
        with self.store._connection() as db:
            rows = self._humans(db, game_id)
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
        self.hold(game_id)
        previous = self.public_state(game_id) or {}
        data = {
            "id": uuid4().hex, "status": "freezing", "from_revision": lifecycle["state_revision"],
            "timeline_id": previous.get("timeline_id"),
            "from_turn": lifecycle["turn_sequence"], "proposer": seat, "target": target,
            "voters": voters, "votes": {seat: True},
        }
        with self.store._connection(write=True) as db:
            current = {row["seat"]: row["guest_id"] for row in self._humans(db, game_id)}
            if current.get(seat) != guest_id or any(voter["seat"] not in current for voter in voters):
                raise StoreForbidden("Rewind permissions or human seats changed")
            data["_electorate"] = {voter["seat"]: current[voter["seat"]] for voter in voters}
            self._write(db, game_id, data)
        self._known[game_id] = data
        return self._public_proposal(game_id)

    def vote(self, game_id: str, guest_id: str, proposal_id: str, allow: bool, lifecycle: dict[str, Any]) -> dict[str, Any]:
        seat, voters = self.voters(game_id, guest_id, lifecycle["active_seats"])
        current = self.public_state(game_id)
        if not current or current["id"] != proposal_id or current["status"] != "pending":
            raise StoreConflict("This rewind vote has closed")
        if lifecycle["status"] != "paused" or lifecycle["state_revision"] != current["from_revision"]:
            raise StoreConflict("The table changed after the rewind vote opened")
        expected = {row["seat"] for row in current["voters"] if row["seat"] in lifecycle["active_seats"]}
        if allow and (not voters or {row["seat"] for row in voters} != expected):
            return self._status(game_id, current, "failed")
        votes = {**current["votes"], seat: allow}
        status = ("declined" if not allow else "applying"
                  if all(votes.get(row["seat"]) is True for row in voters) else "pending")
        return self._status(game_id, current, status, voters=voters, votes=votes)

    def _authorized(self, db, game_id: str, vote: dict[str, Any]) -> bool:
        humans = {row["seat"]: row["guest_id"] for row in self._humans(db, game_id)}
        proposer = humans.get(vote["proposer"])
        electorate = vote.get("_electorate")
        return (proposer is not None and isinstance(electorate, dict) and bool(electorate)
                and all(seat in humans and humans[seat] == guest_id for seat, guest_id in electorate.items())
                and all(voter["seat"] in electorate for voter in vote["voters"])
                and "player.rewind" in effective_permissions(db, self.store, proposer, game_id))

    def _status(self, game_id: str, current: dict[str, Any], status: str, **changes) -> dict[str, Any]:
        accepted = self._known.get(game_id)
        if not accepted or accepted["id"] != current["id"]:
            raise StoreConflict("The rewind vote changed")
        next_state = {**current, **changes, "status": status, "_electorate": accepted.get("_electorate")}
        with self.store._connection(write=True) as db:
            if status in {"pending", "applying"} and not self._authorized(db, game_id, next_state):
                next_state["status"] = "failed"
            self._write(db, game_id, next_state)
        if next_state["status"] in {"declined", "failed"}:
            self.hold(game_id)
        self._known[game_id] = next_state
        return self._public_proposal(game_id)

    def mark_ready(self, game_id: str, proposal: dict[str, Any]) -> dict[str, Any]:
        ready = all(proposal["votes"].get(voter["seat"]) is True for voter in proposal["voters"])
        return self._status(game_id, proposal, "applying" if ready else "pending")

    def fail(self, game_id: str) -> None:
        if current := self.public_state(game_id):
            self._status(game_id, current, "failed")

    def restore(
        self, game_id: str, directory: Path, database_for_game: Callable[[], CardDatabase],
        *, rules_cache: VerifiedRecordRulesCache | None = None,
        prepare: Callable[[Path, Path, dict[str, Any]], list[str]] | None = None,
        installed: Callable[[Path], str | None] | None = None,
    ) -> None:
        """Rotate the verified paused record and finalize the vote after the swap."""
        current = self._known.get(game_id)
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
            if prepare is not None:
                discarded = prepare(directory, prepared, current)
            else:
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
                # Authority may have changed while votes or replay were pending.
                # Once rotation begins, recovery must finish the same swap.
                if not self._authorized(db, game_id, current):
                    raise ValueError("Rewind permissions or human seats changed")
                directory.rename(previous)
            if not directory.exists():
                prepared.rename(directory)
            installed_vote = (installed(directory) if installed is not None else
                              json.loads((directory / "manifest.json").read_bytes()).get("rewind_vote_id"))
            if installed_vote != current["id"]:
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


def _identify_rewind_voter(runtime, request: Request, game_id: str, guest: dict[str, Any], *, propose=False):
    caller = runtime.store.authenticate(_bearer(request) or "")
    if caller["guest_id"] != guest["guest_id"]:
        raise StoreForbidden("The guest session changed")
    if propose and not has_permission(runtime.store, caller["guest_id"], "player.rewind", game_id=game_id):
        raise StoreForbidden("You cannot propose a rewind in this match")
    return runtime.rewinds.voters(game_id, caller["guest_id"])


async def _inspect_rewind(runtime, game_id: str):
    if game_id in runtime.native_games:
        return None, await runtime.native_games.rewind_inspect(game_id)
    actor = await runtime.actor(game_id)
    return actor, await actor.inspect()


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
    def admit_native(current: dict[str, Any]) -> None:
        seat, _ = _identify_rewind_voter(runtime, request, game_id, guest, propose=True)
        if (current["status"] != lifecycle["status"] or current["state_revision"] != body.revision
                or current.get("timeline_id") != lifecycle.get("timeline_id")
                or current.get("native_pilot_recovery_required")
                or current["status"] == "paused" and (current.get("pause_reason") or {}).get("kind") != "administrative_stop"):
            raise StoreConflict("The table changed before the rewind vote could open")
        if seat not in current["active_seats"]:
            raise StoreForbidden("Only human players still in this match can vote")

    def admit():
        seat, _ = _identify_rewind_voter(runtime, request, game_id, guest, propose=True)
        session = actor.service.session
        # A stop and resume can both happen at exactly the same revision.
        # Refuse a stale actor or a changed pause before taking ownership of it.
        reason = session.pause_reason or {}
        same_lifecycle = (
            session.record_status in {"created", "in_progress"} if lifecycle["status"] == "active"
            else session.record_status == "paused" and reason.get("kind") == "administrative_stop"
            and reason.get("source") != "codex_pilot"
        )
        if (runtime._game_actor(game_id) is not actor or not same_lifecycle
                or session.state.game_over or session.state.revision != body.revision):
            raise StoreConflict("The table changed before the rewind vote could open")
        if seat not in session.state.active_seats():
            raise StoreForbidden("Only human players still in this match can vote")

    candidate = {key: value for key, value in target.items() if key != "resolved_refs"}
    if actor is None:
        admit_native(lifecycle)
    else:
        admit()
    proposal = runtime.rewinds.propose(game_id, guest["guest_id"], candidate, lifecycle)
    try:
        if lifecycle["status"] == "active" and not runtime.game_reconnects.seats_for_game(runtime.store, game_id):
            runtime.rewinds.interrupted(game_id, proposal["id"], guest["guest_id"], _bearer(request) or "")
        # Even an existing administrative pause must pass serialized admission.
        # GameActor leaves the original reason intact on an idempotent stop.
        if actor is None:
            paused = await runtime.native_games.change_lifecycle(game_id, "paused", "A rewind vote is open", admit_native)
        else:
            paused = await actor.pause("A rewind vote is open", admit=admit)
        if not paused["changed"]:
            runtime.rewinds.hold(game_id)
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
            _, voters = _identify_rewind_voter(runtime, request, game_id, guest, propose=True)
            if not voters:
                return {"enabled": False, "targets": []}
            actor, lifecycle = await _inspect_rewind(runtime, game_id)
            if lifecycle["status"] not in {"active", "paused"} or (
                lifecycle["status"] == "paused" and (lifecycle.get("pause_reason") or {}).get("kind") != "administrative_stop"
            ) or lifecycle.get("native_pilot_recovery_required"):
                return {"enabled": False, "targets": []}
            runtime.rewinds.voters(game_id, guest["guest_id"], lifecycle["active_seats"])
            if actor is None:
                targets = await runtime.native_games.rewind_targets(game_id, offset=offset)
            else:
                directory = runtime.records.game_directory(game_id)
                def read():
                    with runtime.records._record_lock(game_id):
                        return [
                            {key: value for key, value in target.items() if key != "resolved_refs"}
                            for target in runtime.rewinds.targets(directory, offset=offset)
                        ]
                targets = await asyncio.to_thread(read)
            # A slow archive read may span a credential, role or timeline change.
            current_actor, current = await _inspect_rewind(runtime, game_id)
            _identify_rewind_voter(runtime, request, game_id, guest, propose=True)
            if (current_actor is not actor or current["status"] != lifecycle["status"]
                    or current["state_revision"] != lifecycle["state_revision"]
                    or current.get("timeline_id") != lifecycle.get("timeline_id")):
                raise StoreConflict("The table changed. Open Rewind to pick a current boundary.")
            _, voters = runtime.rewinds.voters(game_id, guest["guest_id"], current["active_seats"])
            if not voters:
                return {"enabled": False, "targets": []}
            return {
                "enabled": True, "revision": lifecycle["state_revision"], "turn": lifecycle["turn_sequence"],
                "voters": voters, "targets": targets,
            }
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc

    @app.post("/api/v1/games/{game_id}/rewind", dependencies=[Depends(_csrf)])
    async def propose_rewind(
        game_id: str, body: RewindProposal, request: Request, guest=Depends(_guest), runtime=Depends(_runtime),
    ):
        try:
            _identify_rewind_voter(runtime, request, game_id, guest, propose=True)
            actor, lifecycle = await _inspect_rewind(runtime, game_id)
            if lifecycle.get("native_pilot_recovery_required") or (
                lifecycle["status"] == "paused" and (lifecycle.get("pause_reason") or {}).get("kind") != "administrative_stop"
            ):
                raise StoreConflict("This pause does not allow a rewind")
            if lifecycle["status"] not in {"active", "paused"} or lifecycle["state_revision"] != body.revision:
                raise StoreConflict("The table changed. Open Rewind to pick a current boundary.")
            if actor is None:
                directory = runtime.native_games.rewind_directory(game_id)
                targets = await runtime.native_games.rewind_targets(game_id, command=body.command)
                target = next(iter(targets), None)
            else:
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
            _, lifecycle = await _inspect_rewind(runtime, game_id)
            # Consent and veto belong to every active human, even if only
            # selected players can initiate a new proposal.
            _identify_rewind_voter(runtime, request, game_id, guest)
            # Mark the vote durably before doing the slower replay.
            result = runtime.rewinds.vote(game_id, guest["guest_id"], body.proposal_id, body.approve, lifecycle)
            runtime.hub.notify(game_id)
            if result["status"] == "applying":
                runtime.spawn(runtime.apply_game_rewind(game_id), name=f"game-rewind:{game_id}")
            return {"proposal": result}
        except (StoreForbidden, StoreNotFound, StoreConflict) as exc:
            raise _translate_store_error(exc) from exc
