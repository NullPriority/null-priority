"""Host adapter for the native committed-target bounty compiler."""
from _quorune_rules_native import C10Bounty


def bounty_node(*, node_id, line, material_line, span, capability_registry,
                capability_profile, residuals):
    return C10Bounty.node(node_id, line, material_line, span, capability_registry,
                          capability_profile, residuals)
