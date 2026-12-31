from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .interactions import _PIECE_ID
from .policy import (
    _ASSURANCE_RANK,
    _COMPILER_RANK,
    _RUNTIME_RANK,
    _hash,
    _slug,
)


def _class_for_prefix(
    value: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    fallback: str,
) -> str:
    for row in rows:
        if value.startswith(str(row["prefix"])):
            return str(row["class_id"])
    return fallback


def _relation_for_capability(capability_id: str) -> str:
    if ".prevention." in capability_id or capability_id.startswith(
        "protection."
    ):
        return "prevents"
    if ".replacement." in capability_id:
        return "replaces"
    if capability_id.startswith("continuous."):
        return "modifies"
    if capability_id.startswith("attachment."):
        return "links"
    if capability_id.startswith("target."):
        return "observes"
    if capability_id.startswith(("format.", "variant.")):
        return "requires_profile_support"
    if capability_id.startswith(
        ("damage.", "draw.", "life.", "counter.", "token.", "zone.")
    ):
        return "produces"
    return "intrinsically_consumes"


def _relation_for_family(family_id: str) -> str:
    base = family_id.split(":", 1)[0]
    return {
        "replacement": "replaces",
        "continuous_layer": "modifies",
        "static_clause": "modifies",
        "copy_or_face": "copies",
        "reference_binding": "links",
        "unsupported_profile": "requires_profile_support",
        "multiplayer": "requires_profile_support",
        "event_binding": "observes",
        "effect_clause": "produces",
        "activated_effect": "produces",
        "zone_transition": "produces",
    }.get(base, "intrinsically_consumes")


def _piece_id_for_family(family_id: str) -> str:
    base, detail = family_id.split(":", 1)
    if detail.startswith("unparsed-"):
        # The frontier retains precise Oracle-clause clusters. Those clusters
        # are useful harvest evidence, but each prose prefix is not a reusable
        # rule primitive. Inventory the shared missing grammar boundary while
        # preserving every raw family ID on that piece for drill-down.
        detail = "unparsed-clause-grammar"
    return f"residual.{_slug(base)}.{_slug(detail)}"


def _corpus_status(exact: int, residual: int) -> str:
    if exact and residual:
        return "mixed"
    if exact:
        return "exact_ability_use"
    if residual:
        return "residual_use"
    return "unused"


@dataclass
class _PieceAccumulator:
    piece_id: str
    class_id: str
    label: str
    source_kinds: set[str] = field(default_factory=set)
    source_ids: dict[str, set[str]] = field(
        default_factory=lambda: defaultdict(set)
    )
    rule_ids: set[str] = field(default_factory=set)
    implementation_components: set[str] = field(default_factory=set)
    test_ids: set[str] = field(default_factory=set)
    interaction_test_ids: set[str] = field(default_factory=set)
    blockers: set[str] = field(default_factory=set)
    relation_counts: Counter[str] = field(default_factory=Counter)
    cards: set[str] = field(default_factory=set)
    exact_cards: set[str] = field(default_factory=set)
    residual_cards: set[str] = field(default_factory=set)
    abilities: set[str] = field(default_factory=set)
    exact_abilities: set[str] = field(default_factory=set)
    residual_occurrences: set[str] = field(default_factory=set)
    sole_blocker_cards: set[str] = field(default_factory=set)
    one_additional_blocker_cards: set[str] = field(default_factory=set)
    two_additional_blocker_cards: set[str] = field(default_factory=set)
    override_cards: set[str] = field(default_factory=set)
    ruling_cards: set[str] = field(default_factory=set)
    compiler_status: str = "unrecognized"
    runtime_status: str = "absent"
    assurance_status: str = "untested"
    frontier_family_ids: set[str] = field(default_factory=set)

    def promote_compiler(self, status: str) -> None:
        if _COMPILER_RANK[status] > _COMPILER_RANK[self.compiler_status]:
            self.compiler_status = status

    def promote_runtime(self, status: str) -> None:
        if _RUNTIME_RANK[status] > _RUNTIME_RANK[self.runtime_status]:
            self.runtime_status = status

    def promote_assurance(self, status: str) -> None:
        if _ASSURANCE_RANK[status] > _ASSURANCE_RANK[self.assurance_status]:
            self.assurance_status = status


