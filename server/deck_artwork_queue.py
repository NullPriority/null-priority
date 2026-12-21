from __future__ import annotations

import asyncio
import logging
from time import monotonic
from inspect import iscoroutinefunction
from collections.abc import Awaitable, Callable
from contextlib import suppress
from functools import partial
from typing import TypeVar

from anyio import CapacityLimiter, to_thread
from starlette.concurrency import run_in_threadpool

from .artwork_admission import AdaptiveAdmission
from .deck_artwork import ArtworkDeck, ArtworkStore, ArtworkStorageBusy

_T = TypeVar("_T")
_HEARTBEAT_SECONDS = 30


class ArtworkRenderQueue:
    """Admit artwork in arrival order without blocking the async request loop."""

    def __init__(self, store: ArtworkStore, workers: int = 2):
        self.store = store
        self.admission = AdaptiveAdmission(workers, store.path.parent)
        self.workers = self.admission.ceiling
        self.writer = asyncio.Lock()
        self.slots = asyncio.Semaphore(workers)
        # Long provider calls must leave the general web worker pool available.
        self._provider_threads = CapacityLimiter(self.workers)
        self._proof_threads = CapacityLimiter(min(self.workers, 4))

    async def run_provider(self, render: Callable[..., _T], /, *args, **kwargs) -> _T:
        async with self.admission:
            return await to_thread.run_sync(partial(render, *args, **kwargs), limiter=self._provider_threads)

    async def run_proof(self, action, /, *args):
        # Wait on disk-backed checkpoints without retaining image buffers or
        # consuming a web thread or an image-provider slot.
        self.admission.proofs_pending += 1
        try:
            return await to_thread.run_sync(action, *args, limiter=self._proof_threads)
        finally:
            self.admission.proofs_pending -= 1

    async def write(self, action, *args):
        # Serialize short transactions, never provider calls or image processing.
        async with self.writer:
            start = monotonic()
            try:
                return await retry_storage(partial(action, *args), self.admission.congestion)
            finally:
                if monotonic() - start > 1:
                    self.admission.congestion()

    async def run(self, deck: ArtworkDeck, candidate: str, attempt: int,
                  render: Callable[[], Awaitable[_T]]) -> _T | None:
        async def claim(start: bool) -> bool:
            return await run_in_threadpool(self.store.claim_render, deck, candidate, attempt, start=start)

        return await self.admit(render, claim=claim)

    async def admit(self, render: Callable[[], Awaitable[_T]], *,
                    claim: Callable[[bool], Awaitable[bool]]) -> _T | None:
        # Keep the same FIFO waiter while renewing the queued lease.
        waiting = asyncio.create_task(self.slots.acquire())
        try:
            while not (await asyncio.wait({waiting}, timeout=_HEARTBEAT_SECONDS))[0]:
                if not await claim(False):
                    return None
            if await claim(True):
                return await render()
            return None
        finally:
            if not waiting.done():
                waiting.cancel()
            elif not waiting.cancelled() and waiting.result():
                self.slots.release()


async def retry_storage(action, on_busy=None):
    # Transactions roll back on contention. Retry storage only, never the render.
    for delay in (.1, .25, .5, 1, 2):
        try:
            return await run_in_threadpool(action)
        except ArtworkStorageBusy:
            if on_busy:
                on_busy()
            await asyncio.sleep(delay)
    return await run_in_threadpool(action)


async def run_recipe_workers(workers, render_items, renew, release):
    async def heartbeat():
        while True:
            await asyncio.sleep(_HEARTBEAT_SECONDS)
            try:
                if not await retry_storage(renew):
                    return
            except ArtworkStorageBusy:
                logging.getLogger(__name__).warning("Artwork heartbeat delayed by database contention")
                # A later heartbeat may renew only a still-current, unexpired lease.

    renewal = asyncio.create_task(heartbeat())
    try:
        while True:
            async with asyncio.TaskGroup() as tasks:
                for _ in range(workers):
                    tasks.create_task(render_items())
            released = await release() if iscoroutinefunction(release) else await retry_storage(release)
            if released is not False:
                return
    finally:
        renewal.cancel()
        with suppress(asyncio.CancelledError):
            await renewal
