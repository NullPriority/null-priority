"""Lower the complete optional noncombat damage impulse-access trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.event_player_result_shapes import noncombat_opponent_draw_condition
from ..rules.noncombat_damage_impulse import DEPENDENCIES, TEMPLATE, effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def noncombat_damage_impulse_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if not native.matches_noncombat_opponent_damage_impulse(" ".join(material_line.casefold().split())):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Noncombat impulse access needs its complete original damage occurrence",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="damage.dealt", event_condition=noncombat_opponent_draw_condition(), effects=(effect(),),
        exact=not blocked, lowerable=True, residual_ids=blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "fixed-optional-effect-choice", "fixed-impulse-access"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
