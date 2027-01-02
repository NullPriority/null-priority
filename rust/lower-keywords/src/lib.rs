//! Keyword reconciliation, evidence, printed-heading, bestow-granted,
//! miracle, and printed X-spell lowering owners extracted from `np-lowering`.
//!
//! Must not depend on `np-rules-native`, `null-priority-game-api`, or `pyo3`.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod bestow_granted;
pub mod keyword_dispatch;
pub mod keyword_evidence;
pub mod miracle;
pub mod printed_heading;
pub mod printed_x_spells;

use np_card_program::artifacts::instruction::TopLibraryCast;
use np_card_program::artifacts::{AbilityDefinition, AbilityKind, Keyword, ModeDefinition, Operation, TargetGroup, TargetRequirement, TokenDefinition};
use np_card_program::event_spec::LibraryTiming;
use np_lowering_input::context::{LoweringContext, LoweringResult};
use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
use serde_json::{Map, Value};

/// Focused callbacks for checks owned by unextracted `np-lowering` modules.
#[derive(Clone, Copy)]
pub struct KeywordDispatchHooks {
    pub closes_double: fn(&CardRecord, &CardProgram, &AbilityIR, &AbilityDefinition) -> bool,
    pub lower_exile_all: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_phase_out_permanent: fn(
        &LoweringContext<'_>,
        &Map<String, Value>,
        &[TargetRequirement],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub lower_instruction_with_groups: fn(
        &LoweringContext<'_>,
        &Value,
        &[TargetRequirement],
        &[TargetGroup],
        &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation>,
    pub closes_airbend_modal_schema: fn(&LoweringContext<'_>, &Value, &[ModeDefinition]) -> bool,
    pub explore_result_trigger: fn(&AbilityIR) -> Option<(LibraryTiming, Operation)>,
    pub lower_library_action_trigger: fn(u16, &AbilityIR) -> LoweringResult<AbilityKind>,
    pub lower_entry_clash: fn(&LoweringContext<'_>, &AbilityIR) -> Option<Operation>,
    pub lower_trigger: fn(&LoweringContext<'_>, &AbilityIR) -> LoweringResult<Option<AbilityKind>>,
    pub is_variable_reinforce: fn(&AbilityIR) -> bool,
    pub nested_counter_target_group: fn(&Value, &[Value]) -> bool,
    pub top_library_cast_plan: fn(&AbilityIR) -> Option<TopLibraryCast>,
}

#[cfg(test)]
pub(crate) fn noop_hooks() -> KeywordDispatchHooks {
    KeywordDispatchHooks {
        closes_double: |_, _, _, _| false,
        lower_exile_all: |_, _, _, _| {
            Err(np_lowering_input::context::LoweringError::native(
                "noop lower_exile_all hook",
            ))
        },
        lower_phase_out_permanent: |_, _, _, _| {
            Err(np_lowering_input::context::LoweringError::native(
                "noop lower_phase_out_permanent hook",
            ))
        },
        lower_instruction_with_groups: |_, _, _, _, _| {
            Err(np_lowering_input::context::LoweringError::native(
                "noop lower_instruction_with_groups hook",
            ))
        },
        closes_airbend_modal_schema: |_, _, _| false,
        explore_result_trigger: |_| None,
        lower_library_action_trigger: |_, _| {
            Err(np_lowering_input::context::LoweringError::native(
                "noop lower_library_action_trigger hook",
            ))
        },
        lower_entry_clash: |_, _| None,
        lower_trigger: |_, _| Ok(None),
        is_variable_reinforce: |_| false,
        nested_counter_target_group: |_, _| false,
        top_library_cast_plan: |_| None,
    }
}

pub(crate) fn is_basic_landwalk(keyword: Keyword) -> bool {
    matches!(
        keyword,
        Keyword::Plainswalk
            | Keyword::Islandwalk
            | Keyword::Swampwalk
            | Keyword::Mountainwalk
            | Keyword::Forestwalk
    )
}

#[cfg(test)]
pub(crate) fn make_ability(
    id: String,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
    costs: Option<np_card_program::artifacts::cost::CostSpec>,
    modes: Vec<np_card_program::artifacts::ModeDefinition>,
    mode_count: Option<u16>,
) -> AbilityDefinition {
    AbilityDefinition {
        id,
        kind,
        targets,
        instructions,
        costs,
        modes,
        mode_count,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}
