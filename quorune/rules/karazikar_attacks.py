"""Two grouped direct-player attack triggers with separate participant roles."""
from ..native_rules import native
native_attack_pair_choice = native.native_attack_pair_choice
native_karazikar_recipients = native.native_karazikar_recipients
from .dependency_validators import require_native_closed_turn_result
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT,DIRECT_PLAYER_ATTACK_CAPABILITY,direct_player_attack_condition
from ..replacement.immutable import FrozenMap
from .rdup_5_common import is_closed_native_program
FIRST='trigger.direct_attack.attacked_player_tap_goad'
SECOND='trigger.opponent_attack.opponents_draw_lose_life'
OPERATION='attacker_controller_draw_lose_life'
FIRST_TEMPLATE='attacked-player-target-tap-goad-v1'
SECOND_TEMPLATE='opponent-attacks-opponent-both-draw-lose-v1'
FIRST_DEPS=(FIRST,DIRECT_PLAYER_ATTACK_CAPABILITY,'permanent.tap.effect','combat.goad.fixed_instruction','target.revalidate_resolution','trigger.placement.apnap')
SECOND_DEPS=(SECOND,DIRECT_PLAYER_ATTACK_CAPABILITY,'zone.draw.library_to_hand','life.change.effect','trigger.placement.apnap')

def first_condition():return direct_player_attack_condition('controller_attacks_player')
def second_condition():return {'all':[{'field':'player','op':'ne','value':'$source.controller'},
                                      {'field':'defender','op':'ne','value':'$source.controller'}]}
def first_target():return {'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],
    'controller_seat':'$context.defender','count':1}
def first_effects():return ({'op':'tap','card':'$target.0'},{'op':'goad','schema_version':2,'card':'$target.0'})
def second_effects():return ({'op':OPERATION,'schema_version':1,'player':'$controller','attacker':'$context.player'},)

def runtime_dependencies(program):
    first=FIRST in program.capability_dependencies or program.provenance.get('template_id')==FIRST_TEMPLATE
    second=SECOND in program.capability_dependencies or any(e.get('op')==OPERATION for e in program.effects)
    if not first and not second:return ()
    if first == second:
        raise ValueError('Direct-attack result requires its original source and separate roles')
    cond,effects,schema,deps=(first_condition(),first_effects(),first_target(),FIRST_DEPS) if first else (
        second_condition(),second_effects(),None,SECOND_DEPS)
    require_native_closed_turn_result(
        program, ('trigger:', DIRECT_PLAYER_ATTACK_EVENT, 'battlefield'),
        (effects, schema, cond), (CURRENT_ABILITY_FRAGMENT_COVERAGE,), None,
        'Direct-attack result lost an original participant or effect',
    )
    return deps

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    context=item.context
    if (item.kind not in {'triggered_ability','triggered_ability_copy'}
        or context.get('event')!=DIRECT_PLAYER_ATTACK_EVENT or context.get('currently_resolving') is not True
        or program is None or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)):
        raise ValueError('Attack result lost its original resolving attack event')
    attacker=context.get('player');defender=context.get('defender');controller=item.controller
    if any(type(v) is not str or not v for v in (attacker,defender,controller)) or attacker==controller or defender in {attacker,controller}:
        raise ValueError('Opponent attack participants changed')
    recipients=native_karazikar_recipients(controller,attacker,list(host.apnap_order()))
    if raw.get('stage') == 'loss':
        stage = native_attack_pair_choice(raw, controller, controller, list(host.active_seats))
        if stage != (False, recipients) or raw.get('attacker') != attacker:
            raise ValueError('Attack life-loss continuation changed the original attack roles')
        return raw
    if FrozenMap(raw) != FrozenMap(second_effects()[0]):
        raise ValueError('Attack result changed its printed instruction')
    return {**raw,'player':controller,'attacker':attacker,'recipients':recipients}


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)
