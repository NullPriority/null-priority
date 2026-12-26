from __future__ import annotations

"""Reanimation, library/hand selection, zone-move, return, and target-set cohort measurements."""

import re
from typing import (
    Any,
    Mapping,
)

from quorune.compiler.fixed_homogeneous_target_sets import (
    FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC,
)
from quorune.compiler.hand_inspection_templates import FIXED_HAND_INSPECTION_OPERATION
from quorune.compiler.reanimation_templates import FIXED_TARGET_REANIMATION_MECHANIC
from quorune.public_zone_moves import FIXED_OWNER_ZONE_MOVE_CAPABILITY
from quorune.rules.library_search_capability_shapes import (
    FIXED_LIBRARY_SEARCH_CAPABILITY_ID,
    FIXED_TYPE_TO_HAND_SEARCH_CAPABILITY_ID,
)
from quorune.rules.temporary_target_interactions import (
    TEMPORARY_TARGET_INTERACTION_CAPABILITY,
)
from quorune.work_selection_evidence import WorkSelectionCohortMeasurementError
from scripts.work_selection_cohort_common import (
    _additional_blocker_counts,
    _call_matches_probe as _matches_probe,
    _cohort_measurement_row,
    _cohort_reaches_floor,
    _compile_cohort_nodes,
    _compile_oracle_card as compile_oracle_card,
    _load_default_capability_registry as load_default_capability_registry,
    _pinned_cohort_record,
    _source_line,
)


_FIXED_OWNER_ZONE_MOVE_FAMILIES = frozenset(
    {
        "activated_effect:return",
        "activated_effect:unparsed-put-enchanted-creature",
        "activated_effect:unparsed-put-target-artifact",
        "activated_effect:unparsed-put-target-card",
        "activated_effect:unparsed-put-this-aura",
        "activated_effect:unparsed-put-this-creature",
        "activated_effect:unparsed-shuffle-enchanted-creature",
        "effect_clause:return",
        "effect_clause:unparsed-each-player-returns",
        "effect_clause:unparsed-put-target-artifact",
        "effect_clause:unparsed-put-target-creature",
        "effect_clause:unparsed-put-target-enchantment",
        "effect_clause:unparsed-put-target-face",
        "effect_clause:unparsed-put-target-land",
        "effect_clause:unparsed-put-target-nonland",
        "effect_clause:unparsed-put-target-permanent",
        "reference_binding:linked-result-reference",
    }
)


_FIXED_TARGET_SET_COMPOSITION_MECHANICS = {
    "fixed-effect-clause-sequence",
    "fixed-nonrepeating-modal",
    "fixed-optional-effect-choice",
}


