from __future__ import annotations

"""Lower the complete two-target announced-counter and current power toll spell."""

from ..native_rules import native
from ..rules.counter_power_tax import TEMPLATE, counter_power_tax_dependencies, counter_power_tax_effects, counter_power_tax_schema
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual


def compile_counter_power_tax_face(*, record, face_id, face_name, oracle_text, material_rows,
                                   capability_registry, capability_profile, residuals, **_):
    if (record.faces or "{X}" not in record.mana_cost or not material_rows
            or not native.matches_counter_power_tax(" ".join(row[1] for row in material_rows))):
        return None
    gate = explicit_capabilities_gate(counter_power_tax_dependencies(), capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    first, last = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(first.start, last.end, first.line)
    blockers = (append_residual(residuals, kind="dependency_contract", text=oracle_text, span=span,
        reason="Ordered counter growth and the independent optional stack toll require their closed owners",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text, span=span,
        active_zone="stack", event="resolve", lowerable=True, exact=not blockers,
        template_id=TEMPLATE, effects=counter_power_tax_effects(), target_schema=counter_power_tax_schema(),
        residual_ids=blockers, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None)
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
