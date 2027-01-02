//! Thin adapter forwarding `instructions::modifiers_keywords::*` into `np-lower-inst-modifiers`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult};
use super::super::input::AbilityIR;

pub(crate) const MODIFIERS_HOOKS: np_lower_inst_modifiers::ModifiersHooks =
    np_lower_inst_modifiers::ModifiersHooks {
        inst_helpers: super::helpers::INST_HELPER_HOOKS,
        lower_granted_activated_fragment:
            super::super::bestow_granted::lower_granted_activated_fragment,
        lower_granted_triggered_fragment:
            super::super::bestow_granted::lower_granted_triggered_fragment,
        matches_printed_legacy_activation:
            super::super::activations::matches_printed_legacy_activation,
        printed_activation_line: super::super::activations::printed_activation_line,
        verified_hand_channel_x: super::super::activations::verified_hand_channel_x,
        lower_object_costs: super::super::activations::lower_object_costs,
        has_loyalty_x: super::super::activations::has_loyalty_x,
        lower_targets: super::super::targets::lower_targets,
        lower_mode_schema: super::super::targets::lower_mode_schema,
        lower_untap_extra_combat_after_untap:
            super::super::tap_state::lower_untap_extra_combat_after_untap,
        resolve_target_group_slot_ref: super::damage_life::resolve_target_group_slot_ref,
        is_all_creature_destroy_clause:
            super::zone_moves::destruction::is_all_creature_destroy_clause,
    };

pub use np_lower_inst_modifiers::modifiers_keywords::{
    distinct_creature_modifiers,
    lower_add_types_until_end_of_turn_adapter,
    lower_creature_subtype_set,
    lower_distinct_creature_modifiers,
    lower_draw_hand_modifier,
    lower_optional_creature_next_turn,
    lower_target_group_color,
    lower_transform,
    lower_zone_object_keyword,
    parse_target_group_slot_ref,
    stat_changes_stat_switch,
    stat_switch,
    type_grants_modifiers_pump,
};

pub fn lower_target_or_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::modifiers_keywords::lower_target_or_source_modifier(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_source_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::modifiers_keywords::lower_source_modifier(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn implicit_blocker_filter_target(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> bool {
    np_lower_inst_modifiers::modifiers_keywords::implicit_blocker_filter_target(
        ctx,
        ability,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_blocker_filter_activation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::modifiers_keywords::lower_blocker_filter_activation(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_named_creature_cohort_pump(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::modifiers_keywords::lower_named_creature_cohort_pump(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_selection_modifier(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::modifiers_keywords::lower_selection_modifier(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub(crate) mod stat_changes {
    use super::*;
    pub use np_lower_inst_modifiers::modifiers_keywords::stat_changes::{
        is_turned_face_up_creature_growth,
        lower_source_or_target_stats_w9,
    };

    pub fn lower_selection_modifier_w9(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::modifiers_keywords::stat_changes::lower_selection_modifier_w9(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod stat_changes_modifiers_pump {
    use super::*;
    pub use np_lower_inst_modifiers::modifiers_keywords::stat_changes_modifiers_pump::{
        source_land_animation,
    };

    pub fn lower_selection_modifier_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::modifiers_keywords::stat_changes_modifiers_pump::lower_selection_modifier_w7(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }

    pub fn lower_optional_artifact_animation(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::modifiers_keywords::stat_changes_modifiers_pump::lower_optional_artifact_animation(
            ctx,
            map,
            groups,
            &MODIFIERS_HOOKS,
        )
    }

    pub fn lower_source_or_target_modifier_w7(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::modifiers_keywords::stat_changes_modifiers_pump::lower_source_or_target_modifier_w7(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod stat_changes_modify_multi {
    use super::*;
    pub use np_lower_inst_modifiers::modifiers_keywords::stat_changes_modify_multi::{
        has_announced_fixed_modifier,
        lower_multi_target_modifier_with_group,
        lower_targeted_attack_flying,
        requires_modal_creature_modifier_group,
    };

    pub fn lower_announced_fixed_modifier(
        ctx: &LoweringContext<'_>,
        node: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::modifiers_keywords::stat_changes_modify_multi::lower_announced_fixed_modifier(
            ctx,
            node,
            targets,
            groups,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod type_grants {
    use super::*;
    pub use np_lower_inst_modifiers::modifiers_keywords::type_grants::{
        exact_five_color_choice,
        lower_choose_target_basic_land_type,
        lower_grant_keyword_w9,
    };

    pub fn try_lower_single_type_characteristics_v6(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        char_val: &Value,
        targets: &[TargetRequirement],
        card: &str,
    ) -> LoweringResult<Option<Operation>> {
        np_lower_inst_modifiers::modifiers_keywords::type_grants::try_lower_single_type_characteristics_v6(
            ctx,
            map,
            char_val,
            targets,
            card,
            &MODIFIERS_HOOKS,
        )
    }
}
