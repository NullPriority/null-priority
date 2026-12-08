"""Narset's restricted three-color loyalty mana choice."""
from _quorune_rules_native import native_narset_plus
from ..mana_restriction_model import canonical_mana_spend_restriction
from ..replacement.immutable import FrozenMap

CAPABILITY='mana.production.narset_noncreature_loyalty_choice'
MECHANIC='narset-life-restricted-three-color-mana'
FIELD='narset_noncreature_mana_choice_v1'
DEPENDENCIES=(CAPABILITY,'mana.production.fixed_resolution','life.change.effect')
COLORS=('U','R','W')
RESTRICTION=canonical_mana_spend_restriction((('spell','types_none',('creature',)),))


def effects():
    branches={color:[{'op':'mana','player':'$controller','color':color,'amount':1,'source':'$source',
                      'spend_restriction':RESTRICTION}] for color in COLORS}
    return ({'op':'life','player':'$controller','delta':2},
            {'op':'choose_option','player':'$controller','prompt':'Choose one color of mana.',
             'options':[{'id':color,'label':color} for color in COLORS],'then_by_choice':branches,FIELD:1})


def node_capabilities(actual,target_schema,mechanics):
    if (target_schema is not None or MECHANIC not in mechanics or len(actual)!=2
            or tuple(FrozenMap(e) for e in actual)!=tuple(FrozenMap(e) for e in effects())):return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked=CAPABILITY in getattr(program,'capability_dependencies',()) or any(FIELD in e for e in program.effects)
    if not marked:return ()
    if ((program.event,program.active_zone)!=('activate','battlefield') or not program.ability_id.startswith('ability:')
            or not node_capabilities(program.effects,program.target_schema,program.coverage)
            or len(program.handlers)!=1 or program.cost_schema is None or program.event_condition is not None
            or program.trigger_limit is not None):
        raise ValueError('Restricted loyalty mana requires its exact two ordered results')
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..compiler.activated_costs import activated_ability_cost
    ability=ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.loyalty_delta!=1 or not native_narset_plus(' '.join(ability.effect_text.split()))
            or ability.builtin_semantic_key!=program.key or not ability.compiled_cost or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability))!=FrozenMap(program.cost_schema)):
        raise ValueError('Restricted loyalty mana lost its original +1 catalog')
    return DEPENDENCIES


def template(text):
    if not native_narset_plus(' '.join(text.split())):return None
    return 'loyalty-life-noncreature-restricted-three-color-v1',effects(),None,(MECHANIC,'fixed-resolution-mana')
