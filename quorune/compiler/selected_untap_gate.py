from __future__ import annotations

from ..rules.selected_untap_price import WIN_CAPABILITY, selected_untap_win_node_capabilities
from .capability_gate_helpers import gate_if_closed


def selected_untap_win_gate(**scope):
    required = selected_untap_win_node_capabilities(scope["effects"], scope["target_schema"],
                                                    scope["mechanics"], scope["cost_schema"])
    if required is None:
        return None
    return gate_if_closed(
        required,
        fallback_blocker=f"capability:{WIN_CAPABILITY}",
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
        allowed=scope["active_zone"] == "battlefield",
    )
