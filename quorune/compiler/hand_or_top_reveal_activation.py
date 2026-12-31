"""Lower the closed paid hand-or-library-top instruction through the existing activation owners."""

from ..rules.hand_or_top_reveal import (
    CAPABILITY, MECHANIC, TEXT, exact_reveal_activation, exact_reveal_effect, exact_reveal_price, reveal_effect,
)
from .activated_costs import activated_ability_cost
from .capability_gate_helpers import gate_if_closed


def hand_or_top_reveal_activation(ability, text, *, public_timing):
    if (text == TEXT and exact_reveal_activation(ability)
            and exact_reveal_price(activated_ability_cost(ability, public_timing=public_timing))):
        return "paid-hand-or-library-top-creature-entry-v1", (reveal_effect(),), None, (MECHANIC,)
    return None


def hand_or_top_reveal_gate(**scope):
    if MECHANIC not in scope["mechanics"]:
        return None
    effects = scope["effects"]
    return gate_if_closed(
        (CAPABILITY,),
        fallback_blocker=f"capability:{CAPABILITY}",
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
        allowed=(
            scope["active_zone"] == "battlefield"
            and scope["target_schema"] is None
            and len(effects) == 1
            and exact_reveal_effect(effects[0])
            and exact_reveal_price(scope["cost_schema"])
        ),
    )
