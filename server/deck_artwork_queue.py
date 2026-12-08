from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from functools import partial
from typing import TypeVar

from anyio import CapacityLimiter, to_thread
from starlette.concurrency import run_in_threadpool

from .deck_artwork import ArtworkDeck, ArtworkStore

_T = TypeVar("_T")
_HEARTBEAT_SECONDS = 30


class ArtworkRenderQueue:
    """Admit artwork in arrival order without blocking the async request loop."""

    def __init__(self, store: ArtworkStore, workers: int = 2):
        self.store = store
        self.workers = workers
        self.slots = asyncio.Semaphore(workers)
        # Long provider calls must leave the general web worker pool available.
        self._provider_threads = CapacityLimiter(workers)

    async def run_provider(self, render: Callable[..., _T], /, *args, **kwargs) -> _T:
        return await to_thread.run_sync(partial(render, *args, **kwargs), limiter=self._provider_threads)

    async def run(self, deck: ArtworkDeck, candidate: str, attempt: int,
                  render: Callable[[], Awaitable[_T]]) -> _T | None:
        # Keep the same FIFO waiter while renewing the queued lease.
        waiting = asyncio.create_task(self.slots.acquire())
        try:
            while not (await asyncio.wait({waiting}, timeout=_HEARTBEAT_SECONDS))[0]:
                if not await run_in_threadpool(self.store.claim_render, deck, candidate, attempt, start=False):
                    return None
            if await run_in_threadpool(self.store.claim_render, deck, candidate, attempt, start=True):
                return await render()
            return None
        finally:
            if not waiting.done():
                waiting.cancel()
            elif not waiting.cancelled() and waiting.result():
                self.slots.release()
