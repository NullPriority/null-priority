"""Complete results with one independently bound public query player."""
from dataclasses import replace
from . import regex_working_set as re
from .fixed_numbers import FIXED_COUNT_PATTERN,fixed_number
from .query_characteristic_templates import query_characteristic_quantity
from ..query_effect_amount_model import PublicQueryAmountSpec,PublicQueryAmountError
from ..target_player_query_amount_model import (
    TARGET_PLAYER_QUERY_AMOUNT_MECHANIC, TargetPlayerQueryAmountSpec, target_player_creature_count_amount,
)

_COLORS={'white':'W','blue':'U','black':'B','red':'R','green':'G'}
_COLOR=r'(?:white|blue|black|red|green)'


def _quantity(subject,source_name):
    union=re.fullmatch(rf'(?P<first>{_COLOR}) and/or (?P<second>{_COLOR}) (?P<objects>creatures?|permanents?)',subject,re.I)
    if union:
        base=query_characteristic_quantity(union['objects']+' you control',source_name=source_name)
        if base is None:return None
        colors=tuple(sorted({_COLORS[union['first'].casefold()],_COLORS[union['second'].casefold()]}))
        return replace(base,query=replace(base.query,colors_any=colors))
    return query_characteristic_quantity(subject+' you control',source_name=source_name)


def target_player_creature_count_tokens(text, *, compile_fixed):
    match = re.fullmatch(
        r"Create a number of (?P<definition>.+? creature tokens) equal to the number "
        r"of creatures target player controls\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    template, effects, schema, mechanics = compile_fixed(f"Create two {match['definition']}.")
    if template is None or len(effects) != 1 or schema is not None:
        return None
    effect, = effects
    if effect.get("op") != "create_token" or effect.get("quantity") != 2:
        return None
    effect = {**effect, "quantity": target_player_creature_count_amount().to_dict()}
    target = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
    return ("target-player-creature-count-tokens-v1", (effect,), target,
            (TARGET_PLAYER_QUERY_AMOUNT_MECHANIC, "cr-115-targets", *mechanics))


def target_player_query_amount_template(text,*,compile_fixed,source_name):
    if tokens := target_player_creature_count_tokens(text, compile_fixed=compile_fixed):
        return tokens
    body=re.sub(r'^Domain\s*[—-]\s*','',text.strip(),flags=re.I)
    opponent=re.fullmatch(rf'(?P<result>Draw a card|You gain (?P<n>{FIXED_COUNT_PATTERN}) life) for each (?P<objects>.+?) target opponent controls\.',body,re.I)
    recipient=re.fullmatch(r'Target player draws a card for each (?P<objects>.+?) they control\.',body,re.I)
    match=opponent or recipient
    if match is None:return None
    coefficient=fixed_number(opponent['n']) if opponent and opponent['n'] is not None else 1
    if coefficient<=0:return None
    quantity=_quantity(match['objects'],source_name)
    if quantity is None:return None
    try:amount=TargetPlayerQueryAmountSpec(PublicQueryAmountSpec(quantity,coefficient))
    except (ValueError,TypeError):return None
    fixed=('You gain 1 life.' if opponent and opponent['n'] is not None else 'Draw a card.') if opponent else 'Target player draws a card.'
    compiled=compile_fixed(fixed)
    if compiled[0] is None or len(compiled[1])!=1:return None
    effect=dict(compiled[1][0]);slot='count' if effect.get('op')=='draw' else 'delta'
    if effect.get(slot)!=1:return None
    effect[slot]=amount.to_dict()
    schema={'zones':['player'],'categories':['player'],'player_relation':'opponent' if opponent else 'any','count':1}
    mechanics=tuple(dict.fromkeys((TARGET_PLAYER_QUERY_AMOUNT_MECHANIC,'cr-115-targets',*compiled[3])))
    return 'target-player-public-query-result-v1',(effect,),schema,mechanics
