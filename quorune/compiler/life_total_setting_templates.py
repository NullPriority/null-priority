"""Complete source clauses for fixed and resolution-count life totals."""
from . import regex_working_set as re
from ..life_total_setting_model import (
    CONTROLLED_TOUGHNESS_LIFE_KIND, DOUBLE_TARGET_LIFE_KIND, DOUBLE_TARGET_LIFE_TEMPLATE, LifeTotalValueSpec,
)
from ..native_rules import native
from .fixed_numbers import FIXED_COUNT_PATTERN,fixed_number


def life_total_setting_template(text):
    from .life_templates import FixedLifeEffectTemplate,LIFE_MECHANIC,_player_target_schema
    text=' '.join(text.strip().split())
    if native.is_double_target_player_life_total(text):
        return FixedLifeEffectTemplate(DOUBLE_TARGET_LIFE_TEMPLATE,
            {"op": "set_life_total", "schema_version": 1, "player": "$target.0",
             "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict()},
            _player_target_schema("any"), (LIFE_MECHANIC, "cr-115-targets"))
    if re.fullmatch(r"Double your life total\.?", text, re.I):
        return FixedLifeEffectTemplate(
            "double-controller-life-total-v1",
            {"op": "set_life_total", "schema_version": 1, "player": "$controller",
             "value": LifeTotalValueSpec(DOUBLE_TARGET_LIFE_KIND).to_dict()},
            None,
            (LIFE_MECHANIC,),
        )
    counted=re.fullmatch(r'Count the number of (?P<objects>cards in your library|permanents you control)\. Your life total becomes that number\.?',text,re.I)
    if counted is not None:
        value=LifeTotalValueSpec('library' if counted['objects'].casefold().startswith('cards') else 'permanents')
        return FixedLifeEffectTemplate('set-controller-counted-life-total-v1',
            {'op':'set_life_total','schema_version':1,'player':'$controller','value':value.to_dict()})
    match=re.fullmatch(r"(?P<subject>Your|Target player's|Target opponent's|Each player's) life total becomes (?P<value>.+?)\.?",text,re.I)
    if match is None:return None
    raw=match['value'];subject=match['subject'].casefold()
    if subject == "your" and raw.casefold() == "the number of charge counters on this artifact":
        from ..rules.source_charge_life_totals import source_charge_life_instruction

        return FixedLifeEffectTemplate("set-life-total-source-charge-v1", source_charge_life_instruction())
    if re.fullmatch(FIXED_COUNT_PATTERN,raw,re.I):value=LifeTotalValueSpec('fixed',fixed_number(raw))
    elif raw.casefold()=='equal to your starting life total' and subject=='your':value=LifeTotalValueSpec('starting')
    elif raw.casefold()=='half your starting life total, rounded up' and subject=='your':
        value=LifeTotalValueSpec('starting_half_rounded_up')
    elif raw.casefold() in {'the highest life total among all players','the lowest life total among all players'}:
        value=LifeTotalValueSpec('highest' if 'highest' in raw.casefold() else 'lowest')
    elif raw.casefold()=='the number of creatures they control' and subject=="each player's":value=LifeTotalValueSpec('creatures')
    elif raw.casefold() == "the total toughness of creatures you control" and subject == "your":
        value = LifeTotalValueSpec(CONTROLLED_TOUGHNESS_LIFE_KIND)
    else:return None
    mechanics=[LIFE_MECHANIC];target=None
    if subject=="each player's":
        recipients={'scope':'all_active_players'};mechanics.append('cr-101-the-magic-golden-rules')
    elif subject=='your':recipients={'player':'$controller'}
    else:
        recipients={'player':'$target.0'};target=_player_target_schema('opponent' if subject=="target opponent's" else 'any')
        mechanics.append('cr-115-targets')
    return FixedLifeEffectTemplate('set-life-total-'+value.kind+'-v1',
        {'op':'set_life_total','schema_version':1,**recipients,'value':value.to_dict()},target,tuple(mechanics))
