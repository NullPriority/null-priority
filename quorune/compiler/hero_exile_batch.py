"""Compile Hero of Bretagard's compound hand-or-controlled-battlefield exile batch trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.hero_exile_batch import (
    DEPENDENCIES,
    EVENT,
    MECHANIC,
    TEMPLATE,
    effect,
    event_condition,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_TEXT = (
    "whenever one or more cards are put into exile from your hand or a spell or ability "
    "you control exiles one or more permanents from the battlefield, put that many +1/+1 "
    "counters on this creature."
)


def hero_exile_batch_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.replace("’", "'").casefold().split())
    if normalized != _TEXT:
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (
        (append_residual(
            residuals,
            kind="dependency_contract",
            text=line,
            span=span,
            reason="Hero exile-batch trigger requires hand and controlled-battlefield exile attribution",
            blockers=gate.blockers,
        ),)
        if gate.blockers
        else ()
    )
    closure = gate.closure
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event=EVENT,
        event_condition=event_condition(),
        effects=(effect(),),
        target_schema=None,
        lowerable=True,
        exact=not blocked,
        template_id=TEMPLATE,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters", MECHANIC),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
