from __future__ import annotations

"""Closed fixed effects addressed to the sealed scheduled active player."""

from typing import Any,Iterable,Mapping,Sequence
from ..event_player_result_values import event_result_value_capabilities
from ..random_discard import RANDOM_DISCARD_OPERATION, random_discard_node_capabilities
from ..replacement.immutable import thaw_value
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec
from ..untargeted_untap_model import is_scheduled_land_untap
from .affected_player_discard_capability_shapes import (
    fixed_context_player_discard_node_capabilities,
    fixed_controller_discard_node_capabilities,
)

SCHEDULED_PLAYER_CAPABILITY = 'trigger.event.scheduled_player_result'
SCHEDULED_PLAYER_MECHANIC = 'scheduled-player-event-result'
SCHEDULED_PLAYER_DEPARTURE_COVERAGE = 'scheduled_player_departure_v1'
UPKEEP_SOURCE_COUNTER_DRAW_CAPABILITY = 'resolution.scheduled_player.upkeep_source_counter_draw'
UPKEEP_SOURCE_COUNTER_DRAW_FIELD = 'upkeep_source_counter_draw'
UPKEEP_HAND_COUNT_MILL_FIELD = 'upkeep_hand_count_mill'
_ALL_UPKEEPS = {'all': [{'field': 'step', 'op': 'eq', 'value': 'upkeep'}]}
_UPKEEP_DRAW_AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, counter_name='+1/+1', schema_version=2)


LAND_LEAD_TOKEN_CAPABILITY = "trigger.end_step.token_per_opponent_with_more_lands"
LAND_LEAD_TOKEN_TEMPLATE = "controller-end-step-greater-land-count-spirits-v1"
LAND_LEAD_FIELD = "opponents_with_more_lands_version"


def land_lead_token_effect():
    return {"op": "create_token", "controller": "$controller", "quantity": {LAND_LEAD_FIELD: 1},
            "name": "Spirit Token",
            "characteristics": {"type_line": "Token Creature — Spirit", "literal_token_name_version": 1,
                                "colors": ["W"], "power": "1", "toughness": "1", "keywords": ["Flying"]}}


def land_lead_token_dependencies():
    from .committed_quantity_followups import fixed_followup_capabilities

    token = fixed_followup_capabilities({**land_lead_token_effect(), "quantity": 1})
    if "token.creation.fixed_definition" not in token:
        raise ValueError("A land comparison requires the closed flying Spirit definition")
    return tuple(dict.fromkeys((LAND_LEAD_TOKEN_CAPABILITY, "trigger.placement.apnap",
                                "trigger.effect.fixed_event", "combat.block.flying", *token)))


def _has_land_lead_count(effect):
    quantity = effect.get("quantity")
    return isinstance(quantity, Mapping) and LAND_LEAD_FIELD in quantity


def _land_lead_token_shape(effects, target_schema):
    from ..util import stable_json

    return (len(effects) == 1 and target_schema is None
            and stable_json(thaw_value(effects[0])) == stable_json(land_lead_token_effect()))


