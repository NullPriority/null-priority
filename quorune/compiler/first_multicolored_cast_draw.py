"""Lower an exact first multicolored cast and its noncaster draws."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.first_multicolored_cast_draw import DEPENDENCIES, ORDINAL, TEMPLATE, first_multicolored_draw_effect
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def first_multicolored_cast_draw_node(*, node_id, line, material_line, span, capability_registry,
                                      capability_profile, residuals):
    normalized = " ".join(material_line.casefold().split())
    if not normalized.startswith("whenever a player casts their first multicolored "):
        return None
    from _quorune_rules_native import native_first_multicolored_other_draw_text

    if not native_first_multicolored_other_draw_text(normalized):
        return None
    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The first multicolored cast draw requires committed color history and APNAP drawing",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="spell.cast", event_condition=ORDINAL.to_condition(),
        effects=(first_multicolored_draw_effect(),), lowerable=True, exact=not blocked, template_id=TEMPLATE,
        mechanics=("cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast", "cr-121-drawing-a-card"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blocked,
        capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
