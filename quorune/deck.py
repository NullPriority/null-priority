from __future__ import annotations

import json
import re
import tempfile
import time
from collections import Counter
from datetime import date
import urllib.error
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator, Literal

from .carddb import CardDatabase, CardRecord
from .commander_pairing_model import CommanderPairingKind, pairing_fields
from .card_printing import CardPrinting, normalized_printing_name
from .designated_construction import ConstructionGrant, DesignatedConstructionSpec, commander_identity
from .https_fetch import (
    HttpsFetchBudget, HttpsFetchBudgetExpired, HttpsFetchPolicyError, open_public_https_get,
)
from .util import stable_json, unique_preserving_order
from .version import __version__

MOXFIELD_ID_RE = re.compile(r"[A-Za-z0-9_-]{10,64}")
MOXFIELD_HOSTS = frozenset({"moxfield.com", "www.moxfield.com"})
_MOXFIELD_API_HOSTS = frozenset({"api.moxfield.com", "api2.moxfield.com"})
_MAX_DECK_EXPORT_BYTES = 8 * 1024 * 1024
QUANTITY_RE = re.compile(r"^\s*(?P<qty>\d+)\s*[xX]?\s+(?P<rest>.+?)\s*$")
SET_SUFFIX_RE = re.compile(
    r"\s+(?:\([A-Za-z0-9_]+\)|\[[A-Za-z0-9_]+\])(?:\s+[^#]+)?$"
)
TAG_RE = re.compile(r"\s+#!?[-\w]+")
_LINE_MARKERS_RE = re.compile(r"(?:\s+\*(?:CMDR|F)\*)+$", re.IGNORECASE)
DeckBoard = Literal["commander", "mainboard", "sideboard", "companion", "maybeboard", "tokens"]


