"""Typed red-green mana artifact token, shared by fixed creation consumers."""
from ..native_rules import native
native_red_green_mana_token_creation = native.native_red_green_mana_token_creation
native_red_green_mana_token_outputs = native.native_red_green_mana_token_outputs
from ..abilities import ActivatedAbility
from ..fixed_mana_abilities import FixedManaMode
from ..fixed_token_production import FixedTokenCreationTemplate
from ..replacement.immutable import FrozenMap
from ..util import normalize_mana_bundle

CAPABILITY = 'token.creation.red_green_mana_artifact'
PROFILE = 'tap_red_or_green_mana_v1'
ABILITY = '{T}: Add {R} or {G}.'
MECHANIC = 'fixed-red-green-mana-artifact-token'


def token_effect():
    return {'op':'create_token', 'controller':'$controller', 'name':'Heartwood', 'quantity':1,
            'characteristics':{'type_line':'Token Artifact — Heartwood', 'colors':['R','G'], 'display_text':ABILITY,
                'literal_token_name_version':1, 'activated_ability_profile':PROFILE}}


def ability():
    return ActivatedAbility(ability_id='ab1', line_index=0, oracle_line=ABILITY,
        cost_text='{T}', effect_text='Add {R} or {G}.', zones=('battlefield',),
        mana=normalize_mana_bundle(None), tap_source=True, mana_ability=True,
        fixed_mana_outputs=tuple(FixedManaMode.from_bundle({color: amount})
            for color,amount in native_red_green_mana_token_outputs()))


def creation_template(text):
    if not native_red_green_mana_token_creation(' '.join(text.split())):
        return None
    return FixedTokenCreationTemplate('fixed-red-green-mana-artifact-token-v1', token_effect(),
        ('fixed-token-production', 'cr-111-tokens', 'fixed-named-token'))


def dependencies(effect):
    characteristics = effect.get('characteristics') if hasattr(effect, 'get') else None
    if not hasattr(characteristics, 'get') or characteristics.get('activated_ability_profile') != PROFILE:
        return ()
    if FrozenMap(effect) != FrozenMap(token_effect()):
        raise ValueError('A red-green mana artifact requires its complete token definition')
    return ('token.creation.fixed_definition', 'mana.activated.fixed_output', CAPABILITY)
