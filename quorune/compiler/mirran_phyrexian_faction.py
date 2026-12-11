"""Compile source-spanned branches of a complete Mirran or Phyrexian entry choice."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import mirran_phyrexian_faction as rules
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def mirran_phyrexian_face_compiler(fallback, source):
    if len(source) != 3:
        return fallback
    from _quorune_rules_native import native_mirran_phyrexian_branch, native_mirran_phyrexian_family

    if not native_mirran_phyrexian_family(*source):
        return fallback

    def compile_ability(**fields):
        line = fields["line"]
        choice = native_mirran_phyrexian_branch(" ".join(line.casefold().split()))
        if choice is None:
            return fallback(**fields)
        gate = explicit_capabilities_gate(
            rules.dependencies(choice), capability_registry=fields["capability_registry"],
            capability_profile=fields["capability_profile"],
        )
        residual = ()
        if gate.blockers:
            residual = (append_residual(
                fields["residuals"], kind="dependency_contract", text=line, span=fields["span"],
                reason="Faction trigger requires its original choice, occurrence, and result", blockers=gate.blockers,
            ),)
        closure = gate.closure
        return OracleNode(
            node_id=fields["node_id"], kind="triggered_ability", text=line, span=fields["span"],
            active_zone="battlefield", event=rules.event(choice), event_condition=rules.condition(choice),
            effects=rules.effects(choice), target_schema=rules.target(choice),
            lowerable=True, exact=not residual, template_id=f"entry-faction-{choice.casefold()}-v1",
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), mechanics=("cr-603-handling-triggered-abilities",),
            residual_ids=residual, capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )

    return compile_ability
