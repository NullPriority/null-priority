from __future__ import annotations

"""Characteristic, public-query, static-condition, declaration, and action-legality cohort measurements."""

import re
from typing import (
    Any,
    Mapping,
)

from quorune.abilities import (
    ActivationConditionKind,
    parse_activated_abilities,
)
from quorune.activation_condition_model import (
    ACTIVATION_PHASE_CONDITION_CAPABILITY,
    ACTIVATION_PUBLIC_QUERY_CAPABILITY,
)
from quorune.compiler.continuous_templates import (
    fixed_power_toughness_anthem_handler,
    fixed_public_state_characteristics_handler,
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_query_quoted_ability_text,
)
from quorune.compiler.declaration_nodes import (
    fixed_declaration_fragment_sequence,
    fixed_static_declaration_grant_handler,
)
from quorune.compiler.direct_target import DirectPermanentTargetSpec
from quorune.compiler.fixed_public_characteristic_sets import (
    fixed_public_characteristic_set_effect_template,
)
from quorune.compiler.untap_step_templates import static_untap_step_handler
from quorune.oracle_ir import _without_parenthetical_reminder
from quorune.query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY
from scripts.work_selection_cohort_common import (
    _additional_blocker_counts,
    _call_matches_probe as _matches_probe,
    _cohort_measurement_row,
    _cohort_reaches_floor,
    _compile_cohort_nodes,
    _compile_oracle_card as compile_oracle_card,
    _load_default_capability_registry as load_default_capability_registry,
    _pinned_cohort_record,
    _source_face_context,
    _source_line,
)
from scripts.work_selection_cohort_matchers import (
    _matches_query_self_characteristic_probe,
)
from scripts.work_selection_cohort_probes import _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION


def _public_static_action_legality_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact nodes through the shared static action-legality owners."""

    handler_ids = {
        "restriction.activation.fixed-public.v1",
        "rule.cast.limit.once-per-turn.v1",
        "rule.cast.prohibition.fixed-public.v1",
        "rule.cast.timing.fixed-query.v1",
        "rule.stack.uncounterable.fixed-query.v1",
    }
    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    residual_reduction = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", ())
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
        represented = [
            ability
            for ability in candidates
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and any(
                    descriptor.get("handler_id") in handler_ids
                    for descriptor in node.handlers
                )
            )
        ]
        if not represented:
            continue
        matched_abilities += len(represented)
        residual_reduction += sum(
            max(1, len(ability.get("residuals", ())))
            for ability in represented
        )
        remaining = sum(
            not node.exact
            for face in compiled.faces
            for node in face.nodes
        )
        matched_cards[oracle_id] = remaining
        complete_cards += compiled.status == "exact"
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, matched_abilities, residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
    )


def _fixed_activation_zone_change_predicate_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only matched activation costs whose compiled node is exact."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    cards_with_unmatched_member_ability: set[str] = set()
    compiled_exact_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            if not _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            ):
                cards_with_unmatched_member_ability.add(oracle_id)
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        matched_node_ids: set[str] = set()
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is not None
                and node.exact
                and node.kind == "activated_ability"
            ):
                matched_node_ids.add(node.node_id)
            else:
                cards_with_unmatched_member_ability.add(oracle_id)
        card_matches = len(matched_node_ids)
        if not card_matches:
            continue
        matched_abilities += card_matches
        matched_cards[oracle_id] = len(
            set(card.get("minimum_known_blocker_set", [])) - member_ids
        )
        if compiled.status == "exact":
            compiled_exact_cards.add(oracle_id)
    complete_cards = sum(
        count == 0
        and oracle_id not in cards_with_unmatched_member_ability
        and oracle_id in compiled_exact_cards
        for oracle_id, count in matched_cards.items()
    )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, matched_abilities, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _fixed_source_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed source and newly shared target characteristic effects."""

    return _characteristic_target_measurement(
        frontier=frontier,
        bundle_id=bundle_id,
        probe_id=probe_id,
        cards_by_oracle_id=cards_by_oracle_id,
        coverage=coverage,
        cohort_fingerprint=cohort_fingerprint,
        member_ids=member_ids,
    )