def land_lead_token_program_dependencies(program):
    from .condition_schema_common import controller_step_condition
    from .effect_shape_walkers import contains_nested_key

    if (LAND_LEAD_TOKEN_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not contains_nested_key((program.effects, program.handlers), LAND_LEAD_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != controller_step_condition("end_step")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not _land_lead_token_shape(program.effects, program.target_schema)):
        raise ValueError("Land-lead tokens require the complete original controller end-step trigger")
    return land_lead_token_dependencies()


def bind_land_lead_tokens(host, item, effect):
    from ..player_maximum import count_opponents_with_more_lands

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not land_lead_token_program_dependencies(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "step.begin" or item.context.get("step") != "end_step"
            or item.context.get("currently_resolving") is not True
            or not _land_lead_token_shape((effect,), None)):
        raise ValueError("Land-lead tokens lost their original resolving trigger")
    count = count_opponents_with_more_lands(
        host.state, item.controller, public_object_resolver=host._public_object_query_result,
    )
    return {**effect, "quantity": count} if count else None


def upkeep_hand_count_mill_effect():
    return {'op': 'mill', 'player': '$context.player',
            'count': {'kind': 'mill_upkeep_player_current_hand_count', 'schema_version': 1},
            UPKEEP_HAND_COUNT_MILL_FIELD: 1}


def _is_upkeep_hand_count_mill(effect):
    return isinstance(effect, Mapping) and UPKEEP_HAND_COUNT_MILL_FIELD in effect


def _upkeep_hand_count_mill_capabilities(effects):
    if len(effects) != 1 or not _is_upkeep_hand_count_mill(effects[0]):
        return ()
    from ..query_effect_amount_model import OPPONENT_HAND_MILL_CAPABILITY

    effect = effects[0]
    if (type(effect[UPKEEP_HAND_COUNT_MILL_FIELD]) is not int
            or thaw_value(effect) != upkeep_hand_count_mill_effect()):
        return ()
    return (SCHEDULED_PLAYER_CAPABILITY, OPPONENT_HAND_MILL_CAPABILITY,
            'trigger.placement.apnap', 'zone.mill.fixed')


def bind_upkeep_hand_count_mill(host, item, effect):
    if not _is_upkeep_hand_count_mill(effect):
        return effect
    seat = item.context.get('player')
    if (not _upkeep_hand_count_mill_capabilities((effect,)) or item.kind != 'triggered_ability'
            or item.context.get('event') != 'step.begin' or item.context.get('step') != 'upkeep'
            or type(seat) is not str or seat not in host.state.players):
        raise ValueError('Scheduled hand-count mill requires its original upkeep participant')
    player = host.state.players[seat]
    if not player.in_game:
        return None
    hand = player.zones.get('hand')
    if not isinstance(hand, list):
        raise ValueError('Scheduled hand-count mill requires a represented hand')
    count = len(hand)
    return {'op': 'mill', 'player': seat, 'count': count} if count else None


def _upkeep_damage_capabilities(effects, mechanics):
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..compiler.public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec

    required = {SCHEDULED_PLAYER_MECHANIC, PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC, "cr-120-damage"}
    if len(effects) != 1 or not required.issubset(mechanics):
        return ()
    effect, = effects
    if (set(effect) != {"op", "source", "target", "amount"} or effect["op"] != "damage"
            or effect["source"] != "$source" or effect["target"] != "$context.player"):
        return ()
    try:
        amount = PublicQueryAmountSpec.from_dict(effect["amount"])
    except (KeyError, TypeError, ValueError):
        return ()
    queries = (
        ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=("swamp",)),
        ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",)),
        ObjectQuerySpec(zones=("battlefield",), types_all=("land",), excluded_supertypes=("basic",)),
    )
    expected = (PublicQueryAmountSpec(CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query,
    )) for query in queries)
    if amount not in expected:
        return ()
    return (SCHEDULED_PLAYER_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY, "trigger.placement.apnap",
            "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki")


def upkeep_damage_program_dependencies(program):
    if (SCHEDULED_PLAYER_MECHANIC not in program.coverage
            and SCHEDULED_PLAYER_CAPABILITY not in program.capability_dependencies):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..compiler.public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND

    marked = PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC in program.coverage
    if not any(
        effect.get("op") == "damage" and (marked or (
            effect.get("target") == "$context.player" and isinstance(effect.get("amount"), Mapping)
            and effect["amount"].get("kind") == PUBLIC_QUERY_AMOUNT_KIND
        )) for effect in program.effects
    ):
        return ()
    required = _upkeep_damage_capabilities(program.effects, program.coverage)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != _ALL_UPKEEPS
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
        raise ValueError("Counted damage requires its original untargeted each-player upkeep")
    return required


def upkeep_source_counter_draw_effect():
    return {'op': 'draw', 'player': '$context.player', 'count': _UPKEEP_DRAW_AMOUNT.to_dict(),
            'private': True, UPKEEP_SOURCE_COUNTER_DRAW_FIELD: 1}


