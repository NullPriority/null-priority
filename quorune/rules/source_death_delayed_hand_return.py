"""Schedule one sealed death's physical arrivals for the next end step."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..delayed_object_model import (
    OBJECT_TIMINGS, RESOLVE_OBJECT_ACTION, SCHEDULE_OBJECT_ACTION, SOURCE_DEATH_HAND_CAPABILITY,
    SOURCE_DEATH_HAND_DEPENDENCIES,
    CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY, CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES,
    controlled_death_delayed_return_condition,
    uses_controlled_death_delayed_return, uses_source_death_hand_return,
    validate_delayed_object_instruction,
)
from ..errors import GameRuleError
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .death_battlefield_return import DEATH_BATTLEFIELD_ARRIVALS, decode_death_battlefield_arrivals
from .effect_shape_walkers import nested_effects


CONTROLLED_DEATH_OBSERVER = "controlled_death_delayed_observer"
OTHER_DEATH_HAND_OBSERVER = "other_death_owner_hand_observer"
OTHER_DEATH_HAND_CAPABILITY = "trigger.delayed.other_controlled_death_owner_hand"
MULTICOLOR_DEATH_HAND_FIELD = "other_multicolored_death_owner_hand_v1"
MULTICOLOR_DEATH_HAND_CAPABILITY = "trigger.delayed.other_multicolored_death_owner_hand"
MULTICOLOR_DEATH_HAND_TEMPLATE = "other-controlled-multicolored-death-owner-hand-next-end-step-v1"
OTHER_DEATH_HAND_DEPENDENCIES = (
    OTHER_DEATH_HAND_CAPABILITY, *SOURCE_DEATH_HAND_DEPENDENCIES, "trigger.event.qualified_zone_change",
)


MULTICOLOR_DEATH_HAND_DEPENDENCIES = (
    MULTICOLOR_DEATH_HAND_CAPABILITY, *SOURCE_DEATH_HAND_DEPENDENCIES, "trigger.event.qualified_zone_change",
)


def other_death_hand_condition():
    return native.delayed_other_owner_hand_condition(False)


def multicolor_death_hand_condition():
    return native.delayed_other_owner_hand_condition(True)


def capture_controlled_death_observer(source, program):
    if MULTICOLOR_DEATH_HAND_CAPABILITY in program.capability_dependencies:
        return {OTHER_DEATH_HAND_OBSERVER: source.controller, MULTICOLOR_DEATH_HAND_FIELD: 1,
                "source_logical_object_id": source.logical_object_id}
    if OTHER_DEATH_HAND_CAPABILITY in program.capability_dependencies:
        return {OTHER_DEATH_HAND_OBSERVER: source.controller}
    if CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY in program.capability_dependencies:
        return {CONTROLLED_DEATH_OBSERVER: source.controller}
    return {}


def source_death_hand_runtime_dependencies(program):
    effects = tuple(nested_effects((program.effects, program.handlers, program.target_schema)))
    mode = native.delayed_return_program_mode(
        CONTROLLED_DEATH_DELAYED_RETURN_CAPABILITY in program.capability_dependencies
        or any(uses_controlled_death_delayed_return(effect) for effect in effects),
        OTHER_DEATH_HAND_CAPABILITY in program.capability_dependencies,
        SOURCE_DEATH_HAND_CAPABILITY in program.capability_dependencies
        or any(uses_source_death_hand_return(effect) for effect in effects),
        MULTICOLOR_DEATH_HAND_CAPABILITY in program.capability_dependencies
        or program.provenance.get("template_id") == MULTICOLOR_DEATH_HAND_TEMPLATE,
    )
    if mode is None:
        return ()
    if mode == "source-hand":
        condition = None
        dependencies = SOURCE_DEATH_HAND_DEPENDENCIES
    elif mode == "other-multicolor-hand":
        condition = FrozenMap(multicolor_death_hand_condition())
        dependencies = MULTICOLOR_DEATH_HAND_DEPENDENCIES
    elif mode == "other-hand":
        condition = FrozenMap(other_death_hand_condition())
        dependencies = OTHER_DEATH_HAND_DEPENDENCIES
    else:
        condition = FrozenMap(controlled_death_delayed_return_condition())
        dependencies = CONTROLLED_DEATH_DELAYED_RETURN_DEPENDENCIES
    actual_condition = FrozenMap(program.event_condition) if program.event_condition is not None else None
    if not native.delayed_return_program_has_scope(program, mode, actual_condition == condition):
        raise ValueError("Delayed death return requires one original untargeted death trigger")
    effect = validate_delayed_object_instruction(program.effects[0], compiled=True)
    recognizes = uses_controlled_death_delayed_return if mode == "controlled-battlefield" else uses_source_death_hand_return
    if not recognizes(effect):
        raise ValueError("Delayed death return changed its original destination and observer scope")
    return dependencies


def bind_source_death_hand_return(effect, item):
    facts = item.context
    expected_object = native.validate_delayed_death_occurrence(item, uses_controlled_death_delayed_return(effect))
    arrivals = decode_death_battlefield_arrivals(facts.get(DEATH_BATTLEFIELD_ARRIVALS))
    if facts.get("composition") is None and arrivals:
        row, = arrivals
        if not native.delayed_return_arrival_matches(facts, row, expected_object):
            raise ValueError("Delayed death return has a different physical graveyard arrival")
    return {**effect, "object": [row.to_dict() for row in arrivals]}


def _resolving_item(host, effect, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if (item is None or (item.kind != "triggered_ability" and not native.delayed_other_multicolor_copy_matches(item))
            or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Delayed owner-hand return requires its original resolving trigger")
    return item


def _schedule_return(host, item, actor, instruction, arrivals):
    from ..trigger_processing import schedule_delayed_trigger

    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not source_death_hand_runtime_dependencies(program)
            or (OTHER_DEATH_HAND_OBSERVER in item.context) != bool(
                {OTHER_DEATH_HAND_CAPABILITY, MULTICOLOR_DEATH_HAND_CAPABILITY}.intersection(program.capability_dependencies))
            or (MULTICOLOR_DEATH_HAND_FIELD in item.context)
            != (MULTICOLOR_DEATH_HAND_CAPABILITY in program.capability_dependencies)
            or FrozenMap(instruction) != FrozenMap(bind_source_death_hand_return(program.effects[0], item))):
        raise ValueError("Delayed death return does not match its original ability")
    future = {**instruction, "op": RESOLVE_OBJECT_ACTION}
    future.pop("timing")
    label = ("Return the original graveyard card under your control" if uses_controlled_death_delayed_return(instruction)
             else "Return the original graveyard card to its owner's hand")
    delayed_context = {"dynamic_effects": [future]}
    if MULTICOLOR_DEATH_HAND_CAPABILITY in program.capability_dependencies:
        delayed_context[MULTICOLOR_DEATH_HAND_FIELD] = 1
    return schedule_delayed_trigger(
        host, controller=actor, label=label,
        event_kind="step.begin", condition=OBJECT_TIMINGS["next_end_step"],
        stack_template={"context": delayed_context}, once=True,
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
