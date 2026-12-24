"""Narrow, fail-closed MTGJSON Commander precon decklist importer.

MTGJSON supplies *only* preconstructed decklists (metadata, commanders,
mainboard, sideboard, tokens, and source provenance). Scryfall remains the
primary source of truth for Oracle text, rulings, SQLite snapshots, and artwork.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from .card_printing import CardPrinting
from .carddb import CardDatabase, CardRecord
from .deck import DeckDefinition, DeckEntry
from .https_fetch import HttpsFetchBudget, HttpsFetchPolicyError, open_public_https_get
from .util import normalize_card_name, stable_json
from .version import __version__

MTGJSON_DECK_LIST_URL = "https://mtgjson.com/api/v5/DeckList.json"
MTGJSON_DECK_URL_TEMPLATE = "https://mtgjson.com/api/v5/decks/{file_name}.json"
MTGJSON_ALL_DECK_FILES_URL = "https://mtgjson.com/api/v5/AllDeckFiles.zip"
ALLOWED_MTGJSON_HOSTS = frozenset({"mtgjson.com"})
MTGJSON_USER_AGENT = f"quorune/{__version__} (local MTGJSON Commander precon importer)"

_MAX_INDEX_BYTES = 16 * 1024 * 1024
_MAX_DECK_BYTES = 8 * 1024 * 1024
_MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
_SAFE_FILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,160}$")
_SAFE_PRECON_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")
_WUBRG_ORDER = ("W", "U", "B", "R", "G")
_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class MtgjsonPreconError(RuntimeError):
    """Raised when MTGJSON precon discovery, fetch, or parsing fails."""


def validate_mtgjson_url(url: str) -> str:
    """Enforce strict HTTPS access limited exclusively to ``mtgjson.com``."""
    try:
        parsed = urllib.parse.urlsplit(url.strip())
    except ValueError as exc:
        raise MtgjsonPreconError(f"Invalid MTGJSON URL: {url!r}") from exc
    host = (parsed.hostname or "").casefold()
    if (
        parsed.scheme.casefold() != "https"
        or host not in ALLOWED_MTGJSON_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
    ):
        raise MtgjsonPreconError(
            f"MTGJSON precon downloads are restricted strictly to https://mtgjson.com (got {url!r})"
        )
    return url.strip()


def validate_deck_file_name(file_name: str) -> str:
    """Reject traversal, separators, or unexpected characters in MTGJSON file names."""
    cleaned = file_name.strip()
    if (
        not cleaned
        or ".." in cleaned
        or "/" in cleaned
        or "\\" in cleaned
        or not _SAFE_FILE_NAME_RE.fullmatch(cleaned)
    ):
        raise MtgjsonPreconError(f"Unsafe MTGJSON deck fileName: {file_name!r}")
    return cleaned


def is_commander_precon_type(deck_type: str | None) -> bool:
    """Return True only for MTGJSON Commander preconstructed deck types."""
    if not isinstance(deck_type, str):
        return False
    normalized = " ".join(deck_type.casefold().split())
    return "commander" in normalized and "brawl" not in normalized


def precon_id_for_deck(file_name: str, code: str | None = None) -> str:
    """Derive a stable, URL-safe precon ID from an MTGJSON deck file name."""
    base = file_name.strip().removesuffix(".json")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-_").casefold()
    if not slug and code:
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", code.strip()).strip("-_").casefold()
    if not slug or len(slug) > 120 or not _SAFE_PRECON_ID_RE.fullmatch(slug):
        raise MtgjsonPreconError(f"Cannot derive a valid precon ID from {file_name!r}")
    return slug


def _atomic_write_bytes(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent, prefix=destination.name + ".", suffix=".part", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _atomic_write_json(destination: Path, payload: Any) -> None:
    _atomic_write_bytes(destination, stable_json(payload).encode("utf-8"))


def _fetch_bytes(
    url: str,
    *,
    max_bytes: int,
    timeout: float,
    accept: str = "application/json",
    urlopen: Callable[..., Any] | None = None,
) -> bytes:
    validated = validate_mtgjson_url(url)
    headers = {"Accept": accept, "User-Agent": MTGJSON_USER_AGENT}
    if urlopen is not None:
        request = urllib.request.Request(validated, headers=headers)
        try:
            with urlopen(request, timeout=timeout) as response:
                final_url = getattr(response, "geturl", lambda: validated)()
                if isinstance(final_url, str) and final_url:
                    validate_mtgjson_url(final_url)
                chunks: list[bytes] = []
                total = 0
                while chunk := response.read(256 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise MtgjsonPreconError(
                            f"MTGJSON response from {validated} exceeded {max_bytes} bytes"
                        )
                    chunks.append(chunk)
                content_length = (
                    response.headers.get("Content-Length")
                    if getattr(response, "headers", None) is not None
                    else None
                )
                if content_length is not None and total != int(content_length):
                    raise MtgjsonPreconError(
                        f"MTGJSON download from {validated} has {total} bytes; "
                        f"HTTP response declared {content_length}"
                    )
                return b"".join(chunks)
        except (OSError, urllib.error.HTTPError, urllib.error.URLError, ValueError) as exc:
            if isinstance(exc, MtgjsonPreconError):
                raise
            raise MtgjsonPreconError(f"Unable to read {validated}: {exc}") from exc

    budget = HttpsFetchBudget(timeout)
    try:
        with open_public_https_get(
            validated,
            headers=headers,
            allowed_hosts=ALLOWED_MTGJSON_HOSTS,
            timeout=timeout,
            provider="MTGJSON",
            budget=budget,
        ) as response:
            raw = budget.read(response, max_bytes + 1)
            if len(raw) > max_bytes:
                raise MtgjsonPreconError(
                    f"MTGJSON response from {validated} exceeded {max_bytes} bytes"
                )
            content_length = response.headers.get("Content-Length")
            if content_length is not None and len(raw) != int(content_length):
                raise MtgjsonPreconError(
                    f"MTGJSON download from {validated} has {len(raw)} bytes; "
                    f"HTTP response declared {content_length}"
                )
            return raw
    except (HttpsFetchPolicyError, OSError, urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
        raise MtgjsonPreconError(f"Unable to read {validated}: {exc}") from exc


def _sort_wubrg(colors: Iterable[str]) -> tuple[str, ...]:
    present = {c.upper() for c in colors if isinstance(c, str) and c.upper() in _WUBRG_ORDER}
    return tuple(c for c in _WUBRG_ORDER if c in present)


def _clean_uuid(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().casefold()
    return normalized if _UUID_RE.fullmatch(normalized) else None


def _release_year(release_date: str) -> int | None:
    match = re.match(r"^(\d{4})(?:-\d{2}-\d{2})?$", release_date.strip())
    return int(match.group(1)) if match else None


def _extract_finish(card: Mapping[str, Any]) -> str | None:
    if card.get("isFoil") is True:
        return "foil"
    finishes = card.get("finishes")
    if isinstance(finishes, list) and finishes:
        first = str(finishes[0]).strip().casefold()
        if first in {"nonfoil", "foil", "etched"}:
            return first
    return None


@dataclass(frozen=True, slots=True)
class MtgjsonDeckSummary:
    file_name: str
    name: str
    code: str
    release_date: str
    deck_type: str


@dataclass(frozen=True, slots=True)
class MtgjsonCardRef:
    name: str
    quantity: int
    board: str
    scryfall_oracle_id: str | None = None
    scryfall_id: str | None = None
    set_code: str | None = None
    collector_number: str | None = None
    finish: str | None = None
    face_name: str | None = None
    color_identity: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "quantity": self.quantity,
            "board": self.board,
        }
        if self.scryfall_oracle_id:
            payload["scryfall_oracle_id"] = self.scryfall_oracle_id
        if self.scryfall_id:
            payload["scryfall_id"] = self.scryfall_id
        if self.set_code:
            payload["set_code"] = self.set_code
        if self.collector_number:
            payload["collector_number"] = self.collector_number
        if self.finish:
            payload["finish"] = self.finish
        if self.face_name:
            payload["face_name"] = self.face_name
        if self.color_identity:
            payload["color_identity"] = list(self.color_identity)
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "MtgjsonCardRef":
        return cls(
            name=str(data["name"]),
            quantity=int(data["quantity"]),
            board=str(data["board"]),
            scryfall_oracle_id=_clean_uuid(data.get("scryfall_oracle_id")),
            scryfall_id=_clean_uuid(data.get("scryfall_id")),
            set_code=str(data["set_code"]).strip().casefold() if data.get("set_code") else None,
            collector_number=str(data["collector_number"]).strip() if data.get("collector_number") else None,
            finish=str(data["finish"]).strip().casefold() if data.get("finish") else None,
            face_name=str(data["face_name"]).strip() if data.get("face_name") else None,
            color_identity=_sort_wubrg(data.get("color_identity") or ()),
        )


@dataclass(frozen=True, slots=True)
class CanonicalPrecon:
    """Immutable, read-only canonical Commander precon imported from MTGJSON."""

    precon_id: str
    name: str
    code: str
    release_date: str
    deck_type: str
    file_name: str
    commanders: tuple[str, ...]
    color_identity: tuple[str, ...]
    cards: tuple[MtgjsonCardRef, ...]
    source_url: str
    fetched_at: str
    meta_version: str = ""

    @property
    def year(self) -> int | None:
        return _release_year(self.release_date)

    @property
    def provenance(self) -> dict[str, Any]:
        return {
            "provider": "mtgjson",
            "precon_id": self.precon_id,
            "name": self.name,
            "file_name": self.file_name,
            "code": self.code,
            "release_date": self.release_date,
            "deck_type": self.deck_type,
            "source_url": self.source_url,
            "fetched_at": self.fetched_at,
            **({"meta_version": self.meta_version} if self.meta_version else {}),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "precon_id": self.precon_id,
            "name": self.name,
            "code": self.code,
            "release_date": self.release_date,
            "deck_type": self.deck_type,
            "file_name": self.file_name,
            "commanders": list(self.commanders),
            "color_identity": list(self.color_identity),
            "cards": [card.to_dict() for card in self.cards],
            "source_url": self.source_url,
            "fetched_at": self.fetched_at,
            **({"meta_version": self.meta_version} if self.meta_version else {}),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CanonicalPrecon":
        precon_id = str(data.get("precon_id") or "").strip()
        if not _SAFE_PRECON_ID_RE.fullmatch(precon_id):
            raise MtgjsonPreconError(f"Invalid stored precon_id: {precon_id!r}")
        file_name = validate_deck_file_name(str(data.get("file_name") or ""))
        source_url = validate_mtgjson_url(str(data.get("source_url") or ""))
        return cls(
            precon_id=precon_id,
            name=str(data.get("name") or "").strip(),
            code=str(data.get("code") or "").strip().upper(),
            release_date=str(data.get("release_date") or "").strip(),
            deck_type=str(data.get("deck_type") or "").strip(),
            file_name=file_name,
            commanders=tuple(str(name).strip() for name in (data.get("commanders") or ()) if str(name).strip()),
            color_identity=_sort_wubrg(data.get("color_identity") or ()),
            cards=tuple(MtgjsonCardRef.from_dict(row) for row in (data.get("cards") or ())),
            source_url=source_url,
            fetched_at=str(data.get("fetched_at") or "").strip(),
            meta_version=str(data.get("meta_version") or "").strip(),
        )


@dataclass(frozen=True, slots=True)
class ResolvedPrecon:
    """A canonical precon mapped onto Null Priority's Scryfall SQLite catalog."""

    precon: CanonicalPrecon
    deck: DeckDefinition
    color_identity: tuple[str, ...]
    resolution_methods: dict[str, int] = field(default_factory=dict)
    unresolved_cards: tuple[dict[str, Any], ...] = ()

    @property
    def fully_resolved(self) -> bool:
        return not self.unresolved_cards