def _is_upkeep_source_counter_draw(effect):
    return isinstance(effect, Mapping) and UPKEEP_SOURCE_COUNTER_DRAW_FIELD in effect


def _upkeep_source_counter_draw_capabilities(effects):
    if len(effects) != 1 or not _is_upkeep_source_counter_draw(effects[0]):
        return ()
    effect = effects[0]
    try:
        if (type(effect[UPKEEP_SOURCE_COUNTER_DRAW_FIELD]) is not int or effect.get('private') is not True
                or thaw_value(effect) != upkeep_source_counter_draw_effect()
                or ScalarEffectAmountSpec.from_dict(effect['count']) != _UPKEEP_DRAW_AMOUNT):
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    return (UPKEEP_SOURCE_COUNTER_DRAW_CAPABILITY, SCHEDULED_PLAYER_CAPABILITY,
            SCALAR_AMOUNT_CAPABILITY, 'trigger.placement.apnap', 'zone.draw.library_to_hand')


def bind_upkeep_source_counter_draw(host, item, effect):
    if not _is_upkeep_source_counter_draw(effect):
        return effect
    seat = item.context.get('player')
    if (not _upkeep_source_counter_draw_capabilities((effect,)) or item.kind != 'triggered_ability'
            or item.context.get('event') != 'step.begin' or item.context.get('step') != 'upkeep'
            or type(seat) is not str or seat not in host.state.players):
        raise ValueError('Scheduled source-counter draw requires its original upkeep participant and source count')
    if not host.state.players[seat].in_game:
        return None
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    count = resolve_scalar_effect_amount(host, effect['count'], item, use_phased_source_lki=True)
    return {'op': 'draw', 'player': seat, 'count': count, 'private': True} if count else None


def upkeep_random_discard_effect():
    return {"op": RANDOM_DISCARD_OPERATION, "actor": "$controller", "players": ["$context.player"], "count": 1}


def _is_scheduled_random_discard(effect):
    return (effect.get("op") == RANDOM_DISCARD_OPERATION
            and thaw_value(effect.get("players")) == ["$context.player"])


def _upkeep_random_discard_capabilities(effects, target_schema, mechanic_ids):
    if (len(effects) != 1 or SCHEDULED_PLAYER_MECHANIC not in mechanic_ids
            or type(effects[0].get("count")) is not int
            or thaw_value(effects[0]) != upkeep_random_discard_effect()):
        return ()
    owned = random_discard_node_capabilities(
        effects=({**effects[0], "players": ["$controller"]},),
        target_schema=target_schema, mechanic_ids=mechanic_ids,
    )
    return (SCHEDULED_PLAYER_CAPABILITY, *owned) if owned else ()


def scheduled_player_subject_instruction(effect: Mapping[str, Any]) -> bool:
    from .scheduled_life_return import is_scheduled_life_return

    from .paid_upkeep_untap import OPERATION as PAID_UNTAP
    from .upkeep_fade_counter_tap import uses_upkeep_fade_tap
    if (
        is_scheduled_life_return(effect)
        or is_scheduled_land_untap(effect)
        or effect.get("op") == PAID_UNTAP
        or uses_upkeep_fade_tap(effect)
    ):
        return effect.get("player") == "$context.player"
    operation = effect.get('op')
    if operation == 'hand_library_redraw':
        from ..hand_library_redraw_model import decode_hand_library_redraw, HandLibraryScope
        try:return decode_hand_library_redraw(effect).scope is HandLibraryScope.EVENT_PLAYER
        except (TypeError,ValueError):return False
    if operation == RANDOM_DISCARD_OPERATION:
        return _is_scheduled_random_discard(effect)
    if operation == 'damage':
        return effect.get('target') == '$context.player'
    if operation == 'choose_cards_apnap':
        return effect.get('players') == ['$context.player']
    return (operation in ('life', 'lose_life', 'draw', 'mill', 'mana')
            and effect.get('player') == '$context.player')


