from __future__ import annotations

"""Event-binding, trigger, damage, prevention, and intervening-if cohort measurements."""

import re
from typing import (
    Any,
    Mapping,
)

from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.compiler.draw_templates import trigger_ability_word_material_line
from quorune.compiler.fixed_counter_trigger_nodes import (
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
)
from quorune.compiler.fixed_source_combat_growth import SOURCE_ZONE_OBJECT
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.creature_power_damage_model import CREATURE_POWER_DAMAGE_MECHANIC
from quorune.oracle_ir import _without_parenthetical_reminder
from quorune.targets import TargetGroup
from quorune.work_selection_evidence import WorkSelectionCohortMeasurementError
from scripts.work_selection_cohort_common import (
    _additional_blocker_counts,
    _call_matches_probe as _matches_probe,
    _call_matches_public_event_binding_closure_probe as _matches_public_event_binding_closure_probe,
    _cohort_measurement_row,
    _cohort_reaches_floor,
    _compile_cohort_nodes,
    _compile_oracle_card as compile_oracle_card,
    _fixed_all_damage_prevention_specs_for_ability,
    _load_default_capability_registry as load_default_capability_registry,
    _pinned_cohort_record,
    _source_face_context,
    _source_line,
)
from scripts.work_selection_cohort_matchers import (
    _matches_fixed_multi_event_trigger_probe,
    _matches_public_action_event_binding_closure_probe,
)
from scripts.work_selection_cohort_probes import (
    _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
)


_PUBLIC_EVENT_BINDING_HIGH_RISK_CAPABILITY_PAIRS = frozenset(
    {
        tuple(
            sorted(
                (
                    "attachment.action.fixed_source",
                    "zone.change.destination_replacement",
                )
            )
        ),
        tuple(
            sorted(
                (
                    "attachment.reference.current_or_lki",
                    "zone.mill.fixed",
                )
            )
        ),
    }
)


def _represented_all_damage_prevention_lines(compiled: Any) -> set[int]:
    return {
        node.span.line
        for face in compiled.faces
        for node in face.nodes
        if node.exact
        and (
            any(
                handler.get("handler_id") == "prevention.damage.all.v1"
                for handler in node.handlers
            )
            or any(
                effect.get("op") == "create_damage_prevention_shield"
                and effect.get("scope") is not None
                for effect in node.effects
            )
        )
    }