@dataclass(slots=True)
class DeckEntry:
    name: str
    quantity: int = 1
    board: str = "mainboard"
    tags: list[str] = field(default_factory=list)
    printing: CardPrinting | None = None
    token_oracle_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.board, str) or not self.board.strip():
            raise ValueError("Deck board must be a nonempty name")
        self.board = self.board.strip().casefold()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "quantity": self.quantity,
            "board": self.board,
            "tags": list(self.tags),
            **({"printing": self.printing.to_dict()} if self.printing else {}),
            **({"token_oracle_id": self.token_oracle_id} if self.token_oracle_id else {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckEntry":
        return cls(**{**data, "printing": CardPrinting.from_dict(data.get("printing"))})


@dataclass(slots=True)
class DeckDefinition:
    name: str
    entries: list[DeckEntry]
    commanders: list[str]
    source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    commander_pairing: CommanderPairingKind | None = None

    def commander_format_issue(self) -> str | None:
        """Validate optional import metadata at review and trusted setup."""
        value = self.metadata.get("format")
        if value is None:
            return None
        if not isinstance(value, str):
            return "Deck source declares format metadata of the wrong type"
        declared = value.strip().casefold()
        if declared and declared != "commander":
            return f"Deck source declares format {declared!r}; expected 'commander'"
        return None

    def total_cards(self, *, include_sideboard: bool = False) -> int:
        boards = {"mainboard", "commander"}
        if include_sideboard:
            boards.update({"sideboard", "companion"})
        return sum(entry.quantity for entry in self.entries if entry.board in boards)

    def expanded(self, boards: Iterable[str] = ("mainboard", "commander")) -> list[str]:
        allowed = set(boards)
        result: list[str] = []
        for entry in self.entries:
            if entry.board in allowed:
                result.extend([entry.name] * entry.quantity)
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "entries": [entry.to_dict() for entry in self.entries],
            "commanders": list(self.commanders),
            "source": self.source,
            "metadata": self.metadata,
            **pairing_fields(self.commander_pairing),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DeckDefinition":
        return cls(
            name=str(data.get("name") or "Unnamed Deck"),
            entries=[DeckEntry.from_dict(entry) for entry in data.get("entries", [])],
            commanders=list(data.get("commanders") or []),
            source=data.get("source"),
            metadata=dict(data.get("metadata") or {}),
            commander_pairing=CommanderPairingKind(data["commander_pairing"]) if "commander_pairing" in data else None,
        )


@dataclass(frozen=True, slots=True)
class CommanderDeckConstraints:
    """Shared construction checks for canonical card records and proposed additions."""

    colors: frozenset[str]
    permissions: tuple[DesignatedConstructionSpec, ...] = ()

    @property
    def unbounded_maximum(self) -> bool:
        return any(spec.grant == ConstructionGrant.UNBOUNDED_MAXIMUM for spec in self.permissions)

    def permits_size(self, count: int, expected: int = 100) -> bool:
        return count == expected or (expected == 100 and count > expected and self.unbounded_maximum)

    def permits_progress(self, current: int, proposed: int) -> bool:
        if self.unbounded_maximum:
            return proposed >= min(current, 100)
        return min(current, 100) <= proposed <= max(current, 100)

    @classmethod
    def from_commanders(cls, commanders: Iterable[CardRecord]) -> CommanderDeckConstraints:
        from .compiler.designated_construction import compiled_designated_construction

        records = tuple(commanders)
        # No supported declaration authorizes a second commander.
        spec = compiled_designated_construction(records[0]) if len(records) == 1 else None
        return cls(commander_identity(records), (spec,) if spec is not None else ())

    def permits_identity(self, card: CardRecord) -> bool:
        return self.colors.issuperset(self.required_colors(card))

    def invalid_inclusions(self, cards: Iterable[CardRecord]) -> tuple[CardRecord, ...]:
        """A single extra spell color must satisfy the whole proposed list."""
        from .characteristic_evaluation import type_parts

        rejected = []
        spells = []
        extra = set()
        for card in cards:
            required = self.required_colors(card)
            if self.colors.issuperset(required):
                continue
            types, subtypes, supertypes = type_parts(card.type_line.partition(" // ")[0])
            if any(spec.grant in (ConstructionGrant.ANGEL, ConstructionGrant.PHYREXIAN)
                   for spec in self.permissions):
                from .compiler.characteristic_definition_nodes import has_compiled_changeling

                if has_compiled_changeling(card):
                    continue
            if any(spec.permits_off_color(types, subtypes, supertypes, card.mana_value)
                   for spec in self.permissions):
                continue
            if (types.intersection({"instant", "sorcery"})
                    and any(spec.grant == ConstructionGrant.SHARED_SPELL_COLOR for spec in self.permissions)):
                extra.update(required - self.colors)
                spells.append(card)
            else:
                rejected.append(card)
        if len(extra) > 1:
            rejected.extend(spells)
        return tuple(rejected)

    @staticmethod
    def required_colors(card: CardRecord) -> frozenset[str]:
        """Keep printed identity separate from the additional CR 903.5d land restriction."""
        from .basic_land_types import BASIC_LAND_MANA
        from .characteristic_evaluation import type_parts

        identity = frozenset(card.color_identity)
        types, subtypes, _ = type_parts(card.type_line.partition(" // ")[0])
        basic = subtypes.intersection(BASIC_LAND_MANA)
        if "land" not in types or not basic:
            return identity
        produced = set(card.produced_mana).intersection(BASIC_LAND_MANA.values())
        return identity.union(produced, (BASIC_LAND_MANA[subtype] for subtype in basic))

    @staticmethod
    def copy_issue(card: CardRecord, count: int) -> str | None:
        if count <= 1:
            return None
        from .characteristic_evaluation import type_parts

        types, _, supertypes = type_parts(card.type_line.partition(" // ")[0])
        if "basic" in supertypes and "land" in types:
            return None
        from .compiler.deck_copy_limits import compiled_deck_copy_limit

        limit = compiled_deck_copy_limit(card)
        if limit is None:
            return f"Singleton warning: {count} copies of {card.name}"
        if limit.maximum is not None and count > limit.maximum:
            return f"Deck has {count} copies of {card.name}. Its printed limit is {limit.maximum}."
        return None


@dataclass(slots=True)
class CommanderDeckInventory:
    """Canonical playable copies and physical designations for review and setup."""

    records: dict[str, CardRecord]
    counts: Counter[str]
    board: Counter[str]
    declared: tuple[CardRecord, ...]

    @classmethod
    def resolve(cls, card_db: CardDatabase, deck: DeckDefinition) -> CommanderDeckInventory:
        records: dict[str, CardRecord] = {}
        counts: Counter[str] = Counter()
        board: Counter[str] = Counter()
        for entry in deck.entries:
            if entry.board not in {"commander", "mainboard"}:
                continue
            if type(entry.quantity) is not int or entry.quantity <= 0:
                raise ValueError("Playable deck entries must have positive integer quantities")
            card = card_db.lookup(entry.name)
            records[card.name] = card
            counts[card.name] += entry.quantity
            if entry.board == "commander":
                board[card.name] += entry.quantity
        # An explicit list defines the designations. Extra board entries then
        # fail the physical match check below, before any pairing is attempted.
        if len(deck.commanders) > 2 or (not deck.commanders and board.total() > 2):
            raise ValueError("Commander setup permits at most two designated commanders")
        if deck.commander_pairing is not None and (
            (len(deck.commanders) or board.total()) != 2
            or not isinstance(deck.commander_pairing, CommanderPairingKind)
        ):
            raise ValueError("A pairing choice requires two designated commanders and one valid permission")
        declared = tuple(card_db.lookup(name) for name in deck.commanders)
        return cls(records, counts, board, declared)

    def commanders(self, *, required: bool) -> tuple[CardRecord, ...]:
        records = self.declared or tuple(self.records[name] for name in self.board.elements())
        if required and not records:
            raise ValueError("No commander was identified")
        designated = Counter(record.name for record in records)
        if designated - self.counts:
            raise ValueError("Every designated commander must exist in the submitted deck")
        if self.board - designated:
            raise ValueError("Commander-board entries must match the designated commander list")
        return records


class DeckParseError(ValueError):
    pass


class MoxfieldFetchError(RuntimeError):
    pass


class _DeckExportError(RuntimeError):
    pass


def _read_public_deck_export(
    endpoint: str, *, headers: dict[str, str], allowed_hosts: frozenset[str], timeout: float,
    budget: HttpsFetchBudget,
) -> tuple[str, str]:
    try:
        with open_public_https_get(
            endpoint, headers=headers, allowed_hosts=allowed_hosts, timeout=timeout,
            provider="The deck provider", budget=budget,
        ) as response:
            raw = budget.read(response, _MAX_DECK_EXPORT_BYTES + 1)
            if len(raw) > _MAX_DECK_EXPORT_BYTES:
                raise _DeckExportError("The public deck export is too large")
            return raw.decode("utf-8-sig"), response.headers.get("Content-Type", "")
    except HttpsFetchPolicyError as exc:
        raise _DeckExportError(str(exc)) from exc


def _write_public_deck_cache(path: Path, payload: dict[str, Any], budget: HttpsFetchBudget) -> None:
    serialized = stable_json(payload)
    pending: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            pending = Path(handle.name)
            handle.write(serialized)
        budget.remaining()
        pending.replace(path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _strip_line_annotations(value: str) -> tuple[str, list[str], CardPrinting | None, bool]:
    tags = [match.group(0).strip() for match in TAG_RE.finditer(value)]
    value = TAG_RE.sub("", value).strip()
    suffix = _LINE_MARKERS_RE.search(value)
    markers = suffix.group().upper().split() if suffix else []
    value = value[:suffix.start()] if suffix else value
    foil = "*F*" in markers
    commander = "*CMDR*" in markers
    match = re.fullmatch(r"(.*?)\s+\(([A-Za-z0-9_]+)\)\s+(\S+)", value)
    if not match:
        return value.strip(), tags, CardPrinting(finish="foil") if foil else None, commander
    name, set_code, collector = match.groups()
    return name.strip(), tags, CardPrinting.from_dict({
        "set_code": set_code.casefold(), "collector_number": collector,
        "finish": "foil" if foil else None,
    }), commander


def parse_deck_text(
    text: str,
    *,
    name: str = "Imported Deck",
    commander: str | None = None,
    source: str | None = None,
) -> DeckDefinition:
    entries: list[DeckEntry] = []
    commanders: list[str] = []
    board = "mainboard"
    section_aliases = {
        "commander": "commander",
        "commanders": "commander",
        "mainboard": "mainboard",
        "deck": "mainboard",
        "maindeck": "mainboard",
        "sideboard": "sideboard",
        "maybeboard": "maybeboard",
        "considering": "maybeboard",
        "companion": "companion",
        "tokens": "tokens",
    }

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//") or line.startswith(";"):
            continue
        lower = line.rstrip(":").strip().casefold()
        if lower in section_aliases and (line.endswith(":") or not QUANTITY_RE.match(line)):
            board = section_aliases[lower]
            continue
        quantity_match = QUANTITY_RE.match(line)
        if quantity_match:
            quantity = int(quantity_match.group("qty"))
            rest = quantity_match.group("rest")
        else:
            # Permissive mode: a lone card name defaults to one.
            quantity = 1
            rest = line
        card_name, tags, printing, is_commander_marker = _strip_line_annotations(rest)
        if not card_name:
            continue
        entry_board = "commander" if is_commander_marker else board
        entry = DeckEntry(name=card_name, quantity=quantity, board=entry_board, tags=tags, printing=printing)
        entries.append(entry)
        if entry_board == "commander":
            commanders.extend([card_name] * quantity)

    if commander:
        normalized_commander = normalized_printing_name(commander)
        commanders = [commander]
        found = False
        for entry in entries:
            if entry.board in {"mainboard", "commander"} and normalized_printing_name(entry.name) == normalized_commander:
                found = True
                if entry.quantity > 1 and entry.board == "mainboard":
                    entry.quantity -= 1
                    entries.append(DeckEntry(entry.name, 1, "commander", entry.tags.copy(), entry.printing))
                else:
                    entry.board = "commander"
                break
        if not found:
            entries.append(DeckEntry(commander, 1, "commander"))
    commanders = unique_preserving_order(commanders)
    if not entries:
        raise DeckParseError("No card lines were found")
    return DeckDefinition(name=name, entries=entries, commanders=commanders, source=source)


def _moxfield_card_printing(card: dict[str, Any], entry: dict[str, Any]) -> CardPrinting | None:
    faces = card.get("card_faces")
    return CardPrinting.from_dict({
        "scryfall_id": card.get("scryfall_id") or card.get("scryfallId"),
        "set_code": card.get("set"),
        "collector_number": card.get("cn") or card.get("collector_number"),
        "language": card.get("lang"),
        "finish": entry.get("finish") or ("foil" if entry.get("isFoil") is True else card.get("defaultFinish")),
        "provider_id": card.get("id"),
        "faces": [row.get("name") for row in faces if isinstance(row, dict)] if isinstance(faces, list) else (),
    })


def _extract_moxfield_board(
    board_value: Any,
    board_name: str,
) -> list[DeckEntry]:
    entries: list[DeckEntry] = []

    def visit(value: Any, inferred_name: str | None = None) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return

        card_obj = value.get("card") if isinstance(value.get("card"), dict) else None
        card_name = None
        if card_obj:
            card_name = card_obj.get("name") or card_obj.get("faceName")
        card_name = card_name or value.get("cardName") or value.get("name") or inferred_name
        quantity_key = next((key for key in ("quantity", "count", "qty") if key in value), None)
        if card_name and quantity_key is not None:
            quantity_int = value[quantity_key]
            if isinstance(quantity_int, str) and quantity_int.strip().isdecimal():
                quantity_int = int(quantity_int)
            if type(quantity_int) is not int or quantity_int <= 0:
                raise DeckParseError("Moxfield card quantities must be positive integers")
            tags_raw = value.get("tags") or value.get("categories") or []
            if isinstance(tags_raw, dict):
                tags = [str(tag) for tag, enabled in tags_raw.items() if enabled]
            elif isinstance(tags_raw, list):
                tags = [str(tag) for tag in tags_raw]
            else:
                tags = []
            entries.append(
                DeckEntry(
                    name=str(card_name),
                    quantity=quantity_int,
                    board=board_name,
                    tags=tags,
                    printing=_moxfield_card_printing(card_obj or value, value),
                )
            )
            return

        # The common Moxfield shape is a mapping keyed by card name.
        for key, child in value.items():
            if key in {
                "card",
                "quantity",
                "count",
                "qty",
                "tags",
                "categories",
                "boards",
            }:
                continue
            if isinstance(child, dict):
                visit(child, inferred_name=str(key))
            elif isinstance(child, list):
                visit(child)

    visit(board_value)
    # Each JSON row is visited once. The inventory counts canonical names
    # across rows while preserving each printing and its tags on import.
    return entries


def parse_moxfield_json(data: dict[str, Any], *, source: str | None = None) -> DeckDefinition:
    deck_name = str(data.get("name") or data.get("deckName") or "Moxfield Deck")
    entries: list[DeckEntry] = []
    board_candidates: list[tuple[str, Any]] = []

    boards = data.get("boards")
    if isinstance(boards, dict):
        for board_name, board_value in boards.items():
            board_candidates.append((str(board_name).strip().casefold(), board_value))

    for key in (
        "mainboard",
        "commanders",
        "commander",
        "sideboard",
        "companions",
        "companion",
        "maybeboard",
        "stickers",
    ):
        if key in data:
            board_candidates.append((key, data[key]))

    aliases = {
        "commanders": "commander",
        "commander": "commander",
        "mainboard": "mainboard",
        "sideboard": "sideboard",
        "companions": "companion",
        "companion": "companion",
        "maybeboard": "maybeboard",
    }
    for raw_name, value in board_candidates:
        board_name = aliases.get(raw_name, raw_name)
        entries.extend(_extract_moxfield_board(value, board_name))

    # Some API versions wrap cards under a top-level deck object.
    if not entries:
        for wrapper in ("deck", "data"):
            nested = data.get(wrapper)
            if isinstance(nested, dict):
                try:
                    return parse_moxfield_json(nested, source=source)
                except DeckParseError:
                    pass

    if not entries:
        raise DeckParseError("Could not identify card boards in Moxfield JSON")
    commanders = unique_preserving_order(
        entry.name for entry in entries if entry.board == "commander"
    )
    return DeckDefinition(
        name=deck_name,
        entries=entries,
        commanders=commanders,
        source=source,
        metadata={
            key: data.get(key)
            for key in ("id", "publicId", "format", "createdAtUtc", "lastUpdatedAtUtc")
            if data.get(key) is not None
        },
    )


def extract_moxfield_id(value: str) -> str:
    candidate = value.strip()
    if MOXFIELD_ID_RE.fullmatch(candidate):
        return candidate

    parsed = urllib.parse.urlparse(candidate)
    if not parsed.scheme and candidate.casefold().startswith(("moxfield.com/", "www.moxfield.com/")):
        parsed = urllib.parse.urlparse("https://" + candidate)
    if parsed.scheme.casefold() not in {"http", "https"} or (parsed.hostname or "").casefold() not in MOXFIELD_HOSTS:
        raise ValueError(f"Expected a Moxfield deck URL or public id, got {value!r}")
    path_parts = [urllib.parse.unquote(part) for part in parsed.path.split("/") if part]
    if len(path_parts) < 2 or path_parts[0].casefold() != "decks":
        raise ValueError(f"Moxfield URL does not identify a deck: {value!r}")
    deck_id = path_parts[1]
    if not MOXFIELD_ID_RE.fullmatch(deck_id):
        raise ValueError(f"Invalid Moxfield public deck id in {value!r}")
    return deck_id


def is_moxfield_source(value: str) -> bool:
    try:
        extract_moxfield_id(value)
    except ValueError:
        return False
    return True


def fetch_moxfield_deck(
    url_or_id: str,
    *,
    cache_dir: str | Path | None = None,
    timeout: float = 30,
    force_refresh: bool = False,
) -> DeckDefinition:
    """
    Fetch a public Moxfield deck through its unofficial public endpoints.

    Moxfield does not publish a supported public deck API, so this function is
    deliberately defensive and caches successful responses. If Cloudflare or a
    future API change blocks access, export the deck as Plain Text and load the
    resulting file instead.
    """
    deck_id = extract_moxfield_id(url_or_id)
    source_url = f"https://www.moxfield.com/decks/{deck_id}"
    cache_path: Path | None = None
    if cache_dir is not None:
        cache_path = Path(cache_dir) / f"moxfield-{deck_id}.json"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        if cache_path.exists() and not force_refresh:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("kind") == "json":
                return parse_moxfield_json(cached["payload"], source=source_url)
            return parse_deck_text(
                str(cached["payload"]),
                name=str(cached.get("name") or f"Moxfield {deck_id}"),
                source=source_url,
            )

    endpoint_candidates = [
        # Current public-deck consumers prefer v3, with v2 and the older host
        # retained as compatibility fallbacks. These routes are unofficial.
        (f"https://api2.moxfield.com/v3/decks/all/{deck_id}", "json"),
        (f"https://api2.moxfield.com/v2/decks/all/{deck_id}", "json"),
        (f"https://api.moxfield.com/v2/decks/all/{deck_id}", "json"),
        (f"https://api2.moxfield.com/v2/decks/all/{deck_id}/export", "text"),
    ]
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            f"AppleWebKit/537.36 Chrome/126 Safari/537.36 quorune/{__version__}"
        ),
        "Accept": "application/json,text/plain;q=0.9,*/*;q=0.8",
        "Referer": source_url,
        "Origin": "https://www.moxfield.com",
    }
    budget = HttpsFetchBudget(timeout * len(endpoint_candidates))
    errors: list[str] = []
    for endpoint, expected in endpoint_candidates:
        try:
            budget.remaining()
            raw, content_type = _read_public_deck_export(
                endpoint, headers=headers, allowed_hosts=_MOXFIELD_API_HOSTS, timeout=timeout, budget=budget,
            )
        except (urllib.error.URLError, TimeoutError, _DeckExportError) as exc:
            errors.append(f"{endpoint}: {exc}")
            if isinstance(exc, HttpsFetchBudgetExpired):
                break
            continue
        try:
            if expected == "json" or "json" in content_type:
                payload = json.loads(raw)
                deck = parse_moxfield_json(payload, source=source_url)
                cache_payload = {"kind": "json", "payload": payload, "fetched_at": time.time()}
            else:
                # Some export endpoints return a JSON string containing text.
                try:
                    decoded = json.loads(raw)
                    if isinstance(decoded, str):
                        raw = decoded
                    elif isinstance(decoded, dict):
                        deck = parse_moxfield_json(decoded, source=source_url)
                        cache_payload = {
                            "kind": "json",
                            "payload": decoded,
                            "fetched_at": time.time(),
                        }
                        budget.remaining()
                        if cache_path:
                            _write_public_deck_cache(cache_path, cache_payload, budget)
                        deck.metadata["moxfield_endpoint"] = endpoint
                        return deck
                except json.JSONDecodeError:
                    pass
                deck = parse_deck_text(raw, name=f"Moxfield {deck_id}", source=source_url)
                cache_payload = {
                    "kind": "text",
                    "payload": raw,
                    "name": deck.name,
                    "fetched_at": time.time(),
                }
            budget.remaining()
            if cache_path:
                _write_public_deck_cache(cache_path, cache_payload, budget)
            deck.metadata["moxfield_endpoint"] = endpoint
            return deck
        except HttpsFetchBudgetExpired as exc:
            errors.append(f"{endpoint}: {exc}")
            break
        except (DeckParseError, json.JSONDecodeError) as exc:
            errors.append(f"{endpoint}: response could not be parsed ({exc})")

    raise MoxfieldFetchError(
        "Unable to fetch this public Moxfield deck. Moxfield's endpoints are "
        "unofficial and may be blocked. Use More → Export → Plain Text, save "
        "that text locally, and pass the file path instead. Attempts: "
        + " | ".join(errors)
    )


class DeckLoader:
    def __init__(
        self,
        card_db: CardDatabase,
        *,
        cache_dir: str | Path | None = None,
    ):
        self.card_db = card_db
        self.cache_dir = Path(cache_dir) if cache_dir else None

    def load(
        self,
        source: str | Path,
        *,
        commander: str | None = None,
        deck_name: str | None = None,
        force_refresh: bool = False,
    ) -> DeckDefinition:
        from .deck_imports import fetch_public_deck, public_deck_source

        source_str = str(source)
        if is_moxfield_source(source_str):
            deck = fetch_moxfield_deck(
                source_str,
                cache_dir=self.cache_dir,
                force_refresh=force_refresh,
            )
        elif public_deck_source(source_str):
            deck = fetch_public_deck(source_str, cache_dir=self.cache_dir, force_refresh=force_refresh)
        else:
            path = Path(source)
            if not path.exists():
                raise FileNotFoundError(path)
            raw = path.read_text(encoding="utf-8-sig")
            if path.suffix.casefold() == ".json":
                data = json.loads(raw)
                if isinstance(data, dict) and "entries" in data:
                    deck = DeckDefinition.from_dict(data)
                elif isinstance(data, dict):
                    deck = parse_moxfield_json(data, source=str(path))
                else:
                    raise DeckParseError("JSON deck files must contain an object")
            else:
                deck = parse_deck_text(
                    raw,
                    name=deck_name or path.stem,
                    commander=commander,
                    source=str(path),
                )
        if deck_name:
            deck.name = deck_name
        if commander and not deck.commanders:
            deck.commanders = [commander]
        self.resolve_names(deck)
        return deck

    def resolve_names(self, deck: DeckDefinition) -> None:
        """Canonicalize card names while keeping accessory tokens as listed."""
        unresolved: list[str] = []
        for entry in deck.entries:
            if entry.board == "tokens":
                continue
            try:
                card = self.card_db.lookup(entry.name)
            except KeyError:
                unresolved.append(entry.name)
                continue
            entry.name = card.name
        canonical_commanders: list[str] = []
        for name in deck.commanders:
            try:
                canonical_commanders.append(self.card_db.lookup(name).name)
            except KeyError:
                unresolved.append(name)
        deck.commanders = unique_preserving_order(canonical_commanders)
        if unresolved:
            raise DeckParseError(
                "The following names were not found in the local Scryfall data: "
                + ", ".join(unique_preserving_order(unresolved))
            )

    def validate_commander_deck(
        self,
        deck: DeckDefinition,
        *,
        expected_size: int = 100,
        require_commander: bool = True,
        check_color_identity: bool = True,
        check_legality: bool = True,
    ) -> list[str]:
        issues: list[str] = []
        if issue := deck.commander_format_issue():
            issues.append(issue)
        if any(entry.board == "sideboard" for entry in deck.entries):
            issues.append("Commander decks cannot use a sideboard")
        try:
            inventory = CommanderDeckInventory.resolve(self.card_db, deck)
        except ValueError as exc:
            return [*issues, str(exc)]
        counts, records = inventory.counts, inventory.records
        total = counts.total()
        try:
            commanders = inventory.commanders(required=require_commander)
        except ValueError as exc:
            issues.append(str(exc))
            commanders = ()

        constraints = CommanderDeckConstraints.from_commanders(commanders)
        if not constraints.permits_size(total, expected_size):
            issues.append(f"Deck contains {total} cards; expected {expected_size}")
        for name, count in sorted(counts.items()):
            if issue := constraints.copy_issue(records[name], count):
                issues.append(issue)

        if check_legality:
            issues.extend(
                issue["message"]
                for issue in self.commander_legality_issues(deck)
            )

        from .rules.commander_companion_roles import companion_starting_name_issue

        for entry in deck.entries:
            if entry.board == "companion":
                if issue := companion_starting_name_issue(self.card_db.lookup(entry.name), records.values()):
                    issues.append(issue)

        if check_color_identity and commanders:
            identity = sorted(constraints.colors)
            for entry in deck.entries:
                if entry.board == "companion" and not constraints.permits_identity(self.card_db.lookup(entry.name)):
                    issues.append(f"Color identity warning: companion {entry.name} is outside commander identity {identity}")
            for card in constraints.invalid_inclusions(records.values()):
                card_identity = constraints.required_colors(card)
                issues.append(
                    f"Color identity warning: {card.name} has {sorted(card_identity)}, "
                    f"outside commander identity {identity}"
                )
        return issues

    def commander_legality_issues(
        self,
        deck: DeckDefinition,
        *,
        as_of: date | None = None,
    ) -> list[dict[str, Any]]:
        """Return structured Commander-legality issues for an exact snapshot.

        A card that is present in the Oracle snapshot but has a future release
        date may be explicitly acknowledged as preview content. Banned,
        unknown, and already-released illegal cards remain non-overridable.
        """

        today = as_of or date.today()
        legality_entries = {
            (entry.name, entry.board)
            for entry in deck.entries
            if entry.board
            in {"mainboard", "commander", "companion", "sideboard"}
        }
        issues: list[dict[str, Any]] = []
        from .rules.commander_companion_roles import commander_companion_is_banned

        for name, board in sorted(legality_entries):
            card = self.card_db.lookup(name)
            if board == "companion" and commander_companion_is_banned(card.oracle_id):
                issues.append({
                    "code": "commander_companion_banned", "message": f"Commander legality: {name} is banned as a companion",
                    "card": name, "board": board, "legality": "banned", "released_at": card.released_at or None,
                })
                continue
            legality = str(
                card.legalities.get("commander") or "unknown"
            ).casefold()
            if legality == "legal":
                continue
            try:
                release_date = date.fromisoformat(card.released_at)
            except ValueError:
                release_date = None
            preview = (
                legality == "not_legal"
                and release_date is not None
                and release_date > today
            )
            issues.append(
                {
                    "code": (
                        "preview_not_yet_legal"
                        if preview
                        else "commander_illegal"
                    ),
                    "message": (
                        f"Commander legality: {name} is {legality} "
                        f"on the {board}"
                    ),
                    "card": name,
                    "board": board,
                    "legality": legality,
                    "released_at": card.released_at or None,
                    "confirmable": preview,
                }
            )
        return issues
