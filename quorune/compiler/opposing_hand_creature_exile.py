"""Compile one source-bound reveal and an opposing-hand choice."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.opposing_hand_creature_exile import DEPENDENCIES, TEMPLATE, opposing_hand_exile_effect
from ..rules.source_references import SourceReferenceSpec
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_CLAUSE = re.compile(
    r"When (?P<source>.+?) enters, each opponent reveals their hand\. "
    r"For each opponent, exile a creature card they revealed this way until (?P<departure>.+?) leaves the battlefield\.",
    re.I,
)


def opposing_hand_creature_exile_node(*, node_id, line, material_line, span, card_name,
                                      capability_registry, capability_profile, residuals):
    match = _CLAUSE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    source = SourceReferenceSpec(card_name)
    if not all(match[key].casefold() == "this creature" or source.matches(match[key]) for key in ("source", "departure")):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Opposing hand exile requires an original source duration and one revealed creature per opponent",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        event="permanent.enter.self", active_zone="battlefield", lowerable=True, exact=not blocked,
        template_id=TEMPLATE, effects=(opposing_hand_exile_effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "exile"), residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
