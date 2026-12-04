"""Lower an own-entry stat modification and its same-turn creature-death trigger."""

from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.entry_death_shrink import CAPABILITY, DEPENDS_ON, MECHANICS, EntryDeathShrink
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_BODY = re.compile(
    r"When (?P<source>.+?) enters(?: the battlefield)?, each other creature gets "
    r"(?P<p>-[1-9][0-9]*)/(?P<t>-[1-9][0-9]*) until end of turn\. "
    r"Whenever a creature dies this turn, each creature other than (?P<excluded>.+?) gets "
    r"(?P=p)/(?P=t) until end of turn\.?",
    re.IGNORECASE,
)


def entry_death_shrink_node(*, node_id, line, material_line, span, card_name,
                             capability_registry, capability_profile, residuals):
    match = _BODY.fullmatch(material_line)
    if match is None:
        return None
    name = SourceReferenceSpec(card_name)
    if not all(word.casefold() == "this creature" or name.matches(word)
               for word in (match["source"], match["excluded"])):
        return None
    shrink = EntryDeathShrink(int(match["p"]), int(match["t"]))
    gate = explicit_capabilities_gate(
        (CAPABILITY, *DEPENDS_ON), capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Own-entry shrink needs fixed creature recipients and a repeating same-turn death trigger",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", lowerable=True, exact=not blocked,
        template_id="own-entry-repeating-creature-death-shrink-v1", effects=(shrink.effect("entry"),),
        mechanics=MECHANICS, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
