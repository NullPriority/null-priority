//! Authoritative request validation and game transition scheduling.
//!
//! Thin forwarding shim wiring `np-rules-scheduler-core` and
//! `np-rules-scheduler-flows` into `np-rules-native` via zero-sized host adapters.

pub(crate) mod core_host;
pub(crate) mod flows_host;

const CORE: core_host::RuntimeSchedulerCoreHost = core_host::RuntimeSchedulerCoreHost;
const FLOWS: flows_host::RuntimeSchedulerFlowsHost = flows_host::RuntimeSchedulerFlowsHost;

use np_rules_host_scheduler::facade as fc;

pub use np_rules_state_data::scheduler::NativeDecisionReceipt;

// --- Submodule shims (16 test-bearing files retain only shims + #[cfg(test)]) ---
pub(crate) mod child_cast;
pub(crate) mod choices;
pub(crate) mod continuation;
pub(crate) mod departed_turns;
pub(crate) mod entry;
pub(crate) mod execution;
pub(crate) mod locked_allocation;
pub(crate) mod opening;
pub(crate) mod phase_insertion;
pub(crate) mod placement;
pub(crate) mod replies;
pub(crate) mod rule_modes;
pub(crate) mod runestone;
pub(crate) mod stabilization;
pub(crate) mod turn;
pub(crate) mod turn_agenda;

// --- Pure inline modules re-exported directly from np-rules-host-scheduler::facade ---
pub(crate) use fc::{dungeon_disclosure, retarget_groups, types, yield_lifetime};

// --- Host-binding inline modules delegating to np-rules-host-scheduler::facade ---
pub(crate) mod cascade {
    use super::FLOWS;
    use crate::game::{artifacts::Catalog, events::{EventError, EventId, Trigger}, scheduler::{NativeDecisionReceipt, StackEntry, Work}, state::{SeatId, StackId, State}, wire::{Error, Offer, Selection}};
    pub use np_rules_host_scheduler::facade::cascade::{is_program, is_trigger, DECLINE_SLOT, PROGRAM};
    use np_rules_host_scheduler::facade::cascade as c;
    pub(crate) fn discover(s: &mut State, cat: &Catalog, cast: EventId) -> Result<(), EventError> { c::discover(&FLOWS, s, cat, cast) }
    pub(crate) fn validate_trigger(s: &State, cat: &Catalog, t: &Trigger) -> Result<(), EventError> { c::validate_trigger(&FLOWS, s, cat, t) }
    pub(crate) fn decision_offers(s: &State, cat: &Catalog, p: StackId, scan: EventId, a: SeatId) -> Result<Vec<Offer>, Error> { c::decision_offers(&FLOWS, s, cat, p, scan, a) }
    pub(crate) fn resolve(cat: &Catalog, s: &mut State, e: &StackEntry) -> Result<Work, Error> { c::resolve(&FLOWS, cat, s, e).map(super::flows_host::work_to_rt) }
    pub(crate) fn respond(s: &mut State, cat: &Catalog, p: StackId, scan: EventId, o: &Offer, sel: &Selection, g: &NativeDecisionReceipt) -> Result<Work, Error> { c::respond(&FLOWS, s, cat, p, scan, o, sel, g).map(super::flows_host::work_to_rt) }
    pub(crate) fn validate_history(s: &State, cat: &Catalog) -> Result<(), Error> { c::validate_history(&FLOWS, s, cat) }
    pub(crate) fn validate_stack(s: &State, cat: &Catalog, e: &StackEntry) -> Result<(), Error> { c::validate_stack(&FLOWS, s, cat, e) }
}

pub(crate) mod copied_choices {
    use super::FLOWS;
    use crate::game::{artifacts::Catalog, events::{EventId, ZoneArrival}, scheduler::StackEntry, state::{SeatId, State}, wire::{Error, Target}};
    pub use np_rules_host_scheduler::facade::copied_choices::{has_original_choices, recorded_x, stored_copy, Choices};
    use np_rules_host_scheduler::facade::copied_choices as cc;
    pub(crate) fn announced_x(cat: &Catalog, s: &State, e: &StackEntry) -> Option<u32> { cc::announced_x(&FLOWS, cat, s, e) }
    pub(crate) fn valid_original(s: &State, cat: &Catalog, e: &StackEntry) -> bool { cc::valid_original(&FLOWS, s, cat, e) }
    pub(crate) fn checked<'a>(cat: &Catalog, s: &'a State, e: &StackEntry, a: Option<&ZoneArrival>) -> Option<(EventId, &'a Choices)> { cc::checked(&FLOWS, cat, s, e, a) }
    pub(crate) fn paid_or_inherited_gift(cat: &Catalog, s: &State, e: &StackEntry) -> Result<Option<SeatId>, Error> { cc::paid_or_inherited_gift(&FLOWS, cat, s, e) }
    pub(crate) fn choices_to_copy(cat: &Catalog, s: &State, o: &StackEntry, c: SeatId, r: Option<&[Target]>) -> Result<Option<(EventId, Choices)>, Error> { cc::choices_to_copy(&FLOWS, cat, s, o, c, r) }
}

