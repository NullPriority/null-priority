from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
import difflib
import hashlib
from itertools import product
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Iterable, Iterator, Sequence

from .card_printing import english_printing_aliases
from .carddb_builder import (
    _catalog_mana_value,
    _stored_card_raw,
    build_card_database,
)
from .carddb_models import (
    CardRecord,
    PhysicalLayout,
    PrintedCardFace,
    Ruling,
    SCHEMA_VERSION,
    _NONCARD_LAYOUTS,
    _NONCARD_LAYOUTS_JSON,
    _NONDECK_LAYOUTS_JSON,
    _PERMANENT_SPELL_TYPES,
    _SUPPLEMENTARY_LAYOUTS,
    _oracle_type_line,
    dungeon_card,
    library_uses_front,
    split_rules_fields,
    supplementary_card,
)
from .carddb_provenance import (
    CARD_SET_ARCHIVE,
    ExpansionSymbolReview,
    FrameDescription,
    OriginalExpansion,
    PrintingReference,
    _changed_oracle_text,
    _changed_rulings,
    _configured_oracle_pin,
    _oracle_projection_sha256,
    _original_expansions,
    _require_source_pin,
    _ruling_text,
    _verify_frame_batch,
    _verify_frame_review,
    _wording,
    file_sha256,
)
from .characteristic_read_frames import characteristic_card_row_cache
from .native_rules import native as _native
from .util import normalize_card_name, stable_json, truncate


def _image_prefix_bounds(oracle_id_or_prefix: str) -> tuple[tuple[str, str], ...]:
    prefix = oracle_id_or_prefix[:4]
    if len(prefix) < 4 or any(char not in "0123456789abcdefABCDEF-" for char in prefix):
        return ()
    cases = [(char.lower(), char.upper()) if char.isalpha() else (char,) for char in prefix]
    variants = ("".join(characters) for characters in product(*cases))
    return tuple((variant, variant[:-1] + chr(ord(variant[-1]) + 1)) for variant in variants)


def token_art_key(type_line: str, power: str | int | None, toughness: str | int | None,
                  colors: Sequence[str], keywords: Sequence[str]) -> str:
    shape = (type_line.removeprefix("Token "), str(power), str(toughness), sorted(colors),
             sorted({keyword.strip().casefold() for keyword in keywords if keyword.strip()}))
    return hashlib.sha256(stable_json(shape).encode()).hexdigest()[:24]


# Catalog-only printings. Casting still requires split_face_names (CR 709).
_NONLEGAL_MULTISPLITS = {
    "5db492f2-21c0-4eee-843a-509fa0d3a327": "Smelt // Herd // Saw",
    "a865ed92-d1aa-416a-b8cd-d4cef11b0fef": "There // They're // Their",
    "adfe1b07-dd82-4c39-a7a6-ded0b1c39761": "Who // What // When // Where // Why",
}


def _catalog_only_multisplit(card, faces) -> bool:
    expected = _NONLEGAL_MULTISPLITS.get(str(card.get("oracle_id")))
    legalities = card.get("legalities")
    return bool(expected and card.get("name") == expected
                and isinstance(legalities, dict) and "commander" in legalities
                and all(status == "not_legal" for status in legalities.values())
                and [face["name"] for face in faces] == expected.split(" // "))


def _combined_faces(card: dict[str, Any]) -> tuple[str, str, list[dict[str, Any]]]:
    faces = card.get("card_faces") or []
    if card.get("layout") == "split":
        if (not isinstance(faces, list)
                or any(not isinstance(face, dict)
                       or not isinstance(face.get("name"), str)
                       or not face["name"].strip() for face in faces)
                or (len(faces) != 2 and not _catalog_only_multisplit(card, faces))):
            raise ValueError("A split card requires two named faces")
        if "card_back_id" in card and card["card_back_id"] != "0aeebaf5-8c7d-4636-9e82-8c27447861f7":
            raise ValueError("A split card requires the normal Magic back")
    if not faces:
        return (
            str(card.get("mana_cost") or ""),
            str(card.get("oracle_text") or ""),
            [],
        )
    compact_faces: list[dict[str, Any]] = []
    mana_costs: list[str] = []
    texts: list[str] = []
    for face in faces:
        face_compact = {
            "name": face.get("name"),
            "mana_cost": face.get("mana_cost") or "",
            "type_line": _oracle_type_line(face.get("type_line") or ""),
            "oracle_text": face.get("oracle_text") or "",
            "power": face.get("power"),
            "toughness": face.get("toughness"),
            "loyalty": face.get("loyalty"),
            "defense": face.get("defense"),
        }
        # Never borrow whole-card identity, keywords or frame information.
        for field in ("colors", "color_indicator", "keywords"):
            if field in face:
                face_compact[field] = face[field]
        # Legacy split exports (including Fuse) serialize unknown colors
        # as []. Keep their cost fallback when importing those records.
        if "colors_explicit" in face:
            if type(face["colors_explicit"]) is not bool or (
                    face["colors_explicit"] and face.get("colors") != []):
                raise ValueError("Invalid explicit face colors")
        if face.get("colors") == [] and (
                card.get("layout") not in {"split", "prepare", "adventure"} or face.get("colors_explicit") is True):
            face_compact["colors_explicit"] = True
        compact_faces.append(face_compact)
        mana_costs.append(str(face_compact["mana_cost"]))
        text = str(face_compact["oracle_text"])
        if text:
            texts.append(f"{face_compact['name']}: {text}")
    return " // ".join(mana_costs), "\n//\n".join(texts), compact_faces