def parse_deck_list_payload(payload: Mapping[str, Any]) -> tuple[list[MtgjsonDeckSummary], str]:
    """Parse MTGJSON ``DeckList.json`` and retain only Commander precons."""
    if not isinstance(payload, Mapping) or not isinstance(payload.get("data"), list):
        raise MtgjsonPreconError("MTGJSON DeckList.json response must contain a 'data' list")
    meta = payload.get("meta")
    version = str(meta.get("version") or "") if isinstance(meta, Mapping) else ""
    decks: list[MtgjsonDeckSummary] = []
    for raw in payload["data"]:
        if not isinstance(raw, Mapping):
            continue
        deck_type = str(raw.get("type") or "").strip()
        if not is_commander_precon_type(deck_type):
            continue
        raw_file = raw.get("fileName")
        raw_name = raw.get("name")
        if not isinstance(raw_file, str) or not isinstance(raw_name, str) or not raw_name.strip():
            continue
        file_name = validate_deck_file_name(raw_file)
        decks.append(
            MtgjsonDeckSummary(
                file_name=file_name,
                name=raw_name.strip(),
                code=str(raw.get("code") or "").strip().upper(),
                release_date=str(raw.get("releaseDate") or "").strip(),
                deck_type=deck_type,
            )
        )
    return decks, version