pub(crate) mod miracle {
    use super::FLOWS;
    use crate::game::{artifacts::{AbilityDefinition, Catalog}, events::{EventError, EventId, Trigger}, scheduler::StackEntry, state::{ObjectRef, SeatId, State}};
    pub use np_rules_host_scheduler::facade::miracle::{is_permission, Reveal, RevealExt2, TurnReveal, DECLINE, REVEAL};
    use np_rules_host_scheduler::facade::miracle as m;
    pub(crate) fn revealed(s: &State, a: SeatId, src: ObjectRef, card: &str, cause: EventId) -> bool { m::revealed(&FLOWS, s, a, src, card, cause) }
    pub(crate) fn permission<'a>(cat: &'a Catalog, def: &str) -> Option<&'a AbilityDefinition> { m::permission(&FLOWS, cat, def) }
    pub(crate) fn public_hand_source(s: &State, cat: &Catalog, src: ObjectRef) -> bool { m::public_hand_source(&FLOWS, s, cat, src) }
    pub(crate) fn request(s: &State, cat: &Catalog, a: SeatId, draw: EventId) -> Option<Reveal> { m::request(&FLOWS, s, cat, a, draw) }
    pub(crate) fn validate_trigger(s: &State, cat: &Catalog, t: &Trigger) -> Result<(), EventError> { m::validate_trigger(&FLOWS, s, cat, t) }
    pub(crate) fn is_entry(cat: &Catalog, e: &StackEntry) -> bool { m::is_entry(&FLOWS, cat, e) }
}

pub(crate) mod policies {
    use super::CORE;
    use crate::game::{state::{SeatId, State}, wire::Error};
    pub use np_rules_host_scheduler::facade::policies::{active_yield_for_seat, fork_timeline, priority_auto_pass_empty, ActiveYieldView, PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus, PriorityWindowOutcome};
    use np_rules_host_scheduler::facade::policies as p;
    pub(crate) fn clock_step(s: &State) -> crate::priority::yield_policy::Step { p::clock_step(&CORE, s) }
    pub(crate) fn edit_priority(s: &mut State, a: SeatId, e: &PriorityEdit) -> Result<PriorityEditReceipt, Error> { p::edit_priority(&CORE, s, a, e) }
    pub(crate) fn manual_active_main(s: &State, a: SeatId) -> bool { p::manual_active_main(&CORE, s, a) }
    pub(crate) fn priority_status(s: &State, a: SeatId) -> Result<PriorityStatus, Error> { p::priority_status(&CORE, s, a) }
    pub(crate) fn priority_window_clock(s: &State) -> crate::priority::yield_policy::WindowTime { p::priority_window_clock(&CORE, s) }
}

pub(crate) mod suspend {
    use super::FLOWS;
    use crate::game::{artifacts::{AbilityDefinition, Catalog}, events::{EventError, EventId, Trigger}, state::{ObjectRef, SeatId, State}, wire::Error};
    pub use np_rules_host_scheduler::facade::suspend::{is_permission, valid_live_count, DECLINE_SLOT};
    use np_rules_host_scheduler::facade::suspend as s;
    pub(crate) fn permission<'a>(cat: &'a Catalog, def: &str) -> Option<&'a AbilityDefinition> { s::permission(&FLOWS, cat, def) }
    pub(crate) fn finish_exile(cat: &Catalog, st: &mut State, a: SeatId, src: ObjectRef, c: EventId) -> Result<(), Error> { s::finish_exile(&FLOWS, cat, st, a, src, c) }
    pub(crate) fn hand_timing(cat: &Catalog, st: &State, a: SeatId, src: ObjectRef) -> Result<bool, Error> { s::hand_timing(&FLOWS, cat, st, a, src) }
    pub(crate) fn upkeep_candidates(st: &State, a: SeatId) -> Vec<(ObjectRef, u32)> { s::upkeep_candidates(&FLOWS, st, a) }
    pub(crate) fn validate_trigger(st: &State, cat: &Catalog, t: &Trigger) -> Result<(), EventError> { s::validate_trigger(&FLOWS, st, cat, t) }
}

