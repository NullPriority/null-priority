"""Apply a dying source's power to controlled creatures with a fixed printed name."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_placement_sets import controlled_counter_subjects
from ..replacement.immutable import immutable_fingerprint
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY, SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin, ScalarEffectAmountSpec,
)
from .effect_shape_walkers import contains_nested_key


CAPABILITY = "counter.producer.source_death_named_counters"
MECHANIC = "source-death-named-counters"
TEMPLATE = "source-death-named-counters-v1"
FIELD = "source_death_named_counters"
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "counter.producer.fixed_permanent_set_effect",
    "counter.producer.fixed_event_trigger", "counter.placement.quantity_replacement",
    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
POWER = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")


def matches_line(material, *, card_name):
    return bool(card_name and material == (
        "When this creature dies, put a number of +1/+1 counters equal to its power "
        f"on each creature you control named {card_name}."
    ))


def effect(card_name):
    if type(card_name) is not str or not card_name or card_name != card_name.strip():
        raise ValueError("A named counter cohort requires a fixed rules name")
    return {"op": "place_counters_on_set", "source": "$source", "counter": "+1/+1",
            "set": controlled_counter_subjects("creature").to_dict(), "amount": POWER.to_dict(),
            FIELD: card_name}


def node_dependencies(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or not {MECHANIC, "cr-122-counters", "cr-603-handling-triggered-abilities"}.issubset(mechanics)):
        return ()
    try:
        expected = effect(effects[0].get(FIELD))
    except ValueError:
        return ()
    return DEPENDENCIES if immutable_fingerprint(expected) == immutable_fingerprint(effects[0]) else ()


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and program.provenance.get("template_id") != TEMPLATE
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or not program.ability_id.startswith("trigger:")
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.event_condition is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not node_dependencies(program.effects, program.target_schema, program.coverage)):
        raise ValueError("Named counters require an unqualified self-death and source power")
    return DEPENDENCIES


def bind(host, item, raw_effect):
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    program = host.semantics.get(item.semantic_key)
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
            or immutable_fingerprint(program.effects[0]) != immutable_fingerprint(raw_effect)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or context.get("currently_resolving") is not True or not any(active is item for active in host.state.stack)
            or (item.kind == "triggered_ability" and item.controller != context.get("previous_controller"))):
        raise ValueError("Named counters lost the original resolving death trigger")
    references = context.get(SCALAR_REFERENCE_CONTEXT)
    dying = references.get("source") if isinstance(references, Mapping) else None
    if (context.get("event") != "creature.dies" or context.get("from") != "battlefield"
            or context.get("to") != "graveyard" or not isinstance(dying, Mapping)
            or not item.source_object_id or dying.get("object_id") != item.source_object_id
            or not context.get("card") or dying.get("ref") != context["card"]
            or not context.get("card_object_identity")
            or dying.get("logical_object_id") != context["card_object_identity"]
            or context.get("source_logical_object_id", dying["logical_object_id"]) != dying["logical_object_id"]
            or dying.get("zone") != "battlefield" or type(dying.get("power")) is not int
            or type(context.get("power")) is not int or dying["power"] != context["power"]):
        raise ValueError("Named counters require the dying incarnation's last battlefield power")
    amount = resolve_scalar_effect_amount(host, raw_effect["amount"], item)
    if amount <= 0:
        return None
    if amount != dying["power"]:
        raise ValueError("Named counters changed the original death amount")
    return {"op": "place_counters_on_set", "counter": "+1/+1", "source": dying["ref"],
            "set": controlled_counter_subjects("creature").to_dict(), "amount": amount,
            "resolved_creature_name": raw_effect[FIELD]}