def _parse_card_group(raw_cards: Any, board: str) -> list[MtgjsonCardRef]:
    if raw_cards is None:
        return []
    if not isinstance(raw_cards, list):
        raise MtgjsonPreconError(f"MTGJSON {board!r} section must be a list")
    parsed: list[MtgjsonCardRef] = []
    for raw in raw_cards:
        if not isinstance(raw, Mapping):
            continue
        name = str(raw.get("name") or "").strip()
        if board == "tokens":
            # Token quantities in MTGJSON reflect boxed cardboard copies, not a
            # gameplay or deck-construction constraint.
            count = 1
            if not name:
                raise MtgjsonPreconError(f"Malformed MTGJSON card entry in {board!r}")
        else:
            count = raw.get("count", 1)
            if not name or type(count) is not int or count < 1:
                raise MtgjsonPreconError(f"Malformed MTGJSON card entry in {board!r}")
        identifiers = raw.get("identifiers")
        ident_map = identifiers if isinstance(identifiers, Mapping) else {}
        set_code = str(raw.get("setCode") or "").strip().casefold() or None
        collector_number = str(raw.get("number") or "").strip() or None
        face_name = str(raw.get("faceName") or "").strip() or None
        parsed.append(
            MtgjsonCardRef(
                name=name,
                quantity=count,
                board=board,
                scryfall_oracle_id=_clean_uuid(ident_map.get("scryfallOracleId")),
                scryfall_id=_clean_uuid(ident_map.get("scryfallId")),
                set_code=set_code,
                collector_number=collector_number,
                finish=_extract_finish(raw),
                face_name=face_name,
                color_identity=_sort_wubrg(raw.get("colorIdentity") or ()),
            )
        )
    return parsed


