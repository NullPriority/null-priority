"""Entry targets limited by the sealed repeated cost paid for this spell."""
from ..multikicker_model import MULTIKICKER_CAPABILITY, MULTIKICKER_FIELD, validate_multikicker_fact
from ..replacement.immutable import thaw_value
from ..target_cardinality import (
    AnnouncedTargetCardinality, bind_any_number_target_schema, selected_target_count_descriptor,
)
from ..util import stable_json

TEXT = ("When this enchantment enters, return up to X target creature cards from your graveyard "
        "to the battlefield, where X is the number of times this enchantment was kicked.")
TEMPLATE = "multikicker-entry-creature-return-v1"


def result():
    from ..compiler.fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
    from ..compiler.any_number_target_sets import ANY_NUMBER_TARGET_MECHANIC

    prototype = fixed_homogeneous_target_set_effect_template(
        "Return up to two target creature cards from your graveyard to the battlefield."
    )
    _, (move,), schema, mechanics = prototype.compiled()
    schema = dict(schema)
    del schema["up_to"]
    schema["count_parameter"] = AnnouncedTargetCardinality("up_to", "any_number", 2).to_dict()
    effect = dict(move, schema_version=5, maximum_targets=selected_target_count_descriptor(), announced_target_count=True)
    return (effect,), schema, (*mechanics, ANY_NUMBER_TARGET_MECHANIC)


def dependencies(program):
    marked = (program.provenance or {}).get("template_id") == TEMPLATE
    if not marked and not any(e.get("op") == "reanimate_targets" and e.get("schema_version") == 5
                              for e in program.effects):
        return ()
    effects, schema, mechanics = result()
    if (not marked or program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or program.event_condition or program.handlers or program.cost_schema or program.trigger_limit
            or not set(mechanics).issubset(program.coverage)
            or stable_json(thaw_value(program.effects)) != stable_json(effects)
            or stable_json(thaw_value(program.target_schema)) != stable_json(schema)):
        raise ValueError("Invalid multikicker entry reanimation contract")
    return (MULTIKICKER_CAPABILITY, "zone.reanimate.fixed_target_set", "target.cardinality.any_number",
            "trigger.event.normalized_zone_change", "target.revalidate_resolution")


def bind_entry(program, context):
    if not dependencies(program):
        return {}
    paid = context.get(MULTIKICKER_FIELD)
    maximum = 0 if paid is None else validate_multikicker_fact(paid)["count"]
    return {"target_schema_override": bind_any_number_target_schema(
        thaw_value(program.target_schema), maximum,
    )}
