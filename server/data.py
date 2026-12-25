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
from typing import Any, Literal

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
from quorune.record import database_fingerprint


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


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat().replace("+00:00", "Z") if value else None


class ManagedScryfallData:
    """Own the local bulk-data lifecycle without touching a running game DB.

    The first usable database is activated immediately. Later daily refreshes
    are fully downloaded and built beside it, then activated on the next server
    start. This preserves the database snapshot used by in-flight Game Records.
    """

    def __init__(
        self,
        database: Path,
        download_dir: Path,
        snapshot_dir: Path,
        game_root: Path,
        *,
        enabled: bool,
        interval_seconds: int = 24 * 60 * 60,
        manifest_url: str = SCRYFALL_BULK_DATA_URL,
    ) -> None:
        self.database = database
        self.download_dir = download_dir
        self.snapshot_dir = snapshot_dir
        self.game_root = game_root
        self.enabled = enabled
        self.interval_seconds = max(60, int(interval_seconds))
        self.manifest_url = manifest_url
        self.phase = "starting"
        self.detail = "Inspecting the local card database."
        self.ready = False
        self.updating = False
        self.restart_required = False
        self.last_checked_at: datetime | None = None
        self.next_check_at: datetime | None = None
        self.last_error: str | None = None
        self._activation_warning: str | None = None
        self.metadata: dict[str, str] = {}
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._refresh_lock = asyncio.Lock()
        self._on_ready: Callable[[Path], Awaitable[None]] | None = None
        self._ready_notified = False

    @property
    def pending_database(self) -> Path:
        return self.database.with_name(f"{self.database.stem}.next{self.database.suffix}")

    def _read_metadata(self, path: Path) -> dict[str, str]:
        with CardDatabase(path) as database:
            return database.metadata()

    def _activate_pending(self) -> None:
        pending = self.pending_database
        if not pending.exists():
            return
        self.database.parent.mkdir(parents=True, exist_ok=True)
        if self.database.exists():
            with CardDatabase(self.database) as current:
                current_hash = str(database_fingerprint(current)["metadata_hash"])
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            snapshot = self.snapshot_dir / f"{current_hash}.sqlite3"
            if snapshot.exists():
                self.database.unlink()
            else:
                self.database.replace(snapshot)
        pending.replace(self.database)
        self._prune_unreferenced_snapshots()

    def _referenced_database_hashes(self) -> set[str]:
        hashes: set[str] = set()
        if not self.game_root.is_dir():
            return hashes
        for manifest_path in self.game_root.glob("*/manifest.json"):
            try:
                payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                value = payload.get("scryfall", {}).get("metadata_hash")
                if isinstance(value, str) and value:
                    hashes.add(value)
            except (OSError, json.JSONDecodeError, AttributeError):
                continue
        return hashes

    def _prune_unreferenced_snapshots(self) -> None:
        if not self.snapshot_dir.is_dir():
            return
        retained = self._referenced_database_hashes()
        for candidate in self.snapshot_dir.glob("*.sqlite3"):
            if candidate.stem not in retained:
                candidate.unlink()

    async def start(self, on_ready: Callable[[Path], Awaitable[None]]) -> None:
        self._on_ready = on_ready
        if self.pending_database.exists():
            try:
                await asyncio.to_thread(self._activate_pending)
            except PermissionError:
                if not self.database.exists():
                    raise
                self._activation_warning = (
                    "A newer card database is ready, but the active database is locked by "
                    "another process. The existing card database remains available; close "
                    "other Null Priority servers and restart to activate the update."
                )
                self.restart_required = True
        if self.database.exists():
            self.metadata = await asyncio.to_thread(self._read_metadata, self.database)
            if not self.enabled or self._activation_warning is not None:
                self.ready = True
                if self._activation_warning is not None:
                    self.phase = "update_ready"
                    self.detail = self._activation_warning
                else:
                    self.phase = "ready"
                    self.detail = "Local card database is ready."
                await self._notify_ready()
        elif not self.enabled:
            self.phase = "error"
            self.detail = "The configured card database does not exist and automatic setup is disabled."
            self.last_error = self.detail
            return
        if not self.enabled:
            return
        self._task = asyncio.create_task(self._run(), name="scryfall-data-refresh")

    async def _notify_ready(self) -> None:
        if self._ready_notified or self._on_ready is None:
            return
        await self._on_ready(self.database)
        self._ready_notified = True

    async def close(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass

    def request_refresh(self) -> None:
        self._wake.set()

    async def _run(self) -> None:
        while True:
            await self.refresh()
            self.next_check_at = _utc_now() + timedelta(seconds=self.interval_seconds)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.interval_seconds)
            except TimeoutError:
                pass

    async def refresh(self) -> None:
        if not self.enabled:
            return
        async with self._refresh_lock:
            had_database = self.database.exists()
            self.updating = True
            self.phase = "checking" if had_database else "downloading"
            self.detail = (
                "Checking Scryfall for updated Oracle and rulings exports."
                if had_database
                else "Downloading Scryfall Oracle cards and rulings for first-time setup."
            )
            self.last_error = None
            try:
                items, _ = await asyncio.to_thread(
                    fetch_bulk_manifest,
                    url=self.manifest_url,
                    timeout=60,
                )
                missing = [kind for kind in ("oracle_cards", "rulings") if kind not in items]
                if missing:
                    raise ScryfallBulkDataError(
                        "Scryfall manifest omitted required bulk item(s): " + ", ".join(missing)
                    )
                existing = self.metadata if had_database else {}
                current = (
                    existing.get("scryfall_oracle_updated_at") == items["oracle_cards"].updated_at
                    and existing.get("scryfall_rulings_updated_at") == items["rulings"].updated_at
                )
                if current:
                    self.phase = "ready"
                    self.detail = "Card database is current."
                    self.ready = True
                    await self._notify_ready()
                    return
                if had_database and self.pending_database.exists():
                    pending_metadata = await asyncio.to_thread(
                        self._read_metadata, self.pending_database
                    )
                    pending_current = (
                        pending_metadata.get("scryfall_oracle_updated_at")
                        == items["oracle_cards"].updated_at
                        and pending_metadata.get("scryfall_rulings_updated_at")
                        == items["rulings"].updated_at
                    )
                    if pending_current:
                        self.restart_required = True
                        self.phase = "update_ready"
                        self.detail = "A newer card database is ready and will activate on the next server restart."
                        return

                self.phase = "building"
                self.detail = "Downloading exports and building an indexed SQLite database."
                destination = self.pending_database if had_database else self.database
                await asyncio.to_thread(
                    refresh_scryfall_database,
                    destination,
                    download_dir=self.download_dir,
                    manifest_url=self.manifest_url,
                    timeout=120,
                )
                built_metadata = await asyncio.to_thread(self._read_metadata, destination)
                if had_database:
                    if not self._ready_notified:
                        await asyncio.to_thread(self._activate_pending)
                        self.metadata = await asyncio.to_thread(
                            self._read_metadata, self.database
                        )
                        self.ready = True
                        self.restart_required = False
                        self.phase = "ready"
                        self.detail = "Updated card database is ready."
                        await self._notify_ready()
                    else:
                        self.restart_required = True
                        self.phase = "update_ready"
                        self.detail = "A newer card database is ready and will activate on the next server restart."
                else:
                    self.metadata = built_metadata
                    self.ready = True
                    self.phase = "ready"
                    self.detail = "Card database is ready."
                    await self._notify_ready()
            except Exception as exc:
                self.last_error = str(exc)
                if had_database:
                    self.ready = True
                    self.phase = "ready_with_warning"
                    self.detail = "The existing card database is usable, but the update check failed."
                    await self._notify_ready()
                else:
                    self.ready = False
                    self.phase = "error"
                    self.detail = "Card-data setup failed. Retry when network access is available."
            finally:
                self.updating = False
                self.last_checked_at = _utc_now()

    def status(self) -> dict[str, Any]:
        errors = tuple(
            dict.fromkeys(
                value
                for value in (self._activation_warning, self.last_error)
                if value
            )
        )
        return {
            "ready": self.ready,
            "phase": self.phase,
            "detail": self.detail,
            "updating": self.updating,
            "automatic_updates": self.enabled,
            "update_interval_hours": self.interval_seconds / 3600,
            "restart_required": self.restart_required,
            "last_checked_at": _iso(self.last_checked_at),
            "next_check_at": _iso(self.next_check_at),
            "last_error": " ".join(errors) or None,
            "database": {
                "cards": int(self.metadata.get("card_count", "0")),
                "rulings": int(self.metadata.get("ruling_count", "0")),
                "image_references": int(self.metadata.get("image_reference_count", "0")),
                "oracle_updated_at": self.metadata.get("scryfall_oracle_updated_at"),
                "rulings_updated_at": self.metadata.get("scryfall_rulings_updated_at"),
                "retained_game_snapshots": len(list(self.snapshot_dir.glob("*.sqlite3"))) if self.snapshot_dir.is_dir() else 0,
            },
        }


