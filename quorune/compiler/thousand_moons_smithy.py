"""Compiler finalization for Thousand Moons Smithy // Barracks of the Thousand."""

from __future__ import annotations

from ..rules.thousand_moons_smithy import (
    BACK_FACE,
    DEPENDENCIES,
    FRONT_FACE,
    MECHANIC_ETB,
    MECHANIC_MAIN,
    compile_barracks_back_face,
    etb_effect_spec,
    main_phase_effect_spec,
    main_phase_event_condition,
)
from . import regex_working_set as re
from .gated_node import build_gated_triggered_node
from .ir_model import OracleFaceIR, SourceSpan


_ETB_RE = re.compile(
    r'When Thousand Moons Smithy enters, create a white Gnome Soldier artifact creature token '
    r'with "This token\'s power and toughness are each equal to the number of artifacts and/or creatures you control\."',
    re.I,
)
_MAIN_RE = re.compile(
    r"At the beginning of your first main phase, you may tap five untapped artifacts and/or creatures you control\. "
    r"If you do, transform Thousand Moons Smithy\.",
    re.I,
)


def compile_thousand_moons_smithy_faces(
    faces,
    *,
    material_line_for,
    capability_registry,
    capability_profile,
):
    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name == FRONT_FACE and len(nodes) == 2:
            line1 = " ".join(material_line_for(nodes[0].text).split())
            line2 = " ".join(material_line_for(nodes[1].text).split())
            if _ETB_RE.fullmatch(line1) and _MAIN_RE.fullmatch(line2):
                residuals: list = []
                span1 = SourceSpan(nodes[0].span.start, nodes[0].span.end, nodes[0].span.line)
                text1 = face.oracle_text[span1.start:span1.end]
                etb_node = build_gated_triggered_node(
                    node_id=f"{face.face_id}:n1",
                    line=text1,
                    span=span1,
                    dependencies=DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                    residuals=residuals,
                    event="permanent.enter.self",
                    reason="Thousand Moons Smithy requires Gnome Soldier */* CDA token creation authority.",
                    template_id="thousand-moons-smithy-etb-gnome-v1",
                    effects=(etb_effect_spec(),),
                    mechanics=(
                        MECHANIC_ETB,
                        "cr-603-handling-triggered-abilities",
                        "cr-111-tokens",
                        "cr-604-3-cda",
                    ),
                    runtime_coverage=(),
                )

                span2 = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
                text2 = face.oracle_text[span2.start:span2.end]
                main_node = build_gated_triggered_node(
                    node_id=f"{face.face_id}:n2",
                    line=text2,
                    span=span2,
                    dependencies=DEPENDENCIES,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                    residuals=residuals,
                    event="step.begin",
                    event_condition=main_phase_event_condition(),
                    reason="Thousand Moons Smithy requires optional tap-five artifacts/creatures transform authority.",
                    template_id="thousand-moons-smithy-main-transform-v1",
                    effects=(main_phase_effect_spec(),),
                    mechanics=(
                        MECHANIC_MAIN,
                        "cr-603-handling-triggered-abilities",
                        "cr-701-27-transform",
                        "cr-701-21-tap",
                    ),
                    runtime_coverage=(),
                )
                updated.append(
                    OracleFaceIR(
                        face_id=face.face_id,
                        face_name=face.face_name,
                        oracle_text=face.oracle_text,
                        nodes=(etb_node, main_node),
                        residuals=tuple(residuals),
                    )
                )
                continue
        if face.face_name == BACK_FACE:
            updated.append(
                compile_barracks_back_face(
                    face,
                    material_line_for=material_line_for,
                    capability_registry=capability_registry,
                    capability_profile=capability_profile,
                )
            )
            continue
        updated.append(face)
    return tuple(updated)
