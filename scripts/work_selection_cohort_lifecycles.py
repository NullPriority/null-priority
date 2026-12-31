from __future__ import annotations

"""Cast cost, lifecycle, suspend, face-down, mana/madness, and spell-history cohort measurements."""

import re
from typing import (
    Any,
    Mapping,
)

from quorune.abilities import parse_activated_abilities
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.compiler.activation_mana_costs import fixed_complex_activation_mana_cost
from quorune.compiler.fixed_cast_lifecycles import fixed_cast_lifecycle_spec
from quorune.compiler.optional_payment_templates import (
    FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC,
)
from quorune.madness import (
    MADNESS_REPLACEMENT_TEMPLATE_ID,
    MADNESS_TRIGGER_TEMPLATE_ID,
)
from quorune.public_alternative_costs import FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY
from quorune.semantic_runtime.cast_costs import (
    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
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
    _source_face_context,
    _source_line,
)
from scripts.work_selection_cohort_probes import _CONTINUOUS_LAYER_FAMILY


_CAST_LIFECYCLE_FANOUT_TERMS = (
    "aftermath",
    "blitz",
    "buyback",
    "escape",
    "flashback",
    "foretell",
    "jump-start",
    "madness",
    "mayhem",
    "miracle",
    "overload",
    "plot",
    "rebound",
    "retrace",
    "spectacle",
    "suspend",
)


_CAST_LIFECYCLE_FANOUT = re.compile(
    r"^(?:"
    + "|".join(re.escape(value) for value in _CAST_LIFECYCLE_FANOUT_TERMS)
    + r")(?:\b|[\-\u2013\u2014\ufffd])",
    re.IGNORECASE,
)


_FIXED_MANA_MADNESS_FAMILIES = frozenset(
    {
        _CONTINUOUS_LAYER_FAMILY,
        "effect_clause:unparsed-madness-0",
        "effect_clause:unparsed-madness-1-b",
        "effect_clause:unparsed-madness-1-r",
        "effect_clause:unparsed-madness-1-u",
        "effect_clause:unparsed-madness-2-b",
        "effect_clause:unparsed-madness-3-b",
        "effect_clause:unparsed-madness-3-r",
        "effect_clause:unparsed-madness-3-u",
        "effect_clause:unparsed-madness-b",
        "effect_clause:unparsed-madness-b-r",
        "effect_clause:unparsed-madness-r",
        "effect_clause:unparsed-madness-u",
        "effect_clause:unparsed-madness-w",
    }
)


def _represented_entry_return_carriers(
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
            and node.template_id
            == "fixed-typed-effect-entry-return-public-zone-trigger-v1"
            and len(node.effects) == 1
            and node.effects[0].get("op")
            in {"bounce", "choose_cards_apnap", "choose_option"}
            and CURRENT_ABILITY_FRAGMENT_COVERAGE in node.runtime_coverage
            and "choice.controller.fixed_return_owner_hand"
            in node.capability_dependencies
        ]
        if len(nodes) == 1:
            represented.append(ability)
    return represented


