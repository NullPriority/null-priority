"""Lower the first three results of one token-entry ability."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.token_entry_resolution_ordinal import CONDITION, DEPENDENCIES, TEMPLATE, instruction
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_CLAUSE = (
    "whenever a token you control enters, you gain 1 life if this is the first time this ability has resolved this turn. "
    "if it's the second time, draw a card. if it's the third time, put a +1/+1 counter on each creature you control."
)


def token_entry_ordinal_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().replace("’", "'").split()) != _CLAUSE:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Token entry requires its committed ability-resolution ordinal and three fixed results",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter", event_condition=CONDITION, effects=(instruction(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities",), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
