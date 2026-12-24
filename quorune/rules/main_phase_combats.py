from __future__ import annotations

from ..native_rules import native
from .main_phase_combat_model import (
    ATTACK_UNTAP_CAPABILITY, ATTACK_UNTAP_FIELD, CONTROLLED_ATTACKERS_CAPABILITY, ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY,
    IMMEDIATE_COMBAT_CAPABILITY, MAIN_COMBAT_CAPABILITY, MAIN_COMBAT_FIELD,
    MainPhaseCombatInstruction, main_phase_combat_instruction,
)
from .effect_shape_walkers import nested_effects


DEPENDENCIES = (
    MAIN_COMBAT_CAPABILITY, ATTACK_UNTAP_CAPABILITY, "condition.history.fixed_public_query",
    "permanent.tap_state.fixed_set", "trigger.placement.apnap",
)


_ATTACKER_UNTAP_DEPENDENCIES = (
    "condition.history.fixed_public_query", "permanent.tap_state.fixed_set",
)
IMMEDIATE_COMBAT_DEPENDENCIES = (IMMEDIATE_COMBAT_CAPABILITY, *_ATTACKER_UNTAP_DEPENDENCIES)
CONTROLLED_ATTACKERS_DEPENDENCIES = (CONTROLLED_ATTACKERS_CAPABILITY, *_ATTACKER_UNTAP_DEPENDENCIES)
ENTRY_NEXT_ATTACK_UNTAP_DEPENDENCIES = (
    ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY, "permanent.tap_state.fixed_set", "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


ENTRY_IMMEDIATE_UNTAP_DEPENDENCIES = (
    "turn.phase.extra_combat_after_own_main", "permanent.tap_state.fixed_set",
    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
)


def main_phase_combat_payload_dependencies(effect):
    if MAIN_COMBAT_FIELD in effect:
        instruction = main_phase_combat_instruction(effect)
        if instruction is MainPhaseCombatInstruction.SECOND_MAIN_DELAYED_UNTAP:
            from .p2_sa_11 import WORLD_AT_WAR_CAPABILITY

            return (*DEPENDENCIES, WORLD_AT_WAR_CAPABILITY, "turn.phase.extra_combat_and_main_after_main",
                    "trigger.event.normalized_public_action")
        if instruction is MainPhaseCombatInstruction.COMBAT_THEN_MAIN_IMMEDIATE_UNTAP:
            return IMMEDIATE_COMBAT_DEPENDENCIES
        if instruction is MainPhaseCombatInstruction.COMBAT_THEN_MAIN_CONTROLLED_ATTACKERS:
            return CONTROLLED_ATTACKERS_DEPENDENCIES
        if instruction is MainPhaseCombatInstruction.ENTRY_COMBAT_THEN_MAIN_NEXT_ATTACK_UNTAP:
            return ENTRY_NEXT_ATTACK_UNTAP_DEPENDENCIES
        if instruction is MainPhaseCombatInstruction.ENTRY_UNTAP_AND_OWN_MAIN_COMBAT:
            return ENTRY_IMMEDIATE_UNTAP_DEPENDENCIES
        return DEPENDENCIES
    if ATTACK_UNTAP_FIELD in effect:
        raise ValueError("Turn-attacker untap is only executable as the actual delayed result")
    return ()


def main_phase_combat_node_capabilities(effects, target_schema, cost_schema):
    if not any(MAIN_COMBAT_FIELD in effect or ATTACK_UNTAP_FIELD in effect for effect in effects):
        return None
    if len(effects) != 1 or target_schema is not None or cost_schema is not None:
        return ()
    try:
        return main_phase_combat_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def main_phase_combat_program_dependencies(program):
    if not any(MAIN_COMBAT_FIELD in effect or ATTACK_UNTAP_FIELD in effect
               for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = main_phase_combat_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if required == ENTRY_IMMEDIATE_UNTAP_DEPENDENCIES:
        if not native.entry_untap_main_combat_program(program):
            raise ValueError("Untap and conditional combat require an ordinary source-entry trigger")
        return required
    entry = ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY in required if required else False
    if not required or not native.original_main_phase_combat_program(program, entry):
        raise ValueError("The main-phase combat schedule requires its complete untargeted instruction")
    if entry:
        from ..extra_combat_model import main_phase_extra_combat_condition
        from ..replacement.immutable import FrozenMap

        if FrozenMap(program.event_condition or {}) != FrozenMap(main_phase_extra_combat_condition()):
            raise ValueError("The entry combat schedule requires its original intervening own-main condition")
    return required


def is_closed_main_phase_combat_program(program):
    try:
        required = main_phase_combat_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
