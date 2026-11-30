"""Lower the fixed twelfth-hour threshold only from its complete printed clause."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..counter_transition_model import COUNTER_TRANSITION_EVENT
from ..rules.counter_threshold_reset import DEPENDENCIES, MECHANIC, hour_threshold_condition, hour_threshold_effects
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_SOURCE = (
    "when the twelfth hour counter is put on this artifact, shuffle your hand and graveyard "
    "into your library, then draw seven cards. exile this artifact."
)


def counter_threshold_reset_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()) != _SOURCE:
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Counter threshold reset requires the committed crossing and complete ordered effects",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=COUNTER_TRANSITION_EVENT, lowerable=True, exact=not blocked,
        template_id="source-counter-threshold-hand-graveyard-reset-v1",
        event_condition=hour_threshold_condition(), effects=hour_threshold_effects(),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", MECHANIC),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
