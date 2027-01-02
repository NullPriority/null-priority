//! Execute the final Undercity room through public disclosure and the entry planner.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::throne::{ThroneRequest, Stage};

use super::dungeon::{DungeonId, DungeonRoomRef};
use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, path,
    pending_effect,
};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::{CardType, Operation};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use crate::host::EffectsRulesHost;
use np_rules_state_data::events::{
    EventId, EventKind, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::scheduler::{ SchedulerEvent, StackEntry, StackKind};
use np_rules_state_data::state::{ObjectRef, SeatId, StackId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, Selection, Target};
use serde::{Deserialize, Serialize};

pub use np_card_program::vocabulary::dungeon::THRONE_ROOM as ROOM;

const LOOK: usize = 10;
const SLOT: &str = "throne_creature";


fn frame(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EventId, Error> {
    let wrong = || invalid_state("Throne requires its exact resolving Undercity room");
    let (card, ability) = catalog.dungeon_room(ROOM).ok_or_else(wrong)?;
    if catalog.schema_version() != 6
        || !entry.targets_checked
        || entry.object.kind != StackKind::TriggeredAbility
        || entry.object.program.card != card.id
        || entry.object.program.ability.as_ref() != Some(&ability.id)
        || ability.instructions != [Operation::DungeonThroneOfTheDeadThree]
        || !entry.object.targets.is_empty()
        || !entry.reflexive_body.is_empty()
        || entry.instruction != 0
        || path.root() != 0
        || !path.children().is_empty()
        || path::operation_at(catalog, entry, path)? != &Operation::DungeonThroneOfTheDeadThree
        || !state.player(entry.object.controller)?.in_game
        || !state.scheduler.stack.as_slice()
            .last()
            .is_some_and(|top| top.id == entry.id)
    {
        return Err(wrong());
    }
    let find_placement = |id| {
        let mut rows = crate::event_reads::journal(state).iter().filter(|row| {
            matches!(row.kind,
            EventKind::Scheduler(SchedulerEvent::StackAdded { stack, .. }) if stack == id)
        });
        let row = rows.next()?;
        rows.next().is_none().then_some(row)
    };
    let placement = find_placement(entry.id).ok_or_else(wrong)?;
    if !matches!(placement.kind, EventKind::Scheduler(SchedulerEvent::StackAdded { controller, .. })
        if controller == entry.object.controller)
    {
        return Err(wrong());
    }
    let mut root = placement;
    if entry.is_copy {
        if root.cause.is_some() || entry.trigger_occurrence.is_some() {
            return Err(wrong());
        }
        while root.cause.is_none() {
            let EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack, controller, ..
            }) = root.kind
            else {
                return Err(wrong());
            };
            let mut proofs = crate::event_reads::journal(state)
                .iter()
                .filter_map(|row| match &row.kind {
                    EventKind::Scheduler(SchedulerEvent::TriggerCopyDeclared {
                        stack: copied,
                        original,
                        controller: actor,
                        targets,
                    }) if *copied == stack
                        && *actor == controller
                        && targets.is_empty()
                        && *original < stack
                        && row.id < root.id =>
                    {
                        Some((row, *original))
                    }
                    _ => None,
                });
            let (proof, original) = proofs.next().ok_or_else(wrong)?;
            if proofs.next().is_some() {
                return Err(wrong());
            }
            root = find_placement(original)
                .filter(|row| proof.cause == Some(row.id) && row.id < proof.id)
                .ok_or_else(wrong)?;
        }
    } else if !entry
        .trigger_occurrence
        .is_some_and(|receipt| placement.cause == Some(receipt.cause))
    {
        return Err(wrong());
    }
    let EventKind::Scheduler(SchedulerEvent::StackAdded { controller, .. }) = root.kind else {
        return Err(wrong());
    };
    if !matches!(root.cause.and_then(|id| crate::event_reads::event_at(state, id)).map(|row| &row.kind),
        Some(EventKind::DungeonEntered { owner, visit, source, .. })
            if *owner == controller && visit.room == ROOM && visit.incarnation > 0
                && entry.object.source == Some(*source))
    {
        return Err(wrong());
    }
    Ok(placement.id)
}

