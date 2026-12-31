"""Keep both branches of a linked declaration independently capability-bound."""
from ..declared_cast_cost_model import DECLARED_CAST_COST_CAPABILITY, DECLARED_CAST_COST_MECHANIC
from ..declared_cost_conditions import bargain_announced_damage, validate_declared_cost_instruction
from ..resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC


def bargain_announced_damage_runtime_dependencies(program):
    """Bind announced damage branches to the single original spell target."""
    from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY, cast_x_runtime_dependencies
    from ..replacement.immutable import thaw_value
    from ..resolution_conditions import RESOLUTION_CONDITION_OPERATION

    if not any(effect.get("op") == RESOLUTION_CONDITION_OPERATION
               and effect.get("schema_version") == 12
               and DECLARED_AMOUNT_CAPABILITY in cast_x_runtime_dependencies(effect)
               for effect in program.effects):
        return ()
    effects = thaw_value(tuple(program.effects))
    if ((program.event, program.active_zone) != ("resolve", "stack") or program.event_condition is not None
            or len(effects) != 1):
        raise ValueError("Announced Bargain damage requires the complete resolving spell")
    required = declared_cost_condition_capabilities(
        effects=effects, target_schema=thaw_value(program.target_schema),
        mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if DECLARED_AMOUNT_CAPABILITY not in required or not bargain_announced_damage(effects[0]):
        raise ValueError("Announced Bargain damage requires one creature or planeswalker and both X branches")
    return required


def declared_cost_condition_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    from .capabilities import capability_dependencies_for_node
    if effects and 'target_binding' in effects[-1]:
        try:
            return _bargain_target_capabilities(effects, target_schema, mechanic_ids, cost_schema)
        except (KeyError, TypeError, ValueError):
            return ()
    if len(effects) != 1 or not {DECLARED_CAST_COST_MECHANIC, RESOLUTION_CONDITION_MECHANIC} <= set(mechanic_ids):return ()
    wrapper = effects[0]
    try:validate_declared_cost_instruction(wrapper)
    except (ValueError, TypeError):return ()
    if wrapper['player'] != '$controller' or wrapper['cast_fact'] != '$context.declared_cast_costs':return ()
    if bargain_announced_damage(wrapper):
        if (target_schema != {"zones": ["battlefield"], "categories": ["permanent"],
                              "types_any": ["creature", "planeswalker"], "count": 1}
                or type(target_schema["count"]) is not int):
            return ()
    elif target_schema is not None and (target_schema.get('types_any') != ['creature'] or target_schema.get('count') != 1):return ()
    required = {DECLARED_CAST_COST_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY}
    for branch, ids in ((wrapper['effects'], wrapper['mechanic_ids']), (wrapper['otherwise_effects'], wrapper['otherwise_mechanic_ids'])):
        if not set(ids) <= set(mechanic_ids):return ()
        if target_schema is not None:
            from .resolution_condition_shapes import _same_target_result_closed
            if not _same_target_result_closed(branch):return ()
        deps = capability_dependencies_for_node(effects=branch, target_schema=target_schema, mechanic_ids=ids, cost_schema=cost_schema)
        if not deps:return ()
        required.update(deps)
    return tuple(sorted(required))


def _bargain_target_capabilities(effects, target_schema, mechanic_ids, cost_schema):
    from ..bargain_model import BARGAIN_CAPABILITY
    from ..conditional_target_preparation import preparation_branch_capabilities
    from ..declared_cost_conditions import BARGAIN_TARGET_CAPABILITY, bargain_target_schema
    from ..replacement.immutable import thaw_value
    from .capabilities import capability_dependencies_for_node

    wrapper = effects[-1]
    _, children = validate_declared_cost_instruction(wrapper)
    binding = thaw_value(wrapper['target_binding'])
    groups = binding['groups']
    prefix = effects[:-1]
    prefix_ids = wrapper['prefix_mechanic_ids']
    required_mechanics = {RESOLUTION_CONDITION_MECHANIC, DECLARED_CAST_COST_MECHANIC,
                          *wrapper['mechanic_ids'], *prefix_ids}
    if (wrapper['cast_fact'] != '$context.declared_cast_costs'
            or not required_mechanics.issubset(mechanic_ids)
            or thaw_value(target_schema) != bargain_target_schema(binding, False)
            or len(prefix) > 1 or bool(prefix) != bool(prefix_ids)):
        return ()
    target = preparation_branch_capabilities(
        children, wrapper['mechanic_ids'], groups[-1]['schema'], subject=f'$target.{len(groups) - 1}')
    if not target:
        return ()
    other = ()
    if len(groups) == 2:
        if not prefix or prefix[0].get('op') != 'modify_stats_until_end_of_turn':
            return ()
        other = preparation_branch_capabilities(prefix, prefix_ids, groups[0]['schema'])
    elif prefix:
        if (prefix[0].get('op') != 'draw' or prefix[0].get('player') != '$controller'
                or type(prefix[0].get('count')) is not int or prefix[0]['count'] != 1):
            return ()
        other = capability_dependencies_for_node(effects=prefix, target_schema=None,
                                                 mechanic_ids=prefix_ids, cost_schema=cost_schema)
    if prefix and not other:
        return ()
    return tuple(sorted({BARGAIN_TARGET_CAPABILITY, BARGAIN_CAPABILITY, DECLARED_CAST_COST_CAPABILITY,
                         RESOLUTION_CONDITION_CAPABILITY, *target, *other}))
