"""Activate exact, equivalent tap-for-mana offers as one priority command."""

from collections.abc import Mapping, Sequence
from copy import deepcopy

from ...characteristic_read_frames import characteristic_read_frame
from ...errors import GameRuleError
from ...replacement.ordering import ReplacementChoiceRequired

GROUP_REFS = "mana_group_refs"


def is_plain_tap_offer(offer: Mapping) -> bool:
    return (
        offer.get("action") == "activate"
        and offer.get("from") == "battlefield"
        and offer.get("mana_ability") is True
        and offer.get("cost_summary") == {"tap": 1}
        and not any(offer.get(field) for field in ("choice_schema", "cost_options", "target_schema"))
    )


def fixed_output(host, seat, card, offer: Mapping):
    if (
        card is None or card.zone != "battlefield" or card.controller != seat
        or card.tapped or card.phased_out or card.face_down or card.is_commander
        or card.attached_to or card.attachments or card.attacking or card.blocking
        or not is_plain_tap_offer(offer)
    ):
        return None
    ability = next((row for row in host._activated_abilities(card) if row.ability_id == offer.get("ability")), None)
    if (
        ability is None or not ability.tap_source or not ability.mana_ability
        or len(ability.fixed_mana_outputs) != 1
        or ability.dynamic_mana_output or ability.color_set_mana_output
        or ability.mana_spend_restriction or ability.fixed_mana_result
        or ability.activation_limit
    ):
        return None
    return ability.fixed_mana_outputs[0]


def _source_profile(card):
    return (
        card.oracle_id, card.printing, card.owner, card.active_face, card.object_kind,
        card.counters, card.marked_damage, card.temporary_keywords, card.annotations,
        card.regeneration_shields, card.goaded_by, card.suspected_at, card.monstrous_value,
        card.renowned, card.harnessed, card.class_level, card.unearthed, card.permanent_composition,
    )


def _ability_is_plain_batchable(ability) -> bool:
    return (
        ability is not None
        and ability.tap_source is True
        and ability.mana_ability is True
        and len(ability.fixed_mana_outputs) == 1
        and not any(
            (
                ability.untap_source,
                ability.exert_source,
                ability.sacrifice_source,
                ability.discard_source,
                ability.exile_source,
                ability.life_payment,
                ability.energy_payment,
                ability.random_discard_payment,
                ability.loyalty_delta is not None,
                ability.source_counter_removal_cost is not None,
                ability.source_counter_placement_cost is not None,
                sum(ability.mana.values()),
                ability.choices,
                ability.activation_limit is not None,
                ability.granting_attachment_payment,
                ability.exile_library_top,
                ability.mill_library_cost,
                ability.discard_hand,
                ability.mana_cost_options,
                ability.variable_colored_reveal_price,
                ability.waterbend,
                ability.forecast,
                ability.source_hand_return,
                ability.source_library_bottom,
                ability.announced_energy_reanimation,
                ability.mana_spend_restriction,
                ability.fixed_mana_result,
                ability.dynamic_mana_output,
                ability.color_set_mana_output,
                ability.ticket_payment,
            )
        )
    )