def _characteristic_target_candidate_accounting(
    *,
    exact_ability_gain: int,
    existing_exact_siblings: int,
    remaining_residual_siblings: int,
    complete_cards: int,
    matched_card_count: int,
    residual_reduction: int,
    excluded_by_unsupported_sibling: int,
    excluded_by_unsupported_grammar: int,
) -> dict[str, int]:
    """Build shared candidate accounting for characteristic target probes."""

    return {
        "affected_oracle_carriers": exact_ability_gain,
        "existing_exact_sibling_nodes": existing_exact_siblings,
        "remaining_residual_sibling_nodes": remaining_residual_siblings,
        "trusted_program_transitions": complete_cards,
        "unresolved_program_transitions": matched_card_count - complete_cards,
        "expected_oracle_residual_reduction": residual_reduction,
        "expected_card_program_residual_reduction": residual_reduction,
        "newly_applicable_high_risk_pairs": 0,
        "cards_excluded_by_unsupported_sibling": excluded_by_unsupported_sibling,
        "cards_excluded_by_unsupported_grammar": excluded_by_unsupported_grammar,
    }


def _measure_qualified_characteristic_targets(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure qualified-target fixed characteristic effects."""

    registry = load_default_capability_registry()
    template_ids = {
        "fixed-target-characteristics-until-end-of-turn-v1",
        "fixed-target-counter-characteristics-sequence-v1",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        broad = any(
            "until end of turn" in line.casefold()
            and "target " in line.casefold()
            and any(marker in line.casefold() for marker in (" gets ", " gains "))
            for line in str(record.oracle_text).splitlines()
        )
        if not broad or card.get("oracle_ir_status") == "exact":
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous = {
            str(ability.get("ability_id") or ""): ability
            for ability in card.get("abilities", ())
        }
        represented = []
        for face in compiled.faces:
            for node in face.nodes:
                if (
                    not node.exact
                    or node.template_id not in template_ids
                    or previous.get(node.node_id, {}).get("status") == "exact"
                ):
                    continue
                try:
                    target = DirectPermanentTargetSpec.from_target_schema(
                        node.target_schema  # type: ignore[arg-type]
                    )
                except (TypeError, ValueError):
                    continue
                if target.uses_compound_characteristics or target.source_exclusion:
                    represented.append(node)
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        prior_exact = sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        compiled_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        exact_ability_gain += max(0, compiled_exact - prior_exact)
        remaining = [
            node for face in compiled.faces for node in face.nodes if not node.exact
        ]
        existing_exact_siblings += prior_exact
        remaining_residual_siblings += len(remaining)
        complete_cards += compiled.status == "exact"
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = _cohort_reaches_floor(
        coverage, complete_cards, exact_ability_gain, residual_reduction
    )
    return _cohort_measurement_row(
        bundle_id,
        probe_id,
        cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting=_characteristic_target_candidate_accounting(
            exact_ability_gain=exact_ability_gain,
            existing_exact_siblings=existing_exact_siblings,
            remaining_residual_siblings=remaining_residual_siblings,
            complete_cards=complete_cards,
            matched_card_count=len(matched_cards),
            residual_reduction=residual_reduction,
            excluded_by_unsupported_sibling=len(matched_cards) - complete_cards,
            excluded_by_unsupported_grammar=len(broad_cards - set(matched_cards)),
        ),
    )


def _measure_member_characteristic_targets(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure member-scoped fixed source and target characteristic effects."""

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
    unsupported_grammar_cards: set[str] = set()
    template_ids = {
        "fixed-source-characteristics-until-end-of-turn-v1",
        "fixed-target-characteristics-until-end-of-turn-v1",
    }

    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidate_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and (
                family_ids := {
                    str(value)
                    for value in ability.get("blockers", {}).get(
                        "canonical_family_ids", ()
                    )
                }
            )
            and family_ids.intersection(member_ids)
            and family_ids <= member_ids
        ]
        if not candidate_abilities:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        represented = [
            ability
            for ability in candidate_abilities
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and node.template_id in template_ids
            )
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(candidate_abilities):
            unsupported_grammar_cards.add(oracle_id)
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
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
    reaches_floor = _cohort_reaches_floor(
        coverage, complete_cards, exact_ability_gain, expected_residual_reduction
    )
    return _cohort_measurement_row(
        bundle_id,
        probe_id,
        cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting=_characteristic_target_candidate_accounting(
            exact_ability_gain=exact_ability_gain,
            existing_exact_siblings=existing_exact_sibling_nodes,
            remaining_residual_siblings=remaining_residual_sibling_nodes,
            complete_cards=complete_cards,
            matched_card_count=len(matched_cards),
            residual_reduction=expected_residual_reduction,
            excluded_by_unsupported_sibling=unsupported_sibling_cards,
            excluded_by_unsupported_grammar=len(unsupported_grammar_cards),
        ),
    )


