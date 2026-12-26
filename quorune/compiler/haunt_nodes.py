"""Compile a permanent's Haunt and its linked entry and death modes together."""

from dataclasses import replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import haunt
from .gated_node import build_gated_triggered_node
from .ir_model import SourceSpan


_LINKED_MODES = (
    "When this creature enters or the creature it haunts dies, choose one —",
    "• Creatures you control get +1/+1 until end of turn.",
    "• Creatures you don't control get -1/-1 until end of turn.",
)


def add_haunt_context_nodes(
    blocks, rows, *, type_line, face_id, oracle_text, capability_registry, capability_profile,
):
    """Leave other keyword forms and incomplete modal bodies to the residual owner."""
    if (len(rows) != 4 or blocks.nodes or blocks.consumed_rows
            or not haunt.parse_haunt_line(rows[0][1])
            or haunt.haunt_trigger_kind(type_line) != "permanent_dies"
            or "creature" not in type_line.partition("—")[0].casefold().split()
            or tuple(row[1] for row in rows[1:]) != _LINKED_MODES):
        return blocks
    nodes = {}

    def trigger(index, node_id, span, **fields):
        residuals = []
        node = build_gated_triggered_node(
            node_id=node_id, line=oracle_text[span.start:span.end], span=span, residuals=residuals,
            capability_registry=capability_registry, capability_profile=capability_profile,
            reason="Haunt requires its committed exile link and the original entry and departure modes",
            **fields,
        )
        nodes[index] = ((node,), tuple(residuals))

    trigger(
        0, f"{face_id}:n1", rows[0][2], event=haunt.HAUNT_EVENT,
        template_id=haunt.HAUNT_TEMPLATE, effects=(haunt.haunt_effect(),),
        target_schema=haunt.haunt_target_schema(), dependencies=haunt.HAUNT_DEPENDENCIES,
        mechanics=("haunt", "cr-115-targets", "cr-603-handling-triggered-abilities"),
    )
    # Both active zones implement the same printed paragraph. Separate row slots
    # preserve independent capability residuals without inventing a source line.
    span = SourceSpan(rows[1][2].start, rows[-1][2].end, rows[1][2].line)
    for index, zone in enumerate(("battlefield", "exile"), 1):
        entry = zone == "battlefield"
        trigger(
            index, f"{face_id}:n2:active-zone:{zone}", span,
            active_zone=zone, event="permanent.enter.self" if entry else "permanent.graveyard",
            event_condition=None if entry else haunt.haunted_departure_condition(),
            template_id=haunt.HAUNT_MODES_TEMPLATE, target_schema=haunt.haunt_modes(),
            dependencies=haunt.haunt_mode_dependencies(),
            mechanics=("fixed-nonrepeating-modal", "cr-611-continuous-effects",
                       "cr-603-handling-triggered-abilities"),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if entry else (haunt.EXILE_LINK_COVERAGE,),
        )
    return replace(blocks, nodes=nodes, consumed_rows=frozenset({3}))
