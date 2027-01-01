//! Controller chosen-impulse exile helper (`Operation::ExileTopAndChooseForPlay`).
//!
//! Exiles the top `count` cards of the resolving controller's library face up
//! through ordinary zone-change preparation/commit (honoring replacement effects
//! and departure demands), then:
//! - If 0 cards arrived face up in exile, completes with `skipped`.
//! - If 1 card arrived face up in exile, immediately publishes the face-up
//!   exile proof and banks a `PermittedPlayPrice::Printed` play permission for
//!   `duration` without suspending.
//! - If 2+ cards arrived face up in exile, suspends with
//!   `PendingInstruction::ChooseExiledForPlay` presenting a closed 1-of-N
//!   `ChoiceSlot` over the exact exiled incarnations. On resume, publishes and
//!   banks the play permission for **only** the chosen card; unchosen cards
//!   remain face up in exile without a play permission.

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use super::{
    EffectProgress, PendingInstruction, cause, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::ImpulseDuration;
use crate::game::events::{self, DepartureDemand, ZoneArrival, ZoneProposal};
use crate::game::scheduler::StackEntry;
use crate::game::state::{
    PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

pub(crate) const EXILE_TOP_CHOOSE_SLOT: &str = "exile_top_choose_play";

fn is_default_impulse_duration(duration: &ImpulseDuration) -> bool {
    matches!(duration, ImpulseDuration::UntilEndOfNextTurn)
}

mod zone_arrival_vec {
    use serde::{Deserialize, Deserializer, Serialize, Serializer};

    use crate::game::events::{EventId, ZoneArrival, ZoneDeparture};
    use crate::game::state::{ObjectRef, Zone};

    #[derive(Serialize, Deserialize)]
    #[serde(deny_unknown_fields)]
    struct ZoneArrivalWire {
        previous: ObjectRef,
        object: ObjectRef,
        destination: Zone,
        event: EventId,
        departure: ZoneDeparture,
    }

    pub(super) fn serialize<S>(arrivals: &[ZoneArrival], serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        let wire: Vec<ZoneArrivalWire> = arrivals
            .iter()
            .map(|a| ZoneArrivalWire {
                previous: a.previous,
                object: a.object,
                destination: a.destination,
                event: a.event,
                departure: a.departure.clone(),
            })
            .collect();
        wire.serialize(serializer)
    }

    pub(super) fn deserialize<'de, D>(deserializer: D) -> Result<Vec<ZoneArrival>, D::Error>
    where
        D: Deserializer<'de>,
    {
        let wire = Vec::<ZoneArrivalWire>::deserialize(deserializer)?;
        Ok(wire
            .into_iter()
            .map(|w| ZoneArrival {
                previous: w.previous,
                object: w.object,
                destination: w.destination,
                event: w.event,
                departure: w.departure,
            })
            .collect())
    }
}

/// Held state while waiting for the controller to choose which exiled card gets
/// play permission for `duration`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChooseExiledForPlayRequest {
    pub(crate) actor: SeatId,
    #[serde(default, skip_serializing_if = "is_default_impulse_duration")]
    pub(crate) duration: ImpulseDuration,
    #[serde(with = "zone_arrival_vec")]
    pub(crate) arrivals: Vec<ZoneArrival>,
    pub(crate) path: InstructionPath,
}

impl ChooseExiledForPlayRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "exile-top chosen-play continuation lost its resolving controller",
            ));
        }
        if !state.player(self.actor).is_ok_and(|seat| seat.in_game) {
            return Err(invalid_state(
                "exile-top chosen-play continuation lost its active controller",
            ));
        }
        if self.arrivals.is_empty() {
            return Err(invalid_state(
                "exile-top chosen-play continuation has no exiled candidates",
            ));
        }
        let mut seen = BTreeSet::new();
        for arrival in &self.arrivals {
            if !seen.insert(arrival.object) {
                return Err(invalid_state(
                    "exile-top chosen-play continuation repeats an exiled incarnation",
                ));
            }
            if arrival.destination != Zone::Exile {
                return Err(invalid_state(
                    "exile-top chosen-play candidate did not enter exile",
                ));
            }
            let card = state
                .object(arrival.object)
                .map_err(|error| effect_error(entry, error))?;
            if card.zone != Zone::Exile || card.owner != self.actor || card.face_down {
                return Err(invalid_state(
                    "exile-top chosen-play candidate is no longer face-up in its owner's exile zone",
                ));
            }
        }
        Ok(())
    }

    pub(crate) fn slot(&self) -> Result<ChoiceSlot, Error> {
        if self.arrivals.is_empty() {
            return Err(invalid_state(
                "exile-top chosen-play choice requires at least one candidate",
            ));
        }
        Ok(ChoiceSlot {
            id: EXILE_TOP_CHOOSE_SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .arrivals
                .iter()
                .map(|arrival| ChoiceValue::Target {
                    target: Target::Object {
                        object: arrival.object,
                    },
                })
                .collect(),
        })
    }
}

