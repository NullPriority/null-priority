//! Interactive untargeted land untap choice for `Operation::ChooseUntapLands`
//! (CR 115.1a, CR 608.2d, CR 608.2f, CR 701.26b).
//!
//! Most variants offer the resolving controller up to `maximum` live face-up
//! lands. A scheduled upkeep gives the committed active player one mandatory
//! choice among the lands they control. Chosen lands are untapped atomically through
//! `events::commit_ordinary_taps` (handling CR 122.1d stun counter replacement
//! and observer publishing). Already-untapped lands remain legal choices,
//! matching CR / `quorune/semantic_choices/untargeted_untap.py`.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::{
    artifacts::{CardType, Catalog, UntapLandsControllerScope},
    events,
    layers,
    scheduler::StackEntry,
    state::{ObjectRef, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target},
};

pub(super) const CHOOSE_UNTAP_LANDS_SLOT: &str = "choose_untap_lands";
pub(super) const MAX_CHOOSE_UNTAP_LANDS: u32 = 10;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ChooseUntapLandsChoice {
    actor: SeatId,
    maximum: u32,
    controller_scope: UntapLandsControllerScope,
    candidates: Vec<ObjectRef>,
}

impl ChooseUntapLandsChoice {
    /// Collect all eligible battlefield lands at resolution. Returns `Ok(None)`
    /// when no lands are eligible so the operation resolves as a no-op with no
    /// interactive prompt.
    pub(super) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        maximum: u32,
        controller_scope: UntapLandsControllerScope,
    ) -> Result<Option<Self>, Error> {
        if maximum == 0 || maximum > MAX_CHOOSE_UNTAP_LANDS {
            return Err(invalid_state(
                "choose_untap_lands maximum must be in 1..=10",
            ));
        }
        let actor = acting_player(state, entry, controller_scope)?;
        if controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer
            && !state.player(actor).is_ok_and(|player| player.in_game)
        {
            return Ok(None);
        }
        if !state.player(actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "choose_untap_lands controller is no longer in the game",
            ));
        }
        let candidates = eligible_lands(state, catalog, entry, actor, controller_scope)?;
        if candidates.is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            actor,
            maximum,
            controller_scope,
            candidates,
        }))
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn maximum(&self) -> u32 {
        self.maximum
    }

    pub(super) fn controller_scope(&self) -> UntapLandsControllerScope {
        self.controller_scope
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if self.maximum == 0 || self.maximum > MAX_CHOOSE_UNTAP_LANDS {
            return Err(invalid_state(
                "choose_untap_lands maximum must be in 1..=10",
            ));
        }
        if acting_player(state, entry, self.controller_scope)? != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "choose_untap_lands lost its original controller",
            ));
        }
        let current = eligible_lands(state, catalog, entry, self.actor, self.controller_scope)?;
        if current != self.candidates {
            return Err(invalid_state(
                "choose_untap_lands offer differs from current eligible lands",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let cap = (self.maximum as usize).min(self.candidates.len());
        let maximum = u16::try_from(cap)
            .map_err(|_| invalid_state("choose_untap_lands choice exceeds its reply bound"))?;
        let options = self
            .candidates
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .collect();
        Ok(ChoiceSlot {
            id: CHOOSE_UNTAP_LANDS_SLOT.to_owned(),
            min: u16::from(self.controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer),
            max: maximum,
            options,
        })
    }

    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may choose lands to untap",
            ));
        }
        self.validate(state, catalog, entry)?;
        let selected = self.decode_selection(selection, actor)?;
        if selected.is_empty() {
            return Ok(completed(false));
        }

        // Re-verify live eligibility for every chosen object before committing.
        for &object in &selected {
            let card = state.object(object)?;
            if !eligible_land_form(card, self.controller_scope) {
                return Err(invalid_state(
                    "chosen land is no longer a live face-up permanent on the battlefield",
                ));
            }
            let Some(facts) = layers::current_characteristics(state, catalog, object)
                .map_err(|error| effect_error(entry, error))?
            else {
                return Err(invalid_state(
                    "chosen land has no current battlefield characteristics",
                ));
            };
            if !facts.types.contains(&CardType::Land) {
                return Err(invalid_state("chosen permanent is no longer a land"));
            }
            if self.controller_scope != UntapLandsControllerScope::Any
                && facts.controller != self.actor
            {
                return Err(invalid_state(
                    "chosen land is no longer controlled by the resolving player",
                ));
            }
        }

        let emitted = events::commit_ordinary_taps(
            state,
            catalog,
            &selected,
            false,
            events::CommittedTapCause::Effect,
        )
        .map_err(|error| effect_error(entry, error))?;
        Ok(completed(!emitted.is_empty()))
    }

    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "only the resolving controller may choose lands to untap",
            ));
        }
        let values = match selection.choices.as_slice() {
            [] => &[][..],
            [choice] if choice.slot == CHOOSE_UNTAP_LANDS_SLOT => choice.values.as_slice(),
            _ => return Err(invalid("expected a single choose_untap_lands choice slot")),
        };
        if self.controller_scope == UntapLandsControllerScope::ScheduledUpkeepPlayer && values.len() != 1 {
            return Err(invalid("scheduled land untap requires exactly one land"));
        }
        if values.len() > self.maximum as usize {
            return Err(invalid("cannot choose more lands than the effect maximum"));
        }

        let mut chosen = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if self.candidates.binary_search(object).is_err() {
                        return Err(invalid(
                            "chosen object is not an eligible battlefield land",
                        ));
                    }
                    if !chosen.insert(*object) {
                        return Err(invalid("duplicate land selected for choose_untap_lands"));
                    }
                }
                _ => {
                    return Err(invalid(
                        "choose_untap_lands selection accepts only permanent object targets",
                    ));
                }
            }
        }
        Ok(chosen.into_iter().collect())
    }
}

