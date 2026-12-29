"""Warm encoded prints on the server. Never export another seat's manifest."""

from __future__ import annotations

import asyncio
from collections import deque
import logging
import sqlite3

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition

from .data import CardImageCache
from .deck_artwork_media import artwork_preview_webp, preview_cached
from .deck_artwork_publication import published_preview_revision
from .deck_image_preload import deck_images, submitted_lists
from .match_artwork import MatchArtworkStore, room_artwork_decks
from .room_rules import _deck_review_hash
from .store import ServerStore


class RoomArtworkWarmup:
    def __init__(self, store: ServerStore, artwork: MatchArtworkStore, *,
                 catalog: CardDatabase | None = None, images: CardImageCache | None = None):
        self.store = store
        self.artwork = artwork
        self.catalog = catalog
        self.images = images
        self._preparing: set[tuple[str, str]] = set()
        self._warmed: deque[tuple[str, str]] = deque(maxlen=64)
        self.active: set[str] = set()
        self.encoders = asyncio.Semaphore(2)

    def _assets(self, room: str) -> list[str]:
        decks = room_artwork_decks(self.store, room)
        selected = self.artwork.selected_revisions("", decks)
        sources = set(selected.values())
        for deck in decks.values():
            if public := published_preview_revision(self.store, deck):
                sources.add(public)
        # Include secondary faces and saved token prints. No game state or
        # draw order is consulted. Assets are addressed by PNG content hash.
        with self.artwork.connection() as db:
            return list(dict.fromkeys(
                row[0] for revision in sorted(sources)
                for row in db.execute("SELECT asset FROM art_revision_faces WHERE revision=? ORDER BY face, oracle",
                                      (revision,))
            ))

    def _encode(self, digest: str) -> None:
        if preview_cached(digest, 976):
            return
        with self.artwork.connection() as db:
            row = db.execute("SELECT png FROM art_assets WHERE hash=?", (digest,)).fetchone()
        if row:
            artwork_preview_webp(row[0], digest, width=976)

    async def warm(self, room: str) -> None:
        await asyncio.gather(self._warm_originals(room), self._warm_revisions(room))

    async def warm_prints(self, room: str, deck: DeckDefinition) -> None:
        if self.images is None or self.catalog is None:
            return
        # A shipped list can already be loading during review. Seat writes
        # and Start must not queue another copy, even for a mirror match.
        key = room, _deck_review_hash(deck)
        if key in self._preparing or key in self._warmed:
            return
        self._preparing.add(key)
        try:
            lookup = asyncio.create_task(asyncio.to_thread(deck_images, self.catalog, deck))
            try:
                cards = await asyncio.shield(lookup)
            except asyncio.CancelledError:
                # Finish using the catalog before the runtime closes it.
                await asyncio.gather(lookup, return_exceptions=True)
                raise
            await self.images.prefetch(cards, width=976)
            self._warmed.append(key)
        except (sqlite3.DatabaseError, OSError, ValueError, KeyError):
            logging.getLogger(__name__).warning("Skipping unavailable original prints")
        finally:
            self._preparing.discard(key)

    async def _warm_originals(self, room: str) -> None:
        if self.images is None or self.catalog is None:
            return
        try:
            submitted = await asyncio.to_thread(submitted_lists, self.store, room, viewer=None)
            await asyncio.gather(*(self.warm_prints(room, deck) for _, deck in submitted.values()))
        except (sqlite3.DatabaseError, OSError, ValueError, KeyError):
            logging.getLogger(__name__).warning("Skipping unavailable original prints")

    async def _warm_revisions(self, room: str) -> None:
        try:
            assets = await asyncio.to_thread(self._assets, room)
        except (sqlite3.DatabaseError, OSError, ValueError, KeyError):
            logging.getLogger(__name__).warning("Skipping unavailable room artwork")
            return
        for asset in assets:
            if asset in self.active or preview_cached(asset, 976):
                continue
            self.active.add(asset)
            try:
                async with self.encoders:
                    await asyncio.to_thread(self._encode, asset)
            except (sqlite3.DatabaseError, OSError, ValueError):
                logging.getLogger(__name__).warning("Skipping an unavailable card preview")
            finally:
                self.active.discard(asset)