@dataclass(slots=True)
class _CatalogRead:
    row: sqlite3.Row
    fields: dict[str, Any] | None = None
    prepared_record: Any = None
    program_source: _CatalogProgramSource | None = None


@dataclass(frozen=True, slots=True)
class _CatalogProgramSource:
    oracle_id: str
    name: str
    layout: str
    oracle_text: str
    oracle_hash: str


@dataclass(slots=True)
class _CatalogReadEpoch:
    database: CardDatabase
    connection: sqlite3.Connection
    changes: int
    rows: dict[str, _CatalogRead] = field(default_factory=dict)
    rulings: dict[tuple[Any, str], str] = field(default_factory=dict)
    ruling_rows: dict[str, tuple[sqlite3.Row, ...]] = field(default_factory=dict)
    version: int | None = None
    invalidated: bool = False
    transaction_ended: bool = False
    battlefield_loaded: bool = False


def _frame_oracle_row_key(connection: sqlite3.Connection, oracle_id: str) -> tuple:
    return (connection, connection.total_changes, oracle_id)


_CATALOG_READ_EPOCH: ContextVar[_CatalogReadEpoch | None] = ContextVar(
    "quorune_catalog_read_epoch", default=None,
)


def catalog_read_epoch(database: CardDatabase, connection: sqlite3.Connection | None = None) -> _CatalogReadEpoch | None:
    epoch = _CATALOG_READ_EPOCH.get()
    if epoch is None or epoch.database is not database:
        return None
    connection = database.connection if connection is None else connection
    if epoch.connection is connection:
        if not connection.in_transaction:
            epoch.transaction_ended = True
        elif (not epoch.invalidated and connection.row_factory is sqlite3.Row
                and connection.total_changes == epoch.changes):
            return epoch
    # A later BEGIN or restored row factory cannot revive a lease after an
    # observed break. A caller's replacement transaction remains caller-owned.
    epoch.invalidated = True
    return None


def _reuse_catalog_rows(epoch: _CatalogReadEpoch) -> None:
    """Reuse only immutable SQL rows after an authoritative trust-version check."""
    conn = epoch.connection
    cache = epoch.database._thread_local
    previous = getattr(cache, "catalog_rows", None)
    cache.catalog_rows = None
    if previous is None or conn.text_factory is not str:
        return
    schema = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    if previous[0] != (conn, epoch.changes, epoch.version, schema):
        return
    # Decoded fields and prepared records never cross a transaction.
    for oid, row in previous[1].items():
        if oid not in epoch.rows:
            epoch.rows[oid] = _CatalogRead(row)
    for oid, rows in previous[2].items():
        epoch.ruling_rows.setdefault(oid, rows)


def _retain_catalog_rows(epoch: _CatalogReadEpoch) -> None:
    if (epoch.version is None or epoch.invalidated or epoch.transaction_ended
            or getattr(epoch.database._thread_local, "connection", None) is not epoch.connection
            or catalog_read_epoch(epoch.database) is not epoch):
        return
    db = epoch.database
    conn = epoch.connection
    if conn.text_factory is not str or len(epoch.rows) > 512:
        return
    schema = conn.execute("PRAGMA main.schema_version").fetchone()[0]
    key = (conn, epoch.changes, epoch.version, schema)
    db._thread_local.catalog_rows = key, {oid: record.row for oid, record in epoch.rows.items()}, dict(epoch.ruling_rows)


@contextmanager
def pinned_catalog_reads(database: CardDatabase | None) -> Iterator[None]:
    """Hold a read-only SQLite snapshot for one authoritative action."""
    if type(database) is not CardDatabase:
        yield
        return
    connection = database.connection
    if (type(connection) is not sqlite3.Connection or connection.in_transaction
            or connection.row_factory is not sqlite3.Row):
        # A nested read can already use the current epoch, but never owns an
        # existing transaction or the connection's caller-selected row factory.
        yield
        return
    query_only = bool(connection.execute("PRAGMA query_only").fetchone()[0])
    if not query_only:
        connection.execute("PRAGMA query_only = ON")
    try:
        connection.execute("BEGIN")
        epoch = _CatalogReadEpoch(database, connection, connection.total_changes)
        token = _CATALOG_READ_EPOCH.set(epoch)
        try:
            yield
            _retain_catalog_rows(epoch)
        finally:
            _CATALOG_READ_EPOCH.reset(token)
            if (not epoch.transaction_ended and getattr(database._thread_local, "connection", None) is connection
                    and connection.in_transaction):
                connection.execute("ROLLBACK")
    finally:
        if not query_only and getattr(database._thread_local, "connection", None) is connection:
            connection.execute("PRAGMA query_only = OFF")


