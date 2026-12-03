"""Lower an exact ordered token result and its announced-X bonus clause."""

from . import regex_working_set as re
from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC
from ..rules.announced_x_token_bonus import TEMPLATE, token_bonus_effect, token_bonus_payload_dependencies


def announced_x_token_bonus_template(text):
    from .token_templates import fixed_token_creation_effect_template

    match = re.fullmatch(
        r"Create X (?P<first>[^.]+?)\. If X is (?P<minimum>[1-9][0-9]?) or more, "
        r"also create X (?P<bonus>[^.]+?)\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    definitions = tuple(re.sub(r"\btokens\b", "token", match[name], count=1, flags=re.I)
                        for name in ("first", "bonus"))
    if any(definition == match[name] for definition, name in zip(definitions, ("first", "bonus"), strict=True)):
        return None
    first, second = (fixed_token_creation_effect_template(f"Create one {definition}.")
                     for definition in definitions)
    if first is None or second is None:
        return None
    effect = token_bonus_effect(first.effect, second.effect, int(match["minimum"]))
    try:
        token_bonus_payload_dependencies(effect)
    except (TypeError, ValueError, KeyError):
        return None
    return TEMPLATE, (effect,), None, (RESOLUTION_CONDITION_MECHANIC,)
