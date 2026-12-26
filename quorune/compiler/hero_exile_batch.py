"""Compile Hero of Bretagard's compound hand-or-controlled-battlefield exile batch trigger."""

from ..rules.hero_exile_batch import (
    DEPENDENCIES,
    EVENT,
    MECHANIC,
    TEMPLATE,
    effect,
    event_condition,
)
from .gated_node import build_gated_triggered_node


_TEXT = (
    "whenever one or more cards are put into exile from your hand or a spell or ability "
    "you control exiles one or more permanents from the battlefield, put that many +1/+1 "
    "counters on this creature."
)


def hero_exile_batch_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.replace("’", "'").casefold().split())
    if normalized != _TEXT:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=EVENT,
        reason="Hero exile-batch trigger requires hand and controlled-battlefield exile attribution",
        template_id=TEMPLATE,
        effects=(effect(),),
        event_condition=event_condition(),
        target_schema=None,
        mechanics=("cr-603-handling-triggered-abilities", "cr-122-counters", MECHANIC),
    )
