from __future__ import annotations

"""Closed controller reveal-until instructions with independently owned results."""

from . import regex_working_set as re

from ..object_predicate import ObjectQuerySpec
from ..reveal_until_library_selection_model import (
    REVEAL_UNTIL_OPERATION, REVEAL_UNTIL_MECHANIC, REVEAL_UNTIL_REFLEXIVE_VERSION,
    chosen_name_reveal_effect, validate_reveal_until_selection,
)
from .fixed_library_selection_templates import _selector_alternatives, _term_predicates
from .fixed_numbers import FIXED_COUNT_PATTERN,fixed_number
from .oracle_source_text import without_ability_word_label

_HEADER = re.compile(r'Reveal cards from the top of your library until you reveal '
    rf'(?P<count>a|an|{FIXED_COUNT_PATTERN}) (?P<kind>[^.,]+?) cards?(?P<separator>\. |, then )(?P<tail>.+)',re.I)
_ONE_RESULT = re.compile(r'Put that card (?P<destination>into your hand|onto the battlefield(?P<tapped> tapped)?) '
    r'and (?P<remainder>the rest|all other cards revealed this way) '
    r'(?P<rest>into your graveyard|on the bottom of your library in (?P<order>a random|any) order)\.',re.I)
_REFLEXIVE_RESULT = re.compile(
    r'(?P<partition>.+\.) When you reveal a creature card this way, put X \+1/\+1 counters '
    r'on target creature you control, where X is the mana value of that card\.', re.I,
)


_CHOSEN_NAME_REVEAL = re.compile(
    r"Choose a card name\. Exile the top "
    rf"(?P<count>{FIXED_COUNT_PATTERN}) cards of your library, then reveal cards "
    r"from the top of your library until you reveal a card with the chosen name\. "
    r"Put that card into your hand and exile all other cards revealed this way\.",
    re.I,
)


def chosen_name_reveal_template(text):
    match = _CHOSEN_NAME_REVEAL.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    count = fixed_number(match["count"])
    if count < 1:
        return None
    return ("reveal-until-library-selection-v4", (chosen_name_reveal_effect(exile_count=count),),
            None, (REVEAL_UNTIL_MECHANIC,))


def reveal_until_library_selection_effect_template(text, *, allow_reflexive=False):
    if 'until' not in text.casefold() or 'reveal' not in text.casefold():return None
    material = without_ability_word_label(' '.join(text.strip().split()))
    from ..reveal_until_library_selection_model import GROUPED_ASSIMILATION_TEXT

    if material == GROUPED_ASSIMILATION_TEXT:
        from ..reveal_until_library_selection_model import GROUPED_ASSIMILATION_TEMPLATE, grouped_assimilation_effect

        return (GROUPED_ASSIMILATION_TEMPLATE, (grouped_assimilation_effect(),), None, (REVEAL_UNTIL_MECHANIC,))
    match = _HEADER.fullmatch(material) if material is not None else None
    if match is None:return None
    count = 1 if match['count'].casefold() in {'a','an'} else fixed_number(match['count'])
    kind = match['kind'].casefold()
    predicates = _term_predicates(kind)
    if kind == "elf or elemental":
        predicates = _selector_alternatives(kind)
    if kind == 'nonlegendary creature':
        predicates = (ObjectQuerySpec(zones=('library',),types_any=('creature',),
            excluded_supertypes=('legendary',)).to_dict(),)
    if not predicates:return None
    effect = {'op':REVEAL_UNTIL_OPERATION,'schema_version':1,'player':'$controller',
        'stop_count':count,'predicate_groups':[list(predicates)],'selection':'matching',
        'selected_destination':'hand','entry_tapped':False,
        'remainder_destination':'graveyard','remainder_order':'chosen'}
    tail = match['tail']
    reflexive = _REFLEXIVE_RESULT.fullmatch(tail) if allow_reflexive else None
    if reflexive is not None:
        effect['schema_version'] = REVEAL_UNTIL_REFLEXIVE_VERSION
        tail = reflexive['partition']
    if re.fullmatch(r'put all cards revealed this way into your hand\.',tail,re.I):
        effect['selection'] = 'all_revealed'
    else:
        result = _ONE_RESULT.fullmatch(tail)
        all_matching = re.fullmatch(r'Put the (?P<kind>.+?) cards revealed this way into your hand, '
            r'then put the rest of the revealed cards on the bottom of your library in any order\.',tail,re.I)
        if result is not None and count == 1:
            if result['destination'].casefold().startswith('onto'):
                effect.update(selected_destination='battlefield',entry_tapped=bool(result['tapped']))
            if result['rest'].casefold().startswith('on the bottom'):
                effect.update(remainder_destination='library_bottom',
                    remainder_order='random' if result['order'].casefold()=='a random' else 'chosen')
        elif all_matching is not None and all_matching['kind'].casefold() == kind:
            effect.update(remainder_destination='library_bottom',remainder_order='chosen')
        else:return None
    try:validate_reveal_until_selection(effect)
    except (TypeError,ValueError,KeyError):return None
    return f'reveal-until-library-selection-v{effect["schema_version"]}',(effect,),None,(REVEAL_UNTIL_MECHANIC,)


def reveal_suspension_entry_node(*, node_id, line, material_line, span,
                                 capability_registry, capability_profile, residuals):
    from ..rules.reveal_until_library_selection_shapes import (
        REVEAL_SUSPEND_DEPENDENCIES, REVEAL_SUSPEND_MECHANICS, reveal_suspension_effect,
    )
    from .gated_node import build_gated_triggered_node

    body = without_ability_word_label(" ".join(line.split()))
    if not body or body.casefold().replace("’", "'") != (
        "when this creature enters, reveal cards from the top of your library until you reveal a nonland card "
        "with mana value 3 or greater. exile that card with three time counters on it. "
        "if it doesn't have suspend, it gains suspend. put the rest of the revealed cards "
        "on the bottom of your library in a random order."
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, event="permanent.enter.self",
        template_id="entry-reveal-nonland-mana-value-three-suspend-v1",
        reason="The revealed stopping card requires a linked exile arrival and random library remainder",
        dependencies=REVEAL_SUSPEND_DEPENDENCIES, effects=(reveal_suspension_effect(),),
        mechanics=REVEAL_SUSPEND_MECHANICS, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