def _ensure_piece(
    pieces: dict[str, _PieceAccumulator],
    piece_id: str,
    *,
    class_id: str,
    label: str,
    source_kind: str,
    source_id: str,
) -> _PieceAccumulator:
    if not _PIECE_ID.fullmatch(piece_id):
        raise ValueError(f"Invalid reusable piece ID: {piece_id}")
    if source_kind == "frontier_family" and ":unparsed-" in source_id:
        label = (
            source_id.split(":", 1)[0]
            + ": unparsed Oracle-clause grammar"
        )
    existing = pieces.get(piece_id)
    if existing is None:
        existing = _PieceAccumulator(piece_id, class_id, label)
        pieces[piece_id] = existing
    elif existing.class_id != class_id:
        raise ValueError(
            f"Reusable piece {piece_id} has conflicting classes "
            f"{existing.class_id!r} and {class_id!r}"
        )
    existing.source_kinds.add(source_kind)
    existing.source_ids[source_kind].add(source_id)
    return existing


def _capability_statuses(row: Mapping[str, Any]) -> tuple[str, str]:
    status = str(row.get("status") or "unclassified")
    components = list(row.get("implementation_components") or ())
    runtime = "represented" if components else "absent"
    assurance = "untested"
    if status in {"tested", "interaction_tested", "trusted"}:
        assurance = "tested"
    if row.get("interaction_tests"):
        assurance = "interaction_tested"
    if status == "trusted":
        runtime = "compositional"
        assurance = "trusted"
    return runtime, assurance


def _mechanic_statuses(row: Mapping[str, Any]) -> tuple[str, str]:
    status = str(row.get("coverage_status") or "unclassified")
    if status == "trusted":
        return "compositional", "trusted"
    if status == "tested":
        return "represented", "tested"
    if status in {"partial", "implemented"}:
        return "represented", "untested"
    return "absent", "untested"


def _ability_piece_relations(
    ability: Mapping[str, Any],
    policy: Mapping[str, Any],
) -> list[tuple[str, str, str, str, str]]:
    """Return piece, relation, class, source kind, and source ID."""

    result: list[tuple[str, str, str, str, str]] = []
    kind = str(ability.get("kind") or "unknown")
    result.append(
        (
            f"compiler.node.{_slug(kind)}",
            "intrinsically_consumes",
            "compiler_cardprogram",
            "compiler_node_kind",
            kind,
        )
    )
    template_id = ability.get("template_id")
    if isinstance(template_id, str) and template_id:
        result.append(
            (
                f"compiler.template.{_slug(template_id)}",
                "derives",
                "compiler_cardprogram",
                "compiler_template",
                template_id,
            )
        )
    blockers = ability.get("blockers")
    blocker_map = blockers if isinstance(blockers, Mapping) else {}
    for capability_id in blocker_map.get("capability_ids", ()):
        capability_id = str(capability_id)
        class_id = _class_for_prefix(
            capability_id,
            policy["capability_prefix_classes"],
            fallback="actions_permissions",
        )
        result.append(
            (
                f"capability.{capability_id}",
                _relation_for_capability(capability_id),
                class_id,
                "capability",
                capability_id,
            )
        )
    for mechanic_id in blocker_map.get("mechanic_ids", ()):
        mechanic_id = str(mechanic_id)
        result.append(
            (
                f"mechanic.{_slug(mechanic_id)}",
                "intrinsically_consumes",
                "keyword_mechanics",
                "mechanic",
                mechanic_id,
            )
        )
    for family_id in blocker_map.get("canonical_family_ids", ()):
        family_id = str(family_id)
        base = family_id.split(":", 1)[0]
        class_id = str(
            policy["residual_family_classes"].get(
                base, "compiler_cardprogram"
            )
        )
        result.append(
            (
                _piece_id_for_family(family_id),
                _relation_for_family(family_id),
                class_id,
                "frontier_family",
                family_id,
            )
        )
    return result


