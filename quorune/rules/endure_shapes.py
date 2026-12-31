from __future__ import annotations

from .endure_model import ENDURE_CAPABILITY, ENDURE_MECHANIC, fixed_endure_amount
from .rdup_5_common import single_effect_node_capabilities


def fixed_endure_node_capabilities(*, effects, target_schema, mechanic_ids):
    return single_effect_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        mechanic=ENDURE_MECHANIC, payload_dependencies_fn=endure_payload_dependencies,
        exceptions=(ValueError,),
    )


def endure_payload_dependencies(effect):
    from .entrant_endure import DEPENDENCIES, uses_entrant_endure, validate_entrant_endure

    if uses_entrant_endure(effect):
        validate_entrant_endure(effect)
        return DEPENDENCIES
    fixed_endure_amount(effect)
    return (ENDURE_CAPABILITY,)


def is_closed_fixed_endure_program(program):
    from .entrant_endure import entrant_endure_program_dependencies, uses_entrant_endure

    if any(uses_entrant_endure(effect) for effect in program.effects):
        try:
            required = entrant_endure_program_dependencies(program)
        except (TypeError, ValueError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    required = fixed_endure_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return bool(required) and set(required) <= set(program.capability_dependencies)
