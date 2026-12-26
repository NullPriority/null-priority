"""Complete untargeted counted creature reveals."""

from dataclasses import replace

from ..rules.exile_count_reveal import (
    DEPS, EFFECT, IMMEDIATE_CAPABILITY, IMMEDIATE_DEPS, IMMEDIATE_EFFECT,
    IMMEDIATE_TEMPLATE, IMMEDIATE_TEXT, TEMPLATE, TEXT,
)
from .dependency_gate import explicit_capabilities_gate
from .gated_node import build_gated_spell_node
from .ir_model import OracleFaceIR, SourceSpan


def compile_face(*, face_id, face_name, oracle_text, material_rows, capability_registry, capability_profile,
                 residuals, **_unused):
    text = ' '.join(oracle_text.split())
    if not material_rows or text not in (TEXT, IMMEDIATE_TEXT):
        return None
    immediate = text == IMMEDIATE_TEXT
    deps = IMMEDIATE_DEPS if immediate else DEPS
    gate = explicit_capabilities_gate(
        deps, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if immediate and not gate.blockers:
        owner = capability_registry.capability(IMMEDIATE_CAPABILITY)
        if not owner or owner.get("version") != 2:
            gate = replace(gate, blockers=(f"capability:version:{IMMEDIATE_CAPABILITY}",))
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    node = build_gated_spell_node(
        node_id=f'{face_id}:n1', line=oracle_text, span=span,
        dependencies=deps, capability_registry=capability_registry, gate=gate,
        capability_profile=capability_profile, residuals=residuals,
        reason=('Immediate counted reveal requires both committed batches and a shuffle' if immediate else
                'Delayed counted reveal requires simultaneous movement and shuffle'),
        template_id=IMMEDIATE_TEMPLATE if immediate else TEMPLATE,
        effects=(dict(IMMEDIATE_EFFECT if immediate else EFFECT),),
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