fn selection_error(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail)
}

pub(crate) fn decode_choice(
    arrivals: &[ZoneArrival],
    selection: &Selection,
) -> Result<ZoneArrival, Error> {
    if selection.choices.len() != 1 || selection.choices[0].slot != EXILE_TOP_CHOOSE_SLOT {
        return Err(selection_error(
            "expected exactly one exile_top_choose_play choice slot",
        ));
    }
    let [ChoiceValue::Target {
        target: Target::Object { object },
    }] = selection.choices[0].values.as_slice()
    else {
        return Err(selection_error(
            "expected exactly one exiled card object selection",
        ));
    };
    arrivals
        .iter()
        .find(|arrival| arrival.object == *object)
        .cloned()
        .ok_or_else(|| selection_error("selected card is not among the exiled candidates"))
}

fn grant_exile_play_permission(
    state: &mut State,
    entry: &StackEntry,
    actor: SeatId,
    duration: ImpulseDuration,
    arrival: &ZoneArrival,
) -> Result<(), Error> {
    let proof = events::publish_face_up_exile_with_duration(
        state,
        actor,
        std::slice::from_ref(arrival),
        cause(entry),
        PermittedPlayPrice::Printed,
        PlayPermissionDuration::from_impulse_duration(duration),
    )
    .map_err(|error| effect_error(entry, error))?;
    if !proof.arrivals().is_empty() {
        state
            .bank_play_permissions(&proof)
            .map_err(|error| effect_error(entry, error))?;
    }
    Ok(())
}

/// Execute `Operation::ExileTopAndChooseForPlay { count, duration }`.
pub(crate) fn execute_exile_top_and_choose_for_play(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: u16,
    duration: ImpulseDuration,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "exile_top_and_choose_for_play requires artifact schema 6",
        ));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let cards = state
        .scry_candidates(actor, usize::from(count))
        .map_err(|error| effect_error(entry, error))?;
    if cards.is_empty() {
        return Ok(completed(false));
    }
    let demands: BTreeMap<_, _> = cards
        .iter()
        .map(|&object| (object, DepartureDemand::default()))
        .collect();
    let proposals = cards
        .iter()
        .map(|&object| {
            ZoneProposal::for_object(state, object, Zone::Exile, None)
                .map_err(|error| effect_error(entry, error))
        })
        .collect::<Result<Vec<_>, _>>()?;
    let events::ZoneProgress::Complete(draft) =
        events::prepare_zone_change(state, catalog, proposals)
            .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "face-up exile encountered an unrepresented destination choice",
        ));
    };
    let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
        .map_err(|error| effect_error(entry, error))?;
    let exiled: Vec<ZoneArrival> = arrivals
        .into_iter()
        .filter(|arrival| {
            arrival.destination == Zone::Exile
                && state
                    .object(arrival.object)
                    .is_ok_and(|card| card.zone == Zone::Exile && !card.face_down)
        })
        .collect();
    if exiled.is_empty() {
        return Ok(completed(false));
    }
    if exiled.len() == 1 {
        grant_exile_play_permission(state, entry, actor, duration, &exiled[0])?;
        return Ok(completed(true));
    }
    let request = ChooseExiledForPlayRequest {
        actor,
        duration,
        arrivals: exiled,
        path: path.clone(),
    };
    Ok(pending_effect(
        entry,
        PendingInstruction::ChooseExiledForPlay { request },
    ))
}

