//! Minimal internal `np-rules-layers` wrapper delegating via `EffectsRuntimeCallbacks::layer_host`.

#![allow(dead_code, clippy::all)]

use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::ObjectPredicate;
use np_rules_layers::{CharacteristicFacts, CharacteristicRead, MatchContext};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::state::{ObjectRef, State};
use np_rules_state_data::wire::Error;

use crate::EffectsRuntimeCallbacks;

pub(crate) use np_rules_layers::{active_source_abilities, MatchContext as LayerMatchContext};

pub(crate) fn current_characteristics<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    np_rules_layers::current_characteristics(cb.layer_host(), state, catalog, target)
}

pub(crate) fn select_battlefield<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &State,
    catalog: &Catalog,
    query: &ObjectPredicate,
    context: MatchContext,
) -> Result<Vec<ObjectRef>, Error> {
    np_rules_layers::select_battlefield(cb.layer_host(), state, catalog, query, context)
}

pub(crate) fn set_basic_land_type_until_end_of_turn<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    land_type: BasicLandType,
) -> Result<bool, Error> {
    np_rules_layers::set_basic_land_type_until_end_of_turn(
        cb.layer_host(),
        state,
        catalog,
        recipients,
        land_type,
    )
}

pub(crate) fn set_creature_type_until_end_of_turn<C: EffectsRuntimeCallbacks>(
    cb: &C,
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    subtype: String,
) -> Result<bool, Error> {
    np_rules_layers::set_creature_type_until_end_of_turn(
        cb.layer_host(),
        state,
        catalog,
        recipients,
        subtype,
    )
}

pub(crate) fn characteristic_read<'a, C: EffectsRuntimeCallbacks>(
    cb: &'a C,
    state: &'a State,
    catalog: &'a Catalog,
) -> CharacteristicRead<'a> {
    CharacteristicRead::new(cb.layer_host(), state, catalog)
}
