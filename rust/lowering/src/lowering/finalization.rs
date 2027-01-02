//! Thin forwarding shim for card finalization, owned by `np-lower-batch`.

use super::card_header::ParsedHeader;
use super::{CardProgram, CardRecord, LoweringResult, NONFUNCTIONAL_ABILITY_WORDS};
use np_card_program::artifacts::{
    AbilityDefinition, AuraEnchant, CardDefinition, CostSpec, Keyword, TokenDefinition,
};
use np_lower_batch::finalization::FinalizationHooks;
#[cfg(test)]
pub(super) use np_lower_batch::finalization::{
    attach_bargain_costs, attach_casualty_costs, printed_qualified_landwalks,
};
pub(super) use np_lower_batch::finalization::LoweredFaceOutputs;
use std::collections::BTreeSet;

#[cfg(test)]
#[allow(clippy::too_many_arguments)]
pub(super) fn finalize_card_definition(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    abilities: Vec<AbilityDefinition>,
    printed_keywords: Vec<Keyword>,
    pseudo_keywords: BTreeSet<String>,
    qualified_keyword_tags: BTreeSet<String>,
    aura_enchant: Option<AuraEnchant>,
    implicit_spell_cost: Option<CostSpec>,
    derivatives: &[TokenDefinition],
) -> LoweringResult<CardDefinition> {
    let kd_hooks = super::keyword_dispatch_hooks();
    let hooks = FinalizationHooks {
        keyword_dispatch_hooks: &kd_hooks,
        control_hooks: &super::instructions::control_stack_turns::CONTROL_HOOKS,
        nonfunctional_ability_words: NONFUNCTIONAL_ABILITY_WORDS,
        enlist_has_compiled_pair: super::enlist::has_compiled_pair,
    };
    np_lower_batch::finalization::finalize_card_definition(
        record,
        program,
        header,
        schema_version,
        abilities,
        printed_keywords,
        pseudo_keywords,
        qualified_keyword_tags,
        aura_enchant,
        implicit_spell_cost,
        derivatives,
        &hooks,
    )
}

pub(super) fn finalize_card_definition_with_secondary(
    record: &CardRecord,
    program: &CardProgram,
    header: &ParsedHeader,
    schema_version: u16,
    primary_out: LoweredFaceOutputs,
    secondary_out: LoweredFaceOutputs,
    derivatives: &[TokenDefinition],
) -> LoweringResult<CardDefinition> {
    let kd_hooks = super::keyword_dispatch_hooks();
    let hooks = FinalizationHooks {
        keyword_dispatch_hooks: &kd_hooks,
        control_hooks: &super::instructions::control_stack_turns::CONTROL_HOOKS,
        nonfunctional_ability_words: NONFUNCTIONAL_ABILITY_WORDS,
        enlist_has_compiled_pair: super::enlist::has_compiled_pair,
    };
    np_lower_batch::finalization::finalize_card_definition_with_secondary(
        record,
        program,
        header,
        schema_version,
        primary_out,
        secondary_out,
        derivatives,
        &hooks,
    )
}