/// Resume a suspended `PendingInstruction::ChooseExiledForPlay` choice.
pub(crate) fn resume_exile_top_and_choose_for_play(
    state: &mut State,
    _catalog: &Catalog,
    entry: &StackEntry,
    request: ChooseExiledForPlayRequest,
    selection: &Selection,
    pilot: SeatId,
) -> Result<EffectProgress, Error> {
    if pilot != request.actor() {
        return Err(Error::new(
            ErrorCode::ForeignPilot,
            "exile-top chosen-play reply belongs to another pilot",
        ));
    }
    request.validate(state, entry)?;
    let chosen = decode_choice(&request.arrivals, selection)?;
    grant_exile_play_permission(state, entry, request.actor, request.duration, &chosen)?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardLayout, CardProvenance, CardType,
        ManaColor, ManaCost, Operation, fixture_catalog_v6,
    };
    use crate::game::effects::{InstructionOutcome, resolve_next_instruction};
    use crate::game::scheduler::{self, ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "40000000-0000-0000-0000-000000000001";
    const CARD_A: &str = "40000000-0000-0000-0000-000000000002";
    const CARD_B: &str = "40000000-0000-0000-0000-000000000003";
    const CARD_C: &str = "40000000-0000-0000-0000-000000000004";

    fn red_cost(generic: u16, red: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, 0, red, 0, 0],
        }
    }

    fn test_card(id: &str, op: Option<Operation>) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(red_cost(1, 1)),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![op.unwrap_or(Operation::GainLife { amount: 1 })],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup(
        count: u16,
        duration: ImpulseDuration,
        library_bottom_to_top: &[&str],
    ) -> (Catalog, State, StackEntry) {
        let catalog = fixture_catalog_v6(vec![
            test_card(
                SOURCE_ID,
                Some(Operation::ExileTopAndChooseForPlay { count, duration }),
            ),
            test_card(CARD_A, None),
            test_card(CARD_B, None),
            test_card(CARD_C, None),
        ])
        .unwrap();
        let mut cards = vec![FixtureCard {
            definition: SOURCE_ID.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        for &def in library_bottom_to_top {
            cards.push(FixtureCard {
                definition: def.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            });
        }
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "exile-top-choose-test".into(),
                seed: 7,
                first_player: CASTER,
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
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.step = scheduler::Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        state.scheduler.turn.active = CASTER;
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (catalog, state, entry)
    }

    fn choose(object: crate::game::state::ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: EXILE_TOP_CHOOSE_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn chosen_impulse_two_this_turn_grants_permission_only_to_chosen_card() {
        let (catalog, mut state, entry) =
            setup(2, ImpulseDuration::ThisTurn, &[CARD_B, CARD_A]);
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("expected pending choice for 2 exiled cards");
        };
        let PendingInstruction::ChooseExiledForPlay { request } = decision.continuation.pending
        else {
            panic!("expected ChooseExiledForPlay continuation");
        };
        assert_eq!(request.arrivals.len(), 2);
        let slot = request.slot().unwrap();
        assert_eq!(slot.id, EXILE_TOP_CHOOSE_SLOT);
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert_eq!(slot.options.len(), 2);
        let chosen = request.arrivals[0].object;
        let unchosen = request.arrivals[1].object;

        let progress = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request,
            &choose(chosen),
            CASTER,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let grant = state
            .play_permission(CASTER, chosen)
            .expect("chosen card must receive play permission");
        assert_eq!(grant.price, PermittedPlayPrice::Printed);
        assert!(
            state.play_permission(CASTER, unchosen).is_none(),
            "unchosen card must remain exiled without permission"
        );
        assert!(state.play_permission(OPPONENT, chosen).is_none());

        // ThisTurn expires on turn 2.
        state.scheduler.turn.number = 2;
        assert!(state.play_permission(CASTER, chosen).is_none());
    }

    #[test]
    fn chosen_impulse_until_end_of_next_turn_persists_through_turn_two() {
        let (catalog, mut state, entry) =
            setup(2, ImpulseDuration::UntilEndOfNextTurn, &[CARD_B, CARD_A]);
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("expected pending choice");
        };
        let PendingInstruction::ChooseExiledForPlay { request } = decision.continuation.pending
        else {
            panic!("expected ChooseExiledForPlay");
        };
        let chosen = request.arrivals[0].object;
        resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request,
            &choose(chosen),
            CASTER,
        )
        .unwrap();
        assert!(state.play_permission(CASTER, chosen).is_some());
        state.scheduler.turn.number = 2;
        assert!(state.play_permission(CASTER, chosen).is_some());
        state.scheduler.turn.number = 3;
        assert!(state.play_permission(CASTER, chosen).is_none());
    }

    #[test]
    fn chosen_impulse_three_cards_permits_only_selected_one() {
        let (catalog, mut state, entry) =
            setup(3, ImpulseDuration::ThisTurn, &[CARD_C, CARD_B, CARD_A]);
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("expected pending choice for 3 exiled cards");
        };
        let PendingInstruction::ChooseExiledForPlay { request } = decision.continuation.pending
        else {
            panic!("expected ChooseExiledForPlay");
        };
        assert_eq!(request.arrivals.len(), 3);
        let chosen = request.arrivals[1].object;
        let others = [request.arrivals[0].object, request.arrivals[2].object];
        resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request,
            &choose(chosen),
            CASTER,
        )
        .unwrap();
        assert!(state.play_permission(CASTER, chosen).is_some());
        for other in others {
            assert!(state.play_permission(CASTER, other).is_none());
        }
    }

    #[test]
    fn chosen_impulse_short_and_empty_libraries() {
        // Single card left: no prompt needed, grants permission directly.
        let (catalog, mut state, entry) =
            setup(2, ImpulseDuration::ThisTurn, &[CARD_A]);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let exiled = state
            .objects_in(CASTER, Zone::Exile)
            .into_iter()
            .next()
            .map(|id| state.card(*id).unwrap().reference())
            .expect("single card should be exiled");
        assert!(state.play_permission(CASTER, exiled).is_some());

        // Empty library: skips cleanly with no prompt.
        let (catalog, mut state, entry) = setup(2, ImpulseDuration::ThisTurn, &[]);
        assert!(matches!(
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.objects_in(CASTER, Zone::Exile).is_empty());
    }

    #[test]
    fn chosen_impulse_rejects_foreign_pilot_bad_selection_and_stale_card() {
        let (catalog, mut state, entry) =
            setup(2, ImpulseDuration::ThisTurn, &[CARD_B, CARD_A]);
        let EffectProgress::Pending(decision) =
            resolve_next_instruction(&mut state, &catalog, &entry).unwrap()
        else {
            panic!("expected pending choice");
        };
        let PendingInstruction::ChooseExiledForPlay { request } = decision.continuation.pending
        else {
            panic!("expected ChooseExiledForPlay");
        };
        let chosen = request.arrivals[0].object;

        // Foreign pilot rejected.
        let err = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request.clone(),
            &choose(chosen),
            OPPONENT,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);

        // Empty selection rejected.
        let err = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request.clone(),
            &Selection::default(),
            CASTER,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        // Multiple selections rejected.
        let multi = Selection {
            choices: vec![ChoiceInput {
                slot: EXILE_TOP_CHOOSE_SLOT.into(),
                values: vec![
                    ChoiceValue::Target {
                        target: Target::Object {
                            object: request.arrivals[0].object,
                        },
                    },
                    ChoiceValue::Target {
                        target: Target::Object {
                            object: request.arrivals[1].object,
                        },
                    },
                ],
            }],
        };
        let err = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request.clone(),
            &multi,
            CASTER,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        // Unoffered object rejected.
        let source_ref = entry.object.source.unwrap();
        let err = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request.clone(),
            &choose(source_ref),
            CASTER,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);

        // Stale candidate (moved out of exile) fails closed.
        state
            .move_object(chosen, Zone::Graveyard, Some(CASTER))
            .unwrap();
        let err = resume_exile_top_and_choose_for_play(
            &mut state,
            &catalog,
            &entry,
            request,
            &choose(chosen),
            CASTER,
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }

    #[test]
    fn exile_top_and_choose_operation_serde_and_validation() {
        let default_op = Operation::ExileTopAndChooseForPlay {
            count: 2,
            duration: ImpulseDuration::UntilEndOfNextTurn,
        };
        default_op.validate().unwrap();
        let encoded = serde_json::to_value(&default_op).unwrap();
        assert!(encoded.get("duration").is_none());
        let decoded: Operation = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, default_op);

        let this_turn = Operation::ExileTopAndChooseForPlay {
            count: 3,
            duration: ImpulseDuration::ThisTurn,
        };
        this_turn.validate().unwrap();
        let encoded = serde_json::to_value(&this_turn).unwrap();
        assert_eq!(encoded["duration"], "this_turn");
        let decoded: Operation = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, this_turn);

        let zero = Operation::ExileTopAndChooseForPlay {
            count: 0,
            duration: ImpulseDuration::ThisTurn,
        };
        assert!(zero.validate().is_err());
    }
}