def _can_batch_plain_mana_group(
    host,
    seat: str,
    refs: Sequence[str],
    sources: Mapping[str, object],
    ability,
    offers_by_ref: Mapping[str, Mapping],
    signature,
    output,
) -> tuple[bool, bool, bool]:
    """Return (eligible, source_was_snow, source_was_treasure) for O(N) batch commit."""
    from ...activation_usage import activation_usage_verdict
    from ...engine import _uses_stock_live_observer_host
    from ...haste import summoning_sickness_prohibits_tap_or_untap_cost
    from ...mana_ability_runtime import activated_mana_spending_rule
    from ...native_observer_interest import (
        _stock_tap_observer_readers,
        _tap_ambient_effects_present,
        can_skip_plain_live_observer,
    )
    from ...rules.creature_ability_activation import capture_creature_ability_activation
    from ...rules.first_tap_untap import CAPABILITY as FIRST_TAP_CAPABILITY
    from ...semantic_runtime.mana_spending import has_tap_mana_multiplier_program
    from ...spell_mana_counts import is_treasure_mana_source
    from ...trigger_discovery import _event_programs_for_source
    from ...triggered_mana import (
        LAND_MANA_TAP_EVENT,
        SOURCE_MANA_TAP_EVENT,
        _observes_artifact_mana_taps,
        _observes_mana_taps,
        fixed_mana_providers,
    )

    if not _ability_is_plain_batchable(ability):
        return False, False, False
    state = host.state
    if (
        state.continuous_effects
        or state.pending_trigger_batches
        or state.pending_decision is not None
        or getattr(state, "tap_state_event_version", None) not in (None, 1)
        or not _uses_stock_live_observer_host(host)
        or not _stock_tap_observer_readers(host, host.semantics)
    ):
        return False, False, False
    try:
        if state.priority_player != seat:
            return False, False, False
        if (
            _tap_ambient_effects_present(host)
            or fixed_mana_providers(host)
            or has_tap_mana_multiplier_program(host)
            or _observes_mana_taps(host, SOURCE_MANA_TAP_EVENT)
            or _observes_mana_taps(host, LAND_MANA_TAP_EVENT)
            or _observes_artifact_mana_taps(host)
        ):
            return False, False, False
        if any(
            FIRST_TAP_CAPABILITY in program.capability_dependencies
            for program in host.semantics.programs_for_event("permanent.tap")
        ):
            return False, False, False
        # Verify zero permanent.tap observers across all semantic event sources once.
        for observer in host._semantic_event_sources():
            if observer.zone == "battlefield":
                if not can_skip_plain_live_observer(host, observer, "permanent.tap"):
                    return False, False, False
            else:
                _, _, matches = _event_programs_for_source(
                    host, observer, "permanent.tap",
                    source_zones=None, source_characteristics=None,
                )
                if matches:
                    return False, False, False
        first_card = sources[refs[0]]
        data = host._effective_card_data(first_card)
        card_types, subtypes, supertypes = host._type_parts(str(data.get("type_line") or ""))
        source_was_snow = "snow" in supertypes
        source_was_treasure = is_treasure_mana_source(state, card_types, subtypes)
        # Validate every card in the batch before mutating any state.
        for ref in refs:
            card = sources[ref]
            if (
                _source_profile(card) != signature
                or fixed_output(host, seat, card, offers_by_ref[ref]) != output
            ):
                return False, False, False
            if summoning_sickness_prohibits_tap_or_untap_cost(
                host, card, as_though_haste=host._may_activate_creature_as_haste(seat, card),
            ):
                return False, False, False
            status, _ = host._activation_condition_status(seat, ability, card)
            if status != "payable":
                return False, False, False
            verdict = activation_usage_verdict(
                card, ability_id=ability.ability_id, limit=None,
                turn_sequence=state.turn_sequence,
            )
            if not verdict.available:
                return False, False, False
            if activated_mana_spending_rule(ability, card, seat) is not None:
                return False, False, False
            if capture_creature_ability_activation(host, seat, card, nonmana=False) is not None:
                return False, False, False
    except (GameRuleError, ReplacementChoiceRequired):
        return False, False, False
    return True, source_was_snow, source_was_treasure


def _commit_plain_mana_group_batch(
    host,
    seat: str,
    refs: Sequence[str],
    sources: Mapping[str, object],
    ability,
    output: Mapping[str, int],
    *,
    source_was_snow: bool,
    source_was_treasure: bool,
) -> None:
    """Single-pass O(N) commit matching N sequential plain tap-mana activations."""
    from ...activation_usage import activation_marker, record_permanent_activation
    from ...control_effects import record_source_transition, synchronize_control_effects
    from ...mana_provenance import append_mana_lots
    from ...mana_undo import ReversibleManaActivation, clear_mana_undo_stack, extend_mana_undo
    from ...printed_mana_cost_model import records_mana_origins
    from ...soulbond_state import reconcile_soulbond_pairs
    from ...util import normalize_mana_bundle

    host._check_priority(seat)
    state = host.state
    previous_stack = tuple(item.ref for item in state.stack)
    record_origins = records_mana_origins(state)
    turn_seq = state.turn_sequence
    phase = state.phase
    step = state.step
    priority_epoch = state.priority_epoch
    bundle = normalize_mana_bundle(output.bundle)
    bundle_nonzero = {color: amount for color, amount in bundle.items() if amount}
    player = state.players[seat]
    track_lots = record_origins or source_was_snow or source_was_treasure
    lot_entries = []
    undo_entries = []
    reversible_base = not source_was_snow and not source_was_treasure

    for ref in refs:
        card = sources[ref]
        previous_activation = activation_marker(card)
        card.tapped = True
        if card.source_continuity is not None:
            record_source_transition(host, card, previous_tapped=False)
        record_permanent_activation(card, card.logical_object_id, turn_seq)
        if track_lots:
            traits = {
                "snow": source_was_snow,
                "treasure": source_was_treasure,
            }
            if record_origins:
                traits["source_ref"] = card.ref
                traits["producer_identity"] = (card.object_id, card.logical_object_id)
            lot_entries.append((bundle, traits))
        else:
            lot_entries.append((bundle, {}))
        host._log(
            seat,
            "mana.ability",
            f"{seat} activated {card.ref} {ability.ability_id} for mana.",
            {
                "source": card.ref,
                "ability": ability.ability_id,
                "from": "battlefield",
                "bundle": dict(bundle_nonzero),
                "cost_objects": [],
            },
            importance=0,
            changed_objects=[card.object_id],
            changed_players=[seat],
        )
        if reversible_base:
            undo_entries.append(
                ReversibleManaActivation.create(
                    source_object_id=card.object_id,
                    source_logical_object_id=card.logical_object_id,
                    source_ref=card.ref,
                    ability_id=ability.ability_id,
                    bundle=bundle,
                    turn_sequence=turn_seq,
                    phase=phase,
                    step=step,
                    priority_epoch=priority_epoch,
                    previous_activation=previous_activation,
                )
            )

    append_mana_lots(player, lot_entries)
    if reversible_base:
        extend_mana_undo(player.stats, undo_entries)
    else:
        clear_mana_undo_stack(player.stats)
    reconcile_soulbond_pairs(host)
    synchronize_control_effects(host, reason="source tap state changed")
    if host._stabilize():
        clear_mana_undo_stack(player.stats)
    else:
        host.turn_priority.retain_priority_after_action(seat)
    if state.pending_decision is not None or tuple(item.ref for item in state.stack) != previous_stack:
        raise GameRuleError("The group was interrupted. Activate its sources individually.")


