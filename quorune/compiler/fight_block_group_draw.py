"""Host adapter for native grouped-combat trigger compilation."""
from _quorune_rules_native import C10Neyith


def fight_block_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    return C10Neyith.node(False, node_id, line, material_line, span, capability_registry, capability_profile, residuals)
