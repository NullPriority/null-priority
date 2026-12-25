from __future__ import annotations

from typing import Any, Collection

from ..semantics import SemanticProgram
from ..keyword_counters import keyword_counter_mechanic
from ..rules.counter_capability_shapes import fixed_counter_placement_group_node_capabilities
from ..rules.counter_removal_capabilities import (
    all_counter_removal_node_capabilities,
    fixed_counter_removal_node_capabilities,
)
from ..rules.node_capability_shapes import (
    fixed_counter_placement_batch_node_capabilities,
    fixed_counter_placement_node_capabilities,
    fixed_self_counter_keyword_action_node_capabilities,
    fixed_bolster_node_capabilities,
    fixed_amass_node_capabilities,
)


def _node_capabilities_close_program(
    program: SemanticProgram,
    resolver: Any,
    allowed_mechanics: Collection[str | None] | None = None,
) -> bool:
    mechanic_ids = (
        program.coverage
        if allowed_mechanics is None
        else (
            value
            for value in program.coverage
            if value in allowed_mechanics
        )
    )
    required = set(
        resolver(
            effects=program.effects,
            target_schema=program.target_schema,
            mechanic_ids=mechanic_ids,
        )
    )
    return bool(required) and required.issubset(
        program.capability_dependencies
    )


def _is_closed_fixed_counter_placement_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed permanent-counter effect family."""

    keyword = (
        keyword_counter_mechanic(program.effects[0].get('counter'))
        if len(program.effects) == 1 else None
    )
    from ..rules.aggregated_arrival_counters import MATCHED_ARRIVAL_MECHANIC
    placement_mechanics = {
        'cr-122-counters', 'cr-115-targets', 'named-counter-doubling',
        'fixed-entry-event-object-counter', 'fixed-public-event-source-counter',
        'fixed-public-event-target-counter', MATCHED_ARRIVAL_MECHANIC, keyword,
    }
    return _node_capabilities_close_program(
        program,
        fixed_counter_placement_node_capabilities,
        allowed_mechanics=placement_mechanics,
    )


def _is_closed_fixed_counter_removal_program(
    program: SemanticProgram,
) -> bool:
    """Recognize only the reviewed fixed permanent-counter removal family."""

    return _node_capabilities_close_program(
        program,
        fixed_counter_removal_node_capabilities,
        allowed_mechanics={"cr-122-counters", "cr-115-targets"},
    )


def _is_closed_all_counter_removal_program(
    program: SemanticProgram,
) -> bool:
    """Recognize reviewed all-counter removal and its exact global token result."""

    return _node_capabilities_close_program(
        program,
        all_counter_removal_node_capabilities,
        allowed_mechanics={
            "cr-122-counters",
            "cr-115-targets",
            "fixed-public-zone-move",
            "fixed-public-zone-move-set",
        },
    )


def _is_closed_fixed_counter_placement_batch_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one reviewed fixed multi-kind counter batch."""

    return _node_capabilities_close_program(
        program,
        fixed_counter_placement_batch_node_capabilities,
    )


def _is_closed_fixed_counter_placement_group_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one reviewed fixed same-kind multi-subject placement."""

    return _node_capabilities_close_program(
        program,
        fixed_counter_placement_group_node_capabilities,
    )


def _is_closed_fixed_self_counter_keyword_action_program(
    program: SemanticProgram,
) -> bool:
    """Recognize one capability-closed fixed self-counter keyword action."""

    return _node_capabilities_close_program(
        program,
        fixed_self_counter_keyword_action_node_capabilities,
    )


def _is_closed_fixed_bolster_program(program: SemanticProgram) -> bool:
    """Recognize one capability-closed fixed positive Bolster action."""

    return _node_capabilities_close_program(
        program,
        fixed_bolster_node_capabilities,
    )


def _is_closed_fixed_amass_program(program: SemanticProgram) -> bool:
    """Recognize one capability-closed fixed positive Amass action."""

    return _node_capabilities_close_program(
        program,
        fixed_amass_node_capabilities,
    )