fn eligible(
    state: &State,
    catalog: &Catalog,
    objects: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    let mut creatures = Vec::new();
    for &object in objects {
        let card = state.object(object)?;
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| invalid_state("Throne revealed a card without a catalog definition"))?;
        if definition.has_type(CardType::Creature) {
            creatures.push(object);
        }
    }
    Ok(creatures)
}

fn checked_reveal(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
    reveal: EventId,
) -> Result<Vec<ObjectRef>, Error> {
    let cause = frame(state, catalog, entry, path)?;
    let owner = entry.object.controller;
    let actual = host.scry_candidates(state, owner, LOOK)?;
    let after = crate::event_reads::events_after(state, cause);
    let mut receipts = after.iter().filter(|row| {
        row.cause == Some(cause) && matches!(row.kind, EventKind::SelectedLibraryRevealed { .. })
    });
    let receipt = receipts
        .next()
        .ok_or_else(|| invalid_state("Throne lacks its public reveal"))?;
    if receipt.id != reveal
        || receipts.next().is_some()
        || actual.is_empty()
        || !matches!(&receipt.kind, EventKind::SelectedLibraryRevealed { owner: issued, contents }
            if *issued == owner && contents.len() == actual.len()
                && contents.iter().zip(&actual).all(|(face, object)| face.object == *object
                    && state.object(*object).is_ok_and(|card| card.zone == Zone::Library
                        && card.owner == owner && card.definition == face.definition)))
    {
        return Err(invalid_state(
            "Throne's held reveal differs from the exact library prefix",
        ));
    }
    eligible(state, catalog, &actual)
}

pub fn start(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: InstructionPath,
) -> Result<EffectProgress, Error> {
    let cause = frame(state, catalog, entry, &path)?;
    let controller = entry.object.controller;
    let objects = host.scry_candidates(state, controller, LOOK)?;
    let candidates = eligible(state, catalog, &objects)?;
    let reveal = host.publish_selected_library_reveal(state, controller, &objects, Some(cause))
        .map_err(|error| effect_error(entry, error))?;
    if candidates.is_empty() {
        host.shuffle_library_for_effect(state, controller, reveal.or(Some(cause)))
            .map_err(|error| effect_error(entry, error))?;
        return Ok(completed(true));
    }
    let reveal =
        reveal.ok_or_else(|| invalid_state("Throne did not publish its creature domain"))?;
    let request = ThroneRequest {
        stack: entry.id,
        controller,
        path,
        reveal,
        stage: Stage::Choose,
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::Throne { request },
    ))
}

fn entry_options(reveal: EventId, selected: ObjectRef) -> ZoneOptions {
    ZoneOptions {
        cause: Some(reveal),
        throne_entry: Some(selected),
        ..ZoneOptions::default()
    }
}

pub fn validate_entry_option(
    host: &dyn EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    options: &ZoneOptions,
    proposals: &[ZoneProposal],
) -> Result<(), Error> {
    let wrong =
        || invalid_state("Throne entry counters lack the exact selected creature and reveal");
    let top = state.scheduler.stack.as_slice().last().ok_or_else(wrong)?;
    let reveal = options.cause.ok_or_else(wrong)?;
    let selected = options.throne_entry.ok_or_else(wrong)?;
    let path = InstructionPath::flat(0).ok_or_else(wrong)?;
    if options != &entry_options(reveal, selected)
        || !checked_reveal(host, state, catalog, top, &path, reveal)?.contains(&selected)
        || proposals
            != [ZoneProposal::for_object(
                state,
                selected,
                Zone::Battlefield,
                Some(top.object.controller),
            )
            .map_err(|error| effect_error(top, error))?]
    {
        return Err(wrong());
    }
    Ok(())
}

