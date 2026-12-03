"""Lower the fixed loyalty creature form and ordered low-power control exchange."""

from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_MECHANIC, PermanentControlExchange
from ..replacement.immutable import thaw_value
from ..rules.loyalty_creature_overwrite import MECHANICS, TARGET, fixed_creature_overwrite_effect
from . import regex_working_set as re
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_PRIVATE_TOP_CAST = re.compile(
    rf"Look at the top (?P<count>{FIXED_COUNT_PATTERN}) cards? of your library(?:, (?:then )?|\. )"
    r"exile one(?: of (?:them|those cards))? face down(?:\. |, then | and )"
    r"put the rest on the bottom of your library in any order\. "
    r"(?:For as long as (?:it|that card) remains exiled, you may (?:look at (?:it|that card) and (?:you may )?)?cast (?:it|that card) "
    r"|You may cast (?:it|that card) for as long as (?:it|that card) remains exiled )"
    r"if it(?: is|['’]s) a creature (?:card|spell)\.",
    re.IGNORECASE,
)


def loyalty_private_top_cast_template(text):
    from ..rules.loyalty_private_top_cast import MECHANIC, TEMPLATE, selection_effect

    match = _PRIVATE_TOP_CAST.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    try:
        effect = selection_effect(fixed_number(match["count"]))
    except ValueError:
        return None
    return TEMPLATE, (effect,), None, (MECHANIC, "fixed-library-selection")


def loyalty_permanent_result_template(text):
    if private_cast := loyalty_private_top_cast_template(text):
        return private_cast
    body = " ".join(text.casefold().split())
    if body == (
        "target artifact or creature loses all abilities and becomes a green elk creature "
        "with base power and toughness 3/3."
    ):
        return ("loyalty-indefinite-creature-overwrite-v1", (fixed_creature_overwrite_effect(),),
                thaw_value(TARGET), MECHANICS)
    if body == (
        "exchange control of target artifact or creature you control and target creature "
        "an opponent controls with power 3 or less."
    ):
        scope = PermanentControlExchange.OWN_ARTIFACT_OR_CREATURE_FOR_SMALL_OPPONENT_CREATURE
        mechanics = (PERMANENT_CONTROL_EXCHANGE_MECHANIC, "cr-115-targets", "cr-611-continuous-effects")
        return f"fixed-permanent-control-exchange-{scope.value}-v1", (scope.to_effect(),), scope.target_schema(), mechanics
    return None