def parse_mtgjson_deck_payload(
    payload: Mapping[str, Any],
    *,
    file_name: str,
    source_url: str,
    fetched_at: str | None = None,
) -> CanonicalPrecon | None:
    """Parse one MTGJSON v5 deck file; returns None if it is not a Commander precon."""
    if not isinstance(payload, Mapping):
        raise MtgjsonPreconError("MTGJSON deck payload must be a JSON object")
    data = payload.get("data")
    if not isinstance(data, Mapping):
        raise MtgjsonPreconError("MTGJSON deck payload is missing 'data' object")
    deck_type = str(data.get("type") or "").strip()
    if not is_commander_precon_type(deck_type):
        return None
    safe_file = validate_deck_file_name(file_name)
    validated_url = validate_mtgjson_url(source_url)
    meta = payload.get("meta")
    meta_version = str(meta.get("version") or "") if isinstance(meta, Mapping) else ""
    name = str(data.get("name") or "").strip()
    if not name:
        raise MtgjsonPreconError(f"MTGJSON deck {safe_file!r} is missing its name")
    code = str(data.get("code") or "").strip().upper()
    release_date = str(data.get("releaseDate") or "").strip()

    commanders = _parse_card_group(data.get("commander"), "commander")
    mainboard = _parse_card_group(data.get("mainBoard"), "mainboard")
    sideboard = _parse_card_group(data.get("sideBoard"), "sideboard")
    tokens = _parse_card_group(data.get("tokens"), "tokens")

    all_cards = tuple([*commanders, *mainboard, *sideboard, *tokens])
    commander_names = tuple(dict.fromkeys(card.name for card in commanders))
    color_source = commanders or mainboard
    colors = _sort_wubrg(color for card in color_source for color in card.color_identity)
    timestamp = fetched_at or datetime.now(timezone.utc).isoformat()
    return CanonicalPrecon(
        precon_id=precon_id_for_deck(safe_file, code),
        name=name,
        code=code,
        release_date=release_date,
        deck_type=deck_type,
        file_name=safe_file,
        commanders=commander_names,
        color_identity=colors,
        cards=all_cards,
        source_url=validated_url,
        fetched_at=timestamp,
        meta_version=meta_version,
    )


