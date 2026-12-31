"""Closed lowering for space sculptor and the three sector loyalty instructions."""

from dataclasses import replace

from ..loyalty_usage import LOYALTY_USAGE_CAPABILITY
from ..rules.loyalty_spell_results import loyalty_result_cost_is_closed
from ..rules.sectors import SCULPTOR_KEYWORD, SectorInstruction
from .card_form_rules import INTRINSIC_ENTRY_COUNTER_CAPABILITY
from .gated_node import build_gated_activated_node, build_gated_keyword_node
from .ir_model import OracleFaceIR, SourceSpan


SECTOR_CAPABILITIES = (
    "state.sector.space_sculptor",
    "planeswalker.space_sculptor.sector_abilities",
    LOYALTY_USAGE_CAPABILITY,
    "activation.loyalty.positive_counter_cost",
    "combat.block.bounded_as_though",
    "counter.placement.mixed_controlled_recipients_plus_one",
    "permanent.destroy.chosen_type_set",
)
_ACTIVATIONS = (
    (1, SectorInstruction.BLOCK,
     "+1: Creatures in each sector can be blocked this turn only by creatures in the same sector."),
    (-1, SectorInstruction.COUNTER,
     "−1: Put a +1/+1 counter on each creature in the sector of your choice."),
    (-5, SectorInstruction.DESTROY,
     "−5: Destroy all creatures in the sector of your choice."),
)


def _activation_template(operation: SectorInstruction) -> str:
    return operation.value.replace("_", "-") + "-v1"


def matches_sector_activation_source(program, operation: SectorInstruction) -> bool:
    """The sculptor keyword occupies line one, then the three fixed loyalty nodes."""
    from .generated_program_identity import bound_front_ability_span

    for line, (_, instruction, _) in enumerate(_ACTIVATIONS, start=2):
        if instruction is operation:
            return bound_front_ability_span(
                program, kind="activated_ability", template_id=_activation_template(instruction), line=line,
            ) is not None
    return False


def _matches_source(face: OracleFaceIR, material_line_for) -> bool:
    """Only retire the four leaf diagnostics explained by this production."""
    if face.face_id != "front" or len(face.nodes) != 4 or len(face.residuals) != 4:
        return False
    first = (
        f"Space sculptor ({face.face_name} divides the battlefield into alpha, beta, and gamma sectors. "
        "If a creature isn't assigned to a sector, its controller assigns it to one. Opponents assign first.)"
    )
    lines = (first, *(line for _, _, line in _ACTIVATIONS))
    if face.oracle_text != "\n".join(lines) or material_line_for(first).strip().casefold() != SCULPTOR_KEYWORD:
        return False
    offset = 0
    for i, (line, node, residual) in enumerate(zip(lines, face.nodes, face.residuals, strict=True)):
        span = SourceSpan(offset, offset + len(line), i + 1)
        offset = span.end + 1
        if (node.node_id != f"front:n{i + 1}" or node.span != span or node.text != line
                or node.active_zone != "battlefield" or node.exact or node.effects or node.handlers
                or node.target_schema is not None or node.event_condition is not None
                or node.trigger_limit is not None or node.residual_ids != (residual.residual_id,)
                or residual.span != span or residual.kind != ("effect" if i else "static_ability")):
            return False
        if i == 0:
            if node.kind != "static_ability" or node.event != "continuous" or node.cost is not None:
                return False
        elif (node.kind != "activated_ability" or node.event != "activate"
              or not loyalty_result_cost_is_closed(node.cost, _ACTIVATIONS[i - 1][0])):
            return False
    return True


def compile_sector_abilities(
    faces, *, material_line_for, capability_registry, capability_profile,
):
    """Neutral FaceHandler production. Keep the leaf parser's ordinary loyalty prices."""
    if len(faces) != 1 or not _matches_source(faces[0], material_line_for):
        return faces
    face, = faces
    first, *activations = face.nodes
    residuals = []
    shared = dict(
        residuals=residuals, dependencies=SECTOR_CAPABILITIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        reason="Sector abilities require assignment, loyalty, blocking and both set transactions.",
    )
    nodes = [build_gated_keyword_node(
        node_id=first.node_id, line=first.text, span=first.span, active_zone="battlefield",
        event="continuous", template_id="space-sculptor-v1", mechanics=(SCULPTOR_KEYWORD,), **shared,
    )]
    for node, (_, operation, _) in zip(activations, _ACTIVATIONS, strict=True):
        nodes.append(build_gated_activated_node(
            node_id=node.node_id, line=node.text, span=node.span, cost=node.cost,
            template_id=_activation_template(operation),
            effects=(operation.effect(),), **shared,
        ))
    return (replace(face, nodes=tuple(nodes), residuals=tuple(residuals)),)


def sector_face_handler(face_name: str):
    """Construct the neutral registration after the obsolete spec is withdrawn."""
    from .p2_face_registry import FaceHandler

    # CR 306.5b supplies a separate type-line declaration. Require it for the
    # complete printed face without attaching entry counters to copied abilities.
    return FaceHandler(
        frozenset({face_name}), compile_sector_abilities, source=__name__,
        required_capabilities=(*SECTOR_CAPABILITIES, INTRINSIC_ENTRY_COUNTER_CAPABILITY),
    )