def _fixed_single_object_reanimation_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed target and untapped source-self reanimation together."""

    def contains_target_reanimation(value: object) -> bool:
        if isinstance(value, Mapping):
            return value.get("op") == "reanimate" or any(
                contains_target_reanimation(child) for child in value.values()
            )
        if isinstance(value, (list, tuple)):
            return any(contains_target_reanimation(child) for child in value)
        return False

    def is_new_reanimation_node(node: Any) -> bool:
        if (
            FIXED_TARGET_REANIMATION_MECHANIC in node.mechanics
            and contains_target_reanimation(node.effects)
        ):
            return True
        return bool(
            node.template_id == "activated-self-zone-move-v1"
            and any(
                isinstance(effect, Mapping)
                and effect.get("op") == "self_zone_move"
                and effect.get("origin") == "graveyard"
                and effect.get("destination") == "battlefield"
                and effect.get("tapped") is False
                and effect.get("source_form") == "card"
                for effect in node.effects
            )
        )

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        oracle_text = str(record.oracle_text).casefold()
        if "graveyard" not in oracle_text or "battlefield" not in oracle_text:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous_by_id = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and previous_by_id.get(node.node_id, {}).get("status") != "exact"
            and is_new_reanimation_node(node)
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        exact_ability_gain += len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_ability_gain, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_restrictive_library_search_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact searches through the existing hidden-search owner."""

    registry = load_default_capability_registry()
    search_capabilities = {
        FIXED_LIBRARY_SEARCH_CAPABILITY_ID,
        FIXED_TYPE_TO_HAND_SEARCH_CAPABILITY_ID,
    }
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    one_additional = 0
    two_additional = 0
    for card in frontier.get("cards", []):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if "search your library" not in str(record.oracle_text).casefold():
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if search_capabilities.intersection(node.capability_dependencies)
            and previous.get(node.node_id, {}).get("status") != "exact"
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        existing_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        exact_ability_gain += max(0, len(compiled_exact) - existing_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += existing_exact
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        complete_cards += compiled.status == "exact"
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_ability_gain, residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": remaining_residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _target_group_maximum(node: Any) -> int:
    schema = node.target_schema
    if not isinstance(schema, Mapping):
        return 0
    for field in ("count", "max", "up_to"):
        value = schema.get(field)
        if type(value) is int:
            return value
    return 0


def _contains_fixed_library_selection(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("op") == "fixed_library_selection":
            return True
        return any(
            _contains_fixed_library_selection(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_library_selection(child) for child in value
        )
    return False


def _fixed_library_selection_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure complete promotions through the integrated partition owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_library_selection(node.to_dict())
            for ability in candidates
            for node in (nodes.get(str(ability.get("ability_id") or "")),)
        )
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), matched_abilities, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _contains_fixed_hand_inspection(value: Any) -> bool:
    if isinstance(value, Mapping):
        return bool(
            value.get("op") == FIXED_HAND_INSPECTION_OPERATION
            or any(
                _contains_fixed_hand_inspection(child)
                for child in value.values()
            )
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_fixed_hand_inspection(child) for child in value)
    return False


def _fixed_hand_inspection_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the integrated hidden-hand owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    residual_reduction = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = 0
        for ability in candidates:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability.get("source_line") or 0)
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            if face is not None and any(
                node.exact
                and node.span.line == source_line
                and _contains_fixed_hand_inspection(node.to_dict())
                for node in face.nodes
            ):
                represented += 1
        if not represented:
            continue
        matched_abilities += represented
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), matched_abilities, residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
    )


def _temporary_target_interaction_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Count current exact nodes, never lexical matches or old hand counts."""

    registry = load_default_capability_registry()
    abilities = residuals = 0
    remaining_by_card: dict[str, int] = {}
    complete: set[str] = set()
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card["oracle_id"])
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(f"Missing pinned card {oracle_id}")
        if "target " not in record.oracle_text.casefold() or "until end of turn" not in record.oracle_text.casefold():
            continue
        compiled = compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review")
        previous = {(str(a.get("face_id") or "front"), str(a.get("ability_id") or "")): a
                    for a in card.get("abilities", ())}
        promoted = {
            (face.face_id, node.node_id) for face in compiled.faces for node in face.nodes
            if node.exact and TEMPORARY_TARGET_INTERACTION_CAPABILITY in node.capability_dependencies
            and previous.get((face.face_id, node.node_id), {}).get("status") != "exact"
        }
        if not promoted:
            continue
        abilities += len(promoted)
        residuals += sum(len(a.get("residuals", ())) for identity, a in previous.items() if identity in promoted)
        remaining_by_card[oracle_id] = sum(
            a.get("status") != "exact" and identity not in promoted for identity, a in previous.items()
        )
        if compiled.status == "exact":
            complete.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete), abilities, residuals)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(remaining_by_card),
        complete_gain=len(complete),
        blocker_counts=_additional_blocker_counts(remaining_by_card),
        ability_gain=abilities,
        residual_reduction=residuals,
        reaches_floor=reaches_floor,
    )


def _fixed_homogeneous_target_set_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only direct plural target-set promotions through the full owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        candidates = []
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                ability.get("status") == "exact"
                or not family_ids
                or not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        # Every admitted production contains this plural-target phrase after
        # whitespace normalization, including activated and triggered bodies.
        if not re.search(
            r"\b(?:two|three|four|five|six)(?: other)? target\b",
            " ".join(" ".join((record.oracle_text, *(str(face.get("oracle_text") or "")
                                               for face in record.faces))).split()),
            re.IGNORECASE,
        ):
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = 0
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            mechanics = set(node.mechanics) if node is not None else set()
            if (
                node is None
                or not node.exact
                or FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC not in mechanics
                or mechanics.intersection(_FIXED_TARGET_SET_COMPOSITION_MECHANICS)
                or _target_group_maximum(node) < 2
            ):
                continue
            card_matches += 1
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), matched_abilities, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _is_fixed_targeted_return_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return "return " in normalized and "target " in normalized and bool(
        re.search(
            r"to (?:its|their) owner['’]s hand\b",
            normalized,
        )
        or re.search(
            r"card from your graveyard to your hand\b",
            normalized,
        )
    )


def _fixed_targeted_return_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated expanded target predicates on existing return owners."""

    registry = load_default_capability_registry()
    return_capabilities = {
        "card.return.own_graveyard_to_owner_hand",
        "permanent.return.owner_hand",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = tuple(
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _is_fixed_targeted_return_candidate(
                _source_line(record, ability)
            )
        )
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        matched = tuple(
            ability
            for ability in candidates
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and return_capabilities.intersection(
                    node.capability_dependencies
                )
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        matched_residuals += sum(
            len(ability.get("residuals", ())) for ability in matched
        )
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), matched_abilities, matched_residuals)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_residuals,
        reaches_floor=reaches_floor,
    )


