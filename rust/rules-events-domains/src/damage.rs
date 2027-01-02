//! Thin facade forwarding to `np_rules_events_damage::damage`.

pub use np_rules_events_damage::damage::{
    CombatDamageSourceFacts, CounterRemovalSpec, DamageBasis, DamageBasisExt,
    DamageContinuation, DamageContinuationExt, DamageDraft, DamageKeywords, DamageModifier,
    DamageModifierEffect, DamageOutcome, DamageProgress, DamageProposal, DamageProtectionFacts,
    DamageProtectionFactsExt, DamageScope, DamageSource, DamageSourceExt, DamageTarget,
    DynamicShieldFilter, ModifierId, ModifierState, ModifierStateExt, NewDamageModifier,
    NewDamageModifierExt, ObjectFacts, PreventionAftermath, PreventionAmount,
    ReplacementChoice, ReplacementOption, ReplacementSelection, ScopeObjectFacts, SourceColors,
    SourceColorsExt, damage_outcome, expire_damage_modifiers, prohibit_prevention_this_turn,
    register_damage_modifier, validate_damage_outcomes,
};

use crate::damage_host_adapter::DamageHostAdapter;
use crate::events::{EventError, EventId};
use crate::game::artifacts::Catalog;
use crate::game::state::State;
use crate::host::EventsDomainsHost;
use np_rules_events_damage::damage as inner;

pub fn prepare_damage_with_catalog(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, proposals: Vec<DamageProposal>) -> Result<DamageProgress, EventError> {
    inner::prepare_damage_with_catalog(state, catalog, &DamageHostAdapter(host), proposals)
}
pub fn validate_damage_continuation_with_catalog(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, suspended: &DamageContinuation) -> Result<(), EventError> {
    inner::validate_damage_continuation_with_catalog(state, catalog, &DamageHostAdapter(host), suspended)
}
pub fn resume_damage_with_catalog(state: &State, catalog: &Catalog, host: &dyn EventsDomainsHost, suspended: DamageContinuation, selection: ReplacementSelection) -> Result<DamageProgress, EventError> {
    inner::resume_damage_with_catalog(state, catalog, &DamageHostAdapter(host), suspended, selection)
}
pub fn commit_damage_with_catalog(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, draft: DamageDraft) -> Result<(), EventError> {
    inner::commit_damage_with_catalog(state, catalog, &DamageHostAdapter(host), draft)
}
pub fn commit_damage_with_catalog_cause(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, draft: DamageDraft, cause: Option<EventId>) -> Result<(), EventError> {
    inner::commit_damage_with_catalog_cause(state, catalog, &DamageHostAdapter(host), draft, cause)
}
pub fn commit_combat_damage(state: &mut State, catalog: &Catalog, host: &dyn EventsDomainsHost, draft: DamageDraft) -> Result<Vec<EventId>, EventError> {
    inner::commit_combat_damage(state, catalog, &DamageHostAdapter(host), draft)
}
