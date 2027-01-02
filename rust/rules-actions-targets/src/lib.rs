#![forbid(unsafe_code)]
//! Priority action offers, target legality, modal targets, grouped target
//! allocation, casting declaration price operands, action rule modes, and
//! activation requirements.
//!
//! Extracted from `np-rules-native`
//! (`rules-runtime/src/game/{actions.rs, actions/{targets, modal_targets,
//! grouped_targets, declaration, rules, activation_requirements}.rs}`).
//! Calls into unextracted runtime modules and sibling `actions/*` modules are
//! routed through [`host::ActionsTargetsHost`].

#[cfg(feature = "native-game")]
pub mod actions;
#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub(crate) use np_rules_state_data::{effects, rules_profile, sba, state, wire};

#[cfg(feature = "native-game")]
pub(crate) mod artifacts {
    pub use crate::data_ext::CardDefinitionExt;
    pub use crate::host::LiveAbilityPrograms;
    pub use np_rules_state_data::artifacts::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod events {
    pub use crate::host::{DepartureDemand, PaidCounterRemoval, ZoneDraft};
    pub use np_card_program::event_spec::Timing;
    pub use np_rules_state_data::events::departures::DepartureReceipt;
    pub use np_rules_state_data::events::*;

    use crate::state::{ObjectRef, State};

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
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

    #[inline]
    pub fn has_event_time(state: &State) -> bool {
        state.events.event_time.is_some()
    }

    #[inline]
    pub fn event_time(state: &State, id: EventId) -> Option<event_time_index::TimeKey> {
        let index = state.events.event_time.as_ref()?;
        let pos = index.segments.partition_point(|seg| seg.first <= id);
        if pos == 0 {
            None
        } else {
            index.segments.get(pos - 1).map(|seg| seg.time)
        }
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod scheduler {
    pub use crate::host::ProvisionalCast;
    pub use np_rules_state_data::scheduler::*;
    use crate::state::State;

    #[inline]
    pub fn turn(state: &State) -> &TurnState {
        &state.scheduler.turn
    }

    #[inline]
    pub fn stack(state: &State) -> &[StackEntry] {
        &state.scheduler.stack
    }

    #[inline]
    pub fn active_player(state: &State) -> crate::state::SeatId {
        state.scheduler.turn.active
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod layers {
    pub use crate::host::{ActiveAbilities, CharacteristicRead, EffectiveCreature, MatchContext, ReadStage};
    pub use np_rules_state_data::layers::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod combat {
    pub use np_rules_state_data::combat::*;
}

#[cfg(feature = "native-game")]
pub(crate) mod profile {
    #[inline]
    pub fn scope<T>(_name: &'static str, f: impl FnOnce() -> T) -> T {
        f()
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::{
        actions, artifacts, combat, effects, events, layers, profile, rules_profile, sba,
        scheduler, state, wire,
    };
    pub(crate) mod ext_prelude {
        pub(crate) use crate::actions::ActionRuleModesExt;
        pub(crate) use crate::data_ext::{
            AttackRecipientExt, CardActionsExt, CardDefinitionExt, CharacteristicFactsExt,
            CostDeclarationExt, DepartureReceiptExt, StateActionsExt,
        };
    }
}

#[cfg(feature = "native-game")]
pub use crate::actions::{
    ActionAdvice, ActionOutcome, ActionRuleModes, ActionRuleModesExt, AnnouncementTiming,
    CastSourcePlacement, DeclarationSlot, LegendarySorceryRule, PaidCostReceipt, PaymentQuote,
    PriorityContext, QuoteDomainUpdate, QuotedManaPrice, QuotedSlotDomain, StackNote,
    TargetContext, bound_group, declaration_slot, is_legal_target, mode_id, mode_target_index,
    offer_quote_dependencies, offered_modal_branches, offers_paid_kicker,
    requires_declaration_quote, target_index, target_is_legal,
};
#[cfg(feature = "native-game")]
pub use crate::host::{
    ActionsTargetsHost, ActiveAbilities, AllocatedTarget, AllocationProgress, AttachmentLink,
    CastQuoteSummary, CharacteristicRead, CounterPaymentReceipt, DeclarationFunding,
    EffectiveCreature, MatchContext, QuantityRule, ReadStage, ReplyCompleteness,
    StaticPermissionSource, WardGrant,
};
