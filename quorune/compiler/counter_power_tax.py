from __future__ import annotations

"""Lower the complete two-target announced-counter and current power toll spell."""

from ..native_rules import native
from ..rules.counter_power_tax import TEMPLATE, counter_power_tax_dependencies, counter_power_tax_effects, counter_power_tax_schema
from .gated_node import build_gated_spell_node
from .ir_model import OracleFaceIR, SourceSpan


def compile_counter_power_tax_face(*, record, face_id, face_name, oracle_text, material_rows,
                                   capability_registry, capability_profile, residuals, **_):
    if (record.faces or "{X}" not in record.mana_cost or not material_rows
            or not native.matches_counter_power_tax(" ".join(row[1] for row in material_rows))):
        return None
    first, last = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(first.start, last.end, first.line)
    node = build_gated_spell_node(
        node_id=f"{face_id}:n1", line=oracle_text, span=span,
        dependencies=counter_power_tax_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
        reason="Ordered counter growth and the independent optional stack toll require their closed owners",
        template_id=TEMPLATE, effects=counter_power_tax_effects(), target_schema=counter_power_tax_schema(),
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
