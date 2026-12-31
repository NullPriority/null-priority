from __future__ import annotations

"""Compile the triggered half of fixed Graft through shared typed owners."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
)
from ..semantic_choices.graft import GRAFT_CAPABILITY, GRAFT_COVERAGE
from .gated_node import build_gated_triggered_node


def graft_lifecycle_node(*, node_id, line, span, capability_registry, capability_profile, residuals):
    condition = FixedPublicStateConditionSpec(FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
                                             amount=1, counter_name="+1/+1")
    return build_gated_triggered_node(
        node_id=f"{node_id}:lifecycle", line=line, span=span,
        dependencies=(GRAFT_CAPABILITY, "counter.placement.quantity_replacement",
            "trigger.condition.fixed_public_state"),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter",
        reason="Graft requires optional atomic current-counter movement",
        template_id="graft-fixed-counter-movement-v1",
        event_condition={"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "card", "op": "ne", "value": "$source.ref"},
            {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "eq", "value": True,
             "condition": condition.to_dict()}]},
        effects=({"op": "offer_graft_counter_movement", "player": "$controller",
            "from_ref": "$source", "from_identity": "$context.source_logical_object_id",
            "to_ref": "$context.card", "to_identity": "$context.graft_recipient_identity"},),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, GRAFT_COVERAGE, "intervening_condition"),
        mechanics=("graft", "cr-122-counters", "cr-603-handling-triggered-abilities"),
    )
