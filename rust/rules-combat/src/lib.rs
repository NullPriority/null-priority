#![forbid(unsafe_code)]
//! Combat declarations, damage, protection, restrictions, and attachment legality.
//!
//! Extracted from `np-rules-native` (`rules-runtime/src/game/{combat.rs,combat/,attachments.rs}`).
//! Calls into unextracted runtime modules (`layers`, `events`, `actions`, `scheduler`,
//! `state` mutations) are routed through [`host::CombatHost`].

#[cfg(feature = "native-game")]
pub mod attachments;
#[cfg(feature = "native-game")]
pub mod combat;
#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{effects, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) mod artifacts {
    pub use crate::data_ext::CardDefinitionExt;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod events {
    pub use np_card_program::event_spec::Timing;
    pub use np_rules_state_data::events::departures::DepartureReceipt;
    pub use np_rules_state_data::events::*;

    use crate::state::{ObjectRef, State};

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
    }

    #[inline]
    pub fn events_after(state: &State, cursor: EventId) -> &[Event] {
        let events = journal(state);
        &events[events.partition_point(|event| event.id <= cursor)..]
    }

    #[inline]
    pub fn event_at(state: &State, id: EventId) -> Option<&Event> {
        let events = journal(state);
        let idx = events.binary_search_by_key(&id, |event| event.id).ok()?;
        events.get(idx)
    }

    #[inline]
    pub fn departure(state: &State, reference: ObjectRef) -> Option<&DepartureReceipt> {
        use np_rules_state_data::events::departures::DepartureRow;
        state.events.departures.0.iter().rev().find_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                Some(receipt)
            }
            _ => None,
        })
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod scheduler {
    pub use np_rules_state_data::scheduler::*;
    use crate::state::State;

    #[inline]
    pub fn turn(state: &State) -> &TurnState {
        &state.scheduler.turn
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod layers {
    pub use crate::host::{
        ActiveAbilities, CharacteristicRead, EffectiveCreature, MatchContext, Modifier, ReadStage,
    };
    pub use np_rules_state_data::layers::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod profile {
    #[inline]
    pub fn scope<T>(_name: &'static str, f: impl FnOnce() -> T) -> T {
        f()
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod actions {
    use crate::state::{ObjectRef, SeatId};
    pub use np_rules_state_data::actions::*;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct TargetContext {
        pub actor: SeatId,
        pub source: Option<ObjectRef>,
        pub source_stack: Option<crate::state::StackId>,
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, attachments, combat, effects, events, layers, profile, sba, scheduler,
        state, wire,
    };
    pub(crate) mod ext_prelude {
        pub(crate) use crate::combat::{
            AttackAssignmentExt, AttackRecipientExt, BlockingRequirementExt, CombatRuleModesExt,
            CombatStateExt,
        };
        pub(crate) use crate::data_ext::{
            CardCombatExt, CardDefinitionExt, CharacteristicFactsExt, DamageSourceExt,
            DepartureReceiptExt, PlayerCombatExt, SourceColorsExt, StateCombatExt,
            StateExtraReadExt,
        };
    }
}
