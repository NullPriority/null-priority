from __future__ import annotations
from .rdup_5_common import is_closed_node_capabilities_program

"""Exact fixed single-object Connive descriptors; private stages never admit."""

from ..connive import CONNIVE_CAPABILITY, CONNIVE_MECHANIC, CONNIVE_OPERATION, FixedConniveSpec


def fixed_connive_node_capabilities(*, effects, target_schema, mechanic_ids, **kwargs):
    del kwargs
    if len(effects) == 2 and effects[1].get("op") == CONNIVE_OPERATION:
        return combat_connive_dependencies(effects, target_schema, mechanic_ids)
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
    from ..replacement.immutable import thaw_value

    schema = thaw_value(target_schema) if target_schema is not None else None
    base = {'zones': ['battlefield'], 'categories': ['permanent'], 'types_any': ['creature'], 'count': 1}
    if schema in (base, {**base, 'controller_relation': 'you'}):
        return (CONNIVE_CAPABILITY, 'target.revalidate_resolution')
    from ..creature_subtypes import canonical_creature_subtype
    from .permanent_predicate_capability_shapes import (
        direct_permanent_target_schema_is_closed,
        direct_target_predicate_capabilities,
    )

    subtype_keys = {'zones', 'categories', 'count', 'subtypes_any'}
    if (
        isinstance(schema, dict)
        and set(schema) in (subtype_keys, subtype_keys | {'controller_relation'})
        and schema.get('zones') == ['battlefield']
        and schema.get('categories') == ['permanent']
        and type(schema.get('count')) is int and schema.get('count') == 1
        and schema.get('controller_relation', 'you') in {'any', 'you'}
        and isinstance(schema.get('subtypes_any'), (list, tuple))
        and len(schema['subtypes_any']) == 1
        and canonical_creature_subtype(schema['subtypes_any'][0]) is not None
        and direct_permanent_target_schema_is_closed(schema)
    ):
        return (CONNIVE_CAPABILITY, 'target.revalidate_resolution', *direct_target_predicate_capabilities(schema))
    return ()


def is_closed_fixed_connive_program(program):
    if len(program.effects) == 2 and program.effects[1].get("op") == CONNIVE_OPERATION:
        try:
            required = combat_connive_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    return is_closed_node_capabilities_program(fixed_connive_node_capabilities, program)


COMBAT_CONNIVE_TEMPLATE = "controller-combat-grant-menace-then-connive-v1"
COMBAT_CONNIVE_CAPABILITY = "trigger.discard_land.opponent_life_loss_and_begin_combat_villain_menace_connive"


def combat_connive_dependencies(effects, schema, mechanics):
    from ..connive import connive_effect
    from ..replacement.immutable import thaw_value

    target = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
              "subtypes_any": ["villain"], "controller_relation": "you"}
    grant = {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Menace"}
    action = connive_effect(FixedConniveSpec(), card="$target.0", player="$target.current_controller.0")
    if (len(effects) != 2 or thaw_value(schema) != target or type(schema["count"]) is not int
            or thaw_value(effects[0]) != grant or thaw_value(effects[1]) != action
            or not {CONNIVE_MECHANIC, "cr-611-continuous-effects", "cr-115-targets", "menace"} <= set(mechanics)):
        return ()
    required = fixed_connive_node_capabilities(effects=effects[1:], target_schema=schema, mechanic_ids=mechanics)
    if not required:
        return ()
    return (COMBAT_CONNIVE_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "combat.block.menace",
            "resolution.effect_sequence.fixed_clauses", *required)


def combat_connive_runtime_dependencies(program):
    template = (getattr(program, "provenance", None) or {}).get("template_id")
    if (template != COMBAT_CONNIVE_TEMPLATE and COMBAT_CONNIVE_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not (len(program.effects) == 2 and program.effects[0].get("op") == "grant_keyword_until_end_of_turn"
                     and program.effects[1].get("op") == CONNIVE_OPERATION)):
        return ()
    from .condition_schema_common import controller_step_condition
    from .dependency_validators import require_exact_trigger_effects

    required = combat_connive_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or template != COMBAT_CONNIVE_TEMPLATE
            or {"one_or_more_event_batch", "intervening_condition"}.intersection(program.coverage)):
        raise ValueError("The combat keyword and connive require the original ordered instructions")
    require_exact_trigger_effects(
        program, "step.begin", controller_step_condition("beginning_combat"), program.effects,
        "The controlled Villain must be chosen at each beginning of combat on the controller's turn",
        target_schema=program.target_schema,
    )
    return required
