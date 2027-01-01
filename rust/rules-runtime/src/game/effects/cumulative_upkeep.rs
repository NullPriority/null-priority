//! One live source and one actual upkeep occurrence own a Cumulative Upkeep reply (CR 702.24).

use std::collections::BTreeMap;

use super::{
    EffectProgress, PendingInstruction, bindings, completed, effect_error, invalid_state, optional,
    pending_effect,
};
use crate::game::actions::{self, ResolutionManaRequest, ResolutionPaymentAnswer};
use crate::game::artifacts::{Catalog, CounterKind, ManaCost};
use crate::game::events::{
    self, EventError, EventKind, TriggerContext, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::scheduler::{SchedulerEvent, StackEntry, StackKind, Step};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, Selection};

fn source(state: &State, entry: &StackEntry) -> Result<Option<ObjectRef>, Error> {
    let TriggerContext::ActualStep {
        event,
        source_owner,
        ..
    } = entry.trigger_context
    else {
        return Err(invalid_state(
            "Cumulative upkeep has no authenticated upkeep occurrence",
        ));
    };
    if !state
        .player(entry.object.controller)
        .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_state(
            "Cumulative upkeep controller is no longer in the game",
        ));
    }
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry
            .trigger_occurrence
            .is_some_and(|receipt| receipt.cause == event)
        || !events::event_at(state, event).is_some_and(|row| {
            matches!(
                row.kind,
                EventKind::Scheduler(SchedulerEvent::StepBegan {
                    active,
                    step: Step::Upkeep,
                }) if active == entry.object.controller
            )
        })
    {
        return Err(invalid_state(
            "Cumulative upkeep has a different controller or upkeep",
        ));
    }
    if let Some(time) = events::event_time(state, event)
        && (time.step != Step::Upkeep || time.active_player != Some(entry.object.controller))
    {
        return Err(invalid_state(
            "Cumulative upkeep event time disagrees with its upkeep occurrence",
        ));
    }
    Ok(
        bindings::live_battlefield_source(state, entry).filter(|&object| {
            state.object(object).is_ok_and(|card| {
                card.controller == entry.object.controller && card.owner == source_owner
            })
        }),
    )
}

fn scale_cost(cost_per_counter: &ManaCost, age: u32) -> Result<ManaCost, Error> {
    let factor = u16::try_from(age)
        .map_err(|_| invalid_state("Cumulative upkeep age counter count exceeds mana scale"))?;
    let generic = cost_per_counter
        .generic
        .checked_mul(factor)
        .ok_or_else(|| invalid_state("Cumulative upkeep generic mana cost overflowed"))?;
    let mut colored = [0u16; 6];
    for (slot, &unit) in colored.iter_mut().zip(cost_per_counter.colored.iter()) {
        *slot = unit
            .checked_mul(factor)
            .ok_or_else(|| invalid_state("Cumulative upkeep colored mana cost overflowed"))?;
    }
    Ok(ManaCost { generic, colored })
}

fn is_exact_positive_multiple(total: &ManaCost, unit: &ManaCost) -> bool {
    let first_pair = std::iter::once((total.generic, unit.generic))
        .chain(total.colored.iter().copied().zip(unit.colored.iter().copied()))
        .find(|&(_, u)| u != 0);
    let Some((t, u)) = first_pair else {
        return false;
    };
    if t == 0 || t % u != 0 {
        return false;
    }
    let factor = u32::from(t / u);
    scale_cost(unit, factor).is_ok_and(|expected| &expected == total)
}

pub(super) fn begin(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    cost_per_counter: &ManaCost,
) -> Result<EffectProgress, Error> {
    let Some(object) = source(state, entry)? else {
        return Ok(completed(false));
    };
    super::place_counters(state, catalog, entry, object, CounterKind::Age, 1)?;
    let age = state
        .counter_kind_count(object, CounterKind::Age)
        .map_err(|error| effect_error(entry, error))?;
    if age == 0 {
        // Placement prevented or replaced away: nothing to pay and do not sacrifice.
        return Ok(completed(true));
    }
    let total = scale_cost(cost_per_counter, age)?;
    Ok(pending_effect(
        entry,
        PendingInstruction::CumulativeUpkeep {
            request: optional::prepare_optional_mana(entry, entry.object.controller, &total, None)?,
        },
    ))
}

