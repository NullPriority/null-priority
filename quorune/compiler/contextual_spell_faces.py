from __future__ import annotations

from . import main_phase_combats
from .amass_templates import compile_amass_then_hexproof_face
from .paid_mana_spell_faces import compile_cast_fact_spell_face
from .counter_power_tax import compile_counter_power_tax_face


def _compile_controlled_combat_monarch_face(*, face_id, face_name, oracle_text, material_rows,
                                             effect_template, capability_registry, capability_profile, residuals,
                                             **_unused):
    from ..native_rules import native
    from ..replacement.immutable import FrozenMap
    from ..rules.controlled_combat_monarch import (
        TEMPLATE, controlled_combat_monarch_dependencies, controlled_combat_monarch_instruction, token_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    text_rows = [" ".join(row[1].split()) for row in material_rows]
    if len(text_rows) != 2 or not native.DamageEventBindings.native_controlled_combat_monarch_spell_text(*text_rows):
        return None
    template, effects, schema, mechanics = effect_template(text_rows[0], card_name=face_name)
    if template is None or schema is not None or len(effects) != 1 or FrozenMap(effects[0]) != FrozenMap(token_effect()):
        return None
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    gate = explicit_capabilities_gate(controlled_combat_monarch_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=oracle_text, span=span,
        reason="The delayed monarch result needs the original token spell and simultaneous combat batch",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    node = OracleNode(
        node_id=f"{face_id}:n1", kind="spell_ability", text=oracle_text, span=span, active_zone="stack", event="resolve",
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        effects=(*effects, controlled_combat_monarch_instruction()), mechanics=mechanics,
        residual_ids=blocked, capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))


def compile_contextual_spell_face(*, record, effect_template, **face_arguments):
    """Lower a complete spell whose instructions depend on a rules context."""
    from .exile_count_reveal import compile_face
    if counted := compile_face(**face_arguments):
        return counted
    return (_compile_controlled_combat_monarch_face(effect_template=effect_template, **face_arguments)
        or compile_amass_then_hexproof_face(**face_arguments)
        or main_phase_combats.compile_main_phase_combat_face(**face_arguments)
        or compile_counter_power_tax_face(record=record, **face_arguments) or compile_cast_fact_spell_face(
        record=record, effect_template=effect_template, **face_arguments,
    ))
