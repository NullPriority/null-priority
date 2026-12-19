from __future__ import annotations

"""An explicit anaphor retains one already declared public target role."""

from copy import deepcopy
from . import regex_working_set as re

from .fixed_numbers import FIXED_COUNT_PATTERN,fixed_number


def same_target_kicked_replacement(normal_text,alternative,normal,compile_component):
    schema=normal[2]
    if (schema is None or type(schema.get('count')) is not int or schema['count']!=1
            or len(normal[1])!=1):
        return None
    original=normal[1][0]
    if original.get('op')=='modify_all_matching_permanents_until_end_of_turn':
        if not re.match(r'^Creatures target player controls get ',normal_text,re.I):
            return None
        tail=None
        if re.match(r'^those creatures get ',alternative,re.I):
            tail=alternative[len('those creatures'):]
        elif re.match(r'^Creatures target player controls get ',alternative,re.I):
            tail=alternative[len('Creatures target player controls'):]
        if tail is None or re.search(r'\btarget\b',tail,re.I):
            return None
        replacement=compile_component('Creatures target player controls'+tail)
        return replacement if (replacement[0] is not None and replacement[2]==schema
            and len(replacement[1])==1 and replacement[1][0].get('op')==original['op']) else None
    if re.search(r'\btarget\b',alternative,re.I):
        return None
    if original.get('op')=='choose_cards_apnap' and original.get('then')=='discard' and original.get('target')=='$target.0':
        if not re.match(r'^Target player discards ',normal_text,re.I) or not re.match(r'^that player discards ',alternative,re.I):
            return None
        replacement=compile_component('Target player'+alternative[len('that player'):])
        return replacement if (replacement[0] is not None and replacement[2]==schema
            and len(replacement[1])==1 and replacement[1][0].get('op')=='choose_cards_apnap'
            and replacement[1][0].get('then')=='discard' and replacement[1][0].get('target')=='$target.0') else None
    if original.get('op')=='modify_stats_until_end_of_turn':
        if not re.match(r'^Target creature gets ',normal_text,re.I) or not re.match(r'^that creature gets ',alternative,re.I):
            return None
        replacement=compile_component('Target creature'+alternative[len('that creature'):])
        return replacement if (replacement[0] is not None and replacement[2]==schema
            and 1<=len(replacement[1])<=3 and replacement[1][0].get('op')==original['op']
            and all(effect.get('op')=='grant_keyword_until_end_of_turn' for effect in replacement[1][1:])
            and all(effect.get('card')=='$target.0' for effect in replacement[1])) else None
    if (original.get('op')=='bounce' or (original.get('op')=='move' and original.get('destination')=='hand')) and original.get('card')=='$target.0':
        normal_target=re.fullmatch(r'Return (?P<subject>target .+) to its owner[\x27’]s hand\.',normal_text.strip(),re.I)
        library_move=re.fullmatch(r'put (?P<ref>that (?:permanent|creature|artifact|enchantment|planeswalker)) (?P<dest>on (?:the )?(?:top|bottom) of its owner[\x27’]s library)\.',alternative.strip(),re.I)
        if normal_target is not None and library_move is not None:
            replacement=compile_component(f"Put {normal_target['subject']} {library_move['dest']}.")
            return replacement if (replacement[0] is not None and replacement[2]==schema
                and len(replacement[1])==1 and replacement[1][0].get('op')=='move'
                and replacement[1][0].get('card')=='$target.0'
                and replacement[1][0].get('destination')=='library') else None
    if original.get('op')=='return_graveyard_card_to_owner_hand':
        if (re.fullmatch(r'Return target creature card from your graveyard to your hand\.',normal_text,re.I) is None
                or (re_alt:=re.fullmatch(r'put that card onto the battlefield(?P<tapped> tapped)?\.',alternative,re.I)) is None):
            return None
        tapped=' tapped' if re_alt['tapped'] else ''
        replacement=compile_component(f'Return target creature card from your graveyard to the battlefield{tapped}.')
        return replacement if (replacement[0] is not None and replacement[2]==schema
            and len(replacement[1])==1 and replacement[1][0].get('op')=='reanimate'
            and replacement[1][0].get('card')=='$target.0'
            and replacement[1][0].get('controller')=='$controller'
            and replacement[1][0].get('tapped') is bool(re_alt['tapped'])) else None
    if original.get('op')!='damage' or original.get('source')!='$source' or original.get('target')!='$target.0':
        return None
    count=re.fullmatch(rf'it deals (?P<count>{FIXED_COUNT_PATTERN}) damage(?: to (?P<reference>that creature|that permanent or player))?\.',alternative,re.I)
    if count is None:
        return None
    reference=(count['reference'] or '').casefold()
    if reference=='that creature' and schema.get('types_any')!=['creature']:
        return None
    if reference=='that permanent or player' and set(schema.get('categories',()))!={'permanent','player'}:
        return None
    effect=deepcopy(original);effect['amount']=fixed_number(count['count'])
    return normal[0],(effect,),deepcopy(schema),normal[3]
