from __future__ import annotations

import re
from typing import Any, Mapping


ADMISSION_RECOVERY_IDS = "admission_recovery_oracle_ids"
ADMISSION_RECOVERY_BEFORE = ("exact", "untrusted", "unresolved")
ADMISSION_RECOVERY_AFTER = ("exact", "trusted", "capability_closed")
_ORACLE_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_NON_HARVEST_NONPOSITIVE_FIELDS = {
    "actual_complete_card_gain",
    "actual_exact_card_gain",
    "actual_trusted_card_gain",
    "actual_capability_closed_card_gain",
    "actual_exact_ability_gain",
    "actual_material_residual_reduction",
    "actual_material_oracle_residual_reduction",
    "actual_material_card_program_residual_reduction",
    "oracle_exact_ability_node_delta",
    "executable_trust_transition_delta",
}
_ADMISSION_RECOVERY_GAIN_FIELDS = {
    "actual_complete_card_gain",
    "actual_trusted_card_gain",
    "actual_capability_closed_card_gain",
    "executable_trust_transition_delta",
}
_ADMISSION_RECOVERY_ZERO_FIELDS = (
    _NON_HARVEST_NONPOSITIVE_FIELDS - _ADMISSION_RECOVERY_GAIN_FIELDS
) | {
    "card_program_ability_record_delta",
    "failed_card_delta",
    "hard_construction_failure_delta",
}
CATALOG_SNAPSHOT_CHANGE = "catalog_snapshot_change"
_CATALOG_HASHES = {"oracle_source_sha256", "rulings_source_sha256"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_CATALOG_METRIC_FIELDS = _NON_HARVEST_NONPOSITIVE_FIELDS | _ADMISSION_RECOVERY_ZERO_FIELDS | {
    "oracle_status_delta",
    "card_program_status_delta",
    "executable_trust_transitions",
    "frontier_ability_carrier_delta",
    "card_program_structural_carrier_reconciliation",
    "interaction_assurance_delta",
    "architecture_delta",
}


def valid_catalog_snapshot_change(change: Any) -> bool:
    """Require two distinct, fully pinned catalog identities."""
    return (
        isinstance(change, Mapping)
        and set(change) == {"base", "head"}
        and all(
            isinstance(snapshot, Mapping)
            and set(snapshot) == _CATALOG_HASHES
            and all(isinstance(digest, str) and _SHA256.fullmatch(digest)
                    for digest in snapshot.values())
            for snapshot in change.values()
        )
        and change["base"] != change["head"]
    )


def catalog_snapshot_change_matches(
    change: Any, base: Mapping[str, Any], head: Mapping[str, Any],
) -> bool:
    if not valid_catalog_snapshot_change(change):
        return False
    for side, receipt in (("base", base), ("head", head)):
        snapshot = receipt.get("card_data_snapshot")
        if not isinstance(snapshot, Mapping) or any(
            snapshot.get(key) != digest for key, digest in change[side].items()
        ):
            return False
    return True


def incomparable_catalog_metrics() -> dict[str, None]:
    """Catalog transitions establish a baseline without scoring support deltas."""
    return dict.fromkeys(_CATALOG_METRIC_FIELDS)


def non_harvest_metrics_are_conservative(
    metrics: Mapping[str, Any],
) -> bool:
    """Accept correctness demotions while rejecting support or failure gains."""

    if any(
        type(metrics.get(field)) is not int or metrics[field] > 0
        for field in _NON_HARVEST_NONPOSITIVE_FIELDS
    ):
        return False
    if type(metrics.get("card_program_ability_record_delta")) is not int:
        return False
    if any(
        metrics.get(field) != 0
        for field in ("failed_card_delta", "hard_construction_failure_delta")
    ):
        return False
    oracle_status = metrics.get("oracle_status_delta")
    program_status = metrics.get("card_program_status_delta")
    if (
        not isinstance(oracle_status, Mapping)
        or any(type(value) is not int for value in oracle_status.values())
        or sum(oracle_status.values()) != 0
        or oracle_status.get("exact", 0) > 0
        or not isinstance(program_status, Mapping)
        or any(type(value) is not int for value in program_status.values())
        or sum(program_status.values()) != 0
        or program_status.get("trusted", 0) > 0
    ):
        return False
    transitions = metrics.get("executable_trust_transitions")
    carriers = metrics.get("frontier_ability_carrier_delta")
    return bool(
        isinstance(transitions, Mapping)
        and transitions.get("promoted") == 0
        and type(transitions.get("regressed")) is int
        and transitions["regressed"] >= 0
        and isinstance(transitions.get("by_transition"), Mapping)
        and all(
            isinstance(key, str)
            and type(value) is int
            and value > 0
            for key, value in transitions["by_transition"].items()
        )
        and isinstance(carriers, Mapping)
        and carriers.get("additions") == 0
        and carriers.get("removals") == 0
        and type(carriers.get("reclassifications")) is int
        and carriers["reclassifications"] >= 0
    )


def valid_admission_recovery_ids(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(type(item) is str and _ORACLE_ID.fullmatch(item) for item in value)
        and value == sorted(set(value))
    )


def admission_recovery_metrics_are_exact(metrics: Mapping[str, Any], oracle_ids: list[str]) -> bool:
    """Validate the aggregate projection of a pure admission recovery."""
    if not valid_admission_recovery_ids(oracle_ids):
        return False
    count = len(oracle_ids)
    if any(
        type(metrics.get(field)) is not int or metrics[field] != expected
        for fields, expected in (
            (_ADMISSION_RECOVERY_GAIN_FIELDS, count),
            (_ADMISSION_RECOVERY_ZERO_FIELDS, 0),
        )
        for field in fields
    ):
        return False
    oracle = metrics.get("oracle_status_delta")
    program = metrics.get("card_program_status_delta")
    transitions = metrics.get("executable_trust_transitions")
    carriers = metrics.get("frontier_ability_carrier_delta")
    transition = f"{ADMISSION_RECOVERY_BEFORE!r}->{ADMISSION_RECOVERY_AFTER!r}"
    return (
        isinstance(oracle, Mapping)
        and "exact" in oracle
        and all(type(value) is int and value == 0 for value in oracle.values())
        and isinstance(program, Mapping)
        and all(type(value) is int for value in program.values())
        and {key: value for key, value in program.items() if value} == {
            "trusted": count, "untrusted": -count,
        }
        and isinstance(transitions, Mapping)
        and type(transitions.get("promoted")) is int
        and type(transitions.get("regressed")) is int
        and transitions == {"promoted": count, "regressed": 0, "by_transition": {transition: count}}
        and type(transitions["by_transition"][transition]) is int
        and isinstance(carriers, Mapping)
        and carriers == {"additions": 0, "removals": 0, "reclassifications": 0}
        and all(type(value) is int for value in carriers.values())
    )


def non_harvest_entry_metrics_are_valid(row: Mapping[str, Any]) -> bool:
    if CATALOG_SNAPSHOT_CHANGE in row:
        base, head = row.get("base_receipt"), row.get("head_receipt")
        return (
            ADMISSION_RECOVERY_IDS not in row
            and isinstance(base, Mapping)
            and isinstance(head, Mapping)
            and catalog_snapshot_change_matches(row[CATALOG_SNAPSHOT_CHANGE], base, head)
            and all(field in row and row[field] is None for field in _CATALOG_METRIC_FIELDS)
        )
    if ADMISSION_RECOVERY_IDS in row:
        return admission_recovery_metrics_are_exact(row, row[ADMISSION_RECOVERY_IDS])
    return non_harvest_metrics_are_conservative(row)
