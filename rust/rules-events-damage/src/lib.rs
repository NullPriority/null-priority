#![forbid(unsafe_code)]
//! Extracted damage, protection, life, and life-replacement event domain modules
//! (`np-rules-events-damage`).
//!
//! Extracted from `np-rules-events-domains` to keep event-domain owners within
//! the production source budget. Calls into unextracted runtime subsystems flow
//! through [`host::EventsDamageHost`].

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;

#[cfg(feature = "native-game")]
pub mod damage;
#[cfg(feature = "native-game")]
pub mod life;
#[cfg(feature = "native-game")]
pub mod life_replacement;
#[cfg(feature = "native-game")]
pub(crate) mod protection;

#[cfg(feature = "native-game")]
pub use np_game_types::error::EventError;
#[cfg(feature = "native-game")]
pub use np_game_types::identity::EventId;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::{Event, EventKind, EventState};

#[cfg(feature = "native-game")]
pub use self::damage::{
    CombatDamageSourceFacts, DamageContinuation, DamageDraft, DamageKeywords, DamageModifier,
    DamageModifierEffect, DamageOutcome, DamageProgress, DamageProposal, DamageScope,
    DamageSource, DamageTarget, DynamicShieldFilter, ModifierId, NewDamageModifier,
    PreventionAftermath, PreventionAmount, ReplacementChoice, ReplacementOption,
    ReplacementSelection, SourceColors, commit_combat_damage, commit_damage_with_catalog,
    commit_damage_with_catalog_cause, damage_outcome, expire_damage_modifiers,
    prepare_damage_with_catalog, register_damage_modifier, resume_damage_with_catalog,
    validate_damage_continuation_with_catalog,
};
#[cfg(feature = "native-game")]
pub use self::life::{
    LifeBatch, LifeGainPlan, apply_life_batch, apply_life_gain, can_pay_life,
    can_pay_life_with_catalog, exchange_life_totals, exchange_life_with_value, lose_life,
    lose_life_batch, pay_life, pay_life_with_event,
};
#[cfg(feature = "native-game")]
pub use self::life_replacement::{
    LifeChangeResolution, LifeReplacementPlayerScope, LifeReplacementRule, is_life_gain_prohibited,
    is_life_total_locked, resolve_life_gain, resolve_life_loss,
};

/// The batch trigger watches qualifying creatures, with one occurrence per
/// actual player recipient in a committed combat damage step.
#[cfg(feature = "native-game")]
pub fn is_trample_damage_cohort(event: &np_card_program::artifacts::TriggerEvent) -> bool {
    use np_card_program::artifacts::damage_filter::{
        DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
    };
    use np_card_program::artifacts::{CardType, Keyword, ObjectPredicate, TriggerEvent};
    use np_rules_state_data::state::Zone;

    matches!(event, TriggerEvent::DamageDealtFiltered {
        filter, batch: true, limit: None, intervening: None,
    } if *filter == (DamageDealtFilter {
        combat_only: Some(true),
        recipient: DamageRecipientFilter::Player,
        source_relation: DamageSourceRelation::ControlledBySourceController,
        source_predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Trample],
            ..ObjectPredicate::default()
        }),
        ..DamageDealtFilter::default()
    }))
}

#[cfg(feature = "native-game")]
pub mod events {
    pub use crate::damage::{self, DamageSource, DamageTarget};
    pub use crate::life;
    pub use crate::life_replacement;
    pub use np_card_program::event_spec::{EventTimePhase, Timing};
    pub use np_game_types::error::EventError;
    pub use np_game_types::identity::EventId;
    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub struct CounterAmountUpdate {
        pub object: np_game_types::identity::ObjectRef,
        pub counter: np_card_program::artifacts::CounterKind,
        pub before: u32,
        pub after: u32,
    }
    pub use np_rules_state_data::events::{Event, EventKind, EventState};
    pub use serde::{Deserialize, Serialize};

    #[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
    #[serde(deny_unknown_fields)]
    pub struct EventTimeStamp {
        pub revision: u64,
        pub turn_sequence: u64,
        pub active_player: Option<crate::game::state::SeatId>,
        pub phase: EventTimePhase,
        pub step: crate::game::scheduler::Step,
        pub step_occurrence: u64,
    }

