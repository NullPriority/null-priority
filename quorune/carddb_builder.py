"""SQLite card catalog builder decomposed into cohesive phase helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from typing import Any

from .carddb_models import SCHEMA_VERSION, _oracle_type_line, split_rules_fields
from .carddb_provenance import (
    FrameDescription,
    _configured_oracle_pin,
    _oracle_projection_sha256,
    _require_source_pin,
    _verify_frame_batch,
    file_sha256,
)
from .util import iter_jsonl, normalize_card_name, stable_json

_CARD_SCHEMA_SQL = """
    CREATE TABLE metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );

    CREATE TABLE cards (
        oracle_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        normalized_name TEXT NOT NULL,
        mana_cost TEXT NOT NULL,
        mana_value REAL NOT NULL,
        type_line TEXT NOT NULL,
        oracle_text TEXT NOT NULL,
        power TEXT,
        toughness TEXT,
        loyalty TEXT,
        defense TEXT,
        colors_json TEXT NOT NULL,
        color_identity_json TEXT NOT NULL,
        keywords_json TEXT NOT NULL,
        produced_mana_json TEXT NOT NULL,
        layout TEXT NOT NULL,
        released_at TEXT NOT NULL,
        legalities_json TEXT NOT NULL,
        faces_json TEXT NOT NULL,
        raw_json TEXT NOT NULL
    );

    CREATE TABLE aliases (
        normalized_alias TEXT NOT NULL,
        alias TEXT NOT NULL,
        oracle_id TEXT NOT NULL,
        priority INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (normalized_alias, oracle_id),
        FOREIGN KEY (oracle_id) REFERENCES cards(oracle_id)
    );

    CREATE TABLE rulings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        oracle_id TEXT NOT NULL,
        published_at TEXT NOT NULL,
        source TEXT NOT NULL,
        comment TEXT NOT NULL
    );

    CREATE TABLE card_images (
        oracle_id TEXT NOT NULL,
        face_index INTEGER NOT NULL DEFAULT 0,
        small_uri TEXT,
        normal_uri TEXT,
        large_uri TEXT,
        png_uri TEXT,
        art_crop_uri TEXT,
        PRIMARY KEY (oracle_id, face_index),
        FOREIGN KEY (oracle_id) REFERENCES cards(oracle_id)
    );

    CREATE INDEX idx_cards_normalized_name ON cards(normalized_name);
    CREATE INDEX idx_aliases_normalized_alias ON aliases(normalized_alias);
    CREATE INDEX idx_aliases_oracle_id ON aliases(oracle_id);
    CREATE INDEX idx_rulings_oracle_id ON rulings(oracle_id, published_at);
