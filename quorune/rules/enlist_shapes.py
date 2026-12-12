from __future__ import annotations

from ..enlist_model import ENLIST_CAPABILITY
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarEffectAmountSpec, ScalarAmountOrigin


ENLIST_REFLEXIVE_CAPABILITIES = (ENLIST_CAPABILITY, SCALAR_AMOUNT_CAPABILITY)


def enlist_reflexive_capabilities(*,effects,target_schema,mechanic_ids):
    expected={'op':'modify_stats_until_end_of_turn','card':'$source.zone_object','power':ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_OBJECT,characteristic='power').to_dict(),'toughness':0}
    return ENLIST_REFLEXIVE_CAPABILITIES if 'enlist' in mechanic_ids and target_schema is None and len(effects)==1 and dict(effects[0])==expected else ()


def is_closed_enlist_reflexive_program(program):
    required=enlist_reflexive_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    return bool(required) and set(required)<=set(program.capability_dependencies)


ENLIST_OBSERVER_EVENT = "combat.enlist"
ENLIST_SCRY_TEMPLATE = "enlist-source-scry-v1"
ENLIST_SCRY_DEPENDENCIES = (
    ENLIST_CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "library.scry.fixed_controller",
)


def enlist_source_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def enlist_scry_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native

    if (program.event != ENLIST_OBSERVER_EVENT
            and getattr(program, "provenance", {}).get("template_id") != ENLIST_SCRY_TEMPLATE):
        return ()
    count = program.effects[0].get("count") if len(program.effects) == 1 else None
    if type(count) is not int or count not in (1, 2, 3) or not native.native_closed_turn_result(
        program, ("trigger:", ENLIST_OBSERVER_EVENT, "battlefield"),
        (({"op": "scry", "player": "$controller", "count": count},), None, enlist_source_condition()),
        (CURRENT_ABILITY_FRAGMENT_COVERAGE,), ENLIST_SCRY_TEMPLATE,
    ):
        raise ValueError("Enlist scry requires the original enlisting source and a fixed controller scry")
    return ENLIST_SCRY_DEPENDENCIES