    use crate::game::state::State;

    #[inline]
    pub fn journal(state: &State) -> &[Event] {
        &state.events.journal
    }

    #[inline]
    pub fn tail(state: &State) -> EventId {
        use crate::data_ext::EventStateExt;
        state.events.last_event()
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
    pub fn has_event_time(state: &State) -> bool {
        state.events.event_time.is_some()
    }

    #[inline]
    pub fn emit(state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        use crate::data_ext::{EventStateExt, capture_event_time};
        let time = state
            .events
            .event_time
            .as_ref()
            .map(|_| capture_event_time(state));
        state.events.append_at(None, kind, time)
    }

    #[inline]
    pub fn emit_caused(
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        use crate::data_ext::{EventStateExt, capture_event_time};
        let time = state
            .events
            .event_time
            .as_ref()
            .map(|_| capture_event_time(state));
        state.events.append_at(Some(cause), kind, time)
    }

    pub(crate) mod library_disclosure {
        use super::{EventError, EventId, EventKind, emit, emit_caused, event_at};
        use crate::game::state::{SeatId, State};

        #[inline]
        pub fn require_live_seat(
            state: &State,
            seat: SeatId,
            message: &'static str,
        ) -> Result<(), EventError> {
            let player = state.player(seat).map_err(EventError::State)?;
            if !player.in_game {
                return Err(EventError::Invalid(message));
            }
            Ok(())
        }

        #[inline]
        pub fn require_optional_cause(
            state: &State,
            cause: Option<EventId>,
            message: &'static str,
        ) -> Result<(), EventError> {
            if let Some(id) = cause {
                if id.0 == 0 || event_at(state, id).is_none() {
                    return Err(EventError::Invalid(message));
                }
            }
            Ok(())
        }

        #[inline]
        pub fn emit_optional_cause(
            state: &mut State,
            cause: Option<EventId>,
            kind: EventKind,
        ) -> Result<EventId, EventError> {
            match cause {
                Some(id) => emit_caused(state, id, kind),
                None => emit(state, kind),
            }
        }
    }

    pub(crate) mod modifiers {
        pub use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};
        use crate::game::state::SeatId;
        use np_card_program::artifacts::damage_rules::PreventionProhibition;
        use np_rules_state_data::events::damage::DamageProposal;
        pub const CATALOG_MODIFIER_ID: u64 = 1 << 63;
        pub const PROTECTION_MODIFIER_ID: u64 = 3 << 62;
        pub const SHIELD_COUNTER_MODIFIER_ID: u64 = 7 << 61;

        pub fn apply_prevention_prohibitions(
            proposal: &mut DamageProposal,
            source_is_creature: bool,
            rules: &[(SeatId, PreventionProhibition)],
        ) {
            if proposal.source.keywords.prevention_prohibited {
                return;
            }
            for &(_controller, ref rule) in rules {
                if rule.combat_only && !proposal.combat {
                    continue;
                }
                if !rule.closed_controller_creatures() || source_is_creature {
                    proposal.source.keywords.prevention_prohibited = true;
                    return;
                }
            }
        }

        pub fn apply_scoped_prevention_prohibitions(
            proposal: &mut DamageProposal,
            _source_is_creature: bool,
            rules: &[ScopedPreventionRule],
        ) {
            if proposal.source.keywords.prevention_prohibited {
                return;
            }
            for rule in rules {
                if rule.combat_only && !proposal.combat {
                    continue;
                }
                if rule.qualified_sources.is_empty()
                    || rule.qualified_sources.contains(&proposal.source)
                {
                    proposal.source.keywords.prevention_prohibited = true;
                    return;
                }
            }
        }
    }

    pub(crate) mod replacement_order {
        pub use np_rules_state_data::events::replacement_order::*;
        use super::{EventError, EventId};
        use crate::game::state::SeatId;
        use serde::{Deserialize, Serialize};
        use std::collections::{BTreeMap, BTreeSet};

