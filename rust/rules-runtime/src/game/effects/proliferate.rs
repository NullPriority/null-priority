//! CR 701.27 (formerly; CR 701.34 in current CR): Proliferate.
//!
//! The controller chooses any subset (including the empty set) of live
//! permanents and in-game players that currently have at least one counter.
//! For each chosen permanent or player, add one more counter of each kind
//! already on it.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::{
    artifacts::{Catalog, CounterKind},
    events::{self, CounterDirection, ResolvedCounterLeg},
    scheduler::StackEntry,
    state::{ObjectRef, PlayerCounterTransition, SeatId, State, Zone},
    wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target},
};

fn increment_each_counter_kind(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    cause: Option<events::EventId>,
    chosen_permanents: Vec<ObjectRef>,
    chosen_players: Vec<SeatId>,
) -> Result<bool, Error> {
    let mut permanent_legs = Vec::new();
    for object in chosen_permanents {
        let card = state.object(object)?;
        if card.zone != Zone::Battlefield || card.phased_out {
            return Err(invalid_state(
                "chosen proliferate permanent is no longer present on the battlefield",
            ));
        }
        for (name, &count) in &card.counters {
            if count == 0 {
                continue;
            }
            let Some(counter) = CounterKind::for_name(name) else {
                return Err(invalid_state(
                    "chosen proliferate permanent has an unsupported counter kind",
                ));
            };
            permanent_legs.push(ResolvedCounterLeg {
                object,
                counter,
                direction: CounterDirection::Place,
                amount: 1,
                cause,
            });
        }
    }

    let player_transitions = player_counter_transitions(state, chosen_players, false)?;

    // Preflight permanent counter legs before mutating either domain so a
    // validation/overflow error leaves state untouched.
    let prepared_permanents = if permanent_legs.is_empty() {
        None
    } else {
        Some(
            events::prepare_resolved_counters_with_actor(state, permanent_legs, Some(actor))
                .map_err(|error| effect_error(entry, error))?,
        )
    };

    let mut changed = false;
    if let Some(prepared) = prepared_permanents {
        let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
            .map_err(|error| effect_error(entry, error))?;
        changed |= !receipts.is_empty();
    }
    if !player_transitions.is_empty() {
        state.commit_player_counter_transitions(&player_transitions)?;
        changed = true;
    }
    Ok(changed)
}

fn player_counter_transitions(
    state: &State, seats: Vec<SeatId>, double: bool,
) -> Result<Vec<PlayerCounterTransition>, Error> {
    let mut transitions = Vec::new();
    for seat in seats {
        for (counter, before) in state.all_player_counters(seat)? {
            if before == 0 {
                continue;
            }
            let additional = if double { before } else { 1 };
            let after = before.checked_add(additional)
                .ok_or_else(|| invalid_state("player counter quantity overflow"))?;
            transitions.push(PlayerCounterTransition { seat, counter, before, after });
        }
    }
    Ok(transitions)
}

pub(super) fn double_controller_counters(state: &mut State, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let transitions = player_counter_transitions(state, vec![entry.object.controller], true)?;
    if transitions.is_empty() {
        return Ok(completed(false));
    }
    state.commit_player_counter_transitions(&transitions)?;
    Ok(completed(true))
}

pub(super) fn increment_target_counter_kinds(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target: Target,
) -> Result<EffectProgress, Error> {
    let (permanents, players) = match target {
        Target::Object { object } => (vec![object], Vec::new()),
        Target::Player { seat } => (Vec::new(), vec![seat]),
        _ => return Err(invalid_state("counter-kind increment targets a permanent or player")),
    };
    Ok(completed(increment_each_counter_kind(
        state, catalog, entry, entry.object.controller, super::cause(entry), permanents, players,
    )?))
}

