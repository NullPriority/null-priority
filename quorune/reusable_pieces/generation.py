from __future__ import annotations

from collections import Counter, defaultdict
import re
from typing import Any, Iterable, Mapping, Sequence

from .architecture_metrics import project_architecture_metrics as _architecture_metrics
from .interactions import (
    _PIECE_ID,
    build_interactions as _build_interactions,
)
from .policy import (
    DEFAULT_BASELINE_PATH,
    DEFAULT_CARD_INDEX_PATH,
    DEFAULT_COMPLEX_CARDS_PATH,
    DEFAULT_DELTA_PATH,
    DEFAULT_INTERACTIONS_PATH,
    DEFAULT_MATRIX_PATH,
    DEFAULT_POLICY_PATH,
    PROGRAM_BASELINE_SCHEMA_VERSION,
    REUSABLE_PIECE_ALGORITHM_VERSION,
    REUSABLE_PIECE_SCHEMA_VERSION,
    _ASSURANCE_RANK,
    _COMPILER_RANK,
    _RUNTIME_RANK,
    _SYSTEM_STATES,
    _hash,
    _slug,
    _validate_fingerprint,
    _with_fingerprint,
    load_json,
    load_reusable_piece_policy,
    read_tracked_reusable_piece_artifacts,
    validate_reusable_piece_policy,
)
from .relations import (
    _PieceAccumulator,
    _ability_piece_relations,
    _attach_capability_inventory,
    _attach_frontier_candidates,
    _attach_mechanic_inventory,
    _attach_runtime_inventory,
    _build_card_relations,
    _capability_statuses,
    _class_for_prefix,
    _corpus_status,
    _ensure_piece,
    _interaction_status,
    _mechanic_statuses,
    _piece_id_for_family,
    _piece_record,
    _relation_for_capability,
    _relation_for_family,
)


