"""Schedule one sealed death's physical arrivals for the next end step."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_state import ResolutionEffectSource
from ..delayed_object_model import (
    OBJECT_TIMINGS, RESOLVE_OBJECT_ACTION, SCHEDULE_OBJECT_ACTION, SOURCE_DEATH_HAND_CAPABILITY,
    SOURCE_DEATH_HAND_DEPENDENCIES, SOURCE_DEATH_HAND_EVENT,
    CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY, CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES,
    CONTROLLED_DEATH_DELAYED_RETURN_EVENT, controlled_death_delayed_return_condition,
    uses_controlled_death_delayed_return, uses_source_death_hand_return,
    validate_delayed_object_instruction,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
from .effect_shape_walkers import nested_effects


CONTROLLED_DEATH_OBSERVER = "controlled_death_delayed_observer"


def capture_controlled_death_observer(source, program):
    if CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY in program.capability_dependencies:
        return {CONTROLLED_DEATH_OBSERVER: source.controller}
    return {}


def source_death_hand_runtime_dependencies(program):
    effects = tuple(nested_effects((program.effects, program.handlers, program.target_schema)))
    controlled = (CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY in program.capability_dependencies
                  or any(uses_controlled_death_delayed_return(effect) for effect in effects))
    if not controlled and not (any(uses_source_death_hand_return(effect) for effect in effects)
                               or SOURCE_DEATH_HAND_CAPABILITY in program.capability_dependencies):
        return ()
    event = CONTROLLED_DEATH_DELAYED_RETURN_EVENT if controlled else SOURCE_DEATH_HAND_EVENT
    condition = FrozenMap(controlled_death_delayed_return_condition()) if controlled else None
    actual_condition = FrozenMap(program.event_condition) if program.event_condition is not None else None
    if ((program.event, program.active_zone) != (event, "battlefield")
            or actual_condition != condition or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or len(program.effects) != 1
            or controlled and (program.trigger_limit is not None
                               or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage)):
        raise ValueError("Delayed death return requires one original untargeted death trigger")
    effect = validate_delayed_object_instruction(program.effects[0], compiled=True)
    recognizes = uses_controlled_death_delayed_return if controlled else uses_source_death_hand_return
    if not recognizes(effect):
        raise ValueError("Delayed death return changed its original destination and observer scope")
    return CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES if controlled else SOURCE_DEATH_HAND_DEPENDENCIES



def bind_source_death_hand_return(effect, item):
    facts = item.context
    identity = facts.get("source_logical_object_id")
    death_identity = facts.get("card_object_identity")
    controlled = uses_controlled_death_delayed_return(effect)
    if (item.kind != "triggered_ability" or facts.get("event") != "permanent.graveyard"
            or facts.get("from") != "battlefield" or facts.get("to") != "graveyard"
            or type(identity) is not str or not identity or not item.source_object_id
            or type(death_identity) is not str or not death_identity):
        raise ValueError("Delayed death return lost its original battlefield occurrence")
    if controlled:
        _require_source_or_controlled_death(item, identity, death_identity)
    elif death_identity != identity:
        raise ValueError("Delayed owner-hand return lost its original source death")
    arrivals = decode_death_battlefield_arrivals(facts.get(DEATH_BATTLEFIELD_ARRIVALS))
    if facts.get("composition") is None and arrivals:
        row, = arrivals
        expected_object_id = death_identity.rpartition("@")[0] if controlled else item.source_object_id
        if (row.object_id != expected_object_id or row.reference != facts.get("card")
                or row.owner != facts.get("owner") or row.zone_change_counter != facts.get("card_zone_change_counter")):
            raise ValueError("Delayed death return has a different physical graveyard arrival")
    return {**effect, "object": [row.to_dict() for row in arrivals]}


def _require_source_or_controlled_death(item, source_identity, death_identity):
    facts = item.context
    observer = facts.get(CONTROLLED_DEATH_OBSERVER)
    if type(observer) is not str or not observer:
        raise ValueError("Delayed battlefield return lost its death-time source controller")
    if item.controller != observer and not facts.get("copied_from_stack"):
        raise ValueError("Delayed battlefield return changed its resolving controller")
    if death_identity != source_identity and (facts.get("previous_controller") != observer
            or facts.get("token") is not False or "creature" not in facts.get("types", ())):
        raise ValueError("Delayed battlefield return lost the original nontoken controlled creature")


def _resolving_item(host, effect, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if (item is None or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Delayed owner-hand return requires its original resolving trigger")
    return item


def _schedule_return(host, item, actor, instruction, arrivals):
    from ..trigger_processing import schedule_delayed_trigger

    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not source_death_hand_runtime_dependencies(program)
            or FrozenMap(instruction) != FrozenMap(bind_source_death_hand_return(program.effects[0], item))):
        raise ValueError("Delayed death return does not match its original ability")
    future = {**instruction, "op": RESOLVE_OBJECT_ACTION}
    future.pop("timing")
    label = ("Return the original graveyard card under your control" if uses_controlled_death_delayed_return(instruction)
             else "Return the original graveyard card to its owner's hand")
    return schedule_delayed_trigger(
        host, controller=actor, label=label,
        event_kind="step.begin", condition=OBJECT_TIMINGS["next_end_step"],
        stack_template={"context": {"dynamic_effects": [future]}}, once=True,
        source_object_id=item.source_object_id, source_logical_object_id=item.context["source_logical_object_id"],
        referred_object_ids=tuple(row.object_id for row in arrivals),
    ).ref


def _resolve_return(host, item, actor, instruction, arrivals, reason):
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent

    original = item.context.get("dynamic_effects", ())
    saved = {key: value for key, value in instruction.items() if key not in {"_replacement_selections", "_aura_target_refs"}}
    if (item.context.get("event") != "step.begin" or not item.context.get("delayed_trigger_ref")
            or not isinstance(original, (list, tuple)) or len(original) != 1
            or not isinstance(original[0], Mapping) or FrozenMap(original[0]) != FrozenMap(saved)):
        raise ValueError("Delayed death return lost the sealed step occurrence")
    if uses_controlled_death_delayed_return(instruction):
        return _restore_controlled_battlefield_arrivals(host, instruction, arrivals, actor, reason)
    references = tuple(row.reference for row in arrivals
                       if row.owner in host.active_seats and row.matches(host.state.cards.get(row.object_id)))
    if not references:
        return ()
    return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=references, expected_zones=("graveyard",), destination="hand",
        reason=reason, replacement_selections=tuple(instruction.get("_replacement_selections", ())),
    ))


def _restore_controlled_battlefield_arrivals(host, instruction, arrivals, actor, reason):
    from ..characteristic_evaluation import type_parts
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transitions import ZoneTransitionOwner

    aura_targets = instruction.get("_aura_target_refs", {})
    if not set(aura_targets) <= {row.object_id for row in arrivals}:
        raise ValueError("Delayed battlefield return changed the graveyard arrivals selected for Aura attachment")
    cards = tuple(
        card for row in arrivals
        if row.owner in host.active_seats and row.matches(card := host.state.cards.get(row.object_id))
        and type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0] & PERMANENT_CARD_TYPES
    )
    if not cards:
        return ()
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards), reason=reason,
        destination_controllers={card.object_id: actor for card in cards},
        putting_players={card.object_id: actor for card in cards},
        replacement_selections=tuple(instruction.get("_replacement_selections", ())),
        aura_target_refs={card.object_id: aura_targets[card.object_id] for card in cards if card.object_id in aura_targets},
    )
    return tuple(card.ref for card in moved if card.zone == "battlefield")


def apply_source_death_hand_return(host, effect, instruction, *, actor, reason):
    try:
        validate_delayed_object_instruction(instruction)
        arrivals = decode_death_battlefield_arrivals(instruction["object"])
        item = _resolving_item(host, effect, actor)
        if instruction["op"] == SCHEDULE_OBJECT_ACTION:
            return _schedule_return(host, item, actor, instruction, arrivals)
        return _resolve_return(host, item, actor, instruction, arrivals, reason)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
