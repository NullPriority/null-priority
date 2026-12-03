"""Build a compact work packet for exact names in a pinned card catalog."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from ..carddb import CardDatabase, CardRecord
from ..compiler.corpus_reporting import explain_oracle_ir
from ..oracle_ir import ORACLE_COMPILER_VERSION, compile_oracle_card
from ..rules.capabilities import load_default_capability_registry
from ..rules.evidence import _capability_validation_snapshot
from ..semantics import SemanticRegistry
from ..util import stable_json
from .adapters import _compile_best_available_card_program_from_ir
from .commands import audit_card_program


def _lookup(database: CardDatabase, selector: str) -> CardRecord:
    name = selector.strip()
    if not name:
        raise ValueError("A card batch requires nonempty names or Oracle IDs.")
    try:
        oracle_id = str(UUID(name))
    except ValueError:
        return database.lookup(name, fuzzy=False)
    return database.by_oracle_id(oracle_id)


def _source_faces(card: CardRecord) -> list[dict]:
    fallback = {"name": card.name, "type_line": card.type_line, "oracle_text": card.oracle_text}
    if not card.faces:
        return [fallback]
    return [
        {key: face.get(key) or "" for key in fallback}
        for face in card.faces
    ]


def _compact_card(card: CardRecord, oracle: dict, audit: dict) -> dict:
    return {
        "oracle_id": card.oracle_id,
        "card_name": card.name,
        "source": _source_faces(card),
        "oracle_status": oracle["status"],
        "strict_capability_ready": audit["strict_capability_ready"],
        "program_fingerprint": audit["fingerprint"],
        "capability_dependencies": audit["capability_dependencies"],
        "blockers": audit["trust_closure"]["blockers"],
        "faces": [
            {
                "face": face["face"],
                "material_residuals": face["material_residuals"],
                "nodes": [
                    {key: node[key] for key in ("kind", "template_id", "source_line")}
                    for node in face["nodes"]
                ],
            }
            for face in oracle["summary"]
        ],
    }


def _write_reports(path: Path, value: dict) -> None:
    payload = stable_json(value) + "\n"
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False,
    ) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(payload)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def inspect_card_batch(
    selectors: Sequence[str], *, db_path: str | Path, profile: str,
    output: str | Path | None = None, summary_only: bool = False,
) -> dict:
    """Inspect each distinct pinned Oracle record once and share validation setup."""
    if not selectors:
        raise ValueError("A card batch requires at least one exact name or Oracle ID.")
    output_path = Path(output) if output is not None else None
    if summary_only and output_path is None:
        raise ValueError("--summary-only requires --output to retain the per-card reports.")
    if output_path is not None and output_path.resolve() == Path(db_path).resolve():
        raise ValueError("The full report path must differ from the pinned card database.")

    cards = []
    full_reports: dict[str, dict] = {}
    with CardDatabase(db_path) as database, _capability_validation_snapshot():
        records = {}
        for selector in selectors:
            record = _lookup(database, selector)
            records.setdefault(record.oracle_id, record)
        capabilities = load_default_capability_registry()
        semantics = SemanticRegistry()
        for record in records.values():
            ir = compile_oracle_card(record, capability_registry=capabilities, capability_profile=profile)
            program = _compile_best_available_card_program_from_ir(
                database, record, ir, semantic_registry=semantics,
                capability_registry=capabilities, capability_profile=profile,
            )
            oracle, audit = explain_oracle_ir(ir), audit_card_program(program)
            cards.append(_compact_card(record, oracle, audit))
            if output_path is not None:
                full_reports[record.oracle_id] = {
                    "explain": oracle, "compile": program.to_dict(), "audit": audit,
                }
        metadata = database.metadata()

    result = {
        "compiler_version": ORACLE_COMPILER_VERSION,
        "profile": profile,
        "card_data_snapshot": {
            key: metadata.get(key) for key in ("oracle_source_sha256", "rulings_source_sha256")
        },
        "capability_registry_fingerprint": capabilities.fingerprint,
        "capability_evidence_fingerprint": capabilities.evidence_fingerprint,
    }
    if output_path is not None:
        _write_reports(output_path, {**result, "cards": cards, "reports": full_reports})
        result["full_reports"] = str(output_path)
    if summary_only:
        return {
            **result,
            "cards_considered": len(cards),
            "strict_ready": sum(card["strict_capability_ready"] for card in cards),
            "oracle_status_counts": dict(Counter(card["oracle_status"] for card in cards)),
        }
    return {**result, "cards": cards}
