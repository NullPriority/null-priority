"""Bind two opponent events to a suspended card's own third ability."""

from .gated_node import build_gated_triggered_node
from ..rules.suspended_time_triggers import (
    CAST, GRAVEYARD, TEMPLATE, condition, coverage, dependencies, instruction,
)


_CLAUSES = {
    "whenever an opponent casts a spell, if this card is suspended, remove a time counter from it.": CAST,
    "whenever a card is put into an opponent's graveyard from anywhere, if this card is suspended, "
    "you may remove a time counter from this card.": GRAVEYARD,
}


def suspended_time_trigger_node(*, node_id, line, material_line, span, capability_registry,
                                capability_profile, residuals):
    event = _CLAUSES.get(" ".join(material_line.split()).replace("\u2019", "'").casefold())
    if event is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals, active_zone="exile",
        event=event, event_condition=condition(event), effects=(instruction(event),),
        template_id=TEMPLATE, runtime_coverage=coverage(event), dependencies=dependencies(event),
        mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters", "suspend"),
        capability_registry=capability_registry, capability_profile=capability_profile,
        reason="The suspended card requires its exact observer, current incarnation and time-counter removal",
    )