def _build_card_relations(
    frontier: Mapping[str, Any],
    policy: Mapping[str, Any],
    pieces: dict[str, _PieceAccumulator],
) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    relation_types = set(policy["relation_types"])
    unclassified = 0
    for card in frontier.get("cards", ()):
        oracle_id = str(card["oracle_id"])
        card_relations: dict[str, dict[str, set[str]]] = defaultdict(
            lambda: {"relations": set(), "ability_ids": set()}
        )
        blocker_piece_ids: set[str] = set()
        minimum_families = set(card.get("minimum_known_blocker_set") or ())
        for ability in card.get("abilities", ()):
            ability_id = str(ability["ability_id"])
            status = str(ability.get("status") or "unresolved")
            relations = _ability_piece_relations(ability, policy)
            if not relations:
                unclassified += 1
                continue
            for piece_id, relation, class_id, source_kind, source_id in relations:
                if relation not in relation_types:
                    raise ValueError(f"Unknown reusable-piece relation: {relation}")
                piece = _ensure_piece(
                    pieces,
                    piece_id,
                    class_id=class_id,
                    label=source_id,
                    source_kind=source_kind,
                    source_id=source_id,
                )
                piece.cards.add(oracle_id)
                piece.abilities.add(ability_id)
                piece.relation_counts[relation] += 1
                if status == "exact":
                    piece.exact_cards.add(oracle_id)
                    piece.exact_abilities.add(ability_id)
                    piece.promote_compiler("validated")
                    if source_kind in {"compiler_node_kind", "compiler_template"}:
                        piece.promote_runtime("represented")
                        piece.promote_assurance("tested")
                else:
                    piece.residual_cards.add(oracle_id)
                    piece.promote_compiler(
                        "lowered"
                        if status == "lowerable_untrusted"
                        else "segmented"
                    )
                if source_kind == "frontier_family":
                    piece.frontier_family_ids.add(source_id)
                    blocker_piece_ids.add(piece_id)
                card_relations[piece_id]["relations"].add(relation)
                card_relations[piece_id]["ability_ids"].add(ability_id)
            for residual in ability.get("residuals", ()):
                residual_id = str(residual["residual_id"])
                for family_id in residual.get("family_ids", ()):
                    piece_id = _piece_id_for_family(str(family_id))
                    if piece_id in pieces:
                        pieces[piece_id].residual_occurrences.add(
                            f"{oracle_id}:{residual_id}"
                        )
        for family_id in minimum_families:
            piece_id = _piece_id_for_family(str(family_id))
            piece = pieces.get(piece_id)
            if piece is None:
                continue
            additional = len(minimum_families) - 1
            if additional == 0:
                piece.sole_blocker_cards.add(oracle_id)
            elif additional == 1:
                piece.one_additional_blocker_cards.add(oracle_id)
            elif additional == 2:
                piece.two_additional_blocker_cards.add(oracle_id)
        if card.get("card_program_trust_basis") in {
            "legacy_reviewed",
            "mixed",
        }:
            for piece_id in card_relations:
                pieces[piece_id].override_cards.add(oracle_id)
        cards.append(
            {
                "oracle_id": oracle_id,
                "card_name": str(card["card_name"]),
                "oracle_ir_status": str(card["oracle_ir_status"]),
                "card_program_status": str(card["card_program_status"]),
                "card_program_trust_basis": card.get(
                    "card_program_trust_basis"
                ),
                "material_ability_count": int(card["material_ability_count"]),
                "exact_ability_count": int(card["exact_ability_count"]),
                "minimum_blocker_piece_ids": sorted(blocker_piece_ids),
                "pieces": [
                    {
                        "piece_id": piece_id,
                        "relation_types": sorted(values["relations"]),
                        "ability_ids": sorted(values["ability_ids"]),
                    }
                    for piece_id, values in sorted(card_relations.items())
                ],
            }
        )
    if unclassified:
        raise ValueError(
            f"Reusable-piece inventory left {unclassified} abilities unclassified"
        )
    return cards