def scheduled_player_node_capabilities(*,effects:Sequence[Mapping[str,Any]],target_schema:Mapping[str,Any]|None,mechanic_ids:Iterable[str]):
    if any(_has_land_lead_count(effect) for effect in effects):
        return land_lead_token_dependencies() if _land_lead_token_shape(effects, target_schema) else ()
    from .paid_upkeep_untap import node_dependencies
    if paid := node_dependencies(effects, target_schema, mechanic_ids):
        return paid
    if any(_is_scheduled_random_discard(effect) for effect in effects):
        return _upkeep_random_discard_capabilities(effects, target_schema, frozenset(mechanic_ids))
    from .upkeep_player_loss_counter import upkeep_player_loss_node_capabilities

    if loss := upkeep_player_loss_node_capabilities(effects, target_schema, mechanic_ids):
        return loss
    from .upkeep_dungeon_creature_untap import upkeep_dungeon_untap_node_capabilities

    if untap := upkeep_dungeon_untap_node_capabilities(effects, target_schema, mechanic_ids):
        return untap
    if SCHEDULED_PLAYER_MECHANIC not in set(mechanic_ids) or target_schema is not None or not 1<=len(effects)<=2:return ()

    from ..compiler.public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC

    if PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC in mechanic_ids and any(effect.get("op") == "damage" for effect in effects):
        return _upkeep_damage_capabilities(effects, mechanic_ids)

    from . import end_step_draw_then_damage

    if any(end_step_draw_then_damage.FIELD in effect for effect in effects):
        return end_step_draw_then_damage.node_dependencies(effects, target_schema)
    from .keep_three_sacrifice import KEEP_UP_TO_TWO_SACRIFICE_FIELD, keep_up_to_two_sacrifice_node_capabilities

    if any(KEEP_UP_TO_TWO_SACRIFICE_FIELD in effect for effect in effects):
        return keep_up_to_two_sacrifice_node_capabilities(effects, target_schema)
    from .upkeep_power_counter_balance import has_upkeep_power_counter_effect, upkeep_power_counter_node_capabilities

    if any(has_upkeep_power_counter_effect(effect) for effect in effects):
        return upkeep_power_counter_node_capabilities(effects, target_schema)
    from .end_step_nonattacker_damage import end_step_nonattacker_node_capabilities, uses_end_step_nonattacker_damage

    if any(uses_end_step_nonattacker_damage(effect) for effect in effects):
        return end_step_nonattacker_node_capabilities(effects, target_schema, mechanic_ids)
    if any(_is_upkeep_source_counter_draw(effect) for effect in effects):
        return _upkeep_source_counter_draw_capabilities(effects)
    if any(_is_upkeep_hand_count_mill(effect) for effect in effects):
        return _upkeep_hand_count_mill_capabilities(effects)
    from .upkeep_fade_counter_tap import (
        upkeep_fade_tap_node_capabilities,
        uses_upkeep_fade_tap,
    )

    if any(uses_upkeep_fade_tap(effect) for effect in effects):
        return upkeep_fade_tap_node_capabilities(effects, target_schema, mechanic_ids)
    from .upkeep_source_counter_sacrifice import (
        upkeep_source_counter_sacrifice_node_capabilities, uses_upkeep_source_counter_sacrifice,
    )

    if any(uses_upkeep_source_counter_sacrifice(effect) for effect in effects):
        return upkeep_source_counter_sacrifice_node_capabilities(effects, target_schema)
    if any(is_scheduled_land_untap(effect) for effect in effects):
        from .untargeted_untap_shapes import fixed_land_untap_choice_capabilities

        required = fixed_land_untap_choice_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
        return (SCHEDULED_PLAYER_CAPABILITY, *required) if required else ()
    from .scheduled_life_return import is_scheduled_life_return, scheduled_life_return_node_dependencies
    if any(is_scheduled_life_return(effect) for effect in effects):
        return scheduled_life_return_node_dependencies(effects[0], target_schema, mechanic_ids) if len(effects) == 1 else ()
    from .event_player_choice_shapes import UPKEEP_CREATURE_RETURN_MECHANIC, upkeep_creature_return_node_capabilities
    if UPKEEP_CREATURE_RETURN_MECHANIC in mechanic_ids:
        return upkeep_creature_return_node_capabilities(effects, target_schema, mechanic_ids)
    if not any(scheduled_player_subject_instruction(effect) for effect in effects):return ()
    capabilities={SCHEDULED_PLAYER_CAPABILITY}
    for effect in effects:
        op=effect.get('op')
        if op == 'hand_library_redraw':
            from .hand_library_redraw import hand_library_redraw_node_capabilities
            required = hand_library_redraw_node_capabilities(effects=(effect,),target_schema=None,mechanic_ids=mechanic_ids)
            if not required or not scheduled_player_subject_instruction(effect):return ()
            capabilities.update(required)
            continue
        if op == 'choose_cards_apnap':
            if effect.get('players') not in (['$context.player'], ['$controller']):
                return ()
            if effect.get('then') == 'sacrifice' and effect.get('players') == ['$context.player']:
                from .affected_player_sacrifice_capability_shapes import fixed_affected_player_sacrifice_node_capabilities
                required = fixed_affected_player_sacrifice_node_capabilities(
                    effects=({**effect, 'players': ['$controller']},), target_schema=None, mechanic_ids=mechanic_ids)
            else:
                checker = fixed_context_player_discard_node_capabilities if effect.get('players') == ['$context.player'] else fixed_controller_discard_node_capabilities
                required = checker(effects=(effect,), target_schema=None, mechanic_ids=mechanic_ids)
            if not required:
                return ()
            capabilities.update(required)
            continue
        layouts={'life':('delta',{'op','player','delta'},'life.change.effect'),
            'lose_life':('amount',{'op','player','amount'},'life.change.effect'),
            'draw':('count',{'op','player','count','private'},'zone.draw.library_to_hand'),
            'mill':('count',{'op','player','count'},'zone.mill.fixed'),
            'mana':('amount',{'op','player','color','amount','source'},'mana.production.fixed_resolution'),
            'damage':('amount',{'op','source','target','amount'},'damage.amount.positive')}
        if op not in layouts:return ()
        field,fields,capability=layouts[op]
        reference='target' if op=='damage' else 'player'
        players = {'$context.player'} if op in {'damage', 'mana'} else {'$context.player', '$controller'}
        if set(effect)!=fields or type(effect.get(reference)) is not str or effect.get(reference) not in players:
            return ()
        if op == 'lose_life':
            value_capabilities=event_result_value_capabilities(op,field,effect.get(field))
            if value_capabilities is None:return ()
            if value_capabilities and 'half-current-player-life-loss' not in set(mechanic_ids):return ()
            capabilities.update(value_capabilities)
        elif type(effect.get(field)) is not int or (effect[field]==0 if op=='life' else effect[field]<=0):return ()
        if op=='mana':
            if (effect.get('source')!='$source' or type(effect.get('color')) is not str
                    or len(effect['color'])!=1 or effect['color'] not in 'WUBRGC'
                    or effect['amount']>10):
                return ()
        if op=='draw' and effect['private'] is not True:return ()
        if op=='damage':
            if effect['source']!='$source':return ()
            capabilities.add('damage.result.player_life')
        capabilities.add(capability)
    return tuple(sorted(capabilities))