def _fixed_entry_return_requirement_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact entry-return triggers through event and choice owners."""

    registry = load_default_capability_registry()
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    broad_cards: set[str] = set()
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    represented_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    broad = re.compile(
        r"^When .+ enters, (?:sacrifice it unless you )?return .+ owner's hand",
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
                broad_cards.add(oracle_id)
            if _matches_probe(
                probe_id,
                source,
                card_record=record,
                ability=ability,
            ):
                matched_by_card.setdefault(oracle_id, []).append(ability)

    for oracle_id, carriers in matched_by_card.items():
        compiled = compile_oracle_card(
            cards_by_oracle_id[oracle_id],
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = _represented_entry_return_carriers(compiled, carriers)
        if represented:
            represented_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled

    affected_carriers = sum(len(value) for value in represented_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_siblings = 0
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
        remaining_siblings += len(remaining)
        one_additional += len(remaining) == 1
        two_additional += len(remaining) == 2
        unsupported_sibling_cards += bool(remaining)
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        complete_cards += compiled.status == "exact"
        if len(represented) != len(matched_by_card[oracle_id]):
            raise WorkSelectionCohortMeasurementError(
                "Entry-return probe matched a carrier without one exact "
                "integrated node"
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
            "remaining_residual_sibling_nodes": remaining_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(represented_by_card) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(represented_by_card)
            ),
        },
    )


def _self_spell_cost_reduction_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure integrated selected-face self-reduction programs."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    exact_nodes = 0
    complete_cards = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        unresolved = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
        ]
        matched = [
            ability
            for ability in unresolved
            if _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if not matched:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and any(
                handler.get("handler_id")
                == SELF_SPELL_COST_REDUCTION_HANDLER_ID
                for handler in node.handlers
            )
        }
        matched_lines = {int(ability["source_line"]) for ability in matched}
        if not matched_lines <= represented_lines:
            raise WorkSelectionCohortMeasurementError(
                "Self spell-cost probe matched a carrier without an exact "
                f"integrated node on {record.name}"
            )
        matched_cards[oracle_id] = len(unresolved) - len(matched)
        matched_abilities += len(matched)
        exact_nodes += len(matched_lines)
        if compiled.status == "exact":
            complete_cards += 1
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_nodes, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_nodes,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _public_cast_cost_modifier_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the integrated public total-cost modifier closure."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    complete_cards = 0
    exact_siblings = 0
    residual_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        unresolved = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
        ]
        potential = [
            ability
            for ability in unresolved
            if _matches_probe(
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
        represented_lines = {
            node.span.line
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.event == "cast.cost.modify"
            and any(
                handler.get("handler_id")
                in {
                    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
                }
                for handler in node.handlers
            )
        }
        represented = [
            ability
            for ability in potential
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            continue
        matched_cards[oracle_id] = len(unresolved) - len(represented)
        matched_abilities += len(represented)
        exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        residual_siblings += sum(
            1
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        )
        if compiled.status == "exact":
            complete_cards += 1
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, matched_abilities, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=matched_abilities,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": residual_siblings,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": matched_abilities,
            "expected_card_program_residual_reduction": matched_abilities,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _suspend_represented_lines(compiled: Any) -> set[int]:
    return {
        node.span.line
        for face in compiled.faces
        for node in face.nodes
        if node.exact
        and node.template_id == "fixed-public-cast-lifecycle-v1"
        and any(
            isinstance(handler.get("lifecycle"), Mapping)
            and handler["lifecycle"].get("kind") == "suspend"
            for handler in node.handlers
        )
    }


def _fixed_suspend_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed Suspend plus its one-blocker cast-lifecycle fanout."""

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
    fanout_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        nonexact_lines = [
            _source_line(record, ability)
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ]
        if (
            len(card.get("minimum_known_blocker_set", ())) == 1
            and any(_CAST_LIFECYCLE_FANOUT.match(line) for line in nonexact_lines)
        ):
            fanout_cards.add(oracle_id)
        suspend_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and (
                spec := fixed_cast_lifecycle_spec(
                    _source_line(record, ability)
                )
            )
            is not None
            and spec.kind.value == "suspend"
        ]
        if not suspend_abilities:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines = _suspend_represented_lines(compiled)
        represented = [
            ability
            for ability in suspend_abilities
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(suspend_abilities):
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
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_ability_gain, expected_residual_reduction)
    return {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id,
        "probe_id": probe_id,
        "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": len(matched_cards),
        "complete_card_gain": complete_cards,
        "one_additional_blocker_cards": one_additional,
        "two_additional_blocker_cards": two_additional,
        "exact_ability_gain": exact_ability_gain,
        "material_residual_reduction": expected_residual_reduction,
        "decision": (
            "bounded_executable"
            if reaches_floor
            else "retired_below_harvest_floor"
        ),
        "grants_gameplay_trust": False,
        "candidate_accounting": {
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": remaining_residual_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": len(matched_cards) - complete_cards,
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(unsupported_grammar_cards),
        },
        "prerequisite_fanout": {
            "downstream_complete_card_gain": len(fanout_cards),
            "family_ids": list(_CAST_LIFECYCLE_FANOUT_TERMS),
            "basis": (
                "Current Commander cards with exactly one minimum-known "
                "blocker and a nonexact printed cast-lifecycle ability line"
            ),
        },
    }


