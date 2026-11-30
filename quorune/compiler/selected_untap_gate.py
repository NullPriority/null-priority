from __future__ import annotations

from ..rules.selected_untap_price import WIN_CAPABILITY, selected_untap_win_node_capabilities
from .dependency_gate import DependencyGate, explicit_capabilities_gate


def selected_untap_win_gate(**scope):
    required = selected_untap_win_node_capabilities(scope["effects"], scope["target_schema"],
                                                    scope["mechanics"], scope["cost_schema"])
    if required is None:
        return None
    if not required or scope["active_zone"] != "battlefield":
        return DependencyGate(blockers=(f"capability:{WIN_CAPABILITY}",))
    return explicit_capabilities_gate(
        required, capability_registry=scope["capability_registry"], capability_profile=scope["capability_profile"],
    )
