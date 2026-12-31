"""Host adapter for native hybrid-combat trigger compilation."""
from ..native_rules import native
C10Neyith = native.C10Neyith


def hybrid_combat_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    return C10Neyith.node(True, node_id, line, material_line, span, capability_registry, capability_profile, residuals)
