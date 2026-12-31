from __future__ import annotations

"""Grant, token, partner-with, saga, class, leveler, ward, and entry-counter cohort measurements."""

import re
from typing import (
    Any,
    Mapping,
)

from quorune.commander_pairing import (
    COMMANDER_PAIRING_TEMPLATE_ID,
    PARTNER_WITH_SEARCH_TEMPLATE_ID,
)
from quorune.compiler.attached_granted_ability_nodes import (
    GRANTED_ACTIVATED_ABILITY_KIND,
    GRANTED_MANA_ABILITY_KIND,
    GRANTED_TRIGGERED_ABILITY_KIND,
)
from quorune.compiler.continuous_templates import attached_quoted_ability_text
from quorune.oracle_ir import _without_parenthetical_reminder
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
from scripts.work_selection_cohort_probes import (
    _CONTINUOUS_LAYER_FAMILY,
    _PROBE_ATTACHED_QUOTED_ABILITY_GRANT,
)


_FIXED_TOKEN_PRODUCTION_FAMILIES = frozenset(
    {
        "activated_effect:create-token",
        "activated_effect:unparsed-investigate",
        "effect_clause:create-token",
        "effect_clause:unparsed-investigate-three-times",
        "keyword_dependency:investigate",
    }
)


_ATTACHED_GRANT_HIGH_RISK_CAPABILITY_PAIRS = frozenset(
    {
        tuple(
            sorted(
                (
                    "attachment.equip.fixed_mana",
                    "zone.change.destination_replacement",
                )
            )
        ),
        tuple(sorted(("attachment.equip.fixed_mana", "zone.mill.fixed"))),
        tuple(
            sorted(
                (
                    "target.public.player_or_damageable_permanent",
                    "zone.self_move.activated",
                )
            )
        ),
    }
)


def _collect_attached_quoted_ability_carriers(
    frontier: Mapping[str, Any],
    cards_by_oracle_id: Mapping[str, Any],
    *,
    legacy_probe: bool,
) -> tuple[
    dict[str, Mapping[str, Any]],
    dict[str, list[Mapping[str, Any]]],
    dict[str, list[Mapping[str, Any]]],
]:
    cards_by_id: dict[str, Mapping[str, Any]] = {}
    quote_carriers_by_card: dict[str, list[Mapping[str, Any]]] = {}
    parsed_by_card: dict[str, list[Mapping[str, Any]]] = {}
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        cards_by_id[oracle_id] = card
        for ability in card.get("abilities", []):
            if ability.get("status") == "exact":
                continue
            source = _source_line(record, ability)
            if not legacy_probe:
                source = _without_parenthetical_reminder(source)
            lowered = source.casefold()
            if (
                lowered.startswith(
                    ("enchanted creature ", "equipped creature ")
                )
                and source.count('"') >= 2
            ):
                quote_carriers_by_card.setdefault(oracle_id, []).append(ability)
            if attached_quoted_ability_text(
                source,
                source_name=str(record.name),
            ) is not None:
                parsed_by_card.setdefault(oracle_id, []).append(ability)
    return cards_by_id, quote_carriers_by_card, parsed_by_card


def _compile_attached_quoted_ability_matches(
    parsed_by_card: Mapping[str, list[Mapping[str, Any]]],
    cards_by_oracle_id: Mapping[str, Any],
    registry: Any,
    *,
    legacy_probe: bool,
) -> tuple[
    dict[str, list[Mapping[str, Any]]],
    dict[str, Any],
    dict[str, int],
]:
    matched_by_card: dict[str, list[Mapping[str, Any]]] = {}
    compiled_by_card: dict[str, Any] = {}
    exact_nodes_by_card: dict[str, int] = {}
    for oracle_id, parsed in parsed_by_card.items():
        record = cards_by_oracle_id[oracle_id]
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        represented: list[Mapping[str, Any]] = []
        exact_node_count = 0
        for ability in parsed:
            face_id = str(ability.get("face_id") or "front")
            source_line = int(ability["source_line"])
            face = next(
                (
                    value
                    for value in compiled.faces
                    if value.face_id == face_id
                ),
                None,
            )
            if face is None:
                continue
            line_nodes = [
                node for node in face.nodes if node.span.line == source_line
            ]
            outer = any(
                node.exact
                and node.template_id
                == "continuous-attached-fixed-characteristics-"
                "granted-ability-v1"
                for node in line_nodes
            )
            inner = [
                node
                for node in line_nodes
                if node.exact and node.kind.startswith("granted_")
            ]
            if outer and len(inner) == 1 and (
                legacy_probe or inner[0].kind in {
                    GRANTED_ACTIVATED_ABILITY_KIND,
                    GRANTED_MANA_ABILITY_KIND,
                    GRANTED_TRIGGERED_ABILITY_KIND,
                }
            ):
                represented.append(ability)
                exact_node_count += 2
        if represented:
            matched_by_card[oracle_id] = represented
            compiled_by_card[oracle_id] = compiled
            exact_nodes_by_card[oracle_id] = exact_node_count
    return matched_by_card, compiled_by_card, exact_nodes_by_card