        #[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
        #[serde(rename_all = "snake_case")]
        pub enum ReplacementClass {
            SelfReplacement,
            EntersControl,
            EntersCopy,
            EntersBackFace,
            Other,
        }

        #[derive(Clone, Debug, Eq, PartialEq)]
        pub struct Candidate {
            pub application: Application,
            pub affected: SeatId,
            pub class: ReplacementClass,
            pub optional: bool,
            pub shared_use: Option<RuleOccurrence>,
        }

        #[derive(Clone, Debug, Eq, PartialEq)]
        pub struct ReplacementOffer {
            pub actor: SeatId,
            pub choices: Vec<Selection>,
        }

        pub fn next_offer(
            candidates: Vec<Candidate>,
            apnap: &[SeatId],
            used: &BTreeSet<Application>,
        ) -> Result<Option<ReplacementOffer>, EventError> {
            let ranks = apnap_ranks(apnap, "duplicate seat in APNAP order")?;
            let remaining: Vec<_> = candidates
                .into_iter()
                .filter(|c| !used.contains(&c.application))
                .collect();
            let Some(first) = remaining
                .iter()
                .min_by_key(|c| (c.application.event.root, ranks.get(&c.affected).copied().unwrap_or(usize::MAX), c.class))
            else {
                return Ok(None);
            };
            let actor = first.affected;
            let class = first.class;
            let choices: Vec<_> = remaining
                .into_iter()
                .filter(|c| c.affected == actor && c.class == class)
                .map(|c| Selection {
                    actor,
                    application: c.application,
                    choice: ReplacementChoice::Apply,
                })
                .collect();
            Ok(Some(ReplacementOffer { actor, choices }))
        }

        #[inline]
        pub fn require_nonzero_event(
            event: EventId,
            message: &'static str,
        ) -> Result<(), EventError> {
            if event.0 == 0 {
                Err(EventError::Invalid(message))
            } else {
                Ok(())
            }
        }

        pub fn apnap_ranks(
            apnap: &[SeatId],
            duplicate_message: &'static str,
        ) -> Result<BTreeMap<SeatId, usize>, EventError> {
            let ranks: BTreeMap<_, _> = apnap
                .iter()
                .copied()
                .enumerate()
                .map(|(index, seat)| (seat, index))
                .collect();
            if ranks.len() != apnap.len() {
                return Err(EventError::Invalid(duplicate_message));
            }
            Ok(ranks)
        }
    }
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use np_rules_state_data::{artifacts, combat, rules_profile, sba, state, wire};

    pub(crate) mod attachments {
        pub use np_rules_state_data::attachments::*;
    }

    pub(crate) mod layers {
        pub use crate::host::CharacteristicRead;
        pub use np_rules_state_data::layers::*;
    }

    pub(crate) mod scheduler {
        pub use np_rules_state_data::scheduler::*;
        use crate::game::state::{SeatId, State};

        #[inline]
        pub fn turn(state: &State) -> &TurnState {
            &state.scheduler.turn
        }

        pub fn apnap_order(state: &State) -> Vec<SeatId> {
            let count = state.players.len();
            if count == 0 {
                return Vec::new();
            }
            let start = usize::from(state.active_player().0) % count;
            (0..count)
                .filter_map(|offset| {
                    let player = &state.players[(start + offset) % count];
                    player.in_game.then_some(player.id)
                })
                .collect()
        }
    }

    pub(crate) mod ext_prelude {
        pub(crate) use crate::damage::{
            DamageBasisExt, DamageContinuationExt, DamageProtectionFactsExt, DamageSourceExt,
            ModifierStateExt, NewDamageModifierExt, SourceColorsExt,
        };
        pub(crate) use crate::data_ext::{CharacteristicFactsExt, EventStateExt, StateDataExt, TriggerStateExt};
        pub(crate) use crate::life_replacement::TurnGainProhibitionExt;
    }
}

#[cfg(feature = "native-game")]
pub(crate) use crate::events::{
    CounterAmountUpdate, Timing, emit, emit_caused, event_at, events_after,
    has_event_time, journal, library_disclosure, modifiers, replacement_order, tail,
};
