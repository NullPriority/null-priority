from __future__ import annotations

from dataclasses import asdict
import hashlib
from typing import TYPE_CHECKING

from ..characteristic_read_frames import characteristic_source_rulings_cache
from ..util import stable_json, stable_json_bytes

if TYPE_CHECKING:
    from ..carddb import CardDatabase, CardRecord, _CatalogProgramSource
    from ..semantics import SemanticProgram, SemanticRegistry


def canonical_program_fingerprint(
    registry: "SemanticRegistry",
    program: "SemanticProgram",
) -> str | None:
    """Return the enclosing fingerprint only for an unchanged indexed ability."""

    if not program.oracle_id:
        return None
    card_program = registry.card_program_for_oracle(program.oracle_id)
    if card_program is None:
        return None
    canonical = next(
        (
            ability
            for ability in card_program.abilities
            if ability.key == program.key
        ),
        None,
    )
    if canonical is None or canonical.to_dict() != program.to_dict():
        return None
    return card_program.fingerprint


def reviewed_dungeon_room_oracle_matches(
    record: "CardRecord | _CatalogProgramSource", program: "SemanticProgram", current_oracle_hash: str,
) -> bool:
    """Recognize an exact reviewed source for the same sealed dungeon room."""
    from ..dungeon_catalog import DUNGEON_CATALOG
    from ..dungeon_progress import DUNGEON_ROOM_EVENT, DungeonRoomRef

    if program.event != DUNGEON_ROOM_EVENT or program.active_zone != "command":
        return False
    try:
        room = DungeonRoomRef.from_dict(program.provenance.get("dungeon_room"))
    except (TypeError, ValueError):
        return False
    definition = DUNGEON_CATALOG[room.dungeon]
    return (
        record.name == definition.source_name
        and record.layout == "double_faced_token"
        and program.oracle_id == record.oracle_id
        and program.key == room.program_key
        and program.ability_id == f"room:front:{room.index}"
        and program.label == definition.rooms[room.index].label
        and program.provenance.get("source_oracle_hash") == definition.source_oracle_hash
        and current_oracle_hash in definition.equivalent_oracle_hashes
    )


def program_source_is_current(
    card_db: "CardDatabase",
    program: "SemanticProgram",
) -> bool:
    from ..carddb import CardDatabase, _CatalogProgramSource
    from .admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD, program_has_declared_complete_source_admission
    if (program.provenance.get(REQUIRES_COMPLETE_CARD_PROGRAM_FIELD) is True
            and not program_has_declared_complete_source_admission(program)):
        return False
    if not program.oracle_id:
        return False
    try:
        record = card_db._catalog_program_source(program.oracle_id) if type(card_db) is CardDatabase else None
        if record is None:
            record = card_db.by_oracle_id(program.oracle_id)
    except KeyError:
        return False
    oracle_hash = (
        record.oracle_hash if type(record) is _CatalogProgramSource
        else hashlib.sha256(record.oracle_text.encode("utf-8")).hexdigest()
    )
    rulings_hash = _source_rulings_hash(card_db, record)
    return (
        program.provenance.get("source_rulings_hash") == rulings_hash
        and (
            program.provenance.get("source_oracle_hash") == oracle_hash
            or reviewed_dungeon_room_oracle_matches(record, program, oracle_hash)
        )
    )


def rulings_source_hash(db: CardDatabase, record: CardRecord | str) -> str:
    return _hash_ruling_rows(db.rulings(record))


def _hash_ruling_rows(rulings) -> str:
    rows = sorted(
        (asdict(ruling) for ruling in rulings),
        key=lambda row: (
            str(row["published_at"]),
            str(row["source"]),
            str(row["comment"]),
            str(row["oracle_id"]),
        ),
    )
    return hashlib.sha256(stable_json_bytes(rows)).hexdigest()


def serialized_effect_proof(program: SemanticProgram) -> str | None:
    from ..semantics import SemanticProgram

    if type(program) is not SemanticProgram:
        return None
    try:
        return stable_json(program.to_dict())
    except (TypeError, ValueError, RecursionError):
        return None


def _source_rulings_hash(card_db: "CardDatabase", record: "CardRecord | _CatalogProgramSource") -> str:
    from ..carddb import CardDatabase, _CatalogProgramSource, catalog_read_epoch

    read = card_db.rulings
    cache = None
    key = None
    if type(card_db) is CardDatabase and type(record.oracle_id) is str:
        epoch = catalog_read_epoch(card_db)
        if epoch is not None:
            cache = epoch.rulings
            key = (read, record.oracle_id)
        elif (cache := characteristic_source_rulings_cache(card_db)) is not None:
            key = card_db._unpinned_rulings_cache_key(read, record.oracle_id)
    if key is not None and (cached := cache.get(key)) is not None:
        return cached
    subject = record.oracle_id if type(record) is _CatalogProgramSource else record
    digest = _hash_ruling_rows(read(subject))
    if key is not None and len(cache) < 512:
        cache[key] = digest
    return digest
