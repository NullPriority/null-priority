//! Thin shim forwarding to np_rules_events_domains::initiative.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
#[allow(unused_imports)]
use crate::game::artifacts::InstructionPath;
use crate::game::wire::Error;
#[allow(unused_imports)]
use super::{
    CommittedTapCause, DamageContinuation, DamageModifier, DamageProposal,
    DamageSource, DamageTarget, DepartureCause, DepartureDemand, DepartureReceipt, DrawFacts,
    DrawMode, Event, EventError, EventId, EventKind, LibraryActionKind, ModifierId,
    NewDamageModifier, PaidDepartureKind, Subscription, Timing, Trigger, TriggerContext,
    TriggerId, TriggerReceiptId, TriggerSpec, ZoneArrival, ZoneContinuation, ZoneDraft,
    ZoneOptions, ZoneProgress, ZoneProposal,
};
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardId, CardType, Catalog, CounterKind,
    ManaBundle, ManaColor, ManaCost, ManaRetention, ManaSpendRestriction, ObjectPredicate,
};
#[allow(unused_imports)]
use crate::game::combat::{AttackDeclaration, AttackRecipient, DeclaredBlockPair};
#[allow(unused_imports)]
use crate::game::layers::CharacteristicFacts;
#[allow(unused_imports)]
use crate::game::scheduler::{StackEntry, Step};
#[allow(unused_imports)]
use crate::game::state::{Card, ManaPool, ManaSourceLot, ObjectRef, RoomDoor, SeatId, StackId, State, Zone};
#[allow(unused_imports)]
use std::collections::{BTreeMap, BTreeSet};

pub use np_rules_events_domains::initiative::holder_at;
pub use np_rules_events_domains::initiative::is_program;
pub use np_rules_events_domains::initiative::validate_trigger;
pub use np_rules_events_domains::initiative::is_authored_take;

