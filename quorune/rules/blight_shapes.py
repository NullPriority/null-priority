from __future__ import annotations

from .blight_model import BLIGHT_CAPABILITY, BLIGHT_MECHANIC, fixed_blight_amount
from .rdup_5_common import single_effect_node_capabilities, is_closed_node_capabilities_program


def fixed_blight_node_capabilities(*, effects, target_schema, mechanic_ids):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=BLIGHT_MECHANIC, payload_dependencies_fn=fixed_blight_amount,
        capabilities=(BLIGHT_CAPABILITY,), exceptions=(ValueError,),
    )


def is_closed_fixed_blight_program(program):
    return is_closed_node_capabilities_program(fixed_blight_node_capabilities, program)
