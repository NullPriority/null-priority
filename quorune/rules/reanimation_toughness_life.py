"""Life gain from the exact creature that a targeted Class result returns."""

from collections.abc import Mapping

from ..class_levels import CLASS_LIFECYCLE_CAPABILITY_ID
from ..continuous_effect_state import ResolutionEffectSource
from ..effect_contracts import REANIMATE_OPERATION
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .committed_quantity_followups import CommittedQuantityFollowup, fixed_quantity_effect, quantity_followup_from_count
from .effect_shape_walkers import nested_effects
from .reanimation_followup import _validate_subject, current_linked_subject


RETURNED_TOUGHNESS_LIFE_FIELD = "returned_creature_toughness_life"
RETURNED_TOUGHNESS_LIFE_MECHANIC = "reanimate-and-gain-returned-toughness"
RETURNED_TOUGHNESS_LIFE_CAPABILITY = "zone.reanimate.returned_creature_toughness_life"
RETURNED_TOUGHNESS_LIFE_DEPENDENCIES = (
    RETURNED_TOUGHNESS_LIFE_CAPABILITY, CLASS_LIFECYCLE_CAPABILITY_ID, "zone.reanimate.fixed_target",
    "zone.change.destination_replacement", "target.revalidate_resolution", "trigger.placement.apnap",
    "life.change.effect",
)
CLASS_LEVEL_EVENT = "permanent.class_level_changed"
LEVEL_THREE_CONDITION = {"field": "level", "op": "eq", "value": 3}
TARGET_SCHEMA = {"zones": ["graveyard"], "categories": ["card"], "types_any": ["creature"],
                 "owner_relation": "you", "count": 1}
_RUNTIME_FIELDS = {"_runtime_source", "_replacement_selections", "_aura_target_ref", "reason", "target_snapshot"}
_GAIN_PER_POINT = fixed_quantity_effect({"op": "life", "player": "$controller", "delta": 1})


def returned_toughness_life_effect(*, card="$target.0", controller="$controller"):
    return {"op": REANIMATE_OPERATION, "card": card, "controller": controller,
            "tapped": False, RETURNED_TOUGHNESS_LIFE_FIELD: 1}


def uses_returned_toughness_life(effect):
    return RETURNED_TOUGHNESS_LIFE_FIELD in effect


def returned_toughness_life_node_capabilities(effects, target_schema):
    if (len(effects) != 1 or not isinstance(target_schema, Mapping)
            or FrozenMap(target_schema) != FrozenMap(TARGET_SCHEMA)):
        return ()
    effect = effects[0]
    if (type(effect.get(RETURNED_TOUGHNESS_LIFE_FIELD)) is not int or effect.get("tapped") is not False
            or FrozenMap(effect) != FrozenMap(returned_toughness_life_effect())):
        return ()
    return RETURNED_TOUGHNESS_LIFE_DEPENDENCIES


def returned_toughness_life_program_dependencies(program):
    if not any(uses_returned_toughness_life(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = returned_toughness_life_node_capabilities(program.effects, program.target_schema)
    if (not required or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != (CLASS_LEVEL_EVENT + ".self", "battlefield")
            or thaw_value(program.event_condition) != LEVEL_THREE_CONDITION):
        raise ValueError("Returned toughness life requires its complete targeted Class level-three ability")
    return required


def bind_returned_toughness_life(host, effect, actor):
    try:
        expected = returned_toughness_life_effect(card=effect.get("card"), controller=actor)
        if (not isinstance(effect.get("card"), str) or not effect["card"] or effect.get("tapped") is not False
                or type(effect.get(RETURNED_TOUGHNESS_LIFE_FIELD)) is not int
                or {key: value for key, value in effect.items() if key not in _RUNTIME_FIELDS} != expected):
            raise ValueError("Returned toughness life requires its exact bound reanimation")
        subject = effect.get("target_snapshot")
        _validate_subject(subject)
        if subject["ref"] != effect["card"]:
            raise ValueError("Returned toughness life changed its original target")
        source = ResolutionEffectSource.from_effect(effect)
        item = host.state.stack[-1] if host.state.stack else None
        if (item is None or item.ref != source.stack_ref or item.kind != "triggered_ability" or item.controller != actor
                or item.context.get("event") != CLASS_LEVEL_EVENT or item.context.get("previous_level") != 2
                or item.context.get("level") != 3 or item.context.get("currently_resolving") is not True
                or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (subject["ref"],)
                or item.context.get("logical_object_id") != item.context.get("source_logical_object_id")):
            raise ValueError("Returned toughness life lost its original Class level transition or lawful target")
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not returned_toughness_life_program_dependencies(program)):
            raise ValueError("Returned toughness life requires its original complete trigger program")
        card = current_linked_subject(host, subject, zone="graveyard")
        if card is None:
            return None
        if (card.owner != actor or not card.is_card_object
                or "creature" not in host._type_parts(host._effective_card_data(card)["type_line"])[0]):
            raise ValueError("Returned toughness life requires the original owned creature card")
        return subject
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc


def life_from_returned_toughness(host, entered, subject):
    if (entered.zone != "battlefield" or entered.object_id != subject["object_id"]
            or entered.zone_change_counter != subject["zone_change_counter"] + 1):
        return CommittedQuantityFollowup(())
    data = host._effective_card_data(entered)
    if "creature" not in host._type_parts(data["type_line"])[0]:
        return CommittedQuantityFollowup(())
    return quantity_followup_from_count(_GAIN_PER_POINT, max(0, host._numeric_stat(entered.object_id, "toughness")))
