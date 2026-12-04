"""Closed same-face entry and loyalty effects for enduring linked emblem play."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "zone.exile.linked_loyalty_emblem"
ENTRY_HANDLER = "replacement.zone.entry.linked-loyalty-emblem.v1"
ENTRY_TEMPLATE = "linked-loyalty-emblem-entry-v1"
ENTRY_FIELD = "entry_linked_loyalty_emblem"
OPERATION = "exile_for_linked_loyalty_emblem"
ROLE_DELTAS = {"library_tops": 2, "target": -3, "graveyards": -8}
TARGET = FrozenMap({
    "zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["artifact", "creature"],
})
_MANA = FrozenMap({"op": "mana", "player": "$controller", "color": "R", "amount": 3, "source": "$source"})
ENTRY_DEPENDENCIES = (CAPABILITY, "object.emblem.creation", "zone.change.destination_replacement")


def entry_descriptor():
    return {"handler_id": ENTRY_HANDLER, "schema_version": 1, "event": "zone.change"}


def activation_template(role):
    return f"linked-loyalty-emblem-{role.replace('_', '-')}-v1"


def loyalty_exile_instructions(role):
    if role not in ROLE_DELTAS:
        raise ValueError("Unsupported linked loyalty exile role")
    effect = {"op": OPERATION, "schema_version": 1, "role": role}
    if role == "target":
        effect["card"] = "$target.0"
    return (effect, thaw_value(_MANA)) if role == "graveyards" else (effect,)


def loyalty_exile_dependencies(role):
    shared = (CAPABILITY, "zone.change.destination_replacement")
    if role == "library_tops":
        return (*shared, "activation.loyalty.positive_counter_cost")
    if role == "target":
        return (*shared, "permanent.exile.effect", "target.permanent.characteristic_predicate", "target.revalidate_resolution")
    return (*shared, "zone.move.fixed_public_set", "mana.production.fixed_resolution")


def loyalty_exile_price_is_closed(price, role):
    value = thaw_value(price)
    delta = ROLE_DELTAS[role]
    if not isinstance(value, dict) or type(value.get("text")) is not str or value["text"].replace("−", "-") != f"{delta:+d}":
        return False
    expected = {
        "text": value["text"], "loyalty_delta": delta, "mana": dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "source_counter_removal_cost": None,
        "choices": [], "uncompiled_costs": [],
    }
    return (value == expected and all(type(value[key]) is type(part) for key, part in expected.items())
            and all(type(amount) is int for amount in value["mana"].values()))


def _matches_loyalty_catalog_slot(program, ability):
    slot = f"ability:{ability.ability_id}"
    if program.ability_id == slot:
        return True
    face = program.provenance.get("face_id")
    span = program.provenance.get("source_span")
    scoped_slot = f"{slot}:face:{face}"
    return (
        type(face) is str and bool(face) and isinstance(span, Mapping)
        and type(span.get("line")) is int and span["line"] == ability.line_index + 1
        and ability.ability_id == f"ab{span['line']}"
        and program.ability_id == scoped_slot
        and program.key == f"{program.oracle_id}:{scoped_slot}"
    )


def linked_loyalty_emblem_program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if any(handler.get("handler_id") == ENTRY_HANDLER for handler in program.handlers):
        if (program.provenance.get("template_id") != ENTRY_TEMPLATE
                or (program.event, program.active_zone) != ("zone.change", "all")
                or len(program.handlers) != 1 or FrozenMap(program.handlers[0]) != FrozenMap(entry_descriptor())
                or type(program.handlers[0]["schema_version"]) is not int
                or program.target_schema is not None or program.cost_schema is not None
                or program.event_condition is not None or program.effects):
            raise ValueError("Linked loyalty emblem requires its exact intrinsic entry ability")
        return ENTRY_DEPENDENCIES
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers)) if effect.get("op") == OPERATION)
    if not marked:
        return ()
    instruction, = marked
    role = instruction.get("role")
    if type(role) is not str or role not in ROLE_DELTAS:
        raise ValueError("Linked loyalty exile lost its original role")
    expected_target = TARGET if role == "target" else None
    schema = FrozenMap(program.target_schema) if isinstance(program.target_schema, Mapping) else program.target_schema
    if (program.provenance.get("template_id") != activation_template(role)
            or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or program.destination is not None
            or len(program.handlers) != 1 or not loyalty_exile_price_is_closed(program.cost_schema, role)
            or type(instruction.get("schema_version")) is not int or schema != expected_target
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, loyalty_exile_instructions(role)))
            or role == "graveyards" and type(program.effects[-1].get("amount")) is not int):
        raise ValueError("Linked loyalty exile requires its complete source, payment and result sequence")
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    ability, = activated_abilities_from_descriptors(program.handlers)
    target = FrozenMap(ability.target_schema) if isinstance(ability.target_schema, Mapping) else ability.target_schema
    if (ability.builtin_semantic_key != program.key or not _matches_loyalty_catalog_slot(program, ability)
            or ability.mana_ability or ability.activation_conditions or ability.zones != ("battlefield",)
            or target != expected_target or not loyalty_exile_price_is_closed(activated_ability_cost(ability), role)):
        raise ValueError("Linked loyalty exile requires its original activated catalog")
    return loyalty_exile_dependencies(role)


def is_closed_linked_loyalty_emblem_program(program):
    try:
        required = linked_loyalty_emblem_program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