def _fixed_zone_cast_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure one closed five-mechanic zone-cast lifecycle cohort."""

    selected_kinds = {"escape", "foretell", "jump-start", "plot", "rebound"}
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
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        lifecycle_abilities = []
        for ability in card.get("abilities", ()):
            if ability.get("status") == "exact":
                continue
            spec = fixed_cast_lifecycle_spec(_source_line(record, ability))
            if spec is not None and spec.kind.value in selected_kinds:
                lifecycle_abilities.append(ability)
        if not lifecycle_abilities:
            continue
        compiled, nodes = _compile_cohort_nodes(record, registry)
        represented = [
            ability
            for ability in lifecycle_abilities
            if (
                (node := nodes.get(str(ability.get("ability_id") or "")))
                is not None
                and node.exact
                and node.template_id == "fixed-public-cast-lifecycle-v1"
            )
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(lifecycle_abilities):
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
            "expected_card_program_residual_reduction": expected_residual_reduction,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(unsupported_grammar_cards),
        },
    )


def _fixed_public_alternative_cost_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only newly exact fixed public alternative-cost handlers."""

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
        if (
            "rather than pay this spell's mana cost" not in oracle_text
            and not any(
                f"{keyword} " in oracle_text
                for keyword in ("freerunning", "prowl", "spectacle", "surge")
            )
        ):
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
            and FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY
            in node.capability_dependencies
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
            "cards_excluded_by_unsupported_sibling": (
                len(matched_cards) - complete_cards
            ),
            "cards_excluded_by_unsupported_grammar": 0,
        },
    )


def _fixed_constrained_mana_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact fixed mana nodes through shared typed constraints."""

    registry = load_default_capability_registry()
    constrained_capabilities = {
        "activation.condition.public_query",
        "activation.usage.once_per_turn",
        "mana.activated.restricted_fixed_output",
    }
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
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if any(
            member_ids.intersection(
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            )
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ):
            broad_cards.add(oracle_id)
        else:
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
            if constrained_capabilities.intersection(
                node.capability_dependencies
            )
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
            "cards_excluded_by_unsupported_grammar": len(
                broad_cards - set(matched_cards)
            ),
        },
    )


def _fixed_casting_surface_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the integrated fixed public modifier and lifecycle surface."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    complete_cards = 0
    one_additional = 0
    two_additional = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        potential = []
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if _matches_probe(probe_id, source):
                potential.append(ability)
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented_lines: set[int] = set()
        for face in compiled.faces:
            for node in face.nodes:
                if not node.exact:
                    continue
                if node.template_id == "public-fixed-spell-cost-modifier-v1":
                    represented_lines.add(node.span.line)
                elif any(
                    descriptor.get("handler_id")
                    == "casting.lifecycle.fixed-public.v1"
                    for descriptor in node.handlers
                ):
                    represented_lines.add(node.span.line)
        represented = [
            ability
            for ability in potential
            if int(ability.get("source_line") or 0) in represented_lines
        ]
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if len(represented) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
        matched = len(represented)
        matched_abilities += matched
        matched_cards[oracle_id] = matched
        remaining_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        existing_exact_sibling_nodes += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", ())
        )
        remaining_residual_sibling_nodes += len(remaining_nodes)
        if compiled.status == "exact":
            complete_cards += 1
        else:
            unsupported_sibling_cards += 1
        one_additional += len(remaining_nodes) == 1
        two_additional += len(remaining_nodes) == 2
        base_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        )
        expected_residual_reduction += max(
            0,
            base_residuals - len(compiled.material_residuals),
        )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, matched_abilities, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=matched_abilities,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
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


def _spell_history_transformation_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure paired bound keywords and exact legacy upkeep transforms."""

    registry = load_default_capability_registry()
    templates = {
        "daybound-static-v1",
        "nightbound-static-v1",
        "previous-turn-no-spells-self-transform-v1",
        "previous-turn-player-two-spells-self-transform-v1",
    }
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
        candidate_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact and node.template_id in templates
        ]
        if len(candidate_nodes) != len(potential):
            unsupported_grammar_cards.add(oracle_id)
            continue
        remaining = [
            node
            for face in compiled.faces
            for node in face.nodes
            if not node.exact
        ]
        matched_cards[oracle_id] = len(remaining)
        gain = len(candidate_nodes)
        exact_ability_gain += gain
        expected_residual_reduction += gain
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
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