class CardImageCache:
    """Download Scryfall CDN images once and serve the local cached copy."""

    def __init__(self, root: Path, databases: Callable[[], Iterable[CardDatabase]]) -> None:
        self.root = root
        self._databases = databases
        self._downloads: dict[str, asyncio.Task[tuple[Path, str]]] = {}
        self._previews: dict[tuple[Path, int], asyncio.Task[Path]] = {}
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
        legacy_preview: bool = False,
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
        for variant in variants[:-1]:
            try:
                source, media_type = await self.get(oracle_prefix, face=face, size=variant, **identity)
            except KeyError:
                continue
            except urllib.error.HTTPError as error:
                if error.code not in (404, 410):
                    raise
            else:
                break
        else:
            source, media_type = await self.get(oracle_prefix, face=face, size=variants[-1], **identity)
        if media_type == "image/webp":
            return source, media_type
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
        if _cached_raster_mime(destination) == "image/webp":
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
                if _cached_raster_mime(destination) == "image/webp":
                    return destination
                # Repair an invalid entry, and support filesystems without hard links.
                try:
                    temporary.replace(destination)
                except PermissionError:
                    if _cached_raster_mime(destination) != "image/webp":
                        raise
        return destination

    async def prefetch(
        self, cards: Iterable[tuple[CardRecord, CardPrinting | None]], *, concurrency: int = 4,
    ) -> None:
        semaphore = asyncio.Semaphore(max(1, min(concurrency, 8)))
        front = {}
        alternate = {}
        for card, printing in cards:
            # Card tiles use the set/collector URL when the deck supplies both
            # coordinates and a printing UUID.
            if printing is not None and printing.set_code and printing.collector_number:
                printing = CardPrinting(
                    set_code=printing.set_code,
                    collector_number=printing.collector_number,
                    language=printing.language,
                )
            elif printing is not None:
                printing = CardPrinting(scryfall_id=printing.scryfall_id) if printing.scryfall_id else None

            # Printed image paths include the prefix supplied by the card tile.
            oracle = card.oracle_id[:8] if printing is not None else card.oracle_id
            front[oracle, printing, 0] = None
            if len(card.faces) > 1 and card.layout not in SHARED_ART_LAYOUTS:
                for face in range(1, len(card.faces)):
                    alternate[oracle, printing, face] = None

        async def warm(oracle: str, printing: CardPrinting | None, face: int) -> None:
            async with semaphore:
                try:
                    await self.get_preview(oracle, face=face, size="normal", printing=printing)
                except (KeyError, ValueError, OSError):
                    if printing is not None:
                        try:
                            await self.get_preview(oracle, face=face, size="normal")
                        except (KeyError, ValueError, OSError):
                            return

        # Give opening-hand and front-face traffic a head start over flips.
        for group in (front, alternate):
            await asyncio.gather(*(warm(*image) for image in group))
