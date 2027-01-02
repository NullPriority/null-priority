//! Thin forwarding shim over `np_rules_scheduler_core::scheduler::execution`.

pub use np_rules_scheduler_core::scheduler::execution::{DRIVE_GUARD_LIMIT, DriveOutcome, Work};
use np_rules_scheduler_core::scheduler::execution as co;
use super::CORE;
use crate::game::artifacts::{Catalog, attachment::AuraEnchant};
use crate::game::attachments::AuraEntryProgress;
use crate::game::events::{EventId, ZoneArrival};
use crate::game::scheduler::{NativeDecisionReceipt, PendingKind, SchedulerEvent, StackEntry};
use crate::game::state::{LibraryPosition, SeatId, StackId, State, Zone};
use crate::game::wire::{Command, DecisionId, Error, OfferId, Selection};

pub(crate) fn drive_budgeted(catalog: &Catalog, state: &mut State, work: Work, budget: u32, guard_used: &mut u32) -> Result<(DriveOutcome, u32), Error> {
    co::drive_budgeted(&CORE, catalog, state, work, budget, guard_used)
}
pub(super) fn drive(catalog: &Catalog, state: &mut State, work: Work) -> Result<(), Error> {
    co::drive(&CORE, catalog, state, work)
}
pub(super) fn run_response(catalog: &Catalog, state: &mut State, pending: crate::game::scheduler::PendingDecision, offer: &crate::game::wire::Offer, offered: &[crate::game::wire::Offer], selection: &Selection, grant: NativeDecisionReceipt) -> Result<Work, Error> {
    co::run_response(&CORE, catalog, state, pending, offer, offered, selection, grant)
}
pub(crate) fn counter_stack(catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
    co::counter_stack(&CORE, catalog, state, resolving, target)
}
pub(crate) fn counter_context_stack(catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
    co::counter_context_stack(&CORE, catalog, state, resolving, target)
}
pub(crate) fn move_spell_by_effect(catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: crate::game::artifacts::instruction::MixedOwnerDestination) -> Result<bool, Error> {
    co::move_spell_by_effect(&CORE, catalog, state, resolving, target, destination)
}
pub(crate) fn return_spell_to_hand(catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
    co::return_spell_to_hand(&CORE, catalog, state, resolving, target)
}
pub(crate) fn read_ahead_allows_chapter_trigger(has_read_ahead: bool, entered_turn: Option<u64>, current_turn: u64, prev_lore: u32, new_lore: u32, chapter: u8) -> bool {
    co::read_ahead_allows_chapter_trigger(has_read_ahead, entered_turn, current_turn, prev_lore, new_lore, chapter)
}
pub(super) fn granted_split_second_active(catalog: &Catalog, state: &State) -> bool {
    co::granted_split_second_active(&CORE, catalog, state)
}
pub(super) fn advance_after_mana(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    co::advance_after_mana(&CORE, catalog, state)
}
pub(super) fn finish_resolution(catalog: &Catalog, state: &mut State, entry: &StackEntry, resolved: bool) -> Result<Work, Error> {
    co::finish_resolution(&CORE, catalog, state, entry, resolved)
}
pub(super) fn commit_countered_stack_action(catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId) -> Result<bool, Error> {
    co::commit_countered_stack_action(&CORE, catalog, state, resolving, target)
}
pub(super) fn record_stack_terminal(catalog: &Catalog, state: &mut State, entry: &StackEntry, arrival: Option<&ZoneArrival>, terminal: SchedulerEvent) -> Result<EventId, Error> {
    co::record_stack_terminal(&CORE, catalog, state, entry, arrival, terminal)
}
pub(super) fn spell_aura_enchant(catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<AuraEnchant> {
    co::spell_aura_enchant(&CORE, catalog, state, entry)
}
pub(super) fn prepare_aura_spell_placement(catalog: &Catalog, state: &State, entry: &StackEntry, enchant: &AuraEnchant) -> Result<AuraEntryProgress, Error> {
    match co::prepare_aura_spell_placement(&CORE, catalog, state, entry, enchant)? {
        np_rules_scheduler_core::host::AuraEntryProgress::Attach(a) => Ok(AuraEntryProgress::Attach(crate::game::attachments::PreparedAuraAttachment {
            source: a.source,
            origin: a.origin,
            controller: a.controller,
            recipient: a.recipient,
            placement: match a.placement {
                np_rules_scheduler_core::host::AuraPlacement::Spell => crate::game::attachments::AuraPlacement::Spell,
                np_rules_scheduler_core::host::AuraPlacement::Effect => crate::game::attachments::AuraPlacement::Effect,
            },
        })),
        np_rules_scheduler_core::host::AuraEntryProgress::Choose(c) => Ok(AuraEntryProgress::Choose(c)),
        np_rules_scheduler_core::host::AuraEntryProgress::NoEntry(f) => Ok(AuraEntryProgress::NoEntry(match f {
            np_rules_scheduler_core::host::AuraEntryFailure::RemainInOrigin => crate::game::attachments::AuraEntryFailure::RemainInOrigin,
            np_rules_scheduler_core::host::AuraEntryFailure::StackToOwnersGraveyard => crate::game::attachments::AuraEntryFailure::StackToOwnersGraveyard,
        })),
    }
}

#[cfg(test)]
use np_rules_scheduler_core::scheduler::execution::zone_refs;
#[cfg(test)]
fn partition_untap_targets(state: &State, refs: Vec<crate::game::state::ObjectRef>) -> Result<(Vec<crate::game::state::ObjectRef>, Vec<crate::game::state::ObjectRef>), Error> {
    co::partition_untap_targets(&CORE, state, refs)
}
#[cfg(test)]
fn begin_turn(catalog: &Catalog, state: &mut State, fixture: bool) -> Result<Work, Error> {
    co::begin_turn(&CORE, catalog, state, fixture)
}
#[cfg(test)]
fn enter_step(catalog: &Catalog, state: &mut State, step: crate::game::scheduler::Step) -> Result<Work, Error> {
    co::enter_step(&CORE, catalog, state, step)
}
#[cfg(test)]
fn untap_battlefield(catalog: &Catalog, state: &mut State, active: SeatId) -> Result<(), Error> {
    co::untap_battlefield(&CORE, catalog, state, active)
}
#[cfg(test)]
fn resolve_one(catalog: &Catalog, state: &mut State) -> Result<Work, Error> {
    co::resolve_one(&CORE, catalog, state)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use super::super::types::AfterChecks;
    use super::super::{
        StackKind, Step, active_player, apnap_order, stack,
    };
    use np_rules_scheduler_core::scheduler::stabilization::{check_priority, retire_priority};
    use crate::game::artifacts::untap_rule::{
        UntapPublicCondition, UntapStepRule, UntapStepRuleKind, UntapSubject,
    };
    mod placement {
        use super::super::super::CORE;
        use super::super::super::types::AfterChecks;
        use crate::game::artifacts::Catalog;
        use crate::game::events::{Trigger, TriggerId, TriggerOrder};
        use crate::game::scheduler::execution::Work;
        use crate::game::state::{SeatId, StackId, State};
        use crate::game::wire::{ChoiceSlot, Error, Target};
        use np_rules_scheduler_core::scheduler::placement as p;
        pub fn place_waiting(catalog: &Catalog, state: &mut State, resume: AfterChecks, recheck: bool) -> Result<Work, Error> {
            p::place_waiting(&CORE, catalog, state, resume, recheck)
        }
        pub fn order_batch(catalog: &Catalog, state: &mut State, request: &TriggerOrder, order: &[TriggerId], resume: AfterChecks) -> Result<Work, Error> {
            p::order_batch(&CORE, catalog, state, request, order, resume)
        }
        pub fn place_batch(catalog: &Catalog, state: &mut State, triggers: Vec<Trigger>, resume: AfterChecks) -> Result<Work, Error> {
            p::place_batch(&CORE, catalog, state, triggers, resume)
        }
        pub fn target_slots(catalog: &Catalog, state: &State, trigger: &Trigger) -> Result<Option<Vec<ChoiceSlot>>, Error> {
            p::target_slots(&CORE, catalog, state, trigger)
        }
        pub fn copy_stack_item(catalog: &Catalog, state: &mut State, original_id: StackId, controller: SeatId, override_targets: Option<Vec<Target>>) -> Result<Option<StackId>, Error> {
            p::copy_stack_item(&CORE, catalog, state, original_id, controller, override_targets)
        }
    }
    use crate::game::actions;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_with_tokens,
    };
    use crate::game::effects;
    use crate::game::events;
    use crate::game::layers;
    use crate::game::sba;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef};
    use crate::game::wire::ErrorCode;

    fn creature_def(id: &str) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn stun_counter_untap_partition_follows_cr_122_1d() {
        let id = "20000000-0000-0000-0000-000000000001";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let card = |tapped| FixtureCard {
            definition: id.into(),
            owner: a,
            controller: a,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "stun-partition".into(),
                seed: 1,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![card(true), card(true), card(false), card(false)],
            },
        )
        .unwrap();
        let refs = zone_refs(&state, a, Zone::Battlefield).unwrap();
        assert_eq!(refs.len(), 4);
        let [tapped_stun, tapped_plain, untapped_stun, untapped_plain] =
            [refs[0], refs[1], refs[2], refs[3]];
        state.add_counters(tapped_stun, "stun", 2).unwrap();
        state.add_counters(untapped_stun, "stun", 1).unwrap();
        assert!(state.object(tapped_plain).unwrap().tapped);
        assert!(!state.object(untapped_plain).unwrap().tapped);
        let (untapping, stun_removals) = partition_untap_targets(&state, refs).unwrap();
        assert_eq!(untapping, vec![tapped_plain]);
        assert_eq!(stun_removals, vec![tapped_stun]);
        assert!(zone_refs(&state, b, Zone::Battlefield).unwrap().is_empty());
    }

    fn stack_entry(
        id: StackId,
        controller: SeatId,
        kind: StackKind,
        source: Option<ObjectRef>,
        card_id: &str,
        ability: Option<&str>,
        targets: Vec<crate::game::wire::Target>,
        ward_payment: Option<actions::WardPaymentCost>,
    ) -> StackEntry {
        StackEntry {
            id,
            trigger_context: events::TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            ward_payment,
            counter_target_snapshot: None,
            is_copy: false,
            object: super::super::types::StackObject {
                controller,
                kind,
                source,
                program: super::super::types::ProgramRef {
                    card: card_id.into(),
                    ability: ability.map(Into::into),
                },
                targets,
            },
            instruction: 0,
            targets_checked: false,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    #[test]
    fn ward_resolve_one_issues_payment_and_resolves_when_bound_item_is_gone() {
        let id = "20000000-0000-0000-0000-000000000002";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "ward-resolve-test".into(),
                seed: 2,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: a,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let ward_source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let cost = actions::WardPaymentCost::PayLife { amount: 2 };

        // Live target on stack -> issues PendingKind::WardPayment to target's controller.
        let target_entry = stack_entry(
            StackId(1),
            b,
            StackKind::ActivatedAbility,
            Some(ward_source),
            id,
            Some(&format!("{id}:spell")),
            Vec::new(),
            None,
        );
        let mut ward_entry = stack_entry(
            StackId(2),
            a,
            StackKind::TriggeredAbility,
            Some(ward_source),
            id,
            Some(&format!("{id}:ward")),
            Vec::new(),
            Some(cost),
        );
        ward_entry.trigger_context = events::TriggerContext::Ward { against: StackId(1), actor: b };
        state.scheduler.stack = vec![target_entry, ward_entry.clone()];
        match resolve_one(&catalog, &mut state).unwrap() {
            Work::Issue(payer, PendingKind::WardPayment(request)) => {
                assert_eq!(payer, b);
                assert_eq!(request.payer, b);
                assert_eq!(request.resolving, StackId(2));
                assert_eq!(request.target_spell, StackId(1));
                assert_eq!(request.ward_source, ward_source);
                assert_eq!(request.cost, cost);
            }
            _ => panic!("expected PendingKind::WardPayment"),
        }
        assert!(state.scheduler.stack.last().unwrap().targets_checked);

        // A removed stack item leaves the Ward trigger with no payment or counter to perform.
        state.scheduler.stack = vec![ward_entry];
        let before = events::tail(&state);
        match resolve_one(&catalog, &mut state).unwrap() {
            Work::Check(_) => {}
            _ => panic!("expected completion when the bound stack item left"),
        }
        assert!(state.scheduler.stack.is_empty());
        assert!(events::events_after(&state, before).iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::Scheduler(SchedulerEvent::StackResolved { stack })
                    if stack == StackId(2)
            )
        }));
    }

    fn venture_room(catalog: &Catalog, state: &mut State, seat: SeatId, choice: Option<&str>) {
        use crate::game::effects::dungeon::{rooms, tests::pick, VentureProgress};
        match (rooms::begin(catalog, state, seat).unwrap(), choice) {
            (VentureProgress::Pending(request), Some(id)) => {
                rooms::resume(catalog, state, request, &pick(id), seat).unwrap();
            }
            (VentureProgress::Complete(_), None) => {}
            _ => panic!("venture did not follow the pinned room exits"),
        }
    }

    fn room_stack_fixture(
        definitions: Vec<CardDefinition>, cards: Vec<FixtureCard>, route: &[Option<&str>], room: u8,
    ) -> crate::game::Game {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
        use std::sync::Arc;

        let a = SeatId(0);
        let mut catalog = fixture_catalog_v6(definitions).unwrap();
        catalog.install_dungeon_test_programs().unwrap();
        let goal = catalog.dungeon_room(DungeonRoomRef::new(DungeonId::MadMage, room))
            .unwrap().1.id.clone();
        let catalog = Arc::new(catalog);
        let mut game = crate::game::Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: format!("mad-mage-room-{room}"),
            seed: 9,
            first_player: a,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards,
        }).unwrap();
        // Set up already committed ventures before opening the room's decision.
        // Place from the engine's real pending triggers, with the desired room last.
        let state = &mut game.state;
        state.scheduler.pending = None;
        state.scheduler.turn.priority = None;
        state.scheduler.passes.clear();
        for &choice in route {
            venture_room(&catalog, state, a, choice);
        }
        let order = apnap_order(state);
        let events::TriggerProgress::Awaiting(request) = events::next_triggers(state, &order).unwrap()
            else { panic!("expected a group of real room triggers") };
        let mut ids = request.triggers.iter().filter(|t| t.ability != goal).map(|t|t.id).collect::<Vec<_>>();
        ids.push(request.triggers.iter().find(|t|t.ability == goal).unwrap().id);
        let triggers = events::order_triggers(state, &request, &ids).unwrap();
        let work = placement::place_batch(&catalog, state, triggers, AfterChecks::Priority { anchor: a }).unwrap();
        assert!(matches!(work, Work::PlaceWaiting { .. }));
        assert_eq!(stack(state).last().unwrap().object.program.ability.as_ref(), Some(&goal));
        game
    }

    fn room_play_fixture(
        definitions: Vec<CardDefinition>, cards: Vec<FixtureCard>, route: &[Option<&str>], room: u8,
    ) -> crate::game::Game {
        let mut game = room_stack_fixture(definitions, cards, route, room);
        let work = resolve_one(&game.catalog, &mut game.state).unwrap();
        assert!(matches!(work, Work::Issue(_, _)));
        drive(&game.catalog, &mut game.state, work).unwrap();
        game
    }

    fn room_choice(slot: &str, id: &str) -> crate::game::wire::Selection {
        use crate::game::wire::{ChoiceInput, ChoiceValue, Selection};
        Selection { choices: vec![ChoiceInput {
            slot: slot.into(), values: vec![ChoiceValue::Option { id: id.into() }],
        }] }
    }

    fn room_reply(
        game: &crate::game::Game, identify: impl Fn(&crate::game::wire::Action) -> bool,
        selection: crate::game::wire::Selection,
    ) -> crate::game::wire::Command {
        use crate::game::wire::{Command, Viewer};
        let actor = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
        let offer = decision.offers.iter().find(|offer| identify(&offer.action)).unwrap();
        Command { pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
            offer_id: offer.id, selection }
    }

    #[test]
    fn siege_queues_one_defeat_and_casts_the_exact_reverse_for_the_trigger_controller() {
        use crate::game::artifacts::{
            CardFaceDefinition, CardLayout, CounterKind, EntryRule, ObjectPredicate, Operation,
            TriggerEvent, entry::IntrinsicCounterType, fixture_catalog_v6,
        };
        use crate::game::events::{
            Cardinality, CounterDirection, ResolvedCounterLeg, SourceRoster, SubjectRelation,
            Subscription, Timing, ZoneProposal,
        };
        use crate::game::state::{FaceState, Zone};
        use crate::game::wire::{Action, OfferId, Selection, Viewer};
        use std::sync::Arc;

        const SIEGE: &str = "46000000-0000-4000-8000-000000000071";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut siege = creature_def(SIEGE);
        siege.layout = CardLayout::Transform;
        siege.name = "Siege Fixture".into();
        siege.card_types = vec![CardType::Battle];
        siege.subtypes = vec!["siege".into()];
        siege.power = None;
        siege.toughness = None;
        siege.abilities.push(fixture_ability(
            format!("{SIEGE}:entry"), AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense, amount: 2,
                    required_type: Some(IntrinsicCounterType::Battle),
                },
            }, vec![], vec![],
        ));
        siege.abilities.push(fixture_ability(
            format!("{SIEGE}:defeat"), AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        owner_only: false,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                        counter: Some("defense".into()), last_only: true, exile_source: false,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }),
            }, vec![], vec![Operation::SiegeDefeatCast],
        ));
        let spell = format!("{SIEGE}:spell:Reverse");
        siege.secondary_face = Some(CardFaceDefinition {
            face_id: "Reverse".into(), name: "Reverse".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(3), toughness: Some(3), loyalty: None, defense: None, keywords: vec![],
            colors: vec![ManaColor::Green], mana_cost: None, aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![fixture_ability(spell.clone(), AbilityKind::Spell, vec![], vec![])],
        });
        let mut invalid = siege.clone();
        invalid.secondary_face.as_mut().unwrap().abilities.clear();
        assert!(fixture_catalog_v6(vec![invalid]).is_err());
        let catalog = Arc::new(fixture_catalog_v6(vec![siege]).unwrap());
        let mut game = crate::game::Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "siege-defeat".into(), seed: 9, first_player: a, config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
            ],
            cards: vec![FixtureCard {
                definition: SIEGE.into(), owner: b, controller: b,
                zone: Zone::Hand, tapped: false, commander: false,
            }],
        }).unwrap();
        // Stage the committed zone and counter events between priority windows.
        let opening = game.state.scheduler.pending.take().unwrap();
        assert!(matches!(opening.kind, PendingKind::Priority));
        retire_priority(&mut game.state);
        let original = game.state.cards().find(|card| card.definition == SIEGE).unwrap().reference();
        let proposal = ZoneProposal::for_object(&game.state, original, Zone::Battlefield, Some(a)).unwrap();
        let battle = events::move_zone(&mut game.state, &catalog, proposal).unwrap().object;
        assert_eq!(game.state.object(battle).unwrap().battle_protector, Some(b));
        let remove = |game: &mut crate::game::Game| {
            let prepared = events::prepare_resolved_counters(&game.state, vec![ResolvedCounterLeg {
                object: battle, counter: CounterKind::Defense, direction: CounterDirection::Remove,
                amount: 1, cause: None,
            }]).unwrap();
            events::commit_counters_with_catalog(&mut game.state, &catalog, prepared).unwrap();
        };
        remove(&mut game);
        assert!(!events::has_waiting_triggers(&game.state));
        remove(&mut game);
        assert!(events::has_waiting_triggers(&game.state));
        drive(&catalog, &mut game.state, Work::Check(AfterChecks::Priority { anchor: a })).unwrap();
        let [defeat] = stack(&game.state) else {
            panic!("expected one Siege defeat trigger");
        };
        assert_eq!(defeat.object.source, Some(battle));
        assert_eq!(defeat.object.controller, a);
        let parent = defeat.id;
        let queued = game.snapshot();
        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| matches!(action, Action::Pass), Selection::default());
            game.submit(&command).unwrap();
        };
        let mut departed = crate::game::Game::restore(Arc::clone(&catalog), queued.clone()).unwrap();
        let proposal = ZoneProposal::for_object(&departed.state, battle, Zone::Hand, None).unwrap();
        events::move_zone(&mut departed.state, &catalog, proposal).unwrap();
        pass(&mut departed);
        pass(&mut departed);
        assert!(stack(&departed.state).is_empty());
        assert!(departed.state.objects_in(b, Zone::Exile).is_empty());

        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(a));
        let exiled = game.state.cards().find(|card| card.definition == SIEGE).unwrap().reference();
        assert_eq!(game.state.object(exiled).unwrap().zone, Zone::Exile);
        assert_eq!(game.state.object(exiled).unwrap().owner, b);
        assert_eq!(game.state.face_state(exiled), Some(FaceState::Front));
        let mut ungranted = game.state.clone();
        let direct = ZoneProposal::for_object(&ungranted, exiled, Zone::Stack, Some(a)).unwrap();
        let denied = crate::game::wire::Error::from(
            events::move_zone(&mut ungranted, &catalog, direct).unwrap_err(),
        );
        assert_eq!(denied.code, crate::game::wire::ErrorCode::UnsupportedCapability);
        assert!(denied.detail.contains("exact consumed exile permission"));
        assert_eq!(ungranted.object(exiled).unwrap().zone, Zone::Exile);
        let cast = room_reply(&game, |action| matches!(action, Action::Cast { source, ability }
            if *source == exiled && ability == &spell), Selection::default());
        let before = game.snapshot();
        let mut forged = cast.clone();
        forged.pilot = b;
        assert!(game.submit(&forged).is_err());
        forged.pilot = a;
        forged.offer_id = OfferId(9);
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), before);

        let mut declined = crate::game::Game::restore(Arc::clone(&catalog), before.clone()).unwrap();
        let decline = room_reply(&declined, |action| matches!(action, Action::Choose),
            room_choice("siege_decline", "decline"));
        declined.submit(&decline).unwrap();
        assert_eq!(declined.state.object(exiled).unwrap().zone, Zone::Exile);
        let priority = declined.decision_owner().unwrap();
        assert!(declined.observe(Viewer::Seat(priority)).unwrap().decision.unwrap().offers.iter().all(
            |offer| !matches!(&offer.action, Action::Cast { source, .. } if *source == exiled)
        ));

        let mut restored = crate::game::Game::restore(Arc::clone(&catalog), before).unwrap();
        assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let child = stack(&game.state).last().unwrap();
        assert_ne!(child.id, parent);
        assert_eq!(child.object.program.ability.as_ref(), Some(&spell));
        assert_eq!(child.object.controller, a);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
        let source = child.object.source.unwrap();
        assert_eq!(game.state.object(source).unwrap().owner, b);
        assert_eq!(game.state.face_state(source), Some(FaceState::Back));
        let mut detached = game.state.clone();
        detached
            .scheduler
            .stack
            .last_mut()
            .and_then(|entry| entry.paid_cost.as_mut())
            .unwrap()
            .declaration
            .resolution_parent = None;
        let detached = detached.snapshot(catalog.fingerprint()).restore(&catalog);
        assert!(matches!(
            detached,
            Err(crate::game::state::StateError::InvalidSnapshot(
                "foreign-owned stack card has no spent exile permission"
            ))
        ));
        crate::game::Game::restore(Arc::clone(&catalog), game.snapshot()).unwrap();
        pass(&mut game);
        pass(&mut game);
        let reverse = game.state.cards().find(|card| card.definition == SIEGE).unwrap();
        assert_eq!(reverse.zone, Zone::Battlefield);
        assert_eq!(reverse.controller, a);
        assert_eq!(reverse.face_state(), FaceState::Back);
        assert!(reverse.battle_protector.is_none());
        crate::game::Game::restore(catalog, game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_reuses_the_phyrexian_choice_and_required_discard_on_restore() {
        use crate::game::artifacts::cost::{CostSpec, ExtendedManaCost, ObjectCost, PrintedSymbolPayment, SpecialManaSymbol};
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection};
        use std::sync::Arc;

        const SPELL: &str = "46000000-0000-4000-8000-00000000008a";
        const FODDER: &str = "46000000-0000-4000-8000-00000000008b";
        let a = SeatId(0);
        let b = SeatId(1);
        let mut child = creature_def(SPELL);
        child.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        child.colors = vec![ManaColor::Green];
        child.color_identity = child.colors.clone();
        child.abilities[0].costs = Some(CostSpec {
            objects: vec![ObjectCost::Discard],
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Phyrexian { color: ManaColor::Green, life_cost: 2 }],
                x_count: 0,
            }),
            ..Default::default()
        });
        let card = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner, zone,
            tapped: false, commander: false,
        };
        let mut game = room_play_fixture(vec![child, creature_def(FODDER)], vec![
            card(SPELL, a, Zone::Library), card(FODDER, a, Zone::Hand), card(FODDER, b, Zone::Hand),
        ], &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5);
        let source = game.state.cards().find(|card| card.definition == SPELL).unwrap().reference();
        let payment = |owner| game.state.cards().find(|card| card.definition == FODDER && card.owner == owner).unwrap().reference();
        let (ours, theirs) = (payment(a), payment(b));
        let selection = |object| Selection { choices: vec![ChoiceInput {
            slot: "cost_0".into(), values: vec![ChoiceValue::CostObject { object }],
        }] };
        let cast = |action: &Action| matches!(action, Action::Cast { source: cast, .. } if *cast == source);
        let bad = room_reply(&game, cast, selection(theirs));
        let good = room_reply(&game, cast, selection(ours));
        let saved = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), saved);
        let mut replay = crate::game::Game::restore(Arc::clone(&game.catalog), saved).unwrap();
        assert_eq!(game.submit(&good).unwrap().events, replay.submit(&good).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        assert_eq!(game.state.player(a).unwrap().life, 38);
        assert_eq!(game.state.object(theirs).unwrap().zone, Zone::Hand);
        let paid = stack(&game.state).last().unwrap().paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.printed_symbol, Some(PrintedSymbolPayment::Life));
        assert_eq!(paid.declaration.objects[0].object, ours);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_offers_the_bound_awaken_program_at_its_alternate_price() {
        use crate::game::artifacts::{ActivationSpec, CastMethod, Operation, awaken};
        use crate::game::artifacts::cast_permissions::CastPermission;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target};
        use std::sync::Arc;

        const SPELL: &str = "46000000-0000-4000-8000-00000000008c";
        const LAND: &str = "46000000-0000-4000-8000-00000000008d";
        let a = SeatId(0);
        let mut child = creature_def(SPELL);
        child.card_types = vec![CardType::Sorcery];
        child.power = None;
        child.toughness = None;
        child.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        child.abilities[0].id = format!("{SPELL}:spell:front");
        child.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
        let awakened = format!("{SPELL}:spell:front:awaken");
        let paid_program = awaken::paid_program(&child.abilities[0], awakened.clone(),
            ManaCost { generic: 0, colored: [0, 0, 0, 0, 1, 0] }, 2).unwrap();
        child.abilities.push(paid_program);
        child.abilities.push(fixture_ability(format!("{SPELL}:buyback"),
            AbilityKind::CastPermission { permission: CastPermission::Buyback {
                mana: ManaCost { generic: 1, colored: [0; 6] }, additional_costs: vec![],
            }}, vec![], vec![]));

        let mut land = creature_def(LAND);
        land.card_types = vec![CardType::Land];
        land.subtypes = vec!["forest".into()];
        land.name = "Forest".into();
        land.basic = true;
        land.power = None;
        land.toughness = None;
        land.mana_cost = None;
        land.colors.clear();
        land.abilities = vec![fixture_ability(format!("{LAND}:mana"), AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        }, vec![], vec![])];
        let card = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: a, controller: a, zone,
            tapped: false, commander: false,
        };
        let mut game = room_play_fixture(vec![child, land], vec![
            card(SPELL, Zone::Library), card(LAND, Zone::Battlefield), card(LAND, Zone::Battlefield),
        ], &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5);
        let land = game.state.cards().find(|card| card.definition == LAND).unwrap().reference();
        let cast = |action: &Action| matches!(action, Action::Cast { ability, .. } if *ability == awakened);
        let bad = room_reply(&game, cast, Selection::default());
        let good = room_reply(&game, cast, Selection { choices: vec![
            ChoiceInput {
                slot: "target_0".into(),
                values: vec![ChoiceValue::Target { target: Target::Object { object: land } }],
            },
            ChoiceInput {
                slot: "buyback".into(),
                values: vec![ChoiceValue::Option { id: "pay".into() }],
            },
        ] });
        let saved = game.snapshot();
        assert!(game.submit(&bad).is_err());
        assert_eq!(game.snapshot(), saved);
        let mut replay = crate::game::Game::restore(Arc::clone(&game.catalog), saved).unwrap();
        assert_eq!(game.submit(&good).unwrap().events, replay.submit(&good).unwrap().events);
        assert_eq!(game.snapshot(), replay.snapshot());
        let entry = stack(&game.state).last().unwrap();
        assert_eq!(entry.object.program.ability.as_deref(), Some(awakened.as_str()));
        let paid = entry.paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.cast_method, CastMethod::Awaken);
        assert_eq!(paid.mana_spent, [0, 0, 0, 0, 2, 0]);
        assert_eq!(paid.default_destination, Some(Zone::Hand));
        assert!(game.state.object(land).unwrap().tapped);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn copied_runestone_uses_the_copiers_library_and_restores_the_paid_child() {
        use crate::game::state::Zone;
        use crate::game::wire::{Action, Selection, Viewer};
        use std::sync::Arc;

        const ORIGINAL: &str = "46000000-0000-4000-8000-000000000073";
        const COPIED: &str = "46000000-0000-4000-8000-000000000074";
        let first = SeatId(0);
        let copier = SeatId(1);
        let free_printed = |id| {
            let mut def = creature_def(id);
            def.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
            def
        };
        let card = |definition: &str, owner| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone: Zone::Library, tapped: false, commander: false,
        };
        let mut game = room_stack_fixture(
            vec![free_printed(ORIGINAL), free_printed(COPIED)],
            vec![card(ORIGINAL, first), card(COPIED, copier)],
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5,
        );
        let original = stack(&game.state).last().unwrap().id;
        let copy = placement::copy_stack_item(&game.catalog, &mut game.state, original, copier, None)
            .unwrap().unwrap();
        let work = check_priority(first);
        drive(&game.catalog, &mut game.state, work).unwrap();
        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| *action == Action::Pass, Selection::default());
            game.submit(&command).unwrap();
        };
        pass(&mut game);
        pass(&mut game);
        let original_card = game.state.cards().find(|card| card.definition == ORIGINAL).unwrap();
        assert_eq!(original_card.zone, Zone::Library);
        let exiled = game.state.cards().find(|card| card.definition == COPIED).unwrap();
        assert_eq!((exiled.owner, exiled.zone), (copier, Zone::Exile));
        let source = exiled.reference();
        assert_eq!(game.decision_owner(), Some(copier));
        let decision = game.observe(Viewer::Seat(copier)).unwrap().decision.unwrap();
        assert_eq!(decision.offers.iter().filter(|offer| matches!(&offer.action, Action::Cast { .. })).count(), 1);

        let command = room_reply(&game, |action| matches!(action, Action::Cast { source: chosen, .. }
            if *chosen == source), Selection::default());
        let snap = game.snapshot();
        let mut forged = command.clone();
        forged.pilot = first;
        assert!(game.submit(&forged).is_err());
        assert_eq!(game.snapshot(), snap);
        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), snap).unwrap();
        assert_eq!(game.submit(&command).unwrap().events, restored.submit(&command).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let top = stack(&game.state).last().unwrap();
        assert_eq!(top.object.controller, copier);
        assert_eq!(top.paid_cost.as_ref().unwrap().declaration.resolution_parent, Some(copy));
        assert!(stack(&game.state).iter().any(|entry| entry.id == original));
        assert!(stack(&game.state).iter().all(|entry| entry.id != copy));
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn runestone_declared_land_back_face_replacement_and_paid_child_resume() {
        use crate::game::artifacts::{ActivationSpec, CardFaceDefinition, CardLayout, EntryRule};
        use crate::game::state::{FaceState, Zone};
        use crate::game::wire::{Action, Selection};
        use std::sync::Arc;
        const MODAL: &str = "46000000-0000-4000-8000-00000000006a";
        const SPELL: &str = "46000000-0000-4000-8000-00000000006b";
        const MANA: &str = "46000000-0000-4000-8000-00000000006c";
        let mut modal = creature_def(MODAL);
        modal.layout = CardLayout::ModalDfc;
        modal.name = "Front creature".into();
        modal.secondary_face = Some(CardFaceDefinition {
            face_id: "Back land".into(), name: "Back land".into(),
            card_types: vec![CardType::Land], legendary: false, basic: false, snow: false,
            world: false, subtypes: vec![], power: None, toughness: None, loyalty: None,
            defense: None, keywords: vec![], colors: vec![], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None,
            abilities: vec![
                fixture_ability(format!("{MODAL}:mana:Back"), AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                }, vec![], vec![]),
                fixture_ability(format!("{MODAL}:entry:Back"), AbilityKind::Entry {
                    rule: EntryRule::TappedUnlessLifePaid { amount: 3 },
                }, vec![], vec![]),
            ],
        });
        let mut mana = creature_def(MANA);
        mana.name = "Forest".into();
        mana.card_types = vec![CardType::Land];
        mana.subtypes = vec!["forest".into()];
        mana.basic = true;
        mana.power = None;
        mana.toughness = None;
        mana.mana_cost = None;
        mana.colors.clear();
        mana.abilities = vec![fixture_ability(format!("{MANA}:mana"), AbilityKind::Activated {
            activation: ActivationSpec::from_v1(ManaColor::Green),
        }, vec![], vec![])];
        let card = |definition: &str, zone| FixtureCard {
            definition: definition.into(), owner: SeatId(0), controller: SeatId(0),
            zone, tapped: false, commander: false,
        };
        let mut child_definition = creature_def(SPELL);
        child_definition.mana_cost = Some(ManaCost {
            generic: 0,
            colored: [0, 0, 0, 0, 1, 0],
        });
        let mut game = room_play_fixture(
            vec![modal, child_definition, mana],
            vec![card(MODAL, Zone::Library), card(SPELL, Zone::Library), card(MANA, Zone::Battlefield)],
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:5")], 5,
        );
        let parent = stack(&game.state).last().unwrap().id;
        let source = game.state.cards().find(|card| card.definition == MODAL).unwrap().reference();
        let land = |action: &Action| matches!(action, Action::PlayLand { source: actual } if *actual == source);
        let before = game.snapshot();
        assert!(game.submit(&room_reply(&game, land, room_choice("runestone_land_face", "front"))).is_err());
        assert_eq!(game.snapshot(), before);
        let back = room_reply(&game, land, room_choice("runestone_land_face", "back"));
        game.submit(&back).unwrap();

        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
        let replace = room_reply(&game, |action| *action == Action::Choose, room_choice("entry_life", "enter_tapped"));
        assert_eq!(game.submit(&replace).unwrap().events, restored.submit(&replace).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert_eq!(stack(&game.state).last().unwrap().id, parent);
        let landed = game.state.card(source.id).unwrap();
        assert_eq!(landed.zone, Zone::Battlefield);
        assert_eq!(landed.face_state(), crate::game::state::FaceState::Back);
        assert!(landed.tapped);
        assert_eq!(game.state.player(SeatId(0)).unwrap().land_plays_remaining, 0);

        let forest = game.state.cards().find(|card| card.definition == MANA).unwrap().reference();
        assert!(!game.state.object(forest).unwrap().tapped);
        let spell = game.state.cards().find(|card| card.definition == SPELL).unwrap().reference();
        let cast = room_reply(&game, |action|
            matches!(action, Action::Cast { source, .. } if *source == spell), Selection::default());
        assert_eq!(game.submit(&cast).unwrap().events, restored.submit(&cast).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(stack(&game.state).iter().all(|item| item.id != parent));
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.kind, StackKind::Spell);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0, 0, 0, 0, 1, 0]);
        assert!(game.state.object(forest).unwrap().tapped);
        assert!(game.state.card(source.id).unwrap().tapped);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn mad_wizard_declares_the_actual_drawn_spells_target_and_replays() {
        use crate::game::artifacts::{Operation, TargetRequirement};
        use crate::game::state::Zone;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target};
        use std::sync::Arc;
        const DRAWN: &str = "46000000-0000-4000-8000-00000000006d";
        let mut spell = creature_def(DRAWN);
        spell.card_types = vec![CardType::Sorcery];
        spell.power = None;
        spell.toughness = None;
        spell.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        spell.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
        let library = (0..3).map(|_| FixtureCard {
            definition: DRAWN.into(), owner: SeatId(0), controller: SeatId(0),
            zone: Zone::Library, tapped: false, commander: false,
        }).collect();
        let mut game = room_play_fixture(vec![spell], library,
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:6"), None, None], 8);
        let parent = stack(&game.state).last().unwrap().id;
        let answer = |game: &crate::game::Game, seat| room_reply(
            game, |action| matches!(action, Action::Cast { .. }), Selection { choices: vec![
                ChoiceInput { slot: "target_0".into(),
                    values: vec![ChoiceValue::Target { target: Target::Player { seat } }] },
            ] });
        let before = game.snapshot();
        assert!(game.submit(&answer(&game, SeatId(0))).is_err());
        assert_eq!(game.snapshot(), before);
        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), before).unwrap();
        let reply = answer(&game, SeatId(1));
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        assert!(stack(&game.state).iter().all(|item| item.id != parent));
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.targets, [Target::Player { seat: SeatId(1) }]);
        assert_eq!(child.paid_cost.as_ref().unwrap().mana_spent, [0; 6]);
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn copied_mad_wizard_keeps_each_copiers_draw_and_child_authority_separate() {
        use crate::game::artifacts::action_targets::StackAbilityKind;
        use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
        use crate::game::artifacts::{Operation, TargetRequirement};
        use crate::game::state::Zone;
        use crate::game::wire::{Action, ChoiceInput, ChoiceValue, Selection, Target, Viewer};
        use std::sync::Arc;

        const COPY: &str = "46000000-0000-4000-8000-000000000175";
        const DRAWN: &str = "46000000-0000-4000-8000-000000000176";
        const ORIGINAL: &str = "46000000-0000-4000-8000-000000000177";
        let original_controller = SeatId(0);
        let copier = SeatId(1);
        let mut copy_spell = creature_def(COPY);
        copy_spell.card_types = vec![CardType::Instant];
        copy_spell.mana_cost = Some(ManaCost { generic: 0, colored: [0; 6] });
        copy_spell.power = None;
        copy_spell.toughness = None;
        copy_spell.abilities[0].targets = vec![TargetRequirement::StackAbility {
            kind: StackAbilityKind::Triggered, source_predicate: None,
        }];
        copy_spell.abilities[0].instructions = vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }];

        let mut drawn = creature_def(DRAWN);
        drawn.card_types = vec![CardType::Sorcery];
        drawn.mana_cost = Some(ManaCost { generic: 3, colored: [0; 6] });
        drawn.power = None;
        drawn.toughness = None;
        drawn.abilities[0].targets = vec![TargetRequirement::OpponentPlayer];
        drawn.abilities[0].instructions = vec![Operation::Damage { target: 0, amount: 1 }];
        let card = |definition: &str, owner, zone| FixtureCard {
            definition: definition.into(), owner, controller: owner,
            zone, tapped: false, commander: false,
        };
        let mut cards = vec![card(ORIGINAL, original_controller, Zone::Library),
            card(COPY, copier, Zone::Hand), card(COPY, copier, Zone::Hand),
            card(DRAWN, copier, Zone::Hand)];
        cards.extend((0..6).map(|_| card(DRAWN, copier, Zone::Library)));
        let mut game = room_stack_fixture(vec![copy_spell, drawn, creature_def(ORIGINAL)], cards,
            &[Some("mad_mage:0"), None, Some("mad_mage:2"), None, Some("mad_mage:6"), None, None], 8);
        let original_room = stack(&game.state).last().unwrap().id;
        let other_hand = game.state.cards().find(|card| card.zone == Zone::Hand && card.definition == DRAWN)
            .unwrap().reference();
        drive(&game.catalog, &mut game.state, check_priority(original_controller)).unwrap();

        let pass = |game: &mut crate::game::Game| {
            let command = room_reply(game, |action| *action == Action::Pass, Selection::default());
            game.submit(&command).unwrap();
        };
        let cast_copy = |game: &mut crate::game::Game, parent| {
            if game.decision_owner() == Some(original_controller) { pass(game); }
            assert_eq!(game.decision_owner(), Some(copier));
            let command = room_reply(game, |action| matches!(action,
                Action::Cast { source, .. } if game.state.object(*source).unwrap().definition == COPY),
                Selection { choices: vec![ChoiceInput {
                    slot: "target_0".into(), values: vec![ChoiceValue::Target {
                        target: Target::Stack { stack: parent },
                    }],
                }] });
            game.submit(&command).unwrap();
            pass(game);
            pass(game);
            let room = stack(&game.state).last().unwrap();
            assert!(room.is_copy);
            assert_eq!(room.object.controller, copier);
            room.id
        };
        let first_copy = cast_copy(&mut game, original_room);
        let second_copy = cast_copy(&mut game, first_copy);
        assert_ne!(first_copy, second_copy);

        fn break_copy_link(value: &mut serde_json::Value, stack: &serde_json::Value) -> usize {
            match value {
                serde_json::Value::Object(row)
                    if row.get("kind").and_then(serde_json::Value::as_str) == Some("trigger_copy_declared")
                        && row.get("stack") == Some(stack) =>
                {
                    row.insert("original".into(), stack.clone());
                    1
                }
                serde_json::Value::Object(row) =>
                    row.values_mut().map(|value| break_copy_link(value, stack)).sum(),
                serde_json::Value::Array(rows) =>
                    rows.iter_mut().map(|value| break_copy_link(value, stack)).sum(),
                _ => 0,
            }
        }
        let mut forged = serde_json::to_value(game.snapshot()).unwrap();
        assert_eq!(break_copy_link(&mut forged, &serde_json::to_value(second_copy).unwrap()), 1);
        assert!(crate::game::Game::restore(Arc::clone(&game.catalog),
            serde_json::from_value(forged).unwrap()).is_err());

        pass(&mut game);
        pass(&mut game);
        assert_eq!(game.decision_owner(), Some(copier));
        assert_eq!(game.state.objects_in(original_controller, Zone::Library).len(), 1);
        let decision = game.observe(Viewer::Seat(copier)).unwrap().decision.unwrap();
        let casts: Vec<_> = decision.offers.iter().filter_map(|offer| match &offer.action {
            Action::Cast { source, .. } => Some(*source),
            _ => None,
        }).collect();
        assert_eq!(casts.len(), 3);
        assert!(!casts.contains(&other_hand));
        let cast = |game: &crate::game::Game, seat| room_reply(game,
            |action| matches!(action, Action::Cast { source, .. } if *source == casts[0]),
            Selection { choices: vec![ChoiceInput {
                slot: "target_0".into(), values: vec![ChoiceValue::Target {
                    target: Target::Player { seat },
                }],
            }] });
        let before = game.snapshot();
        assert!(game.submit(&cast(&game, copier)).is_err());
        let reply = cast(&game, original_controller);
        let mut wrong_pilot = reply.clone();
        wrong_pilot.pilot = original_controller;
        assert!(game.submit(&wrong_pilot).is_err());
        assert_eq!(game.snapshot(), before);

        let mut restored = crate::game::Game::restore(Arc::clone(&game.catalog), before).unwrap();
        assert_eq!(game.submit(&reply).unwrap().events, restored.submit(&reply).unwrap().events);
        assert_eq!(game.snapshot(), restored.snapshot());
        let child = stack(&game.state).last().unwrap();
        assert_eq!(child.object.controller, copier);
        let paid = child.paid_cost.as_ref().unwrap();
        assert_eq!(paid.declaration.resolution_parent, Some(second_copy));
        assert_eq!(paid.mana_spent, [0; 6]);
        assert!(stack(&game.state).iter().any(|entry| entry.id == first_copy));
        assert!(stack(&game.state).iter().any(|entry| entry.id == original_room));
        assert!(stack(&game.state).iter().all(|entry| entry.id != second_copy));
        crate::game::Game::restore(Arc::clone(&game.catalog), game.snapshot()).unwrap();
    }

    #[test]
    fn dungeon_entry_places_ordinary_trigger_before_resolution_and_replays() {
        use crate::game::effects::dungeon::{rooms, tests::{setup_state, pick}, VentureProgress};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        let b = SeatId(1);
        events::enable_event_time(&mut state).unwrap();
        let VentureProgress::Pending(request) = rooms::begin(&catalog, &mut state, a).unwrap()
            else { panic!("expected dungeon selection") };
        let before = state.snapshot(catalog.fingerprint());
        for (actor, value) in [(b, "mad_mage:0"), (a, "undercity:0"), (a, "mad_mage:2")] {
            assert!(rooms::resume(&catalog, &mut state, request.clone(), &pick(value), actor).is_err());
            assert_eq!(state.snapshot(catalog.fingerprint()), before);
        }
        rooms::resume(&catalog, &mut state, request, &pick("mad_mage:0"), a).unwrap();
        assert_eq!(state.player(a).unwrap().life, 40);
        assert!(stack(&state).is_empty());
        events::validate_waiting_trigger_receipts(&state, &catalog).unwrap();
        let queued = state.snapshot(catalog.fingerprint());
        let mut replay = queued.restore(&catalog).unwrap();
        for current in [&mut state, &mut replay] {
            let resume = AfterChecks::Priority { anchor: a };
            let Work::PlaceBatch { triggers, resume } =
                placement::place_waiting(&catalog, current, resume, false).unwrap()
            else { panic!("missing room trigger") };
            assert_eq!(triggers.len(), 1);
            let mut forged = triggers[0].clone();
            forged.controller = b;
            assert!(events::validate_trigger_receipt(current, &catalog, &forged).is_err());
            assert!(matches!(placement::place_batch(&catalog, current, triggers, resume).unwrap(),
                Work::PlaceWaiting { recheck: true, .. }));
            let entry = stack(current).last().unwrap();
            assert_eq!(entry.object.kind, StackKind::TriggeredAbility);
            assert_eq!(current.object(entry.object.source.unwrap()).unwrap().zone, Zone::Command);
            assert_eq!(current.player(a).unwrap().life, 40);
            rooms::validate_history(&catalog, current).unwrap();
            let mut altered = current.clone();
            altered.scheduler.stack.clear();
            assert!(rooms::validate_history(&catalog, &altered).is_err());
            assert!(matches!(resolve_one(&catalog, current).unwrap(), Work::Resolve));
            assert_eq!(current.player(a).unwrap().life, 41);
            assert!(matches!(resolve_one(&catalog, current).unwrap(), Work::Check(_)));
            assert!(stack(current).is_empty());
            rooms::validate_history(&catalog, current).unwrap();
        }
        assert_eq!(state.snapshot(catalog.fingerprint()), replay.snapshot(catalog.fingerprint()));
    }

    #[test]
    fn dungeon_targeted_room_uses_placement_and_skips_with_no_legal_creature() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        for choice in ["lost_mine:0", "lost_mine:1", "lost_mine:3"] {
            venture_room(&catalog, &mut state, a, Some(choice));
        }
        let apnap = apnap_order(&state);
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("expected three unresolved rooms") };
        let ids: Vec<_> = order.triggers.iter().map(|t| t.id).collect();
        assert_eq!(ids.len(), 3);
        let ordered = events::order_triggers(&mut state, &order, &ids).unwrap();
        assert!(placement::target_slots(&catalog, &state, &ordered[2]).unwrap().is_none());
        placement::place_batch(&catalog, &mut state, ordered, AfterChecks::Priority { anchor: a }).unwrap();
        assert_eq!(stack(&state).len(), 2);
        assert!(events::journal(&state).iter().any(|row| matches!(
            row.kind, events::EventKind::Scheduler(SchedulerEvent::TriggerUnavailable { trigger })
                if trigger == ids[2]
        )));
        rooms::validate_history(&catalog, &state).unwrap();
        // No creature was created by merely *placing* the Goblin Lair trigger.
        assert!(state.battlefield().next().is_none());
        assert!(matches!(resolve_one(&catalog, &mut state).unwrap(), Work::Resolve));
        assert_eq!(state.battlefield().count(), 1);
    }

    #[test]
    fn dungeon_apnap_preserves_owner_order_and_rejects_a_duplicate_permutation() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state};
        let (catalog, mut state) = setup_state(3);
        let a = SeatId(0);
        let b = SeatId(1);
        venture_room(&catalog, &mut state, b, Some("tomb:0"));
        venture_room(&catalog, &mut state, a, Some("mad_mage:0"));
        venture_room(&catalog, &mut state, a, None);
        let apnap = apnap_order(&state);
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("two original room abilities must be ordered by their controller") };
        assert_eq!(order.actor, a);
        let first = order.triggers[0].id;
        let second = order.triggers[1].id;
        assert_eq!(order.triggers[0].source, order.triggers[1].source);
        assert!(events::order_triggers(&mut state, &order, &[first, first]).is_err());
        let Work::PlaceBatch { triggers, resume } = placement::order_batch(
            &catalog, &mut state, &order, &[second, first], AfterChecks::Priority { anchor: a },
        ).unwrap() else { panic!("room order not accepted") };
        placement::place_batch(&catalog, &mut state, triggers, resume.clone()).unwrap();
        let Work::PlaceBatch { triggers, resume } = placement::place_waiting(
            &catalog, &mut state, resume, true,
        ).unwrap() else { panic!("nonactive room not placed") };
        placement::place_batch(&catalog, &mut state, triggers, resume).unwrap();
        assert_eq!(stack(&state).len(), 3);
        assert_eq!(stack(&state)[0].trigger_occurrence.unwrap().id, second);
        assert_eq!(stack(&state)[1].trigger_occurrence.unwrap().id, first);
        assert_eq!(stack(&state)[2].object.controller, b);
        rooms::validate_history(&catalog, &state).unwrap();
    }

    #[test]
    fn dungeon_final_room_waits_for_originals_not_copies_and_uses_distinct_visits() {
        use crate::game::effects::dungeon::{rooms, tests::setup_state, DungeonId};
        let (catalog, mut state) = setup_state(2);
        let a = SeatId(0);
        for choice in [Some("tomb:0"), Some("tomb:3"), None] {
            venture_room(&catalog, &mut state, a, choice);
        }
        let apnap = apnap_order(&state);
        assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
        let events::TriggerProgress::Awaiting(order) = events::next_triggers(&mut state, &apnap).unwrap()
            else { panic!("expected unresolved originals") };
        let ids: Vec<_> = order.triggers.iter().map(|t| t.id).collect();
        let originals = events::order_triggers(&mut state, &order, &ids).unwrap();
        placement::place_batch(&catalog, &mut state, originals, AfterChecks::Priority { anchor: a }).unwrap();
        let source = stack(&state)[0].object.source.unwrap();
        assert_eq!(stack(&state).len(), 3);
        let mut rollover = state.clone();
        venture_room(&catalog, &mut rollover, a, Some("tomb:0"));
        assert_eq!(rollover.dungeon_journey(a).unwrap().completed, 1);
        assert_eq!(rollover.dungeon_journey(a).unwrap().active.unwrap().incarnation, 2);
        assert!(rollover.object(source).is_err());
        assert_eq!(stack(&rollover)[0].object.source, Some(source));
        rooms::validate_history(&catalog, &rollover).unwrap();

        // Counter the final room before the other two originals. The copy
        // remaining on the stack has no independent occurrence receipt.
        let last = stack(&state).last().unwrap().id;
        placement::copy_stack_item(&catalog, &mut state, last, a, None).unwrap().unwrap();
        let mut ward = stack_entry(
            StackId(30), a, StackKind::TriggeredAbility, Some(source),
            "30000000-0000-0000-0000-000000000001", Some("counter"),
            vec![], Some(actions::WardPaymentCost::PayLife { amount: 2 }),
        );
        ward.targets_checked = true;
        for remaining in (0..3).rev() {
            assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
            let target = stack(&state)[remaining].id;
            ward.object.targets = vec![crate::game::wire::Target::Stack { stack: target }];
            state.scheduler.stack.push(ward.clone());
            assert!(counter_stack(&catalog, &mut state, &ward, target).unwrap());
            state.scheduler.stack.pop();
        }
        assert_eq!(stack(&state).len(), 1);
        assert!(stack(&state)[0].is_copy);
        let sba::SbaProgress::Ready(plan) = sba::prepare(&catalog, &state, &apnap).unwrap()
            else { panic!("bottommost dungeon did not complete after countering its original triggers") };
        assert!(sba::commit(&catalog, &mut state, plan).unwrap().performed);
        let journey = state.dungeon_journey(a).unwrap();
        assert_eq!(journey.completed_dungeon_count(DungeonId::Tomb), 1);
        assert!(journey.active.is_none());
        assert!(state.object(source).is_err());
        assert!(rooms::ready(&catalog, &state, &apnap).unwrap().is_empty());
        rooms::validate_history(&catalog, &state).unwrap();
        state.dungeon_state.as_mut().unwrap().journey_mut(a).completed += 1;
        assert!(rooms::validate_history(&catalog, &state).is_err());
    }

    #[test]
    fn counter_stack_counters_non_spell_ability_without_zone_move() {
        let id = "20000000-0000-0000-0000-000000000003";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "counter-ability-test".into(),
                seed: 3,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: a,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let ability = stack_entry(
            StackId(1),
            b,
            StackKind::ActivatedAbility,
            Some(source),
            id,
            Some(&format!("{id}:spell")),
            Vec::new(),
            None,
        );
        let mut ward = stack_entry(
            StackId(2),
            a,
            StackKind::TriggeredAbility,
            Some(source),
            id,
            Some(&format!("{id}:ward")),
            vec![crate::game::wire::Target::Stack { stack: StackId(1) }],
            Some(actions::WardPaymentCost::PayLife { amount: 2 }),
        );
        ward.targets_checked = true;
        state.scheduler.stack = vec![ability, ward.clone()];
        let before = events::tail(&state);
        assert!(counter_stack(&catalog, &mut state, &ward, StackId(1)).unwrap());
        assert_eq!(state.scheduler.stack.len(), 1);
        assert_eq!(state.scheduler.stack[0].id, StackId(2));
        let emitted = events::events_after(&state, before);
        assert!(emitted.iter().any(|event| {
            matches!(
                event.kind,
                events::EventKind::Scheduler(SchedulerEvent::StackCountered { stack, by })
                    if stack == StackId(1) && by == StackId(2)
            )
        }));
        assert!(
            !emitted
                .iter()
                .any(|event| matches!(event.kind, events::EventKind::ZoneChanged { .. }))
        );
    }

    #[test]
    fn distinct_mode_history_survives_repeated_cleanup_until_the_next_turn() {
        use crate::game::artifacts::cost::ModeId;
        let id = "20000000-0000-0000-0000-000000000004";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "cleanup-mode-ledger".into(),
                seed: 4,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: b,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.record_distinct_trigger_mode(target, "trigger", ModeId(1));
        let early = np_rules_scheduler_flows::mana_retention::begin(&super::super::FLOWS, &catalog, &mut state, np_rules_state_data::scheduler::mana_retention::Resume::Cleanup);
        assert!(matches!(early, Err(Error { code: ErrorCode::InvalidState, .. })));
        for _ in 0..2 {
            assert!(matches!(enter_step(&catalog, &mut state, Step::Cleanup).unwrap(),
                Work::Check(AfterChecks::Cleanup { force_priority: false })));
            assert!(state.distinct_trigger_modes_used(target, "trigger").contains(&ModeId(1)));
        }
        state.begin_player_turn(b).unwrap();
        assert!(state.distinct_trigger_modes_used(target, "trigger").is_empty());
    }

    #[test]
    fn finish_cleanup_expires_end_of_turn_control_effect() {
        let id = "20000000-0000-0000-0000-000000000004";
        let catalog = fixture_catalog_with_tokens(vec![creature_def(id)], vec![]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "cleanup-control-expire".into(),
                seed: 4,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner: a,
                    controller: b,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.control_effects = vec![
            effects::ControlEffect {
                target,
                controller: a,
                timestamp: 0,
                applied_turn: 1,
                duration: layers::Duration::ZoneObject,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            },
            effects::ControlEffect {
                target,
                controller: b,
                timestamp: 1,
                applied_turn: 1,
                duration: layers::Duration::UntilEndOfTurn,
                duration_source: None,
                duration_controller: None,
                duration_snapshot: None,
            },
        ];
        assert!(matches!(enter_step(&catalog, &mut state, Step::Cleanup).unwrap(),
            Work::Check(AfterChecks::Cleanup { force_priority: false })));
        assert_eq!(state.object(target).unwrap().controller, a);
        assert!(state.control_effects.is_empty());
    }

    #[test]
    fn untap_step_rules_prohibit_source_and_allow_other_player_additional() {
        let locked_id = "20000000-0000-0000-0000-000000000005";
        let muse_id = "20000000-0000-0000-0000-000000000006";
        let mut locked = creature_def(locked_id);
        locked.abilities.push(fixture_ability(
            format!("{locked_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::ProhibitSource {
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let mut muse = creature_def(muse_id);
        muse.abilities.push(fixture_ability(
            format!("{muse_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::AdditionalOtherPlayer {
                    subject: UntapSubject::Query {
                        predicate: crate::game::artifacts::ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::ControllerRelation::ContextController,
                            ..crate::game::artifacts::ObjectPredicate::default()
                        },
                    },
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![locked, muse]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-rules-test".into(),
                seed: 5,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: locked_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: muse_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let locked_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let muse_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        untap_battlefield(&catalog, &mut state, a).unwrap();
        assert!(state.object(locked_ref).unwrap().tapped);
        assert!(!state.object(muse_ref).unwrap().tapped);

        // An actor-relative restriction expires even after changing control.
        state.object_mut(muse_ref).unwrap().tapped = true;
        state.prohibit_actor_untap(muse_ref, b).unwrap();
        state.change_control(muse_ref, a).unwrap();
        untap_battlefield(&catalog, &mut state, a).unwrap();
        assert!(!state.object(muse_ref).unwrap().tapped);
        assert!(state.object(muse_ref).unwrap().skip_untap_for.contains(&b));
        state.object_mut(muse_ref).unwrap().tapped = true;
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(muse_ref).unwrap().tapped);
        assert!(state.object(muse_ref).unwrap().skip_untap_for.is_empty());
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(muse_ref).unwrap().tapped);

        assert!(state.prohibit_actor_untap(muse_ref, SeatId(99)).is_err());
        state.prohibit_actor_untap(muse_ref, a).unwrap();
        let departed = state.move_object(muse_ref, Zone::Graveyard, None).unwrap();
        assert!(state.object(departed).unwrap().skip_untap_for.is_empty());
        assert!(state.prohibit_actor_untap(departed, a).is_err());
    }

    #[test]
    fn attached_untap_step_rule_follows_the_current_attachment() {
        let source_id = "20000000-0000-0000-0000-000000000008";
        let target_id = "20000000-0000-0000-0000-000000000009";
        let mut source = creature_def(source_id);
        source.card_types = vec![CardType::Artifact];
        source.subtypes = vec!["equipment".into()];
        source.power = None;
        source.toughness = None;
        source.abilities.push(fixture_ability(
            format!("{source_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::ProhibitAttached {
                    filter: Some(crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    }),
                    source_must_be_untapped: false,
                }),
            },
            vec![],
            vec![],
        ));
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![source, creature_def(target_id)])
                .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "attached-untap-step".into(),
                seed: 10,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: source_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let source_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.attach_to_object(source_ref, target_ref).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target_ref).unwrap().tapped);
        state.detach(source_ref).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target_ref).unwrap().tapped);
    }

    #[test]
    fn attached_untap_monarch_exception_uses_the_subject_controller_after_restore() {
        use crate::game::effects::intrinsic::IntrinsicRule;

        let source_id = "20000000-0000-0000-0000-000000000540";
        let creature_id = "20000000-0000-0000-0000-000000000541";
        let mut source = creature_def(source_id);
        source.card_types = vec![CardType::Artifact];
        source.subtypes = vec!["equipment".into()];
        source.power = None;
        source.toughness = None;
        source.abilities.push(fixture_ability(
            format!("{source_id}:untap"),
            AbilityKind::UntapStepRule {
                rule: UntapStepRule::new(UntapStepRuleKind::Conditional {
                    subject: UntapSubject::AttachedObject { filter: Some(crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                    }) },
                    condition: UntapPublicCondition::SubjectControllerNotMonarch,
                    source_must_be_untapped: false,
                }),
            }, vec![], vec![],
        ));
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![source, creature_def(creature_id)]).unwrap();
        let (a, b) = (SeatId(0), SeatId(1));
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "monarch-exception-subject".into(), seed: 10, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [(source_id, a), (creature_id, b)].into_iter().map(|(definition, owner)| FixtureCard {
                definition: definition.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: true, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let creature = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        state.attach_to_object(source, creature).unwrap();
        let mut designations = std::mem::take(state.designations_mut());
        IntrinsicRule::AcquireMonarch { player: a }.execute_monarch(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, &mut state, &catalog, &mut designations, None).unwrap();
        *state.designations_mut() = designations;
        let mut state = state.snapshot(catalog.fingerprint()).restore(&catalog).unwrap();

        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(creature).unwrap().tapped);
        let mut designations = std::mem::take(state.designations_mut());
        IntrinsicRule::AcquireMonarch { player: b }.execute_monarch(&crate::game::effects::host_rules::RuntimeEffectsRulesHost, &mut state, &catalog, &mut designations, None).unwrap();
        *state.designations_mut() = designations;
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(creature).unwrap().tapped);
    }

    #[test]
    fn next_turn_fixed_modifier_expires_on_creators_turn_after_control_transfer() {
        use crate::game::artifacts::Keyword;
        use crate::game::layers::{self, Modifier};
        let id = "20000000-0000-0000-0000-000000000219";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "controller-next-turn-modifier".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let target = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let other = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let bonus = Modifier { power: 2, keywords: vec![Keyword::Lifelink], ..Default::default() };
        let read = |state: &State, object| layers::current_characteristics(state, &catalog, object).unwrap().unwrap();
        assert!(!layers::add_modifier_through_next_turn(&mut state, &catalog, &[], a, bonus.clone()).unwrap());
        assert!(layers::add_modifier_through_next_turn(&mut state, &catalog, &[target], a, bonus).unwrap());
        state.change_control(target,b).unwrap();
        layers::expire_end_of_turn(&mut state);
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&state,target).power, Some(4));
        assert!(read(&state,target).has_keyword(Keyword::Lifelink));
        assert_eq!(read(&state,other).power, Some(2));
        assert!(layers::has_dungeon_turn_change(&state,a));
        assert!(!layers::has_dungeon_turn_change(&state,b));
        layers::expire_dungeon_turn_changes(&mut state,b);
        assert_eq!(read(&state,target).power,Some(4));
        layers::expire_dungeon_turn_changes(&mut state,a);
        assert_eq!(read(&state,target).power,Some(2));
        assert!(!read(&state,target).has_keyword(Keyword::Lifelink));
    }

    #[test]
    fn tapped_source_modifier_ends_on_untap_and_survives_control_change_and_restore() {
        use crate::game::artifacts::Keyword;
        use crate::game::layers::{self, Modifier};

        let id = "20000000-0000-0000-0000-000000000119";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "tapped-source-modifier".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: false, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let bonus = Modifier { power: 2, toughness: 1, keywords: vec![Keyword::Vigilance], ..Default::default() };
        let read = |state: &State| layers::current_characteristics(state, &catalog, target).unwrap().unwrap();
        let original = read(&state).power.unwrap();
        assert!(!layers::add_while_source_tapped(&mut state, &catalog, source, target, bonus.clone()).unwrap());
        state.set_tapped(source, true).unwrap();
        assert!(layers::add_while_source_tapped(&mut state, &catalog, source, target, bonus).unwrap());
        assert_eq!(read(&state).power, Some(original + 2));
        assert!(read(&state).has_keyword(Keyword::Vigilance));

        state.change_control(source, b).unwrap();
        layers::expire_end_of_turn(&mut state);
        let before = state.snapshot(catalog.fingerprint());
        let bytes = serde_json::to_vec(&before).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&state).power, Some(original + 2));
        assert!(read(&state).has_keyword(Keyword::Vigilance));

        state.set_tapped(source, false).unwrap();
        state.set_tapped(source, true).unwrap();
        assert_eq!(read(&state).power, Some(original));
        assert!(!read(&state).has_keyword(Keyword::Vigilance));
        assert!(state.continuous_effects.is_empty());
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let restored = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        assert_eq!(read(&restored).power, Some(original));
    }

    #[test]
    fn next_untap_land_prohibition_reads_live_control_and_spares_the_stun_counter() {
        use crate::game::artifacts::{fixture_catalog_v6, fixture_forest};
        let land_id = "20000000-0000-0000-0000-000000000619";
        let creature_id = "20000000-0000-0000-0000-000000000620";
        let catalog = fixture_catalog_v6(vec![fixture_forest(land_id), creature_def(creature_id)]).unwrap();
        let a=SeatId(0);
        let b=SeatId(1);
        let mut state=State::from_fixture(&catalog,Fixture {
            game_id:"next-land-untap".into(),seed:7,first_player:b,config:GameConfig::default(),
            players:["A","B"].into_iter().map(|label|FixturePlayer{label:label.into(),life:40}).collect(),
            cards:[(land_id,b),(creature_id,a)].into_iter().map(|(definition,owner)|FixtureCard{
                definition:definition.into(),owner,controller:owner,zone:Zone::Battlefield,tapped:true,commander:false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let land=zone_refs(&state,b,Zone::Battlefield).unwrap()[0];
        let creature=zone_refs(&state,a,Zone::Battlefield).unwrap()[0];
        state.player_mut(a).unwrap().lands_prohibited_next_untap=true;
        state.change_control(land,a).unwrap();
        state.add_counters(land,"stun",1).unwrap();
        let bytes=serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state=serde_json::from_slice::<crate::game::state::Snapshot>(&bytes).unwrap().restore(&catalog).unwrap();
        let untap_next = |state: &mut State, expected| {
            assert!(matches!(begin_turn(&catalog, state, false).unwrap(), Work::Enter(Step::Untap)));
            assert_eq!(active_player(state), expected);
            assert!(matches!(enter_step(&catalog, state, Step::Untap).unwrap(), Work::Enter(Step::Upkeep)));
        };
        untap_next(&mut state, b);
        assert!(state.player(a).unwrap().lands_prohibited_next_untap);
        untap_next(&mut state, a);
        assert!(state.object(land).unwrap().tapped);
        assert_eq!(state.object(land).unwrap().counters["stun"],1);
        assert!(!state.object(creature).unwrap().tapped);
        assert!(!state.player(a).unwrap().lands_prohibited_next_untap);
        untap_next(&mut state, b);
        untap_next(&mut state, a);
        assert!(state.object(land).unwrap().tapped);
        assert!(!state.object(land).unwrap().counters.contains_key("stun"));
    }

    #[test]
    fn controlled_untap_lock_survives_untap_and_replay_but_not_control_loss() {
        let id = "20000000-0000-0000-0000-000000000019";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![creature_def(id)]).unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "control-untap".into(), seed: 9, first_player: a,
            config: GameConfig::default(),
            players: ["A","B"].into_iter()
                .map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: [a, b].into_iter().map(|owner| FixtureCard {
                definition: id.into(), owner, controller: owner, zone: Zone::Battlefield,
                tapped: true, commander: false,
            }).collect(),
        }).unwrap();
        events::enable_event_time(&mut state).unwrap();
        let source = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        assert!(!state.lock_untap_while_source_controlled(target, source, b).unwrap());
        assert!(state.lock_untap_while_source_controlled(target, source, a).unwrap());
        let snapshot = state.start_source_continuity(source).unwrap().snapshot();
        assert!(state.lock_untap_while_source_tapped(target, source, snapshot).unwrap());
        state.set_tapped(source, false).unwrap();
        let bytes = serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap();
        let mut state = serde_json::from_slice::<crate::game::state::Snapshot>(&bytes)
            .unwrap().restore(&catalog).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target).unwrap().tapped);
        assert_eq!(state.object(target).unwrap().untap_locks_while_source_tapped.len(), 1);
        assert!(!state.lock_untap_while_source_controlled(target, source, a).unwrap());
        state.change_control(source, b).unwrap();
        state.change_control(source, a).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target).unwrap().tapped);
        assert!(state.object(target).unwrap().untap_locks_while_source_tapped.is_empty());
    }

    #[test]
    fn untap_lock_blocks_untap_while_source_remains_tapped() {
        let prison_id = "20000000-0000-0000-0000-000000000010";
        let target_id = "20000000-0000-0000-0000-000000000011";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-lock-hold".into(),
                seed: 10,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: prison_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
        assert!(
            state
                .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
                .unwrap()
        );
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(state.object(target_ref).unwrap().tapped);
        assert_eq!(
            state
                .object(target_ref)
                .unwrap()
                .untap_locks_while_source_tapped
                .len(),
            1
        );
    }

    #[test]
    fn untap_lock_releases_permanently_when_source_untaps_even_if_retapped() {
        let prison_id = "20000000-0000-0000-0000-000000000012";
        let target_id = "20000000-0000-0000-0000-000000000013";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "untap-lock-release-untap".into(),
                seed: 11,
                first_player: a,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: prison_id.into(),
                        owner: a,
                        controller: a,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: target_id.into(),
                        owner: b,
                        controller: b,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
        let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
        let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
        state
            .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
            .unwrap();
        // Source untaps and then re-taps before B's untap step.
        state.set_tapped(prison_ref, false).unwrap();
        state.set_tapped(prison_ref, true).unwrap();
        untap_battlefield(&catalog, &mut state, b).unwrap();
        assert!(!state.object(target_ref).unwrap().tapped);
        assert!(
            state
                .object(target_ref)
                .unwrap()
                .untap_locks_while_source_tapped
                .is_empty()
        );
    }

    #[test]
    fn untap_lock_releases_when_source_leaves_battlefield_or_phases_out() {
        let prison_id = "20000000-0000-0000-0000-000000000014";
        let target_id = "20000000-0000-0000-0000-000000000015";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            creature_def(prison_id),
            creature_def(target_id),
        ])
        .unwrap();
        let a = SeatId(0);
        let b = SeatId(1);
        let make_state = |game_id: &str| {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: game_id.into(),
                    seed: 12,
                    first_player: a,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "A".into(),
                            life: 40,
                        },
                        FixturePlayer {
                            label: "B".into(),
                            life: 40,
                        },
                    ],
                    cards: vec![
                        FixtureCard {
                            definition: prison_id.into(),
                            owner: a,
                            controller: a,
                            zone: Zone::Battlefield,
                            tapped: true,
                            commander: false,
                        },
                        FixtureCard {
                            definition: target_id.into(),
                            owner: b,
                            controller: b,
                            zone: Zone::Battlefield,
                            tapped: true,
                            commander: false,
                        },
                    ],
                },
            )
            .unwrap();
            let prison_ref = zone_refs(&state, a, Zone::Battlefield).unwrap()[0];
            let target_ref = zone_refs(&state, b, Zone::Battlefield).unwrap()[0];
            let snap = state.start_source_continuity(prison_ref).unwrap().snapshot();
            state
                .lock_untap_while_source_tapped(target_ref, prison_ref, snap)
                .unwrap();
            (state, prison_ref, target_ref)
        };

        // Source leaves battlefield (new incarnation).
        let (mut state_leave, prison_leave, target_leave) = make_state("untap-lock-leave");
        state_leave
            .move_object(prison_leave, Zone::Graveyard, None)
            .unwrap();
        untap_battlefield(&catalog, &mut state_leave, b).unwrap();
        assert!(!state_leave.object(target_leave).unwrap().tapped);

        // Source phases out.
        let (mut state_phase, prison_phase, target_phase) = make_state("untap-lock-phase");
        state_phase.object_mut(prison_phase).unwrap().phased_out = true;
        untap_battlefield(&catalog, &mut state_phase, b).unwrap();
        assert!(!state_phase.object(target_phase).unwrap().tapped);
    }

    #[test]
    fn read_ahead_entry_turn_suppresses_non_exact_chapters_per_cr_702_155a() {
        // Invalid chapter 0 never triggers.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 0, 1, 0));

        // Entry turn with Read Ahead: only the exact chosen chapter triggers on entry.
        for chosen in 1u32..=3 {
            for ch in 1u8..=3 {
                let triggers = read_ahead_allows_chapter_trigger(true, Some(3), 3, 0, chosen, ch);
                assert_eq!(triggers, u32::from(ch) == chosen);
            }
        }

        // Same turn, +1 lore increment (2 -> 3) triggers chapter 3.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 2, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 3, 2, 3, 3));

        // Same turn, overshoot jump (1 -> 3) suppresses chapter 2, triggers chapter 3.
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 3, 1, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 3, 1, 3, 3));

        // Subsequent turn: normal CR 714.2b progression triggers all crossed chapters.
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 4, 1, 3, 2));
        assert!(read_ahead_allows_chapter_trigger(true, Some(3), 4, 1, 3, 3));
        assert!(!read_ahead_allows_chapter_trigger(true, Some(3), 4, 2, 3, 2));

        // Non-Read-Ahead Saga uses normal CR 714.2b progression even on its entry turn.
        assert!(read_ahead_allows_chapter_trigger(false, Some(3), 3, 0, 2, 1));
        assert!(read_ahead_allows_chapter_trigger(false, Some(3), 3, 0, 2, 2));

        // Pure replay determinism.
        let a = read_ahead_allows_chapter_trigger(true, Some(5), 5, 0, 2, 1);
        let b = read_ahead_allows_chapter_trigger(true, Some(5), 5, 0, 2, 1);
        assert_eq!(a, b);
    }
}