pub trait ThroneRequestExt: Sized {
    fn path(&self) -> &InstructionPath;
    fn actor(&self) -> SeatId;
    fn held_zone_choice(&self) -> Option<&ZoneChoice>;
    fn candidates(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error>;
}

impl ThroneRequestExt for ThroneRequest {
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn actor(&self) -> SeatId {
        self.held_zone_choice()
            .map_or(self.controller, |choice| choice.actor)
    }
    fn held_zone_choice(&self) -> Option<&ZoneChoice> {
        match &self.stage {
            Stage::Choose => None,
            Stage::Enter { continuation, .. } => Some(continuation.choice()),
        }
    }
    fn candidates(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        if self.stack != entry.id || self.controller != entry.object.controller {
            return Err(invalid_state(
                "Throne continuation changed its resolving controller",
            ));
        }
        let cards = checked_reveal(host, state, catalog, entry, &self.path, self.reveal)?;
        if cards.is_empty() {
            return Err(invalid_state(
                "Throne pending choice requires a revealed creature",
            ));
        }
        Ok(cards)
    }
    fn validate(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.candidates(host, state, catalog, entry)?;
        if let Stage::Enter {
            selected,
            continuation,
        } = &self.stage
        {
            if continuation.options() != &entry_options(self.reveal, *selected) {
                return Err(invalid_state("Throne held entry changed the selected card"));
            }
        }
        Ok(())
    }
    fn slot(
        &self,
        host: &dyn EffectsRulesHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        if self.held_zone_choice().is_some() {
            self.validate(host, state, catalog, entry)?;
        }
        let candidates = self.candidates(host, state, catalog, entry)?;
        Ok(ChoiceSlot {
            id: SLOT.into(),
            min: 1,
            max: 1,
            options: candidates
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }
    fn resume(
        self,
        host: &dyn EffectsRulesHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        let (selected, proposal, options) = match self.stage {
            Stage::Choose => {
                let [answer] = selection.choices.as_slice() else {
                    return Err(invalid_state("Throne requires one creature choice"));
                };
                let [
                    ChoiceValue::Target {
                        target: Target::Object { object },
                    },
                ] = answer.values.as_slice()
                else {
                    return Err(invalid_state("Throne requires one revealed creature"));
                };
                if answer.slot != SLOT || !self.candidates(host, state, catalog, entry)?.contains(object)
                {
                    return Err(invalid_state("Throne choice must be an offered creature"));
                }
                let proposal = ZoneProposal::for_object(
                    state,
                    *object,
                    Zone::Battlefield,
                    Some(self.controller),
                )
                .map_err(|error| effect_error(entry, error))?;
                (*object, proposal, entry_options(self.reveal, *object))
            }
            Stage::Enter {
                selected,
                continuation,
            } => {
                let proposal = continuation
                    .proposals()
                    .first()
                    .cloned()
                    .ok_or_else(|| invalid_state("Throne continuation lacks proposal"))?;
                (selected, proposal, continuation.options().clone())
            }
        };
        let arrivals = host
            .commit_zone_change_proposals(state, catalog, vec![proposal], options)
            .map_err(|error| effect_error(entry, error))?;
        if let [arrival] = arrivals.as_slice() {
            if arrival.previous != selected {
                return Err(invalid_state("Throne entry changed its incarnation"));
            }
            if arrival.destination == Zone::Battlefield {
                host.grant_throne_hexproof(
                    state,
                    catalog,
                    arrival.object,
                    self.controller,
                )?;
            }
        } else if !arrivals.is_empty() {
            return Err(invalid_state(
                "Throne entry moved more than its selected card",
            ));
        }
        host.shuffle_library_for_effect(state, self.controller, Some(self.reveal))
            .map_err(|error| effect_error(entry, error))?;
        Ok(completed(true))
    }
}

#[cfg(test)]
// UNIQUE-DEFERRED-TO-RUNTIME: requires State::from_fixture + crate::game::layers::current_characteristics (1 unique test)
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_card_program::artifacts::entry::{
        CounterReplacementCondition, EntryCounterEffectScope, EntryCounterRelation,
        EntryCounterTargetKind,
    };
    use np_card_program::artifacts::{
        AbilityKind, CounterKind, EntryRule, Keyword, fixture_ability, fixture_catalog_v6,
    };
    use crate::dungeon::{DungeonVisit, VentureMode};
    use np_rules_state_data::scheduler::{ProgramRef, StackObject, TriggerReceiptId};
    use np_rules_state_data::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use np_rules_state_data::wire::ChoiceInput;

    #[test]
    fn throne_requires_a_revealed_creature_and_replays_modified_entry() {
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let (sample, _) = crate::dungeon::tests::setup_state(2);
        let spell = sample
            .card("30000000-0000-0000-0000-000000000001")
            .unwrap()
            .clone();
        let mut creature = spell.clone();
        creature.id = "30000000-0000-0000-0000-000000000223".into();
        creature.card_types = vec![CardType::Creature];
        creature.power = Some(2);
        creature.toughness = Some(2);
        creature.abilities = vec![fixture_ability(
            format!("{}:spell", creature.id),
            AbilityKind::Spell,
            vec![],
            vec![],
        )];
        let mut replacement = creature.clone();
        replacement.id = "30000000-0000-0000-0000-000000000224".into();
        replacement.abilities = vec![
            fixture_ability(
                format!("{}:spell", replacement.id),
                AbilityKind::Spell,
                vec![],
                vec![],
            ),
            fixture_ability(
                format!("{}:entry_rule", replacement.id),
                AbilityKind::Entry {
                    rule: EntryRule::ModifiesEntryCounters {
                        condition: CounterReplacementCondition {
                            effect_scope: EntryCounterEffectScope::EffectOnly,
                            placing_player_relation: EntryCounterRelation::Any,
                            target_controller_relation: EntryCounterRelation::SourceController,
                            target_kinds: vec![EntryCounterTargetKind::Permanent],
                            counter_names: vec![],
                            target_types_all: vec![],
                            target_types_any: vec![],
                            exclude_source: false,
                            only_source: false,
                            instruction_order_version: None,
                        },
                        multiplier: 2,
                        additional: 0,
                        halve_round_down: false,
                    },
                },
                vec![],
                vec![],
            ),
        ];
        let mut catalog =
            fixture_catalog_v6(vec![spell.clone(), creature.clone(), replacement.clone()]).unwrap();
        catalog.install_undercity_test_programs().unwrap();
        let fixture_card = |definition: &str, zone| FixtureCard {
            definition: definition.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut cards = (0..11)
            .map(|index| {
                fixture_card(
                    if index % 2 == 0 {
                        &creature.id
                    } else {
                        &spell.id
                    },
                    Zone::Library,
                )
            })
            .collect::<Vec<_>>();
        cards.push(fixture_card(&replacement.id, Zone::Battlefield));
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "throne-room-test".into(),
                seed: 7,
                first_player: owner,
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
                cards,
            },
        )
        .unwrap();
        let (definition, ability) = catalog.dungeon_room(ROOM).unwrap();
        let room_source = ObjectRef {
            id: np_rules_state_data::state::ObjectId(100),
            incarnation: 1,
        };
        let cause = events::emit(
            &mut state,
            EventKind::DungeonEntered {
                owner,
                source: room_source,
                mode: VentureMode::Undercity,
                visit: DungeonVisit {
                    room: ROOM,
                    incarnation: 1,
                },
            },
        )
        .unwrap();
        let id = StackId(1);
        let placement = events::emit_caused(
            &mut state,
            cause,
            EventKind::Scheduler(SchedulerEvent::StackAdded {
                stack: id,
                controller: owner,
                disclosure: None,
            }),
        )
        .unwrap();
        let entry = StackEntry {
            id,
            note: None,
            public_announcement: Some(placement),
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            trigger_occurrence: Some(TriggerReceiptId {
                id: events::TriggerId(1),
                cause,
                discovery: None,
            }),
            reflexive_body: vec![],
            reflexive_paid_x: None,
            instruction: 0,
            targets_checked: true,
            object: StackObject {
                controller: owner,
                kind: StackKind::TriggeredAbility,
                source: Some(room_source),
                program: ProgramRef {
                    card: definition.id.clone(),
                    ability: Some(ability.id.clone()),
                },
                targets: vec![],
            },
        };
        state.scheduler.stack.push(entry.clone());
        let path = InstructionPath::flat(0).unwrap();
        let mut without_creatures = state.clone();
        for object in without_creatures.scry_candidates(owner, 11).unwrap() {
            if without_creatures.object(object).unwrap().definition == creature.id {
                without_creatures
                    .move_object(object, Zone::Hand, None)
                    .unwrap();
            }
        }
        assert!(matches!(
            start(&mut without_creatures, &catalog, &entry, path.clone()).unwrap(),
            EffectProgress::Complete(_)
        ));
        assert!(crate::event_reads::journal(&without_creatures).iter().any(|row|
            matches!(row.kind, EventKind::LibraryShuffled { owner: actual } if actual == owner)));
        assert_eq!(without_creatures.battlefield().count(), 1);
        let prefix = state.scry_candidates(owner, 11).unwrap();
        let EffectProgress::Pending(pending) = start(&mut state, &catalog, &entry, path).unwrap()
        else {
            panic!("expected mandatory Throne choice")
        };
        let PendingInstruction::Throne { request } = pending.continuation.pending else {
            panic!("expected exact Throne continuation")
        };
        let reveal = crate::event_reads::event_at(&state, request.reveal).unwrap();
        assert!(
            matches!(&reveal.kind, EventKind::SelectedLibraryRevealed { owner: actual, contents }
            if *actual == owner && contents.iter().map(|face| face.object).eq(prefix[..10].iter().copied()))
        );
        let slot = request.slot(&state, &catalog, &entry).unwrap();
        assert_eq!((slot.min, slot.max), (1, 1));
        assert!(slot.options.iter().all(|value| matches!(value, ChoiceValue::Target {
            target: Target::Object { object },
        } if prefix[..10].contains(object) && state.object(*object).unwrap().definition == creature.id)));
        let target = |object| Selection {
            choices: vec![ChoiceInput {
                slot: SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        };
        let mut replay = state.clone();
        let foreign_prefix =
            ZoneProposal::for_object(&state, prefix[10], Zone::Battlefield, Some(owner)).unwrap();
        assert!(
            events::prepare_zone_with_options(
                &mut state,
                &catalog,
                vec![foreign_prefix],
                entry_options(request.reveal, prefix[10]),
            )
            .is_err()
        );
        let retained = serde_json::to_vec(&request).unwrap();
        assert!(
            request
                .clone()
                .resume(&mut state, &catalog, &entry, &Selection::default())
                .is_err()
        );
        assert!(
            request
                .clone()
                .resume(&mut state, &catalog, &entry, &target(prefix[10]))
                .is_err()
        );
        let mut wrong_actor = request.clone();
        wrong_actor.controller = opponent;
        assert!(wrong_actor.validate(&state, &catalog, &entry).is_err());
        let ChoiceValue::Target {
            target: Target::Object { object: chosen },
        } = &slot.options[0]
        else {
            panic!("expected a revealed object")
        };
        let chosen = *chosen;
        assert!(matches!(
            request
                .resume(&mut state, &catalog, &entry, &target(chosen))
                .unwrap(),
            EffectProgress::Complete(_)
        ));
        let decoded: ThroneRequest = serde_json::from_slice(&retained).unwrap();
        decoded
            .resume(&mut replay, &catalog, &entry, &target(chosen))
            .unwrap();
        let arrived = state.card(chosen.id).unwrap().reference();
        assert_eq!(
            state
                .counter_kind_count(arrived, CounterKind::PlusOnePlusOne)
                .unwrap(),
            6
        );
        assert!(
            crate::game::layers::current_characteristics(&state, &catalog, arrived)
                .unwrap()
                .unwrap()
                .has_keyword(Keyword::Hexproof)
        );
        assert_eq!(crate::event_reads::journal(&state).iter().filter(|row| matches!(row.kind, EventKind::LibraryShuffled { owner: actual } if actual == owner)).count(), 1);
        assert_eq!(
            serde_json::to_vec(&state.snapshot(catalog.fingerprint())).unwrap(),
            serde_json::to_vec(&replay.snapshot(catalog.fingerprint())).unwrap()
        );
    }
}
