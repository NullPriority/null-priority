"""One gameplay owner, one artwork owner. Used only by the stable local launcher."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from pathlib import Path
from typing import Any

from starlette.background import BackgroundTask


class Generation:
    """An accepted render retains its provider, permission checks and original lease."""

    def __init__(self, storage: Path, acquire_artwork: Callable):
        self.storage = storage
        self.browser_roots: tuple[Path, ...] = ()
        self.acquire_artwork = acquire_artwork
        self.artwork = None
        self.gameplay = True
        self.admitted = asyncio.Event()
        self.tasks: set[asyncio.Task] = set()
        self.retained: list[Any] = []

    def try_artwork(self) -> None:
        if self.gameplay and self.artwork is None:
            self.artwork = self.acquire_artwork()

    async def submit(self, task: BackgroundTask) -> None:
        if not self.gameplay or self.artwork is None:
            raise RuntimeError("No artwork admission")
        pending = asyncio.create_task(task(), name="retained-artwork")
        self.tasks.add(pending)
        pending.add_done_callback(self._done)

    def _done(self, task: asyncio.Task) -> None:
        self.tasks.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            logging.getLogger(__name__).error("Artwork worker failed (%s)", type(error).__name__)

    def close_catalog(self, catalog) -> None:
        if self.tasks:
            self.retained.append(catalog)
        else:
            catalog.close()

    async def retire(self, release_gameplay: Callable) -> None:
        """Uvicorn, all requests and the gameplay lifespan have already drained."""
        self.gameplay = False
        try:
            try:
                release_gameplay()
            finally:
                if self.tasks:
                    await asyncio.gather(*self.tasks, return_exceptions=True)
        finally:
            for catalog in self.retained:
                catalog.close()
            if self.artwork is not None:
                self.artwork.close()
                self.artwork = None


# Each stable worker has a fresh interpreter. Other server entry points stay unchanged.
current: Generation | None = None


def managed(path: Path) -> Generation | None:
    if current is not None and path.resolve().parent != current.storage:
        raise RuntimeError("Worker store differs from verified storage")
    return current


def add_artwork_task(background, function, *args, **kwargs) -> None:
    if current is None:
        background.add_task(function, *args, **kwargs)
    else:
        # Register only after the response, as with ordinary Starlette background tasks.
        background.add_task(current.submit, BackgroundTask(function, *args, **kwargs))