/// A live resolving instruction has a stable arrival count. Every accepted
/// reply, including an empty one, consumes one step of this exact instruction.
pub(super) fn remaining_for_creature_arrivals(
    state: &State, catalog: &Catalog, entry: &StackEntry,
) -> Result<(crate::game::artifacts::InstructionPath, usize), Error> {
    use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction, TurnMetric};
    use crate::game::layers::{MatchContext, ReadStage, read_quantity_wide};
    use crate::game::scheduler::SchedulerEvent;
    let path = crate::game::artifacts::InstructionPath::flat(entry.instruction)
        .ok_or_else(|| invalid_state("Repeated proliferate lost its instruction path"))?;
    let quantity = QueryQuantity {
        domain: QueryDomain::TurnHistory(TurnMetric::ControlledNontokenCreaturesEntered),
        predicate: Default::default(), reduction: QueryReduction::Count,
    };
    let actor = entry.object.controller;
    let total = read_quantity_wide(state, catalog, &quantity, MatchContext {
        controller: actor, source: entry.object.source,
    }, ReadStage::StablePublic)?.ok_or_else(|| invalid_state("Missing arrival count for proliferate"))?;
    let cause = super::cause(entry).ok_or_else(|| invalid_state("Repeated proliferate lacks an announcement"))?;
    let mut accepted = BTreeSet::new();
    for row in events::events_after(state, cause) {
        if let events::EventKind::Scheduler(SchedulerEvent::EffectChoiceAccepted {
            actor: owner, decision, stack, path: accepted_path, ..
        }) = &row.kind && *stack == entry.id && *accepted_path == path
            && (*owner != actor || !accepted.insert(*decision))
        {
            return Err(invalid_state("Repeated proliferate has inconsistent choice history"));
        }
    }
    let remaining = usize::try_from(total).ok().and_then(|total| total.checked_sub(accepted.len()))
        .ok_or_else(|| invalid_state("Repeated proliferate exceeded its arrival count"))?;
    Ok((path, remaining))
}

pub(super) const PROLIFERATE_SLOT: &str = "proliferate_subjects";

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ProliferateChoice {
    actor: SeatId,
    permanents: Vec<ObjectRef>,
    players: Vec<SeatId>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    phase_selection: bool,
}

