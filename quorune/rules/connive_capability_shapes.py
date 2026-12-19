from __future__ import annotations

"""Exact fixed single-object Connive descriptors; private stages never admit."""

from ..connive import CONNIVE_CAPABILITY, CONNIVE_MECHANIC, CONNIVE_OPERATION, FixedConniveSpec


def fixed_connive_node_capabilities(*, effects, target_schema, mechanic_ids, **kwargs):
    del kwargs
    if CONNIVE_MECHANIC not in mechanic_ids or len(effects) != 1:
        return ()
    effect = effects[0]
    if set(effect) != {'op', 'card', 'player', 'spec'} or effect['op'] != CONNIVE_OPERATION:
        return ()
    try:
        FixedConniveSpec.from_dict(effect['spec'])
    except (ValueError, TypeError):
        return ()
    if effect['card'] == '$source' and effect['player'] == '$source.connive_controller' and target_schema is None:
        return (CONNIVE_CAPABILITY,)
    if effect['card'] != '$target.0' or effect['player'] != '$target.current_controller.0':
        return ()
    base = {'zones': ['battlefield'], 'categories': ['permanent'], 'types_any': ['creature'], 'count': 1}
    if target_schema in (base, {**base, 'controller_relation': 'you'}):
        return (CONNIVE_CAPABILITY, 'target.revalidate_resolution')
    from ..creature_subtypes import canonical_creature_subtype
    from .permanent_predicate_capability_shapes import (
        direct_permanent_target_schema_is_closed,
        direct_target_predicate_capabilities,
    )

    subtype_keys = {'zones', 'categories', 'count', 'subtypes_any'}
    if (
        isinstance(target_schema, dict)
        and set(target_schema) in (subtype_keys, subtype_keys | {'controller_relation'})
        and target_schema.get('zones') == ['battlefield']
        and target_schema.get('categories') == ['permanent']
        and type(target_schema.get('count')) is int and target_schema.get('count') == 1
        and target_schema.get('controller_relation', 'you') in {'any', 'you'}
        and isinstance(target_schema.get('subtypes_any'), (list, tuple))
        and len(target_schema['subtypes_any']) == 1
        and canonical_creature_subtype(target_schema['subtypes_any'][0]) is not None
        and direct_permanent_target_schema_is_closed(target_schema)
    ):
        return (CONNIVE_CAPABILITY, 'target.revalidate_resolution', *direct_target_predicate_capabilities(target_schema))
    return ()


def is_closed_fixed_connive_program(program):
    required = fixed_connive_node_capabilities(effects=program.effects, target_schema=program.target_schema,
                                               mechanic_ids=program.coverage)
    return bool(required) and set(required) <= set(program.capability_dependencies)
