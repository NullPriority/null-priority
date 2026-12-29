"""Independent public quantity, life-loss relation and source-frame ownership."""
from collections.abc import Mapping
from ..characteristic_fragments import characteristic_quantity_capabilities
from ..replacement.immutable import FrozenMap
from ..per_player_query_life_model import (
    PerPlayerQueryLifeLossSpec,BoundPerPlayerLifeLoss,per_player_query_life_spec,
    PER_PLAYER_QUERY_LIFE_KIND as KIND,BOUND_PER_PLAYER_QUERY_LIFE_KIND as BOUND_KIND,
    PER_PLAYER_QUERY_LIFE_CAPABILITY as CAP,
    OPPONENT_SUBTYPE_ABSENCE_LIFE_VERSION,OPPONENT_POISON_THRESHOLD_LIFE_VERSION,
    OPPONENT_ACTUAL_TURN_LOSS_VERSION,OPPONENT_DIRECT_ATTACKER_COUNT_VERSION,
)
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY
from .rdup_5_common import is_closed_typed_program

POISON_THRESHOLD_CAPABILITY = 'life.loss.opponent_poison_counter_threshold'
OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY = 'life.loss.per_opponent_actual_turn_loss'
OPPONENT_DIRECT_ATTACKER_COUNT_CAPABILITY = 'life.loss.per_opponent_current_direct_attacker'
CONTROLLER_ATTACK_CONDITION = FrozenMap({'field': 'controller', 'op': 'eq', 'value': '$source.controller'})
_EACH_END_STEP = FrozenMap({'all': [{'field': 'step', 'op': 'eq', 'value': 'end_step'}]})


def per_player_query_life_value_dependencies(value):
    if not isinstance(value,Mapping) or value.get('kind') not in {KIND,BOUND_KIND}:return ()
    if value['kind']==BOUND_KIND:
        BoundPerPlayerLifeLoss.from_dict(value)
        return (CAP,PUBLIC_QUERY_AMOUNT_CAPABILITY,'life.change.effect')
    spec=PerPlayerQueryLifeLossSpec.from_dict(value)
    if spec.schema_version == OPPONENT_POISON_THRESHOLD_LIFE_VERSION:
        return (CAP, POISON_THRESHOLD_CAPABILITY, 'life.change.effect')
    if spec.schema_version == OPPONENT_ACTUAL_TURN_LOSS_VERSION:
        return (CAP, OPPONENT_ACTUAL_TURN_LOSS_CAPABILITY, 'life.change.effect')
    if spec.schema_version == OPPONENT_DIRECT_ATTACKER_COUNT_VERSION:
        return (CAP, OPPONENT_DIRECT_ATTACKER_COUNT_CAPABILITY, 'life.change.effect',
                *spec.amount.capability_dependencies)
    return tuple(sorted({CAP,PUBLIC_QUERY_AMOUNT_CAPABILITY,'life.change.effect',
        *characteristic_quantity_capabilities(spec.amount.quantity)}))


def per_player_query_life_node_capabilities(*,effects,target_schema,mechanic_ids=(),cost_schema=None,**kwargs):
    if len(effects)!=1 or target_schema is not None or cost_schema is not None:return ()
    try:per_player_query_life_spec(effects[0])
    except (TypeError,ValueError,KeyError):return ()
    from .fixed_controller_effect_shapes import fixed_life_node_capabilities
    base=fixed_life_node_capabilities(effects=({**effects[0],'amount':1},),target_schema=None,
        mechanic_ids=('cr-119-life','cr-101-the-magic-golden-rules'))
    if not base:return ()
    return tuple(sorted({*base,*per_player_query_life_value_dependencies(effects[0]['amount'])}))


def _contains_life_query(value):
    if isinstance(value,Mapping):
        return value.get('kind') in {KIND,BOUND_KIND} or any(_contains_life_query(v) for v in value.values())
    return isinstance(value,(list,tuple)) and any(_contains_life_query(v) for v in value)


