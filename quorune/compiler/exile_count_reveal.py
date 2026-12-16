"""Complete untargeted spell binding."""
from ..rules.exile_count_reveal import DEPS, EFFECT, TEMPLATE, TEXT
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


def compile_face(*, face_id, face_name, oracle_text, material_rows, capability_registry, capability_profile,
                 residuals, **_unused):
    if ' '.join(oracle_text.split()) != TEXT or not material_rows:
        return None
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    gate = explicit_capabilities_gate(DEPS, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind='dependency_contract', text=oracle_text, span=span,
        reason='Delayed counted reveal requires simultaneous movement and shuffle', blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(node_id=f'{face_id}:n1', kind='spell_ability', text=oracle_text, span=span,
        active_zone='stack', event='resolve', lowerable=True, exact=not blocked, template_id=TEMPLATE,
        effects=(dict(EFFECT),), residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
