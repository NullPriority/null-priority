#![forbid(unsafe_code)]
//! Payment quotes, object costs, funding search, resolution/ward payment,
//! scoped resources, cast cost freezing, colored life, convoke, printed symbol,
//! offering, and splice extracted from `np-rules-native`.
//!
//! Unextracted runtime queries and mutations route through [`host::ActionsPaymentHost`].

#![allow(missing_docs, clippy::all, unused_imports)]

#[cfg(feature = "native-game")]
pub mod declaration_shims;

#[cfg(feature = "native-game")]
pub use np_rules_actions_costs::{data_ext, events, funding, host, layers, payment, resources};

#[cfg(feature = "native-game")]
pub mod cast_costs;
#[cfg(feature = "native-game")]
pub mod colored_life;
#[cfg(feature = "native-game")]
pub mod convoke;
#[cfg(feature = "native-game")]
pub mod ninjutsu;
#[cfg(feature = "native-game")]
pub mod object_payment;
#[cfg(feature = "native-game")]
pub mod offering;
#[cfg(feature = "native-game")]
pub mod printed_symbol;
#[cfg(feature = "native-game")]
pub mod resolution_payment;
#[cfg(feature = "native-game")]
pub mod rooms;
#[cfg(feature = "native-game")]
pub mod splice;

#[cfg(feature = "native-game")]
pub use np_rules_actions_costs::{
    ActionsPaymentHost, ActiveAbilities, AdditionalCastDiscount, CastPath, CastingSubject,
    CounterReceiptOpaque, EnteringAttack, EntryAim, HarmonizeChoice, MatchContext,
    NinjutsuReturnCandidate, OriginAuthority, OwnedBoundAbilityBody, PaidUnblockedDeparture,
    PaymentQuote, PreparedCountersOpaque, PriorityContext, QuoteDomainUpdate, QuotedManaPrice,
    QuotedSlotDomain, ReadStage, TargetContext, WardCost, WardTriggerCandidate, ZoneDraft,
    ZoneProgress,
};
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
    pub fn scope(_name: &'static str) {}
}

#[cfg(feature = "native-game")]
pub(crate) mod actions_root {
    pub(crate) use np_rules_actions_costs::actions_root::{choice_values, definition, reject};
    use crate::artifacts::Catalog;
    use crate::funding;
    use crate::payment::{PaymentWindow, Price};
    use crate::resources::SpendScope;
    use crate::state::{Player, SeatId, State};
    use crate::wire::{Error, ErrorCode};

    #[inline]
    pub(crate) fn live_player(state: &State, seat: SeatId) -> Result<&Player, Error> {
        state
            .player(seat)
            .ok()
            .filter(|player| player.in_game)
            .ok_or_else(|| reject("The acting seat is no longer in the game"))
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
