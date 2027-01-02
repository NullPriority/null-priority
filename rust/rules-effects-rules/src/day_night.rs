//! Commit the day/night designation, world transition and public observers together.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::designations::{DayNightChange, DayNightDesignation, compute_day_night_transition};
use np_card_program::artifacts::{AbilityKind, CardDefinition, CardLayout, EntryRule};
use np_rules_state_data::artifacts::Catalog;
use crate::event_reads as events;
use np_rules_state_data::events::{ EventError, EventId, EventKind};
use crate::host::MatchContext;
use np_rules_state_data::scheduler::SchedulerEvent;
use np_rules_state_data::state::{FaceState, ObjectKind, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

pub fn enters_on_night_face(
    state: &State,
    catalog: &Catalog,
    definition: &str,
    anonymous: bool,
) -> bool {
    !anonymous
        && state.is_night()
        && catalog.schema_version() == 6
        && catalog.card(definition).is_some_and(|card| {
            card.layout == CardLayout::Transform
                && card.secondary_face.is_some()
                && card
                    .abilities
                    .iter()
                    .any(|ability| matches!(ability.kind, AbilityKind::Daybound))
        })
}

fn printed_starts_day(card: &CardDefinition) -> bool {
    card.abilities
        .iter()
        .any(|ability| starts_day(&ability.kind))
}

fn starts_day(kind: &AbilityKind) -> bool {
    matches!(
        kind,
        AbilityKind::Daybound
            | AbilityKind::Entry {
                rule: EntryRule::InitialDay
            }
    )
}

pub fn on_entry(
    host: &dyn crate::host::EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    object: ObjectRef,
    arrival: EventId,
) -> Result<(), EventError> {
    if state.designations.day_night().is_some() || !crate::event_reads::has_event_time(state) {
        return Ok(());
    }
    let Ok(card) = state.object(object) else {
        return Ok(());
    };
    let Some(definition) = catalog.card(&card.definition) else {
        return Ok(());
    };
    let Some(active) = host
        .active_source_abilities(state, catalog, object)
        .map_err(|_| EventError::Invalid("failed to read active source abilities"))?
    else {
        return Ok(());
    };
    if !active.programs.into_iter().any(|ability| starts_day(&ability.kind)) {
        return Ok(());
    }
    if state.retained_object_definition(object.id) != Some(active.registry_owner.id.as_str()) {
        return Err(EventError::Unsupported(
            "day initialization from a copy requires its retained entry form",
        ));
    }
    state
        .designations_mut()
        .apply_day_night(DayNightChange::new(None, DayNightDesignation::Day))?;
    events::emit_caused(
        state,
        arrival,
        EventKind::DayNightChanged {
            previous: None,
            current: DayNightDesignation::Day,
        },
    )?;
    Ok(())
}

pub fn advance(
    host: &dyn crate::host::EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    beginning: EventId,
    previous_turn: u64,
    previous_active: SeatId,
) -> Result<(), Error> {
    let Some(prior) = state.designations.day_night() else {
        return Ok(());
    };
    let count = crate::event_reads::journal(state).iter().rev()
        .take_while(|event| crate::event_reads::event_time(state, event.id).is_some_and(|time|
            time.turn_sequence >= previous_turn))
        .filter(|event| crate::event_reads::event_time(state, event.id).is_some_and(|time|
            time.turn_sequence == previous_turn)
            && matches!(event.kind, EventKind::SpellCast { seat, .. } if seat == previous_active))
        .take(2).count() as u32;
    let Some(change) = compute_day_night_transition(Some(prior), count) else {
        return Ok(());
    };
    state.designations_mut().apply_day_night(change)?;
    let event = events::emit_caused(
        state,
        beginning,
        EventKind::DayNightChanged {
            previous: Some(prior),
            current: change.current(),
        },
    )?;

    let mut transformations = Vec::new();
    for card in state.battlefield().filter(|card| {
        !card.phased_out
            && !card.face_down
            && card.kind != ObjectKind::Copy
            && catalog.card(&card.definition).is_some_and(|definition| {
                definition.layout == CardLayout::Transform && definition.secondary_face.is_some()
            })
    }) {
        let reference = card.reference();
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        let Some(active) = host
            .active_source_abilities(state, catalog, reference)
            .map_err(|_| EventError::Invalid("failed to read active source abilities"))?
        else {
            continue;
        };
        let applies = match change.current() {
            DayNightDesignation::Day => {
                card.face_state() == FaceState::Back
                    && active
                        .programs
                        .into_iter()
                        .any(|ability| matches!(ability.kind, AbilityKind::Nightbound))
            }
            DayNightDesignation::Night => {
                card.face_state() == FaceState::Front
                    && active
                        .programs
                        .into_iter()
                        .any(|ability| matches!(ability.kind, AbilityKind::Daybound))
            }
        };
        if applies && let Some(facts) = host
            .current_characteristics(state, catalog, reference)
            .map_err(|_| EventError::Invalid("failed to read pre-transformation characteristics"))?
        {
            transformations.push((reference, card.face_state(), facts));
        }
    }
    for (reference, _, _) in &transformations {
        host.transform_object(state, catalog, *reference)?;
    }
    for (_, previous, before) in transformations {
        host.publish_transformation(state, catalog, before, previous, Some(event))?;
    }
    host.publish_day_night_observers(state, catalog, event)?;
    Ok(())
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    let invalid =
        || EventError::Invalid("day/night designation lacks its actual entry or turn boundary");
    let mut designation = None;
    let mut preceding_turn = None;
    let mut spells = 0u32;
    let mut expected_toggle = None;
    for event in crate::event_reads::journal(state) {
        if expected_toggle.is_some() && !matches!(event.kind, EventKind::DayNightChanged { .. }) {
            return Err(invalid());
        }
        match event.kind {
            EventKind::Scheduler(SchedulerEvent::TurnBegan { active, number }) => {
                if preceding_turn.is_some() {
                    expected_toggle = compute_day_night_transition(designation, spells)
                        .map(|change| (event.id, change.current()));
                }
                preceding_turn = Some((active, number));
                spells = 0;
            }
            EventKind::SpellCast { seat, .. }
                if preceding_turn.is_some_and(|(active, number)| {
                    seat == active
                        && crate::event_reads::event_time(state, event.id)
                            .is_some_and(|time| time.turn_sequence == number)
                }) =>
            {
                spells = spells.saturating_add(1);
            }
            EventKind::DayNightChanged { previous, current } => {
                if catalog.schema_version() != 6
                    || previous != designation
                    || !crate::event_reads::has_event_time(state)
                {
                    return Err(invalid());
                }
                if previous.is_some() {
                    if !expected_toggle
                        .take()
                        .is_some_and(|(cause, next)| event.cause == Some(cause) && next == current)
                    {
                        return Err(invalid());
                    }
                } else {
                    let Some(EventKind::ZoneChanged {
                        to: Some(object),
                        destination: Zone::Battlefield,
                        entry: Some(facts),
                        ..
                    }) = event
                        .cause
                        .and_then(|cause| crate::event_reads::event_at(state, cause))
                        .map(|row| &row.kind)
                    else {
                        return Err(invalid());
                    };
                    if current != DayNightDesignation::Day
                        || *object != facts.reference
                        || !state
                            .retained_object_definition(object.id)
                            .and_then(|id| catalog.card(id))
                            .is_some_and(printed_starts_day)
                    {
                        return Err(invalid());
                    }
                }
                designation = Some(current);
            }
            _ => {}
        }
    }
    if expected_toggle.is_some() || designation != state.designations.day_night() {
        return Err(invalid());
    }
    Ok(())
}

#[cfg(test)]
// UNIQUE-DEFERRED-TO-RUNTIME: requires crate::game::Game::from_checked_fixture + Game::restore (1 unique test)
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_card_program::artifacts::{
        CardProvenance, CardType, ManaCost, Operation, TriggerEvent, fixture_ability,
        fixture_catalog_v6,
    };
    use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing, TriggerContext};
    use np_rules_state_data::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use np_rules_state_data::wire::{Action, Command, Selection, Viewer};
    use std::sync::Arc;

    const DAWN: &str = "ae100000-0000-4000-8000-000000000020";
    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn definition() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            id: DAWN.into(),
            name: "Day observer".into(),
            layout: CardLayout::Single,
            secondary_face: None,
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0; 6],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            abilities: vec![
                fixture_ability(format!("{DAWN}:spell"), AbilityKind::Spell, vec![], vec![]),
                fixture_ability(
                    format!("{DAWN}:initial"),
                    AbilityKind::Entry {
                        rule: EntryRule::InitialDay,
                    },
                    vec![],
                    vec![],
                ),
                fixture_ability(
                    format!("{DAWN}:toggle"),
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::DayNightChanged,
                            cardinality: Cardinality::EachMember,
                            limit: None,
                            intervening: None,
                        }),
                    },
                    vec![],
                    vec![Operation::Draw { amount: 1 }],
                ),
            ],
        }
    }

    fn submit(
        game: &mut crate::game::Game,
        choose: impl Fn(&Action) -> bool,
    ) -> Vec<events::Event> {
        let (pilot, decision) = [A, B]
            .into_iter()
            .find_map(|seat| {
                game.observe(Viewer::Seat(seat))
                    .unwrap()
                    .decision
                    .map(|decision| (seat, decision))
            })
            .expect("live two-player decision");
        let offer = decision
            .offers
            .iter()
            .find(|offer| choose(&offer.action))
            .expect("requested action");
        game.submit(&Command {
            pilot,
            expected_revision: decision.revision,
            decision_id: decision.id,
            offer_id: offer.id,
            selection: Selection::default(),
        })
        .unwrap()
        .events
    }

    #[test]
    fn entering_establishes_day_and_only_a_committed_turn_toggle_triggers() {
        let catalog = Arc::new(fixture_catalog_v6(vec![definition()]).unwrap());
        let card = |owner, zone| FixtureCard {
            definition: DAWN.into(),
            controller: owner,
            owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut game = crate::game::Game::from_checked_fixture(
            catalog.clone(),
            Fixture {
                game_id: "day-night-cast-and-turn".into(),
                seed: 1,
                first_player: A,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    card(A, Zone::Hand),
                    card(A, Zone::Library),
                    card(A, Zone::Library),
                    card(B, Zone::Library),
                    card(B, Zone::Library),
                ],
            },
        )
        .unwrap();
        submit(&mut game, |action| matches!(action, Action::Cast { .. }));
        submit(&mut game, |action| *action == Action::Pass);
        let events = submit(&mut game, |action| *action == Action::Pass);
        assert!(events.iter().any(|event| matches!(
            event.kind,
            EventKind::DayNightChanged {
                previous: None,
                current: DayNightDesignation::Day
            }
        )));
        assert!(!events.iter().any(
            |event| matches!(&event.kind,EventKind::TriggerDiscovered { occurrence }
            if matches!(occurrence.context,TriggerContext::DayNightChanged { .. }))
        ));
        let mut saw = false;
        for _ in 0..64 {
            let events = submit(&mut game, |action| *action == Action::Pass);
            if let Some(toggle) = events.iter().find(|row| {
                matches!(
                    row.kind,
                    EventKind::DayNightChanged {
                        previous: Some(DayNightDesignation::Day),
                        current: DayNightDesignation::Night
                    }
                )
            }) {
                assert_eq!(game.snapshot().state().turn_sequence(), 3);
                assert_eq!(events.iter().filter(|row| matches!(&row.kind,
                    EventKind::TriggerDiscovered { occurrence }
                        if occurrence.cause == toggle.id
                            && matches!(occurrence.context,TriggerContext::DayNightChanged { event } if event == toggle.id)
                )).count(),1);
                saw = true;
                break;
            }
        }
        assert!(saw);
        let snapshot = game.snapshot();
        assert!(snapshot.state().is_night());
        let restored = crate::game::Game::restore(catalog, snapshot.clone()).unwrap();
        assert_eq!(restored.snapshot(), snapshot);
    }
}