def build_scryfall_id_index(card_db: CardDatabase) -> dict[str, str]:
    """Build a ``scryfall_id -> oracle_id`` map from the active Scryfall SQLite catalog.

    Compact CI snapshots omit ``raw_json``; in that case this cleanly returns ``{}``.
    """
    index: dict[str, str] = {}
    try:
        rows = card_db.connection.execute(
            "SELECT oracle_id, raw_json FROM cards WHERE raw_json IS NOT NULL AND raw_json != 'null'"
        )
        for row in rows:
            raw_text = row["raw_json"]
            if not raw_text or not isinstance(raw_text, str):
                continue
            try:
                raw = json.loads(raw_text)
            except ValueError:
                continue
            if not isinstance(raw, Mapping):
                continue
            scryfall_id = _clean_uuid(raw.get("id"))
            if scryfall_id:
                index[scryfall_id] = str(row["oracle_id"])
    except sqlite3.Error:
        return {}
    return index


def _resolve_card_ref(
    card_db: CardDatabase,
    ref: MtgjsonCardRef,
    scryfall_id_index: Mapping[str, str],
) -> tuple[CardRecord | None, str]:
    """Resolve an MTGJSON card entry strictly via:
    1. ``identifiers.scryfallOracleId``
    2. ``identifiers.scryfallId``
    3. exact normalized name fallback
    """
    if ref.scryfall_oracle_id:
        try:
            return card_db.by_oracle_id(ref.scryfall_oracle_id), "scryfall_oracle_id"
        except KeyError:
            pass
    if ref.scryfall_id:
        mapped_oracle = scryfall_id_index.get(ref.scryfall_id)
        if mapped_oracle:
            try:
                return card_db.by_oracle_id(mapped_oracle), "scryfall_id"
            except KeyError:
                pass
    for candidate in (ref.name, ref.face_name):
        if not candidate:
            continue
        try:
            return card_db.lookup(candidate, fuzzy=False), "normalized_name"
        except KeyError:
            continue
    return None, "unresolved"


def resolve_precon_cards(
    precon: CanonicalPrecon,
    card_db: CardDatabase,
    *,
    scryfall_id_index: Mapping[str, str] | None = None,
) -> ResolvedPrecon:
    """Map a canonical MTGJSON precon into Null Priority's Scryfall catalog."""
    printing_index = build_scryfall_id_index(card_db) if scryfall_id_index is None else scryfall_id_index
    entries: list[DeckEntry] = []
    commander_names: list[str] = []
    commander_records: list[CardRecord] = []
    unresolved: list[dict[str, Any]] = []
    counts: dict[str, int] = {
        "scryfall_oracle_id": 0,
        "scryfall_id": 0,
        "normalized_name": 0,
        "unresolved": 0,
    }
    seen_tokens: set[tuple[str, str | None, str | None, str | None, str | None]] = set()
    for ref in precon.cards:
        # Tokens are non-deck reference objects; resolve when present in Scryfall
        # but never block playability if a printing-specific token row is absent.
        record, method = _resolve_card_ref(card_db, ref, printing_index)
        counts[method] += 1
        printing = CardPrinting.from_dict(
            {
                "scryfall_id": ref.scryfall_id,
                "set_code": ref.set_code,
                "collector_number": ref.collector_number,
                "finish": ref.finish,
            }
        )
        if record is None:
            resolved_name = ref.name
            if ref.board != "tokens":
                unresolved.append(
                    {
                        "name": ref.name,
                        "board": ref.board,
                        "quantity": ref.quantity,
                        "normalized_name": normalize_card_name(ref.name),
                        **({"scryfall_oracle_id": ref.scryfall_oracle_id} if ref.scryfall_oracle_id else {}),
                        **({"scryfall_id": ref.scryfall_id} if ref.scryfall_id else {}),
                    }
                )
        else:
            resolved_name = record.name
        if ref.board == "tokens":
            if record is not None and record.layout in {"token", "double_faced_token"}:
                token_oracle_id = record.oracle_id
            else:
                token_oracle_id = ref.scryfall_oracle_id
            token_key = (
                token_oracle_id or normalize_card_name(resolved_name),
                printing.scryfall_id if printing else None,
                printing.set_code if printing else None,
                printing.collector_number if printing else None,
                printing.finish if printing else None,
            )
            if token_key in seen_tokens:
                continue
            seen_tokens.add(token_key)
            quantity = 1
        else:
            token_oracle_id = None
            quantity = ref.quantity
        entries.append(
            DeckEntry(
                name=resolved_name,
                quantity=quantity,
                board=ref.board,
                printing=printing,
                token_oracle_id=token_oracle_id,
            )
        )
        if ref.board == "commander":
            if resolved_name not in commander_names:
                commander_names.append(resolved_name)
            if record is not None:
                commander_records.append(record)

    if commander_records:
        color_identity = _sort_wubrg(c for record in commander_records for c in record.color_identity)
    else:
        color_identity = precon.color_identity

    deck = DeckDefinition(
        name=precon.name,
        entries=entries,
        commanders=commander_names or list(precon.commanders),
        source=precon.source_url,
        metadata={
            "format": "commander",
            "precon_source": precon.provenance,
            "immutable_precon": True,
        },
    )
    return ResolvedPrecon(
        precon=precon,
        deck=deck,
        color_identity=color_identity,
        resolution_methods=counts,
        unresolved_cards=tuple(unresolved),
    )


