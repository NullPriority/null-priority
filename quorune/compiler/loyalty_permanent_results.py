"""Lower the fixed loyalty creature form and ordered low-power control exchange."""

from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_MECHANIC, PermanentControlExchange
from ..replacement.immutable import thaw_value
from ..rules.loyalty_creature_overwrite import MECHANICS, TARGET, fixed_creature_overwrite_effect


def loyalty_permanent_result_template(text):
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
