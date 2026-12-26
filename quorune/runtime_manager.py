from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Callable, Mapping

from .runtime_types import GamePersistence, GameTurnBoundary, PreparedLoopSource

if TYPE_CHECKING:
    from .game_performance import GameStackSampler
    from .game_response_time import GameResponseTime
    from .runtime import GameActor
    from .service import GameService
    from .turn_priority_model import PriorityWindowHolds


class GameManager:
    """Own the unique actor route for every active in-process game."""

    def __init__(self) -> None:
        self._actors: dict[str, GameActor] = {}
        self._lock = asyncio.Lock()

    async def add(
        self,
        service: GameService,
        *,
        persistence: GamePersistence | None = None,
        publish_command_change: Callable[[str], None] | None = None,
        publish_turn_boundary: Callable[[GameTurnBoundary], None] | None = None,
        priority_window_holds: Mapping[str, PriorityWindowHolds] | None = None,
        record_response_time: Callable[[str, GameResponseTime], None] | None = None,
        response_time_recovered: bool = False,
        response_time_clock: Callable[[], int] = time.perf_counter_ns,
        performance_sampler: GameStackSampler | None = None,
        record_performance: Callable[[str, int, int, dict], None] | None = None,
        prepared_loop_source: PreparedLoopSource | None = None,
        release_writer: Callable[[], None] | None = None,
    ) -> GameActor:
        from .runtime import GameActor

        game_id = service.session.state.game_id
        async with self._lock:
            if game_id in self._actors:
                raise ValueError(f"Game {game_id} already has an actor")
            actor = GameActor(
                service,
                persistence=persistence,
                publish_command_change=publish_command_change,
                publish_turn_boundary=publish_turn_boundary,
                priority_window_holds=priority_window_holds,
                record_response_time=record_response_time,
                response_time_recovered=response_time_recovered,
                response_time_clock=response_time_clock,
                performance_sampler=performance_sampler,
                record_performance=record_performance,
                prepared_loop_source=prepared_loop_source,
                release_writer=release_writer,
            )
            await actor.start()
            self._actors[game_id] = actor
        return actor

    def get(self, game_id: str) -> GameActor:
        try:
            return self._actors[game_id]
        except KeyError as exc:
            raise KeyError(f"Unknown active game {game_id}") from exc

    async def remove(self, game_id: str) -> None:
        async with self._lock:
            actor = self._actors.pop(game_id, None)
        if actor is not None:
            await actor.close()

    async def close(self) -> None:
        async with self._lock:
            actors = list(self._actors.values())
            self._actors.clear()
        await asyncio.gather(*(actor.close() for actor in actors))

    @property
    def game_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._actors))