pub(crate) mod stack_exile {
    use super::FLOWS;
    use crate::game::{artifacts::{Catalog, Operation}, scheduler::StackEntry, state::State, wire::Error};
    use np_rules_host_scheduler::facade::stack_exile as se;
    pub(crate) fn counter_opponents_stack_abilities(s: &mut State, cat: &Catalog, e: &StackEntry) -> Result<bool, Error> { se::counter_opponents_stack_abilities(&FLOWS, s, cat, e) }
    pub(crate) fn exile_stack_spells(s: &mut State, cat: &Catalog, e: &StackEntry, op: &Operation) -> Result<bool, Error> { se::exile_stack_spells(&FLOWS, s, cat, e, op) }
}

// --- Pure *Ext trait re-exports (19/26 take no host) ---
pub(crate) use self::child_cast::{ChildManaExt, ChildSelectionsExt};
pub(crate) use self::miracle::RevealExt2;
pub(crate) use self::opening::BottomCohortExt;
pub(crate) use self::phase_insertion::{BeginningInsertionsExt, ExtraCombatAgendaExt, InsertedPhaseKindExt};
pub(crate) use self::rule_modes::{IdenticalTriggerOrderExt, MulliganBottomTimingExt, PriorityFenceModeExt, SchedulerRuleModesExt};
pub(crate) use self::turn_agenda::{BoundarySkipEntryExt, BoundarySkipQueueExt, DelayedCleanupKindTurnAgendaExt, ScheduledEndCleanupQueueExt, TurnAgendaExt, TurnEntryExt};
pub(crate) use self::types::{PendingKindExt, SchedulerStateExt};

// --- Host-binding *Ext trait wrappers (7/26 bind CORE or FLOWS) ---
np_rules_host_scheduler::define_scheduler_ext_traits!(CORE, FLOWS, flows_host::work_to_rt);

// --- Public & pub(crate) re-exports preserving the exact runtime surface ---
pub use departed_turns::{DepartedTurnBoundary, TurnDeparture, has_departed_turn_visit_after};
pub use opening::{MulliganStatus, OpeningDecisionKind, OpeningDecisionScope, OpeningHandAction, OpeningHandActionKind, OpeningHandReply, mulligan_penalty, mulligan_round, mulligan_status, opening_decision_scope};
pub use phase_insertion::{ExtraCombatScheduleKind, PhaseBoundary};
pub(crate) use phase_insertion::{in_inserted_beginning, is_first_combat_phase_of_turn, schedule_extra_combat, should_untap_turn_attackers_at_beginning_combat};
pub use placement::stack_note;
pub use policies::{PriorityBoundary, PriorityEdit, PriorityEditReceipt, PriorityHoldView, PriorityStatus, PriorityWindowOutcome};
pub(crate) use policies::{ActiveYieldView, active_yield_for_seat, edit_priority, fork_timeline, manual_active_main, priority_auto_pass_empty, priority_status, priority_window_clock};
pub use replies::is_library_remainder_order;
pub use rule_modes::{IdenticalTriggerOrder, MulliganBottomTiming, SchedulerRuleModes};
pub use stabilization::{post_resolution_priority_seat, priority_concession_resume_from};
pub use turn::{active_player, apnap_order, apply_optional_untap_plan, classify_skip_resume, current_turn_entry, extra_turns, last_normal_turn_player, phase_index, resolve_step_skip, scheduled_turn_skips, step_occurrence, turn, turn_reversal_count, turn_start_skip_required, upkeep_completed, validate_optional_untap_sources};
pub(crate) use turn::{delayed_cleanup_for_token, schedule_extra_turn, schedule_turn_skip};
pub use turn_agenda::{BoundarySkipEntry, BoundarySkipQueue, DelayedCleanupKind, OptionalUntapPlan, OptionalUntapSource, ScheduledEndCleanupQueue, SkippableBoundary, TurnEntry, TurnEntryId, TurnGrantSource, TurnSkipResumeKind};
pub use types::{DecisionRole, Direction, LibraryPileReply, ProgramRef, PublicStackAnnouncement, SchedulerEvent, SchedulerState, StackConclusion, StackDisclosureBasis, StackEntry, StackKind, StackObject, Step, TurnState};
pub(crate) use types::{PendingDecision, PendingKind};
pub use yield_lifetime::PriorityOpportunityFacts;
pub(crate) use yield_lifetime::LIMIT_SLOTS as YIELD_LIMIT_SLOTS;
pub(crate) use retarget_groups::latest as latest_retarget_groups;
pub(crate) use stack_exile::{counter_opponents_stack_abilities, exile_stack_spells};
pub(crate) use choices::{damage_replacement_slot, damage_source_choice_slot, decode_damage_replacement, decode_damage_source_choice, decode_destruction_replacement, decode_optional_effect, destruction_replacement_slot, optional_effect_slot, priority_context};
pub(crate) use continuation::{expected_source_cost, validate_restored};
pub(crate) use entry::{decode_zone_choice, zone_choice_slot};
pub(crate) use execution::{DRIVE_GUARD_LIMIT, DriveOutcome, Work, counter_context_stack, counter_stack, drive_budgeted, move_spell_by_effect, read_ahead_allows_chapter_trigger, return_spell_to_hand};
pub(crate) use placement::{ProvisionalCast, begin_cast_placement, change_single_target, change_stack_targets, copy_stack_item_during_resolution, equivalent_trigger_order, original_source_transform_cause, public_stack_card, trigger_order_previews};
pub(crate) use super::events::TriggerReceiptId;

