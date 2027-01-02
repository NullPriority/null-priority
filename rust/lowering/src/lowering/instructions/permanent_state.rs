//! Thin adapter forwarding `instructions::permanent_state::*` into `np-lower-inst-modifiers`.

use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::TokenDefinition;
use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringResult};
use super::modifiers_keywords::MODIFIERS_HOOKS;

pub use np_lower_inst_modifiers::permanent_state::{
    counter_reset,
    detain,
    goad,
    group_restrictions,
    lower_attach_source,
    lower_controlled_attachment_set,
    lower_controlled_tap,
    lower_declaration_restriction,
    lower_extra_blocker_shrink,
    lower_unattach,
    parse_regeneration,
    phasing_copy_clone_phase,
    phasing_exile_phase,
    regeneration,
    suspect,
    suspect_misc_tail,
    untap_copy_clone_phase as untap_copy_clone_phase_raw,
};

pub fn lower_phase_out_permanent_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::permanent_state::lower_phase_out_permanent_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_prohibit_next_untap_with_w7(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::permanent_state::lower_prohibit_next_untap_with_w7(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::permanent_state::lower_tap(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::permanent_state::lower_untap(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub fn lower_regenerate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    np_lower_inst_modifiers::permanent_state::lower_regenerate(
        ctx,
        map,
        targets,
        derivatives,
        &MODIFIERS_HOOKS,
    )
}

pub(crate) mod phasing {
    use super::*;
    pub use np_lower_inst_modifiers::permanent_state::phasing::lower_phase_out_group;

    pub fn lower_phase_out_permanent(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::permanent_state::phasing::lower_phase_out_permanent(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod tap {
    use super::*;
    pub use np_lower_inst_modifiers::permanent_state::tap::{
        lower_announced_tap,
        lower_choose_untap_lands,
        lower_dungeon_creature_untap,
        lower_tap_targets,
    };

    pub fn lower_prohibit_next_untap_player_scope(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::permanent_state::tap::lower_prohibit_next_untap_player_scope(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod untap {
    use super::*;
    pub use np_lower_inst_modifiers::permanent_state::untap::lower_untap_targets;

    pub fn lower_announced_tap_state(
        ctx: &LoweringContext<'_>,
        effect: &Value,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::permanent_state::untap::lower_announced_tap_state(
            ctx,
            effect,
            targets,
            groups,
            &MODIFIERS_HOOKS,
        )
    }
}

pub(crate) mod untap_copy_clone_phase {
    use super::*;

    pub fn lower_prohibit_next_untap(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        np_lower_inst_modifiers::permanent_state::untap_copy_clone_phase::lower_prohibit_next_untap(
            ctx,
            map,
            targets,
            derivatives,
            &MODIFIERS_HOOKS,
        )
    }
}
