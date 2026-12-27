"""Lower the complete keyword sentence under its exact scheduled trigger."""

from ..rules.combat_keyword_share import (
    CHOICE_KEYWORDS, CHOICE_TEMPLATE, CONDITION, UPKEEP_CONDITION, DIRECTED_KEYWORDS, MECHANIC, TEMPLATE,
    combat_keyword_choice, combat_keyword_share_effect,
)
from ..replacement.immutable import FrozenMap


_FIRST, *_MIDDLE, _LAST = (name.casefold() for name in DIRECTED_KEYWORDS)
_BODY = (
    f"creatures you control gain {_FIRST} until end of turn if a creature you control has {_FIRST}. "
    f"the same is true for {', '.join(_MIDDLE)}, and {_LAST}."
)
_CHOICE_BODY = (
    "choose first strike, vigilance, or lifelink. "
    "creatures you control gain that ability until end of turn."
)


def _combat_keyword_choice_template():
    from .continuous_templates import controlled_characteristic_until_end_of_turn_effect

    branches = {}
    mechanics = set()
    for keyword in CHOICE_KEYWORDS:
        result = controlled_characteristic_until_end_of_turn_effect(
            f"Creatures you control gain {keyword.casefold()} until end of turn."
        )
        if result is None:
            return None
        _, effects, dependencies = result
        branches[keyword] = list(effects)
        mechanics.update(dependencies)
    return CHOICE_TEMPLATE, (combat_keyword_choice(branches),), None, tuple(sorted(mechanics))


def combat_keyword_share_template(binding, body):
    if (body == binding.body and " ".join(body.split()).casefold() == (
            "creatures you control gain flying until end of turn if a creature you control has flying. "
            "the same is true for fear, first strike, double strike, landwalk, protection, trample, and vigilance.")
            and (binding.event.value, binding.variant, binding.active_zone) == ("step.begin", "each upkeep", "battlefield")
            and FrozenMap(binding.event_condition or {}) == UPKEEP_CONDITION):
        return TEMPLATE, (combat_keyword_share_effect(version=2),), None, (MECHANIC,)
    if (body != binding.body
            or (binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "each combat", "battlefield")
            or FrozenMap(binding.event_condition or {}) != CONDITION):
        return None
    normalized = " ".join(body.split()).casefold()
    if normalized == _CHOICE_BODY:
        return _combat_keyword_choice_template()
    if normalized == _BODY:
        return TEMPLATE, (combat_keyword_share_effect(),), None, (MECHANIC,)
    return None
