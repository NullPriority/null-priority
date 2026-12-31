from __future__ import annotations

"""Complete mandatory whole-hand discard instructions and fixed draw tails."""

from . import regex_working_set as re
from copy import deepcopy
from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_OPERATION,WHOLE_HAND_DISCARD_MECHANIC
from .draw_templates import fixed_draw_effect_template
from .descriptor_template_common import player_target_schema


def optional_whole_hand_redraw_template(text, *, source_name=""):
    from ..native_rules import native
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.optional_whole_hand_redraw import (
        MECHANIC, TARGET_DAMAGE_REDRAW_TEMPLATE, optional_whole_hand_redraw_effect,
        target_damage_redraw_effect, target_damage_redraw_target_schema,
    )

    if native.native_optional_target_damage_redraw_text(text):
        return (TARGET_DAMAGE_REDRAW_TEMPLATE, (target_damage_redraw_effect(),),
                target_damage_redraw_target_schema(), (MECHANIC, "cr-115-targets"))
    if source_name and (subject := native.DamageEventBindings.optional_hand_redraw_damage_source(" ".join(text.split()))):
        if SourceReferenceSpec(source_name).matches(subject):
            return ("optional-table-redraw-then-damage-v3", (optional_whole_hand_redraw_effect(5, damage=True),),
                    None, (MECHANIC,))
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number

    match = re.fullmatch(rf"Each player may discard their hand and draw (?P<count>{FIXED_COUNT_PATTERN}) cards?\.",
                         " ".join(text.split()), re.I)
    if match is None:
        return None
    count = fixed_number(match["count"])
    if count < 1 or (count == 1) != text.strip().casefold().endswith(" card."):
        return None
    return ("optional-table-whole-hand-redraw-v1", (optional_whole_hand_redraw_effect(count),), None, (MECHANIC,))


def ordered_opponents_whole_hand_discard_template(text):
    from ..discard_result_model import DISCARD_RESULT_MECHANIC, ordered_opponents_discard_effect

    plain = whole_hand_discard_effect_template(text)
    if plain is None or plain[2] is not None or plain[1][0].get("players") != "opponents":
        return None
    return ("ordered-opponents-whole-hand-discard-v7", (ordered_opponents_discard_effect(),),
            None, (DISCARD_RESULT_MECHANIC,))


def whole_hand_discard_effect_template(text):
    body=' '.join(text.strip().split())
    match=re.fullmatch(r'(?:(?P<subject>Each player|Each opponent|Target player|Target opponent|You) )?'
        r'discards? (?P<hand>their|your)(?: entire)? hands?\.',body,re.I)
    if match is None:
        return None
    subject=(match['subject'] or 'You').casefold()
    if (subject=='you')!=(match['hand'].casefold()=='your'):
        return None
    players={'you':['$controller'],'each player':'all','each opponent':'opponents'}.get(subject,['$target.0'])
    targeted=subject.startswith('target')
    schema=player_target_schema('opponent' if subject=='target opponent' else 'any') if targeted else None
    return ('whole-hand-discard-v1',({'op':WHOLE_HAND_DISCARD_OPERATION,'actor':'$controller','players':players},),schema,
        (WHOLE_HAND_DISCARD_MECHANIC,'cr-402-hand',*(('cr-115-targets',) if targeted else ())))


def whole_hand_discard_draw_sequence_template(text):
    redraw = re.fullmatch(
        r"(?P<hand>Discard your hand\.) (?P<draw>Draw \w+ (?P<draw_noun>cards?)), then "
        r"(?P<random>discard \w+ (?P<discard_noun>cards?) at random\.)", text.strip(), re.I,
    )
    if redraw:
        from ..random_discard import random_discard_effect_template

        hand = whole_hand_discard_effect_template(redraw["hand"])
        draw = fixed_draw_effect_template(redraw["draw"])
        random_discard = random_discard_effect_template(redraw["random"])
        if not hand or not draw or not random_discard:
            return None
        for instruction, noun in ((draw, "draw_noun"), (random_discard, "discard_noun")):
            count = instruction[1][0]["count"]
            if count < 1 or (count == 1) != (redraw[noun].casefold() == "card"):
                return None
        mechanics = ("closed-effect-program", *hand[3], *draw[3], *random_discard[3])
        return ("whole-hand-redraw-random-discard-v1", (*hand[1], *draw[1], *random_discard[1]),
                None, tuple(dict.fromkeys(mechanics)))

    match=re.fullmatch(r'(?P<discard>(?:(?:Each player|Each opponent|Target player|Target opponent|You) )?'
        r'discards? (?:their|your)(?: entire)? hands?)(?:, then| and|\. Then) (?P<draw>draws? .+)\.',text.strip(),re.I)
    if match is None:
        return None
    discard=whole_hand_discard_effect_template(match['discard']+'.')
    if discard is None:
        return None
    players=discard[1][0]['players'];draw_text=match['draw']+'.'
    if players=='all':draw_text='Each player '+draw_text.lower()
    elif players==['$controller']:draw_text=re.sub(r'^draws\b','Draw',draw_text,flags=re.I)
    else:return None
    draw=fixed_draw_effect_template(draw_text)
    if draw is None or draw[2] is not None or len(draw[1])!=1 or draw[1][0]['op'] not in {'draw','draw_each_player'}:
        return None
    return ('whole-hand-discard-fixed-draw-sequence-v1',(*discard[1],*draw[1]),None,
        tuple(dict.fromkeys(('closed-effect-program',*discard[3],*draw[3]))))


def whole_hand_discard_public_draw_sequence(text,*,source_name):
    match=re.fullmatch(r'(?P<discard>(?:You )?discard your(?: entire)? hand)(?:, then|\. Then) (?P<draw>draw .+)\.',text.strip(),re.I)
    if match is None:
        return None
    discard=whole_hand_discard_effect_template(match['discard']+'.')
    from .public_query_effect_amounts import public_query_effect_amount_template
    from .scalar_effect_amounts import scalar_effect_amount_template
    from .declared_effect_amounts import declared_effect_amount_template
    def fixed(body):return fixed_draw_effect_template(body) or (None,(),None,())
    tail=match['draw']+'.'
    draw=public_query_effect_amount_template(tail,source_name=source_name,compile_fixed=fixed) or scalar_effect_amount_template(
        tail,source_name=source_name,compile_fixed=fixed) or declared_effect_amount_template(tail,source_name=source_name,compile_fixed=fixed)
    if discard is None or draw is None or len(draw[1])!=1 or draw[1][0].get('op')!='draw' or draw[2] is not None:
        return None
    return ('whole-hand-discard-public-draw-sequence-v1',(*discard[1],*deepcopy(draw[1])),None,
        tuple(dict.fromkeys(('closed-effect-program',*discard[3],*draw[3]))))
