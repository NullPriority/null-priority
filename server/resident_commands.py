"""Select the Rust command owner for explicitly configured test matches."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import sqlite3
from typing import Any, Protocol

from quorune.runtime import GameActorUnavailable

from .store import ServerStore, StoreForbidden, StoreNotFound


class _RustMatch(Protocol):
    def active_revision(self) -> int: ...

    def browser_command(
        self, token: str, guest_id: str, seat: str, body: bytes,
    ) -> tuple[int, bytes, int | None]: ...

    def browser_observe(
        self, token: str, guest_id: str, seat: str | None, cursor_key: str, full: bool,
    ) -> tuple[int, bytes]: ...

    def drop_cursor(self, cursor_key: str) -> None: ...

    def close(self) -> None: ...


@dataclass(slots=True)
class _OwnedMatch:
    match: _RustMatch
    revision: int
    indexed_revision: int


class ResidentCommands:
    """Keep owner selection, index synchronization, and acknowledgement ordered."""

    def __init__(
        self, game_ids: tuple[str, ...], root: Path, database: Path, store: ServerStore,
        notify: Callable[[str], None],
        preparations: Mapping[str, bytes] | None = None,
    ) -> None:
        self._root = root
        self._database = database
        self._store = store
        self._notify = notify
        self._locks = {game_id: asyncio.Lock() for game_id in game_ids}
        self._owners: dict[str, _OwnedMatch] = {}
        self._closed = False
        self._preparations = dict(preparations or {})

    def __contains__(self, game_id: str) -> bool:
        return game_id in self._locks

    def _open(self, game_id: str) -> _OwnedMatch:
        from _null_priority_resident import ResidentMatch

        row = self._store.game_row(game_id)
        if row["status"] != "active":
            raise GameActorUnavailable("The resident command profile requires an active match")
        if (prepared := self._preparations.get(game_id)) is not None:
            match = ResidentMatch(self._root, game_id, self._database, prepared)
        else:
            match = ResidentMatch(self._root, game_id, self._database)
        try:
            revision = match.active_revision()
            indexed_revision = int(row["state_revision"])
            if indexed_revision > revision:
                raise GameActorUnavailable("The match index is ahead of its resident record")
        except BaseException:
            match.close()
            raise
        owner = _OwnedMatch(match, revision, indexed_revision)
        self._owners[game_id] = owner
        return owner

    def _synchronize_index(self, game_id: str, owner: _OwnedMatch) -> bool:
        if owner.indexed_revision == owner.revision:
            return False
        self._store.update_game_state(game_id, owner.revision, "active")
        owner.indexed_revision = owner.revision
        return True

    def _execute(
        self, game_id: str, token: str, guest_id: str, seat: str, body: bytes,
    ) -> tuple[int, bytes, bool]:
        owner = self._owners.get(game_id) or self._open(game_id)
        repaired = self._synchronize_index(game_id, owner)
        status, response, revision = owner.match.browser_command(token, guest_id, seat, body)
        if revision is not None:
            owner.revision = revision
        indexed = self._synchronize_index(game_id, owner)
        return status, response, repaired or indexed

    async def submit(
        self, game_id: str, token: str, guest_id: str, seat: str, body: bytes,
    ) -> tuple[int, bytes]:
        async def run() -> tuple[int, bytes]:
            status, response, changed = await asyncio.to_thread(
                self._execute, game_id, token, guest_id, seat, body,
            )
            if changed:
                self._notify(game_id)
            return status, response

        return await self._serialized(game_id, run)

    def _observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str, full: bool,
    ) -> tuple[int, bytes, bool]:
        owner = self._owners.get(game_id) or self._open(game_id)
        repaired = self._synchronize_index(game_id, owner)
        status, payload = owner.match.browser_observe(token, guest_id, seat, cursor_key, full)
        return status, payload, repaired

    async def observe(
        self, game_id: str, token: str, guest_id: str, seat: str | None, cursor_key: str, *, full: bool,
    ) -> dict[str, Any]:
        async def run() -> dict[str, Any]:
            status, payload, repaired = await asyncio.to_thread(
                self._observe, game_id, token, guest_id, seat, cursor_key, full,
            )
            if repaired:
                self._notify(game_id)
            if status in {401, 403}:
                raise StoreForbidden("Game membership changed before observation")
            if status != 200:
                raise GameActorUnavailable("The resident projection is unavailable")
            return json.loads(payload)

        return await self._serialized(game_id, run)

    async def drop_cursor(self, game_id: str, cursor_key: str) -> None:
        async with self._locks[game_id]:
            if (owner := self._owners.get(game_id)) is not None:
                await asyncio.to_thread(owner.match.drop_cursor, cursor_key)

    async def _serialized[T](self, game_id: str, run: Callable[[], Awaitable[T]]) -> T:
        async with self._locks[game_id]:
            if self._closed:
                raise GameActorUnavailable("The resident command owner is closing")

            async def guarded() -> T:
                try:
                    return await run()
                except (GameActorUnavailable, StoreForbidden):
                    raise
                except (ImportError, OSError, RuntimeError, sqlite3.DatabaseError, StoreNotFound) as exc:
                    logging.getLogger(__name__).warning(
                        "Resident owner could not serve game %s (%s)", game_id, type(exc).__name__,
                    )
                    raise GameActorUnavailable("The resident owner is unavailable") from exc

            pending = asyncio.create_task(guarded())
            try:
                return await asyncio.shield(pending)
            except asyncio.CancelledError:
                await asyncio.gather(pending, return_exceptions=True)
                raise

    async def close(self) -> None:
        self._closed = True
        for game_id, lock in self._locks.items():
            async with lock:
                if (owner := self._owners.pop(game_id, None)) is not None:
                    await asyncio.to_thread(owner.match.close)
