"""Lower an own-entry stat modification and its same-turn creature-death trigger."""

from . import regex_working_set as re
from ..rules.entry_death_shrink import CAPABILITY, DEPENDS_ON, MECHANICS, EntryDeathShrink
from ..rules.source_references import SourceReferenceSpec
from .gated_node import build_gated_triggered_node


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
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=(CAPABILITY, *DEPENDS_ON),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="permanent.enter.self",
        reason="Own-entry shrink needs fixed creature recipients and a repeating same-turn death trigger",
        template_id="own-entry-repeating-creature-death-shrink-v1",
        effects=(shrink.effect("entry"),),
        mechanics=MECHANICS,
    )