def _attach_capability_inventory(
    capabilities: Mapping[str, Any],
    policy: Mapping[str, Any],
    pieces: dict[str, _PieceAccumulator],
) -> None:
    for row in capabilities.get("capabilities", ()):
        capability_id = str(row["id"])
        class_id = _class_for_prefix(
            capability_id,
            policy["capability_prefix_classes"],
            fallback="actions_permissions",
        )
        piece = _ensure_piece(
            pieces,
            f"capability.{capability_id}",
            class_id=class_id,
            label=capability_id,
            source_kind="capability",
            source_id=capability_id,
        )
        piece.rule_ids.update(str(value) for value in row.get("official_rules", ()))
        piece.implementation_components.update(
            str(value) for value in row.get("implementation_components", ())
        )
        for evidence_key in (
            "positive_tests",
            "negative_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            piece.test_ids.update(str(value) for value in row.get(evidence_key, ()))
        piece.interaction_test_ids.update(
            str(value) for value in row.get("interaction_tests", ())
        )
        piece.test_ids.update(piece.interaction_test_ids)
        piece.blockers.update(str(value) for value in row.get("blockers", ()))
        runtime, assurance = _capability_statuses(row)
        piece.promote_runtime(runtime)
        piece.promote_assurance(assurance)
        if piece.cards:
            piece.promote_compiler(
                "validated" if piece.exact_abilities else "typed"
            )


def _attach_mechanic_inventory(
    mechanics: Mapping[str, Any],
    pieces: dict[str, _PieceAccumulator],
) -> None:
    for row in mechanics.get("mechanics", ()):
        mechanic_id = str(row["mechanic_id"])
        piece = _ensure_piece(
            pieces,
            f"mechanic.{_slug(mechanic_id)}",
            class_id="keyword_mechanics",
            label=str(row.get("official_name") or mechanic_id),
            source_kind="mechanic",
            source_id=mechanic_id,
        )
        piece.label = str(row.get("official_name") or mechanic_id)
        piece.rule_ids.update(str(value) for value in row.get("rule_references", ()))
        component = row.get("implementation_component")
        if isinstance(component, str) and component:
            piece.implementation_components.add(component)
        mechanic_tests = {
            str(value) for value in row.get("test_ids", ())
        }
        piece.test_ids.update(mechanic_tests)
        # A test intentionally cited by both a mechanic contract and another
        # reusable piece is pairwise interaction evidence, not merely two
        # unrelated unit-test citations. Coverage still requires the exact
        # same stable test ID on both sides of an applicable card-level pair.
        piece.interaction_test_ids.update(mechanic_tests)
        runtime, assurance = _mechanic_statuses(row)
        piece.promote_runtime(runtime)
        piece.promote_assurance(assurance)
        if piece.cards:
            piece.promote_compiler(
                "validated" if piece.exact_abilities else "parsed"
            )


def _attach_runtime_inventory(
    runtime_status: Mapping[str, Any],
    policy: Mapping[str, Any],
    pieces: dict[str, _PieceAccumulator],
) -> None:
    for collection, source_kind in (
        ("semantic_handlers", "runtime_handler"),
        ("runtime_components", "runtime_component"),
    ):
        for row in runtime_status.get(collection, ()):
            handler_id = str(row.get("handler_id") or "")
            operation = str(row.get("operation") or "")
            family = str(row.get("family") or "")
            source_id = handler_id or operation or family
            if not source_id:
                raise ValueError("Runtime inventory row has no stable identity")
            class_id = _class_for_prefix(
                family,
                policy["runtime_family_classes"],
                fallback="one_shot_effects",
            )
            semantic_id = operation or family or handler_id
            piece = _ensure_piece(
                pieces,
                f"runtime.operation.{_slug(semantic_id)}",
                class_id=class_id,
                label=semantic_id,
                source_kind=source_kind,
                source_id=source_id,
            )
            piece.rule_ids.update(
                str(value) for value in row.get("rule_references", ())
            )
            piece.implementation_components.add(handler_id or source_id)
            closure = row.get("capability_closure")
            trusted = bool(
                isinstance(closure, Mapping) and closure.get("trusted")
            )
            piece.promote_runtime(
                "compositional" if trusted else "represented"
            )
            piece.promote_assurance("tested" if trusted else "untested")
            piece.promote_compiler("lowered")
            for capability_id in row.get("capability_dependencies", ()):
                capability_id = str(capability_id)
                capability_piece = pieces.get(f"capability.{capability_id}")
                if capability_piece is None:
                    class_for_capability = _class_for_prefix(
                        capability_id,
                        policy["capability_prefix_classes"],
                        fallback="actions_permissions",
                    )
                    capability_piece = _ensure_piece(
                        pieces,
                        f"capability.{capability_id}",
                        class_id=class_for_capability,
                        label=capability_id,
                        source_kind="capability",
                        source_id=capability_id,
                    )
                capability_piece.source_ids[source_kind].add(source_id)
                capability_piece.implementation_components.add(
                    handler_id or source_id
                )


def _attach_frontier_candidates(
    frontier: Mapping[str, Any],
    policy: Mapping[str, Any],
    pieces: dict[str, _PieceAccumulator],
) -> dict[str, Mapping[str, Any]]:
    candidates: dict[str, Mapping[str, Any]] = {}
    for row in frontier.get("family_candidates", ()):
        family_id = str(row["family_id"])
        candidates[family_id] = row
        piece_id = _piece_id_for_family(family_id)
        base = family_id.split(":", 1)[0]
        piece = _ensure_piece(
            pieces,
            piece_id,
            class_id=str(
                policy["residual_family_classes"].get(
                    base, "compiler_cardprogram"
                )
            ),
            label=family_id,
            source_kind="frontier_family",
            source_id=family_id,
        )
        piece.frontier_family_ids.add(family_id)
        piece.blockers.update(
            str(value) for value in row.get("prerequisite_capabilities", ())
        )
    return candidates


def _interaction_status(counts: Mapping[str, int]) -> str:
    if not counts.get("applicable"):
        return "unknown"
    if (
        counts.get("high_risk_applicable")
        and counts.get("high_risk_applicable")
        == counts.get("high_risk_covered")
    ):
        return "high_risk_covered"
    if counts.get("covered"):
        return "pairwise_covered"
    return "unknown"


def _piece_record(
    piece: _PieceAccumulator,
    *,
    interaction_counts: Mapping[str, int],
    candidate_map: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    exact_ability_count = len(piece.exact_abilities)
    residual_occurrences = len(piece.residual_occurrences)
    status = {
        "inventory": "inventoried",
        "compiler": piece.compiler_status,
        "runtime": piece.runtime_status,
        "assurance": piece.assurance_status,
        "corpus": _corpus_status(exact_ability_count, residual_occurrences),
        "interaction": _interaction_status(interaction_counts),
    }
    frontier_rows = [
        candidate_map[family_id]
        for family_id in sorted(piece.frontier_family_ids)
        if family_id in candidate_map
    ]
    frontier_summary = {
        "family_ids": sorted(piece.frontier_family_ids),
        "material_occurrences": sum(
            int(row.get("occurrences") or 0) for row in frontier_rows
        ),
        "affected_cards": len(piece.residual_cards),
        "sole_blocker_cards": len(piece.sole_blocker_cards),
        "one_additional_blocker_cards": len(
            piece.one_additional_blocker_cards
        ),
        "two_additional_blocker_cards": len(
            piece.two_additional_blocker_cards
        ),
        "expected_exact_card_gain": sum(
            int(row.get("expected_exact_card_gain") or 0)
            for row in frontier_rows
        ),
        "expected_exact_ability_gain": sum(
            int(row.get("expected_exact_ability_gain") or 0)
            for row in frontier_rows
        ),
        "interaction_risks": sorted(
            {
                str(row.get("interaction_risk"))
                for row in frontier_rows
                if row.get("interaction_risk")
            }
        ),
    }
    record = {
        "piece_id": piece.piece_id,
        "class_id": piece.class_id,
        "label": piece.label,
        "source_kinds": sorted(piece.source_kinds),
        "source_ids": {
            key: sorted(values)
            for key, values in sorted(piece.source_ids.items())
        },
        "rule_ids": sorted(piece.rule_ids),
        "implementation_components": sorted(piece.implementation_components),
        "test_ids": sorted(piece.test_ids),
        "interaction_test_ids": sorted(piece.interaction_test_ids),
        "blockers": sorted(piece.blockers),
        "status": status,
        "relation_counts": dict(sorted(piece.relation_counts.items())),
        "counts": {
            "distinct_oracle_ids": len(piece.cards),
            "material_abilities": len(piece.abilities),
            "exact_cards": len(piece.exact_cards),
            "exact_abilities": exact_ability_count,
            "residual_cards": len(piece.residual_cards),
            "residual_occurrences": residual_occurrences,
            "override_cards": len(piece.override_cards),
            "cards_with_official_rulings": len(piece.ruling_cards),
            "applicable_interaction_pairs": int(
                interaction_counts.get("applicable") or 0
            ),
            "covered_interaction_pairs": int(
                interaction_counts.get("covered") or 0
            ),
            "applicable_high_risk_interactions": int(
                interaction_counts.get("high_risk_applicable") or 0
            ),
            "covered_high_risk_interactions": int(
                interaction_counts.get("high_risk_covered") or 0
            ),
        },
        "frontier": frontier_summary,
    }
    record["fingerprint"] = _hash(record)
    return record