fn eligible_land_form(card: &crate::game::state::Card, scope: UntapLandsControllerScope) -> bool {
    card.zone == Zone::Battlefield && !card.phased_out
        && (!card.face_down || scope == UntapLandsControllerScope::ScheduledUpkeepPlayer)
}

fn acting_player(state: &State, entry: &StackEntry, scope: UntapLandsControllerScope) -> Result<SeatId, Error> {
    use crate::game::events::{EventKind, TriggerContext};
    use crate::game::scheduler::{SchedulerEvent, Step};
    if scope != UntapLandsControllerScope::ScheduledUpkeepPlayer {
        return Ok(entry.object.controller);
    }
    let TriggerContext::ActualStep { event, turn, .. } = entry.trigger_context
    else { return Err(invalid_state("scheduled land untap requires its upkeep trigger")); };
    if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
        || !events::event_time(state, event).is_some_and(|stamp| stamp.turn_sequence == turn)
    {
        return Err(invalid_state("scheduled land untap changed its actual step"));
    }
    let Some(EventKind::Scheduler(SchedulerEvent::StepBegan { active, step:Step::Upkeep })) =
        events::event_at(state,event).map(|row| &row.kind)
    else { return Err(invalid_state("scheduled land untap lacks its committed upkeep")); };
    Ok(*active)
}