def _is_fixed_owner_zone_move_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return bool(
        re.search(r"\b(?:put|return|returns|shuffle)\b", normalized)
        and re.search(r"\bowner['’]s\b", normalized)
    )


def _fixed_owner_zone_move_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact owner-destination moves through existing runtime owners."""

    registry = load_default_capability_registry()
    exact_ability_gain = 0
    expected_residual_reduction = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        blockers = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        source_candidate = any(
            ability.get("status") != "exact"
            and _is_fixed_owner_zone_move_candidate(_source_line(record, ability))
            for ability in card.get("abilities", ())
        )
        if not (
            source_candidate
            or blockers.intersection(_FIXED_OWNER_ZONE_MOVE_FAMILIES)
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = sum(
            node.exact
            and FIXED_OWNER_ZONE_MOVE_CAPABILITY
            in node.capability_dependencies
            for face in compiled.faces
            for node in face.nodes
        )
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        ability_gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        if not represented or not (ability_gain or residual_reduction):
            continue
        matched_cards[oracle_id] = len(
            blockers - member_ids
        )
        exact_ability_gain += ability_gain
        expected_residual_reduction += residual_reduction
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), exact_ability_gain, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
    )


def _is_public_object_movement_candidate(text: str) -> bool:
    normalized = " ".join(text.casefold().split())
    return bool(
        (
            " from your hand onto the battlefield" in normalized
            and "put " in normalized
        )
        or re.search(
            r"\b(?:return|put|exile)\b.*\b(?:all|each)\b",
            normalized,
        )
        or (
            "target player's graveyard" in normalized
            and "exile" in normalized
        )
        or re.search(
            r"\b(?:tap|untap)\b.*\b(?:all|each)\b",
            normalized,
        )
    )


def _public_object_movement_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact fixed public movement through the shared object owners."""

    registry = load_default_capability_registry()
    capability_ids = {
        "permanent.tap_state.fixed_set",
        "zone.move.fixed_private_hand_choice",
        "zone.move.fixed_public_set",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if not _is_public_object_movement_candidate(
            str(record.oracle_text or "")
        ):
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            ): ability
            for ability in card.get("abilities", ())
        }
        represented = tuple(
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and previous.get((face.face_id, node.node_id), {}).get("status")
            != "exact"
            and capability_ids.intersection(node.capability_dependencies)
        )
        if not represented:
            continue
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        gain = max(0, current_exact - previous_exact)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        if not (gain or reduced):
            continue
        remaining = sum(
            not node.exact
            for face in compiled.faces
            for node in face.nodes
        )
        matched_cards[oracle_id] = remaining
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(matched_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or exact_ability_gain >= int(coverage["minimum_exact_ability_gain"])
        or residual_reduction
        >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(
                matched_cards.values()
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )
