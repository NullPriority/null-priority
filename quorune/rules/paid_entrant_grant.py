"""An optional discard for three ordered changes to the entering object."""

from ..event_counter_reference import EVENT_ENTRY_OBJECT
from ..replacement.immutable import thaw_value
from ..zone_object_subtype_grants import LOCKED_CREATURE_SUBTYPE_CAPABILITY, targeted_creature_subtype_effect
from .qualified_entry_effects import entry_counter_haste_effects

MECHANIC = "fixed-entry-event-object-counter"
MECHANICS = (MECHANIC, "cr-122-counters",
             "cr-611-continuous-effects", "haste")


def rewards(subtype):
    counter, haste = entry_counter_haste_effects()
    return (counter, haste, {**targeted_creature_subtype_effect(subtype), "card": EVENT_ENTRY_OBJECT})


def reward_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 3:
        return ()
    subtype = effects[-1].get("subtype")
    if type(subtype) is not str or type(effects[0].get("amount")) is not int:
        return ()
    try:
        expected = rewards(subtype)
    except ValueError:
        return ()
    if tuple(thaw_value(effects)) != expected:
        return ()
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities
    counter = fixed_counter_placement_node_capabilities(
        effects=effects[:1], target_schema=None, mechanic_ids=("cr-122-counters", "fixed-entry-event-object-counter"),
    )
    if not counter:
        return ()
    return (*counter, "counter.producer.fixed_event_trigger", LOCKED_CREATURE_SUBTYPE_CAPABILITY,
            "resolution.event_object.fixed_result", "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "combat.attack.haste", "activation.tap_untap_cost.haste")


def compile_reward(binding, body):
    if (binding.variant != "creature:source_controller:other:any_object" or body != binding.body
            or not body.casefold().startswith("you may discard a card. if you do, put a +1/+1 counter")):
        return None
    from ..compiler import regex_working_set as re
    from ..compiler.fixed_effect_payment_templates import fixed_effect_payment_template
    from ..creature_subtypes import canonical_creature_subtype
    match = re.fullmatch(
        r"You may discard a card\. If you do, put a \+1/\+1 counter on that creature, "
        r"it gains haste until end of turn, and it becomes an? (?P<type>[a-z -]+) in addition to its other types\.",
        body, re.IGNORECASE,
    )
    if not match or not (subtype := canonical_creature_subtype(match["type"])):
        return None
    result = ("paid-entrant-counter-haste-subtype-v1", rewards(subtype), None, MECHANICS)
    return fixed_effect_payment_template(body, compile_effect=lambda _: result, source_is_permanent=True)


def runtime_dependencies(program):
    if len(program.effects) != 1:
        return ()
    wrapper = program.effects[0]
    children = wrapper.get("effects", ())
    if not isinstance(children, (list, tuple)) or len(children) != 3:
        return ()
    if not all(hasattr(effect, "get") for effect in children):
        return ()
    if not (children[0].get("card") == EVENT_ENTRY_OBJECT and children[2].get("op") == "add_subtype"):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
    from ..compiler.optional_payment_templates import OPTIONAL_MANA_PAYMENT_OPERATION

    caps = reward_capabilities(children, program.target_schema)
    price = fixed_effect_payment_spec("discard a card")
    expected = {"op": OPTIONAL_MANA_PAYMENT_OPERATION, "schema_version": 2, "player": "$controller",
                "payment": price.to_dict(), "effects": list(thaw_value(children))}
    event = {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                     {"field": "card", "op": "ne", "value": "$source.ref"}]}
    if (not caps or thaw_value(wrapper) != expected or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or (program.event, program.active_zone) != ("creature.enter", "battlefield")
            or thaw_value(program.event_condition) != event):
        raise ValueError("Paid entry changes require the original other controlled creature and a single discard")
    return (*caps, *price.capabilities, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
            "effect.choice.optional_fixed_mana_payment")
