"""Complete untargeted spell binding."""
from ..rules.exile_count_reveal import DEPS, EFFECT, TEMPLATE, TEXT
from .gated_node import build_gated_spell_node
from .ir_model import OracleFaceIR, SourceSpan


def compile_face(*, face_id, face_name, oracle_text, material_rows, capability_registry, capability_profile,
                 residuals, **_unused):
    if ' '.join(oracle_text.split()) != TEXT or not material_rows:
        return None
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    node = build_gated_spell_node(
        node_id=f'{face_id}:n1', line=oracle_text, span=span,
        dependencies=DEPS, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        reason='Delayed counted reveal requires simultaneous movement and shuffle',
        template_id=TEMPLATE, effects=(dict(EFFECT),),
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
