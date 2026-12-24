"""Verify the active rules scope of a compact linked-spell recharge."""

from .affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from .color_set_mana_abilities import COMMANDER_IDENTITY_MANA_HANDLER_ID
from .continuous_effect_model import ContinuousObjectIdentity
from .entry_copy import copiable_oracle_id
from .linked_ability_exile_state import LINKED_ABILITY_EXILE_ANNOTATION, current_linked_ability_exile
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .loop_rule_closure import fixed_loop_activation
from .mana_provenance import restricted_mana
from .mana_restrictions import ability_mana_spend_context
from .object_predicate import ObjectQuerySpec
from .permissions import current_turn_controller
from .rules.linked_hand_copy_cast import COPY_CHOICE, effect_pair
from .semantic_runtime.mana_spending import current_mana_spending_policy


def certify_linked_spell_projection(host, plan) -> bool:
    state, seat = host.state, plan.seat
    if (state.active_player != seat or state.priority_player != seat or state.stack or state.step != "main"
            or state.continuous_effects or state.pending_trigger_batches or state.delayed_triggers or state.annotations
            or state.soulbond_pairs or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())):
        return False
    source = next((card for card in state.cards.values() if card.ref == plan.source and card.zone == "battlefield"), None)
    original = state.cards.get(plan.original)
    if source is None or source.controller != seat or original is None or original.zone != "exile":
        return False
    activation = next((ability for ability in host._activated_abilities(source) if ability.ability_id == plan.ability), None)
    if (activation is None or not activation.tap_source or activation.activation_conditions or activation.activation_limit
            or activation.sacrifice_source or activation.choices or activation.target_schema
            or activation.generic_reduction_per_legendary_creature or activation.mana.get("GENERIC") != 2
            or sum(activation.mana.values()) != 2):
        return False
    context = ability_mana_spend_context(host._effective_card_data(source)["type_line"], source_zone=source.zone,
                                         activation_id=plan.ability, payer=seat)
    if (restricted_mana(state.players[seat]) or any(host._snow_mana_pool(seat, context).values())
            or current_mana_spending_policy(host, seat, context) is not None):
        return False
    ability_program = host.semantics.get(activation.builtin_semantic_key)
    if ability_program is None or len(ability_program.effects) != 1 or not host.semantic_program_is_current_trusted(ability_program):
        return False
    try:
        pair = effect_pair(ability_program.effects[0], COPY_CHOICE)
    except ValueError:
        return False
    links = current_linked_ability_exile(host, source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
                                         ability_pair=pair)
    if len(links) != 1 or (links[0].object_id, links[0].logical_object_id) != (plan.original, plan.original_incarnation):
        return False
    untap = AffectedPermanentSetSpec(query=ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
                                    controller_relation=PermanentControllerRelation.ACTOR)
    resolution = [program for program in host.semantics.programs_for_oracle(copiable_oracle_id(original))
                  if program.event == "resolve" and program.active_zone == "stack"]
    if (len(resolution) != 1 or resolution[0].handlers or resolution[0].target_schema or resolution[0].cost_schema
            or not host.semantic_program_is_current_trusted(resolution[0]) or resolution[0].effects != [{
                "op": "set_public_tap_state", "source": "$source", "set": untap.to_dict(), "tapped": False,
            }]):
        return False

    mana_sources = {ref: (ability, dict(bundle)) for ref, ability, bundle in plan.mana_actions}
    verified = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.object_kind != "card" or card.is_token or card.face_down or card.phased_out or card.active_face is not None
                or card.attachments or card.attached_to or card.permanent_composition is not None or card.shared_type_doors is not None
                or card.counters or card.marked_damage or card.temporary_keywords
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                    if key != CAST_COST_PROVENANCE_FIELD
                    and not (card is original and key == LINKED_ABILITY_EXILE_ANNOTATION)
                )):
            return False
        mana_key = None
        if card.ref in mana_sources:
            ability_id, bundle = mana_sources[card.ref]
            ability = next((row for row in host._activated_abilities(card) if row.ability_id == ability_id), None)
            if (card.zone != "battlefield" or card.controller != seat or card.tapped or ability is None
                    or not ability.mana_ability or not ability.tap_source or ability.sacrifice_source or ability.choices
                    or ability.activation_conditions or ability.activation_limit or any(ability.mana.values())
                    or ability.life_payment or ability.mana_spend_restriction):
                return False
            fixed_output = any({color: value for color, value in option.to_dict()["bundle"].items() if value} == bundle
                               for option in ability.fixed_mana_outputs)
            commander_output = ability.color_set_mana_output is not None and ability.color_set_mana_output.uses_commander_identity
            if not fixed_output and not (commander_output and len(bundle) == 1 and sum(bundle.values()) == 1
                                         and set(bundle) <= set(host._commander_identity(seat))):
                return False
            mana_key = ability.builtin_semantic_key
            verified.add(card.ref)
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card)):
            if program.active_zone not in {card.zone, "all"} or program.event == "resolve":
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if card is source and (program.key == ability_program.key or program.event == "permanent.enter.self"):
                continue
            if (program.key == mana_key and not program.effects
                    and all(handler.get("handler_id") in {"ability.activated.mana.fixed-output.v1", "activation.catalog.pinned.v1",
                                                         COMMANDER_IDENTITY_MANA_HANDLER_ID} for handler in program.handlers)):
                continue
            if fixed_loop_activation(program):
                continue
            return False
    return verified == set(mana_sources)
