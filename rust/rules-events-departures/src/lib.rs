#![forbid(unsafe_code)]
//! Extracted authoritative departure-receipt, death-observer,
//! destruction/regeneration, and library-disclosure/result engine
//! (`np-rules-events-departures`).
//!
//! Pure data types remain in `np-rules-state-data`. Unextracted runtime queries,
//! layer reads, combat hooks, zone-change callbacks, and sibling `events`
//! modules are supplied through [`host::EventsDeparturesHost`].

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod events;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub use events::{
    death_observers, departures, destruction_regeneration, library_disclosure, library_results,
};
#[cfg(feature = "native-game")]
pub use events::*;
#[cfg(feature = "native-game")]
pub use host::{
    ActiveAbilities, Candidate, CharacteristicRead, EventsDeparturesHost, MatchContext, ReadStage,
    ReplacementClass, ReplacementOffer, TapPlan, UmbraLink, ZoneBeforeWindow, ZoneDraftHandle,
    ZoneDraftObject,
};

// Internal `crate::game` facade mirroring `rules-runtime/src/game` so extracted
// files preserve verbatim structure and minimal diff.
#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::events;
    pub(crate) use np_rules_state_data::{state, wire};

    pub(crate) mod artifacts {
        pub use crate::data_ext::CardDefinitionExt;
        pub use np_rules_state_data::artifacts::*;
    }

    pub(crate) mod rules_profile {
        pub use np_game_catalog::rules_profile::RulesEdition;
    }

    pub(crate) mod attachments {
        pub use crate::host::UmbraLink;
    }

    pub(crate) mod combat {
        pub use np_rules_state_data::combat::*;
    }

    pub(crate) mod layers {
        pub use crate::data_ext::keyword_from_label;
        pub use crate::host::{ActiveAbilities, CharacteristicRead, MatchContext, ReadStage};
        pub use np_card_program::layer_spec::Duration;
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
            CardAccessExt, CardDefinitionExt, CharacteristicFactsExt,
            ConsumedPlayPermissionAccessExt, DamageSourceExt, EventStateExt, EventTimeIndexExt,
            StateAccessExt, TimeKeyExt, TriggerStateExt, ZoneDepartureExt, ZoneDetailsExt,
            ZoneProposalExt,
        };
        pub(crate) use crate::events::departures::{
            DepartureHistoryExt, DepartureReceiptExt, DepartureRowExt, PrivateZoneLinkExt,
            ZoneDepartureDeparturesExt,
        };
        pub(crate) use crate::events::destruction_regeneration::{
            DestructionCauseExt, DestructionContinuationExt, RegenerationStateExt,
        };
        pub(crate) use crate::events::library_disclosure::LibraryRevealReceiptExt;
        pub(crate) use crate::events::library_results::LibraryActionKindExt;
    }
}
