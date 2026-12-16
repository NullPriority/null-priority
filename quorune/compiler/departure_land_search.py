"""Whole departure trigger for a chosen opponent's current land surplus."""
from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.source_references import SourceReferenceSpec
from ..semantic_choices.land_surplus import DEPS, EFFECT
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, append_residual


def departure_search_node(*, node_id, line, material_line, span, card_name,
                          capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"When (?P<source>.+?) leaves the battlefield, choose an opponent who controls more lands than you\. "
        r"Search your library for a number of Plains cards equal to the difference, reveal those cards, "
        r"put one of them onto the battlefield tapped and the rest into your hand, then shuffle\.",
        material_line, re.I)
    if match is None or (match["source"].casefold() != "this creature"
                         and not SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    mechanics = ("cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change")
    effects = (dict(EFFECT),)
    gate = dependency_gate(mechanics=mechanics, effects=effects, target_schema=None,
        trusted_mechanics=frozenset(), capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=DEPS)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Departure search requires land comparison and ordered placement",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.leave.self", effects=effects,
        lowerable=True, exact=not blocked, template_id="departure-land-surplus-search-v1",
        residual_ids=blocked, mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
