"""Capability closure for fixed atomic instructions sharing one player target."""
from ..compiler.target_player_sequences import TARGET_PLAYER_SEQUENCE_CAPABILITY,TARGET_PLAYER_SEQUENCE_MECHANIC
from collections.abc import Mapping
from ..replacement.immutable import FrozenMap
from .hand_inspection import FIXED_HAND_INSPECTION_OPERATION, HandInspectionAction, HandInspectionMode
from .effect_shape_walkers import nested_effects


OPPONENT_SACRIFICE_DISCARD_CAPABILITY = "resolution.effect.opponent_sacrifice_discard_life_draw_gain"
OPPONENT_SACRIFICE_DISCARD_TEMPLATE = "opponent-sacrifice-discard-life-draw-gain-v1"


def opponent_sacrifice_discard_sequence():
    from ..compiler.affected_player_discard_templates import AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate
    from ..compiler.affected_player_sacrifice_templates import (
        AffectedPlayerSacrificeSubject, FixedAffectedPlayerSacrificeTemplate,
    )
    from ..object_predicate import ObjectQuerySpec

    sacrifice = FixedAffectedPlayerSacrificeTemplate(
        AffectedPlayerSacrificeSubject.TARGET_OPPONENT, 1,
        ObjectQuerySpec(zones=("battlefield",), types_any=("creature", "planeswalker")),
    )
    discard = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.TARGET_OPPONENT, 1)
    return (
        (*sacrifice.effects, *discard.effects,
         {"op": "lose_life", "player": "$target.0", "amount": 3},
         {"op": "draw", "player": "$controller", "count": 1, "private": True},
         {"op": "life", "player": "$controller", "delta": 3}),
        sacrifice.target_schema,
        tuple(dict.fromkeys((TARGET_PLAYER_SEQUENCE_MECHANIC, *sacrifice.mechanics, *discard.mechanics,
                             "cr-119-life", "cr-121-drawing-a-card"))),
    )


def _opponent_sacrifice_discard_effects_are_closed(effects, target_schema):
    if len(effects) != 5 or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int:
        return False
    expected, schema, _ = opponent_sacrifice_discard_sequence()
    return (FrozenMap(target_schema) == FrozenMap(schema)
            and tuple(FrozenMap(effect) for effect in effects) == tuple(FrozenMap(effect) for effect in expected)
            and effects[3].get("private") is True)


def _opponent_sacrifice_discard_node_capabilities(effects, target_schema, mechanics):
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities

    if not _opponent_sacrifice_discard_effects_are_closed(effects, target_schema):
        return ()
    components = tuple(closed_effect_component_capabilities(
        (effect,), target_schema=target_schema if index < 3 else None,
        mechanics=mechanics - {TARGET_PLAYER_SEQUENCE_MECHANIC},
    ) for index, effect in enumerate(effects))
    if not all(components):
        return ()
    return (OPPONENT_SACRIFICE_DISCARD_CAPABILITY, TARGET_PLAYER_SEQUENCE_CAPABILITY,
            "target.revalidate_resolution", *(capability for group in components for capability in group))


def _opponent_sacrifice_discard_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    if (OPPONENT_SACRIFICE_DISCARD_CAPABILITY not in program.capability_dependencies
            and not _opponent_sacrifice_discard_effects_are_closed(program.effects, program.target_schema)):
        return ()
    source = {"field": "card", "op": "eq", "value": "$source.ref"}
    expected_condition = fixed_event_subscription_condition((
        FixedEventSubscription("permanent.enter", source),
        FixedEventSubscription("creature.attacks", source),
    ))
    coverage = set(program.coverage)
    required = _opponent_sacrifice_discard_node_capabilities(program.effects, program.target_schema, coverage)
    if (not required or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(expected_condition)
            or not {TARGET_PLAYER_SEQUENCE_MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    "fixed_multi_event_subscription"} <= coverage):
        raise ValueError("The ordered opponent result needs the complete sequence and original entry-or-attack trigger")
    return (*required, "trigger.subscription.fixed_multi_event", "trigger.event.normalized_zone_change",
            "trigger.event.normalized_public_action", "trigger.placement.apnap")


def _target_references(value):
    if isinstance(value,str):return {value} if value.startswith('$target.') else set()
    if isinstance(value,Mapping):return set().union(*(_target_references(child) for child in value.values()))
    if isinstance(value,(list,tuple)):return set().union(*(_target_references(child) for child in value))
    return set()


