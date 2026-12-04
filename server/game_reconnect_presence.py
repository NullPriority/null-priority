"""Ephemeral reconnect status for authenticated human game streams."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .store import ServerStore, StoreForbidden, StoreNotFound


RECONNECT_GRACE_SECONDS = 15


@dataclass(frozen=True, slots=True)
class HumanGameSeat:
    game_id: str
    guest_id: str
    seat: str


@dataclass(frozen=True, slots=True, eq=False)
class HumanGameStream:
    occupant: HumanGameSeat
    tab_id: str | None


def current_human_game_seats(store: ServerStore, game_id: str) -> set[HumanGameSeat]:
    with store._connection() as connection:
        rows = connection.execute("""
            SELECT seat.guest_id, seat.seat
            FROM games game JOIN rooms room ON room.room_id = game.room_id
            JOIN room_seats seat ON seat.room_id = room.room_id
            JOIN room_members member ON member.room_id = room.room_id AND member.guest_id = seat.guest_id
              AND member.spectator = 0
            JOIN guest_sessions guest ON guest.guest_id = seat.guest_id
              AND guest.revoked_at IS NULL AND guest.is_system_account = 0
            WHERE game.game_id = ? AND game.status IN ('active', 'paused') AND room.status != 'closed'
              AND NOT EXISTS (SELECT 1 FROM room_codex_seats bot WHERE bot.room_id = seat.room_id AND bot.seat = seat.seat)
              AND NOT EXISTS (
                  SELECT 1 FROM room_guest_admission admission
                  WHERE admission.room_id = seat.room_id AND admission.guest_id = seat.guest_id AND admission.decision = 'ban'
              )
        """, (game_id,))
        return {HumanGameSeat(game_id, row["guest_id"], row["seat"]) for row in rows}


class _Timer(Protocol):
    def cancel(self) -> None: ...


def _schedule(delay: float, callback: Callable[[], None]) -> _Timer:
    return asyncio.get_running_loop().call_later(delay, callback)


@dataclass(frozen=True, slots=True)
class _ReconnectMark:
    tab_id: str | None
    timer: _Timer
    generation: object


class GameReconnectPresence:
    """Count authorized streams and publish short-lived last-disconnect markers."""

    def __init__(
        self, notify: Callable[[str], None], *, schedule: Callable[[float, Callable[[], None]], _Timer] = _schedule,
    ) -> None:
        self._notify = notify
        self._schedule = schedule
        self._live: dict[HumanGameSeat, set[HumanGameStream]] = {}
        self._marks: dict[HumanGameSeat, _ReconnectMark] = {}
        self._closed = False

    def attach(self, occupant: HumanGameSeat, tab_id: str | None) -> HumanGameStream:
        stream = HumanGameStream(occupant, tab_id)
        if not self._closed:
            self._live.setdefault(occupant, set()).add(stream)
            self._clear_mark(occupant)
        return stream

    def detach(self, stream: HumanGameStream, *, unexpected: bool) -> None:
        occupant = stream.occupant
        streams = self._live.get(occupant)
        if streams is None or stream not in streams:
            return
        streams.remove(stream)
        if streams:
            return
        del self._live[occupant]
        if unexpected:
            generation = object()
            timer = self._schedule(RECONNECT_GRACE_SECONDS, lambda: self._expire(occupant, generation))
            self._marks[occupant] = _ReconnectMark(stream.tab_id, timer, generation)
            self._notify(occupant.game_id)

    def leave(self, game_id: str, guest_id: str, tab_id: str | None) -> None:
        for occupant, streams in tuple(self._live.items()):
            if occupant.game_id == game_id and occupant.guest_id == guest_id:
                streams.difference_update({stream for stream in streams if stream.tab_id == tab_id})
                if not streams:
                    del self._live[occupant]
        for occupant, mark in tuple(self._marks.items()):
            if occupant.game_id == game_id and occupant.guest_id == guest_id and mark.tab_id == tab_id:
                self._clear_mark(occupant)

    def reconnecting_occupants(self, game_id: str) -> set[HumanGameSeat]:
        return {occupant for occupant in self._marks if occupant.game_id == game_id}

    def seats_for_game(self, store: ServerStore, game_id: str) -> list[str]:
        marked = self.reconnecting_occupants(game_id)
        if not marked:
            return []
        return sorted(occupant.seat for occupant in marked & current_human_game_seats(store, game_id))

    def _expire(self, occupant: HumanGameSeat, generation: object) -> None:
        mark = self._marks.get(occupant)
        if mark is not None and mark.generation is generation:
            self._clear_mark(occupant)

    def _clear_mark(self, occupant: HumanGameSeat) -> None:
        mark = self._marks.pop(occupant, None)
        if mark is not None:
            mark.timer.cancel()
            self._notify(occupant.game_id)

    def close(self) -> None:
        self._closed = True
        for mark in self._marks.values():
            mark.timer.cancel()
        self._marks.clear()
        self._live.clear()


class BrowserGameReconnect:
    """Bind one socket to its real seat while it receives pilot projections."""

    def __init__(
        self, presence: GameReconnectPresence, store: ServerStore,
        game_id: str, guest_id: str, seat: str | None, tab_id: str | None,
    ) -> None:
        self._presence = presence
        self._tab_id = tab_id
        self._occupant: HumanGameSeat | None = None
        if seat is not None:
            occupant = HumanGameSeat(game_id, guest_id, seat)
            if occupant in current_human_game_seats(store, game_id):
                self._occupant = occupant
        self._stream: HumanGameStream | None = None
        self._lost = False

    def observe(self, principal: str) -> None:
        if self._occupant is None:
            return
        if principal == f"pilot:{self._occupant.seat}":
            if self._stream is None:
                self._stream = self._presence.attach(self._occupant, self._tab_id)
        elif self._stream is not None:
            self._presence.detach(self._stream, unexpected=False)
            self._stream = None

    def transport_lost(self) -> None:
        self._lost = True

    def finish(self, require_current_membership: Callable[[], None]) -> None:
        if self._stream is None:
            return
        unexpected = False
        try:
            if self._lost:
                require_current_membership()
                unexpected = True
        except (StoreForbidden, StoreNotFound):
            pass
        finally:
            self._presence.detach(self._stream, unexpected=unexpected)
            self._stream = None
