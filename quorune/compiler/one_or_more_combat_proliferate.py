"""Lower one ordinary Proliferate from an entire controlled combat damage batch."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.one_or_more_combat_proliferate import DEPENDENCIES, TEMPLATE, condition, effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def one_or_more_combat_proliferate_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_one_or_more_combat_proliferate(" ".join(material_line.casefold().split())):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Grouped combat damage requires the exact damage step and ordinary Proliferate", blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt", event_condition=condition(), effects=(effect(),),
        exact=not blocked, lowerable=True, residual_ids=blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"),
        mechanics=("cr-603-handling-triggered-abilities", "proliferate"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
