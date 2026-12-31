from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import json
import re
from tempfile import TemporaryDirectory
import time
import urllib.error
import urllib.parse

from .request_auth import ORACLE_UUID_RE
from typing import Any, Literal, TYPE_CHECKING

if TYPE_CHECKING:
    from .deck_image_preload import OriginalImage

from quorune.bulk import (
    SCRYFALL_BULK_DATA_URL,
    SCRYFALL_USER_AGENT,
    ScryfallBulkDataError,
    fetch_bulk_manifest,
    refresh_scryfall_database,
)
from quorune.carddb import CardDatabase, CardRecord
from quorune.card_printing import CardPrinting
from quorune.https_fetch import HttpsFetchBudget, open_public_https_get
from .scryfall_data import ManagedScryfallData as _ManagedScryfallData, _iso, _utc_now


SCRYFALL_IMAGE_HOSTS = frozenset({"cards.scryfall.io"})
_RASTER_MIME_BY_SUFFIX = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
_SCRYFALL_RASTER_MIME_TYPES = frozenset(_RASTER_MIME_BY_SUFFIX.values())
_SCRYFALL_API_HOSTS = frozenset({"api.scryfall.com"})
IMAGE_SIZES = frozenset({"small", "normal", "large", "png", "art_crop"})
SHARED_ART_LAYOUTS = frozenset({"adventure", "flip", "prepare", "split"})
_ARTWORK_LOG = logging.getLogger(__name__)
_ARTWORK_DOWNLOAD_TIMEOUT = 45
_ARTWORK_RETRY_DELAY = 0.2
_PRINTING_METADATA_TIMEOUT = 10
_PRINTING_OPTIONS_TIMEOUT = 12


def _cached_raster_mime(path: Path) -> str | None:
    try:
        with path.open("rb") as stream:
            header = stream.read(12)
    except OSError:
        return None
    if len(header) != 12:
        return None
    if header.startswith(b"\xff\xd8\xff"):
        return _RASTER_MIME_BY_SUFFIX[".jpg"]
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return _RASTER_MIME_BY_SUFFIX[".png"]
    if header.startswith(b"RIFF") and header[8:] == b"WEBP":
        return _RASTER_MIME_BY_SUFFIX[".webp"]
    return None


def _transient_artwork_error(error: OSError) -> bool:
    if isinstance(error, urllib.error.HTTPError):
        return error.code in {408, 500, 502, 503, 504}
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    return isinstance(error, (ConnectionError, TimeoutError))


def _complete_preview(path: Path) -> bool:
    """Generated WebP previews must contain the complete declared RIFF payload."""
    try:
        with path.open("rb") as stream:
            header = stream.read(16)
            return (
                header[:4] == b"RIFF" and header[8:12] == b"WEBP"
                and header[12:] in (b"VP8 ", b"VP8L", b"VP8X")
                and int.from_bytes(header[4:8], "little") + 8 == stream.seek(0, 2)
            )
    except OSError:
        return False


class ManagedScryfallData(_ManagedScryfallData):
    """Facade subclass that resolves Scryfall bulk hooks via server.data globals."""

    def _fetch_bulk_manifest(self, *, url: str, timeout: int):
        return fetch_bulk_manifest(url=url, timeout=timeout)

    def _refresh_scryfall_database(
        self,
        destination: Path,
        *,
        download_dir: Path,
        manifest_url: str,
        timeout: int,
    ):
        return refresh_scryfall_database(
            destination,
            download_dir=download_dir,
            manifest_url=manifest_url,
            timeout=timeout,
        )