"""


def _stored_card_raw(card: Mapping[str, Any], include_raw: bool) -> dict[str, Any]:
    if include_raw:
        return dict(card)
    meld = card.get("layout") == "meld"
    parts = []
    for part in card.get("all_parts") or ():
        if part.get("component") == "token":
            parts.append(part)
        elif meld:
            # Preserve identity and ambiguous matches for OracleNameIndex to validate.
            parts.append({key: part[key] for key in ("id", "name", "component") if key in part})
    stored = {"all_parts": parts} if parts else {}
    if meld and "id" in card:
        stored["id"] = card["id"]
    # CR 712.2. The release date alone cannot distinguish legacy marks.
    if card.get("layout") == "transform" and isinstance(card.get("set"), str) and card["set"]:
        stored["set"] = card["set"]
    return stored


def _catalog_mana_value(card: Mapping[str, Any], *, has_faces: bool) -> float:
    """Resolve one printed cost only when the catalog omits its total."""
    from .rules.face_characteristic_values import printed_face_mana_value

    if not has_faces or card.get("cmc") is not None:
        return printed_face_mana_value(card)
    if card.get("layout") == "split" and len(card.get("card_faces") or ()) == 2:
        return sum(printed_face_mana_value(face) for face in card["card_faces"])
    # Combined costs require layout-specific projection.
    return 0.0


def _create_catalog_schema(
    connection: sqlite3.Connection,
    oracle_cards_path: Path,
    rulings_path: Path,
    include_raw: bool,
) -> None:
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA temp_store=MEMORY")
    connection.executescript(_CARD_SCHEMA_SQL)
    connection.executemany(
        "INSERT INTO metadata(key, value) VALUES (?, ?)",
        [
            ("schema_version", str(SCHEMA_VERSION)),
            ("oracle_source", str(oracle_cards_path)),
            ("rulings_source", str(rulings_path)),
            ("rulings_source_sha256", file_sha256(rulings_path)),
            ("include_raw", "1" if include_raw else "0"),
        ],
    )


def _resolve_card_colors(card: dict[str, Any], faces: list[dict[str, Any]]) -> Any:
    colors = card.get("colors")
    if colors is None and card.get("layout") == "split" and len(faces) == 2:
        from .rules.face_characteristic_values import printed_face_colors

        combined = {color for face in faces for color in printed_face_colors(face)}
        return [color for color in "WUBRG" if color in combined]
    if not faces and (colors is None or card.get("color_indicator") is not None):
        from .rules.face_characteristic_values import printed_face_colors

        # A single face has no separate faces_json entry to resolve later.
        return printed_face_colors(dict(card, colors_explicit=colors == []))
    return colors


def _prepare_card_entries(
    card: dict[str, Any],
    include_raw: bool,
    connection: sqlite3.Connection,
    combine_faces: Callable[[dict[str, Any]], tuple[str, str, list[dict[str, Any]]]],
) -> tuple[tuple[Any, ...], list[tuple[str, str, str, int]], list[tuple[Any, ...]]] | None:
    oracle_id = str(card.get("oracle_id") or "")
    name = str(card.get("name") or "")
    if not oracle_id or not name:
        return None
    mana_cost, oracle_text, faces = combine_faces(card)
    colors = _resolve_card_colors(card, faces)
    type_line = _oracle_type_line(str(card.get("type_line") or ""))
    if card.get("layout") == "split":
        type_line, oracle_text = split_rules_fields(faces, type_line, oracle_text)
    elif not type_line and faces:
        type_line = " // ".join(str(face.get("type_line") or "") for face in faces)
    if "Kindred" in type_line or any("Kindred" in face["type_line"] for face in faces):
        from .cast_timing import unpaired_kindred
        from .characteristic_evaluation import type_parts

        # Validate CR 300.2 card types only so not_legal playtest Kindred Planes
        # with unrecognized planar subtypes still index cleanly.
        if any(
            unpaired_kindred(type_parts(line.split("\u2014", 1)[0].split(" - ", 1)[0])[0])
            for field in (type_line, *(face["type_line"] for face in faces))
            for line in field.split("//")
        ):
            connection.close()
            raise ValueError(f"{name} requires another card type alongside Kindred")

    card_row = (
        oracle_id,
        name,
        normalize_card_name(name),
        mana_cost,
        _catalog_mana_value(card, has_faces=bool(faces)),
        type_line,
        oracle_text,
        card.get("power"),
        card.get("toughness"),
        card.get("loyalty"),
        card.get("defense"),
        stable_json(colors if colors is not None else []),
        stable_json(card.get("color_identity") or []),
        stable_json(card.get("keywords") or []),
        stable_json(card.get("produced_mana") or []),
        str(card.get("layout") or "normal"),
        str(card.get("released_at") or ""),
        stable_json(card.get("legalities") or {}),
        stable_json(faces),
        stable_json(_stored_card_raw(card, include_raw)),
    )
    aliases: list[tuple[str, str, str, int]] = [(normalize_card_name(name), name, oracle_id, 100)]
    if " // " in name:
        for face_name in name.split(" // "):
            aliases.append((normalize_card_name(face_name), face_name, oracle_id, 80))
    for face in faces:
        face_name = str(face.get("name") or "")
        if face_name:
            aliases.append((normalize_card_name(face_name), face_name, oracle_id, 90))
    raw_faces = card.get("card_faces") or []
    raw_image_sets = [
        face.get("image_uris") or {}
        for face in raw_faces
        if isinstance(face, dict) and face.get("image_uris")
    ]
    if not raw_image_sets and card.get("image_uris"):
        raw_image_sets = [card.get("image_uris") or {}]
    images = [
        (
            oracle_id,
            face_index,
            image_uris.get("small"),
            image_uris.get("normal"),
            image_uris.get("large"),
            image_uris.get("png"),
            image_uris.get("art_crop"),
        )
        for face_index, image_uris in enumerate(raw_image_sets)
    ]
    return card_row, aliases, images


def _flush_card_batch(
    connection: sqlite3.Connection,
    card_rows: list[tuple[Any, ...]],
    alias_rows: list[tuple[str, str, str, int]],
    image_rows: list[tuple[Any, ...]],
) -> tuple[int, int]:
    if not card_rows:
        return 0, 0
    connection.executemany(
        """
        INSERT INTO cards(
            oracle_id, name, normalized_name, mana_cost, mana_value,
            type_line, oracle_text, power, toughness, loyalty, defense,
            colors_json, color_identity_json, keywords_json,
            produced_mana_json, layout, released_at, legalities_json,
            faces_json, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        card_rows,
    )
    connection.executemany(
        """
        INSERT INTO aliases(normalized_alias, alias, oracle_id, priority)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(normalized_alias, oracle_id) DO UPDATE SET
            alias = excluded.alias, priority = excluded.priority
        WHERE excluded.priority > aliases.priority
        """,
        alias_rows,
    )
    connection.executemany(
        """
        INSERT OR REPLACE INTO card_images(
            oracle_id, face_index, small_uri, normal_uri, large_uri,
            png_uri, art_crop_uri
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        image_rows,
    )
    flushed_cards = len(card_rows)
    flushed_images = len(image_rows)
    card_rows.clear()
    alias_rows.clear()
    image_rows.clear()
    return flushed_cards, flushed_images


def _import_oracle_cards(
    connection: sqlite3.Connection,
    oracle_cards_path: Path,
    batch_size: int,
    include_raw: bool,
) -> tuple[int, int, int]:
    from .carddb import _combined_faces

    card_rows: list[tuple[Any, ...]] = []
    alias_rows: list[tuple[str, str, str, int]] = []
    image_rows: list[tuple[Any, ...]] = []
    card_count = 0
    image_count = 0
    for card in iter_jsonl(oracle_cards_path):
        prepared = _prepare_card_entries(card, include_raw, connection, _combined_faces)
        if prepared is None:
            continue
        card_row, aliases, images = prepared
        card_rows.append(card_row)
        alias_rows.extend(aliases)
        image_rows.extend(images)
        if len(card_rows) >= batch_size:
            flushed_cards, flushed_images = _flush_card_batch(connection, card_rows, alias_rows, image_rows)
            card_count += flushed_cards
            image_count += flushed_images
            connection.commit()
    flushed_cards, flushed_images = _flush_card_batch(connection, card_rows, alias_rows, image_rows)
    card_count += flushed_cards
    image_count += flushed_images
    alias_count = connection.execute("SELECT COUNT(*) FROM aliases").fetchone()[0]
    connection.commit()
    return card_count, alias_count, image_count


def _import_rulings(
    connection: sqlite3.Connection,
    rulings_path: Path,
    batch_size: int,
) -> int:
    ruling_rows: list[tuple[str, str, str, str]] = []
    ruling_count = 0
    for ruling in iter_jsonl(rulings_path):
        oracle_id = str(ruling.get("oracle_id") or "")
        comment = str(ruling.get("comment") or "")
        if not oracle_id or not comment:
            continue
        ruling_rows.append(
            (
                oracle_id,
                str(ruling.get("published_at") or ""),
                str(ruling.get("source") or ""),
                comment,
            )
        )
        if len(ruling_rows) >= batch_size:
            connection.executemany(
                "INSERT INTO rulings(oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                ruling_rows,
            )
            ruling_count += len(ruling_rows)
            ruling_rows.clear()
            connection.commit()
    if ruling_rows:
        connection.executemany(
            "INSERT INTO rulings(oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
            ruling_rows,
        )
        ruling_count += len(ruling_rows)
    return ruling_count


def _build_fts_index(connection: sqlite3.Connection) -> bool:
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE cards_fts USING fts5(name, oracle_text, oracle_id UNINDEXED)"
        )
        connection.execute(
            "INSERT INTO cards_fts(name, oracle_text, oracle_id) SELECT name, oracle_text, oracle_id FROM cards"
        )
        connection.execute("INSERT INTO metadata(key, value) VALUES ('fts_enabled', '1')")
        connection.commit()
        return True
    except sqlite3.OperationalError:
        connection.execute("INSERT INTO metadata(key, value) VALUES ('fts_enabled', '0')")
        connection.commit()
        return False


def _build_with_frame_reviews(
    oracle_cards_path: Path,
    rulings_path: Path,
    output_path: Path,
    *,
    overwrite: bool,
    batch_size: int,
    frame_reviews: Sequence[FrameDescription],
    include_raw: bool,
    oracle_digest: str,
) -> dict[str, Any]:
    from .carddb import CardDatabase

    if output_path.exists() and not overwrite:
        raise FileExistsError(f"Database already exists: {output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_path.parent) as directory:
        staged = Path(directory) / "review.sqlite"
        result = build_card_database(
            oracle_cards_path, rulings_path, staged, batch_size=batch_size,
            include_raw=include_raw, expected_oracle_sha256=oracle_digest,
        )
        with CardDatabase(staged, expected_oracle_sha256=oracle_digest) as database:
            _verify_frame_batch(database, oracle_cards_path, frame_reviews)
        _require_source_pin(file_sha256(oracle_cards_path), oracle_digest)
        if overwrite:
            staged.replace(output_path)
        else:
            os.link(staged, output_path)
        return dict(result, database=str(output_path))


def build_card_database(
    oracle_cards_path: str | Path,
    rulings_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
    batch_size: int = 1000,
    frame_reviews: Sequence[FrameDescription] | None = None,
    include_raw: bool = False,
    expected_oracle_sha256: str | None = None,
) -> dict[str, Any]:
    """Build a compact indexed SQLite database from Scryfall bulk JSONL files."""
    oracle_cards_path = Path(oracle_cards_path)
    rulings_path = Path(rulings_path)
    output_path = Path(output_path)
    expected_oracle_sha256 = _configured_oracle_pin(output_path, expected_oracle_sha256)
    oracle_digest = file_sha256(oracle_cards_path)
    if expected_oracle_sha256 is not None:
        _require_source_pin(oracle_digest, expected_oracle_sha256)
    if frame_reviews is not None:
        return _build_with_frame_reviews(
            oracle_cards_path,
            rulings_path,
            output_path,
            overwrite=overwrite,
            batch_size=batch_size,
            frame_reviews=frame_reviews,
            include_raw=include_raw,
            oracle_digest=oracle_digest,
        )
    if output_path.exists():
        if not overwrite:
            raise FileExistsError(f"Database already exists: {output_path}")
        output_path.unlink()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(output_path)
    _create_catalog_schema(connection, oracle_cards_path, rulings_path, include_raw)
    card_count, alias_count, image_count = _import_oracle_cards(
        connection, oracle_cards_path, batch_size, include_raw
    )
    ruling_count = _import_rulings(connection, rulings_path, batch_size)
    # A partial import must never advertise a complete pinned source.
    if expected_oracle_sha256 is not None and file_sha256(oracle_cards_path) != oracle_digest:
        connection.close()
        raise ValueError("Oracle source changed during import")
    connection.executemany(
        "INSERT INTO metadata(key, value) VALUES (?, ?)",
        [
            ("oracle_source_sha256", oracle_digest),
            ("oracle_projection_sha256", _oracle_projection_sha256(connection)),
            ("card_count", str(card_count)),
            ("ruling_count", str(ruling_count)),
            ("image_reference_count", str(image_count)),
        ],
    )
    connection.commit()
    fts_enabled = _build_fts_index(connection)
    connection.execute("PRAGMA optimize")
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.close()
    return {
        "database": str(output_path),
        "cards": card_count,
        "aliases": alias_count,
        "image_references": image_count,
        "rulings": ruling_count,
        "fts_enabled": fts_enabled,
    }


__all__ = [
    "_catalog_mana_value",
    "_stored_card_raw",
    "build_card_database",
]