def _attached_quoted_ability_grant_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure only exact inner programs inside accepted attachment shells."""

    legacy_probe = probe_id == _PROBE_ATTACHED_QUOTED_ABILITY_GRANT
    cards_by_id, quote_carriers_by_card, parsed_by_card = (
        _collect_attached_quoted_ability_carriers(
            frontier, cards_by_oracle_id, legacy_probe=legacy_probe,
        )
    )
    registry = load_default_capability_registry()
    matched_by_card, compiled_by_card, exact_nodes_by_card = (
        _compile_attached_quoted_ability_matches(
            parsed_by_card, cards_by_oracle_id, registry, legacy_probe=legacy_probe,
        )
    )

    affected_carriers = sum(len(values) for values in matched_by_card.values())
    exact_node_gain = sum(exact_nodes_by_card.values())
    complete_cards = 0
    exact_siblings = 0
    remaining_sibling_nodes = 0
    expected_residual_reduction = 0
    one_additional = 0
    two_additional = 0
    unsupported_sibling_cards = 0
    newly_applicable_high_risk_pairs: set[tuple[str, str]] = set()
    for oracle_id in matched_by_card:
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
        capabilities = {
            capability
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            for capability in node.capability_dependencies
        }
        newly_applicable_high_risk_pairs.update(
            pair
            for pair in _ATTACHED_GRANT_HIGH_RISK_CAPABILITY_PAIRS
            if set(pair).issubset(capabilities)
        )

    unsupported_grammar_cards = set(quote_carriers_by_card) - set(
        matched_by_card
    )
    unsupported_grammar_cards.update(
        oracle_id
        for oracle_id, carriers in quote_carriers_by_card.items()
        if any(
            ability not in matched_by_card.get(oracle_id, ())
            for ability in carriers
        )
    )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, exact_node_gain, expected_residual_reduction)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_by_card),
        complete_gain=complete_cards,
        blocker_counts=(one_additional, two_additional),
        ability_gain=exact_node_gain,
        residual_reduction=expected_residual_reduction,
        reaches_floor=reaches_floor,
        candidate_accounting={
            "affected_oracle_carriers": affected_carriers,
            "existing_exact_sibling_nodes": exact_siblings,
            "remaining_residual_sibling_nodes": remaining_sibling_nodes,
            "trusted_program_transitions": complete_cards,
            "unresolved_program_transitions": (
                len(matched_by_card) - complete_cards
            ),
            "expected_oracle_residual_reduction": (
                expected_residual_reduction
            ),
            "expected_card_program_residual_reduction": (
                expected_residual_reduction
            ),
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


def _ordinary_saga_chapter_program_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure chapter carriers whose integrated typed node is exact."""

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
        card_matches = 0
        for ability in candidates:
            node = nodes.get(str(ability.get("ability_id") or ""))
            if (
                node is not None
                and node.exact
                and node.kind == "triggered_ability"
                and str(node.event).startswith("saga.chapter.")
            ):
                card_matches += 1
            else:
                cards_with_unmatched_member_ability.add(oracle_id)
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


