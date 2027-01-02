//! Stat modifiers, multi-target/tapped-source modifier lowering, stat switches,
//! keyword/type grant lowering, and shared `ModifiersHooks` contract.
//!
//! Extracted from `np-lower-inst-modifiers` to keep both crates well below the
//! production line ceiling with a cycle-free dependency graph. Must not depend
//! on `np-lower-inst-modifiers`, `np-rules-native`, `null-priority-game-api`,
//! `pyo3`, or `ring`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::{Keyword, Operation, TargetRequirement};
use np_lower_inst_helpers::helpers::InstHelperHooks;
use np_lower_queries::quantities::lower_modifier_keywords;
use np_lower_targets::targets::ModeSchema;
use np_lowering_input::context::{err, LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

pub mod stat_changes;
pub mod stat_changes_modifiers_pump;
pub mod stat_changes_modify_multi;
pub mod stat_changes_stat_switch;
pub mod stat_switch;
pub mod type_grants;

/// Caller-supplied hooks for unextracted `np-lowering` helpers called by
/// `np-lower-inst-stats` and `np-lower-inst-modifiers`.
#[derive(Clone, Copy)]
pub struct ModifiersHooks {
    pub inst_helpers: InstHelperHooks,
    pub lower_granted_activated_fragment: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub lower_granted_triggered_fragment: fn(&Value) -> LoweringResult<GrantedAbility>,
    pub matches_printed_legacy_activation:
        fn(&LoweringContext<'_>, &AbilityIR, &Value, &str) -> bool,
    pub printed_activation_line:
        for<'a> fn(&LoweringContext<'a>, &AbilityIR) -> Option<&'a str>,
    pub verified_hand_channel_x: fn(&LoweringContext<'_>) -> LoweringResult<bool>,
    pub lower_object_costs:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>,
    pub has_loyalty_x: fn(&AbilityIR) -> bool,
    pub lower_targets: fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    pub lower_mode_schema: fn(&LoweringContext<'_>, &Value) -> LoweringResult<ModeSchema>,
    pub lower_untap_extra_combat_after_untap:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub resolve_target_group_slot_ref:
        fn(&LoweringContext<'_>, &str, &[TargetRequirement]) -> LoweringResult<u8>,
    pub is_all_creature_destroy_clause: fn(&LoweringContext<'_>, &Value) -> bool,
}

/// Lower an optional `keywords` field from a modifier node (null/absent allowed on schema v6+).
pub fn optional_modifier_keywords(
    map: &Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<Vec<Keyword>> {
    match map.get("keywords") {
        Some(Value::Null) if schema_version >= 6 => Ok(Vec::new()),
        Some(value) => lower_modifier_keywords(value, schema_version),
        None if schema_version >= 6 => Ok(Vec::new()),
        None => Err(err(
            "modifier requires `keywords` field prior to schema version 6",
        )),
    }
}

#[cfg(test)]
pub(crate) fn test_hooks() -> ModifiersHooks {
    use np_lowering_input::context::LoweringError;
    fn test_lower_trigger(
        ctx: &LoweringContext<'_>,
        ability: &AbilityIR,
    ) -> LoweringResult<Option<np_card_program::artifacts::AbilityKind>> {
        let hooks = np_lower_triggers::TriggerHooks {
            is_departing_creature_token_result: |_, _| false,
            has_source_death_power: |_| false,
            lower_source_death_power_trigger: |_, _| {
                Err(LoweringError::native("test hook: source death power"))
            },
            try_lower_die_token_trigger: |_, _| Ok(None),
            lower_first_draw_reveal_trigger: |_, _| {
                Err(LoweringError::native("test hook: first draw reveal"))
            },
            haunt_pair_count: |_, _| 0,
            is_enlist_event: |_| false,
            lower_enlist_trigger: |_, _| Err(LoweringError::native("test hook: enlist")),
            top_library_cast_plan: |_| None,
            damaged_death_reanimation: |_, _| Ok(false),
            is_turned_face_up_creature_growth: |_| false,
            optional_main_phase_land_mana: |_| false,
            matches_tapped_creature_end_step: |_| false,
        };
        np_lower_triggers::lower_trigger(ctx, ability, &hooks)
    }
    ModifiersHooks {
        inst_helpers: InstHelperHooks {
            spell_creature_stat: |_, _, _| Ok(None),
            paid_sacrifice_mana_value: |_, _| Ok(None),
            lower_spell_cost: |_, _| Ok(None),
            lower_trigger: test_lower_trigger,
            lower_day_night_toggle: |_, _| Ok(()),
        },
        lower_granted_activated_fragment: |_| {
            Err(LoweringError::native("test hook: lower_granted_activated_fragment not wired"))
        },
        lower_granted_triggered_fragment: |_| {
            Err(LoweringError::native("test hook: lower_granted_triggered_fragment not wired"))
        },
        matches_printed_legacy_activation: |_, _, _, _| false,
        printed_activation_line: |_, _| None,
        verified_hand_channel_x: |_| Ok(false),
        lower_object_costs: |_, _| Ok(None),
        has_loyalty_x: |_| false,
        lower_targets: |_, _| {
            Err(LoweringError::native("test hook: lower_targets not wired"))
        },
        lower_mode_schema: |_, _| {
            Err(LoweringError::native("test hook: lower_mode_schema not wired"))
        },
        lower_untap_extra_combat_after_untap: |_, _, _| {
            Err(LoweringError::native(
                "test hook: lower_untap_extra_combat_after_untap not wired",
            ))
        },
        resolve_target_group_slot_ref: |_, _, _| {
            Err(LoweringError::native(
                "test hook: resolve_target_group_slot_ref not wired",
            ))
        },
        is_all_creature_destroy_clause: |_, _| false,
    }
}
