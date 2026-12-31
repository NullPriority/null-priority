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
_LINKED_TRIGGER_PREFIX = "When this creature enters or the creature it haunts dies, "


def _add_linked_effect_haunt_nodes(
    blocks, rows, *, card_name, face_id, oracle_text, capability_registry, capability_profile,
    effect_template=None,
):
    if not card_name:
        return blocks
    haunt_rows = [index for index, row in enumerate(rows) if haunt.parse_haunt_line(row[1])]
    trigger_rows = [
        index for index, row in enumerate(rows)
        if row[1].startswith(_LINKED_TRIGGER_PREFIX)
    ]
    if len(haunt_rows) != 1 or len(trigger_rows) != 1:
        return blocks
    haunt_index, trigger_index = haunt_rows[0], trigger_rows[0]
    if haunt_index >= trigger_index:
        return blocks
    body = rows[trigger_index][1][len(_LINKED_TRIGGER_PREFIX):].strip()
    if not body:
        return blocks
    from ..rules.capabilities import capability_dependencies_for_node
    from .resolution_effect_templates import typed_resolution_effect_template

    effect_text = body[0].upper() + body[1:]
    compiled = typed_resolution_effect_template(
        effect_text, card_name=card_name, source_is_permanent=True,
    )
    if compiled is None and effect_template is not None:
        candidate = effect_template(effect_text, card_name=card_name)
        if candidate is not None and candidate[0] is not None:
            compiled = candidate
    if compiled is None:
        return blocks
    _, effects, target_schema, mechanics = compiled
    leaf_deps = capability_dependencies_for_node(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if not leaf_deps:
        return blocks
    dependencies = tuple(sorted({
        *leaf_deps,
        "trigger.effect.fixed_event",
        "trigger.event.normalized_zone_change",
        "trigger.placement.apnap",
    }))
    nodes = {}
    haunt_residuals = []
    haunt_span = rows[haunt_index][2]
    haunt_node = build_gated_triggered_node(
        node_id=f"{face_id}:n{haunt_index + 1}", line=oracle_text[haunt_span.start:haunt_span.end],
        span=haunt_span, residuals=haunt_residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        reason="Haunt requires its committed exile link and the original entry and departure effect",
        event=haunt.HAUNT_EVENT, template_id=haunt.HAUNT_TEMPLATE,
        effects=(haunt.haunt_effect(),), target_schema=haunt.haunt_target_schema(),
        dependencies=haunt.HAUNT_DEPENDENCIES,
        mechanics=("haunt", "cr-115-targets", "cr-603-handling-triggered-abilities"),
    )
    nodes[haunt_index] = ((haunt_node,), tuple(haunt_residuals))
    span = rows[trigger_index][2]
    pair_nodes = []
    pair_residuals = []
    for zone in ("battlefield", "exile"):
        entry = zone == "battlefield"
        node = build_gated_triggered_node(
            node_id=f"{face_id}:n{trigger_index + 1}:active-zone:{zone}",
            line=oracle_text[span.start:span.end], span=span, residuals=pair_residuals,
            capability_registry=capability_registry, capability_profile=capability_profile,
            reason="Haunt requires its committed exile link and the original entry and departure effect",
            active_zone=zone,
            event="permanent.enter.self" if entry else "permanent.graveyard",
            event_condition=None if entry else haunt.haunted_departure_condition(),
            template_id=haunt.HAUNT_EFFECT_TEMPLATE,
            effects=effects, target_schema=target_schema,
            dependencies=dependencies,
            mechanics=tuple(dict.fromkeys((*mechanics, "cr-603-handling-triggered-abilities"))),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,) if entry else (haunt.EXILE_LINK_COVERAGE,),
        )
        pair_nodes.append(node)
    nodes[trigger_index] = (tuple(pair_nodes), tuple(pair_residuals))
    return replace(blocks, nodes=nodes)


def add_haunt_context_nodes(
    blocks, rows, *, type_line, face_id, oracle_text, capability_registry, capability_profile,
    card_name="", effect_template=None,
):
    """Leave other keyword forms and incomplete modal bodies to the residual owner."""
    if (blocks.nodes or blocks.consumed_rows
            or haunt.haunt_trigger_kind(type_line) != "permanent_dies"
            or "creature" not in type_line.partition("—")[0].casefold().split()):
        return blocks
    if (len(rows) != 4
            or not haunt.parse_haunt_line(rows[0][1])
            or tuple(row[1] for row in rows[1:]) != _LINKED_MODES):
        return _add_linked_effect_haunt_nodes(
            blocks, rows, card_name=card_name, face_id=face_id, oracle_text=oracle_text,
            capability_registry=capability_registry, capability_profile=capability_profile,
            effect_template=effect_template,
        )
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