impl ProliferateChoice {
    /// Collect all eligible battlefield permanents and in-game players that
    /// currently carry at least one counter. Returns `Ok(None)` when nothing
    /// is eligible so the operation resolves as a no-op with no prompt.
    pub(super) fn prepare(state: &State, entry: &StackEntry) -> Result<Option<Self>, Error> {
        let actor = entry.object.controller;
        if !state.player(actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "proliferate controller is no longer in the game",
            ));
        }
        let (permanents, players) = eligible_subjects(state)?;
        if permanents.is_empty() && players.is_empty() {
            return Ok(None);
        }
        Ok(Some(Self {
            actor,
            permanents,
            players,
            phase_selection: false,
        }))
    }

    fn slot_id(&self) -> &'static str {
        if self.phase_selection { "phase_out_proliferated" } else { PROLIFERATE_SLOT }
    }

    // This spell has one operation. Its own announcement identifies precisely
    // the committed positive placements, even when a proposed leg was prevented.
    fn phase_candidates(state: &State, entry: &StackEntry) -> Result<Vec<ObjectRef>, Error> {
        let cause = super::cause(entry).or(entry.public_announcement)
            .ok_or_else(|| invalid_state("phase-out lacks a spell announcement"))?;
        let mut result = BTreeSet::new();
        for row in events::events_after(state, cause) {
            if row.cause == Some(cause)
                && let events::EventKind::CounterPlaced { subject, amount, actor: Some(actor), .. } = row.kind
                && amount > 0 && actor == entry.object.controller
                && state.object(subject).is_ok_and(|card| card.zone == Zone::Battlefield
                    && !card.phased_out && card.controller == actor)
            {
                result.insert(subject);
            }
        }
        Ok(result.into_iter().collect())
    }

    pub(super) fn validate_stage(&self, state: &State, entry: &StackEntry, phase: bool) -> Result<(), Error> {
        if self.phase_selection && !phase {
            return Err(invalid_state("ordinary proliferate cannot phase out"));
        }
        if phase {
            let candidates = Self::phase_candidates(state, entry)?;
            if self.phase_selection != !candidates.is_empty() {
                return Err(invalid_state("phase-out choice does not match committed placements"));
            }
        }
        Ok(())
    }

    pub(super) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(super) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if entry.object.controller != self.actor
            || !state.player(self.actor).is_ok_and(|player| player.in_game)
        {
            return Err(invalid_state(
                "proliferate lost its original controller",
            ));
        }
        let (permanents, players) = if self.phase_selection {
            (Self::phase_candidates(state, entry)?, Vec::new())
        } else {
            eligible_subjects(state)?
        };
        if permanents != self.permanents || players != self.players {
            return Err(invalid_state(
                "proliferate offer differs from current eligible subjects",
            ));
        }
        Ok(())
    }

    pub(super) fn slot(&self, state: &State, entry: &StackEntry) -> Result<ChoiceSlot, Error> {
        self.validate(state, entry)?;
        let total = self.permanents.len().checked_add(self.players.len()).ok_or_else(|| {
            invalid_state("proliferate choice exceeds its reply bound")
        })?;
        let maximum = u16::try_from(total)
            .map_err(|_| invalid_state("proliferate choice exceeds its reply bound"))?;
        let options = self
            .permanents
            .iter()
            .copied()
            .map(|object| ChoiceValue::Target {
                target: Target::Object { object },
            })
            .chain(self.players.iter().copied().map(|seat| ChoiceValue::Target {
                target: Target::Player { seat },
            }))
            .collect();
        Ok(ChoiceSlot {
            id: self.slot_id().to_owned(),
            min: 0,
            max: maximum,
            options,
        })
    }

    #[cfg(test)]
    pub(super) fn resolve(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        self.resolve_stage(state, catalog, entry, selection, actor, false)
    }

    pub(super) fn resolve_stage(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
        phase: bool,
    ) -> Result<EffectProgress, Error> {
        self.validate(state, entry)?;
        self.validate_stage(state, entry, phase)?;
        let (chosen_permanents, chosen_players) = self.decode_selection(selection, actor)?;
        if self.phase_selection {
            if !chosen_permanents.is_empty() {
                events::commit_effect_phase_out(state, catalog, entry, &chosen_permanents,
                    crate::game::layers::PhaseReturn::Untap)
                    .map_err(|error| effect_error(entry, error))?;
            }
            return Ok(completed(true));
        }
        if chosen_permanents.is_empty() && chosen_players.is_empty() {
            return Ok(completed(false));
        }

        let cause = super::cause(entry).or(if phase { entry.public_announcement } else { None });
        let changed = increment_each_counter_kind(
            state, catalog, entry, actor, cause, chosen_permanents, chosen_players,
        )?;
        if phase {
            let permanents = Self::phase_candidates(state, entry)?;
            if !permanents.is_empty() {
                return Ok(super::pending_effect(entry, super::PendingInstruction::Proliferate {
                    request: Self { actor, permanents, players: vec![], phase_selection: true },
                }));
            }
        }
        Ok(completed(changed))
    }

    fn decode_selection(
        &self,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<(Vec<ObjectRef>, Vec<SeatId>), Error> {
        let invalid = |msg: &'static str| Error::new(ErrorCode::InvalidSelection, msg);
        if actor != self.actor {
            return Err(invalid("only the controlling player may choose proliferate subjects"));
        }
        let values = match selection.choices.as_slice() {
            [] => return Ok((Vec::new(), Vec::new())),
            [choice] if choice.slot == self.slot_id() => choice.values.as_slice(),
            _ => return Err(invalid("expected a single proliferate_subjects choice slot")),
        };

        let mut chosen_permanents = BTreeSet::new();
        let mut chosen_players = BTreeSet::new();
        for value in values {
            match value {
                ChoiceValue::Target {
                    target: Target::Object { object },
                } => {
                    if self.permanents.binary_search(object).is_err() {
                        return Err(invalid(
                            "proliferate permanent must currently have at least one counter",
                        ));
                    }
                    if !chosen_permanents.insert(*object) {
                        return Err(invalid("duplicate permanent selected for proliferate"));
                    }
                }
                ChoiceValue::Target {
                    target: Target::Player { seat },
                } => {
                    if self.players.binary_search(seat).is_err() {
                        return Err(invalid(
                            "proliferate player must currently have at least one counter",
                        ));
                    }
                    if !chosen_players.insert(*seat) {
                        return Err(invalid("duplicate player selected for proliferate"));
                    }
                }
                _ => {
                    return Err(invalid(
                        "proliferate selection accepts only permanent or player targets",
                    ));
                }
            }
        }
        Ok((
            chosen_permanents.into_iter().collect(),
            chosen_players.into_iter().collect(),
        ))
    }
}