def fetch_commander_precon_index(
    *,
    url: str = MTGJSON_DECK_LIST_URL,
    timeout: float = 30,
    urlopen: Callable[..., Any] | None = None,
) -> tuple[list[MtgjsonDeckSummary], str]:
    raw = _fetch_bytes(url, max_bytes=_MAX_INDEX_BYTES, timeout=timeout, urlopen=urlopen)
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MtgjsonPreconError(f"Invalid JSON in MTGJSON deck list {url}: {exc}") from exc
    return parse_deck_list_payload(payload)


def fetch_commander_precon(
    summary: MtgjsonDeckSummary | str,
    *,
    timeout: float = 30,
    urlopen: Callable[..., Any] | None = None,
) -> CanonicalPrecon | None:
    file_name = summary.file_name if isinstance(summary, MtgjsonDeckSummary) else summary
    safe_file = validate_deck_file_name(file_name)
    url = MTGJSON_DECK_URL_TEMPLATE.format(file_name=urllib.parse.quote(safe_file, safe="._-"))
    raw = _fetch_bytes(url, max_bytes=_MAX_DECK_BYTES, timeout=timeout, urlopen=urlopen)
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MtgjsonPreconError(f"Invalid JSON in MTGJSON deck {url}: {exc}") from exc
    return parse_mtgjson_deck_payload(payload, file_name=safe_file, source_url=url)


def import_precons_from_zip(
    zip_path: str | Path,
    *,
    source_url: str = MTGJSON_ALL_DECK_FILES_URL,
    fetched_at: str | None = None,
) -> list[CanonicalPrecon]:
    """Import Commander precons from a local MTGJSON ``AllDeckFiles.zip`` archive."""
    validated_source = validate_mtgjson_url(source_url)
    path = Path(zip_path)
    if not path.is_file():
        raise MtgjsonPreconError(f"MTGJSON archive not found: {path}")
    timestamp = fetched_at or datetime.now(timezone.utc).isoformat()
    imported: list[CanonicalPrecon] = []
    with zipfile.ZipFile(path, "r") as archive:
        for info in sorted(archive.infolist(), key=lambda item: item.filename):
            if info.is_dir() or not info.filename.endswith(".json"):
                continue
            if info.file_size > _MAX_DECK_BYTES:
                raise MtgjsonPreconError(
                    f"MTGJSON archive entry {info.filename!r} exceeds {_MAX_DECK_BYTES} bytes"
                )
            base_name = Path(info.filename).name.removesuffix(".json")
            try:
                safe_file = validate_deck_file_name(base_name)
            except MtgjsonPreconError:
                continue
            with archive.open(info, "r") as member:
                raw = member.read(_MAX_DECK_BYTES + 1)
            if len(raw) > _MAX_DECK_BYTES:
                raise MtgjsonPreconError(f"MTGJSON archive entry {info.filename!r} exceeds size limit")
            try:
                payload = json.loads(raw.decode("utf-8-sig"))
            except (UnicodeError, json.JSONDecodeError) as exc:
                raise MtgjsonPreconError(f"Invalid JSON in {info.filename!r}: {exc}") from exc
            deck_url = MTGJSON_DECK_URL_TEMPLATE.format(
                file_name=urllib.parse.quote(safe_file, safe="._-")
            )
            precon = parse_mtgjson_deck_payload(
                payload,
                file_name=safe_file,
                source_url=deck_url if validated_source == MTGJSON_ALL_DECK_FILES_URL else validated_source,
                fetched_at=timestamp,
            )
            if precon is not None:
                imported.append(precon)
    return imported