fn eligible_lands(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    controller_scope: UntapLandsControllerScope,
) -> Result<Vec<ObjectRef>, Error> {
    let mut lands = Vec::new();
    for card in state.battlefield() {
        if !eligible_land_form(card, controller_scope) {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = layers::current_characteristics(state, catalog, reference)
            .map_err(|error| effect_error(entry, error))?
        else {
            continue;
        };
        if !facts.types.contains(&CardType::Land) {
            continue;
        }
        if controller_scope != UntapLandsControllerScope::Any
            && facts.controller != actor
        {
            continue;
        }
        lands.push(reference);
    }
    lands.sort_unstable();
    lands.dedup();
    Ok(lands)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationSpec, CardDefinition, CardProvenance, ManaColor,
        ManaCost, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "30000000-0000-0000-0000-000000000001";
    const LAND: &str = "30000000-0000-0000-0000-000000000002";
    const CREATURE: &str = "30000000-0000-0000-0000-000000000003";

    fn fixture_def(id: &str, card_type: CardType, instructions: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let is_land = card_type == CardType::Land;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_land {
                "Island"
            } else if is_creature {
                "Creature"
            } else {
                "Spell"
            }
            .into(),
            card_types: vec![card_type],
            legendary: false,
            basic: is_land,
            token: false,
            subtypes: if is_land {
                vec!["island".into()]
            } else {
                vec![]
            },
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Blue]
            },
            color_identity: vec![ManaColor::Blue],
            mana_cost: (!is_land).then_some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: if is_land {
                vec![AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec::from_v1(ManaColor::Blue),
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                }]
            },
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    struct TestBoard {
        catalog: Catalog,
        state: State,
        entry: StackEntry,
        caster_land_a: ObjectRef,
        caster_land_b: ObjectRef,
        opp_land: ObjectRef,
        caster_creature: ObjectRef,
    }

    fn setup(maximum: u32, controller_scope: UntapLandsControllerScope) -> TestBoard {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(
                    SPELL,
                    CardType::Instant,
                    vec![Operation::ChooseUntapLands {
                        maximum,
                        controller_scope,
                    }],
                ),
                fixture_def(LAND, CardType::Land, vec![]),
                fixture_def(CREATURE, CardType::Creature, vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-choose-untap-lands".into(),
                seed: 23,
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
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: LAND.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: LAND.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                    FixtureCard {
                        definition: LAND.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: true,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let caster_bf: Vec<ObjectRef> = state
            .objects_in(CASTER, Zone::Battlefield)
            .iter()
            .map(|&id| state.card(id).unwrap().reference())
            .collect();
        let opp_land = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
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
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        TestBoard {
            catalog,
            state,
            entry,
            caster_land_a: caster_bf[0],
            caster_land_b: caster_bf[1],
            caster_creature: caster_bf[2],
            opp_land,
        }
    }

    fn selection_for(objects: Vec<ObjectRef>) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: CHOOSE_UNTAP_LANDS_SLOT.into(),
                values: objects
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            }],
        }
    }

    #[test]
    fn scheduled_untap_requires_one_land_from_the_actual_upkeep_player() {
        use crate::game::events::{EventKind, TriggerContext, TriggerId, TriggerReceiptId};
        use crate::game::scheduler::{SchedulerEvent, Step};
        let mut board = setup(1, UntapLandsControllerScope::Controller);
        if !events::has_event_time(&board.state) {
            events::enable_event_time(&mut board.state).unwrap();
        }
        board.state.scheduler.turn.number = 1;
        board.state.scheduler.turn.step = Step::Upkeep;
        board.state.scheduler.turn.active = OPPONENT;
        board.state.scheduler.step_occurrence = 2;
        let event = events::emit(&mut board.state, EventKind::Scheduler(SchedulerEvent::StepBegan {
            active: OPPONENT,
            step: Step::Upkeep,
        })).unwrap();
        let scope = UntapLandsControllerScope::ScheduledUpkeepPlayer;
        assert!(ChooseUntapLandsChoice::prepare(&board.state, &board.catalog, &board.entry, 1, scope).is_err());
        board.entry.trigger_context = TriggerContext::ActualStep { event, turn: 1, source_owner: CASTER };
        board.entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause: event, discovery: None });
        let choice = ChooseUntapLandsChoice::prepare(&board.state, &board.catalog, &board.entry, 1, scope)
            .unwrap().unwrap();
        let slot = choice.slot(&board.state, &board.catalog, &board.entry).unwrap();
        assert_eq!(choice.actor(), OPPONENT);
        assert_eq!((slot.min, slot.max, slot.options.len()), (1, 1, 1));
        for (actor, pick) in [(CASTER, vec![board.opp_land]), (OPPONENT, vec![]),
            (OPPONENT, vec![board.caster_land_a])]
        {
            assert!(choice.resolve(&mut board.state, &board.catalog, &board.entry,
                &selection_for(pick), actor).is_err());
        }
        choice.resolve(&mut board.state, &board.catalog, &board.entry,
            &selection_for(vec![board.opp_land]), OPPONENT).unwrap();
        assert!(!board.state.object(board.opp_land).unwrap().tapped);
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);
    }

    #[test]
    fn untap_fewer_than_maximum_untaps_only_selected() {
        let mut board = setup(3, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            3,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let slot = choice
            .slot(&board.state, &board.catalog, &board.entry)
            .unwrap();
        assert_eq!(slot.min, 0);
        assert_eq!(slot.max, 3);
        assert_eq!(slot.options.len(), 3);

        let progress = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a]),
                CASTER,
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!board.state.object(board.caster_land_a).unwrap().tapped);
        assert!(board.state.object(board.caster_land_b).unwrap().tapped);
        assert!(board.state.object(board.opp_land).unwrap().tapped);
    }

    #[test]
    fn untap_full_maximum_any_scope_untaps_own_and_opponent_lands() {
        let mut board = setup(2, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            2,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let progress = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a, board.opp_land]),
                CASTER,
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!board.state.object(board.caster_land_a).unwrap().tapped);
        assert!(!board.state.object(board.opp_land).unwrap().tapped);
        assert!(board.state.object(board.caster_land_b).unwrap().tapped);
        assert!(board.state.object(board.caster_creature).unwrap().tapped);
    }

    #[test]
    fn controller_scope_excludes_and_rejects_opponent_land() {
        let mut board = setup(3, UntapLandsControllerScope::Controller);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            3,
            UntapLandsControllerScope::Controller,
        )
        .unwrap()
        .unwrap();
        let slot = choice
            .slot(&board.state, &board.catalog, &board.entry)
            .unwrap();
        assert_eq!(slot.max, 2);
        assert_eq!(slot.options.len(), 2);

        let err = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a, board.opp_land]),
                CASTER,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);
        assert!(board.state.object(board.opp_land).unwrap().tapped);
    }

    #[test]
    fn duplicate_selection_rejected_without_mutating() {
        let mut board = setup(3, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            3,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let err = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a, board.caster_land_a]),
                CASTER,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);
    }

    #[test]
    fn exceeding_maximum_rejected_without_mutating() {
        let mut board = setup(1, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            1,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let err = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a, board.caster_land_b]),
                CASTER,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);
        assert!(board.state.object(board.caster_land_b).unwrap().tapped);
    }

    #[test]
    fn phased_out_land_and_non_land_excluded_and_rejected() {
        let mut board = setup(3, UntapLandsControllerScope::Any);
        board.state.object_mut(board.caster_land_b).unwrap().phased_out = true;
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            3,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let slot = choice
            .slot(&board.state, &board.catalog, &board.entry)
            .unwrap();
        assert_eq!(slot.options.len(), 2);

        for bad in [board.caster_land_b, board.caster_creature] {
            let err = choice
                .resolve(
                    &mut board.state,
                    &board.catalog,
                    &board.entry,
                    &selection_for(vec![board.caster_land_a, bad]),
                    CASTER,
                )
                .unwrap_err();
            assert_eq!(err.code, ErrorCode::InvalidSelection);
            assert!(board.state.object(board.caster_land_a).unwrap().tapped);
        }
    }

    #[test]
    fn empty_choice_allowed_and_foreign_pilot_rejected() {
        let mut board = setup(2, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            2,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let err = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a]),
                OPPONENT,
            )
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::ForeignPilot);
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);

        let progress = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![]),
                CASTER,
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(board.state.object(board.caster_land_a).unwrap().tapped);
    }

    #[test]
    fn untouched_untapped_land_remains_eligible_and_no_lands_returns_none() {
        let mut board = setup(2, UntapLandsControllerScope::Controller);
        board.state.set_tapped(board.caster_land_a, false).unwrap();
        board.state.set_tapped(board.caster_land_b, false).unwrap();
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            2,
            UntapLandsControllerScope::Controller,
        )
        .unwrap()
        .unwrap();
        let progress = choice
            .resolve(
                &mut board.state,
                &board.catalog,
                &board.entry,
                &selection_for(vec![board.caster_land_a]),
                CASTER,
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        board.state.object_mut(board.caster_land_a).unwrap().phased_out = true;
        board.state.object_mut(board.caster_land_b).unwrap().phased_out = true;
        let none = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            2,
            UntapLandsControllerScope::Controller,
        )
        .unwrap();
        assert!(none.is_none());
    }

    #[test]
    fn serde_roundtrip_and_operation_validation() {
        let board = setup(7, UntapLandsControllerScope::Any);
        let choice = ChooseUntapLandsChoice::prepare(
            &board.state,
            &board.catalog,
            &board.entry,
            7,
            UntapLandsControllerScope::Any,
        )
        .unwrap()
        .unwrap();
        let encoded = serde_json::to_string(&choice).unwrap();
        let reopened: ChooseUntapLandsChoice = serde_json::from_str(&encoded).unwrap();
        assert_eq!(choice, reopened);

        let op = Operation::ChooseUntapLands {
            maximum: 7,
            controller_scope: UntapLandsControllerScope::Any,
        };
        assert!(op.validate().is_ok());
        assert!(op.requires_v6());
        assert!(
            Operation::ChooseUntapLands {
                maximum: 0,
                controller_scope: UntapLandsControllerScope::Any,
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::ChooseUntapLands {
                maximum: 11,
                controller_scope: UntapLandsControllerScope::Controller,
            }
            .validate()
            .is_err()
        );
    }
}