def _build_rule_index(
    rules_index: Mapping[str, Any],
    piece_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    by_rule: dict[str, set[str]] = defaultdict(set)
    for piece in piece_rows:
        for rule_id in piece.get("rule_ids", ()):
            by_rule[str(rule_id)].add(str(piece["piece_id"]))
    rows = []
    for rule in rules_index.get("rules", ()):
        rule_id = str(rule["rule_id"])
        piece_ids = sorted(by_rule.get(rule_id, set()))
        rows.append(
            {
                "rule_id": rule_id,
                "piece_ids": piece_ids,
                "status": "mapped" if piece_ids else "unmapped",
            }
        )
    mapped = sum(row["status"] == "mapped" for row in rows)
    return {
        "rules_total": len(rows),
        "mapped_rules": mapped,
        "unmapped_rules": len(rows) - mapped,
        "rules": rows,
    }


def _system_status(
    class_ids: Sequence[str],
    piece_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    relevant = [
        row for row in piece_rows if row["class_id"] in set(class_ids)
    ]
    if not relevant:
        return {
            "status": "inventoried",
            "piece_count": 0,
            "blocking_piece_ids": [],
        }
    runtime_values = [
        _RUNTIME_RANK[str(row["status"]["runtime"])] for row in relevant
    ]
    assurance_values = [
        _ASSURANCE_RANK[str(row["status"]["assurance"])]
        for row in relevant
    ]
    if min(runtime_values) >= _RUNTIME_RANK["foundation_trusted"] and min(
        assurance_values
    ) >= _ASSURANCE_RANK["trusted"]:
        status = "foundation_trusted"
    elif min(runtime_values) >= _RUNTIME_RANK["compositional"]:
        status = "compositional"
    elif min(runtime_values) >= _RUNTIME_RANK["represented"]:
        status = "represented"
    else:
        status = "inventoried"
    blocking = [
        str(row["piece_id"])
        for row in relevant
        if row["status"]["runtime"] == "absent"
        or row["status"]["assurance"] == "untested"
    ]
    return {
        "status": status,
        "piece_count": len(relevant),
        "blocking_piece_count": len(blocking),
        "blocking_piece_ids": blocking[:100],
    }


def _status_counts(
    piece_rows: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, int]]:
    axes: dict[str, Counter[str]] = defaultdict(Counter)
    for row in piece_rows:
        for axis, status in row["status"].items():
            axes[str(axis)][str(status)] += 1
    return {
        axis: dict(sorted(counts.items()))
        for axis, counts in sorted(axes.items())
    }


def _matrix_summary(
    piece_rows: Sequence[Mapping[str, Any]],
    cards: Sequence[Mapping[str, Any]],
    interactions: Sequence[Mapping[str, Any]],
    rule_index: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "piece_count": len(piece_rows),
        "class_counts": dict(
            sorted(Counter(str(row["class_id"]) for row in piece_rows).items())
        ),
        "status_counts": _status_counts(piece_rows),
        "cards_indexed": len(cards),
        "material_abilities_classified": sum(
            int(card["material_ability_count"]) for card in cards
        ),
        "unclassified_material_spans": 0,
        "rule_count": int(rule_index["rules_total"]),
        "mapped_rule_count": int(rule_index["mapped_rules"]),
        "unmapped_rule_count": int(rule_index["unmapped_rules"]),
        "applicable_interaction_pairs": len(interactions),
        "covered_interaction_pairs": sum(
            bool(row["covered"]) for row in interactions
        ),
        "applicable_high_risk_interactions": sum(
            bool(row["high_risk"]) for row in interactions
        ),
        "covered_high_risk_interactions": sum(
            bool(row["high_risk"] and row["covered"])
            for row in interactions
        ),
    }


def _build_complex_card_benchmark(
    cards: Sequence[Mapping[str, Any]],
    piece_rows: Sequence[Mapping[str, Any]],
    policy: Mapping[str, Any],
    *,
    ruling_counts: Mapping[str, int],
    matrix_fingerprint: str,
) -> dict[str, Any]:
    piece_map = {str(row["piece_id"]): row for row in piece_rows}
    class_to_systems: dict[str, set[str]] = defaultdict(set)
    for system_id, class_ids in policy["universal_system_classes"].items():
        for class_id in class_ids:
            class_to_systems[str(class_id)].add(str(system_id))
    weights = {key: int(value) for key, value in policy["complex_card_weights"].items()}
    ranked = []
    sentinels = {
        str(value).casefold() for value in policy["complex_card_sentinels"]
    }
    for card in cards:
        piece_ids = [str(row["piece_id"]) for row in card.get("pieces", ())]
        classes = {
            str(piece_map[piece_id]["class_id"])
            for piece_id in piece_ids
            if piece_id in piece_map
        }
        systems = {
            system_id
            for class_id in classes
            for system_id in class_to_systems.get(class_id, ())
        }
        flags = {
            "linked_reference": "references" in classes,
            "delayed_or_trigger": "triggers" in classes,
            "replacement": "replacement_prevention" in classes,
            "continuous_layer": "continuous_effects" in classes,
            "copy_or_face": "card_forms" in classes,
            "multiplayer": bool(
                {"players_format", "multiplayer_commander"} & classes
            ),
        }
        ruling_count = int(ruling_counts.get(str(card["oracle_id"]), 0))
        score = (
            len(piece_ids) * weights["distinct_piece"]
            + len(systems) * weights["universal_system"]
            + int(card["material_ability_count"]) * weights["material_ability"]
            + len(card["minimum_blocker_piece_ids"]) * weights["blocker"]
            + sum(
                int(enabled) * weights[key]
                for key, enabled in flags.items()
            )
            + ruling_count * weights["official_ruling"]
        )
        ranked.append(
            {
                "oracle_id": str(card["oracle_id"]),
                "card_name": str(card["card_name"]),
                "score": score,
                "piece_count": len(piece_ids),
                "universal_system_count": len(systems),
                "material_ability_count": int(card["material_ability_count"]),
                "minimum_blocker_count": len(
                    card["minimum_blocker_piece_ids"]
                ),
                "official_ruling_count": ruling_count,
                "flags": flags,
                "piece_ids": sorted(piece_ids),
                "universal_system_ids": sorted(systems),
                "composition_status": (
                    "exact"
                    if card["card_program_status"] == "trusted"
                    and not card["minimum_blocker_piece_ids"]
                    else "blocked"
                ),
                "sentinel": str(card["card_name"]).casefold() in sentinels,
            }
        )
    ranked.sort(
        key=lambda row: (-row["score"], row["card_name"], row["oracle_id"])
    )
    selected = ranked[:50]
    selected_ids = {row["oracle_id"] for row in selected}
    selected.extend(
        row
        for row in ranked
        if row["sentinel"] and row["oracle_id"] not in selected_ids
    )
    return _with_fingerprint(
        {
            "schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
            "algorithm_version": "complex-card-composition-v1",
            "profile": policy["profile"],
            "matrix_fingerprint": matrix_fingerprint,
            "ranking_weights": weights,
            "cards_considered": len(cards),
            "benchmark_size": len(selected),
            "cards": selected,
            "content_boundary": (
                "Contains public card names, Oracle IDs, generated piece IDs, "
                "and aggregate counts only; no Oracle prose or hidden game data."
            ),
        }
    )


def build_program_baseline(
    matrix: Mapping[str, Any],
    interactions: Mapping[str, Any],
    *,
    oracle_coverage: Mapping[str, Any],
    program_coverage: Mapping[str, Any],
    capability_registry: Mapping[str, Any],
    architecture_audit: Mapping[str, Any],
    platform_status: Mapping[str, Any],
) -> dict[str, Any]:
    snapshot = matrix["snapshot"]
    generated = platform_status.get("generated") or {}
    piece_status_by_id = {
        str(row["piece_id"]): dict(row["status"])
        for row in matrix["pieces"]
    }
    payload = {
        "schema_version": PROGRAM_BASELINE_SCHEMA_VERSION,
        "baseline_kind": "accelerator_adoption",
        "source_tree_fingerprint": generated.get(
            "evaluated_input_fingerprint",
            generated.get("evaluated_source_tree_hash"),
        ),
        "source_tree_fingerprint_algorithm": generated.get(
            "input_fingerprint_algorithm",
            generated.get("source_tree_fingerprint_algorithm"),
        ),
        "rules_fingerprint": snapshot["comprehensive_rules"]["sha256"],
        "oracle_fingerprint": snapshot["oracle"]["sha256"],
        "rulings_fingerprint": snapshot["rulings"]["sha256"],
        "compiler_version": oracle_coverage["compiler_version"],
        "card_program_version": program_coverage[
            "card_program_schema_version"
        ],
        "capability_registry_version": capability_registry[
            "registry_version"
        ],
        "capability_registry_fingerprint": matrix["input_fingerprints"][
            "capability_registry"
        ],
        "reusable_piece_schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
        "reusable_piece_ontology_version": matrix["ontology_version"],
        "matrix_fingerprint": matrix["fingerprint"],
        "counts": {
            "generic_exact_commander_cards": int(
                oracle_coverage["status_counts"].get("exact", 0)
            ),
            "capability_closed_commander_card_programs": int(
                program_coverage["trust_basis_counts"].get(
                    "capability_closed", 0
                )
            ),
            "material_residuals": int(program_coverage["material_residuals"]),
            "hard_construction_failures": len(
                program_coverage.get("failures", ())
            ),
            "piece_status_counts": matrix["summary"]["status_counts"],
            "interaction_coverage": interactions["summary"],
            "architecture_debt": _architecture_metrics(architecture_audit),
        },
        "piece_status_by_id": piece_status_by_id,
    }
    payload["baseline_id"] = (
        "accelerator-"
        + str(payload["oracle_fingerprint"])[:12]
        + "-"
        + str(payload["matrix_fingerprint"])[:12]
    )
    return _with_fingerprint(payload)


def validate_program_baseline(value: Mapping[str, Any]) -> None:
    if value.get("schema_version") != PROGRAM_BASELINE_SCHEMA_VERSION:
        raise ValueError("Unsupported program baseline schema_version")
    required = {
        "baseline_kind",
        "source_tree_fingerprint",
        "source_tree_fingerprint_algorithm",
        "rules_fingerprint",
        "oracle_fingerprint",
        "rulings_fingerprint",
        "compiler_version",
        "card_program_version",
        "capability_registry_version",
        "capability_registry_fingerprint",
        "reusable_piece_schema_version",
        "reusable_piece_ontology_version",
        "matrix_fingerprint",
        "counts",
        "piece_status_by_id",
        "baseline_id",
        "fingerprint",
    }
    if set(value) != required | {"schema_version"}:
        raise ValueError("Program baseline fields are invalid")
    _validate_fingerprint(value, label="Program baseline")


def _axis_change(
    axis: str,
    before: str,
    after: str,
    policy: Mapping[str, Any],
) -> int:
    values = list(policy["status_axes"][axis])
    return values.index(after) - values.index(before)


def build_reusable_piece_delta(
    matrix: Mapping[str, Any],
    interactions: Mapping[str, Any],
    baseline: Mapping[str, Any],
    *,
    oracle_coverage: Mapping[str, Any],
    program_coverage: Mapping[str, Any],
    architecture_audit: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> dict[str, Any]:
    validate_program_baseline(baseline)
    before_pieces = baseline["piece_status_by_id"]
    after_pieces = {
        str(row["piece_id"]): row["status"] for row in matrix["pieces"]
    }
    added = sorted(set(after_pieces) - set(before_pieces))
    removed = sorted(set(before_pieces) - set(after_pieces))
    promoted: list[dict[str, Any]] = []
    demoted: list[dict[str, Any]] = []
    for piece_id in sorted(set(before_pieces) & set(after_pieces)):
        for axis in policy["status_axes"]:
            before = str(before_pieces[piece_id][axis])
            after = str(after_pieces[piece_id][axis])
            change = _axis_change(axis, before, after, policy)
            if change:
                row = {
                    "piece_id": piece_id,
                    "axis": axis,
                    "before": before,
                    "after": after,
                }
                (promoted if change > 0 else demoted).append(row)
    before_counts = baseline["counts"]
    current_architecture = _architecture_metrics(architecture_audit)
    metrics = {
        "generic_exact_commander_cards": int(
            oracle_coverage["status_counts"].get("exact", 0)
        ),
        "capability_closed_commander_card_programs": int(
            program_coverage["trust_basis_counts"].get(
                "capability_closed", 0
            )
        ),
        "material_residuals": int(program_coverage["material_residuals"]),
        "hard_construction_failures": len(program_coverage.get("failures", ())),
    }
    deltas = {
        key: value - int(before_counts[key]) for key, value in metrics.items()
    }
    architecture_deltas = {
        key: value - int(before_counts["architecture_debt"].get(key, 0))
        for key, value in current_architecture.items()
    }
    return _with_fingerprint(
        {
            "schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
            "algorithm_version": "reusable-piece-delta-v1",
            "baseline_id": baseline["baseline_id"],
            "baseline_fingerprint": baseline["fingerprint"],
            "current_matrix_fingerprint": matrix["fingerprint"],
            "metrics": metrics,
            "deltas": deltas,
            "architecture_deltas": architecture_deltas,
            "piece_changes": {
                "added": added,
                "removed": removed,
                "promoted": promoted,
                "demoted": demoted,
            },
            "interaction_coverage": interactions["summary"],
        }
    )


def _pinned_snapshot(platform_status: Mapping[str, Any]) -> dict[str, Any]:
    platform_snapshots = platform_status.get("snapshots")
    if not isinstance(platform_snapshots, Mapping) or not {
        "comprehensive_rules",
        "oracle",
        "rulings",
    } <= set(platform_snapshots):
        raise ValueError("Platform status is missing pinned source snapshots")
    snapshot = {
        key: dict(platform_snapshots[key])
        for key in ("comprehensive_rules", "oracle", "rulings")
    }
    for key, row in snapshot.items():
        if not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256") or "")):
            raise ValueError(f"Pinned {key} snapshot has no valid SHA-256")
    return snapshot


def _build_matrix(
    *,
    cards: list[dict[str, Any]],
    piece_rows: list[dict[str, Any]],
    interaction_rows: list[dict[str, Any]],
    rule_index: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    frontier: Mapping[str, Any],
    mechanics_registry: Mapping[str, Any],
    runtime_status: Mapping[str, Any],
    rules_index: Mapping[str, Any],
    oracle_coverage: Mapping[str, Any],
    program_coverage: Mapping[str, Any],
    policy: Mapping[str, Any],
    interaction_evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return _with_fingerprint(
        {
            "schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
            "algorithm_version": REUSABLE_PIECE_ALGORITHM_VERSION,
            "ontology_version": policy["ontology_version"],
            "profile": policy["profile"],
            "commander_legal_only": True,
            "classification_boundary": (
                "Current Oracle IR material ability and residual spans plus "
                "all registered capabilities, mechanics, handlers, components, "
                "and pinned rule references. This inventories current source "
                "relations without claiming universal runtime completion."
            ),
            "ruling_evidence_boundary": (
                "Counts official ruling presence by Oracle ID. Ruling prose "
                "is not yet behaviorally classified, so these counts are "
                "composition evidence rather than coverage claims."
            ),
            "snapshot": dict(snapshot),
            "input_fingerprints": {
                "frontier": frontier["fingerprint"],
                "capability_registry": runtime_status[
                    "capability_registry_fingerprint"
                ],
                "capability_evidence": runtime_status[
                    "capability_evidence_fingerprint"
                ],
                "mechanics_registry": _hash(mechanics_registry),
                "semantic_handler_registry": runtime_status[
                    "semantic_handler_registry_fingerprint"
                ],
                "runtime_component_registry": runtime_status[
                    "runtime_component_registry_fingerprint"
                ],
                "rules_index": _hash(rules_index),
                "oracle_coverage": _hash(oracle_coverage),
                "program_coverage": _hash(program_coverage),
                "policy": _hash(policy),
                "interaction_evidence": _hash(interaction_evidence),
            },
            "classes": list(policy["classes"]),
            "relation_types": list(policy["relation_types"]),
            "status_axes": dict(policy["status_axes"]),
            "summary": _matrix_summary(
                piece_rows, cards, interaction_rows, rule_index
            ),
            "universal_systems": {
                system_id: _system_status(class_ids, piece_rows)
                for system_id, class_ids in sorted(
                    policy["universal_system_classes"].items()
                )
            },
            "rule_index": dict(rule_index),
            "pieces": piece_rows,
            "complete_snapshot_claimed": False,
        }
    )


def _build_indexes(
    *,
    cards: list[dict[str, Any]],
    interaction_rows: list[dict[str, Any]],
    matrix: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    card_index = _with_fingerprint(
        {
            "schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
            "algorithm_version": "reusable-piece-card-index-v1",
            "profile": policy["profile"],
            "matrix_fingerprint": matrix["fingerprint"],
            "cards_considered": len(cards),
            "unclassified_material_spans": 0,
            "cards": cards,
        }
    )
    interactions = _with_fingerprint(
        {
            "schema_version": REUSABLE_PIECE_SCHEMA_VERSION,
            "algorithm_version": "reusable-piece-interactions-v4",
            "profile": policy["profile"],
            "matrix_fingerprint": matrix["fingerprint"],
            "summary": {
                "applicable_piece_pairs": len(interaction_rows),
                "covered_piece_pairs": sum(
                    bool(row["covered"]) for row in interaction_rows
                ),
                "covered_runtime_composition_pairs": sum(
                    "runtime_composition"
                    in row["evidence_assurance_kinds"]
                    for row in interaction_rows
                ),
                "covered_fail_closed_runtime_admission_pairs": sum(
                    "fail_closed_runtime_admission"
                    in row["evidence_assurance_kinds"]
                    for row in interaction_rows
                ),
                "applicable_high_risk_pairs": sum(
                    bool(row["high_risk"]) for row in interaction_rows
                ),
                "covered_high_risk_pairs": sum(
                    bool(row["high_risk"] and row["covered"])
                    for row in interaction_rows
                ),
                "covered_high_risk_runtime_composition_pairs": sum(
                    bool(
                        row["high_risk"]
                        and "runtime_composition"
                        in row["evidence_assurance_kinds"]
                    )
                    for row in interaction_rows
                ),
                "covered_high_risk_fail_closed_runtime_admission_pairs": sum(
                    bool(
                        row["high_risk"]
                        and "fail_closed_runtime_admission"
                        in row["evidence_assurance_kinds"]
                    )
                    for row in interaction_rows
                ),
            },
            "pairs": interaction_rows,
            "complete_snapshot_claimed": False,
        }
    )
    return card_index, interactions


def build_reusable_piece_artifacts(
    *,
    frontier: Mapping[str, Any],
    capability_registry: Mapping[str, Any],
    mechanics_registry: Mapping[str, Any],
    runtime_status: Mapping[str, Any],
    rules_index: Mapping[str, Any],
    oracle_coverage: Mapping[str, Any],
    program_coverage: Mapping[str, Any],
    architecture_audit: Mapping[str, Any],
    platform_status: Mapping[str, Any],
    policy: Mapping[str, Any],
    interaction_evidence: Mapping[str, Any],
    known_test_ids: Iterable[str],
    baseline: Mapping[str, Any] | None = None,
    ruling_counts: Mapping[str, int] | None = None,
) -> dict[str, dict[str, Any]]:
    validate_reusable_piece_policy(policy)
    if frontier.get("profile") != policy["profile"]:
        raise ValueError("Reusable-piece policy and frontier profiles differ")
    pieces: dict[str, _PieceAccumulator] = {}
    cards = _build_card_relations(frontier, policy, pieces)
    _attach_capability_inventory(capability_registry, policy, pieces)
    _attach_mechanic_inventory(mechanics_registry, pieces)
    _attach_runtime_inventory(runtime_status, policy, pieces)
    candidate_map = _attach_frontier_candidates(frontier, policy, pieces)
    ruling_counts = ruling_counts or {}
    for card in cards:
        oracle_id = str(card["oracle_id"])
        if int(ruling_counts.get(oracle_id, 0)) <= 0:
            continue
        for relation in card["pieces"]:
            pieces[str(relation["piece_id"])].ruling_cards.add(oracle_id)
    interaction_rows, per_piece_interactions = _build_interactions(
        cards,
        pieces,
        policy,
        interaction_evidence,
        known_test_ids=known_test_ids,
    )
    piece_rows = [
        _piece_record(
            pieces[piece_id],
            interaction_counts=per_piece_interactions.get(piece_id, {}),
            candidate_map=candidate_map,
        )
        for piece_id in sorted(pieces)
    ]
    rule_index = _build_rule_index(rules_index, piece_rows)
    snapshot = _pinned_snapshot(platform_status)
    matrix = _build_matrix(
        cards=cards,
        piece_rows=piece_rows,
        interaction_rows=interaction_rows,
        rule_index=rule_index,
        snapshot=snapshot,
        frontier=frontier,
        mechanics_registry=mechanics_registry,
        runtime_status=runtime_status,
        rules_index=rules_index,
        oracle_coverage=oracle_coverage,
        program_coverage=program_coverage,
        policy=policy,
        interaction_evidence=interaction_evidence,
    )
    card_index, interactions = _build_indexes(
        cards=cards,
        interaction_rows=interaction_rows,
        matrix=matrix,
        policy=policy,
    )
    complex_cards = _build_complex_card_benchmark(
        cards,
        piece_rows,
        policy,
        ruling_counts=ruling_counts,
        matrix_fingerprint=matrix["fingerprint"],
    )
    effective_baseline = (
        dict(baseline)
        if baseline is not None
        else build_program_baseline(
            matrix,
            interactions,
            oracle_coverage=oracle_coverage,
            program_coverage=program_coverage,
            capability_registry=capability_registry,
            architecture_audit=architecture_audit,
            platform_status=platform_status,
        )
    )
    validate_program_baseline(effective_baseline)
    for key, current in (
        ("rules_fingerprint", snapshot["comprehensive_rules"]["sha256"]),
        ("oracle_fingerprint", snapshot["oracle"]["sha256"]),
        ("rulings_fingerprint", snapshot["rulings"]["sha256"]),
    ):
        if effective_baseline[key] != current:
            raise ValueError(
                "Pinned snapshot changed; archive the durable program baseline "
                f"before replacing {key}"
            )
    delta = build_reusable_piece_delta(
        matrix,
        interactions,
        effective_baseline,
        oracle_coverage=oracle_coverage,
        program_coverage=program_coverage,
        architecture_audit=architecture_audit,
        policy=policy,
    )
    return {
        "matrix": matrix,
        "card_index": card_index,
        "interactions": interactions,
        "complex_cards": complex_cards,
        "baseline": effective_baseline,
        "delta": delta,
    }