pub fn publish_upkeep(state: &mut State, catalog: &Catalog, active: SeatId, step: Step, cause: EventId) -> Result<(), EventError> {
    np_rules_events_domains::initiative::publish_upkeep(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, active, step, cause)
}
pub fn publish_combat(state: &mut State, catalog: &Catalog, cause: EventId) -> Result<(), EventError> {
    np_rules_events_domains::initiative::publish_combat(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, cause)
}
pub fn take_on_resolution(state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath) -> Result<bool, Error> {
    np_rules_events_domains::initiative::take_on_resolution(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry, path)
}
pub fn departed(state: &mut State, catalog: &Catalog, cause: EventId, active: SeatId, next: Option<SeatId>) -> Result<(), EventError> {
    np_rules_events_domains::initiative::departed(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, cause, active, next)
}
pub fn beneficiary(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<SeatId, Error> {
    np_rules_events_domains::initiative::beneficiary(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry)
}
pub fn venture_cause(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<EventId, Error> {
    np_rules_events_domains::initiative::venture_cause(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry)
}
pub fn validate_room_cause(state: &State, catalog: &Catalog, cause: EventId, before: Option<EventId>, owner: SeatId) -> Result<(), EventError> {
    np_rules_events_domains::initiative::validate_room_cause(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, cause, before, owner)
}
pub fn validate_stack(state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
    np_rules_events_domains::initiative::validate_stack(state, catalog, &super::host_domains::RuntimeEventsDomainsHost, entry)
}
pub fn validate_history(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    np_rules_events_domains::initiative::validate_history(state, catalog, &super::host_domains::RuntimeEventsDomainsHost)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::Game;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaCost, Operation,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::combat::CombatEvent;
    use crate::game::effects::dungeon::{DungeonId, DungeonRoomRef};
    use crate::game::scheduler::SchedulerEvent;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::{Action, Command, Selection, Viewer};
    use std::sync::Arc;
    use np_rules_events_domains::initiative::trigger_at;

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const C: SeatId = SeatId(2);
    const SPELL: &str = "73000000-0000-4000-8000-000000000031";

    fn fixture() -> (Arc<Catalog>, Game) {
        let pin = "1".repeat(64);
        let spell = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Initiative lifecycle witness".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{SPELL}:spell:front"),
                AbilityKind::Spell,
                vec![],
                vec![Operation::TakeInitiative],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = Arc::new(fixture_catalog_v6(vec![spell]).unwrap());
        let game = Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "initiative-source-less-lifecycle".into(),
                seed: 17,
                first_player: A,
                config: GameConfig::default(),
                players: [A, B, C]
                    .map(|seat| FixturePlayer {
                        label: format!("Seat {}", seat.0),
                        life: 40,
                    })
                    .into(),
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: A,
                    controller: A,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        (catalog, game)
    }

    fn command(game: &Game, pick: impl Fn(&Action) -> bool) -> Command {
        let pilot = game.decision_owner().unwrap();
        let decision = game.observe(Viewer::Seat(pilot)).unwrap().decision.unwrap();
        let offer = decision
            .offers
            .iter()
            .find(|offer| pick(&offer.action))
            .unwrap();
        Command {
            pilot,
            decision_id: decision.id,
            expected_revision: decision.revision,
            offer_id: offer.id,
            selection: Selection::default(),
        }
    }

    fn pass_round(game: &mut Game) {
        for _ in [A, B, C] {
            game.submit(&command(game, |action| *action == Action::Pass))
                .unwrap();
        }
    }

    fn take_initial(game: &mut Game) {
        game.submit(&command(game, |action| {
            matches!(action, Action::Cast { .. })
        }))
        .unwrap();
        pass_round(game);
    }

    #[test]
    fn taking_initiative_queues_a_source_less_trigger_before_room_entry_and_replays() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        assert_eq!(game.trusted_state().initiative(), Some(A));
        assert!(game.trusted_state().dungeon_journey(A).is_none());
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("missing initiative trigger")
        };
        assert!(trigger.object.source.is_none());
        assert_eq!(
            beneficiary(game.trusted_state(), &catalog, trigger).unwrap(),
            A
        );
        let mut replay = Game::restore(catalog.clone(), game.snapshot()).unwrap();
        pass_round(&mut game);
        pass_round(&mut replay);
        assert_eq!(game.snapshot(), replay.snapshot());
        let room = DungeonRoomRef::new(DungeonId::Undercity, 0);
        assert_eq!(
            game.trusted_state()
                .dungeon_journey(A)
                .unwrap()
                .active
                .unwrap()
                .room,
            room
        );
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("missing actual room trigger")
        };
        let source = game
            .trusted_state()
            .object(trigger.object.source.unwrap())
            .unwrap();
        assert_eq!(source.zone, Zone::Command);
        assert_eq!(source.definition, catalog.dungeon_room(room).unwrap().0.id);
        assert_eq!(source.owner, A);
        assert!(Game::restore(catalog, game.snapshot()).is_ok());
    }

    #[test]
    fn departing_holder_transfers_to_the_next_live_player_before_the_new_room() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        assert_eq!(game.decision_owner(), Some(A));
        let mut concede = command(&game, |action| *action == Action::Concede);
        concede
            .selection
            .choices
            .push(crate::game::wire::ChoiceInput {
                slot: "concede".into(),
                values: vec![crate::game::wire::ChoiceValue::Option {
                    id: "confirm".into(),
                }],
            });
        game.submit(&concede).unwrap();
        assert_eq!(game.trusted_state().initiative(), Some(B));
        assert!(game.trusted_state().dungeon_journey(B).is_none());
        let [trigger] = crate::game::scheduler::stack(game.trusted_state()) else {
            panic!("transfer must queue its own source-less trigger")
        };
        assert_eq!(trigger.object.controller, B);
        assert_eq!(
            beneficiary(game.trusted_state(), &catalog, trigger).unwrap(),
            B
        );
        assert!(Game::restore(catalog, game.snapshot()).is_ok());
    }

    #[test]
    fn initiative_restore_rejects_a_holder_without_the_public_history() {
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        let mut forged = game.trusted_state().clone();
        forged.dungeon_state.as_mut().unwrap().initiative = Some(B);
        assert!(validate_history(&forged, &catalog).is_err());
    }

    #[test]
    fn initiative_guard_counts_only_positive_combat_damage_by_creatures() {
        use crate::game::events::{CombatDamageSourceFacts, DamageSource, emit};
        let (catalog, mut game) = fixture();
        take_initial(&mut game);
        let mut state = game.trusted_state().clone();
        let mut damage = Vec::new();
        // Two creatures from B are one trigger. C's noncreature and damage
        // redirected away from the initiative holder cannot produce another.
        for (source, target, dealt, creature) in [
            (B, A, 2, true),
            (B, A, 1, true),
            (C, A, 3, false),
            (C, B, 2, true),
            (C, A, 0, true),
        ] {
            damage.push(
                emit(
                    &mut state,
                    EventKind::Damage {
                        source: DamageSource {
                            object: None,
                            controller: source,
                            keywords: Default::default(),
                            colors: Default::default(),
                            protection_creature: Some(creature),
                        },
                        target: DamageTarget::Player(target),
                        attempted: dealt.max(1),
                        dealt,
                        combat: true,
                        assigned_target: None,
                        combat_source: Some(CombatDamageSourceFacts {
                            creature,
                            goaded: false,
                            trample: false,
                            subtypes: vec![],
                            all_creature_types: false,
                        }),
                        affected: Some(target),
                        equipment: vec![],
                    },
                )
                .unwrap(),
            );
        }
        let turn = state.turn_sequence();
        let cause = emit(
            &mut state,
            EventKind::Combat(CombatEvent::DamageCommitted {
                turn,
                step: 1,
                first_strike: false,
                damage,
            }),
        )
        .unwrap();
        assert_eq!(trigger_at(&state, cause).unwrap(), vec![(A, B, true)]);
        let upkeep = emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: A,
                step: Step::Upkeep,
            }),
        )
        .unwrap();
        assert_eq!(trigger_at(&state, upkeep).unwrap(), vec![(A, A, false)]);
    }
}