fn eligible_subjects(state: &State) -> Result<(Vec<ObjectRef>, Vec<SeatId>), Error> {
    let mut permanents = Vec::new();
    let mut players = Vec::new();
    for seat in state.live_seats() {
        if state.player_counter_total(seat)? > 0 {
            players.push(seat);
        }
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or_else(|| invalid_state("battlefield object missing from state"))?;
            if card.zone != Zone::Battlefield || card.phased_out {
                continue;
            }
            let mut has_counter = false;
            for (name, &count) in &card.counters {
                if count == 0 {
                    continue;
                }
                if CounterKind::for_name(name).is_none() {
                    return Err(invalid_state(
                        "battlefield permanent has an unsupported counter kind for proliferate",
                    ));
                }
                has_counter = true;
            }
            if has_counter {
                permanents.push(card.reference());
            }
        }
    }
    permanents.sort_unstable();
    permanents.dedup();
    players.sort_unstable();
    players.dedup();
    Ok((permanents, players))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, PlayerCounterName, StackId,
    };
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "20000000-0000-0000-0000-000000000001";
    const CREATURE: &str = "20000000-0000-0000-0000-000000000002";

    fn fixture_def(id: &str, card_type: CardType, instructions: Vec<Operation>) -> CardDefinition {
        let is_creature = card_type == CardType::Creature;
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: if is_creature { "Creature" } else { "Spell" }.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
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

    #[test]
    fn targeted_counter_kind_increment_and_controller_doubling_use_existing_kinds() {
        let (catalog, mut state, entry, own_creature, rival_creature) = setup();
        state.add_counters(own_creature, "+1/+1", 2).unwrap();
        state.add_counters(own_creature, "charge", 1).unwrap();
        state.add_counters(rival_creature, "charge", 1).unwrap();
        state.add_player_counters(CASTER, &PlayerCounterName::energy(), 2).unwrap();
        state.add_player_counters(CASTER, &PlayerCounterName::rad(), 1).unwrap();
        state.add_player_counters(OPPONENT, &PlayerCounterName::energy(), 1).unwrap();

        increment_target_counter_kinds(&mut state,&catalog,&entry,Target::Object { object: own_creature }).unwrap();
        assert_eq!(state.counter_count(own_creature, "+1/+1").unwrap(), 3);
        assert_eq!(state.counter_count(own_creature, "charge").unwrap(), 2);
        assert_eq!(state.counter_count(rival_creature, "charge").unwrap(), 1);
        increment_target_counter_kinds(&mut state,&catalog,&entry,Target::Player { seat: CASTER }).unwrap();
        assert_eq!(state.all_player_counters(CASTER).unwrap().get(&PlayerCounterName::energy()), Some(&3));
        double_controller_counters(&mut state, &entry).unwrap();
        let own = state.all_player_counters(CASTER).unwrap();
        assert_eq!(own.get(&PlayerCounterName::energy()), Some(&6));
        assert_eq!(own.get(&PlayerCounterName::rad()), Some(&4));
        assert_eq!(state.all_player_counters(OPPONENT).unwrap().get(&PlayerCounterName::energy()), Some(&1));
        let before = state.clone();
        assert!(increment_target_counter_kinds(&mut state,&catalog,&entry,
            Target::Stack { stack: entry.id }).is_err());
        assert_eq!(state, before);
    }

    fn setup() -> (Catalog, State, StackEntry, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                fixture_def(SPELL, CardType::Sorcery, vec![Operation::Proliferate]),
                fixture_def(CREATURE, CardType::Creature, vec![]),
            ],
            vec![],
        )
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-proliferate".into(),
                seed: 19,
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
                        definition: CREATURE.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let spell_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(spell_id).unwrap().reference();
        let stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let caster_creature = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let opp_creature = state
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
        (catalog, state, entry, caster_creature, opp_creature)
    }

    fn place_counter(state: &mut State, catalog: &Catalog, object: ObjectRef, kind: CounterKind, amount: u32) {
        let prepared = events::prepare_resolved_counters(
            state,
            vec![ResolvedCounterLeg {
                object,
                counter: kind,
                direction: CounterDirection::Place,
                amount,
                cause: None,
            }],
        )
        .unwrap();
        events::commit_counters_with_catalog(state, catalog, prepared).unwrap();
    }

    fn selection_for(targets: Vec<Target>) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: PROLIFERATE_SLOT.into(),
                values: targets
                    .into_iter()
                    .map(|target| ChoiceValue::Target { target })
                    .collect(),
            }],
        }
    }

    #[test]
    fn phase_selection_binds_only_controlled_placements_from_this_spell() {
        let (catalog, mut state, mut entry, own, other) = setup();
        events::enable_event_time(&mut state).unwrap();
        let parent = events::emit(&mut state, events::EventKind::Scheduler(
            crate::game::scheduler::SchedulerEvent::TurnBegan { active: CASTER, number: 1 }
        )).unwrap();
        entry.action_announcement = Some(parent);
        state.scheduler.stack.push(entry.clone());
        for object in [own, other] {
            place_counter(&mut state,&catalog,object,CounterKind::Charge,1);
        }
        let choice = ProliferateChoice::prepare(&state,&entry).unwrap().unwrap();
        let reply = selection_for(vec![Target::Object { object: own }, Target::Object { object: other }]);
        let EffectProgress::Pending(decision) = choice.resolve_stage(
            &mut state,&catalog,&entry,&reply,CASTER,true,
        ).unwrap() else { panic!("expected a separate phase choice"); };
        let super::super::PendingInstruction::Proliferate { request } = decision.continuation.pending
            else { panic!("wrong pending choice"); };
        let held: ProliferateChoice = serde_json::from_slice(&serde_json::to_vec(&request).unwrap()).unwrap();
        assert_eq!(held.permanents, [own]);
        assert!(held.players.is_empty());
        assert!(held.validate_stage(&state,&entry,false).is_err());
        assert!(choice.validate_stage(&state,&entry,true).is_err());
        let select = |object| Selection { choices: vec![ChoiceInput {
            slot: "phase_out_proliferated".into(), values: vec![ChoiceValue::Target {
                target: Target::Object { object },
            }],
        }] };
        assert!(held.resolve_stage(&mut state,&catalog,&entry,&select(other),CASTER,true).is_err());
        held.resolve_stage(&mut state,&catalog,&entry,&select(own),CASTER,true).unwrap();
        assert!(state.object(own).unwrap().phased_out);
        assert!(!state.object(other).unwrap().phased_out);
    }

    #[test]
    fn multi_counter_permanent_gets_plus_one_of_each_kind() {
        let (catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::PlusOnePlusOne, 2);
        place_counter(&mut state, &catalog, caster_creature, CounterKind::Charge, 1);
        place_counter(&mut state, &catalog, caster_creature, CounterKind::Stun, 3);

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![Target::Object {
            object: caster_creature,
        }]);
        let progress = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::PlusOnePlusOne).unwrap(),
            3
        );
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::Charge).unwrap(),
            2
        );
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::Stun).unwrap(),
            4
        );
        // Absent counter kind stays absent.
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::Oil).unwrap(),
            0
        );
    }

    #[test]
    fn player_poison_and_energy_proliferate() {
        let (catalog, mut state, entry, _caster_creature, _opp_creature) = setup();
        state
            .add_player_counters(OPPONENT, &PlayerCounterName::poison(), 9)
            .unwrap();
        state
            .add_player_counters(CASTER, &PlayerCounterName::energy(), 2)
            .unwrap();

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![
            Target::Player { seat: OPPONENT },
            Target::Player { seat: CASTER },
        ]);
        let progress = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player_poison(OPPONENT).unwrap(), 10);
        assert!(state.has_lethal_poison(OPPONENT).unwrap());
        assert_eq!(state.player_energy(CASTER).unwrap(), 3);
        assert_eq!(state.player_energy(OPPONENT).unwrap(), 0);
        assert_eq!(state.player_poison(CASTER).unwrap(), 0);
    }

    #[test]
    fn zero_counter_permanent_rejected_without_mutating() {
        let (catalog, mut state, entry, caster_creature, opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::PlusOnePlusOne, 1);

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![
            Target::Object {
                object: caster_creature,
            },
            Target::Object {
                object: opp_creature,
            },
        ]);
        let err = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::PlusOnePlusOne).unwrap(),
            1
        );
        assert!(!state.has_any_counter(opp_creature));
    }

    #[test]
    fn empty_choice_allowed_and_leaves_state_unchanged() {
        let (catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::PlusOnePlusOne, 2);

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let progress = choice
            .resolve(&mut state, &catalog, &entry, &selection_for(vec![]), CASTER)
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::PlusOnePlusOne).unwrap(),
            2
        );
    }

    #[test]
    fn wrong_actor_rejected_without_mutating() {
        let (catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::PlusOnePlusOne, 2);

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![Target::Object {
            object: caster_creature,
        }]);
        let err = choice
            .resolve(&mut state, &catalog, &entry, &selection, OPPONENT)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::PlusOnePlusOne).unwrap(),
            2
        );
    }

    #[test]
    fn duplicate_selection_rejected_without_mutating() {
        let (catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::Charge, 1);

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![
            Target::Object {
                object: caster_creature,
            },
            Target::Object {
                object: caster_creature,
            },
        ]);
        let err = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert_eq!(
            state.counter_kind_count(caster_creature, CounterKind::Charge).unwrap(),
            1
        );
    }

    #[test]
    fn permanent_counter_kinds_minus_loyalty_defense_lore_oil_proliferate() {
        let (catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        for kind in [
            CounterKind::MinusOneMinusOne,
            CounterKind::Loyalty,
            CounterKind::Defense,
            CounterKind::Lore,
            CounterKind::Oil,
        ] {
            place_counter(&mut state, &catalog, caster_creature, kind, 1);
        }

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![Target::Object {
            object: caster_creature,
        }]);
        let progress = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        for kind in [
            CounterKind::MinusOneMinusOne,
            CounterKind::Loyalty,
            CounterKind::Defense,
            CounterKind::Lore,
            CounterKind::Oil,
        ] {
            assert_eq!(state.counter_kind_count(caster_creature, kind).unwrap(), 2);
        }
    }

    #[test]
    fn player_experience_rad_and_ticket_counters_proliferate() {
        let (catalog, mut state, entry, _caster_creature, _opp_creature) = setup();
        state
            .add_player_counters(CASTER, &PlayerCounterName::experience(), 1)
            .unwrap();
        state
            .add_player_counters(OPPONENT, &PlayerCounterName::rad(), 2)
            .unwrap();
        state
            .add_player_counters(OPPONENT, &PlayerCounterName::ticket(), 3)
            .unwrap();

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let selection = selection_for(vec![
            Target::Player { seat: CASTER },
            Target::Player { seat: OPPONENT },
        ]);
        let progress = choice
            .resolve(&mut state, &catalog, &entry, &selection, CASTER)
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.player_experience(CASTER).unwrap(), 2);
        assert_eq!(state.player_rad(OPPONENT).unwrap(), 3);
        assert_eq!(state.player_tickets(OPPONENT).unwrap(), 4);
        assert_eq!(state.player_experience(OPPONENT).unwrap(), 0);
        assert_eq!(state.player_rad(CASTER).unwrap(), 0);
        assert_eq!(state.player_tickets(CASTER).unwrap(), 0);
    }

    #[test]
    fn phased_out_permanent_excluded_and_save_reopen_round_trips() {
        let (catalog, mut state, entry, caster_creature, opp_creature) = setup();
        place_counter(&mut state, &catalog, caster_creature, CounterKind::PlusOnePlusOne, 1);
        place_counter(&mut state, &catalog, opp_creature, CounterKind::Oil, 1);
        state.object_mut(opp_creature).unwrap().phased_out = true;

        let choice = ProliferateChoice::prepare(&state, &entry).unwrap().unwrap();
        let encoded = serde_json::to_string(&choice).unwrap();
        let reopened: ProliferateChoice = serde_json::from_str(&encoded).unwrap();
        assert_eq!(reopened, choice);

        let slot = reopened.slot(&state, &entry).unwrap();
        assert_eq!(slot.min, 0);
        assert_eq!(slot.max, 1);
        assert_eq!(
            slot.options,
            vec![ChoiceValue::Target {
                target: Target::Object {
                    object: caster_creature,
                },
            }]
        );
        let progress = reopened
            .resolve(
                &mut state,
                &catalog,
                &entry,
                &Selection { choices: vec![] },
                CASTER,
            )
            .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
    }

    #[test]
    fn unsupported_counter_kind_fails_closed_in_prepare() {
        let (_catalog, mut state, entry, caster_creature, _opp_creature) = setup();
        state
            .object_mut(caster_creature)
            .unwrap()
            .counters
            .insert("unsupported_custom".into(), 1);

        let err = ProliferateChoice::prepare(&state, &entry).unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidState);
    }
}
