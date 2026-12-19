from __future__ import annotations

from ..native_rules import native
from .dependency_gate import dependency_gate
from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual
from ..rules.main_phase_combat_model import (
    CONTROLLED_ATTACKERS_MECHANIC, ENTRY_NEXT_ATTACK_UNTAP_MECHANIC, IMMEDIATE_COMBAT_MECHANIC, MAIN_COMBAT_MECHANIC,
    MainPhaseCombatInstruction, main_phase_combat_effect,
)


_TEMPLATE = f"{MAIN_COMBAT_MECHANIC}-v1"


def controlled_attacker_combat_template(text):
    route = native.main_phase_combat_material_version(" ".join(text.casefold().replace("’", "'").split()))
    if route == MainPhaseCombatInstruction.COMBAT_THEN_MAIN_CONTROLLED_ATTACKERS.value:
        mechanics = (CONTROLLED_ATTACKERS_MECHANIC,)
        template_id = f"{CONTROLLED_ATTACKERS_MECHANIC}-v1"
    elif route == MainPhaseCombatInstruction.ENTRY_COMBAT_THEN_MAIN_NEXT_ATTACK_UNTAP.value:
        mechanics = (ENTRY_NEXT_ATTACK_UNTAP_MECHANIC,)
        template_id = f"{ENTRY_NEXT_ATTACK_UNTAP_MECHANIC}-v1"
    elif route == MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP.value:
        mechanics = ()
        template_id = f"{IMMEDIATE_COMBAT_MECHANIC}-v1"
    else:
        return None
    effect = main_phase_combat_effect(MainPhaseCombatInstruction(route))
    return template_id, (effect,), None, mechanics


def own_main_combat_after_entry_untap_template(body):
    route = native.main_phase_combat_material_version(" ".join(body.casefold().replace("’", "'").split()))
    instruction = MainPhaseCombatInstruction.ENTRY_UNTAP_AND_OWN_MAIN_COMBAT
    if route != instruction.value:
        return None
    return "source-entry-untap-then-conditional-combat-v1", (main_phase_combat_effect(instruction),), None, ()


def compile_main_phase_combat_face(
    *, face_id, face_name, oracle_text, material_rows, trusted_mechanics,
    capability_registry, capability_profile, residuals,
):
    printed = " ".join(row[1] for row in material_rows)
    route = native.main_phase_combat_material_version(printed.casefold())
    if route == MainPhaseCombatInstruction.TWO_COMBATS_DELAYED_UNTAP.value:
        template_id = _TEMPLATE
    elif route == MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP.value:
        template_id = f"{IMMEDIATE_COMBAT_MECHANIC}-v1"
    else:
        return None
    instruction = MainPhaseCombatInstruction(route)
    effects = (main_phase_combat_effect(instruction),)
    gate = dependency_gate(
        mechanics=(), effects=effects, target_schema=None, trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry, capability_profile=capability_profile,
    )
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    blockers = gate.blockers or (() if gate.closure else ("complete main-phase combat schedule authority",))
    residual_ids = (append_residual(
        residuals, kind="dependency_contract", text=oracle_text, span=span,
        reason="The additional phases and attacker untap need their closed joint contract", blockers=blockers,
    ),) if blockers else ()
    node = OracleNode(
        node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text, span=span, active_zone="stack", event="resolve",
        lowerable=True, exact=not residual_ids, template_id=template_id, effects=effects,
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,
        capability_fingerprint=gate.closure.fingerprint if gate.closure else None,
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))