def _characteristic_target_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
    member_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Measure source or qualified-target fixed characteristic effects."""

    if member_ids is None:
        return _measure_qualified_characteristic_targets(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    return _measure_member_characteristic_targets(
        frontier=frontier,
        bundle_id=bundle_id,
        probe_id=probe_id,
        member_ids=member_ids,
        cards_by_oracle_id=cards_by_oracle_id,
        coverage=coverage,
        cohort_fingerprint=cohort_fingerprint,
    )


def _fixed_public_declaration_condition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact public conditional declaration programs."""

    registry = load_default_capability_registry()
    broad_cards: set[str] = set()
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
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and member_ids.issubset(
                {
                    str(value)
                    for value in ability.get("blockers", {}).get(
                        "canonical_family_ids", ()
                    )
                }
            )
        ]
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        compiled, nodes = _compile_cohort_nodes(record, registry)
        represented = [
            nodes[str(ability.get("ability_id") or "")]
            for ability in candidates
            if str(ability.get("ability_id") or "") in nodes
            and nodes[str(ability.get("ability_id") or "")].exact
            and "combat.declaration.typed_components"
            in nodes[str(ability.get("ability_id") or "")]
            .capability_dependencies
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(represented)
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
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
        reaches_floor=reaches_floor and complete_cards > 0,
        candidate_accounting={
            "affected_oracle_carriers": sum(matched_cards.values()),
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
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _fixed_battlefield_query_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact static query characteristics through integrated owners."""

    registry = load_default_capability_registry()
    handler_ids = {
        "continuous.anthem.fixed-query.v2",
        "continuous.ability.fixed-query-keyword-grant.v1",
        "continuous.characteristics.fixed-query-grant.v1",
    }
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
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
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and any(
                descriptor.get("handler_id") in handler_ids
                for descriptor in node.handlers
            )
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


def _attached_characteristic_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure attached characteristics through the integrated compiler."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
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
                or not _matches_probe(
                    probe_id,
                    _source_line(record, ability),
                    card_record=record,
                    ability=ability,
                )
            ):
                continue
            candidates.append(ability)
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and any(
                descriptor.get("handler_id")
                == "continuous.attached.fixed-characteristics.v1"
                for descriptor in node.handlers
            )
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


def _could_be_fixed_controlled_characteristic(source: str) -> bool:
    normalized = " ".join(source.casefold().split())
    return (
        "until end of turn" in normalized
        and "you control" in normalized
        and any(
            marker in normalized
            for marker in (" gain ", " get ", " have ")
        )
    )


def _contains_fixed_controlled_characteristic_effect(value: Any) -> bool:
    if isinstance(value, Mapping):
        if (
            value.get("op")
            == "modify_all_matching_permanents_until_end_of_turn"
            and isinstance(value.get("keywords"), list)
            and bool(value["keywords"])
            and type(value.get("power")) is int
            and type(value.get("toughness")) is int
        ):
            return True
        return any(
            _contains_fixed_controlled_characteristic_effect(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_controlled_characteristic_effect(child)
            for child in value
        )
    return False


def _fixed_controlled_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated fixed controlled characteristic promotions."""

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
            and _could_be_fixed_controlled_characteristic(
                _source_line(record, ability)
            )
        ]
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_controlled_characteristic_effect(
                node.to_dict()
            )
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


_FIXED_PUBLIC_CHARACTERISTIC_SCOPE = re.compile(
    r"(?:All creatures|Creatures your opponents control|"
    r"Creatures target player controls|Attacking creatures(?: you control)?|"
    r"Blocking creatures(?: you control)?|Other attacking creatures|"
    r"Each other attacking creature) (?:get|gets|gain|gains) .+ "
    r"until end of turn\.?(?:\s*\([^)]*\))?$",
    re.IGNORECASE,
)


def _contains_fixed_public_characteristic_effect(value: Any) -> bool:
    if isinstance(value, Mapping):
        if (
            value.get("op")
            == "modify_all_matching_permanents_until_end_of_turn"
            and type(value.get("power")) is int
            and type(value.get("toughness")) is int
            and isinstance(value.get("predicate"), Mapping)
        ):
            return True
        return any(
            _contains_fixed_public_characteristic_effect(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_fixed_public_characteristic_effect(child)
            for child in value
        )
    return False


def _fixed_public_characteristic_set_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact public creature-set modifiers through the shared owner."""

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
            and _FIXED_PUBLIC_CHARACTERISTIC_SCOPE.search(
                _without_parenthetical_reminder(_source_line(record, ability))
            )
        ]
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and _contains_fixed_public_characteristic_effect(node.to_dict())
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


_PUBLIC_QUERY_EFFECT_AMOUNT_LINE = re.compile(
    r"(?:\b(?:gain|gains|lose|loses) (?:life equal to|"
    r"(?:[1-9]\d*|one|two|three|four|five) life for each)|"
    r"\bdeals (?:damage .* equal to the number of|"
    r"(?:[1-9]\d*|one|two|three|four|five) damage .* for each)|"
    r"\bDraw (?:a card for each|cards equal to the number of)|"
    r"\bCreate X .+ tokens?, where X is the number of)",
    re.IGNORECASE,
)


_PUBLIC_QUERY_CHARACTERISTIC_LINE = re.compile(
    r"\bgets [+-](?:X|\d+)/[+-](?:X|\d+).*"
    r"(?:where X is|for each)",
    re.IGNORECASE,
)


def _contains_public_query_effect_amount(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("kind") == "public_query_effect_amount":
            return True
        return any(
            _contains_public_query_effect_amount(child)
            for child in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(
            _contains_public_query_effect_amount(child) for child in value
        )
    return False


def _public_query_effect_amount_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure standalone query-derived amounts through existing effect owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and _PUBLIC_QUERY_EFFECT_AMOUNT_LINE.search(
                _without_parenthetical_reminder(_source_line(record, ability))
            )
        ]
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_ids = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and _contains_public_query_effect_amount(node.to_dict())
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in candidates
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", [])
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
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


def _contains_public_query_characteristic_modifier(value: Any) -> bool:
    if isinstance(value, Mapping):
        if value.get("op") == "modify_stats_until_end_of_turn":
            return any(
                isinstance(value.get(field), Mapping)
                and value[field].get("kind") == "public_query_effect_amount"
                for field in ("power", "toughness")
            )
        return any(
            _contains_public_query_characteristic_modifier(child)
            for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(
        _contains_public_query_characteristic_modifier(child)
        for child in value
    )


def _public_query_characteristic_modifier_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure query-scaled layer-7c results through existing typed owners."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if not _PUBLIC_QUERY_CHARACTERISTIC_LINE.search(
            str(record.oracle_text or "")
        ):
            continue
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
        matched_ids: set[tuple[str, str]] = set()
        for face in compiled.faces:
            for node in face.nodes:
                source_node_id = node.node_id
                if (
                    (face.face_id, source_node_id) not in previous
                    and source_node_id.endswith(":granted")
                ):
                    source_node_id = source_node_id.removesuffix(":granted")
                source_identity = (face.face_id, source_node_id)
                if (
                    node.exact
                    and previous.get(source_identity, {}).get("status")
                    != "exact"
                    and PUBLIC_QUERY_AMOUNT_CAPABILITY
                    in node.capability_dependencies
                    and "continuous.resolution.fixed_characteristics_until_end_of_turn"
                    in node.capability_dependencies
                    and (
                        _contains_public_query_characteristic_modifier(
                            node.effects
                        )
                        or _contains_public_query_characteristic_modifier(
                            node.target_schema
                        )
                    )
                ):
                    matched_ids.add(source_identity)
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", ())
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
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


def _public_activation_condition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure typed phase and public-query activation restrictions."""

    registry = load_default_capability_registry()
    new_kinds = {
        ActivationConditionKind.CONTROLLERS_UPKEEP,
        ActivationConditionKind.CONTROLLERS_TURN_BEFORE_ATTACKERS,
        ActivationConditionKind.PUBLIC_QUERY_COUNT,
    }
    new_capabilities = {
        ACTIVATION_PHASE_CONDITION_CAPABILITY,
        ACTIVATION_PUBLIC_QUERY_CAPABILITY,
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name = _source_face_context(record, ability)[0]
            parsed = parse_activated_abilities(
                card_name=source_name,
                oracle_text=_source_line(record, ability),
                keywords=record.keywords,
            )
            if any(
                condition.kind in new_kinds
                for activated in parsed
                for condition in activated.activation_conditions
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched_ids = {
            (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and new_capabilities.intersection(node.capability_dependencies)
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        matched_residuals += sum(
            len(ability.get("residuals", ()))
            for ability in candidates
            if (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            in matched_ids
        )
        remaining = sum(
            ability.get("status") != "exact"
            and (
                str(ability.get("face_id") or "front"),
                str(ability.get("ability_id") or ""),
            )
            not in matched_ids
            for ability in card.get("abilities", [])
        )
        matched_cards[oracle_id] = remaining
        if compiled.status == "exact":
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


def _public_static_condition_closure_candidate(
    *,
    record: Any,
    ability: Mapping[str, Any],
) -> bool:
    source_name, _source_is_permanent, _attachment = _source_face_context(
        record, ability
    )
    line = _source_line(record, ability)
    represented = fixed_public_state_characteristics_handler(
        line,
        source_name=source_name,
    )
    if represented is None:
        return False
    condition = represented[1]["source_condition"]
    if condition["schema_version"] == 3:
        return True
    normalized = " ".join(line.casefold().split())
    return any(
        re.search(pattern, normalized) is not None
        for pattern in (
            r"you control (?:a|an) [a-z][a-z'-]* planeswalker",
            r"(?:a|an) [a-z][a-z'/-]* card is in your graveyard",
            r"there (?:are|is|'s) no cards? in your graveyard",
            r"two or more equipment are attached to it",
            r"any player controls (?:a|an) (?:black|blue|green|red|white) permanent",
            r"a creature has a [a-z0-9+/-]+ counter on it",
        )
    )


def _fixed_public_state_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the integrated conditional owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            represented = fixed_public_state_characteristics_handler(
                _source_line(record, ability),
                source_name=source_name,
            )
            if represented is not None and not (
                _public_static_condition_closure_candidate(
                    record=record,
                    ability=ability,
                )
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = sum(
            node is not None
            and node.exact
            and node.template_id
            == "continuous-fixed-public-state-characteristics-v1"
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


def _public_static_condition_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure schema-v3 public facts and cycle-safe query conditions."""

    registry = load_default_capability_registry()
    capability_id = "continuous.characteristics.fixed_public_state"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", ()):
            if ability.get("status") == "exact":
                continue
            if _public_static_condition_closure_candidate(
                record=record,
                ability=ability,
            ):
                candidates.append(ability)
        if not candidates:
            continue
        broad_cards.add(oracle_id)
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and capability_id in node.capability_dependencies
            )
        )
        if not matched:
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
            0, previous_residuals - len(compiled.material_residuals)
        )
        if not (gain or reduced):
            continue
        matched_cards[oracle_id] = len(compiled.material_residuals)
        exact_ability_gain += gain
        residual_reduction += reduced
        existing_exact_siblings += previous_exact
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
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
            "affected_oracle_carriers": len(matched_cards),
            "existing_exact_sibling_nodes": existing_exact_siblings,
            "remaining_residual_sibling_nodes": sum(matched_cards.values()),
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


def _fixed_static_declaration_composition_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact static declaration composition after integration."""

    registry = load_default_capability_registry()
    template_ids = {
        "continuous-attached-characteristics-declaration-grant-v1",
        "continuous-attached-declaration-grant-v1",
        "continuous-fixed-query-declaration-grant-v1",
        "continuous-fixed-query-keywords-declaration-grant-v1",
        "intrinsic-compound-declaration-fragments-v1",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            line = _source_line(record, ability)
            if (
                fixed_static_declaration_grant_handler(
                    line,
                    source_name=source_name,
                )
                is not None
                or len(
                    fixed_declaration_fragment_sequence(
                        line,
                        card_name=source_name,
                    )
                )
                > 1
            ):
                candidates.append(ability)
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
                and node.template_id in template_ids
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


def _shared_public_battlefield_query_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one shared public-set query across its typed consumers."""

    registry = load_default_capability_registry()
    template_ids = {
        "continuous-fixed-public-state-characteristics-v1",
        "continuous-fixed-query-anthem-v2",
        "continuous-fixed-query-characteristic-grant-v1",
        "continuous-fixed-query-granted-ability-v1",
        "continuous-fixed-query-keyword-grant-v2",
        "modify-controlled-fixed-characteristics-eot-v2",
        "modify-public-creature-set-fixed-characteristics-eot-v1",
        "untap-step-additional-other-player-fixed-query-v1",
        "untap-step-prohibit-fixed-query-v1",
    }
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            represented = (
                fixed_query_characteristic_grant_handler(source)
                or fixed_power_toughness_anthem_handler(source)
                or fixed_query_keyword_grant_handler(source)
                or fixed_public_characteristic_set_effect_template(source)
                or static_untap_step_handler(
                    source,
                    source_name=source_name,
                )
                or fixed_query_quoted_ability_text(source)
                or fixed_public_state_characteristics_handler(
                    source,
                    source_name=source_name,
                )
            )
            if represented is not None:
                candidates.append(ability)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        nodes = {
            (face.face_id, node.node_id): node
            for face in compiled.faces
            for node in face.nodes
        }
        matched = tuple(
            ability
            for ability in candidates
            if (
                (
                    node := nodes.get(
                        (
                            str(ability.get("face_id") or "front"),
                            str(ability.get("ability_id") or ""),
                        )
                    )
                )
                is not None
                and node.exact
                and node.template_id in template_ids
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        matched_residuals += sum(
            len(ability.get("residuals", ())) for ability in matched
        )
        matched_cards[oracle_id] = len(compiled.material_residuals)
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


def _typed_public_state_characteristic_query_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one shared public-state/query characteristic boundary."""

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
            and node.template_id
            in {
                "continuous-fixed-public-state-characteristics-v1",
                "continuous-fixed-query-anthem-v2",
                "continuous-fixed-query-characteristic-grant-v1",
                "continuous-fixed-query-keyword-grant-v2",
            }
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


def _typed_query_self_characteristic_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact promotions through the typed layer-5 query owner."""

    registry = load_default_capability_registry()
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source_name, _source_is_permanent, _attachment = (
                _source_face_context(record, ability)
            )
            if _matches_query_self_characteristic_probe(
                probe_id,
                _source_line(record, ability),
                source_name=source_name,
            ):
                candidates.append(ability)
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        expected_template_id = (
            "continuous-query-power-toughness-definition-v1"
            if probe_id == _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION
            else "continuous-self-query-characteristics-v1"
        )
        card_matches = sum(
            node is not None
            and node.exact
            and node.template_id == expected_template_id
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
