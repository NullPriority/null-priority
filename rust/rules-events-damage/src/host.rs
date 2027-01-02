//! Slim object-safe host boundary trait for `np-rules-events-damage`.
//!
//! Contains only the 18 host methods required by `damage`, `life`,
//! `life_replacement`, and `protection`.

use crate::events::{CounterAmountUpdate, DamageSource, EventError, EventId};
use crate::game::artifacts::{AbilityDefinition, CardType, Catalog};
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{ObjectRef, SeatId, State, StateError};
use crate::game::wire::Error;
use np_card_program::artifacts::damage_rules::PreventionProhibition;
use np_card_program::artifacts::trigger::LifeDirection;
use np_rules_state_data::events::damage::{
    CounterRemovalSpec, DamageModifier, DamageProposal, DamageTarget, ModifierId,
};
use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};

/// Active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Active-object attachment link returned across the object-safe host boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink {
    pub source: ObjectRef,
    pub recipient: ObjectRef,
}

/// Borrowed read frame pairing immutable state, catalog, and [`EventsDamageHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    pub state: &'a State,
    pub catalog: &'a Catalog,
    pub host: &'a dyn EventsDamageHost,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn EventsDamageHost) -> Self {
        Self {
            state,
            catalog,
            host,
        }
    }

    #[inline]
    pub fn state(&self) -> &'a State {
        self.state
    }

    #[inline]
    pub fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    #[inline]
    pub fn host(&self) -> &'a dyn EventsDamageHost {
        self.host
    }

    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host
            .current_characteristics(self.state, self.catalog, object)
    }
}

/// Object-safe host boundary for damage, life, and life-replacement resolution.
pub trait EventsDamageHost {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;

    fn player_has_protection_from_opponents(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error>;

    fn current_attackers(&self, state: &State) -> Vec<ObjectRef>;

    fn current_object_attachment(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Option<AttachmentLink>, Error>;

    fn gather_with_counter_removals(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[DamageProposal],
        active: &[DamageModifier],
    ) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError>;

    fn gather_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError>;

    fn gather_scoped_prevention_prohibitions(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: &[DamageProposal],
        active: &[DamageModifier],
    ) -> Result<Vec<ScopedPreventionRule>, EventError>;

    fn is_goaded_including_attached(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<bool, Error>;

    #[allow(clippy::too_many_arguments)]
    fn catalog_modifier_matches_with_subtypes(
        &self,
        provider: &CatalogModifier,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
        target_is_snow: bool,
        target_is_attacking: bool,
        target_subtypes: &[String],
    ) -> bool;

    fn live_soulbond_partner(
        &self,
        state: &State,
        catalog: &Catalog,
        recipient: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error>;

    fn discover_dealt(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        target: DamageTarget,
        combat: bool,
    ) -> Result<(), EventError>;

    fn discover_life(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        seat: SeatId,
        direction: LifeDirection,
    ) -> Result<(), EventError>;

    fn commit_ordered_counter_amounts(
        &self,
        state: &mut State,
        updates: &[CounterAmountUpdate],
    ) -> Result<(), StateError>;

    fn remove_counters_of_name(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError>;

    fn add_counters(
        &self,
        state: &mut State,
        object: ObjectRef,
        name: &str,
        amount: u32,
    ) -> Result<u32, StateError>;

    fn mill_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        owner: SeatId,
        count: usize,
        cause: EventId,
    ) -> Result<(), EventError>;

    fn create_and_publish_tokens(
        &self,
        state: &mut State,
        catalog: &Catalog,
        controller: SeatId,
        token: &str,
        count: usize,
    ) -> Result<(), EventError>;
}
