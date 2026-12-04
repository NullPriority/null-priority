"""Compare current controlled subtype presence against one sealed upkeep source."""

from collections.abc import Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..object_query import ObjectQuerySpec, query_objects
from ..replacement.immutable import FrozenMap, thaw_value
from ..self_zone_move_followups import FIXED_SELF_RETURN_MECHANIC
from .cumulative_object_upkeep import CONTROLLER_UPKEEP
from .attack_token_count_damage import token_component_capabilities, token_subtype


CAPABILITY = "trigger.condition.upkeep_source_other_subtype_absence"
COVERAGE = "upkeep-source-other-subtype-absence"
FIELD = "upkeep_source_other_subtype_absence_v1"
TEMPLATE = "upkeep-other-subtype-absence-return-and-create-v1"
RETURN_EFFECT = {"op": "bounce", "card": "$source.zone_object"}
DEPENDENCIES = (
    CAPABILITY, "trigger.condition.fixed_public_state", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "permanent.return.owner_hand", "token.creation.fixed_definition",
)


def condition(subtype):
    if type(subtype) is not str or canonical_creature_subtype(subtype) != subtype:
        raise ValueError("An upkeep absence condition needs an exact creature subtype")
    return {"all": [*CONTROLLER_UPKEEP["all"], {"field": FIELD, "op": "eq", "value": subtype}]}


def condition_coverage(event_condition):
    if isinstance(event_condition, Mapping) and FIELD == event_condition.get("field"):
        return COVERAGE
    if isinstance(event_condition, Mapping):
        return next(filter(None, map(condition_coverage, event_condition.values())), None)
    if isinstance(event_condition, (list, tuple)):
        return next(filter(None, map(condition_coverage, event_condition)), None)
    return None


def condition_value(host, leaf, controller, source_incarnation):
    subtype = leaf.get("value")
    if FrozenMap(leaf) != FrozenMap(condition(subtype)["all"][-1]) or type(source_incarnation) is not str:
        raise ValueError("Subtype absence requires its original exact source and query")
    if controller not in host.active_seats:
        return None
    query = ObjectQuerySpec(zones=("battlefield",), controller=controller, subtypes_all=(subtype,))
    matches = query_objects(host.affected_permanent_object_rows(controller), query)
    return subtype if all(row.logical_object_id == source_incarnation for row in matches) else None


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (COVERAGE not in mechanic_ids or FIXED_SELF_RETURN_MECHANIC not in mechanic_ids
            or target_schema is not None or len(effects) != 2 or thaw_value(effects[0]) != RETURN_EFFECT):
        return ()
    token = token_component_capabilities(effects[1], mechanic_ids)
    return (*DEPENDENCIES, *token) if token else ()


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not condition_coverage(program.event_condition)):
        return ()
    required = node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    condition_block = thaw_value(program.event_condition)
    leaves = condition_block.get("all", ()) if isinstance(condition_block, Mapping) else ()
    if (not required or len(leaves) != 3 or not isinstance(leaves[-1], Mapping)
            or condition_block != condition(leaves[-1].get("value"))
            or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or "intervening_condition" not in program.coverage or program.handlers):
        raise ValueError("Subtype absence requires its original upkeep and independent token result")
    if token_subtype(program.effects[1]) != leaves[-1]["value"]:
        raise ValueError("The token subtype must be the same one checked at upkeep")
    return required


def recheck(host, program, context, controller):
    if (not program_dependencies(program) or context.get("event") != "step.begin"
            or context.get("step") != "upkeep" or context.get("intervening_condition_controller") != controller
            or context.get("player") != controller):
        raise ValueError("Subtype absence lost its original controller upkeep")
    leaf = program.event_condition["all"][-1]
    return condition_value(host, leaf, controller, context.get("source_logical_object_id")) == leaf["value"]
