from __future__ import annotations

"""Dispatch versioned temporary characteristics to their coherent owners."""

from ..resolution_characteristic_model import FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS, FIXED_TARGET_COLOR_VERSION
from ..defender_permission import is_temporary_defender_permission
from ..rules.power_toughness_switch import is_power_toughness_switch
from ..rules.fixed_stat_multipliers import is_fixed_stat_multiplier


def apply_versioned_characteristic_effect(host,effect,*,actor,reason):
    from ..rules.attacking_target_ability_loss import FIELD as ATTACK_SUPPRESSION, apply as apply_attack_suppression

    if ATTACK_SUPPRESSION in effect:
        return True, apply_attack_suppression(host, effect, actor=actor, reason=reason)
    from ..rules.captured_counter_keyword_grant import CAPTURED_COUNTER_KEYWORD_GRANT_FIELD
    from ..rules.captured_draw_keyword_grant import CAPTURED_DRAW_KEYWORD_GRANT_FIELD
    from ..rules.main_phase_creature_cohort import COHORT_GRANT_FIELD
    from ..rules.nonhand_cast_entry_haste import FIELD as ENTRY_HASTE_FIELD, apply_original_entry_haste
    from ..rules.controller_hand_base_stats import FIELD as HAND_BASE_FIELD, apply_controller_hand_base_stats

    if HAND_BASE_FIELD in effect:
        return True, apply_controller_hand_base_stats(host, effect, actor=actor, reason=reason)
    from ..rules.declared_attack_stats import FIELD as DECLARED_ATTACK_STATS_FIELD, apply_declared_attack_stats

    if DECLARED_ATTACK_STATS_FIELD in effect:
        return True, apply_declared_attack_stats(host, effect, actor=actor, reason=reason)
    if ENTRY_HASTE_FIELD in effect:
        return True, apply_original_entry_haste(host, effect, actor=actor, reason=reason)
    if COHORT_GRANT_FIELD in effect:
        from .creature_cohort_grant import apply_creature_cohort_grant

        return True, apply_creature_cohort_grant(host, effect, actor=actor, reason=reason)
    if {CAPTURED_DRAW_KEYWORD_GRANT_FIELD, CAPTURED_COUNTER_KEYWORD_GRANT_FIELD}.intersection(effect):
        from .captured_draw_keyword_grant import apply_captured_draw_keyword_grant

        return True, apply_captured_draw_keyword_grant(host, effect, actor=actor, reason=reason)
    from ..rules.vehicle_dwarf_equipment import ANIMATION_FIELD as DWARF_EQUIPMENT_ANIMATION, apply_vehicle_animation
    if DWARF_EQUIPMENT_ANIMATION in effect:
        return True, apply_vehicle_animation(host, effect, actor=actor, reason=reason)
    from ..rules.target_artifact_animation import FIELD as ARTIFACT_ANIMATION, apply_target_artifact_animation
    if ARTIFACT_ANIMATION in effect:
        return True, apply_target_artifact_animation(host, effect, actor=actor, reason=reason)
    from ..rules.p2_sa_12 import FORM_FIELD, apply_entry_form
    if FORM_FIELD in effect:
        return True, apply_entry_form(host, effect, actor=actor, reason=reason)
    from ..rules.source_subtype_progression import PROGRESSION_FIELD
    if PROGRESSION_FIELD in effect:
        from .source_subtype_progression import apply_source_subtype_progression

        return True, apply_source_subtype_progression(host, effect, actor=actor, reason=reason)
    version=effect.get('schema_version')
    from ..rules.creature_subtype_set_results import is_creature_subtype_set_result
    from ..resolution_color_model import TARGET_COLOR_VERSIONS
    if is_creature_subtype_set_result(effect):
        from .creature_subtype_set_results import apply_creature_subtype_set_result

        return True, apply_creature_subtype_set_result(host, effect, actor=actor, reason=reason)
    if version in TARGET_COLOR_VERSIONS:
        from ..rules.resolution_colors import apply_resolution_color
        return True,apply_resolution_color(host,effect,actor=actor,reason=reason)
    if version == FIXED_TARGET_COLOR_VERSION:
        from ..continuous_effect_state import apply_fixed_target_color
        return True, apply_fixed_target_color(host, effect, actor=actor, reason=reason)
    if is_power_toughness_switch(effect):
        from ..continuous_effect_state import apply_power_toughness_switch
        return True, apply_power_toughness_switch(host, effect, actor=actor, reason=reason)
    if is_fixed_stat_multiplier(effect):
        from ..rules.fixed_stat_multipliers import apply_fixed_stat_multiplier
        return True, apply_fixed_stat_multiplier(host, effect, actor=actor, reason=reason)
    if version==11:
        from ..rules.temporary_keyword_removal import apply_temporary_keyword_removal
        return True,apply_temporary_keyword_removal(host,effect,actor=actor,reason=reason)
    if version == 10:
        from ..rules.block_capacity_effect import apply_temporary_block_capacity
        return True, apply_temporary_block_capacity(host, effect, actor=actor, reason=reason)
    from ..rules.blocked_damage_cast import GRANT_VERSION

    if version in {7, 8, 9, GRANT_VERSION}:
        from .temporary_ability_bundle import apply_temporary_ability_bundle
        return True,apply_temporary_ability_bundle(host,effect,actor=actor,reason=reason)
    if version==6:
        from ..continuous_effect_state import apply_target_characteristics
        return True,apply_target_characteristics(host,effect,actor=actor,reason=reason)
    if version==5:
        from ..rules.toughness_assignment_effect import apply_temporary_toughness_assignment
        return True,apply_temporary_toughness_assignment(host,effect,actor=actor,reason=reason)
    if version==4:
        from ..rules.as_unblocked_effect import apply_temporary_as_unblocked
        return True,apply_temporary_as_unblocked(host,effect,actor=actor,reason=reason)
    if is_temporary_defender_permission(effect):
        from ..rules.defender_permission_effect import apply_temporary_defender_permission
        return True,apply_temporary_defender_permission(host,effect,actor=actor,reason=reason)
    if type(version) is int and version in FIXED_CHARACTERISTIC_INSTRUCTION_VERSIONS:
        from ..continuous_effect_state import apply_fixed_resolution_characteristics
        return True,apply_fixed_resolution_characteristics(host,effect,actor=actor,reason=reason)
    return False,None