use super::actions;
use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{SeatId, State};
use super::wire::{Command, Decision, DecisionId, Error, Offer, OfferId, PaymentQuoteRequest, Transition};

// --- Top-level forwarding functions ---
pub use fc::top::{decision_kind, decision_owner, decision_role, pending_trigger_frames, priority_pass_count, stack};
pub(crate) use fc::invalid_state;
pub(crate) use fc::top::{miracle_reveal_source, validate_command_header};
pub(super) use fc::top::StagedResponse;

pub(crate) fn initialize(cat: &Catalog, s: &mut State) -> Result<(), Error> { fc::top::initialize(&CORE, cat, s) }
pub(crate) fn initialize_fixture(cat: &Catalog, s: &mut State) -> Result<(), Error> { fc::top::initialize_fixture(&CORE, cat, s) }
pub fn decision(cat: &Catalog, s: &State) -> Result<Option<Decision>, Error> { fc::top::decision(&CORE, cat, s) }
pub(crate) fn optional_effect_body<'a>(cat: &'a Catalog, s: &State, seat: SeatId) -> Option<(OfferId, &'a [super::artifacts::Operation])> { fc::top::optional_effect_body(&CORE, cat, s, seat) }
pub(crate) fn entry_prompt<'a>(cat: &Catalog, s: &'a State, v: SeatId) -> Result<Option<(OfferId, &'a events::ZoneChoice)>, Error> { fc::top::entry_prompt(&CORE, cat, s, v) }
pub(crate) fn library_prompt(cat: &Catalog, s: &State, v: SeatId) -> Result<Option<(OfferId, np_rules_scheduler_core::host::AuthorizedLibraryPrompt)>, Error> { fc::top::library_prompt(&CORE, cat, s, v) }
pub(crate) fn tomb_prompt(cat: &Catalog, s: &State, v: SeatId) -> Result<Option<np_rules_scheduler_core::host::TombPrompt>, Error> { fc::top::tomb_prompt(&CORE, cat, s, v) }
pub(crate) fn private_selection_prompt(cat: &Catalog, s: &State, v: SeatId) -> Result<Option<(OfferId, np_rules_scheduler_core::host::AuthorizedPrivatePrompt)>, Error> { fc::top::private_selection_prompt(&CORE, cat, s, v) }
pub(crate) fn submit(cat: &Catalog, s: &mut State, cmd: &Command) -> Result<Transition, Error> { fc::top::submit(&CORE, cat, s, cmd) }
pub(super) fn submit_issued(cat: &Catalog, s: &mut State, cmd: &Command, issued: &Decision) -> Result<Transition, Error> { fc::top::submit_issued(&CORE, cat, s, cmd, issued) }
pub(super) fn stage_response(cat: &Catalog, s: &mut State, cmd: &Command) -> Result<StagedResponse, Error> { fc::top::stage_response(&CORE, cat, s, cmd) }
pub(crate) fn quote_payment(cat: &Catalog, s: &State, a: SeatId, req: &PaymentQuoteRequest) -> Result<actions::PaymentQuote, Error> {
    let q = fc::top::quote_payment(&CORE, cat, s, a, req)?;
    let updates = q.updates.into_iter().map(|u| actions::QuoteDomainUpdate { slot: u.slot, domain: serde_json::from_value(u.domain).unwrap_or(actions::QuotedSlotDomain::Unchanged) }).collect();
    Ok(actions::PaymentQuote { next: q.next, can_finish: q.can_finish, price: q.price, updates })
}
pub(crate) fn draw_opening(cat: &Catalog, s: &mut State, seat: SeatId, count: usize, reason: events::OpeningDrawReason) -> Result<(), Error> {
    use np_rules_scheduler_core::host::OpeningDrawReason as R;
    let r = match reason { events::OpeningDrawReason::OpeningHand => R::OpeningHand, events::OpeningDrawReason::Mulligan => R::Mulligan, events::OpeningDrawReason::HandExileRedraw(ev) => R::HandExileRedraw(ev) };
    fc::top::draw_opening(&CORE, cat, s, seat, count, r)
}

#[cfg(test)]
mod tomb_resolution_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardType, ManaCost, fixture_ability,
        fixture_card_provenance, fixture_catalog_v6,
    };
    use crate::game::effects::{self, EffectDecision, EffectProgress};
    use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectId, ObjectRef, StackId, Zone,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue, Selection, Target};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const BEAR: &str = "e00d0000-0000-0000-0000-000000000001";
    const MACHINE: &str = "e00d0000-0000-0000-0000-000000000002";

    fn fixture(index: u8) -> (State, Catalog, StackEntry) {
        let card = |id: &str, types| CardDefinition {
            id: id.into(), name: id.into(), card_types: types, subtypes: vec![],
            power: Some(2), toughness: Some(2), keywords: vec![], colors: vec![],
            color_identity: vec![], layout: Default::default(), secondary_face: None,
            legendary: false, basic: false, snow: false, world: false, token: false,
            mana_cost: Some(ManaCost { generic: 2, colored: [0; 6] }),
            aura_enchant: None, saga_final_chapter: None, source: fixture_card_provenance(),
            abilities: vec![fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![])],
        };
        let mut catalog = fixture_catalog_v6(vec![
            card(BEAR, vec![CardType::Creature]),
            card(MACHINE, vec![CardType::Artifact, CardType::Creature]),
        ]).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let piece = |id: &str, owner, zone| FixtureCard {
            definition: id.into(), owner, controller: owner, zone, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "Tomb resolution".into(), seed: 19, config: GameConfig::default(), first_player: A,
            players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![piece(BEAR, A, Zone::Hand), piece(BEAR, B, Zone::Hand),
                piece(BEAR, A, Zone::Battlefield), piece(MACHINE, B, Zone::Battlefield)],
        }).unwrap();
        let (card, ability) = catalog.dungeon_room(DungeonRoomRef::new(DungeonId::Tomb, index)).unwrap();
        // A copy retains the original object reference even after the dungeon leaves.
        let entry = StackEntry {
            id: StackId(1), instruction: 0, targets_checked: true,
            trigger_context: events::TriggerContext::None, trigger_source_damage: None,
            trigger_occurrence: None, public_announcement: None, paid_cost: None, action_announcement: None,
            note: None, previous_effect_result: None, triggered_modes: vec![], counter_target_snapshot: None,
            ward_payment: None, triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, is_copy: true, reflexive_body: vec![], reflexive_paid_x: None,
            object: StackObject {
                controller: A, kind: StackKind::TriggeredAbility,
                source: Some(ObjectRef { id: ObjectId(111), incarnation: 1 }),
                program: ProgramRef { card: card.id.clone(), ability: Some(ability.id.clone()) },
                targets: vec![],
            },
        };
        state.scheduler.next_stack = 1;
        state.scheduler.stack.push(entry.clone());
        (state, catalog, entry)
    }

    fn pending(progress: EffectProgress) -> EffectDecision {
        let EffectProgress::Pending(decision) = progress else { panic!("expected decision") };
        decision
    }

    fn reply(state: &mut State, catalog: &Catalog, entry: &StackEntry,
             decision: &EffectDecision, actor: SeatId, pick: Option<ObjectRef>) -> Result<EffectProgress, Error> {
        let selected: Vec<ObjectRef> = pick.into_iter().collect();
        let selection = Selection { choices: vec![ChoiceInput {
            slot: replies::SELECTION_CARDS.into(),
            values: selected.iter().map(|&object| ChoiceValue::Target { target: Target::Object { object } }).collect(),
        }] };
        let grant = NativeDecisionReceipt {
            actor, revision: state.revision(), decision: DecisionId(state.scheduler.next_decision),
            event: None, approved_optional: false, private_objects: selected,
            submitted_child_reply: None, submitted_child_action: None,
        };
        effects::resume_instruction(state, catalog, entry, decision.continuation.clone(), &selection, &grant)
    }

    #[test]
    fn tomb_veils_hides_hand_and_waits_for_all_players_before_moving_cards() {
        let (mut state, catalog, entry) = fixture(1);
        let hand = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        assert_eq!(first.actor, A);
        let before = state.clone();
        assert!(reply(&mut state, &catalog, &entry, &first, B, Some(hand)).is_err());
        assert_eq!(state, before);
        let mut second = pending(reply(&mut state, &catalog, &entry, &first, A, Some(hand)).unwrap());
        assert_eq!(second.actor, B);
        assert_eq!(state.object(hand).unwrap().zone, Zone::Hand);
        assert_eq!(second.continuation.tomb_prompt().unwrap().prior, vec![(A, true, None)]);
        second.continuation = serde_json::from_slice(&serde_json::to_vec(&second.continuation).unwrap()).unwrap();
        effects::validate_continuation(&state, &catalog, &entry, &second.continuation).unwrap();
        assert!(matches!(reply(&mut state, &catalog, &entry, &second, B, None).unwrap(), EffectProgress::Complete(_)));
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 1);
        assert_eq!(state.player(A).unwrap().life, 40);
        assert_eq!(state.player(B).unwrap().life, 38);
    }

    #[test]
    fn tomb_sandfall_defers_sacrifices_and_exposes_only_public_picks() {
        let (mut state, catalog, entry) = fixture(2);
        let permanent = state.battlefield().find(|card| card.controller == A).unwrap().reference();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        let second = pending(reply(&mut state, &catalog, &entry, &first, A, Some(permanent)).unwrap());
        assert_eq!(second.continuation.tomb_prompt().unwrap().prior, vec![(A, true, Some(permanent))]);
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert!(reply(&mut state, &catalog, &entry, &second, B, Some(permanent)).is_err());
        reply(&mut state, &catalog, &entry, &second, B, None).unwrap();
        let receipt = events::departure(&state, permanent).unwrap();
        assert_eq!(receipt.before.controller, A);
        assert_eq!(receipt.destination, Zone::Graveyard);
        assert!(matches!(receipt.cause, events::DepartureCause::Move));
        assert!(matches!(
            &events::event_at(&state, receipt.event).unwrap().kind,
            events::EventKind::ZoneChanged { from: Some(object), details: Some(details), .. }
                if *object == permanent && details.sacrificed
        ));
        assert_eq!(state.player(B).unwrap().life, 38);
    }

    #[test]
    fn tomb_oubliette_discards_before_distinct_creature_and_artifact_choices() {
        let (mut state, catalog, entry) = fixture(3);
        let hand = state.card(state.objects_in(A, Zone::Hand)[0]).unwrap().reference();
        let creature = state.battlefield().find(|card| card.controller == A).unwrap().reference();
        let artifact = state.battlefield().find(|card| card.controller == B).unwrap().reference();
        state.change_control(artifact, A).unwrap();
        let first = pending(effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap());
        assert!(reply(&mut state, &catalog, &entry, &first, A, None).is_err());
        let roles = pending(reply(&mut state, &catalog, &entry, &first, A, Some(hand)).unwrap());
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 1);
        assert!(reply(&mut state, &catalog, &entry, &roles, A, Some(artifact)).is_err());
        let next = pending(reply(&mut state, &catalog, &entry, &roles, A, Some(creature)).unwrap());
        assert_eq!(state.object(creature).unwrap().zone, Zone::Battlefield);
        assert!(matches!(reply(&mut state, &catalog, &entry, &next, A, Some(artifact)).unwrap(), EffectProgress::Complete(_)));
        assert_eq!(state.objects_in(A, Zone::Graveyard).len(), 2);
        assert_eq!(state.objects_in(B, Zone::Graveyard).len(), 1);
    }
}
