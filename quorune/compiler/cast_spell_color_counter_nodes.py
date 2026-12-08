from __future__ import annotations

"""Compile one source-spanned count of the original spell's distinct colors."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..rules.cast_spell_color_counters import DEPENDENCIES, MECHANIC, condition, effect
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def cast_spell_color_counter_node(*, node_id, line, material_line, span, card_name,
                                 capability_registry, capability_profile, residuals):
    subject = native.parse_cast_color_counter_subject(" ".join(material_line.split()))
    if subject is None or not (source_self_permanent_type(subject) or SourceReferenceSpec(card_name).matches(subject)):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                     capability_profile=capability_profile)
    blockers = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Cast-color counters require the original spell incarnation and exact color retention", blockers=gate.blockers),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=condition(), effects=(effect(),), lowerable=True, exact=not blockers,
        template_id="current-cast-spell-color-count-counters-v1", mechanics=("cr-122-counters", MECHANIC),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blockers,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)
