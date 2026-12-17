"""Bind a retaining form to one source-only activated or static program."""

from ..ability_fragments import GrantedActivatedAbilitySpec, ability_fragment_to_dict
from ..rules.temporary_land_forms import COUNT, COUNT_TEMPLATE, PUMP, STRIKE, grave_dependencies, grave_descriptor
from .attached_granted_ability_nodes import (
    AttachedGrantedAbilityPlan, GRANTED_ACTIVATED_ABILITY_KIND, attached_granted_program_ability_id,
)
from .granted_characteristic_nodes import compile_granted_characteristic_inner
from .static_runtime_nodes import runtime_handler_node


def inner_node(ordinary, **values):
    text = values["line"].replace("’", "'")
    if text == STRIKE:
        return compile_granted_characteristic_inner(**values)
    if text != COUNT:
        return ordinary(**values)
    return runtime_handler_node(
        node_id=values["node_id"], line=values["line"], span=values["span"],
        compiled=(COUNT_TEMPLATE, grave_descriptor(), grave_dependencies()),
        kind="static_ability", event="characteristics.evaluate", active_zone="battlefield",
        runtime_coverage=(), dependency_reason="The recipient needs a live controller graveyard count",
        capability_registry=values["capability_registry"], capability_profile=values["capability_profile"],
        residuals=values["residuals"],
    )


def pump_plan(inner, oracle_id, face_id, line):
    from ..activation_x import exact_mana_only_x_activation_cost
    if (inner.kind != "activated_ability" or not exact_mana_only_x_activation_cost(inner.cost)
            or inner.target_schema is not None or len(inner.effects) != 1):
        return None
    ability_id = attached_granted_program_ability_id(kind=GRANTED_ACTIVATED_ABILITY_KIND,
                                                    face_id=face_id, line=line)
    key = f"{oracle_id}:{ability_id}"
    spec = GrantedActivatedAbilitySpec(
        ability_id=ability_id, semantic_key=key, cost_text="{X}", effect_text=PUMP.partition(": ")[2],
        announced_x_symbols=1, schema_version=7,
    )
    return AttachedGrantedAbilityPlan(GRANTED_ACTIVATED_ABILITY_KIND, ability_id, key,
                                      ability_fragment_to_dict(spec), (spec.capability_id,))