def save_precon_cache(cache_dir: str | Path, precons: Iterable[CanonicalPrecon], *, meta_version: str = "") -> Path:
    """Atomically write canonical Commander precons into the local cache directory."""
    root = Path(cache_dir)
    decks_dir = root / "decks"
    decks_dir.mkdir(parents=True, exist_ok=True)
    ordered = sorted(precons, key=lambda item: (item.release_date, item.code, item.name.casefold(), item.precon_id))
    seen_ids: set[str] = set()
    index_entries: list[dict[str, Any]] = []
    for precon in ordered:
        if precon.precon_id in seen_ids:
            continue
        seen_ids.add(precon.precon_id)
        _atomic_write_json(decks_dir / f"{precon.precon_id}.json", precon.to_dict())
        index_entries.append(
            {
                "precon_id": precon.precon_id,
                "name": precon.name,
                "code": precon.code,
                "release_date": precon.release_date,
                "deck_type": precon.deck_type,
                "file_name": precon.file_name,
                "commanders": list(precon.commanders),
                "color_identity": list(precon.color_identity),
                "source_url": precon.source_url,
                "fetched_at": precon.fetched_at,
                **({"meta_version": precon.meta_version} if precon.meta_version else {}),
            }
        )
    catalog_path = root / "catalog.json"
    _atomic_write_json(
        catalog_path,
        {
            "schema_version": 1,
            "provider": "mtgjson",
            "meta_version": meta_version,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "precons": index_entries,
        },
    )
    return catalog_path


def load_precon_cache(cache_dir: str | Path) -> list[CanonicalPrecon]:
    """Load canonical Commander precons from the local cache directory."""
    root = Path(cache_dir)
    catalog_path = root / "catalog.json"
    if not catalog_path.is_file():
        return []
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MtgjsonPreconError(f"Unable to read precon cache {catalog_path}: {exc}") from exc
    if not isinstance(catalog, Mapping) or not isinstance(catalog.get("precons"), list):
        raise MtgjsonPreconError(f"Malformed precon cache catalog: {catalog_path}")
    decks_dir = root / "decks"
    precons: list[CanonicalPrecon] = []
    for entry in catalog["precons"]:
        if not isinstance(entry, Mapping):
            continue
        precon_id = str(entry.get("precon_id") or "").strip()
        if not _SAFE_PRECON_ID_RE.fullmatch(precon_id):
            continue
        deck_path = decks_dir / f"{precon_id}.json"
        if not deck_path.is_file():
            continue
        try:
            raw = json.loads(deck_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MtgjsonPreconError(f"Unable to read cached precon {deck_path}: {exc}") from exc
        if isinstance(raw, Mapping):
            precons.append(CanonicalPrecon.from_dict(raw))
    return precons


def refresh_mtgjson_precons(
    cache_dir: str | Path,
    *,
    deck_list_url: str = MTGJSON_DECK_LIST_URL,
    use_archive: bool = False,
    archive_url: str = MTGJSON_ALL_DECK_FILES_URL,
    limit: int | None = None,
    timeout: float = 60,
    urlopen: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Fetch Commander precons from ``mtgjson.com`` and atomically update local cache."""
    root = Path(cache_dir)
    if use_archive:
        raw_zip = _fetch_bytes(
            archive_url,
            max_bytes=_MAX_ARCHIVE_BYTES,
            timeout=timeout,
            accept="application/zip,application/octet-stream",
            urlopen=urlopen,
        )
        archive_path = root / "AllDeckFiles.zip"
        _atomic_write_bytes(archive_path, raw_zip)
        precons = import_precons_from_zip(archive_path, source_url=archive_url)
        if limit is not None:
            precons = precons[:limit]
        catalog_path = save_precon_cache(root, precons)
        return {
            "provider": "mtgjson",
            "mode": "archive",
            "count": len(precons),
            "catalog": str(catalog_path),
        }

    summaries, meta_version = fetch_commander_precon_index(
        url=deck_list_url, timeout=timeout, urlopen=urlopen
    )
    if limit is not None:
        summaries = summaries[:limit]
    precons: list[CanonicalPrecon] = []
    for summary in summaries:
        precon = fetch_commander_precon(summary, timeout=timeout, urlopen=urlopen)
        if precon is not None:
            precons.append(precon)
    catalog_path = save_precon_cache(root, precons, meta_version=meta_version)
    return {
        "provider": "mtgjson",
        "mode": "per_deck",
        "meta_version": meta_version,
        "count": len(precons),
        "catalog": str(catalog_path),
    }
