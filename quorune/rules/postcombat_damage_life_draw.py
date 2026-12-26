"""Quote one optional life payment from distinct committed combat-damaged opponents."""
from ..native_rules import native
native_distinct_damaged_opponents = native.native_distinct_damaged_opponents
from .dependency_validators import require_native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..damage_turn_history import COMBAT_DAMAGE_HISTORY_MARKER
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program
CAPABILITY='trigger.postcombat.damaged_opponents_life_draw'
OPERATION='postcombat_damaged_opponents_life_draw'
TEMPLATE='postcombat-distinct-damaged-opponents-life-draw-v1'
DEPENDENCIES=(CAPABILITY,'condition.history.fixed_public_query','effect.choice.optional_fixed_mana_payment',
              'casting.additional_cost.fixed_life_payment','zone.draw.library_to_hand','trigger.placement.apnap')

def condition():return {'all':[{'field':'player','op':'eq','value':'$source.controller'},
    {'field':'step','op':'eq','value':'main'},{'field':'phase','op':'eq','value':'postcombat_main'}]}
def effect():return {'op':OPERATION,'schema_version':1,'player':'$controller'}
def runtime_dependencies(program):
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    require_native_closed_turn_result(
        program, ('trigger:', 'step.begin', 'battlefield'),
        ((effect(),), None, condition()), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), None,
        'Damaged-opponents life draw requires its exact own postcombat trigger',
    )
    return DEPENDENCIES

def bind(host,item,raw):
    from ..fixed_effect_payment import FixedEffectPaymentSpec,EQUIPPED_DEATH_LIFE_PRICE_VERSION
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (FrozenMap(raw)!=FrozenMap(effect()) or item.kind not in {'triggered_ability','triggered_ability_copy'}
        or item.context.get('currently_resolving') is not True or program is None
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise ValueError('Life-draw quote lost its original postcombat trigger')
    history=host.state.turn_history
    if history is None or history.schema_version!=1 or history.turn_sequence!=host.state.turn_sequence:
        raise ValueError('Life-draw quote requires the current committed damage history')
    rows=[(e.target if type(e.target) is str else '',COMBAT_DAMAGE_HISTORY_MARKER in e.types,e.amount)
          for e in history.events if e.kind=='player_damaged' and e.target_kind=='player']
    amount=native_distinct_damaged_opponents(item.controller,list(host.active_seats),rows)
    payment=FixedEffectPaymentSpec('life',amount=amount,schema_version=EQUIPPED_DEATH_LIFE_PRICE_VERSION)
    return {'op':'offer_optional_mana_payment','schema_version':2,'player':item.controller,
        'payment':payment.to_dict(),'effects':([{'op':'draw','player':item.controller,'count':amount,'private':True}] if amount else [])}


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