def is_closed_scheduled_player_program(program):
    if (LAND_LEAD_TOKEN_CAPABILITY in program.capability_dependencies
            or any(_has_land_lead_count(effect) for effect in program.effects)):
        try:
            required = land_lead_token_program_dependencies(program)
        except (ValueError, TypeError, KeyError):
            return False
        return bool(required) and set(required) <= set(program.capability_dependencies)
    from .upkeep_hand_differences import _difference_specs,is_closed_upkeep_hand_difference_program
    if _difference_specs(program):return is_closed_upkeep_hand_difference_program(program)
    required=scheduled_player_node_capabilities(effects=program.effects,target_schema=program.target_schema,mechanic_ids=program.coverage)
    return bool(required) and set(required).issubset(program.capability_dependencies)


def _scheduled_steps(condition: Mapping[str, Any] | None) -> set[str]:
    if not isinstance(condition, Mapping):
        return set()
    if set(condition) == {'all'} and isinstance(condition['all'], (list, tuple)):
        return set().union(*(_scheduled_steps(child) for child in condition['all']))
    value = condition.get('value')
    if type(value) is str and condition == {'field': 'step', 'op': 'eq', 'value': value}:
        return {value}
    return set()


def scheduled_player_result_step(program) -> str | None:
    from .keep_three_sacrifice import KEEP_UP_TO_TWO_CAPABILITY

    steps = _scheduled_steps(program.event_condition)
    if program.event != 'step.begin':
        return None
    if steps == {'end_step'}:
        from .end_step_draw_then_damage import runtime_dependencies as end_step_draw_then_damage_dependencies

        if end_step_draw_then_damage_dependencies(program):
            return "end_step"
        from .end_step_nonattacker_damage import end_step_nonattacker_runtime_dependencies

        if (KEEP_UP_TO_TWO_CAPABILITY in program.capability_dependencies
                or end_step_nonattacker_runtime_dependencies(program)
                or (SCHEDULED_PLAYER_MECHANIC in program.coverage
                    and is_closed_scheduled_player_program(program))):
            return 'end_step'
        return None
    if steps in ({'upkeep'}, {'draw'}):
        return next(iter(steps))
    if (steps == {'main'}
            and thaw_value(program.event_condition) == {
                'all': [{'field': 'step', 'op': 'eq', 'value': 'main'},
                        {'field': 'phase', 'op': 'eq', 'value': 'precombat_main'}]}
            and any(effect.get('op') == 'mana' for effect in program.effects)):
        return 'main'
    return None


