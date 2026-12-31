"""Lower one closed activated result with independent commander type riders."""

from ..replacement.immutable import thaw_value
from ..rules.commander_entry_counter_riders import CAPABILITY, INSTRUCTION, MECHANIC, TARGET, node_capabilities
from .activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
from .capability_gate_helpers import mechanic_activation_gate
from . import regex_working_set as re


_RESULT = re.compile(
    r"choose target commander that entered (?:the battlefield )?this turn\. "
    r"put a \+1/\+1 counter on it if it(?:'s| is) a creature and a loyalty counter on it "
    r"if it(?:'s| is) a planeswalker\.",
)


def commander_entry_counter_activation(ability, text, *, public_timing):
    body = " ".join(text.casefold().replace("’", "'").split())
    if (
        _RESULT.fullmatch(body) is None
        or public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
        or ability.activation_conditions or ability.sorcery_speed
        or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))
    ):
        return None
    return ("commander-entry-counter-riders-v1", (thaw_value(INSTRUCTION),), thaw_value(TARGET),
            (MECHANIC, "cr-115-targets", "cr-122-counters"))


def commander_entry_counter_activation_gate(**scope):
    return mechanic_activation_gate(
        scope, mechanic=MECHANIC, capability_fn=node_capabilities, fallback_capability=CAPABILITY,
    )