class CardImageCache:
    """Download Scryfall CDN images once and serve the local cached copy."""

    def __init__(self, root: Path, databases: Callable[[], Iterable[CardDatabase]]) -> None:
        self.root = root
        self._databases = databases
        self._downloads: dict[str, asyncio.Task[tuple[Path, str]]] = {}
        self._previews: dict[tuple[Path, int], asyncio.Task[Path]] = {}
        # Bound speculative work across seats and rooms. Visible requests can
        # always enter get_preview directly and join an in-flight conversion.
        self._prefetch_slots = asyncio.Semaphore(4)
        self._printing_lock = asyncio.Lock()
        self._printing_option_requests: dict[tuple[str, int, bool, str], asyncio.Task[dict[str, Any]]] = {}
        self._printing_slots = asyncio.Semaphore(4)
        self._next_printing_lookup = 0.0
        self._printing_options: dict[tuple[str, int, bool, str], tuple[float, dict[str, Any]]] = {}
        self._printing_metadata: dict[str, tuple[float, dict[str, Any]]] = {}
        self._metadata_requests: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self._downloaded = sum(1 for path in root.rglob("*") if path.is_file()) if root.exists() else 0

    @property
    def downloaded(self) -> int:
        return self._downloaded

    @staticmethod
    def _printing_path(printing: CardPrinting) -> str:
        if printing.scryfall_id:
            return printing.scryfall_id
        if printing.set_code and printing.collector_number:
            language = printing.language or "en"
            if (not re.fullmatch(r"[a-zA-Z0-9]+", printing.set_code)
                    or not re.fullmatch(r"[a-zA-Z0-9]+", language)
                    or not re.fullmatch(r"[\w][\w.+*★-]*", printing.collector_number)):
                raise KeyError("The imported set or language is unavailable")
            return "/".join(urllib.parse.quote(value, safe="") for value in (
                printing.set_code, printing.collector_number, language,
            ))
        raise KeyError("The imported printing has no Scryfall identity")

    @staticmethod
    def _read_printing(path: str, *, budget: HttpsFetchBudget) -> dict[str, Any]:
        with open_public_https_get(
            f"https://api.scryfall.com/cards/{path}",
            headers={"Accept": "application/json", "User-Agent": SCRYFALL_USER_AGENT},
            allowed_hosts=_SCRYFALL_API_HOSTS, timeout=_PRINTING_METADATA_TIMEOUT,
            provider="The Scryfall API", budget=budget,
        ) as response:
            card = json.loads(budget.read(response, 1024 * 1024))
        budget.remaining()
        if not isinstance(card, dict):
            raise KeyError("The imported printing image is unavailable")
        return {key: card.get(key) for key in ("oracle_id", "image_uris", "card_faces")}

    @staticmethod
    def _printing_image(card: dict[str, Any], oracle_prefix: str, face: int, size: str) -> str:
        oracle_id = card.get("oracle_id")
        if not isinstance(oracle_id, str) or not oracle_id.casefold().startswith(oracle_prefix.casefold()):
            raise KeyError("The imported printing does not match this Oracle card")
        faces = card.get("card_faces") or []
        if not 0 <= face < max(1, len(faces)):
            raise KeyError("No image is available for this printing and face")
        face_images = faces[face].get("image_uris") if faces else None
        source = (face_images or card.get("image_uris") or {}).get(size)
        if not isinstance(source, str):
            raise KeyError("No image is available for this printing and face")
        parsed = urllib.parse.urlparse(source)
        if parsed.scheme.casefold() != "https" or (parsed.hostname or "").casefold() not in SCRYFALL_IMAGE_HOSTS:
            raise ValueError("Image URL is not on the approved Scryfall CDN")
        return source

    async def _query_printing(self, budget: HttpsFetchBudget, lookup, *args) -> dict[str, Any]:
        async with self._printing_slots:
            async with self._printing_lock:
                delay = max(0, self._next_printing_lookup - time.monotonic())
                await asyncio.sleep(min(delay, budget.remaining()))
                budget.remaining()
                self._next_printing_lookup = time.monotonic() + 0.12
            result = await asyncio.to_thread(lookup, *args, budget=budget)
        budget.remaining()
        return result

    async def _lookup_printing_metadata(self, path: str) -> dict[str, Any]:
        budget = HttpsFetchBudget(_PRINTING_METADATA_TIMEOUT * 2 + _ARTWORK_RETRY_DELAY)
        try:
            try:
                card = await self._query_printing(budget, self._read_printing, path)
            except OSError as exc:
                if not _transient_artwork_error(exc):
                    raise
                remaining = budget.remaining()
                _ARTWORK_LOG.info("Retrying printing metadata for %s after %s", path, type(exc).__name__)
                await asyncio.sleep(min(remaining, _ARTWORK_RETRY_DELAY))
                card = await self._query_printing(budget, self._read_printing, path)
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            raise KeyError("The imported printing image is unavailable") from exc
        if len(self._printing_metadata) >= 128:
            self._printing_metadata.pop(next(iter(self._printing_metadata)))
        self._printing_metadata[path] = (time.monotonic() + 3600, card)
        return card

    async def _metadata_for_printing(self, path: str) -> dict[str, Any]:
        cached = self._printing_metadata.get(path)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        pending = self._metadata_requests.get(path)
        if pending is None:
            def forget(task: asyncio.Task[dict[str, Any]]) -> None:
                if self._metadata_requests.get(path) is task:
                    del self._metadata_requests[path]
                if not task.cancelled():
                    task.exception()

            pending = asyncio.create_task(self._lookup_printing_metadata(path))
            self._metadata_requests[path] = pending
            pending.add_done_callback(forget)
        return await asyncio.shield(pending)

    @staticmethod
    def _legacy_list_coordinates(path: str) -> tuple[str, str, str] | None:
        """Translate a supported provider path to List search coordinates."""
        parts = urllib.parse.unquote(path).lower().split("/")
        if len(parts) != 3:
            return None
        edition, collector, language = parts
        # MB1 used an independent sequence. Only a qualified original-set
        # number can be matched to The List for that source.
        if edition == "mb1" and "-" not in collector:
            return None
        if edition not in {"plist", "plst", "mb1"}:
            return None
        return "plst", collector, language

    @classmethod
    def is_legacy_printing(cls, printing: CardPrinting | None) -> bool:
        if not printing:
            return False
        try:
            return cls._legacy_list_coordinates(cls._printing_path(printing)) is not None
        except KeyError:
            # Invalid coordinates remain subject to the normal strict lookup.
            return False

    async def _image_metadata(self, path: str, oracle_prefix: str) -> dict[str, Any]:
        """Resolve historical List coordinates without mutating the saved deck."""
        try:
            return await self._metadata_for_printing(path)
        except KeyError as error:
            # Only repair missing coordinates, never a transient outage or a
            # mismatched UUID. Scryfall now groups Mystery Booster under PLST.
            cause = error.__cause__
            coordinates = self._legacy_list_coordinates(path)
            if not isinstance(cause, urllib.error.HTTPError) or cause.code != 404 or not coordinates:
                raise
            edition, collector, language = coordinates
            ids = {row["oracle_id"] for db in self._databases()
                   for row in db.image_uris(oracle_prefix)}
            if len(ids) != 1:
                raise
            oracle = ids.pop()
            page = await self.printing_options(
                oracle, 1, include_other_languages=language != "en", set_code=edition,
            )
            if page["has_more"]:
                raise
            matches = set()
            for row in page["printings"]:
                candidate = row["printing"]
                number = candidate.get("collector_number", "").lower()
                if (candidate.get("set_code") == edition and candidate.get("language") == language
                        and (number == collector or ("-" not in collector and number.partition("-")[2] == collector))):
                    matches.add(candidate["scryfall_id"])
            if len(matches) != 1:
                raise
            metadata = await self._metadata_for_printing(matches.pop())
            if metadata.get("oracle_id") != oracle:
                raise
            return metadata

    async def printing_oracle_id(self, printing_id: str) -> str:
        return await self.oracle_for_printing(CardPrinting(scryfall_id=printing_id))

    async def oracle_for_printing(self, printing: CardPrinting) -> str:
        path = self._printing_path(printing)
        card = await self._metadata_for_printing(path)
        oracle = card.get("oracle_id")
        if not isinstance(oracle, str) or not ORACLE_UUID_RE.fullmatch(oracle):
            raise KeyError("The printing has no Oracle identity")
        return oracle

    def _source(
        self, oracle_prefix: str, face: int, size: str, *,
        token_name: str | None = None, token_art: str | None = None,
    ) -> tuple[str, int, str]:
        if size not in IMAGE_SIZES:
            raise ValueError("Unsupported image size")
        databases = tuple(self._databases())
        if not databases:
            raise KeyError("Card database is not ready")
        row = None
        for database in databases:
            rows = () if oracle_prefix == "token" else database.image_uris(oracle_prefix)
            row = next((candidate for candidate in rows if candidate["face_index"] == face and candidate.get(size)), None)
            if row is None and face > 0 and len(rows) == 1 and rows[0]["face_index"] == 0 and rows[0].get(size):
                card = database.by_oracle_id(rows[0]["oracle_id"])
                if card.layout in SHARED_ART_LAYOUTS and face < len(card.faces):
                    row = rows[0]
            if row is not None:
                break
        if row is None and token_name:
            keys = (token_art, None) if token_art is not None else (None,)
            for key in keys:
                row = next((match for db in databases
                            if (match := db.default_token_image(token_name, size, art_key=key)) is not None), None)
                if row is not None:
                    break
        if row is None:
            raise KeyError("No image is available for this card face")
        source = str(row[size])
        parsed = urllib.parse.urlparse(source)
        if parsed.scheme.casefold() != "https" or (parsed.hostname or "").casefold() not in SCRYFALL_IMAGE_HOSTS:
            raise ValueError("Image URL is not on the approved Scryfall CDN")
        return str(row["oracle_id"]), int(row["face_index"]), source

    @staticmethod
    def _printing_page(
        oracle_id: str, page: int, include_other_languages: bool = False, set_code: str = "", *,
        budget: HttpsFetchBudget,
    ) -> dict[str, Any]:
        if not ORACLE_UUID_RE.fullmatch(oracle_id):
            raise ValueError("Invalid Oracle identity")
        language_filter = "" if include_other_languages else " lang:en"
        if set_code and not re.fullmatch(r"[a-z0-9]{2,10}", set_code):
            raise ValueError("Invalid set code")
        set_filter = f" set:{set_code}" if set_code else ""
        query = urllib.parse.urlencode({
            "q": f"oracleid:{oracle_id}{language_filter}{set_filter}", "unique": "prints", "order": "released",
            "include_multilingual": str(include_other_languages).lower(), "include_extras": "true", "page": page,
        })
        try:
            with open_public_https_get(
                f"https://api.scryfall.com/cards/search?{query}",
                headers={"Accept": "application/json", "User-Agent": SCRYFALL_USER_AGENT},
                allowed_hosts=_SCRYFALL_API_HOSTS, timeout=_PRINTING_OPTIONS_TIMEOUT,
                provider="The Scryfall API", budget=budget,
            ) as response:
                payload = json.loads(budget.read(response, 8 * 1024 * 1024))
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and set_code:
                return {"printings": [], "has_more": False}
            raise
        rows = []
        for raw in payload.get("data", ()):
            if raw.get("oracle_id") != oracle_id or (not include_other_languages and raw.get("lang") != "en"):
                continue
            printing = CardPrinting.from_dict({
                "scryfall_id": raw.get("id"), "set_code": raw.get("set"),
                "collector_number": raw.get("collector_number"), "language": raw.get("lang"),
            })
            if printing is None or printing.scryfall_id is None:
                continue
            rows.append({
                "printing": printing.to_dict(),
                "set_name": str(raw.get("set_name") or printing.set_code or ""),
                "finishes": [finish for finish in raw.get("finishes", ()) if finish in {"nonfoil", "foil", "etched"}],
            })
        budget.remaining()
        return {"printings": rows, "has_more": payload.get("has_more") is True}

    async def _load_printing_options(self, key: tuple[str, int, bool, str]) -> dict[str, Any]:
        budget = HttpsFetchBudget(_PRINTING_OPTIONS_TIMEOUT)
        result = await self._query_printing(budget, self._printing_page, *(key if key[-1] else key[:-1]))
        if len(self._printing_options) >= 32 and key not in self._printing_options:
            self._printing_options.pop(next(iter(self._printing_options)))
        self._printing_options[key] = (time.monotonic() + 3600, result)
        return result

    async def printing_options(
        self, oracle_id: str, page: int, *, include_other_languages: bool = False, set_code: str = "",
    ) -> dict[str, Any]:
        key = oracle_id, page, include_other_languages, set_code
        cached = self._printing_options.get(key)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]

        pending = self._printing_option_requests.get(key)
        if pending is None:
            def forget(task: asyncio.Task[dict[str, Any]]) -> None:
                if self._printing_option_requests.get(key) is task:
                    del self._printing_option_requests[key]
                if not task.cancelled():
                    task.exception()

            pending = asyncio.create_task(self._load_printing_options(key))
            self._printing_option_requests[key] = pending
            pending.add_done_callback(forget)
        # One picker closing must not cancel the same page for other clients.
        return await asyncio.shield(pending)

    async def printing_sets(self, oracle_id: str, *, include_other_languages: bool = False) -> list[dict[str, str]]:
        """Use every catalog page, including older sets outside the first page."""
        sets: dict[str, str] = {}
        for page in range(1, 65):
            result = await self.printing_options(oracle_id, page, include_other_languages=include_other_languages)
            for row in result["printings"]:
                code = row["printing"].get("set_code")
                if code and re.fullmatch(r"[a-z0-9]{2,10}", code):
                    sets.setdefault(code, row["set_name"])
            if not result["has_more"]:
                break
        return [{"code": code, "name": name} for code, name in sets.items()]

    @staticmethod
    def _download(source: str, destination: Path, budget: HttpsFetchBudget | None = None) -> str:
        if budget is None:
            budget = HttpsFetchBudget(_ARTWORK_DOWNLOAD_TIMEOUT)
        budget.remaining()
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".part")
        if temporary.exists():
            temporary.unlink()
        try:
            with open_public_https_get(
                source, headers={"Accept": "image/*", "User-Agent": SCRYFALL_USER_AGENT},
                allowed_hosts=SCRYFALL_IMAGE_HOSTS, timeout=_ARTWORK_DOWNLOAD_TIMEOUT,
                provider="The Scryfall image service", budget=budget,
            ) as response:
                content_type = str(response.headers.get("Content-Type") or "").partition(";")[0].strip().lower()
                if content_type not in _SCRYFALL_RASTER_MIME_TYPES:
                    raise ValueError("Scryfall image response was not a supported raster type")
                with temporary.open("wb") as output:
                    total = 0
                    limit = 20 * 1024 * 1024
                    for chunk in budget.chunks(response, limit + 1):
                        total += len(chunk)
                        if total > limit:
                            raise ValueError("Scryfall image exceeded the 20 MiB safety limit")
                        output.write(chunk)
                    expected = response.headers.get("Content-Length")
                    if not total or (expected is not None and total != int(expected)):
                        raise ConnectionError("The card image download was interrupted")
            budget.remaining()
            temporary.replace(destination)
            return content_type
        except Exception:
            if temporary.exists():
                temporary.unlink()
            raise

    async def get(
        self, oracle_prefix: str, *, face: int = 0, size: str = "normal",
        printing: CardPrinting | None = None, token_name: str | None = None, token_art: str | None = None,
        legacy_preview: bool = False, cached_only: bool = False,
    ) -> tuple[Path, str]:
        if printing is None:
            oracle_id, face, source = self._source(oracle_prefix, face, size, token_name=token_name, token_art=token_art)
            printing_path = None
            suffix = Path(urllib.parse.urlparse(source).path).suffix.casefold()
        else:
            printing_path = self._printing_path(printing)
            # Never serve a recovered display image as an exact generation input.
            cache_path = f"legacy-preview:{printing_path}" if legacy_preview else printing_path
            fingerprint = hashlib.sha256(f"{oracle_prefix}:{cache_path}".encode()).hexdigest()[:28]
            oracle_id, source, suffix = f"printing-{fingerprint}", "", ""
        if suffix not in _RASTER_MIME_BY_SUFFIX:
            suffix = ".png" if size == "png" else ".jpg"
        destination = self.root / oracle_id / f"{face}-{size}{suffix}"
        if cached_mime := _cached_raster_mime(destination):
            return destination, cached_mime
        if cached_only:
            raise KeyError("This print has not been cached")
        key = str(destination)
        download = self._downloads.get(key)
        if download is None:
            async def fetch() -> tuple[Path, str]:
                if warmed_mime := _cached_raster_mime(destination):
                    return destination, warmed_mime
                image_url = source
                if printing_path:
                    metadata = (await self._image_metadata(printing_path, oracle_prefix) if legacy_preview
                                else await self._metadata_for_printing(printing_path))
                    image_url = self._printing_image(metadata, oracle_prefix, face, size)
                budget = HttpsFetchBudget(_ARTWORK_DOWNLOAD_TIMEOUT * 2 + _ARTWORK_RETRY_DELAY)
                try:
                    content_type = await asyncio.to_thread(self._download, image_url, destination, budget)
                except OSError as exc:
                    if not _transient_artwork_error(exc):
                        raise
                    remaining = budget.remaining()
                    _ARTWORK_LOG.info("Retrying card image %s size=%s after %s", oracle_prefix, size, type(exc).__name__)
                    await asyncio.sleep(min(remaining, _ARTWORK_RETRY_DELAY))
                    budget.remaining()
                    content_type = await asyncio.to_thread(self._download, image_url, destination, budget)
                self._downloaded += 1
                return destination, content_type

            def forget(completed: asyncio.Task[tuple[Path, str]]) -> None:
                if self._downloads.get(key) is completed:
                    del self._downloads[key]
                if not completed.cancelled():
                    # The last requesting client may have disconnected.
                    completed.exception()

            download = asyncio.create_task(fetch())
            self._downloads[key] = download
            download.add_done_callback(forget)
        return await asyncio.shield(download)

    async def get_preview(
        self, oracle_prefix: str, *, face: int, size: str, width: Literal[488, 976] = 488, **identity,
    ) -> tuple[Path, str]:
        printing = identity.get("printing")
        if self.is_legacy_printing(printing):
            identity["legacy_preview"] = True
        variants = ("art_crop",) if size == "art_crop" else ("normal",)
        if width == 976 and size != "art_crop":
            variants = ("png", "large", "normal") if size == "png" else ("large", "normal")
        unavailable: OSError | None = None
        for variant in variants:
            try:
                source, media_type = await self.get(oracle_prefix, face=face, size=variant, **identity)
                if media_type == "image/webp":
                    return source, media_type
                # A normal-size fallback can share the deck warmup's exact bytes.
                return await self._preview(source, 488 if unavailable and variant == "normal" else width)
            except (KeyError, OSError) as error:
                if variant == variants[-1]:
                    if unavailable is not None:
                        raise unavailable from error
                    raise
                if isinstance(error, OSError) and not (
                    isinstance(error, urllib.error.HTTPError) and error.code in (404, 410)
                ):
                    # A failed CDN or unreadable file must not displace a warm
                    # lower resolution of this exact face. Never cascade network
                    # retries or substitute another printing after such a failure.
                    unavailable = error
                    identity["cached_only"] = True
        raise KeyError("No display image is available")

    async def _preview(self, source: Path, width: Literal[488, 976]) -> tuple[Path, str]:
        key = (source, width)
        preview = self._previews.get(key)
        if preview is None:
            def forget(completed: asyncio.Task[Path]) -> None:
                if self._previews.get(key) is completed:
                    del self._previews[key]
                if not completed.cancelled():
                    completed.exception()

            preview = asyncio.create_task(asyncio.to_thread(self._preview_file, source, width))
            self._previews[key] = preview
            preview.add_done_callback(forget)
        return await asyncio.shield(preview), "image/webp"

    @staticmethod
    def _preview_file(source: Path, width: Literal[488, 976] = 488) -> Path:
        from .deck_artwork_media import artwork_preview_webp

        suffix = "-preview-v1.webp" if width == 488 else "-preview-976-v1.webp"
        destination = source.with_name(source.stem + suffix)
        if _complete_preview(destination):
            return destination
        pixels = artwork_preview_webp(source.read_bytes(), width=width)
        with TemporaryDirectory(dir=source.parent) as folder:
            temporary = Path(folder) / destination.name
            temporary.write_bytes(pixels)
            try:
                # Publish without replacing a complete file another server
                # process may already be serving from the shared cache.
                destination.hardlink_to(temporary)
            except OSError:
                if _complete_preview(destination):
                    return destination
                # Repair an invalid entry, and support filesystems without hard links.
                try:
                    temporary.replace(destination)
                except PermissionError:
                    if not _complete_preview(destination):
                        raise
        return destination

    async def prefetch(
        self, cards: Iterable[tuple[CardRecord, CardPrinting | None]], *, concurrency: int = 4,
        width: Literal[488, 976] = 488,
    ) -> dict[OriginalImage, Path]:
        from .deck_image_preload import OriginalImage, original_images

        prepared: dict[OriginalImage, Path] = {}
        front = {}
        alternate = {}
        for card, printing in cards:
            for image in original_images(card, printing):
                if image.face == 0:
                    front[image] = None
                elif card.layout not in SHARED_ART_LAYOUTS:
                    alternate[image] = None

        async def warm(image: OriginalImage) -> None:
            oracle = "token" if image.token_name else image.oracle[:8]
            size = "png" if width == 976 else "normal"
            async with self._prefetch_slots:
                try:
                    prepared[image], _ = await self.get_preview(
                        oracle, face=image.face, size=size, width=width, printing=image.printing,
                        token_name=image.token_name, token_art=image.token_art,
                    )
                except (KeyError, ValueError, OSError):
                    if image.printing is not None:
                        try:
                            prepared[image], _ = await self.get_preview(oracle, face=image.face, size=size, width=width)
                        except (KeyError, ValueError, OSError):
                            return

        # Queue a bounded number of jobs per seat so another deck need not
        # wait for the first hundred images to finish.
        for group in (front, alternate):
            queue = iter(group)

            async def worker() -> None:
                for image in queue:
                    await warm(image)

            await asyncio.gather(*(worker() for _ in range(min(len(group), max(1, min(concurrency, 8))))))
        return prepared
