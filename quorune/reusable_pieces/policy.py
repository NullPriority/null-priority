from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping

from ..util import stable_json
from .interactions import _PIECE_ID


REUSABLE_PIECE_SCHEMA_VERSION = 1
REUSABLE_PIECE_ALGORITHM_VERSION = "reusable-piece-matrix-v2"
PROGRAM_BASELINE_SCHEMA_VERSION = 1
DEFAULT_POLICY_PATH = Path("platform/reusable-piece-policy.json")
DEFAULT_MATRIX_PATH = Path("coverage/reusable-piece-matrix.json.gz")
DEFAULT_CARD_INDEX_PATH = Path(
    "coverage/reusable-piece-card-index.json.gz"
)
DEFAULT_INTERACTIONS_PATH = Path(
    "coverage/reusable-piece-interactions.json.gz"
)
DEFAULT_DELTA_PATH = Path("coverage/reusable-piece-delta.json")
DEFAULT_COMPLEX_CARDS_PATH = Path("coverage/complex-card-composition.json")
DEFAULT_BASELINE_PATH = Path("coverage/program-baseline.json")

_SYSTEM_STATES = (
    "inventoried",
    "represented",
    "compositional",
    "foundation_trusted",
    "harvest_ready",
    "snapshot_complete",
)
_RUNTIME_RANK = {
    "absent": 0,
    "represented": 1,
    "compositional": 2,
    "foundation_trusted": 3,
    "snapshot_complete": 4,
}
_ASSURANCE_RANK = {
    "untested": 0,
    "tested": 1,
    "interaction_tested": 2,
    "trusted": 3,
}
_COMPILER_RANK = {
    "unrecognized": 0,
    "segmented": 1,
    "parsed": 2,
    "bound": 3,
    "typed": 4,
    "lowered": 5,
    "validated": 6,
}


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def _with_fingerprint(value: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(value)
    result["fingerprint"] = _hash(result)
    return result


def _validate_fingerprint(value: Mapping[str, Any], *, label: str) -> None:
    supplied = value.get("fingerprint")
    payload = dict(value)
    payload.pop("fingerprint", None)
    if supplied != _hash(payload):
        raise ValueError(f"{label} fingerprint does not match")


def _slug(value: str) -> str:
    result = re.sub(r"[^a-z0-9._-]+", "-", value.casefold()).strip("-")
    return result[:160] or "unknown"


def load_json(path: str | Path) -> dict[str, Any]:
    from quorune.frontier_storage import unpack_frontier_document

    candidate = Path(path)
    try:
        if candidate.suffix == ".gz":
            raw = gzip.decompress(candidate.read_bytes()).decode("utf-8")
        else:
            raw = candidate.read_text(encoding="utf-8")
        value = unpack_frontier_document(json.loads(raw))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON artifact: {candidate}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON artifact must be an object: {candidate}")
    return value


def read_tracked_reusable_piece_artifacts(root: str | Path) -> dict[str, dict[str, Any]]:
    """Read the tracked bundle in its canonical order before validation."""
    base = Path(root)
    return {
        "matrix": load_json(base / DEFAULT_MATRIX_PATH),
        "card_index": load_json(base / DEFAULT_CARD_INDEX_PATH),
        "interactions": load_json(base / DEFAULT_INTERACTIONS_PATH),
        "complex_cards": load_json(base / DEFAULT_COMPLEX_CARDS_PATH),
        "baseline": load_json(base / DEFAULT_BASELINE_PATH),
        "delta": load_json(base / DEFAULT_DELTA_PATH),
    }


def validate_reusable_piece_policy(policy: Mapping[str, Any]) -> None:
    required = {
        "schema_version",
        "ontology_version",
        "profile",
        "classes",
        "relation_types",
        "status_axes",
        "residual_family_classes",
        "capability_prefix_classes",
        "runtime_family_classes",
        "universal_system_classes",
        "high_risk_class_pairs",
        "ambient_high_risk_piece_pairs",
        "complex_card_weights",
        "complex_card_sentinels",
    }
    if set(policy) != required or policy.get("schema_version") != 1:
        raise ValueError("Reusable-piece policy fields or schema are invalid")
    classes = policy.get("classes")
    if not isinstance(classes, list) or not classes:
        raise ValueError("Reusable-piece policy classes are missing")
    class_ids = [row.get("id") for row in classes if isinstance(row, Mapping)]
    if (
        len(class_ids) != len(classes)
        or len(class_ids) != len(set(class_ids))
        or not all(isinstance(value, str) and value for value in class_ids)
    ):
        raise ValueError("Reusable-piece policy classes are invalid")
    class_set = set(class_ids)
    relation_types = policy.get("relation_types")
    if (
        not isinstance(relation_types, list)
        or relation_types != list(dict.fromkeys(relation_types))
        or not relation_types
    ):
        raise ValueError("Reusable-piece relation types are invalid")
    expected_axes = {
        "inventory",
        "compiler",
        "runtime",
        "assurance",
        "corpus",
        "interaction",
    }
    axes = policy.get("status_axes")
    if not isinstance(axes, Mapping) or set(axes) != expected_axes:
        raise ValueError("Reusable-piece status axes are invalid")
    for values in axes.values():
        if (
            not isinstance(values, list)
            or not values
            or values != list(dict.fromkeys(values))
        ):
            raise ValueError("Reusable-piece status values are invalid")
    for key in ("residual_family_classes", "universal_system_classes"):
        mapping = policy.get(key)
        if not isinstance(mapping, Mapping) or not mapping:
            raise ValueError(f"Reusable-piece {key} is invalid")
        referenced = (
            mapping.values()
            if key == "residual_family_classes"
            else (item for values in mapping.values() for item in values)
        )
        if not set(referenced) <= class_set:
            raise ValueError(f"Reusable-piece {key} references unknown classes")
    for key in ("capability_prefix_classes", "runtime_family_classes"):
        rows = policy.get(key)
        if not isinstance(rows, list):
            raise ValueError(f"Reusable-piece {key} is invalid")
        if any(
            not isinstance(row, Mapping)
            or set(row) != {"prefix", "class_id"}
            or not isinstance(row["prefix"], str)
            or row["class_id"] not in class_set
            for row in rows
        ):
            raise ValueError(f"Reusable-piece {key} entries are invalid")
    pairs = policy.get("high_risk_class_pairs")
    if not isinstance(pairs, list) or any(
        not isinstance(pair, list)
        or len(pair) != 2
        or not set(pair) <= class_set
        for pair in pairs
    ):
        raise ValueError("Reusable-piece high-risk pairs are invalid")
    ambient_pairs = policy.get("ambient_high_risk_piece_pairs")
    if (
        not isinstance(ambient_pairs, list)
        or ambient_pairs != sorted(ambient_pairs)
        or len(ambient_pairs) != len({tuple(pair) for pair in ambient_pairs})
        or any(
            not isinstance(pair, list)
            or len(pair) != 2
            or pair != sorted(set(pair))
            or not all(
                isinstance(piece_id, str)
                and _PIECE_ID.fullmatch(piece_id)
                for piece_id in pair
            )
            for pair in ambient_pairs
        )
    ):
        raise ValueError(
            "Reusable-piece ambient high-risk pairs are invalid"
        )
    sentinels = policy.get("complex_card_sentinels")
    if (
        not isinstance(sentinels, list)
        or not sentinels
        or len(sentinels) != len(set(sentinels))
        or any(not isinstance(value, str) or not value for value in sentinels)
    ):
        raise ValueError("Reusable-piece complex-card sentinels are invalid")


def load_reusable_piece_policy(
    root: str | Path = ".",
) -> dict[str, Any]:
    value = load_json(Path(root) / DEFAULT_POLICY_PATH)
    validate_reusable_piece_policy(value)
    return value