def _fixed_all_damage_prevention_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the closed static and turn-bound all-prevention grammar."""

    parsed_by_card: dict[str, list[Mapping[str, Any]]] = {}
    prevention_carriers_by_card: dict[str, list[Mapping[str, Any]]] = {}
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if "prevent all" in source.casefold() and "damage" in source.casefold():
                prevention_carriers_by_card.setdefault(oracle_id, []).append(ability)
            if _fixed_all_damage_prevention_specs_for_ability(
                source,
                card_record=record,
                ability=ability,
            ) is not None:
                parsed_by_card.setdefault(oracle_id, []).append(ability)

    registry = load_default_capability_registry()
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    for oracle_id, parsed in parsed_by_card.items():
        record = cards_by_oracle_id[oracle_id]
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = _represented_all_damage_prevention_lines(compiled)
        represented = [
            ability
            for ability in parsed
            if int(ability["source_line"]) in represented_lines
        ]
        if represented:
            matched_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(len(values) for values in matched_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for oracle_id, matched in matched_by_card.items():
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        remaining_sibling_nodes += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        if compiled.status == "exact":
            complete_cards += 1
        if remaining:
            unsupported_sibling_cards += 1
        if any(
            ability not in matched
            for ability in prevention_carriers_by_card.get(oracle_id, ())
        ):
            unsupported_grammar_cards.add(oracle_id)
    unsupported_grammar_cards.update(
        set(prevention_carriers_by_card) - set(matched_by_card)
    )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, affected_carriers, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=affected_carriers,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_by_card) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _collect_source_combat_growth_carriers(
    frontier: Mapping[str, Any],
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
) -> tuple[
    dict[str, Mapping[str, Any]],
    dict[str, list[Mapping[str, Any]]],
    dict[str, list[Mapping[str, Any]]],
]:
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    broad_carriers: dict[str, list[Mapping[str, Any]]] = {}
    matched_carriers: dict[str, list[Mapping[str, Any]]] = {}
    broad = re.compile(
        r"^Whenever this creature "
        r"(?:attacks|blocks|becomes blocked|deals combat damage)\b.*"
        r"(?:gets [+-]|counter on (?:it|this creature))",
        re.IGNORECASE,
    )
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if broad.search(source):
                broad_carriers.setdefault(oracle_id, []).append(ability)
            if _matches_probe(
                probe_id,
                source,
                card_record=record,
                ability=ability,
            ):
                matched_carriers.setdefault(oracle_id, []).append(ability)
    return cards_by_id, broad_carriers, matched_carriers


def _represented_source_combat_growth_carriers(
    compiled: Any,
    carriers: list[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    represented: list[Mapping[str, Any]] = []
    for ability in carriers:
        face_id = str(ability.get("face_id") or "front")
        source_line = int(ability["source_line"])
        face = next(
            (value for value in compiled.faces if value.face_id == face_id),
            None,
        )
        if face is None:
            continue
        nodes = [
            node
            for node in face.nodes
            if node.span.line == source_line
            and node.exact
            and len(node.effects) == 1
            and node.effects[0].get("card") == SOURCE_ZONE_OBJECT
            and node.effects[0].get("op")
            in {"modify_stats_until_end_of_turn", "place_counters"}
            and "current_ability_fragment_required" in node.runtime_coverage
        ]
        if len(nodes) == 1:
            represented.append(ability)
    return represented


def _source_combat_growth_trigger_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact source-self combat growth through integrated owners."""

    cards_by_id, broad_carriers, matched_carriers = (
        _collect_source_combat_growth_carriers(
            frontier, probe_id, cards_by_oracle_id,
        )
    )
    registry = load_default_capability_registry()
    represented_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    for oracle_id, carriers in matched_carriers.items():
        compiled = compile_oracle_card(
            cards_by_oracle_id[oracle_id],
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = _represented_source_combat_growth_carriers(
            compiled, carriers,
        )
        if represented:
            represented_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(
        len(values) for values in represented_by_card.values()
    )
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    for oracle_id, represented in represented_by_card.items():
        card = cards_by_id[oracle_id]
        compiled = compiled_by_card[oracle_id]
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        remaining_sibling_nodes += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        unsupported_sibling_cards += bool(remaining)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
        complete_cards += compiled.status == "exact"
        if len(represented) != len(matched_carriers[oracle_id]):
            raise WorkSelectionCohortMeasurementError(
                "Source combat-growth probe matched a carrier without one "
                "exact integrated node"
            )

    unsupported_grammar_cards = set(broad_carriers) - set(
        represented_by_card
    )
    unsupported_grammar_cards.update(
        oracle_id
        for oracle_id, carriers in broad_carriers.items()
        if any(
            ability not in represented_by_card.get(oracle_id, ())
            for ability in carriers
        )
    )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, affected_carriers, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(represented_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=affected_carriers,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(represented_by_card) - complete_cards
            ),
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _public_event_binding_represented_keys(
    compiled: Any,
) -> set[tuple[str, int]]:
    return {
        (face.face_id, node.span.line)
        for face in compiled.faces
        for node in face.nodes
        if node.exact
        and node.template_id
        in FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
        and node.runtime_coverage
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in node.runtime_coverage
    }


def _public_event_binding_high_risk_pairs(
    compiled: Any,
) -> set[tuple[str, str]]:
    capabilities = {
        capability
        for face in compiled.faces
        for node in face.nodes
        if node.exact
        for capability in node.capability_dependencies
    }
    return {
        pair
        for pair in _PUBLIC_EVENT_BINDING_HIGH_RISK_CAPABILITY_PAIRS
        if set(pair).issubset(capabilities)
    }


def _public_event_binding_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact bindings in the bounded public-event closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    exact_ability_gain = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    remaining_residual_siblings = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    newly_applicable_high_risk_pairs: set[tuple[str, str]] = set()
    matcher = {
        _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE: (
            _matches_public_action_event_binding_closure_probe
        ),
        _PROBE_FIXED_MULTI_EVENT_TRIGGER: (
            _matches_fixed_multi_event_trigger_probe
        ),
    }.get(probe_id, _matches_public_event_binding_closure_probe)
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        potential = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and matcher(
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_keys = _public_event_binding_represented_keys(compiled)
        represented = [
            ability
            for ability in potential
            if (
                str(ability.get("face_id") or "front"),
                int(ability.get("source_line") or 0),
            )
            in represented_keys
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
        newly_applicable_high_risk_pairs.update(
            _public_event_binding_high_risk_pairs(compiled)
        )
        exact_ability_gain += len(represented)
        matched_cards[oracle_id] = len(represented)
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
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
            "newly_applicable_high_risk_pairs": len(
                newly_applicable_high_risk_pairs
            ),
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _trigger_ability_word_carrier_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure trigger carriers that become exact through existing owners."""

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
            and node.kind == "triggered_ability"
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


def _fixed_creature_power_damage_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact compiler-owned Fight and bite nodes."""

    registry = load_default_capability_registry()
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
        oracle_text = str(record.oracle_text).casefold()
        if "fight" not in oracle_text and "damage equal to its power" not in oracle_text:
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
        represented = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and CREATURE_POWER_DAMAGE_MECHANIC in node.mechanics
            and previous.get(node.node_id, {}).get("status") != "exact"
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
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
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
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": residual_reduction,
            "expected_card_program_residual_reduction": residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": len(matched_cards) - complete_cards,
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_public_damage_predicate_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact fixed damage over public typed predicates."""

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
        blocker_set = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        if not blocker_set or not blocker_set.issubset(member_ids):
            continue
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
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
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if previous.get(node.node_id, {}).get("status") != "exact"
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
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _target_group_mappings(
    target_schema: Mapping[str, Any] | None,
) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(target_schema, Mapping):
        return ()
    modes = target_schema.get("modes")
    if isinstance(modes, Mapping):
        groups: list[Mapping[str, Any]] = []
        for definition in modes.values():
            if not isinstance(definition, Mapping):
                continue
            nested = definition.get("groups")
            if isinstance(nested, list):
                groups.extend(
                    value for value in nested if isinstance(value, Mapping)
                )
                continue
            groups.append(
                {
                    key: value
                    for key, value in definition.items()
                    if key not in {"effects", "mechanics"}
                }
            )
        return tuple(groups)
    groups = target_schema.get("groups")
    if isinstance(groups, list):
        return tuple(value for value in groups if isinstance(value, Mapping))
    return (target_schema,)


def _node_has_fixed_public_numeric_damage_target(node: Any) -> bool:
    for mapping in _target_group_mappings(node.target_schema):
        try:
            group = TargetGroup.from_mapping(mapping)
        except (TypeError, ValueError):
            continue
        if (
            group.numeric_characteristic is not None
            or group.damage_history is not None
        ):
            return True
    return False


def _fixed_public_numeric_damage_target_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed numeric and positive-damage direct-target closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        potential = [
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
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        if not any(
            node.exact and _node_has_fixed_public_numeric_damage_target(node)
            for face in compiled.faces
            for node in face.nodes
        ):
            unsupported_grammar_cards.add(oracle_id)
            continue
        current_exact = sum(
            node.exact for face in compiled.faces for node in face.nodes
        )
        base_exact = int(card.get("exact_ability_count", 0))
        exact_delta = max(0, current_exact - base_exact)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        current_residuals = len(compiled.material_residuals)
        residual_delta = max(0, base_residuals - current_residuals)
        if not (exact_delta or residual_delta):
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        existing_exact_sibling_nodes += base_exact
        exact_ability_gain += exact_delta
        expected_residual_reduction += residual_delta
        remaining_residual_sibling_nodes += len(remaining)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_ability_gain, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_cards) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                unsupported_sibling_cards
            ),
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_source_pronoun_damage_trigger_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact source-self damage triggers through the integrated owner."""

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
        candidates = [
            ability for ability in candidates
            if _matches_probe(
                probe_id, _source_line(record, ability),
                card_record=record, ability=ability,
            )
        ]
        if not candidates:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        card_matches = 0
        for ability in candidates:
            source = _source_line(record, ability)
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is None
                or not node.exact
                or node.event
                not in {"permanent.enter.self", "creature.dies.self"}
                or not _matches_probe(
                    probe_id,
                    source,
                    card_record=record,
                    ability=ability,
                )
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


def _public_intervening_if_trigger_candidate(
    *,
    record: Any,
    ability: Mapping[str, Any],
) -> bool:
    source_name, _source_is_permanent, _attachment = _source_face_context(
        record, ability
    )
    material = trigger_ability_word_material_line(
        _without_parenthetical_reminder(_source_line(record, ability))
    )
    match = re.fullmatch(
        r"(?P<prefix>.+?), if (?P<condition>[^,]+), (?P<body>.+)",
        material,
        re.IGNORECASE,
    )
    return bool(
        match is not None
        and fixed_public_state_condition(
            match.group("condition"),
            source_name=source_name,
        )
        is not None
    )


def _public_intervening_if_trigger_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure closed public conditions composed with exact event bodies."""

    registry = load_default_capability_registry()
    capability_id = "trigger.condition.fixed_public_state"
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    residual_reduction = 0
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = tuple(
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _public_intervening_if_trigger_candidate(
                record=record,
                ability=ability,
            )
        )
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
            "cards_excluded_by_unsupported_grammar": max(
                0,
                len(broad_cards) - len(matched_cards),
            ),
        },
    )
