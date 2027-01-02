#![forbid(unsafe_code)]
//! Payment quotes, object costs, funding search, resolution/ward payment,
//! scoped resources, cast cost freezing, colored life, convoke, printed symbol,
//! offering, and splice extracted from `np-rules-native`.
//!
//! Unextracted runtime queries and mutations route through [`host::ActionsPaymentHost`].

#![allow(missing_docs, clippy::all, unused_imports)]

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod declaration_shims;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub mod cast_costs;
#[cfg(feature = "native-game")]
pub mod colored_life;
#[cfg(feature = "native-game")]
pub mod convoke;
#[cfg(feature = "native-game")]
pub mod funding;
#[cfg(feature = "native-game")]
pub mod ninjutsu;
#[cfg(feature = "native-game")]
pub mod object_payment;
#[cfg(feature = "native-game")]
pub mod offering;
#[cfg(feature = "native-game")]
pub mod payment;
#[cfg(feature = "native-game")]
pub mod printed_symbol;
#[cfg(feature = "native-game")]
pub mod resolution_payment;
#[cfg(feature = "native-game")]
pub mod resources;
#[cfg(feature = "native-game")]
pub mod rooms;
#[cfg(feature = "native-game")]
pub mod splice;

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
pub use resolution_payment::{ResolutionManaRequest, WardPaymentCost, WardPaymentRequest};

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
    use crate::state::State;

    #[inline]
    pub fn stack(state: &State) -> &[StackEntry] {
        &state.scheduler.stack
    }

    #[inline]
    pub fn turn(state: &State) -> &TurnState {
        &state.scheduler.turn
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod profile {
    #[inline]
    pub fn scope<T>(_name: &'static str, f: impl FnOnce() -> T) -> T {
        f()
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod actions_root {
    use crate::artifacts::{CardDefinition, Catalog};
    use crate::funding;
    use crate::payment::{PaymentWindow, Price};
    use crate::resources::SpendScope;
    use crate::state::{Card, Player, SeatId, State};
    use crate::wire::{ChoiceValue, Error, ErrorCode, Selection};

    #[inline]
    pub(crate) fn reject(message: &str) -> Error {
        Error::new(ErrorCode::IllegalAction, message)
    }

    #[inline]
    pub(crate) fn definition<'a>(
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
    pub(crate) fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
        state
            .player(seat)
            .ok()
            .filter(|player| player.in_game)
            .ok_or_else(|| reject("The acting seat is no longer in the game"))
    }

    #[inline]
    pub(crate) fn choice_values<'a>(selection: &'a Selection, slot: &str) -> &'a [ChoiceValue] {
        selection
            .choices
            .iter()
            .find(|entry| entry.slot == slot)
            .map_or(&[], |entry| entry.values.as_slice())
    }

    #[inline]
    pub(crate) fn spell_payment<'a>(
        state: &State,
        player: &Player,
        catalog: &Catalog,
        price: Price,
        scope: SpendScope,
        sources: &'a [funding::FundingGroup],
    ) -> Result<PaymentWindow<'a>, Error> {
        PaymentWindow::for_player(
            state,
            player,
            catalog,
            scope,
            price.spending_demand(scope),
            sources,
            None,
            catalog.schema_version() == 1,
        )
    }

    #[inline]
    pub(crate) fn uses_native_mana_receipts(state: &State) -> bool {
        state.rules_profile().edition() == crate::rules_profile::RulesEdition::StateAuthority
            && crate::events::has_event_time(state)
    }

    #[inline]
    pub(crate) fn uses_native_prepayment_placement(state: &State) -> bool {
        uses_native_mana_receipts(state)
            && state.rules_profile().action_modes().cast_source_placement
                == np_rules_state_data::actions::CastSourcePlacement::BeforePayment
    }

    pub(crate) fn bound_group<'a>(
        groups: &[crate::artifacts::action_targets::DeclaredTargetGroup],
        targets: &'a [crate::wire::Target],
        wanted: crate::artifacts::action_targets::TargetGroupId,
    ) -> Result<&'a [crate::wire::Target], Error> {
        let invalid = |msg| Error::new(ErrorCode::InvalidState, msg);
        let mut start = 0usize;
        let mut found = None;
        let mut previous = None;
        for group in groups {
            if previous.is_some_and(|id| id >= group.group) {
                return Err(invalid("Target groups do not follow authored order"));
            }
            let end = start
                .checked_add(usize::from(group.count))
                .ok_or_else(|| invalid("Target group span overflow"))?;
            let target_slice = targets
                .get(start..end)
                .ok_or_else(|| invalid("Target group lacks its committed occurrences"))?;
            if group.group == wanted {
                found = Some(target_slice);
            }
            previous = Some(group.group);
            start = end;
        }
        if start != targets.len() {
            return Err(invalid("Unbound target occurrences remain"));
        }
        found.ok_or_else(|| invalid("Requested target group was not declared"))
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
        pub(crate) use crate::declaration_shims as declaration;
        pub(crate) use crate::host::{PriorityContext, TargetContext};
        pub(crate) mod targets {
            pub(crate) use crate::host::{TargetContext, WardCost};
        }
        pub(crate) use crate::{
            cast_costs, colored_life, convoke, funding, object_payment, offering, payment,
            printed_symbol, resolution_payment, resources, splice,
        };
    }

    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            CardDefinitionExt, CharacteristicFactsExt, ChildManaExt, CostDeclarationExt,
            DepartureReceiptExt, EventKindExt, StatePaymentExt, ZoneProposalExt,
        };
    }
}
