#![forbid(unsafe_code)]
//! Extracted authoritative zone-change, entry-precommit, entry-observer, and
//! token-observer engine (`np-rules-events-zones`).
//!
//! Pure data types remain in `np-rules-state-data`. Unextracted runtime queries,
//! layer reads, combat hooks, effect callbacks, departure-receipt capture, and
//! sibling `events` modules are supplied through [`host::EventsZonesHost`].

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod events;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub use events::{entry_observers, entry_precommit, token_observers, zone};
#[cfg(feature = "native-game")]
pub use events::*;
#[cfg(feature = "native-game")]
pub use host::{
    ActiveAbilities, AuraPlacement, Candidate, CapturedDepartures, CharacteristicRead,
    EnteringAttack, EntryAim, EventsZonesHost, MatchContext, PaidUnblockedDeparture,
    PreparedAuraAttachment, ReadStage, ReplacementClass, ReplacementOffer, TapPlan,
    ZoneBeforeWindow,
};

// Internal `crate::game` facade mirroring `rules-runtime/src/game` so extracted
// files preserve verbatim structure and minimal diff.
#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::events;
    pub(crate) use np_rules_state_data::{sba, state, wire};

    pub(crate) mod artifacts {
        pub use crate::data_ext::{CardDefinitionExt, LiveAbilityPrograms};
        pub use np_card_program::artifacts::{
            CardDefinitionValidateExt, OperationValidateExt, TokenValidateExt,
        };
        pub use np_rules_state_data::artifacts::*;
    }

    pub(crate) mod rules_profile {
        pub use np_game_catalog::rules_profile::RulesEdition;
    }

    pub(crate) mod attachments {
        pub use crate::host::{AuraPlacement, PreparedAuraAttachment};
    }

    pub(crate) mod combat {
        pub use crate::host::{EnteringAttack, EntryAim, PaidUnblockedDeparture};
        pub use np_rules_state_data::combat::*;
    }

    pub(crate) mod effects {
        pub use np_card_program::vocabulary::CREATURE_SUBTYPES;
        pub use np_rules_state_data::effects::*;
        pub(crate) mod siege_defeat {
            pub use np_card_program::vocabulary::siege::back_spell;
        }
    }

    pub(crate) mod layers {
        pub use crate::data_ext::keyword_from_label;
        pub use crate::host::{ActiveAbilities, CharacteristicRead, MatchContext, ReadStage};
        pub use np_card_program::layer_spec::{Duration, Modifier};
        pub use np_rules_state_data::layers::*;
    }

    pub(crate) mod scheduler {
        pub use np_rules_state_data::scheduler::*;
        use np_rules_state_data::state::{SeatId, State};

        #[inline]
        pub fn stack(state: &State) -> &[StackEntry] {
            &state.scheduler.stack
        }

        #[inline]
        pub fn turn(state: &State) -> &TurnState {
            &state.scheduler.turn
        }

        #[inline]
        pub fn pending_trigger_frames(
            state: &State,
        ) -> impl Iterator<Item = &np_rules_state_data::events::triggers::Trigger> {
            let (first, remaining) = match state
                .scheduler
                .pending
                .as_ref()
                .map(|pending| &pending.kind)
            {
                Some(np_rules_state_data::scheduler::types::PendingKind::TriggerTarget {
                    trigger, remaining, ..
                }) => (Some(trigger.as_ref()), remaining.as_slice()),
                Some(np_rules_state_data::scheduler::types::PendingKind::TriggerOrder { request, .. }) => {
                    (None, request.triggers.as_slice())
                }
                _ => (None, &[][..]),
            };
            first.into_iter().chain(remaining.iter())
        }

        /// Ordered live seats, starting at the active turn anchor if it still lives.
        pub fn apnap_order(state: &State) -> Vec<SeatId> {
            let players = &state.players;
            let anchor = state.scheduler.turn.active;
            let direction = state.scheduler.turn.direction;
            let len = players.len();
            if len == 0 {
                return Vec::new();
            }
            let Some(start) = players.iter().position(|p| p.id == anchor) else {
                return players.iter().filter(|p| p.in_game).map(|p| p.id).collect();
            };
            let mut order = Vec::with_capacity(len);
            for offset in 0..len {
                let idx = match direction {
                    Direction::Forward => (start + offset) % len,
                    Direction::Reverse => (start + len - (offset % len)) % len,
                };
                if players[idx].in_game {
                    order.push(players[idx].id);
                }
            }
            order
        }
    }

    pub(crate) mod ext_prelude {
        pub(crate) use crate::data_ext::{
            CardAccessExt, CardDefinitionExt, CharacteristicFactsExt, ChildManaAccessExt,
            ChildQuoteAccessExt, ConsumedPlayPermissionAccessExt, DamageSourceExt,
            EventStateExt, EventTimeIndexExt, ExileDesignationKindAccessExt,
            PaidCostReceiptAccessExt, SourceColorsExt, StateAccessExt, TimeKeyExt,
            TriggerStateExt, ZoneDetailsExt,
        };
        pub(crate) use np_card_program::artifacts::entry::{
            CounterReplacementConditionExt, DrawReplacementRuleExt, EntryCounterMeasureExt,
            EntryRuleExt, IntrinsicCounterTypeExt, LandCountMetricExt,
        };
        pub(crate) use crate::events::entry_precommit::{EntryPlanExt, PaidEntryHasteExt};
        pub(crate) use crate::events::zone::{
            EventKindExt, ZoneBasisExt, ZoneChoiceKindExt, ZoneContinuationExt,
            ZoneDepartureZoneExt, ZoneDetailsZoneExt, ZoneOptionsExt, ZoneProposalExt,
        };
    }
}