pub(super) fn validate(
    state: &State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: &ResolutionManaRequest,
    cost_per_counter: &ManaCost,
) -> Result<(), Error> {
    if source(state, entry)?.is_none() {
        return Err(invalid_state(
            "Cumulative upkeep payment lost its actual source, payer, or price",
        ));
    }
    if !is_exact_positive_multiple(&request.price, cost_per_counter) {
        return Err(invalid_state(
            "Cumulative upkeep payment price is not a positive multiple of cost_per_counter",
        ));
    }
    optional::validate_optional_mana(
        entry,
        request,
        entry.object.controller,
        &request.price,
        None,
        "Cumulative upkeep payment lost its actual source, payer, or price",
    )
}

pub(super) fn resume(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ResolutionManaRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    if request.resolving != entry.id || request.payer != entry.object.controller {
        return Err(invalid_state(
            "Cumulative upkeep reply does not match the active frame or controller",
        ));
    }
    let object = source(state, entry)?.ok_or_else(|| {
        invalid_state("Cumulative upkeep source left during its held response")
    })?;
    match actions::commit_resolution_mana(state, catalog, &request, selection)? {
        ResolutionPaymentAnswer::Paid(spent) => {
            events::publish_resolution_mana_paid(
                state,
                entry.id,
                request.payer,
                spent,
                super::cause(entry),
                None,
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        ResolutionPaymentAnswer::Declined => {
            let move_source = ZoneProposal::for_object(state, object, Zone::Graveyard, None)
                .map_err(|error| effect_error(entry, error))?;
            if move_source.origin != Zone::Battlefield {
                return Err(invalid_state(
                    "Cumulative upkeep sacrifice lost its battlefield origin",
                ));
            }
            let options = ZoneOptions {
                cause: super::cause(entry),
                ..ZoneOptions::default()
            };
            let progress =
                events::prepare_zone_with_options(state, catalog, vec![move_source], options)
                    .map_err(|error| effect_error(entry, error))?;
            let ZoneProgress::Complete(draft) = progress else {
                return Err(effect_error(
                    entry,
                    EventError::Unsupported(
                        "cumulative upkeep sacrifice encountered an unresolved zone replacement choice",
                    ),
                ));
            };
            events::commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
                .map_err(|error| effect_error(entry, error))?;
        }
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        fixture_catalog_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::events::{TriggerId, TriggerReceiptId};
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId, State,
    };
    use crate::game::wire::{ChoiceInput, ChoiceValue};

    const CONTROLLER: SeatId = SeatId(0);
    const CARD_ID: &str = "20000000-0000-0000-0000-000000000001";

    fn upkeep_catalog() -> Catalog {
        let pin = "2".repeat(64);
        let card = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: CARD_ID.into(),
            name: "Fixture Upkeep Permanent".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{CARD_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        fixture_catalog_with_tokens(vec![card], vec![]).unwrap()
    }

    fn setup_state(catalog: &Catalog, zone: Zone) -> (State, ObjectRef, StackEntry) {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "fixture-cumulative-upkeep".into(),
                seed: 11,
                first_player: CONTROLLER,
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
                    definition: CARD_ID.into(),
                    owner: CONTROLLER,
                    controller: CONTROLLER,
                    zone,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let card_id = state.objects_in(CONTROLLER, zone)[0];
        let permanent = state.card(card_id).unwrap().reference();
        let upkeep_event = events::emit(
            &mut state,
            EventKind::Scheduler(SchedulerEvent::StepBegan {
                active: CONTROLLER,
                step: Step::Upkeep,
            }),
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: TriggerContext::ActualStep {
                event: upkeep_event,
                turn: 1,
                source_owner: CONTROLLER,
            },
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: Some(TriggerReceiptId {
                id: TriggerId(1),
                cause: upkeep_event,
                discovery: None,
            }),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: CONTROLLER,
                kind: StackKind::TriggeredAbility,
                source: Some(permanent),
                program: ProgramRef {
                    card: CARD_ID.into(),
                    ability: Some(format!("{CARD_ID}:cumulative_upkeep")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        state.scheduler.stack.push(entry.clone());
        (state, permanent, entry)
    }

    fn answer(id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: "resolution_payment".into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    fn extract_request(progress: EffectProgress) -> ResolutionManaRequest {
        match progress {
            EffectProgress::Pending(continuation) => match continuation.continuation.pending {
                PendingInstruction::CumulativeUpkeep { request } => request,
                other => panic!("expected CumulativeUpkeep pending instruction, got {other:?}"),
            },
            EffectProgress::Complete(outcome) => {
                panic!("expected pending cumulative upkeep prompt, got {outcome:?}")
            }
            EffectProgress::CompleteWithReceipt { outcome, .. } => {
                panic!("expected pending cumulative upkeep prompt, got {outcome:?}")
            }
        }
    }

    #[test]
    fn turn_one_pays_one_times_cost_and_publishes_receipt() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };
        state.set_mana(CONTROLLER, [0, 0, 0, 0, 0, 1]).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(request.price, cost);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        validate(&state, &catalog, &entry, &request, &cost).unwrap();

        let done = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, [0; 6]);
        assert_eq!(
            events::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            1
        );
    }

    #[test]
    fn turn_two_pays_two_times_cost_without_readding_counter_on_resume() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        // Simulate 1 existing age counter from turn 1.
        super::super::place_counters(&mut state, &catalog, &entry, permanent, CounterKind::Age, 1).unwrap();
        state.set_mana(CONTROLLER, [0, 2, 0, 0, 0, 2]).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            request.price,
            ManaCost {
                generic: 2,
                colored: [0, 2, 0, 0, 0, 0],
            }
        );
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            2
        );
        validate(&state, &catalog, &entry, &request, &cost).unwrap();

        let done = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            2
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, [0; 6]);
    }

    #[test]
    fn decline_sacrifices_source_to_graveyard() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );

        let done = resume(&mut state, &catalog, &entry, request, &answer("decline")).unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.object(permanent).is_err());
        assert_eq!(state.card(permanent.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            events::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            0
        );
    }

    #[test]
    fn insufficient_mana_rejects_pay_without_mutating() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 0, 0],
        };
        let initial_mana = [0, 0, 0, 0, 0, 1];
        state.set_mana(CONTROLLER, initial_mana).unwrap();

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );

        let err = resume(&mut state, &catalog, &entry, request, &answer("pay")).unwrap_err();
        assert!(!err.detail.is_empty());
        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
        assert_eq!(state.player(CONTROLLER).unwrap().mana, initial_mana);
        assert_eq!(
            events::journal(&state)
                .iter()
                .filter(|event| matches!(event.kind, EventKind::ResolutionManaPaid { .. }))
                .count(),
            0
        );
    }

    #[test]
    fn departed_source_is_noop() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Graveyard);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };

        let progress = begin(&mut state, &catalog, &entry, &cost).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.card(permanent.id).unwrap().zone, Zone::Graveyard);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap_or(0),
            0
        );
    }

    #[test]
    fn scale_cost_and_validate_reject_overflow_and_forged_price() {
        let catalog = upkeep_catalog();
        let (mut state, _permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 0, 0],
        };
        assert!(scale_cost(&cost, u32::from(u16::MAX)).is_err());

        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());
        let forged_odd = ResolutionManaRequest {
            price: ManaCost {
                generic: 3,
                colored: [0, 0, 0, 0, 0, 0],
            },
            ..request.clone()
        };
        assert!(validate(&state, &catalog, &entry, &forged_odd, &cost).is_err());
        let forged_zero = ResolutionManaRequest {
            price: ManaCost {
                generic: 0,
                colored: [0, 0, 0, 0, 0, 0],
            },
            ..request
        };
        assert!(validate(&state, &catalog, &entry, &forged_zero, &cost).is_err());
    }

    #[test]
    fn resume_rejects_stale_payer_and_resolving_frame() {
        let catalog = upkeep_catalog();
        let (mut state, permanent, entry) = setup_state(&catalog, Zone::Battlefield);
        let cost = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 0, 0, 0],
        };
        let request = extract_request(begin(&mut state, &catalog, &entry, &cost).unwrap());

        let stale_payer = ResolutionManaRequest {
            payer: SeatId(1),
            ..request.clone()
        };
        assert!(resume(&mut state, &catalog, &entry, stale_payer, &answer("decline")).is_err());

        let stale_frame = ResolutionManaRequest {
            resolving: StackId(99),
            ..request
        };
        assert!(resume(&mut state, &catalog, &entry, stale_frame, &answer("decline")).is_err());

        assert_eq!(state.object(permanent).unwrap().zone, Zone::Battlefield);
        assert_eq!(
            state.counter_kind_count(permanent, CounterKind::Age).unwrap(),
            1
        );
    }
}
