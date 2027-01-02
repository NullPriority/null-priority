//! Focused callback hooks decoupling `np-lower-inst-zone-return` from
//! `np-lower-inst-zone-removal` and unextracted `np-lowering` modules.

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::cost::CostSpec;
use np_card_program::artifacts::instruction::{
    LinkedEntryCounter, Operation, PublicZoneSelection,
};
use np_card_program::artifacts::recipient::RegenerationPolicy;
use np_card_program::artifacts::{AbilityKind, ManaColor, TokenDefinition};
use np_game_types::object::Zone;
use np_lower_inst_helpers::InstHelperHooks;
use np_lower_targets::targets::ModeSchema;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::AbilityIR;
use serde_json::{Map, Value};

/// Standard instruction-lowering callback signature.
pub type InstFn = fn(
    &LoweringContext<'_>,
    &Map<String, Value>,
    &[TargetRequirement],
    &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation>;

/// Callbacks into sibling `np-lower-inst-zone-removal` handlers invoked by the
/// shared `zone_moves` dispatchers and `bounce::lower_return_all`.
#[derive(Clone, Copy)]
pub struct ZoneRemovalHooks {
    pub lower_exile_public_graveyard_targets_gy_exact: InstFn,
    pub lower_exile_public_graveyard_targets_exile_phase: InstFn,
    pub lower_destroyed_creature_toughness_life:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_destroy: InstFn,
    pub lower_destroy_same_name: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_destroy_target_players_permanents: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &Map<String, Value>,
        &[TargetRequirement],
    ) -> LoweringResult<Operation>,
    pub lower_kicked_entry_destruction:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_curses_attached_to_controller:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_destroy_all: InstFn,
    pub lower_destroy_all_source_incarnation: InstFn,
    pub lower_bounce_extended: InstFn,
    pub lower_exile: InstFn,
    pub lower_exile_permanent_v6: InstFn,
    pub lower_exile_public_graveyard_card_gy_exact: InstFn,
    pub lower_exile_public_graveyard_card_v6: InstFn,
    pub lower_move_public_zone_set_exile: InstFn,
    pub lower_linked_exile_return_companion: InstFn,
    pub lower_source_sacrifice_reflexive_search:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_source_sacrifice_spirit_group: InstFn,
    pub lower_filtered_set_spec: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        Option<Zone>,
        &str,
    ) -> LoweringResult<PublicZoneSelection>,
}

/// Callbacks into unextracted `np-lowering` modules and non-dependency crates
/// (`np-lower-activations`, `np-lower-rules-ops`) used by `zone_moves` dispatchers.
#[derive(Clone, Copy)]
pub struct ZoneReturnHooks {
    pub lower_trigger:
        fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    pub lower_library_action_trigger: fn(u16, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub lower_targets:
        fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
    pub lower_mode_schema: fn(&LoweringContext<'_>, &Value) -> LoweringResult<ModeSchema>,
    pub lower_spell_cost: fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<CostSpec>>,
    pub printed_activation_line:
        for<'a> fn(&LoweringContext<'a>, &AbilityIR) -> Option<&'a str>,
    pub verified_fixed_discard_x:
        fn(&LoweringContext<'_>, u16, ManaColor) -> LoweringResult<bool>,
    pub graveyard_return_has_fixed_followup: fn(&AbilityIR, &Value) -> bool,
    pub fixed_graveyard_entry_counter:
        fn(&AbilityIR, &Value) -> Option<(bool, LinkedEntryCounter)>,
    pub lower_equipped_death_return_schedule:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub has_optional_permanent_return:
        fn(&LoweringContext<'_>, &Map<String, Value>) -> bool,
    pub lower_instruction_with_derivatives: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub resolution_target_color:
        fn(&Map<String, Value>, &str, &str) -> LoweringResult<ManaColor>,
    pub parse_regeneration: fn(&Map<String, Value>) -> LoweringResult<RegenerationPolicy>,
    pub fail_missing_variant: fn(&str, &str) -> LoweringResult<Operation>,
    pub lower_power_against_hand:
        fn(&LoweringContext<'_>, &Map<String, Value>, &[TargetRequirement]) -> LoweringResult<Operation>,
    pub lower_move_public_zone_set_same_name: InstFn,
    pub lower_move_public_zone_set_command: InstFn,
    pub lower_move_public_zone_set_battlefield_reanimate: InstFn,
    pub inst_helpers: InstHelperHooks,
    pub removal: ZoneRemovalHooks,
}
