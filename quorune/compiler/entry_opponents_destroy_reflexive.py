"""Exact self-entry ingress for an independently targeted paid reflexive result."""

from ..native_rules import native
native_entry_opponents_destroy_reflexive_body = native.native_entry_opponents_destroy_reflexive_body

from .per_player_target_sets import per_player_target_set_template
from .reflexive_payment_templates import reflexive_payment_template


BODY = "For each opponent, destroy up to one target creature or planeswalker that player controls."


def entry_opponents_destroy_result(binding, body):
    if ((binding.event.value, binding.active_zone) != ("permanent.enter.self", "battlefield")
            or binding.event_condition is not None or body != binding.body
            or not native_entry_opponents_destroy_reflexive_body(" ".join(body.split()))):
        return None
    child = per_player_target_set_template(BODY)
    if child is None:
        return None
    result = reflexive_payment_template(body, compile_effect=lambda _: child, bound_trigger=True)
    return (result, False) if result is not None else None