def is_upkeep_participant_schedule(condition: Any) -> bool:
    if not isinstance(condition, Mapping) or set(condition) != {'all'}:
        return False
    clauses = condition['all']
    if not isinstance(clauses, (tuple, list)):
        return False
    upkeep = {'field': 'step', 'op': 'eq', 'value': 'upkeep'}
    opponent = {'field': 'player', 'op': 'ne', 'value': '$source.controller'}
    return tuple(clauses) in ((upkeep,), (upkeep, opponent))


def _scheduled_land_untap_runtime_dependencies(program):
    from ..replacement.immutable import thaw_value

    expected = {"all": [{"field": "step", "op": "eq", "value": "upkeep"}]}
    required = scheduled_player_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or thaw_value(program.event_condition) != expected or program.handlers or program.cost_schema is not None
            or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
        raise ValueError("Mandatory land untap requires the exact sealed upkeep participant")
    return required


def scheduled_player_departure_runtime_dependencies(program) -> tuple[str, ...]:
    if land_tokens := land_lead_token_program_dependencies(program):
        return land_tokens
    if damage := upkeep_damage_program_dependencies(program):
        return damage
    from .effect_shape_walkers import nested_effects

    from .paid_upkeep_untap import OPERATION as PAID_UNTAP, node_dependencies
    if any(effect.get("op") == PAID_UNTAP for effect in nested_effects((program.effects, program.handlers))):
        required = node_dependencies(program.effects, program.target_schema, program.coverage)
        if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
                or thaw_value(program.event_condition) != _ALL_UPKEEPS or program.handlers
                or program.cost_schema is not None or program.trigger_limit is not None
                or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
            raise ValueError("Paid creature untap requires its original each-player upkeep trigger")
        return required
    random_discards = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                            if _is_scheduled_random_discard(effect))
    if random_discards:
        required = _upkeep_random_discard_capabilities(program.effects, program.target_schema, program.coverage)
        if (not required or random_discards != tuple(program.effects)
                or (program.event, program.active_zone) != ("step.begin", "battlefield")
                or thaw_value(program.event_condition) != _ALL_UPKEEPS
                or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
                or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
            raise ValueError("Scheduled random discard requires the original untargeted upkeep trigger")
        return required

    from .end_step_draw_then_damage import runtime_dependencies as end_step_draw_then_damage_dependencies

    if end_step_draw := end_step_draw_then_damage_dependencies(program):
        return end_step_draw
    from .keep_three_sacrifice import keep_up_to_two_sacrifice_runtime_dependencies
    from .upkeep_source_counter_sacrifice import upkeep_source_counter_sacrifice_program_dependencies
    from .upkeep_power_counter_balance import upkeep_power_counter_runtime_dependencies

    from .first_main_charge_removal_mana import first_main_charge_mana_program_dependencies

    if charge_mana := first_main_charge_mana_program_dependencies(program):
        return charge_mana
    from .upkeep_dungeon_creature_untap import upkeep_dungeon_untap_program_dependencies

    if dungeon_untap := upkeep_dungeon_untap_program_dependencies(program):
        return dungeon_untap
    from .enchanted_player_graveyard_mill import enchantment_end_step_mill_program_dependencies

    if aura_mill := enchantment_end_step_mill_program_dependencies(program):
        return aura_mill
    from .upkeep_player_loss_counter import upkeep_player_loss_program_dependencies

    if loss := upkeep_player_loss_program_dependencies(program):
        return loss
    if retention := keep_up_to_two_sacrifice_runtime_dependencies(program):
        return retention
    if power_counter_balance := upkeep_power_counter_runtime_dependencies(program):
        return power_counter_balance
    from .end_step_nonattacker_damage import end_step_nonattacker_runtime_dependencies

    if nonattacker := end_step_nonattacker_runtime_dependencies(program):
        return nonattacker
    marked_draws = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                         if _is_upkeep_source_counter_draw(effect))
    if marked_draws or UPKEEP_SOURCE_COUNTER_DRAW_CAPABILITY in program.capability_dependencies:
        required = _upkeep_source_counter_draw_capabilities(program.effects)
        if (not required or tuple(program.effects) != marked_draws or program.event != 'step.begin'
                or program.active_zone != 'battlefield' or thaw_value(program.event_condition) != _ALL_UPKEEPS
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
            raise ValueError('Scheduled source-counter draw requires the exact original battlefield upkeep trigger')
        return required

    marked_mills = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                         if _is_upkeep_hand_count_mill(effect))
    if marked_mills:
        required = _upkeep_hand_count_mill_capabilities(program.effects)
        if (not required or tuple(program.effects) != marked_mills or program.event != 'step.begin'
                or program.active_zone != 'battlefield' or thaw_value(program.event_condition) != _ALL_UPKEEPS
                or program.target_schema is not None or program.cost_schema is not None or program.handlers
                or SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage):
            raise ValueError('Scheduled hand-count mill requires the exact original battlefield upkeep trigger')
        return required

    if required := upkeep_source_counter_sacrifice_program_dependencies(program):
        return required

    from .upkeep_fade_counter_tap import upkeep_fade_tap_program_dependencies

    if required := upkeep_fade_tap_program_dependencies(program):
        return required

    if any(is_scheduled_land_untap(effect) for effect in nested_effects((program.effects, program.handlers))):
        return _scheduled_land_untap_runtime_dependencies(program)
    if program.event == 'step.begin' and any(effect.get('op') == 'choose_cards_apnap' and effect.get('then') == 'sacrifice'
           and effect.get('players') == ['$context.player'] for effect in program.effects):
        from ..compiler.affected_player_sacrifice_templates import FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC
        required = scheduled_player_node_capabilities(effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=(SCHEDULED_PLAYER_MECHANIC, FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC, 'sacrifice'))
        if (not required or program.event != 'step.begin' or program.active_zone not in {'battlefield', 'command'}
                or not is_upkeep_participant_schedule(program.event_condition)):
            raise ValueError('Scheduled sacrifice requires a closed sealed upkeep-player choice')
        return required
    from .upkeep_hand_differences import upkeep_hand_difference_program_dependencies
    if required:=upkeep_hand_difference_program_dependencies(program):return required
    if SCHEDULED_PLAYER_DEPARTURE_COVERAGE not in program.coverage:
        return ()
    if scheduled_player_result_step(program) is None or not is_closed_scheduled_player_program(program):
        raise ValueError('Scheduled player departure requires a closed upkeep or draw result')
    return (SCHEDULED_PLAYER_CAPABILITY,)
