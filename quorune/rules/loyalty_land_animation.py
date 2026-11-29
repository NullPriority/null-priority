"""One optional loyalty target with ordered counters, untap and retaining layers."""

from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, LOYALTY_TARGET_LAND_ANIMATION_VERSION,
    loyalty_target_land_animation_spec,
)
from .effect_shape_walkers import nested_effects


CAPABILITY = "activation.loyalty.counter_untap_land_animation"
MECHANIC = "loyalty-counter-untap-land-animation"
MECHANICS = (MECHANIC, "cr-115-targets", "cr-122-counters", "tap-and-untap",
             "cr-611-continuous-effects", "haste", "vigilance")
_TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1,
                     "types_any": ["land"], "types_none": ["creature"], "controller_relation": "you"})


def loyalty_land_animation_template(text):
    if " ".join(text.casefold().replace("’", "'").split()) != (
        "put three +1/+1 counters on up to one target noncreature land you control. untap it. "
        "it becomes a 0/0 elemental creature with vigilance and haste that's still a land."
    ):
        return None
    return ("loyalty-counter-untap-land-animation-v1", _effects(), thaw_value(_TARGET), MECHANICS)


def _effects():
    card = "$target.0"
    return (
        {"op": "place_counters", "card": card, "counter": "+1/+1", "amount": 3, "source": "$source"},
        {"op": "untap", "card": card},
        {"op": CHARACTERISTIC_OPERATION, "schema_version": LOYALTY_TARGET_LAND_ANIMATION_VERSION,
         "card": card, "characteristics": loyalty_target_land_animation_spec().to_dict()},
    )


def uses_loyalty_land_animation(effect):
    return (effect.get("op") == CHARACTERISTIC_OPERATION
            and effect.get("schema_version") == LOYALTY_TARGET_LAND_ANIMATION_VERSION)


def loyalty_land_animation_capabilities(effects, target_schema, active_zone, cost_schema):
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    cost = (cost_schema or {}).get("loyalty_delta")
    if (active_zone != "battlefield" or type(cost) is not int or cost != 1
            or cost_schema.get("text") != "+1" or not target_schema
            or type(target_schema.get("up_to")) is not int
            or FrozenMap(target_schema) != _TARGET
            or tuple(FrozenMap(effect) for effect in effects) != tuple(FrozenMap(effect) for effect in _effects())
            or type(effects[0]["amount"]) is not int):
        return ()
    required_target = {key: value for key, value in target_schema.items() if key != "up_to"}
    required_target["count"] = 1
    return (CAPABILITY, "counter.producer.fixed_effect", "permanent.untap.effect",
            *direct_target_predicate_capabilities(required_target),
            *loyalty_target_land_animation_spec().capability_dependencies)


def loyalty_land_animation_runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and not any(
        uses_loyalty_land_animation(effect) for effect in nested_effects(program.effects)
    ):
        return ()
    required = loyalty_land_animation_capabilities(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if not required or program.event != "activate" or len(program.handlers) != 1 or program.event_condition is not None:
        raise ValueError("Land animation requires the original optional loyalty activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if ability.mana_ability or ability.builtin_semantic_key != program.key or ability.loyalty_delta != 1:
        raise ValueError("Land animation must use its own paid loyalty activation")
    return required


def check_loyalty_land_animation_target(host, item, effect):
    """Keep the revalidated identity if earlier instructions change its characteristics."""
    from ..selection.target_query import target_identity_matches_snapshot

    ref = item.targets[0] if item.targets else None
    current = item.context.get("targets_revalidated") is True and ref is not None and (
        target_identity_matches_snapshot(host, ref, item.context.get("target_snapshots", {}).get(ref, {}))
    )
    return {**effect, "card": ref if current else None}
