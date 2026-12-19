"""Select the single card movement belonging to a paid special action."""

from collections.abc import Mapping
from typing import Any

from ..errors import GameRuleError
from ..mana_mode_effects import mana_result_event_belongs_to_payment


def special_action_zone_selections(
    response: Mapping[str, Any], *, card_ref: str,
) -> tuple[str, ...]:
    """Partition previously authorized mana choices before spending anything.

    Continuation replay binds the event to its original batch and payer. Only
    the movement of the announced card may be forwarded to the zone owner.
    """
    journal = response.get("_mana_replacement_selections", {})
    if not isinstance(journal, Mapping):
        raise GameRuleError("Special action replacement journal is malformed")
    payment = response.get("_mana_payment_id")
    selected = None
    for event_id, choices in journal.items():
        if type(event_id) is not str or not isinstance(choices, (list, tuple)) or not choices:
            raise GameRuleError("Special action replacement selections are malformed")
        if type(payment) is str and payment and mana_result_event_belongs_to_payment(event_id, payment):
            continue
        # Card references can contain colons. Split the event prefix only.
        fields = event_id.split(":", 3)
        if (
            len(fields) != 4 or fields[0] != "zone.change" or fields[3] != card_ref
            or any(
                not n.isascii() or not n.isdecimal() or (len(n) > 1 and n.startswith("0"))
                for n in fields[1:3]
            )
        ):
            raise GameRuleError("Special action replacement journal has an unrelated event")
        if any(type(choice) is not str or not choice for choice in choices):
            raise GameRuleError("Special action movement replacement requires effect ids")
        if selected is not None:
            raise GameRuleError("Special action replacement journal is ambiguous")
        selected = tuple(choices)
    return selected or ()
