"""Host adapter for the native committed-target bounty compiler."""
from ..native_rules import native
C10Bounty = native.C10Bounty


def bounty_node(*, node_id, line, material_line, span, capability_registry,
                capability_profile, residuals):
    return C10Bounty.node(node_id, line, material_line, span, capability_registry,
                          capability_profile, residuals)