def _count_represented_madness_carriers(
    compiled: Any,
    candidates: list[Mapping[str, Any]],
    templates: set[str],
) -> int:
    represented = 0
    for ability in candidates:
        face_id = str(ability.get("face_id") or "front")
        source_line = int(ability.get("source_line") or 0)
        face = next(
            (value for value in compiled.faces if value.face_id == face_id),
            None,
        )
        nodes = (
            [
                node
                for node in face.nodes
                if node.span.line == source_line
                and node.exact
                and node.template_id in templates
            ]
            if face is not None
            else []
        )
        if len(nodes) == 2 and {node.template_id for node in nodes} == templates:
            represented += 1
    return represented


def _fixed_mana_madness_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the two-ability fixed-mana Madness lifecycle."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    affected_carriers = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    templates = {
        MADNESS_REPLACEMENT_TEMPLATE_ID,
        MADNESS_TRIGGER_TEMPLATE_ID,
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        residual_abilities = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
        ]
        madness_abilities = [
            ability
            for ability in residual_abilities
            if _source_line(record, ability).strip().casefold().startswith(
                "madness"
            )
        ]
        candidates = [
            ability
            for ability in madness_abilities
            if _FIXED_MANA_MADNESS_FAMILIES.intersection(
                {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
                }
            )
            and _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            )
        ]
        if madness_abilities and not candidates:
            unsupported_grammar_cards.add(oracle_id)
        if not candidates:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented = _count_represented_madness_carriers(
            compiled, candidates, templates,
        )
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in residual_abilities
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        affected_carriers += represented
        exact_ability_gain += represented * 2
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += int(card.get("exact_ability_count", 0))
        remaining_residual_sibling_nodes += remaining
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
        else:
            unsupported_sibling_cards += 1
    reaches_floor = _cohort_reaches_floor(coverage, len(complete_cards), exact_ability_gain, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=len(complete_cards),
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": expected_residual_reduction,
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": unsupported_sibling_cards,
            "cards_excluded_by_unsupported_grammar": len(
                unsupported_grammar_cards
            ),
        },
    )


def _fixed_face_down_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed methods and source face-up triggers as one lifecycle."""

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
            and (
                str(node.template_id or "").startswith(
                    ("disguise-fixed-mana-", "megamorph-fixed-mana-")
                )
                or (
                    node.event == "permanent.turned_face_up"
                    and node.event_condition
                    == {
                        "field": "card",
                        "op": "eq",
                        "value": "$source.ref",
                    }
                )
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


def _fixed_optional_mana_payment_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed payment triggers through the integrated typed owners."""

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
            and FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC in node.mechanics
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


def _complex_activation_mana_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure fixed hybrid, Phyrexian, and snow activation costs."""

    registry = load_default_capability_registry()
    capability = "activation.mana_cost.fixed_complex"
    matched_abilities = 0
    matched_residuals = 0
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    broad_complex_cards: set[str] = set()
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
            if any(value.complex_symbols for value in parsed):
                broad_complex_cards.add(oracle_id)
            represented = tuple(
                fixed_complex_activation_mana_cost(value)
                for value in parsed
            )
            if any(value.mana_cost_options for value in represented):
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
                and capability in node.capability_dependencies
            )
        }
        if not matched_ids:
            continue
        matched_abilities += len(matched_ids)
        base_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", [])
        )
        matched_residuals += max(
            0,
            base_residuals - len(compiled.material_residuals),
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
        candidate_accounting={
            "affected_oracle_carriers": matched_abilities,
            "existing_exact_sibling_nodes": sum(
                ability.get("status") == "exact"
                for card in frontier.get("cards", [])
                if str(card.get("oracle_id") or "") in matched_cards
                for ability in card.get("abilities", [])
            ),
            "remaining_residual_sibling_nodes": sum(
                matched_cards.values()
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
            ),
            "expected_oracle_residual_reduction": matched_residuals,
            "expected_card_program_residual_reduction": matched_residuals,
            "newly_applicable_high_risk_pairs": 0,
            "cards_excluded_by_unsupported_sibling": sum(
                count > 0 for count in matched_cards.values()
            ),
            "cards_excluded_by_unsupported_grammar": len(
                broad_complex_cards - set(matched_cards)
            ),
        },
    )
