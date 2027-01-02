#![forbid(unsafe_code)]
//! Extracted event domain modules (`np-rules-events-domains`).
//!
//! Extracted from `np-rules-native` (`rules-runtime/src/game/events/`):
//! `damage`, `mana_production`, `mana_potential`, `scalar_mana`, `board_mana`,
//! `draw_progress`, `life`, `life_replacement`, `counters`, `tap`, `initiative`,
//! `combat_observers`, and `player_speed`.
//!
//! Calls into unextracted runtime subsystems (`layers`, `combat`, `scheduler`,
//! `actions`, `attachments`, `effects`, `state` mutations, and sibling unextracted
//! `events` modules) are routed through [`host::EventsDomainsHost`].

#[cfg(feature = "native-game")]
pub mod data_ext;
#[cfg(feature = "native-game")]
pub mod host;
#[cfg(all(test, feature = "native-game"))]
pub(crate) mod stub_host;

#[cfg(feature = "native-game")]
pub mod board_mana;
#[cfg(feature = "native-game")]
pub mod combat_observers;
#[cfg(feature = "native-game")]
pub mod counters;
#[cfg(feature = "native-game")]
pub mod damage;
#[cfg(feature = "native-game")]
pub(crate) mod damage_host_adapter;
#[cfg(feature = "native-game")]
pub mod draw_progress;
#[cfg(feature = "native-game")]
pub mod initiative;
#[cfg(feature = "native-game")]
pub mod life;
#[cfg(feature = "native-game")]
pub mod life_replacement;
#[cfg(feature = "native-game")]
pub mod mana_potential;
#[cfg(feature = "native-game")]
pub mod mana_production;
#[cfg(feature = "native-game")]
pub mod player_speed;
#[cfg(feature = "native-game")]
pub mod scalar_mana;
#[cfg(feature = "native-game")]
pub mod tap;

#[cfg(feature = "native-game")]
pub use np_game_types::error::EventError;
#[cfg(feature = "native-game")]
pub use np_game_types::identity::EventId;
#[cfg(feature = "native-game")]
pub use np_rules_state_data::events::{
    ActivationAttachmentSnapshot, Event, EventKind, EventState, OfferingPayment,
};

