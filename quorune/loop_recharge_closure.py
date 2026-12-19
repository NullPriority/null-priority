"""Prove that public damage and a counter recharge preserve the next iteration."""

from .characteristic_fragments import CharacteristicQuantityReduction
from .continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin, Layer
from .entry_counter_model import DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID
from .loop_rule_closure import fixed_loop_activation
from .object_query import ObjectQuerySpec
from .permissions import current_turn_controller
from .semantic_runtime.fixed_characteristic_settings import ConditionalCreatureTypeRemovalHandler


def _fixed_devotion_type_setting(program) -> bool:
    handler = ConditionalCreatureTypeRemovalHandler()
    if program.event != handler.event or program.effects or len(program.handlers) != 1:
        return False
    descriptor, = program.handlers
    if descriptor.get("handler_id") != handler.handler_id:
        return False
    condition = handler.validate(descriptor)
    return condition.quantity is not None and condition.quantity.reduction is CharacteristicQuantityReduction.DEVOTION


def certify_recharge_interval(host, seat, source, outcome) -> bool:
    state = host.state
    trigger = next((card for card in state.cards.values() if card.ref == outcome.trigger), None)
    if (state.active_player != seat or state.step != "main" or state.stack or state.pending_trigger_batches
            or state.delayed_triggers or state.annotations or state.soulbond_pairs
            or state.damage_prevention_shields or state.damage_redirections
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())
            or state.players[outcome.target].stats.get("protection_from_everything_until_next_turn")
            or source.zone != "battlefield" or source.controller != seat or source.ref != outcome.source
            or source.counters.keys() != {outcome.counter}
            or source.counters.get(outcome.counter, 0) <= outcome.count
            or trigger is None or trigger.zone != "battlefield" or trigger.controller != seat):
        return False
    for effect in state.continuous_effects or ():
        if (effect.layer is not Layer.ABILITY or effect.depends_on
                or effect.origin is not ContinuousEffectOrigin.RESOLUTION
                or effect.duration is not ContinuousEffectDuration.UNTIL_END_OF_TURN
                or effect.applies != ObjectQuerySpec(zones=("battlefield",))
                or effect.denied_keyword_grants
                or tuple((op.op, str(op.value).casefold()) for op in effect.operations) != (("add_ability", "lifelink"),)
                or len(effect.locked_objects) != 1 or effect.locked_objects[0].object_id != source.object_id
                or effect.locked_objects[0].logical_object_id != source.logical_object_id):
            return False
    damage = {"op": "damage", "source": "$source", "target": "$target.0", "amount": outcome.damage}
    recharge = {"op": "place_counters", "card": "$target.0", "counter": outcome.counter,
                "amount": outcome.count, "source": "$source"}
    damage_seen = recharge_seen = False
    for card in state.cards.values():
        if card.zone in {"outside", "library"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.deathtouch_damage
                or (card is not source and card.counters) or card.object_kind != "card"):
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"resolve", "step.begin"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if program.event == "activate" and fixed_loop_activation(program):
                if card is source and program.effects == [damage] and any(
                    descriptor.get("ability", {}).get("ability_id") == outcome.ability for descriptor in program.handlers
                ):
                    damage_seen = True
                continue
            if (card is source and program.event == "zone.change" and not program.effects and program.handlers
                    and all(h.get("handler_id") == DYNAMIC_SELF_ENTRY_COUNTER_HANDLER_ID for h in program.handlers)):
                continue
            if card is trigger and _fixed_devotion_type_setting(program):
                continue
            if (card is trigger and program.key == outcome.program and not program.handlers
                    and program.event == "life.gained" and program.effects == [recharge]
                    and program.event_condition == {"field": "player", "op": "eq", "value": "$source.controller"}):
                recharge_seen = True
                continue
            return False
    return damage_seen and recharge_seen
