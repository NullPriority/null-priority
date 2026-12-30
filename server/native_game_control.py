"""Pace configured native Local AI seats through the existing match owner."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal, Protocol

from quorune.runtime import GameActorUnavailable


PilotProgress = Literal["advanced", "waiting", "closed"]


class MatchNotifications(Protocol):
    def version(self, game_id: str) -> int: ...
    def notify(self, game_id: str) -> None: ...
    async def wait(self, game_id: str, after: int, timeout: float = 15) -> int: ...


class NativePilotSchedule:
    """One paced worker per native match, with at most one admitted move at a time."""

    _MOVE_INTERVAL = 0.08

    def __init__(self, hub: MatchNotifications, advance: Callable[[str], Awaitable[PilotProgress]]) -> None:
        self._hub = hub
        self._advance = advance
        self._workers: dict[str, asyncio.Task[None]] = {}
        self._closed = False

    def ensure(self, game_id: str) -> None:
        if self._closed or game_id in self._workers:
            return
        task = asyncio.create_task(self._run(game_id), name=f"native-local-ai-{game_id}")
        self._workers[game_id] = task
        task.add_done_callback(lambda _: self._workers.pop(game_id, None))

    async def _run(self, game_id: str) -> None:
        while not self._closed:
            version = self._hub.version(game_id)
            try:
                progress = await self._advance(game_id)
            except GameActorUnavailable:
                # Recovery is retried by the same serialized owner. An actor
                # whose lease was lost must not busy-loop or bypass that lease.
                progress = "waiting"
            if progress == "closed":
                return
            if progress == "advanced":
                await asyncio.sleep(self._MOVE_INTERVAL)
                continue
            try:
                await self._hub.wait(game_id, version)
            except TimeoutError:
                continue

    async def close(self) -> None:
        self._closed = True
        workers = tuple(self._workers.values())
        for task in workers:
            task.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
