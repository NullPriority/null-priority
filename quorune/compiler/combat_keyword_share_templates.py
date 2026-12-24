"""Lower the complete keyword sentence under its exact scheduled trigger."""

from ..rules.combat_keyword_share import (
    CONDITION, UPKEEP_CONDITION, DIRECTED_KEYWORDS, MECHANIC, TEMPLATE, combat_keyword_share_effect,
)
from ..replacement.immutable import FrozenMap


_FIRST, *_MIDDLE, _LAST = (name.casefold() for name in DIRECTED_KEYWORDS)
_BODY = (
    f"creatures you control gain {_FIRST} until end of turn if a creature you control has {_FIRST}. "
    f"the same is true for {', '.join(_MIDDLE)}, and {_LAST}."
)


def combat_keyword_share_template(binding, body):
    if (body == binding.body and " ".join(body.split()).casefold() == (
            "creatures you control gain flying until end of turn if a creature you control has flying. "
            "the same is true for fear, first strike, double strike, landwalk, protection, trample, and vigilance.")
            and (binding.event.value, binding.variant, binding.active_zone) == ("step.begin", "each upkeep", "battlefield")
            and FrozenMap(binding.event_condition or {}) == UPKEEP_CONDITION):
        return TEMPLATE, (combat_keyword_share_effect(version=2),), None, (MECHANIC,)
    if (body != binding.body or " ".join(body.split()).casefold() != _BODY
            or (binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "each combat", "battlefield")
            or FrozenMap(binding.event_condition or {}) != CONDITION):
        return None
    return TEMPLATE, (combat_keyword_share_effect(),), None, (MECHANIC,)