def _dynamic_self_entry_counter_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    member_ids: set[str],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure newly exact dynamic self-entry counter replacements."""

    registry = load_default_capability_registry()
    capability_id = "counter.producer.dynamic_self_entry"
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
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and member_ids.intersection(
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            )
            and " enters with "
            in _source_line(record, ability).casefold()
        ]
        if not candidates:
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
        compiled_exact = [
            node for face in compiled.faces for node in face.nodes if node.exact
        ]
        represented = [
            node
            for node in compiled_exact
            if capability_id in node.capability_dependencies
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


def _typed_ward_closure_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact Ward closure through current typed runtime owners."""

    registry = load_default_capability_registry()
    ward_capabilities = {
        "trigger.keyword.ward.fixed_generic",
        "trigger.keyword.ward.fixed_nonmana",
    }
    broad_cards: set[str] = set()
    matched_cards: dict[str, int] = {}
    matched_abilities = 0
    matched_residuals = 0
    complete_cards: set[str] = set()
    existing_exact_siblings = 0
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = tuple(
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and re.search(
                r"\bward(?:\s|[—–-])",
                _without_parenthetical_reminder(
                    _source_line(record, ability)
                ),
                re.IGNORECASE,
            )
            is not None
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
                and bool(
                    ward_capabilities.intersection(
                        node.capability_dependencies
                    )
                )
            )
        )
        if not matched:
            continue
        matched_abilities += len(matched)
        base_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", [])
        )
        matched_residuals += max(
            0, base_residuals - len(compiled.material_residuals)
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        existing_exact_siblings += sum(
            ability.get("status") == "exact"
            for ability in card.get("abilities", [])
        )
        if card.get("oracle_ir_status") != "exact" and compiled.status == "exact":
            complete_cards.add(oracle_id)
    reaches_floor = bool(complete_cards) and (
        len(complete_cards) >= int(coverage["minimum_complete_card_gain"])
        or matched_abilities >= int(coverage["minimum_exact_ability_gain"])
        or matched_residuals
        >= int(coverage["minimum_material_residual_reduction"])
    )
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
            "existing_exact_sibling_nodes": existing_exact_siblings,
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
                broad_cards - set(matched_cards)
            ),
        },
    )