def target_player_sequence_node_capabilities(*,effects,target_schema,mechanic_ids):
    mechanics=set(mechanic_ids)
    if TARGET_PLAYER_SEQUENCE_MECHANIC not in mechanics:return ()
    if len(effects) == 5:
        return _opponent_sacrifice_discard_node_capabilities(effects, target_schema, mechanics)
    if not 2<=len(effects)<=4:return ()
    if target_schema not in ({'zones':['player'],'categories':['player'],'count':1,'player_relation':'any'},
            {'zones':['player'],'categories':['player'],'count':1,'player_relation':'opponent'}):return ()
    if any(effect.get("op") == FIXED_HAND_INSPECTION_OPERATION for effect in effects):
        if (
            len(effects) != 2 or target_schema["player_relation"] != "any"
            or effects[0] != {"op": "lose_life", "player": "$target.0", "amount": 1}
            or type(effects[0].get("amount")) is not int
            or effects[1].get("op") != FIXED_HAND_INSPECTION_OPERATION
            or effects[1].get("inspection") != HandInspectionMode.REVEAL.value
            or effects[1].get("action") != HandInspectionAction.OBSERVE.value
        ):
            return ()
    if any(effect.get('op') not in {'draw','mill','life','lose_life','choose_cards_apnap','place_player_counters',
                                    FIXED_HAND_INSPECTION_OPERATION} for effect in effects):return ()
    from .fixed_effect_clause_shapes import closed_effect_component_capabilities
    dependencies={TARGET_PLAYER_SEQUENCE_CAPABILITY,'target.revalidate_resolution'}
    targeted=False
    for effect in effects:
        targets=_target_references(effect)
        if targets-{'$target.0'}:return ()
        controller=effect.get('op')=='life' and effect.get('player')=='$controller'
        if not controller and targets!={'$target.0'}:return ()
        targeted|=not controller
        child_schema=None if controller else target_schema
        if effect.get('op')=='place_player_counters' and target_schema['player_relation']=='any':child_schema={k:v for k,v in target_schema.items() if k!='player_relation'}
        caps=closed_effect_component_capabilities((effect,),target_schema=child_schema,
            mechanics=mechanics-{TARGET_PLAYER_SEQUENCE_MECHANIC})
        if not caps:return ()
        dependencies.update(caps)
    return tuple(sorted(dependencies)) if targeted else ()


def target_player_sequence_runtime_dependencies(program):
    from .fractional_player_result_shapes import validate_half_library_draw_program_scope

    if required := _opponent_sacrifice_discard_runtime_dependencies(program):
        return required
    nested = tuple(nested_effects((program.effects, getattr(program, "handlers", ()))))
    validate_half_library_draw_program_scope(program, nested)
    hand_inspections = tuple(effect for effect in nested if effect.get("op") == FIXED_HAND_INSPECTION_OPERATION)
    if TARGET_PLAYER_SEQUENCE_MECHANIC not in program.coverage:
        if any(effect.get("inspection") == HandInspectionMode.REVEAL.value
               and effect.get("action") == HandInspectionAction.OBSERVE.value for effect in hand_inspections):
            raise ValueError("Public whole-hand observation requires its closed target player sequence")
        return ()
    from ..compiler.program_composition import composed_spell_family_runtime_dependencies
    scoped=composed_spell_family_runtime_dependencies(program,capability=TARGET_PLAYER_SEQUENCE_CAPABILITY,
        mechanic=TARGET_PLAYER_SEQUENCE_MECHANIC)
    if scoped is not None:return scoped
    from .capabilities import capability_dependencies_for_node
    # Runtime annotations are not printed mechanic inputs. The canonical owner
    # projects amounts and decodes modal/conditional children in their own scope.
    mechanics=set(program.coverage)-{'generated_oracle_ir','spell_resolution'}
    if hand_inspections:
        required = target_player_sequence_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=mechanics,
        )
    else:
        required=capability_dependencies_for_node(effects=program.effects,target_schema=program.target_schema,
            mechanic_ids=mechanics,cost_schema=getattr(program,'cost_schema',None))
    if TARGET_PLAYER_SEQUENCE_CAPABILITY not in required:
        raise ValueError('Shared player sequence lacks its closed child shapes and one target schema')
    return required


def is_closed_target_player_sequence_program(program):
    try:required=target_player_sequence_runtime_dependencies(program)
    except (ValueError,TypeError):return False
    return bool(required) and set(required)<=set(program.capability_dependencies)
