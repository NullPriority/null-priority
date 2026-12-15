"""Warm encoded prints on the server. Never export another seat's manifest."""

from __future__ import annotations

import asyncio
import logging
import sqlite3

from .deck_artwork_media import artwork_preview_webp, preview_cached
from .deck_artwork_publication import published_preview_revision
from .match_artwork import MatchArtworkStore, room_artwork_decks
from .store import ServerStore


class RoomArtworkWarmup:
    def __init__(self, store: ServerStore, artwork: MatchArtworkStore):
        self.store = store
        self.artwork = artwork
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