#[cfg(feature = "native-game")]
pub use self::counters::{
    CounterAmountUpdate, CounterDirection, CounterPaymentCause, CounterReceipt, PaidCounterRemoval,
    PreparedCounters, ResolvedCounterLeg, commit_counters, commit_counters_with_catalog,
    counter_name, prepare_counter_payment, prepare_resolved_counters,
    prepare_resolved_counters_with_actor, validate_paid_counter_removal,
};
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
pub use self::draw_progress::{
    DrawProgress, DrawReason, DrawReplacementKind, DrawReplacementOutcome,
    DrawReplacementProgress, DrawReplacementSpec, DrawReplacementSpecRuntime, DrawResult,
    DrawWithReplacementResult, OpeningDrawReason, PrivateDrawOccurrence, TeamDrawOrder,
    active_draw_multipliers, available_dredge_options, can_apply_dredge, commit_draw_one,
    commit_draw_one_with_replacements, commit_dredge_draw, commit_opening_draw,
    commit_win_empty_library, effective_draw_amount, has_win_empty_library, is_own_draw_step,
    multiply_draw_amount, order_team_draws, own_draw_step_draws_this_turn,
    owner_draw_occurrence, prepare_draw_one, validate_draw_continuation,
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
#[cfg(feature = "native-game")]
pub use self::mana_production::{
    ManaLotSpec, ManaProductionProposal, ManaProductionReceipt, PreparedManaProduction,
    commit_mana_production, commit_mana_production_with_undo, final_mana_sources,
    mana_was_produced_by_treasure, prepare_mana_production,
};
#[cfg(feature = "native-game")]
pub use self::tap::{
    CommittedTapCause, SelectedTapPayment, TapManaScope, TapManaScopeRuntime, commit_ordinary_tap,
    commit_ordinary_taps,
};

#[cfg(feature = "native-game")]
pub mod events {
    pub use crate::board_mana;
    pub use crate::combat_observers;
    pub use crate::counters::{self, CounterAmountUpdate};
    pub use crate::damage::{self, DamageSource, DamageTarget};
    pub use crate::draw_progress;
    pub use crate::initiative;
    pub use crate::life;
    pub use crate::life_replacement;
    pub use crate::mana_potential;
    pub use crate::mana_production;
    pub use crate::player_speed;
    pub use crate::scalar_mana;
    pub use crate::tap::{self, CommittedTapCause};
    pub use np_card_program::event_spec::Timing;
    pub use np_game_types::error::EventError;
    pub use np_game_types::identity::EventId;
    pub use np_rules_state_data::events::departures::{
        DepartureCause, DepartureReceipt, PaidDepartureKind,
    };
    pub use np_rules_state_data::events::occurrences::{TriggerContext, TriggerReceiptId};
    pub use np_rules_state_data::events::subscriptions::{DrawFacts, ZoneDetails};
    pub use np_rules_state_data::events::triggers::{Trigger, TriggerId, TriggerSpec};
    pub use np_rules_state_data::events::zone::{
        ZoneArrival, ZoneContinuation, ZoneOptions, ZoneProposal,
    };
    pub use np_rules_state_data::events::{Event, EventKind, EventState};
    pub use np_card_program::event_spec::EventTimePhase;
    pub use np_rules_state_data::events::departures::QuantityDemand;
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

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    pub enum DrawMode {
        Opening,
        DuringPlay,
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
    pub struct ZoneDraft {
        pub proposals: Vec<ZoneProposal>,
        pub options: ZoneOptions,
        pub source_sacrifice: Option<(crate::game::state::ObjectRef, crate::game::state::SeatId)>,
    }

    impl ZoneDraft {
        #[inline]
        pub fn proposals(&self) -> &[ZoneProposal] {
            &self.proposals
        }

        #[inline]
        pub fn options(&self) -> &ZoneOptions {
            &self.options
        }

        #[inline]
        pub fn is_single_hand_arrival(&self, object: crate::game::state::ObjectRef) -> bool {
            self.proposals.len() == 1
                && self.proposals[0].object == object
                && self.proposals[0].destination == crate::game::state::Zone::Hand
        }
    }

    #[derive(Clone, Debug, Eq, PartialEq)]
    pub enum ZoneProgress {
        Complete(ZoneDraft),
        Awaiting(ZoneContinuation),
    }

    pub use np_card_program::event_spec::Subscription;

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
    pub fn event_time(state: &State, id: EventId) -> Option<EventTimeStamp> {
        use crate::data_ext::EventTimeIndexExt;
        event_at(state, id)?;
        state.events.event_time.as_ref()?.time(id)
    }

    pub(crate) fn damage_dealer_attachment_observed(
        state: &State,
        event: EventId,
        creature: crate::game::state::ObjectRef,
        provider: crate::game::state::ObjectRef,
    ) -> bool {
        events_after(state, event).iter().any(|row| {
            matches!(&row.kind,
                EventKind::EventObjectAttachmentObservers { creature: host, providers }
                    if row.cause == Some(event) && *host == creature && providers.contains(&provider))
        })
    }

    pub(crate) mod history {
        use super::{EventId, EventKind, event_at};
        use crate::game::state::State;

        #[inline]
        pub fn event_kind_at(state: &State, id: EventId) -> Option<&EventKind> {
            event_at(state, id).map(|event| &event.kind)
        }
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

    pub(crate) mod subscriptions {
        pub use np_card_program::event_spec::Timing;
        pub use np_rules_state_data::events::subscriptions::*;
        use crate::game::state::{ObjectRef, SeatId, Zone};

        #[derive(Clone, Copy, Debug, Eq, PartialEq)]
        pub struct Observer {
            pub source: ObjectRef,
            pub owner: SeatId,
            pub controller: SeatId,
            pub zone: Zone,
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

        #[derive(Clone, Copy, Debug, Eq, PartialEq)]
        pub enum ReplacementResumeKind {
            Zone,
            Damage,
            Destruction,
            Draw,
            DrawDiscardOrMill,
            DrawDredgeMill,
            DrawLibraryChoiceMove,
        }

        impl ReplacementResumeKind {
            #[inline]
            pub fn tag(self) -> &'static str {
                match self {
                    Self::Zone => "zone",
                    Self::Damage => "damage",
                    Self::Destruction => "destruction",
                    Self::Draw => "draw",
                    Self::DrawDiscardOrMill => "draw_discard_or_mill",
                    Self::DrawDredgeMill => "draw_dredge_mill",
                    Self::DrawLibraryChoiceMove => "draw_library_choice_move",
                }
            }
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

    #[inline]
    pub fn departure(state: &State, reference: crate::game::state::ObjectRef) -> Option<&DepartureReceipt> {
        use np_rules_state_data::events::departures::DepartureRow;
        state.events.departures.0.iter().rev().find_map(|row| match row {
            DepartureRow::Committed(receipt) if receipt.before.object == reference => {
                Some(receipt)
            }
            _ => None,
        })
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
}

#[cfg(feature = "native-game")]
pub(crate) mod game {
    pub(crate) use crate::events;
    pub(crate) use np_rules_state_data::{artifacts, combat, rules_profile, sba, state, wire};

    pub(crate) mod effects {
        pub use np_rules_state_data::effects::*;
        use crate::events::EventId;
        use crate::game::scheduler::StackEntry;

        #[inline]
        pub(crate) fn cause(entry: &StackEntry) -> Option<EventId> {
            entry
                .trigger_occurrence
                .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
                .or(entry.action_announcement)
        }
    }

    pub(crate) mod attachments {
        pub use np_rules_state_data::attachments::*;
    }

    pub(crate) mod actions {
        pub use np_rules_state_data::actions::*;
    }

    pub(crate) mod layers {
        pub use crate::host::{CharacteristicRead, MatchContext, ReadStage};
        pub use np_rules_state_data::layers::*;
    }

    pub(crate) mod scheduler {
        pub use np_rules_state_data::scheduler::*;
        use crate::game::state::{SeatId, State};

        #[inline]
        pub fn turn(state: &State) -> &TurnState {
            &state.scheduler.turn
        }

        #[inline]
        pub fn stack(state: &State) -> &[StackEntry] {
            &state.scheduler.stack
        }

        pub fn pending_trigger_frames(
            state: &State,
        ) -> impl Iterator<Item = &crate::events::Trigger> {
            use np_rules_state_data::scheduler::types::PendingKind;
            let (first, remaining) = match state
                .scheduler
                .pending
                .as_ref()
                .map(|pending| &pending.kind)
            {
                Some(PendingKind::TriggerTarget {
                    trigger, remaining, ..
                }) => (Some(trigger.as_ref()), remaining.as_slice()),
                Some(PendingKind::TriggerOrder { request, .. }) => {
                    (None, request.triggers.as_slice())
                }
                _ => (None, &[][..]),
            };
            first.into_iter().chain(remaining)
        }

        #[inline]
        pub fn active_player(state: &State) -> SeatId {
            state.active_player()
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
        pub(crate) use crate::data_ext::{
            CharacteristicFactsExt, DrawHistoryExt, DungeonJourneyExt, EventStateExt,
            PlayerSpeedExt, PrivateZoneLinkExt, StateDataExt, TriggerStateExt,
            ZoneContinuationExt, ZoneProposalExt,
        };
        pub(crate) use crate::life_replacement::TurnGainProhibitionExt;
        pub(crate) use np_card_program::artifacts::entry::{
            CounterReplacementConditionExt, DrawReplacementRuleExt, EntryCounterMeasureExt,
            EntryRuleExt, IntrinsicCounterTypeExt, LandCountMetricExt,
        };
    }
}

// Allow `super::*` inside extracted domain modules to resolve cleanly to `crate::events::*`.
#[cfg(feature = "native-game")]
pub(crate) use crate::events::{
    DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts, DrawMode, PaidDepartureKind,
    Subscription, Timing, Trigger, TriggerContext, TriggerId, TriggerReceiptId, TriggerSpec,
    ZoneArrival, ZoneContinuation, ZoneDraft, ZoneOptions, ZoneProgress, ZoneProposal,
    damage_dealer_attachment_observed, departure, emit, emit_caused, event_at, event_time,
    events_after, has_event_time, history, journal, library_disclosure, modifiers,
    replacement_order, subscriptions, tail,
};