def commit_mana_group(host, decision, seat: str, response: Mapping) -> None:
    refs = response.get(GROUP_REFS)
    if (
        not isinstance(refs, list) or len(refs) < 2
        or any(type(ref) is not str or not ref for ref in refs)
        or len(set(refs)) != len(refs) or refs[0] != response.get("source")
    ):
        raise GameRuleError("Choose distinct sources from the current mana group.")
    ability = response.get("ability")
    legal = decision.payload_by_actor.get(seat, {}).get("legal", {})
    offers_by_ref = {
        row["source"]: row for row in legal.get("actions", ())
        if row.get("ability") == ability and is_plain_tap_offer(row)
    }
    sources = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    if any(ref not in sources or ref not in offers_by_ref for ref in refs):
        raise GameRuleError("A chosen source was not offered for this mana ability.")
    first = sources[refs[0]]
    signature = deepcopy(_source_profile(first))
    with host.transaction():
        with characteristic_read_frame(host):
            output = fixed_output(host, seat, first, offers_by_ref[first.ref])
            if output is None:
                raise GameRuleError("This mana ability must be activated individually.")
            selected_ability = next(
                (row for row in host._activated_abilities(first) if row.ability_id == ability),
                None,
            )
            eligible, source_was_snow, source_was_treasure = _can_batch_plain_mana_group(
                host, seat, refs, sources, selected_ability, offers_by_ref, signature, output,
            )
        if eligible:
            _commit_plain_mana_group_batch(
                host, seat, refs, sources, selected_ability, output,
                source_was_snow=source_was_snow, source_was_treasure=source_was_treasure,
            )
            return
        previous_stack = tuple(item.ref for item in host.state.stack)
        for ref in refs:
            card = sources[ref]
            with characteristic_read_frame(host):
                if (
                    _source_profile(card) != signature
                    or fixed_output(host, seat, card, offers_by_ref[ref]) != output
                ):
                    raise GameRuleError("The selected sources no longer have equivalent mana abilities.")
            try:
                host._activate(seat, {"source": ref, "ability": ability, "from": "battlefield"})
            except ReplacementChoiceRequired as exc:
                raise GameRuleError("A chosen source needs a mana choice. Activate it individually.") from exc
            if host.state.pending_decision is not None or tuple(item.ref for item in host.state.stack) != previous_stack:
                raise GameRuleError("The group was interrupted. Activate its sources individually.")


def annotate_mana_offers(host, seat: str, actions: Sequence[dict]) -> None:
    """Decorate the authorized pilot's wire actions without changing the rules catalog."""
    offers = [offer for offer in actions if is_plain_tap_offer(offer) and not offer.get("form")]
    if len(offers) < 2:
        return
    cards = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield"}
    candidates = {}
    for offer in offers:
        card = cards.get(offer.get("source"))
        if card is not None:
            candidates.setdefault((card.oracle_id, offer.get("ability")), []).append((card, offer))
    for rows in candidates.values():
        if len(rows) < 2:
            continue
        payable = [(card, offer) for card, offer in rows if fixed_output(host, seat, card, offer) is not None]
        if len(payable) >= 2:
            for _, offer in payable:
                offer["bulk_mana"] = True