def _typed_token_ability_program_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure explicit token abilities closed by current typed child owners."""

    registry = load_default_capability_registry()
    capability_id = "token.creation.typed_ability_definition"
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
            and (
                material := _without_parenthetical_reminder(
                    _source_line(record, ability)
                )
            ).count('"') in {2, 4}
            and re.search(r"\bcreate\b", material, re.IGNORECASE)
            is not None
            and re.search(r"\btokens?\b", material, re.IGNORECASE)
            is not None
            and material.casefold().find("create") < material.find('"')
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
        if not gain:
            continue
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        reduced = max(
            0, previous_residuals - len(compiled.material_residuals)
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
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


def _typed_leveler_band_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure two-striation creature Levelers through the typed layer owner."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    band_row = re.compile(
        r"^(?:LEVEL\s+[1-9]\d*(?:[-\u2013\u2014][1-9]\d*|\+)|\d+/\d+)$",
        re.IGNORECASE,
    )
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if record.layout != "leveler" or not record.is_creature:
            continue
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and band_row.fullmatch(_source_line(record, ability)) is not None
        ]
        if not potential:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        band_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact
            and node.template_id
            in {"leveler-bands-v1", "leveler-band-range-v1"}
        ]
        if len(band_nodes) != 2:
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
        residual_delta = max(
            0, base_residuals - len(compiled.material_residuals)
        )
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


def _ordinary_class_lifecycle_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure ordinary fixed-mana Class lifecycles and residual children."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards = 0
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    structural_line = re.compile(
        r"^(?:\(Gain the next level as a sorcery to add its ability\.\)|"
        r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+: Level [23])$",
        re.IGNORECASE,
    )
    lifecycle_templates = {
        "class-lifecycle-reminder-v1",
        "class-level-activation-v1",
        "class-level-static-scope-v1",
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        if record.layout != "class" or "class" not in record.type_line.casefold():
            continue
        potential = [
            ability
            for ability in card.get("abilities", [])
            if ability.get("status") != "exact"
            and structural_line.fullmatch(_source_line(record, ability))
            is not None
        ]
        if len(potential) != 3:
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        lifecycle_nodes = [
            node
            for face in compiled.faces
            for node in face.nodes
            if node.exact and node.template_id in lifecycle_templates
        ]
        if len(lifecycle_nodes) != 5:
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
        residual_delta = max(
            0, base_residuals - len(compiled.material_residuals)
        )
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


def _fixed_token_production_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact gains from the bounded fixed token-production grammar."""

    registry = load_default_capability_registry()
    matched_cards: dict[str, int] = {}
    complete_cards: set[str] = set()
    exact_ability_gain = 0
    expected_residual_reduction = 0
    existing_exact_sibling_nodes = 0
    remaining_residual_sibling_nodes = 0
    unsupported_sibling_cards = 0
    unsupported_grammar_cards: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        blockers = {
            str(value) for value in card.get("minimum_known_blocker_set", ())
        }
        if not (
            blockers.intersection(_FIXED_TOKEN_PRODUCTION_FAMILIES)
            or (
                _CONTINUOUS_LAYER_FAMILY in blockers
                and "Afterlife" in getattr(record, "keywords", ())
            )
        ):
            continue
        compiled = compile_oracle_card(
            record,
            capability_registry=registry,
            capability_profile="commander_review",
        )
        previous_exact = int(card.get("exact_ability_count") or 0)
        current_exact = sum(
            int(node.exact)
            for face in compiled.faces
            for node in face.nodes
        )
        ability_gain = max(0, current_exact - previous_exact)
        if not ability_gain:
            unsupported_grammar_cards.add(oracle_id)
            continue
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
        )
        residual_reduction = max(
            0,
            previous_residuals - len(compiled.material_residuals),
        )
        remaining = len(compiled.material_residuals)
        matched_cards[oracle_id] = remaining
        exact_ability_gain += ability_gain
        expected_residual_reduction += residual_reduction
        existing_exact_sibling_nodes += previous_exact
        remaining_residual_sibling_nodes += remaining
        if (
            card.get("oracle_ir_status") != "exact"
            and compiled.status == "exact"
        ):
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
            "affected_oracle_carriers": exact_ability_gain,
            "existing_exact_sibling_nodes": existing_exact_sibling_nodes,
            "remaining_residual_sibling_nodes": (
                remaining_residual_sibling_nodes
            ),
            "trusted_program_transitions": len(complete_cards),
            "unresolved_program_transitions": (
                len(matched_cards) - len(complete_cards)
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


def _count_represented_quoted_grants(
    compiled: Any,
    candidates: list[Mapping[str, Any]],
    template_ids: set[str],
) -> int:
    represented = 0
    for ability in candidates:
        face_id = str(ability.get("face_id") or "front")
        source_line = int(ability.get("source_line") or 0)
        face = next(
            (value for value in compiled.faces if value.face_id == face_id),
            None,
        )
        if face is None:
            continue
        outer = [
            node
            for node in face.nodes
            if node.span.line == source_line
            and node.exact
            and node.template_id in template_ids
        ]
        inner = [
            node
            for node in face.nodes
            if node.span.line == source_line
            and node.exact
            and node.kind.startswith("granted_")
        ]
        if len(outer) == 1 and len(inner) == 1:
            represented += 1
    return represented


def _typed_quoted_ability_grant_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure exact typed inner programs behind attached or queried grants."""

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
    template_ids = {
        "continuous-attached-fixed-characteristics-granted-ability-v1",
        "continuous-fixed-query-granted-ability-v1",
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _CONTINUOUS_LAYER_FAMILY
            in {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            }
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
        represented = _count_represented_quoted_grants(
            compiled, candidates, template_ids,
        )
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            len(ability.get("residuals", ()))
            for ability in card.get("abilities", ())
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
        if (
            card.get("oracle_ir_status") != "exact"
            and compiled.status == "exact"
        ):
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


def _count_represented_template_pairs(
    compiled: Any,
    candidates: list[Mapping[str, Any]],
    template_ids: set[str],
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
                and node.template_id in template_ids
            ]
            if face is not None
            else []
        )
        if (
            len(nodes) == 2
            and {node.template_id for node in nodes} == template_ids
        ):
            represented += 1
    return represented


def _partner_with_measurement(
    *,
    frontier: Mapping[str, Any],
    bundle_id: str,
    probe_id: str,
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
) -> dict[str, Any]:
    """Measure the indivisible setup-and-entry Partner with production."""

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
    template_ids = {
        COMMANDER_PAIRING_TEMPLATE_ID,
        PARTNER_WITH_SEARCH_TEMPLATE_ID,
    }
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        candidates = [
            ability
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
            and _CONTINUOUS_LAYER_FAMILY
            in {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", ()
                )
            }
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
        represented = _count_represented_template_pairs(
            compiled, candidates, template_ids,
        )
        if not represented:
            unsupported_grammar_cards.add(oracle_id)
            continue
        if represented != len(candidates):
            unsupported_grammar_cards.add(oracle_id)
        previous_residuals = sum(
            max(1, len(ability.get("residuals", ())))
            for ability in card.get("abilities", ())
            if ability.get("status") != "exact"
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
