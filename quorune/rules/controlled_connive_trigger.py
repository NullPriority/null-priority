"""One controlled creature's committed Connive offers a fixed token payment."""
from _quorune_rules_native import native_controlled_creature_connive_payment
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

CAPABILITY='trigger.event.controlled_creature_connive_optional_token'
TEMPLATE='controlled-creature-connive-optional-robot-token-v1'
DEPENDENCIES=(CAPABILITY,'hand.connive.fixed_count','effect.choice.optional_fixed_mana_payment',
              'token.creation.fixed_definition','trigger.effect.fixed_event','trigger.placement.apnap')


def condition():return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
                              {'field':'conniver_is_creature','op':'eq','value':True}]}


def payment_template():
    from ..compiler.optional_payment_templates import fixed_optional_mana_payment_template
    from ..compiler.token_templates import fixed_token_creation_effect_template
    def compile_token(body):
        token=fixed_token_creation_effect_template(body)
        return token.compiled() if token is not None else (None,(),None,())
    value=fixed_optional_mana_payment_template('You may pay {1}. If you do, create a 2/2 colorless Robot Villain artifact creature token.',compile_effect=compile_token)
    if value is None:raise ValueError('The standard optional mana token result is unavailable')
    return value.compiled()


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    marked=(CAPABILITY in getattr(program,'capability_dependencies',())
            or program.event=='permanent.connives' or contains_nested_key(program.event_condition,'conniver_is_creature'))
    if not marked:return ()
    _,effects,target,_=payment_template()
    if ((program.event,program.active_zone)!=('permanent.connives','battlefield')
            or not program.ability_id.startswith('trigger:') or FrozenMap(program.event_condition or {})!=FrozenMap(condition())
            or tuple(FrozenMap(e) for e in program.effects)!=tuple(FrozenMap(e) for e in effects)
            or FrozenMap(program.target_schema or {})!=FrozenMap(target or {}) or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Controlled-creature connive payment requires its exact original event and result')
    return DEPENDENCIES
