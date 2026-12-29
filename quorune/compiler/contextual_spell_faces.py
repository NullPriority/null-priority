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
    from .gated_node import build_gated_spell_node
    from .ir_model import OracleFaceIR, SourceSpan

    text_rows = [" ".join(row[1].split()) for row in material_rows]
    if len(text_rows) != 2 or not native.DamageEventBindings.native_controlled_combat_monarch_spell_text(*text_rows):
        return None
    template, effects, schema, mechanics = effect_template(text_rows[0], card_name=face_name)
    if template is None or schema is not None or len(effects) != 1 or FrozenMap(effects[0]) != FrozenMap(token_effect()):
        return None
    start, end = material_rows[0][2], material_rows[-1][2]
    span = SourceSpan(start.start, end.end, start.line)
    node = build_gated_spell_node(
        node_id=f"{face_id}:n1", line=oracle_text, span=span,
        dependencies=controlled_combat_monarch_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
        reason="The delayed monarch result needs the original token spell and simultaneous combat batch",
        template_id=TEMPLATE,
        effects=(*effects, controlled_combat_monarch_instruction()), mechanics=mechanics,
    )
    return OracleFaceIR(face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals))


def _creature_parity_exile_face(*, face_id, face_name, oracle_text, material_rows,
                               capability_registry, capability_profile, residuals, **_unused):
    """The spell controller chooses a parity on resolution, never as a cast mode."""
    if len(material_rows) != 1 or " ".join(oracle_text.split()) not in {
        "Choose odd or even. Exile each creature with mana value of the chosen quality.",
        "Choose odd or even. Exile each creature with mana value of the chosen quality. (Zero is even.)",
    }:
        return None

    from dataclasses import replace
    from ..rules.creature_parity_exile import CAPABILITY, DEPENDENCIES, TEMPLATE, instruction
    from .dependency_gate import explicit_capabilities_gate
    from .gated_node import build_gated_spell_node
    from .ir_model import OracleFaceIR

    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if not gate.blockers:
        owner = capability_registry.capability(CAPABILITY)
        if not owner or type(owner.get("version")) is not int or owner["version"] != 2:
            gate = replace(gate, blockers=(f"capability:version:{CAPABILITY}",))
    node = build_gated_spell_node(
        node_id=f"{face_id}:n1", line=oracle_text, span=material_rows[0][2], residuals=residuals,
        dependencies=DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile, gate=gate, template_id=TEMPLATE,
        reason="Parity exile requires the resolving controller's choice and one simultaneous movement.",
        effects=(instruction(),),
    )
    return OracleFaceIR(
        face_id=face_id, face_name=face_name, oracle_text=oracle_text, nodes=(node,), residuals=tuple(residuals),
    )


def compile_contextual_spell_face(*, record, effect_template, **face_arguments):
    """Lower a complete spell whose instructions depend on a rules context."""
    from .conditional_target_preparation import compile_before_fight_face
    from .monarch_templates import compile_fight_monarch_face

    if prepared := compile_before_fight_face(effect_template=effect_template, **face_arguments):
        return prepared
    if watched := compile_fight_monarch_face(**face_arguments):
        return watched
    if parity := _creature_parity_exile_face(**face_arguments):
        return parity
    from .exile_count_reveal import compile_face
    if counted := compile_face(**face_arguments):
        return counted
    return (_compile_controlled_combat_monarch_face(effect_template=effect_template, **face_arguments)
        or compile_amass_then_hexproof_face(**face_arguments)
        or main_phase_combats.compile_main_phase_combat_face(**face_arguments)
        or compile_counter_power_tax_face(record=record, **face_arguments) or compile_cast_fact_spell_face(
        record=record, effect_template=effect_template, **face_arguments,
    ))
