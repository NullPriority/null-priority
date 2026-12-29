"""Opaque, full-resolution previews of submitted decks. No game RNG or library order."""

from __future__ import annotations

import asyncio
from base64 import b64encode
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .deck_image_preload import OriginalImage
from .room_admission import deck_hash

# A bucket hides exact aggregate sizes. It is a rounding unit, never a deck limit.
BUCKET = 8 * 1024 * 1024
# Keep an encrypted image contiguous so it can be used as soon as it arrives.
CELL = 16 * 1024
TTL = 60 * 60


@dataclass(frozen=True, slots=True)
class Opening:
    offset: int
    length: int
    key: bytes = field(repr=False)

    def payload(self, handle: str) -> list:
        return [handle, self.offset, self.length, b64encode(self.key).decode("ascii")]


@dataclass(slots=True)
class Pack:
    handle: str
    folder: TemporaryDirectory = field(repr=False)
    records: dict[tuple, Opening] = field(repr=False)
    size: int

    @property
    def path(self):
        return Path(self.folder.name) / "previews.bin"

    def blocks(self):
        # The generator holds the temporary folder alive during an active response.
        with self.path.open("rb") as stream:
            while part := stream.read(256 * 1024):
                yield part


def print_identity(image):
    if image.token_art:
        return ("token", image.token_name, image.token_art)
    p = image.printing
    edition = (p.set_code, p.collector_number, p.language) if p and p.set_code and p.collector_number else None
    return (image.oracle, image.face, edition or (p.scryfall_id if p else None))


def seal(handle: str, sources: dict[OriginalImage, Path]) -> Pack:
    """One fresh key per print. No public offsets, count, names, or deterministic IDs."""
    rows = list(sources.items())
    random = secrets.SystemRandom()
    random.shuffle(rows)
    pack = Pack(handle, TemporaryDirectory(prefix="np-previews-"), {}, 0)
    with pack.path.open("wb") as out:
        for image, path in rows:
            try:
                webp = path.read_bytes()
            except OSError:
                continue
            if webp[:4] != b"RIFF" or webp[8:12] != b"WEBP":
                continue
            # The true image length, nonce-independent content and padding are
            # authenticated together. No metadata is appended to the download.
            key = AESGCM.generate_key(bit_length=256)
            nonce = secrets.token_bytes(12)
            offset = out.tell()
            content = len(webp).to_bytes(4, "big") + webp
            content += bytes(-(len(content) + 12 + 16) % CELL)
            aad = f"np1:{handle}:{offset}".encode("ascii")
            encrypted = AESGCM(key).encrypt(nonce, content, aad)
            out.write(nonce)
            out.write(encrypted)
            pack.records[print_identity(image)] = Opening(offset, len(nonce) + len(encrypted), key)
        # Put ordinary-sized Commander decks in the same bucket. Larger lists
        # grow by whole buckets without dropping a card or changing resolution.
        used = out.tell()
        minimum = BUCKET if used <= BUCKET else 3 * BUCKET
        extra = max(minimum, used + (-used % BUCKET)) - used
        out.write(secrets.token_bytes(extra))
        pack.size = out.tell()
    return pack


@dataclass(slots=True)
class Ticket:
    room: str
    seat: str
    version: tuple[str, str]
    handle: str = field(default_factory=lambda: secrets.token_hex(16))
    created: float = field(default_factory=monotonic)
    pack: Pack | None = field(default=None, repr=False)
    task: asyncio.Task | None = field(default=None, repr=False)
    viewers: set[tuple[str, str]] = field(default_factory=set, repr=False)


class SealedPrints:
    """One in-progress build per ready seat. Work and keys are process-local."""

    def __init__(self, warm):
        self.warm = warm
        self._entries: OrderedDict[tuple[str, str], Ticket] = OrderedDict()
        self._games: OrderedDict[str, tuple[str, dict]] = OrderedDict()
        self._lock = Lock()
        self._workers = asyncio.Semaphore(2)
        self._jobs: set[asyncio.Task] = set()

    def freeze(self, room: str, game: str, spec) -> None:
        """Match the committed roster, even when the last lobby refresh was missed."""
        versions = {seat: (identifier, deck_hash(spec.decks[seat]))
                    for seat, _, identifier, ready in spec.roster if ready and seat in spec.decks}
        with self._lock:
            self._games[room] = (game, versions)
            while len(self._games) > 128:
                self._games.popitem(last=False)
            for key, item in list(self._entries.items()):
                if item.room == room and item.version != versions.get(item.seat):
                    del self._entries[key]

    def offer(self, room: str, submitted: dict, excluded: set[str]) -> list[str]:
        # Also invalidate a removed or replaced submission. Keys never migrate
        # to a different owner, generation, or another game at a new table.
        versions = {seat: (identifier, deck_hash(deck)) for seat, (identifier, deck) in submitted.items()}
        with self._lock:
            for key, item in list(self._entries.items()):
                if (item.room == room and versions.get(item.seat) != item.version) or monotonic() - item.created > TTL:
                    del self._entries[key]
            result = []
            for seat, version in versions.items():
                if seat in excluded:
                    continue
                key = (room, seat)
                if key not in self._entries:
                    self._entries[key] = Ticket(room, seat, version)
                self._entries.move_to_end(key)
                result.append(self._entries[key].handle)
            while len(self._entries) > 64:
                self._entries.popitem(last=False)
        return sorted(result)

    def find(self, room: str, handle: str):
        with self._lock:
            return next((item for item in self._entries.values() if item.room == room
                         and item.handle == handle and monotonic() - item.created <= TTL), None)

    async def build(self, ticket: Ticket, deck) -> Pack:
        if ticket.pack is not None:
            return ticket.pack
        if ticket.task is None:
            if len(self._jobs) >= 64:
                raise OSError("Preview workers are busy")
            task = asyncio.create_task(self._build(ticket, deck), name="room-sealed-previews")
            ticket.task = task
            self._jobs.add(task)

            def done(completed):
                self._jobs.discard(completed)
                ticket.task = None
                if not completed.cancelled() and not completed.exception():
                    ticket.pack = completed.result()

            task.add_done_callback(done)
        return await asyncio.shield(ticket.task)

    async def _build(self, ticket, deck):
        async with self._workers:
            if self.find(ticket.room, ticket.handle) is not ticket:
                raise OSError("Preview is obsolete")
            sources = await self.warm(ticket.room, deck, wait=True)
            if self.find(ticket.room, ticket.handle) is not ticket:
                raise OSError("Preview is obsolete")
            return await asyncio.to_thread(seal, ticket.handle, sources)

    def current(self, room: str, game: str, viewer: tuple[str, str]):
        with self._lock:
            frozen = self._games.get(room)
            if not frozen or frozen[0] != game:
                return {}
            return {seat: t.pack for (key, seat), t in self._entries.items()
                    if key == room and viewer in t.viewers and frozen[1].get(seat) == t.version
                    and monotonic() - t.created <= TTL}

    async def close(self):
        for task in self._jobs:
            task.cancel()
        await asyncio.gather(*self._jobs, return_exceptions=True)
        with self._lock:
            self._entries.clear()
            self._games.clear()
