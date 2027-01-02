//! Thin forwarding shim for `np_rules_layers::predicates`.

use super::runtime_host::RuntimeLayerHost;
use crate::game::{
    artifacts::{Catalog, object_predicate::{CombatStateFilter, ObjectPredicate}},
    layers::CharacteristicFacts,
    state::{Card, ObjectRef, State},
    wire::Error,
};

pub use np_rules_layers::predicates::{
    ExtendedObjectFilters, MatchContext, matches, matches_any, matches_source_facts,
};

pub fn has_other_aura(state: &State, catalog: &Catalog, perm: &Card, source: Option<ObjectRef>) -> Result<bool, Error> {
    np_rules_layers::predicates::has_other_aura(&RuntimeLayerHost, state, catalog, perm, source)
}

pub fn attachment_flags(state: &State, catalog: &Catalog, card: &Card) -> (bool, bool, bool) {
    np_rules_layers::predicates::attachment_flags(&RuntimeLayerHost, state, catalog, card)
}

pub fn matches_live_combat_state(state: &State, card: &Card, filter: CombatStateFilter, context: MatchContext) -> bool {
    np_rules_layers::predicates::matches_live_combat_state(&RuntimeLayerHost, state, card, filter, context)
}

pub fn mana_value_of(state: &State, catalog: &Catalog, target: ObjectRef) -> Result<Option<u32>, Error> {
    np_rules_layers::predicates::mana_value_of(&RuntimeLayerHost, state, catalog, target)
}

pub fn matches_with_state(state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: MatchContext) -> bool {
    np_rules_layers::predicates::matches_with_state(&RuntimeLayerHost, state, catalog, card, facts, query, context)
}

pub fn select_battlefield_extended(state: &State, catalog: &Catalog, alternatives: &[ExtendedObjectFilters<'_>], context: MatchContext) -> Result<Vec<ObjectRef>, Error> {
    np_rules_layers::predicates::select_battlefield_extended(&RuntimeLayerHost, state, catalog, alternatives, context)
}

pub fn select_battlefield(state: &State, catalog: &Catalog, query: &ObjectPredicate, context: MatchContext) -> Result<Vec<ObjectRef>, Error> {
    np_rules_layers::predicates::select_battlefield(&RuntimeLayerHost, state, catalog, query, context)
}

pub fn select_battlefield_any(state: &State, catalog: &Catalog, alternatives: &[ObjectPredicate], context: MatchContext) -> Result<Vec<ObjectRef>, Error> {
    np_rules_layers::predicates::select_battlefield_any(&RuntimeLayerHost, state, catalog, alternatives, context)
}