class CardDatabase:
    def __init__(self, path: str | Path, *, expected_oracle_sha256: str | None = None):
        self._expected_oracle_sha256 = _configured_oracle_pin(Path(path), expected_oracle_sha256)
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(self.path)
        self._connections: list[sqlite3.Connection] = []
        self._connections_lock = threading.Lock()
        self._thread_local = threading.local()
        self._projection_prefix_ambiguity: dict[str, bool] = {}

    @property
    def connection(self) -> sqlite3.Connection:
        connection = getattr(self._thread_local, "connection", None)
        if connection is None:
            # CardDatabase is an immutable snapshot reader.  Give each worker
            # thread its own SQLite handle so durable persistence and derived
            # review work can run off the event loop without sharing cursors.
            connection = sqlite3.connect(self.path, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            try:
                self._check_snapshot(connection)
            except (sqlite3.Error, ValueError):
                connection.close()
                raise
            with self._connections_lock:
                self._connections.append(connection)
            self._thread_local.connection = connection
        else:
            self._check_snapshot(connection)
        return connection

    def _check_snapshot(self, connection: sqlite3.Connection) -> None:
        if self._expected_oracle_sha256 is None:
            return
        # data_version observes other writers, total_changes our handle.
        version = (connection, connection.total_changes,
                   connection.execute("PRAGMA data_version").fetchone()[0])
        if getattr(self._thread_local, "verified_version", None) == version:
            return
        metadata = dict(connection.execute(
            "SELECT key, value FROM metadata WHERE key IN ('oracle_source_sha256', 'oracle_projection_sha256', 'card_count')"
        ))
        _require_source_pin(metadata.get("oracle_source_sha256", ""), self._expected_oracle_sha256)
        count = connection.execute("SELECT COUNT(*) FROM cards").fetchone()[0]
        if not count or metadata.get("card_count") != str(count):
            raise ValueError("Incomplete pinned Oracle catalog")
        # Source pin and cardinality alone miss in-place edits to rules text.
        _require_source_pin(_oracle_projection_sha256(connection),
                            metadata.get("oracle_projection_sha256", ""))
        if not connection.in_transaction:
            self._thread_local.verified_version = version

    def pinned_reads(self):
        """Provide the adapter-owned snapshot to a scoped catalog reader."""
        return pinned_catalog_reads(self)

    def trust_cache_version(self) -> tuple | None:
        """Identify the catalog inputs of a current-source trust decision."""
        connection = self.connection
        if connection.row_factory is not sqlite3.Row:
            return None
        epoch = catalog_read_epoch(self, connection)
        if epoch is not None:
            if epoch.version is None:
                # Resolve BEGIN's deferred read before assigning a version.
                # SQLite's data_version then refers to the pinned snapshot.
                connection.execute("SELECT rootpage FROM sqlite_schema LIMIT 1").fetchone()
                epoch.version = connection.execute("PRAGMA data_version").fetchone()[0]
                _reuse_catalog_rows(epoch)
            return connection, epoch.changes, epoch.version
        if not connection.in_transaction:
            return connection, connection.total_changes, connection.execute("PRAGMA data_version").fetchone()[0]
        return None

    def _unpinned_rulings_cache_key(self, read, oracle_id: str) -> tuple | None:
        connection = self.connection
        if connection.in_transaction or connection.row_factory is not sqlite3.Row:
            return None
        # Check outside commits and local writes before reusing a ruling digest.
        version = connection.execute("PRAGMA data_version").fetchone()[0]
        return connection, connection.total_changes, version, read, oracle_id

    def close(self) -> None:
        with self._connections_lock:
            connections = tuple(self._connections)
            self._connections.clear()
        for connection in connections:
            connection.close()
        self._thread_local = threading.local()

    def __enter__(self) -> "CardDatabase":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def metadata(self) -> dict[str, str]:
        return {
            str(row["key"]): str(row["value"])
            for row in self.connection.execute("SELECT key, value FROM metadata")
        }

    @staticmethod
    def _row_to_card(row: sqlite3.Row, *, prepare_fields: bool = False) -> CardRecord | dict[str, Any]:
        build = dict if prepare_fields else CardRecord
        return build(
            oracle_id=str(row["oracle_id"]),
            name=str(row["name"]),
            mana_cost=str(row["mana_cost"]),
            mana_value=float(row["mana_value"]),
            type_line=str(row["type_line"]),
            oracle_text=str(row["oracle_text"]),
            power=row["power"],
            toughness=row["toughness"],
            loyalty=row["loyalty"],
            defense=row["defense"],
            colors=tuple(json.loads(row["colors_json"])),
            color_identity=tuple(json.loads(row["color_identity_json"])),
            keywords=tuple(json.loads(row["keywords_json"])),
            produced_mana=tuple(json.loads(row["produced_mana_json"])),
            layout=str(row["layout"]),
            released_at=str(row["released_at"]),
            legalities=dict(json.loads(row["legalities_json"])),
            faces=tuple(json.loads(row["faces_json"])),
            raw=dict(json.loads(row["raw_json"])),
        )

    def _oracle_row(self, oracle_id: str, *, _lease: _CatalogReadEpoch | None = None) -> sqlite3.Row | _CatalogRead:
        connection = self.connection if _lease is None else _lease.connection
        rows = None if _lease is None else _lease.rows
        key = oracle_id
        if _lease is None and type(oracle_id) is str:
            epoch = catalog_read_epoch(self, connection)
            if epoch is not None:
                rows = epoch.rows
            elif not connection.in_transaction and connection.row_factory is sqlite3.Row:
                rows = characteristic_card_row_cache(self)
                # Ordinary read frames still exclude obsolete handles and writes.
                if rows is not None:
                    key = _frame_oracle_row_key(connection, oracle_id)
        row = rows.get(key) if rows is not None else None
        if row is None:
            row = connection.execute(
                "SELECT * FROM cards WHERE oracle_id = ?", (oracle_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Unknown oracle_id: {oracle_id}")
            if rows is not None:
                row = rows[key] = _CatalogRead(row)
        return row

    def prepare_battlefield_rows(self, cards, card_type) -> None:
        """Warm raw printing rows under the existing catalog read lease."""
        collect = getattr(_native, "uncached_battlefield_catalog_ids", None)
        if (collect is None or type(self) is not CardDatabase or type(cards) is not dict
                or card_type.__getattribute__ is not object.__getattribute__
                or CardDatabase._oracle_row is not _STOCK_CATALOG_ROW
                or CardDatabase._oracle_row.__code__ is not _STOCK_CATALOG_ROW_CODE
                or "_oracle_row" in self.__dict__):
            return
        epoch = catalog_read_epoch(self)
        if epoch is None or epoch.battlefield_loaded:
            return
        epoch.battlefield_loaded = True
        missing = collect(cards, card_type, epoch.rows)
        if len(missing) < 4:
            return
        placeholders = ", ".join("?" for _ in missing)
        rows = epoch.connection.execute(
            f"SELECT * FROM cards WHERE oracle_id IN ({placeholders})", missing,
        )
        for row in rows:
            epoch.rows[row["oracle_id"]] = _CatalogRead(row)

    def require_oracle_id(self, oracle_id: str) -> None:
        """Raise KeyError if the pinned card row does not exist."""
        self._oracle_row(oracle_id)

    def by_oracle_id(self, oracle_id: str) -> CardRecord:
        row = self._oracle_row(oracle_id)
        if not isinstance(row, _CatalogRead):
            return self._row_to_card(row)
        if type(self) is not CardDatabase or "_row_to_card" in self.__dict__:
            return self._row_to_card(row.row)
        fields = self._catalog_row_fields(row)
        if row.prepared_record is None and (prepare := getattr(_native, "prepare_catalog_record", None)) is not None:
            row.prepared_record = prepare(fields)
        if row.prepared_record is not None:
            return row.prepared_record.materialize(CardRecord, deepcopy)
        return _native.materialize_catalog_record(fields, CardRecord, deepcopy)

    def _catalog_row_fields(self, row: _CatalogRead) -> dict[str, Any]:
        if row.fields is None:
            row.fields = self._row_to_card(row.row, prepare_fields=True)
        return row.fields

    def _catalog_program_source(self, oracle_id: str) -> _CatalogProgramSource | None:
        """Read the source validation uses from an already owned catalog row."""
        if (type(self) is not CardDatabase or type(oracle_id) is not str
                or CardRecord is not _STOCK_CARD_RECORD):
            return None
        for name, reader, code in _STOCK_CATALOG_PROGRAM_READERS:
            current = getattr(CardDatabase, name)
            if name in self.__dict__ or current is not reader or current.__code__ is not code:
                return None
        lease = catalog_read_epoch(self)
        if lease is None:
            rows = characteristic_card_row_cache(self, create=False)
            if (rows is None or CardDatabase.connection is not _STOCK_CATALOG_CONNECTION
                    or CardDatabase.connection.fget.__code__ is not _STOCK_CATALOG_CONNECTION_CODE):
                return None
            connection = self.connection
            if (type(connection) is not sqlite3.Connection or connection.in_transaction
                    or connection.row_factory is not sqlite3.Row):
                return None
            # Reuse only decoded frame rows. A first read or an invalidated row
            # still goes through the normal record reader and its error path.
            row = rows.get(_frame_oracle_row_key(connection, oracle_id))
            if type(row) is not _CatalogRead or row.fields is None:
                return None
        else:
            row = self._oracle_row(oracle_id, _lease=lease)
        if row.program_source is None:
            # Decode all columns once as for a full record. Narrow reads must
            # still see a malformed row without exposing its nested containers.
            fields = self._catalog_row_fields(row)
            oracle_text = fields["oracle_text"]
            row.program_source = _CatalogProgramSource(
                fields["oracle_id"], fields["name"], fields["layout"], oracle_text,
                hashlib.sha256(oracle_text.encode("utf-8")).hexdigest(),
            )
        return row.program_source

    def ambiguous_projection_prefixes(self, prefixes: set[str]) -> set[str]:
        """Find short definition collisions with bounded seeks on the catalog key."""
        cached = self._projection_prefix_ambiguity
        ambiguous = set()
        for prefix in prefixes:
            collision = cached.get(prefix)
            if collision is None:
                row = self.connection.execute(
                    "SELECT oracle_id FROM cards WHERE oracle_id >= ? ORDER BY oracle_id LIMIT 1 OFFSET 1",
                    (prefix,),
                ).fetchone()
                collision = row is not None and row[0][:8] == prefix
                if len(cached) < 1024:
                    cached[prefix] = collision
            if collision:
                ambiguous.add(prefix)
        return ambiguous

    def image_uris(self, oracle_id_or_prefix: str) -> tuple[dict[str, Any], ...]:
        """Return Scryfall CDN image references captured by the bulk import.

        Prefixes are accepted because projected clients receive an eight-character
        Oracle identifier. Ambiguous prefixes and databases created before schema
        version 2 fail closed instead of selecting the wrong art.
        """

        prefix_pattern = f"{oracle_id_or_prefix}%"
        bounds = _image_prefix_bounds(oracle_id_or_prefix)
        cte = ""
        source = "card_images"
        condition = "oracle_id LIKE ?"
        parameters = (prefix_pattern,)
        if bounds:
            # SQLite's case-insensitive LIKE cannot seek the existing binary
            # index. Seek the possible ASCII prefix ranges, then apply LIKE
            # to retain the same matching and ambiguity behavior.
            ranges = ", ".join("(?, ?)" for _ in bounds)
            cte = f"WITH prefixes(first, past_last) AS (VALUES {ranges})"
            source = "prefixes CROSS JOIN card_images"
            condition = f"oracle_id >= first AND oracle_id < past_last AND {condition}"
            parameters = (*(bound for pair in bounds for bound in pair), prefix_pattern)
        try:
            rows = self.connection.execute(
                f"""
                {cte}
                SELECT oracle_id, face_index, small_uri, normal_uri, large_uri,
                       png_uri, art_crop_uri
                FROM {source}
                WHERE {condition}
                ORDER BY oracle_id, face_index
                """,
                parameters,
            ).fetchall()
        except sqlite3.OperationalError:
            return ()
        oracle_ids = {str(row["oracle_id"]) for row in rows}
        if len(oracle_ids) > 1:
            raise KeyError(f"Ambiguous oracle_id prefix: {oracle_id_or_prefix}")
        return tuple(
            {
                "oracle_id": str(row["oracle_id"]),
                "face_index": int(row["face_index"]),
                "small": row["small_uri"],
                "normal": row["normal_uri"],
                "large": row["large_uri"],
                "png": row["png_uri"],
                "art_crop": row["art_crop_uri"],
            }
            for row in rows
        )

    def default_token_image(self, name: str, size: str, *, art_key: str | None = None) -> dict[str, Any] | None:
        """Find same-named pinned token art, optionally matching a creation shape."""
        normalized = normalize_card_name(name)
        without_suffix = normalized.removesuffix(" token")
        if not normalized or size not in {"small", "normal", "large", "png", "art_crop"}:
            return None
        try:
            rows = self.connection.execute(
                """
                SELECT c.layout, c.faces_json, c.type_line, c.power, c.toughness,
                       c.colors_json, c.keywords_json, a.normalized_alias, i.*
                FROM aliases a
                JOIN cards c ON c.oracle_id = a.oracle_id
                JOIN card_images i ON i.oracle_id = c.oracle_id
                WHERE a.normalized_alias IN (?, ?) AND c.layout IN ('token', 'double_faced_token')
                ORDER BY (a.normalized_alias = ?) DESC, c.released_at DESC, c.oracle_id, i.face_index
                """,
                (normalized, without_suffix, normalized),
            )
            for row in rows:
                uri = row[f"{size}_uri"]
                if not uri:
                    continue
                face = row["face_index"]
                if art_key is not None:
                    if row["layout"] != "token":
                        continue
                    if token_art_key(row["type_line"], row["power"], row["toughness"],
                                     json.loads(row["colors_json"]), json.loads(row["keywords_json"])) != art_key:
                        continue
                if row["layout"] == "double_faced_token":
                    faces = json.loads(row["faces_json"])
                    if face >= len(faces) or normalize_card_name(faces[face].get("name") or "") != row["normalized_alias"]:
                        continue
                return {"oracle_id": str(row["oracle_id"]), "face_index": face, size: uri}
        except sqlite3.OperationalError:
            return None
        return None

    def iter_cards(
        self,
        *,
        commander_legal_only: bool = False,
        limit: int | None = None,
    ) -> Iterable[CardRecord]:
        """Iterate the pinned Oracle corpus without loading it all in memory."""

        query = "SELECT * FROM cards ORDER BY oracle_id"
        parameters: tuple[Any, ...] = ()
        if commander_legal_only:
            query = (
                "SELECT * FROM cards "
                "WHERE json_extract(legalities_json, '$.commander') = 'legal' "
                "ORDER BY oracle_id"
            )
        if limit is not None:
            if int(limit) < 0:
                raise ValueError("limit must be nonnegative")
            query += " LIMIT ?"
            parameters = (int(limit),)
        cursor = self.connection.execute(query, parameters)
        for row in cursor:
            yield self._row_to_card(row)

    def lookup(
        self,
        name: str,
        *,
        fuzzy: bool = True,
        nameable_only: bool = False,
        prefer_deck_cards: bool = True,
    ) -> CardRecord:
        """Resolve an alias using starting-deck card precedence by default.

        In-game name choices and older rules lookups use the existing alias
        order. The fuzzy flag enables suggestions on a miss.
        """
        if nameable_only and "//" in name:
            raise KeyError("Choose a single Oracle name")
        normalized = normalize_card_name(name)
        # The compact catalog omits printing flags for playtest variants. Among
        # equally strong card aliases, recognize formats collectively, including
        # bans and restrictions. The caller validates the submitted format.
        row = self.connection.execute(
            """
            SELECT c.*
            FROM aliases a
            JOIN cards c ON c.oracle_id = a.oracle_id
            WHERE a.normalized_alias = :name
              AND (:nameable_only = 0 OR c.layout NOT IN (SELECT value FROM json_each(:noncards)))
            ORDER BY CASE WHEN :prefer_deck_cards THEN c.layout IN (
                         SELECT value FROM json_each(:nondeck)
                     ) END,
                     (c.layout = 'art_series') ASC,
                     a.priority DESC,
                     CASE WHEN :prefer_deck_cards THEN EXISTS (
                         SELECT 1 FROM json_each(c.legalities_json)
                         WHERE value IN ('legal', 'banned', 'restricted')
                     ) END DESC,
                     c.released_at DESC,
                     c.oracle_id
            LIMIT 1
            """,
            {
                "name": normalized,
                "noncards": _NONCARD_LAYOUTS_JSON,
                "nondeck": _NONDECK_LAYOUTS_JSON,
                "nameable_only": int(nameable_only),
                "prefer_deck_cards": int(prefer_deck_cards and not nameable_only),
            },
        ).fetchone()
        alternate = english_printing_aliases().get(normalized)
        if alternate is not None:
            oid, canonical, _ = alternate
            if self.connection.execute(
                "SELECT 1 FROM aliases WHERE normalized_alias = ? AND oracle_id != ? LIMIT 1",
                (normalized, oid),
            ).fetchone() is not None:
                raise KeyError(f"Ambiguous English printing name: {name}")
            card = self.by_oracle_id(oid)
            if card.name != canonical or card.layout in _NONCARD_LAYOUTS:
                raise KeyError(f"Stale English printing name: {name}")
            return card
        if row is not None:
            return self._row_to_card(row)
        if not fuzzy:
            raise KeyError(f"Card not found: {name}")
        suggestions = self.suggest(name, limit=8)
        if suggestions:
            raise KeyError(f"Card not found: {name}. Suggestions: {', '.join(suggestions)}")
        raise KeyError(f"Card not found: {name}")

    def _printing_matches(self, needle: str):
        for key, (_, _, spelling) in english_printing_aliases().items():
            if needle in key:
                try:
                    card = self.lookup(spelling, fuzzy=False)
                except KeyError:
                    continue
                yield key, spelling, card

    def suggest(self, name: str, *, limit: int = 8) -> list[str]:
        normalized = normalize_card_name(name)
        prefix = normalized[: max(2, min(8, len(normalized)))] + "%"
        rows = self.connection.execute(
            """
            SELECT DISTINCT alias, normalized_alias
            FROM aliases
            WHERE normalized_alias LIKE ?
            ORDER BY priority DESC, alias
            LIMIT 100
            """,
            (prefix,),
        ).fetchall()
        candidates = {str(row["normalized_alias"]): str(row["alias"]) for row in rows}
        if len(candidates) < 10:
            extra = self.connection.execute(
                "SELECT DISTINCT alias, normalized_alias FROM aliases LIMIT 50000"
            ).fetchall()
            for row in extra:
                candidates.setdefault(str(row["normalized_alias"]), str(row["alias"]))
        for key, spelling, _ in self._printing_matches(normalized[:4]):
            candidates.setdefault(key, spelling)
        matches = difflib.get_close_matches(normalized, candidates.keys(), n=limit, cutoff=0.45)
        return [candidates[match] for match in matches]

    def search_card_names(self, query: str, *, limit: int = 16) -> list[CardRecord]:
        """Find distinct Oracle cards by canonical name or face alias."""
        name = normalize_card_name(query)
        if not name:
            return []
        rows = self.connection.execute(
            """
            WITH matching AS (
                SELECT oracle_id, MIN(CASE
                    WHEN normalized_alias = ? THEN 0
                    WHEN instr(normalized_alias, ?) = 1 THEN 1
                    ELSE 2 END) AS relevance
                FROM aliases
                WHERE instr(normalized_alias, ?) > 0
                GROUP BY oracle_id
            )
            SELECT c.*, m.relevance
            FROM matching m JOIN cards c ON c.oracle_id = m.oracle_id
            WHERE c.layout NOT IN (SELECT value FROM json_each(?))
            ORDER BY m.relevance, c.normalized_name, c.oracle_id
            LIMIT ?
            """,
            (name, name, name, _NONCARD_LAYOUTS_JSON, limit),
        ).fetchall()
        ranked = {row["oracle_id"]: (row["relevance"], self._row_to_card(row)) for row in rows}
        for key, _, card in self._printing_matches(name):
            score = 0 if key == name else 1 if key.startswith(name) else 2
            if card.oracle_id not in ranked or score < ranked[card.oracle_id][0]:
                ranked[card.oracle_id] = (score, card)
        ordered = sorted(ranked.values(), key=lambda pair: (
            pair[0], normalize_card_name(pair[1].name), pair[1].oracle_id))
        return [card for _, card in ordered[:None if limit < 0 else limit]]

    def rulings(self, card_or_oracle_id: str | CardRecord) -> list[Ruling]:
        oracle_id = (
            card_or_oracle_id.oracle_id
            if isinstance(card_or_oracle_id, CardRecord)
            else card_or_oracle_id
        )
        connection = self.connection
        epoch = catalog_read_epoch(self, connection) if type(self) is CardDatabase and type(oracle_id) is str else None
        rows = epoch.ruling_rows.get(oracle_id) if epoch is not None else None
        if rows is None and epoch is not None:
            rows = self._batch_pinned_rulings(epoch, oracle_id)
        if rows is None:
            rows = connection.execute(
                """
                SELECT oracle_id, published_at, source, comment
                FROM rulings
                WHERE oracle_id = ?
                ORDER BY published_at, id
                """,
                (oracle_id,),
            ).fetchall()
            if epoch is not None and len(epoch.ruling_rows) < 512:
                epoch.ruling_rows[oracle_id] = tuple(rows)
        return [
            Ruling(
                oracle_id=str(row["oracle_id"]),
                published_at=str(row["published_at"]),
                source=str(row["source"]),
                comment=str(row["comment"]),
            )
            for row in rows
        ]

    @staticmethod
    def _batch_pinned_rulings(epoch: _CatalogReadEpoch, requested: str) -> tuple[sqlite3.Row, ...] | None:
        """Warm ruling rows for already selected catalog cards in the same read transaction."""
        capacity = 512 - len(epoch.ruling_rows)
        if requested not in epoch.rows or capacity < 4:
            return None
        missing = [requested, *(key for key in epoch.rows if key != requested and key not in epoch.ruling_rows)][:capacity]
        if len(missing) < 4:
            return None
        grouped: dict[str, list[sqlite3.Row]] = {key: [] for key in missing}
        placeholders = ", ".join("?" for _ in missing)
        for row in epoch.connection.execute(
            f"SELECT oracle_id, published_at, source, comment FROM rulings WHERE oracle_id IN ({placeholders}) "
            "ORDER BY oracle_id, published_at, id", missing,
        ):
            grouped[row["oracle_id"]].append(row)
        epoch.ruling_rows.update((key, tuple(rows)) for key, rows in grouped.items())
        return epoch.ruling_rows[requested]

    def search(
        self,
        query: str,
        *,
        limit: int = 20,
        oracle_text: bool = True,
    ) -> list[CardRecord]:
        metadata = self.metadata()
        rows: Sequence[sqlite3.Row]
        if metadata.get("fts_enabled") == "1":
            try:
                rows = self.connection.execute(
                    """
                    SELECT c.*
                    FROM cards_fts f
                    JOIN cards c ON c.oracle_id = f.oracle_id
                    WHERE cards_fts MATCH ?
                    LIMIT ?
                    """,
                    (query, limit),
                ).fetchall()
                return [self._row_to_card(row) for row in rows]
            except sqlite3.OperationalError:
                pass
        term = f"%{query}%"
        if oracle_text:
            rows = self.connection.execute(
                "SELECT * FROM cards WHERE name LIKE ? OR oracle_text LIKE ? LIMIT ?",
                (term, term, limit),
            ).fetchall()
        else:
            rows = self.connection.execute(
                "SELECT * FROM cards WHERE name LIKE ? LIMIT ?", (term, limit)
            ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def source_text_changes(
        self, earlier: CardDatabase, oracle_id: str, *, rulings: bool,
    ) -> list[dict[str, Any]]:
        """Return changed source excerpts for card-data review."""
        if rulings:
            return _changed_rulings(earlier.rulings(oracle_id), self.rulings(oracle_id))
        return _changed_oracle_text(
            earlier.by_oracle_id(oracle_id).oracle_text, self.by_oracle_id(oracle_id).oracle_text,
        )

    def rules_digest(
        self,
        names: Iterable[str],
        *,
        include_rulings: bool = True,
        max_rulings_per_card: int | None = None,
        format: str = "markdown",
    ) -> str | list[dict[str, Any]]:
        payload: list[dict[str, Any]] = []
        seen: set[str] = set()
        for name in names:
            card = self.lookup(name)
            if card.oracle_id in seen:
                continue
            seen.add(card.oracle_id)
            rulings = self.rulings(card) if include_rulings else []
            if max_rulings_per_card is not None:
                rulings = rulings[-max_rulings_per_card:]
            originals = _original_expansions(card)
            payload.append(
                {
                    "name": card.name,
                    "oracle_id": card.oracle_id,
                    "mana_cost": card.mana_cost,
                    "mana_value": card.mana_value,
                    "type_line": card.type_line,
                    "oracle_text": card.oracle_text,
                    "power": card.power,
                    "toughness": card.toughness,
                    "loyalty": card.loyalty,
                    "keywords": list(card.keywords),
                    "produced_mana": list(card.produced_mana),
                    "faces": list(card.faces),
                    "original_expansions_206_3": originals,
                    **({"card_set_archive_206_5": CARD_SET_ARCHIVE} if originals else {}),
                    "rulings": [
                        {
                            "published_at": ruling.published_at,
                            "source": ruling.source,
                            "comment": ruling.comment,
                        }
                        for ruling in rulings
                    ],
                }
            )
        if format == "json":
            return payload
        if format != "markdown":
            raise ValueError("format must be 'markdown' or 'json'")
        sections: list[str] = []
        for item in payload:
            heading = f"### {item['name']}"
            line = f"{item['mana_cost']} — {item['type_line']} — MV {item['mana_value']:g}"
            stats = []
            if item["power"] is not None or item["toughness"] is not None:
                stats.append(f"P/T {item['power']}/{item['toughness']}")
            if item["loyalty"] is not None:
                stats.append(f"Loyalty {item['loyalty']}")
            if item["keywords"]:
                stats.append("Keywords: " + ", ".join(item["keywords"]))
            body = item["oracle_text"] or "(No Oracle text.)"
            section = [heading, line]
            if stats:
                section.append("; ".join(stats))
            section.append(body)
            if item["original_expansions_206_3"]:
                expansions = ", ".join(code.replace("_", " ").title()
                                       for code in item["original_expansions_206_3"])
                section.append(f"Original names under CR 206.3 in {expansions} "
                               f"([Card Set Archive]({item['card_set_archive_206_5']}))")
            if item["rulings"]:
                section.append("Rulings:")
                for ruling in item["rulings"]:
                    section.append(
                        f"- {ruling['published_at']} [{ruling['source']}]: {ruling['comment']}"
                    )
            sections.append("\n\n".join(section))
        return "\n\n".join(sections)

    def compact_brief(self, name: str, *, max_text: int = 280) -> dict[str, Any]:
        card = self.lookup(name)
        return {
            "name": card.name,
            "mana_cost": card.mana_cost,
            "mana_value": card.mana_value,
            "type_line": card.type_line,
            "oracle_text": truncate(card.oracle_text, max_text),
            "power_toughness": (
                f"{card.power}/{card.toughness}"
                if card.power is not None or card.toughness is not None
                else None
            ),
            "keywords": list(card.keywords),
            "produced_mana": list(card.produced_mana),
        }


_STOCK_CARD_RECORD = CardRecord
_STOCK_CATALOG_ROW = CardDatabase._oracle_row
_STOCK_CATALOG_ROW_CODE = _STOCK_CATALOG_ROW.__code__
_STOCK_CATALOG_CONNECTION = CardDatabase.connection
_STOCK_CATALOG_CONNECTION_CODE = CardDatabase.connection.fget.__code__
_STOCK_CATALOG_PROGRAM_READERS = tuple(
    (name, reader, reader.__code__)
    for name in ("by_oracle_id", "_oracle_row", "_row_to_card", "_catalog_row_fields", "rulings")
    for reader in (getattr(CardDatabase, name),)
)

__all__ = [
    "CARD_SET_ARCHIVE",
    "CardDatabase",
    "CardRecord",
    "ExpansionSymbolReview",
    "FrameDescription",
    "OriginalExpansion",
    "PhysicalLayout",
    "PrintedCardFace",
    "PrintingReference",
    "Ruling",
    "SCHEMA_VERSION",
    "_CatalogProgramSource",
    "_NONCARD_LAYOUTS",
    "_NONCARD_LAYOUTS_JSON",
    "_NONDECK_LAYOUTS_JSON",
    "_NONLEGAL_MULTISPLITS",
    "_PERMANENT_SPELL_TYPES",
    "_SUPPLEMENTARY_LAYOUTS",
    "_catalog_mana_value",
    "_catalog_only_multisplit",
    "_changed_oracle_text",
    "_changed_rulings",
    "_combined_faces",
    "_configured_oracle_pin",
    "_oracle_projection_sha256",
    "_oracle_type_line",
    "_original_expansions",
    "_require_source_pin",
    "_ruling_text",
    "_stored_card_raw",
    "_verify_frame_batch",
    "_verify_frame_review",
    "_wording",
    "build_card_database",
    "catalog_read_epoch",
    "dungeon_card",
    "file_sha256",
    "library_uses_front",
    "pinned_catalog_reads",
    "split_rules_fields",
    "supplementary_card",
    "token_art_key",
]