def per_player_query_life_program_dependencies(program):
    extras=(getattr(program,'handlers',()),program.target_schema,getattr(program,'cost_schema',None))
    if _contains_life_query(extras):raise ValueError('Public per-player life quantity cannot be a price, catalog or target descriptor')
    if not _contains_life_query(program.effects):return ()
    composed_spell = (
        len(program.effects) > 1
        and program.event == 'resolve' and program.active_zone == 'stack'
        and str(program.ability_id).startswith('spell:')
        and getattr(program, 'event_condition', None) is None
        and getattr(program, 'cost_schema', None) is None
        and getattr(program, 'target_schema', None) is None
    )
    # A nested quantity belongs to the paid-color branch. Validate all its
    # siblings before considering unwrapped poison-threshold spell clauses.
    if composed_spell and all(row.get("op") == "apply_if_public_condition" and row.get("schema_version") == 6
                              for row in program.effects):
        from .paid_mana_resolution import paid_mana_resolution_dependencies

        if getattr(program, "handlers", ()) or getattr(program, "trigger_limit", None) is not None:
            raise ValueError("Independent paid-mana life loss requires an ordinary resolving spell")
        return paid_mana_resolution_dependencies(program)
    if composed_spell:
        poison_rows = [row for row in program.effects if _contains_life_query(row)]
        required = set()
        for row in poison_rows:
            amount = row.get('amount') if isinstance(row, Mapping) else None
            if (not isinstance(amount, Mapping) or amount.get('kind') != KIND
                    or amount.get('schema_version') != OPPONENT_POISON_THRESHOLD_LIFE_VERSION):
                raise ValueError('Per-player life loss requires one complete independent quantity and result')
            caps = per_player_query_life_node_capabilities(effects=(row,), target_schema=None, cost_schema=None)
            if not caps:
                raise ValueError('Per-player life loss requires one complete independent quantity and result')
            required.update(caps)
        return tuple(sorted(required))
    effect = program.effects[0] if len(program.effects) == 1 else None
    amount = effect.get('amount') if isinstance(effect, Mapping) else None
    version = amount.get('schema_version') if isinstance(amount, Mapping) and amount.get('kind') == KIND else None
    absence = version == OPPONENT_SUBTYPE_ABSENCE_LIFE_VERSION
    poison = version == OPPONENT_POISON_THRESHOLD_LIFE_VERSION
    history = version == OPPONENT_ACTUAL_TURN_LOSS_VERSION
    direct_attack = version == OPPONENT_DIRECT_ATTACKER_COUNT_VERSION
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    tapped = ((program.event, program.active_zone) == ("activate", "battlefield") and version == 1
              and program.event_condition is None and program.trigger_limit is None
              and plain_tap_activation_price_is_closed(program.cost_schema))
    poison_spell = (
        poison and program.event == 'resolve' and program.active_zone == 'stack'
        and str(program.ability_id).startswith('spell:')
        and program.event_condition is None and getattr(program, 'cost_schema', None) is None
    )
    if direct_attack:
        if ((program.event, program.active_zone) != ('creature.attacks', 'battlefield')
                or not str(program.ability_id).startswith('trigger:')
                or 'one_or_more_event_batch' not in program.coverage
                or not isinstance(program.event_condition, Mapping)
                or FrozenMap(program.event_condition) != CONTROLLER_ATTACK_CONDITION):
            raise ValueError("Direct-attacker life loss needs the controller's attack declaration batch")
    elif history:
        from .opponent_life_lost_turn import CONTROLLER_END_STEP_CONDITION
        if ((program.event, program.active_zone) != ('step.begin', 'battlefield')
                or not str(program.ability_id).startswith('trigger:')
                or not isinstance(program.event_condition, Mapping)
                or FrozenMap(program.event_condition) not in (_EACH_END_STEP, CONTROLLER_END_STEP_CONDITION)):
            raise ValueError('Actual turn life loss requires its untargeted end-step frame')
    elif poison and not poison_spell:
        if ((program.event, program.active_zone) != ('permanent.tap', 'battlefield')
                or program.event_condition != {'field': 'card', 'op': 'eq', 'value': '$source.ref'}):
            raise ValueError('Poison-qualified life loss requires its normalized source tap')
    elif absence:
        if ((program.event, program.active_zone) != ('creature.attacks', 'battlefield')
                or program.event_condition != {'field': 'card', 'op': 'eq', 'value': '$source.ref'}):
            raise ValueError('Opponent subtype absence requires its normalized source attack')
    elif not (tapped or (program.event=='resolve' and program.active_zone=='stack' and str(program.ability_id).startswith('spell:'))
            or (program.event=='permanent.enter.self' and program.active_zone=='battlefield')):
        raise ValueError('Public per-player life loss requires its ordinary spell, tap activation or self-entry frame')
    required = per_player_query_life_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        cost_schema=None if tapped else getattr(program, "cost_schema", None),
    )
    if not required:raise ValueError('Per-player life loss requires one complete independent quantity and result')
    if history:
        return tuple(sorted({*required, 'trigger.placement.apnap'}))
    if absence:
        return tuple(sorted({*required, 'trigger.event.normalized_self_attack', 'trigger.placement.apnap'}))
    if (poison and not poison_spell) or direct_attack:
        return tuple(sorted({*required, 'trigger.event.normalized_public_action', 'trigger.placement.apnap'}))
    return required


def is_closed_per_player_query_life_program(program):
    return is_closed_typed_program(per_player_query_life_program_dependencies, program)
