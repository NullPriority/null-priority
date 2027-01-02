#![forbid(unsafe_code)]
//! Foundation cost/payment/funding/resource types, the scoped mana solver,
//! payment window quotes, event/layer helpers, data extension traits, and the
//! [`host::ActionsPaymentHost`] boundary extracted from `np-rules-actions-payment`.

#![allow(missing_docs, clippy::all, unused_imports)]

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod funding;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(feature = "native-game")]
pub mod payment;
#[cfg(feature = "native-game")]
pub mod resources;

#[cfg(feature = "native-game")]
pub use host::{
    ActionsPaymentHost, ActiveAbilities, AdditionalCastDiscount, CastPath, CastingSubject,
    CounterReceiptOpaque, EnteringAttack, EntryAim, HarmonizeChoice, MatchContext,
    NinjutsuReturnCandidate, OriginAuthority, OwnedBoundAbilityBody, PaidUnblockedDeparture,
    PreparedCountersOpaque, PriorityContext, ReadStage, TargetContext, WardCost,
    WardTriggerCandidate, ZoneDraft, ZoneProgress,
};
#[cfg(feature = "native-game")]
pub use payment::{PaymentQuote, QuoteDomainUpdate, QuotedManaPrice, QuotedSlotDomain};

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{effects, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) mod artifacts {
    pub use np_game_catalog::artifacts::Catalog;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod combat {
    pub use np_rules_state_data::combat::*;
}

#[cfg(feature = "native-game")]
pub mod events {
    pub use np_card_program::event_spec::Timing;
    pub use np_rules_state_data::events::damage::{DamageSource, DamageTarget};
    pub use np_rules_state_data::events::departures::{DepartureReceipt, QuantityDemand};
    pub use np_rules_state_data::events::*;

    use crate::artifacts::cost::CostSlotId;
    use crate::artifacts::{AbilityId, CounterKind, ManaBundle, ManaSpendRestriction};
    use crate::state::{ObjectRef, SeatId, State};
    use serde::{Deserialize, Serialize};

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub enum CounterDirection {
        Place,
        Remove,
        PayRemoval,
    }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct ResolvedCounterLeg {
        pub object: ObjectRef,
        pub counter: CounterKind,
        pub direction: CounterDirection,
        pub amount: u32,
        pub cause: Option<EventId>,
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct PaidCounterRemoval {
        pub payer: SeatId,
        pub ability: AbilityId,
        pub slot: CostSlotId,
        pub subject: ObjectRef,
        pub counter: CounterKind,
        pub amount: u32,
    }

    #[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
    pub struct DepartureDemand {
        pub effective: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        pub offering_cost: bool,
        pub damage: bool,
        pub attachments: bool,
        pub attack_declaration: Option<EventId>,
        pub quantities: Vec<QuantityDemand>,
        #[serde(default)]
        pub counters: bool,
        #[serde(default)]
        pub modified: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        pub attacking: bool,
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct ManaProductionProposal {
        pub actor: SeatId,
        pub source: ObjectRef,
        pub ability: AbilityId,
        pub paid_tap: bool,
        pub replaced_bundle: ManaBundle,
        pub input_spent: Option<ManaBundle>,
        pub restriction: Option<ManaSpendRestriction>,
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub struct ManaLotSpec {
        pub provider: ObjectRef,
        pub ability: AbilityId,
        pub bundle: ManaBundle,
        pub restriction: Option<ManaSpendRestriction>,
        pub snow: bool,
        pub treasure: bool,
    }

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
    }

    #[inline]
    pub fn has_event_time(state: &State) -> bool {
        state.events.event_time.is_some()
    }

    #[inline]
    pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
        let events = journal(state);
        let idx = events.binary_search_by_key(&id, |event| event.id).ok()?;
        events.get(idx)
    }

    #[inline]
    pub fn event_time(state: &State, id: EventId) -> Option<event_time_index::TimeKey> {
        event_at(state, id)?;
        let idx = state.events.event_time.as_ref()?;
        let pos = idx.segments.partition_point(|seg| seg.first <= id);
        idx.segments.get(pos.checked_sub(1)?).map(|seg| seg.time)
    }

    #[inline]
    pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
        use np_rules_state_data::events::departures::DepartureRow;
        state
            .events
            .departures
            .0
            .iter()
            .rev()
            .find_map(|row| match row {
                DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                    Some(receipt)
                }
                _ => None,
            })
    }
}

#[cfg(feature = "native-game")]
pub mod layers {
    pub use crate::host::{ActiveAbilities, CastingSubject, MatchContext, ReadStage};
    pub use np_rules_state_data::layers::*;
    use crate::artifacts::Catalog;
    use crate::host::ActionsPaymentHost;
    use crate::state::{ObjectRef, State};
    use crate::wire::Error;

    pub struct CharacteristicRead<'a> {
        pub host: &'a dyn ActionsPaymentHost,
        pub state: &'a State,
        pub catalog: &'a Catalog,
    }

    impl<'a> CharacteristicRead<'a> {
        #[inline]
        pub fn new(
            host: &'a dyn ActionsPaymentHost,
            state: &'a State,
            catalog: &'a Catalog,
        ) -> Self {
            Self {
                host,
                state,
                catalog,
            }
        }

        #[inline]
        pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
            self.host
                .current_characteristics(self.state, self.catalog, object)
        }

        #[inline]
        pub fn ability_available(&self, object: ObjectRef, ability_id: &str) -> Result<bool, Error> {
            self.host
                .ability_available(self.state, self.catalog, object, ability_id)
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
        pub fn host(&self) -> &'a dyn ActionsPaymentHost {
            self.host
        }
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod scheduler {
    pub use np_rules_state_data::scheduler::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod profile {
    #[inline]
    pub fn scope(_name: &'static str) {}
}

#[cfg(feature = "native-game")]
pub mod actions_root {
    use crate::artifacts::{CardDefinition, Catalog};
    use crate::state::{Card, ObjectRef, SeatId, State, Zone};
    use crate::wire::{ChoiceValue, Error, ErrorCode, Selection};

    #[inline]
    pub fn reject(message: &str) -> Error {
        Error::new(ErrorCode::IllegalAction, message)
    }

    #[inline]
    pub fn definition<'a>(
        catalog: &'a Catalog,
        card: &Card,
    ) -> Result<&'a CardDefinition, Error> {
        catalog.card(&card.definition).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidArtifact,
                format!("Missing native definition for {}", card.definition),
            )
        })
    }

    #[inline]
    pub fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
        selection
            .choices
            .iter()
            .find(|entry| entry.slot == slot)
            .map_or(&[], |entry| entry.values.as_slice())
    }

    pub fn escape_candidate_is_valid(
        state: &State,
        actor: SeatId,
        source: ObjectRef,
        candidate: ObjectRef,
    ) -> bool {
        if candidate.id == source.id {
            return false;
        }
        let Ok(card) = state.object(candidate) else {
            return false;
        };
        card.zone == Zone::Graveyard
            && card.owner == actor
            && card.physical.is_some()
            && !card.face_down
            && card.known_to.contains(&actor)
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        artifacts, combat, effects, events, layers, profile, rules_profile, sba, scheduler, state,
        wire,
    };

    pub(crate) mod actions {
        pub(crate) use crate::actions_root::*;
        pub(crate) use crate::{funding, payment, resources};
    }

    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            CardDefinitionExt, CharacteristicFactsExt, ChildManaExt, CostDeclarationExt,
            DepartureReceiptExt, EventKindExt, StatePaymentExt, ZoneProposalExt,
        };
    }
}
