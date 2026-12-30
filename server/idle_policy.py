"""Check room and game inactivity without ever rewriting a game outside its actor."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
from typing import TYPE_CHECKING

from . import site_controls

if TYPE_CHECKING:
    from .app import ServerRuntime
    from .store import ServerStore


_LOG = logging.getLogger(__name__)
CHECK_SECONDS = 30


class _NoLongerIdle(Exception):
    """Another action, lifecycle change or configuration edit won the race."""


@dataclass(frozen=True)
class _Candidate:
    game_id: str
    state_revision: int
    updated_at: str
    minutes: int
    policy_revision: int


def _cutoff(minutes: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def _candidates(store: ServerStore) -> list[_Candidate]:
    with store._connection() as db:
        db.execute("BEGIN")
        policy = site_controls.idle_configuration(db)
        if policy is None or site_controls.handoff_pending(db) or site_controls.controls(db)["frozen"]:
            return []
        minutes = policy["game_idle_minutes"]
        return [
            _Candidate(*row, minutes, policy["revision"])
            for row in db.execute("""
                SELECT game_id, state_revision, updated_at FROM games
                WHERE status='active' AND updated_at <= ? ORDER BY updated_at, game_id
            """, (_cutoff(minutes),))
        ]


def _busy(runtime: ServerRuntime, game_id: str) -> bool:
    return (game_id in runtime.resident_commands or runtime.rewinds.pending(game_id)
            or game_id in runtime._invalid_recovery or game_id in runtime._recovering_games)


async def _pause_if_idle(runtime: ServerRuntime, candidate: _Candidate) -> None:
    game_id = candidate.game_id
    if _busy(runtime, game_id):
        return

    def check_current() -> None:
        # This runs inside the serialized writer after all earlier moves.
        # No write lock or network work is held while waiting in the mailbox.
        if _busy(runtime, game_id):
            raise _NoLongerIdle
        with runtime.store._connection() as db:
            db.execute("PRAGMA busy_timeout=0")
            if not db.execute("""
                SELECT 1 FROM games g, idle_policy p, site_controls c
                WHERE g.game_id=? AND g.status='active' AND g.state_revision=?
                  AND g.updated_at=? AND g.updated_at<=?
                  AND p.singleton=1 AND p.revision=? AND p.game_idle_minutes=?
                  AND c.singleton=1 AND c.frozen=0
                  AND NOT EXISTS (SELECT 1 FROM release_handoff WHERE expires_at > unixepoch())
            """, (game_id, candidate.state_revision, candidate.updated_at, _cutoff(candidate.minutes),
                  candidate.policy_revision, candidate.minutes)).fetchone():
                raise _NoLongerIdle

    unit = "minute" if candidate.minutes == 1 else "minutes"
    reason = f"Paused after {candidate.minutes} {unit} without a move."
    if game_id in runtime.native_games:
        await runtime.native_games.change_lifecycle(game_id, "paused", reason, lambda _: check_current())
        return

    def admit(actor) -> None:
        if actor.requires_recovery or runtime._game_actor(game_id) is not actor:
            raise _NoLongerIdle
        check_current()

    await runtime.pause_game(game_id, reason, admit=admit)


async def enforce_idle_policy(runtime: ServerRuntime) -> None:
    await asyncio.to_thread(runtime.store.expire_lobbies)
    for candidate in await asyncio.to_thread(_candidates, runtime.store):
        try:
            await _pause_if_idle(runtime, candidate)
        except _NoLongerIdle:
            continue
        except Exception as exc:
            # A missing snapshot or unavailable writer must not block other games.
            _LOG.warning("Idle pause deferred for game %s (%s)", candidate.game_id, type(exc).__name__)


async def maintain_idle_policy(runtime: ServerRuntime) -> None:
    while True:
        try:
            await enforce_idle_policy(runtime)
        except Exception:
            _LOG.exception("Idle maintenance failed, retrying next interval")
        await asyncio.sleep(CHECK_SECONDS)
