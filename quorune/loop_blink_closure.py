"""Identify blink-and-mana cycles whose recurring state can be projected."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .entry_copy import copiable_oracle_id
from .loop_entry_ping import life_independent_activation, off_board_programs_are_inert
from .permissions import current_turn_controller
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD, CastCostProvenance, ObjectContinuationError
from .semantic_runtime.soulbond import SoulbondPairedGrantHandler
from .soulbond_model import SOULBOND_CHOICE_OPERATION
from .untargeted_untap_model import FixedLandUntapChoiceSpec

if TYPE_CHECKING:
    from .engine import CommanderEngine
    from .loop_entry_ping import EntryPing, OpposingEntryGain
    from .loop_shortcut import _ObservedStep


def _valid_cast_cost_provenance(card, value) -> bool:
    if card.zone != "battlefield":
        return False
    try:
        provenance = CastCostProvenance.from_dict(value)
    except ObjectContinuationError:
        return False
    return provenance.binding.matches_current(
        object_id=card.object_id,
        zone=card.zone,
        logical_object_id=card.logical_object_id,
    )


def _pairing_trigger_is_closed(program) -> bool:
    mode = "source_entry" if program.event == "permanent.enter.self" else "other_entry"
    effect = {
        "op": SOULBOND_CHOICE_OPERATION, "player": "$controller",
        "source_ref": "$source", "source_identity": "$context.source_logical_object_id", "mode": mode,
        "entered_ref": None if mode == "source_entry" else "$context.card",
        "entered_identity": None if mode == "source_entry" else "$context.card_object_identity",
    }
    condition = [{"field": f"soulbond_{'self' if mode == 'source_entry' else 'other'}_entry_available", "op": "truthy"}]
    if mode == "other_entry":
        condition.extend((
            {"field": "card", "op": "ne", "value": "$source.ref"},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
        ))
    return program.effects == [effect] and program.event_condition == {"all": condition}


def certify_blink_mana_cycle(
    host: CommanderEngine, seat: str, object_id: str, steps: tuple[_ObservedStep, ...],
    ping: EntryPing | None = None,
    opposing_gain: OpposingEntryGain | None = None,
) -> bool:
    """Bound the active programs that can observe the changing resources."""
    state = host.state
    if (state.active_player != seat or state.step != "main" or state.stack or state.continuous_effects
            or state.pending_trigger_batches or state.delayed_triggers or state.annotations
            or len(state.soulbond_pairs) != 1 or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, player) for player in state.active_seats())):
        return False
    if ping is not None and (state.damage_prevention_shields or state.damage_redirections):
        return False
    found_ping = ping is None
    found_gain = opposing_gain is None
    life_changes = ping is not None or opposing_gain is not None
    pair = state.soulbond_pairs[0]
    endpoints = {pair.first.identity.object_id, pair.second.identity.object_id}
    if pair.controller != seat or object_id not in endpoints:
        return False
    partner_id, = endpoints - {object_id}
    taps = [step for step in steps if step.offer.get("mana_ability")]
    blinks = [step for step in steps if step.offer["action"] == "activate" and not step.offer.get("mana_ability")]
    if not taps or any(step.seat != seat or step.choices for step in taps):
        return False
    if len(blinks) != 1 or blinks[0].seat != seat or blinks[0].offer.get("source") != state.cards[object_id].ref:
        return False
    by_ref = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    tapped_refs = {step.offer.get("source") for step in taps}
    if len(tapped_refs) != len(taps):
        return False
    for step in taps:
        land = by_ref.get(step.offer.get("source"))
        if land is None or land.controller != seat or land.tapped:
            return False
        printed = host.card_record(land)
        if printed is None:
            return False
        types, subtypes, supertypes = host._type_parts(printed.type_line)
        if (types != {"land"} or supertypes != {"basic"} or len(subtypes) != 1
                or step.offer.get("ability") != f"intrinsic_{next(iter(subtypes))}"):
            return False

    blink_program = None
    if life_changes:
        ability = next((ability for ability in host._activated_abilities(state.cards[object_id])
                        if ability.ability_id == blinks[0].offer.get("ability")), None)
        if ability is None or ability.builtin_semantic_key is None:
            return False
        blink_program = ability.builtin_semantic_key

    grants = SoulbondPairedGrantHandler()
    found_grant = found_untap = found_pair = False
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.object_kind != "card" or card.is_token or card.face_down or card.phased_out or card.active_face is not None
                or card.permanent_composition is not None or card.shared_type_doors is not None
                or any(
                    not (
                        (key == "last_permanent_activation" and value == [card.logical_object_id, state.turn_sequence])
                        or (key == CAST_COST_PROVENANCE_FIELD and _valid_cast_cost_provenance(card, value))
                    )
                    for key, value in card.annotations.items()
                )
                or card.attachments or card.attached_to or card.temporary_keywords
                or card.counters or card.marked_damage or card.deathtouch_damage or card.suspected_at is not None):
            return False
        zones = {card.zone, "all"}
        if card.object_id == object_id:
            zones.add("exile")
        programs = host.semantics.programs_for_oracle(copiable_oracle_id(card))
        if life_changes and card.zone != "battlefield" and not off_board_programs_are_inert(programs):
            return False
        for program in programs:
            if program.active_zone not in zones:
                continue
            if program.event in {"resolve", "activate", "cast.permission"}:
                if life_changes and (
                    program.event == "cast.permission" or (
                        program.event == "activate"
                        and not (card.object_id == partner_id and program.key == blink_program)
                        and not life_independent_activation(program)
                    )
                ):
                    return False
                continue
            if program.event == "intrinsic_ability" and not program.effects and not program.handlers and (
                "intrinsic_basic_land_mana" in program.coverage
            ):
                continue
            if program.event == "continuous" and not program.effects and not program.handlers:
                continue
            if program.trigger_limit is not None or not host.semantic_program_is_current_trusted(program):
                return False
            if card.object_id == partner_id and program.event == "characteristics.evaluate":
                if (program.effects or program.event_condition is not None or len(program.handlers) != 1
                        or program.handlers[0].get("handler_id") != grants.handler_id
                        or grants.may_affect_static_components(program.handlers[0])):
                    return False
                fragments = grants.validate(program.handlers[0]).add_ability_fragments
                if len(fragments) != 1:
                    return False
                grant = fragments[0]["value"]
                if (set(grant) != {"schema_version", "ability_id", "semantic_key", "cost_text", "effect_text",
                                    "mana", "tap_source", "sorcery_speed", "mana_ability", "fixed_mana_outputs"}
                        or grant["ability_id"] != blinks[0].offer.get("ability") or grant["tap_source"]
                        or grant["mana_ability"] or grant["fixed_mana_outputs"]):
                    return False
                activation = host.semantics.get(grant["semantic_key"])
                if (activation is None or activation.event != "activate" or activation.active_zone != "battlefield"
                        or activation.handlers or activation.target_schema or activation.event_condition is not None
                        or activation.trigger_limit is not None or not host.semantic_program_is_current_trusted(activation)):
                    return False
                found_grant = True
                continue
            if ping is not None and ping.matches_program(card, program):
                found_ping = True
                continue
            if opposing_gain is not None and opposing_gain.matches_program(card, program):
                found_gain = True
                continue
            if program.handlers or program.target_schema:
                return False
            if card.object_id == partner_id and program.event in {"permanent.enter", "permanent.enter.self"}:
                if not _pairing_trigger_is_closed(program):
                    return False
                found_pair |= program.event == "permanent.enter"
                continue
            if (card.object_id == object_id and program.event == "permanent.enter.self"
                    and program.event_condition is None and len(program.effects) == 1):
                try:
                    spec = FixedLandUntapChoiceSpec.from_effect(program.effects[0])
                except (TypeError, ValueError, KeyError):
                    return False
                if spec.scheduled or spec.maximum < len(taps):
                    return False
                found_untap = True
                continue
            return False
    return found_grant and found_untap and found_pair and found_ping and found_gain
