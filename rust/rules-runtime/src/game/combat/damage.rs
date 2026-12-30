use super::{CombatError, SlotInputs, declaration_slot_id, invalid_selection, invalid_state};
use crate::game::artifacts::{Catalog, Keyword};
use crate::game::events::{self, DamageProposal, DamageSource, DamageTarget, EventId, EventKind};
use crate::game::layers::{CharacteristicRead, EffectiveCreature, current_characteristics, effective_creature};
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageAssignment {
    pub source: ObjectRef,
    pub target: DamageTarget,
    pub amount: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageAssignmentOption {
    pub source: ObjectRef,
    pub amount: u32,
    pub targets: Vec<DamageTarget>,
    pub suggested: Vec<DamageAssignment>,
    spill_target: Option<DamageTarget>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
enum DamageStep {
    FirstStrike,
    Ordinary,
    OrdinaryAfterFirstStrike,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DamageStepState {
    step: DamageStep,
    actors: Vec<SeatId>,
    cursor: usize,
    assignments: Vec<DamageAssignment>,
    finished: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    receipt: Option<EventId>,
}

pub(super) fn has_unfinished_assignments(state: &State) -> bool {
    state
        .combat
        .damage
        .as_ref()
        .is_some_and(|step| !step.finished)
}

fn current_combatants(
    catalog: &Catalog,
    state: &State,
) -> Result<BTreeMap<ObjectRef, EffectiveCreature>, CombatError> {
    let live: BTreeSet<SeatId> = state.live_seats().collect();
    let attacking_player = state.combat.attacking_player;
    let mut creatures = BTreeMap::new();
    let participants = state
        .combat
        .attacks()
        .filter(|attack| attack.permanent.is_some() || live.contains(&attack.defender))
        .filter_map(|attack| attacking_player.map(|actor| (attack.attacker, actor)))
        .chain(
            state
                .combat
                .blocks
                .iter()
                .map(|block| (block.assignment.blocker, block.controller)),
        );
    for (object, controller) in participants {
        if !live.contains(&controller)
            || !state
                .object(object)
                .is_ok_and(|card| card.controller == controller)
        {
            continue;
        }
        if let Some(creature) = effective_creature(state, catalog, object)? {
            creatures.insert(object, creature);
        }
    }
    Ok(creatures)
}

fn has_first_strike(creature: &EffectiveCreature) -> bool {
    creature.has_keyword(Keyword::FirstStrike) || creature.has_keyword(Keyword::DoubleStrike)
}

pub fn begin_damage_step(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("combat.damage_step");
    let creatures = current_combatants(catalog, state)?;
    let step = match &state.combat.damage {
        None if creatures.values().any(has_first_strike) => {
            state.combat.ordinary_second_damage = creatures
                .iter()
                .filter(|(_, creature)| !has_first_strike(creature))
                .map(|(object, _)| *object)
                .collect();
            DamageStep::FirstStrike
        }
        None => DamageStep::Ordinary,
        Some(previous) if previous.finished && previous.step == DamageStep::FirstStrike => {
            DamageStep::OrdinaryAfterFirstStrike
        }
        Some(_) => {
            return Err(invalid_state(
                "The next combat damage step is not available",
            ));
        }
    };
    let mut actors = Vec::new();
    for seat in crate::game::scheduler::apnap_order(state) {
        if !build_options(catalog, state, &creatures, seat, step)?.is_empty() {
            actors.push(seat);
        }
    }
    state.combat.damage = Some(DamageStepState {
        step,
        actors,
        cursor: 0,
        assignments: Vec::new(),
        finished: false,
        receipt: None,
    });
    Ok(())
}

pub fn has_second_damage_step(state: &State) -> bool {
    state
        .combat
        .damage
        .as_ref()
        .is_some_and(|step| step.finished && step.step == DamageStep::FirstStrike)
}

/// Project the active damage step's ordinal and first-strike status.
pub fn public_damage_step(state: &State) -> (u8, bool) {
    if crate::game::scheduler::turn(state).step != crate::game::scheduler::Step::CombatDamage {
        return (0, false);
    }
    match state.combat.damage.as_ref().map(|damage| damage.step) {
        Some(DamageStep::FirstStrike) => (1, true),
        Some(DamageStep::Ordinary) => (1, false),
        Some(DamageStep::OrdinaryAfterFirstStrike) => (2, false),
        None => (0, false),
    }
}

/// Current damage state from its original combat epoch and the one assignment
/// store. The first/ordinary occurrence can change without renumbering combat.
pub struct DamageStageFacts<'a> {
    pub sequence: Option<EventId>,
    pub index: u8,
    pub first_strike: bool,
    pub finished: bool,
    pub receipt: Option<EventId>,
    pub assignments: &'a [DamageAssignment],
    pub ordinary_second_damage: &'a BTreeSet<ObjectRef>,
}

pub fn damage_stage_facts(state: &State) -> Option<DamageStageFacts<'_>> {
    let combat = &state.combat;
    let current = combat.damage.as_ref()?;
    let (index, first_strike) = match current.step {
        DamageStep::FirstStrike => (1, true),
        DamageStep::Ordinary => (1, false),
        DamageStep::OrdinaryAfterFirstStrike => (2, false),
    };
    let sequence = combat.beginning.or_else(|| {
        // A verified old native combat has no separate save field for the
        // epoch. Its actual beginning-step event is already authoritative.
        events::journal(state)
            .iter()
            .rev()
            .find(|event| {
                matches!(
                    event.kind,
                    EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
                        active, step: crate::game::scheduler::Step::BeginningCombat,
                    }) if Some(active) == combat.attacking_player
                )
            })
            .map(|event| event.id)
    });
    Some(DamageStageFacts {
        sequence,
        index,
        first_strike,
        finished: current.finished,
        receipt: current.receipt,
        assignments: &current.assignments,
        ordinary_second_damage: &combat.ordinary_second_damage,
    })
}

pub fn in_first_strike_step(state: &State) -> bool {
    public_damage_step(state).1
}

pub fn damage_actors(state: &State) -> &[SeatId] {
    state
        .combat
        .damage
        .as_ref()
        .map_or(&[], |damage| damage.actors.as_slice())
}

pub fn pending_damage_actor(state: &State) -> Option<SeatId> {
    state
        .combat
        .damage
        .as_ref()
        .filter(|step| !step.finished)
        .and_then(|step| step.actors.get(step.cursor).copied())
}

pub fn damage_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<DamageAssignmentOption>, CombatError> {
    let Some(step) = state
        .combat
        .damage
        .as_ref()
        .filter(|_| pending_damage_actor(state) == Some(actor))
    else {
        return Err(invalid_state(
            "Combat damage assignment is not open for this actor",
        ));
    };
    let creatures = current_combatants(catalog, state)?;
    let mut options = build_options(catalog, state, &creatures, actor, step.step)?;
    for option in &mut options {
        if let Some(primary) = option.targets.first() {
            // Assigning all damage to one blocker is a legal default even with trample.
            option.suggested.push(DamageAssignment {
                source: option.source,
                target: *primary,
                amount: option.amount,
            });
        }
    }
    Ok(options)
}

fn build_options(
    catalog: &Catalog,
    state: &State,
    creatures: &BTreeMap<ObjectRef, EffectiveCreature>,
    actor: SeatId,
    step: DamageStep,
) -> Result<Vec<DamageAssignmentOption>, CombatError> {
    let Some(active) = state.combat.attacking_player else {
        return Ok(Vec::new());
    };
    let mut targets_by_source = BTreeMap::<ObjectRef, (Vec<DamageTarget>, Option<DamageTarget>)>::new();
    let mut blocked_by = BTreeMap::<ObjectRef, Vec<ObjectRef>>::new();
    let mut blocking = BTreeMap::<ObjectRef, Vec<ObjectRef>>::new();
    for edge in state.combat.effective_blocks() {
        if creatures.contains_key(&edge.attacker) && creatures.contains_key(&edge.blocker) {
            blocked_by.entry(edge.attacker).or_default().push(edge.blocker);
            blocking.entry(edge.blocker).or_default().push(edge.attacker);
        }
    }

    let mut bands = BTreeMap::new();
    if !state.rules_profile().is_established() && !blocked_by.is_empty() {
        let read = CharacteristicRead::new(state, catalog);
        for &object in creatures.keys() {
            if let Some(facts) = read.current(object)? {
                bands.insert(object, super::declarations::current_band_facts(&facts));
            }
        }
    }
    for attack in &state.combat.attacks {
        let super::AttackAssignment { attacker, defender, .. } = attack.assignment;
        let Some(creature) = creatures.get(&attacker) else { continue; };
        let blockers = blocked_by.get(&attacker).map_or(&[][..], Vec::as_slice);
        let chooser = super::declaration_rules::bands::damage_assignment_actor(
            active, defender, blockers.iter().copied(), &bands,
        );
        if chooser != actor {
            continue;
        }
        let mut targets: Vec<_> = blockers.iter().copied().map(DamageTarget::Object).collect();
        let spill_target = if !attack.was_blocked || creature.has_keyword(Keyword::Trample) {
            super::attack_recipient(state, attacker).map(super::AttackRecipient::damage_target)
                .filter(|target| !targets.contains(target))
        } else {
            None
        };
        targets.extend(spill_target);
        targets_by_source.insert(attacker, (targets, spill_target));
    }
    for (blocker, attackers) in blocking {
        let controller = state.object(blocker)?.controller;
        let chooser = super::declaration_rules::bands::damage_assignment_actor(
            controller, active, attackers.iter().copied(), &bands,
        );
        if chooser == actor {
            targets_by_source.insert(blocker, (attackers.into_iter().map(DamageTarget::Object).collect(), None));
        }
    }

    let mut options = Vec::new();
    let suppressed = super::damage_suppression_this_turn(state);
    for (source, (targets, spill_target)) in targets_by_source {
        if suppressed.contains(&source) {
            continue;
        }
        let creature = &creatures[&source];
        let power = creature.power.max(0) as u32;
        let eligible = match step {
            DamageStep::FirstStrike => has_first_strike(creature),
            DamageStep::OrdinaryAfterFirstStrike => {
                state.combat.ordinary_second_damage.contains(&source)
                    || creature.has_keyword(Keyword::DoubleStrike)
            }
            DamageStep::Ordinary => true,
        };
        if eligible && power > 0 && !targets.is_empty() {
            options.push(DamageAssignmentOption {
                source,
                amount: power,
                targets,
                suggested: Vec::new(),
                spill_target,
            });
        }
    }
    Ok(options)
}

pub fn automatic_damage(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Option<Vec<DamageAssignment>>, CombatError> {
    let options = damage_offers(catalog, state, actor)?;
    Ok(options
        .iter()
        .all(|option| option.targets.len() == 1)
        .then(|| {
            options
                .into_iter()
                .flat_map(|option| option.suggested)
                .collect()
        }))
}

fn slot_id(source: ObjectRef, target: DamageTarget) -> String {
    let source = declaration_slot_id(source);
    match target {
        DamageTarget::Player(seat) => format!("{source}:player:{}", seat.0),
        DamageTarget::Object(object) => format!("{source}:object:{}", declaration_slot_id(object)),
    }
}

pub(super) fn choice_slots(options: &[DamageAssignmentOption]) -> Vec<ChoiceSlot> {
    options
        .iter()
        .flat_map(|option| {
            option.targets.iter().map(move |target| ChoiceSlot {
                id: slot_id(option.source, *target),
                min: 0,
                max: 1,
                options: vec![ChoiceValue::NumberRange {
                    minimum: 0,
                    maximum: option.amount,
                    suggested: Some(
                        option
                            .suggested
                            .iter()
                            .find(|row| row.target == *target)
                            .map_or(0, |row| row.amount),
                    ),
                }],
            })
        })
        .collect()
}

pub(super) fn submit(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    mut inputs: SlotInputs<'_>,
) -> Result<(), CombatError> {
    let options = damage_offers(catalog, state, actor)?;
    let mut assignments = Vec::new();
    for option in &options {
        for target in &option.targets {
            let Some(input) = inputs.remove(slot_id(option.source, *target).as_str()) else {
                continue;
            };
            match input {
                [] | [ChoiceValue::Number { value: 0 }] => {}
                [ChoiceValue::Number { value }] => assignments.push(DamageAssignment {
                    source: option.source,
                    target: *target,
                    amount: *value,
                }),
                _ => {
                    return Err(invalid_selection(
                        "Supply one damage amount for each selected target",
                    ));
                }
            }
        }
    }
    if !inputs.is_empty() {
        return Err(invalid_selection("Unknown combat damage assignment slot"));
    }
    commit_assignments(catalog, state, &options, assignments)
}

pub fn assign_damage(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[DamageAssignment],
) -> Result<(), CombatError> {
    let options = damage_offers(catalog, state, actor)?;
    commit_assignments(catalog, state, &options, assignments.to_vec())
}

fn commit_assignments(
    catalog: &Catalog,
    state: &mut State,
    options: &[DamageAssignmentOption],
    mut assignments: Vec<DamageAssignment>,
) -> Result<(), CombatError> {
    let step = state
        .combat
        .damage
        .as_ref()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    validate_assignments(catalog, state, options, &step.assignments, &assignments)?;
    assignments.sort_by_key(|row| (row.source, row.target));
    let step = state
        .combat
        .damage
        .as_mut()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    step.assignments.extend(assignments);
    step.cursor += 1;
    Ok(())
}

fn validate_assignments(
    catalog: &Catalog,
    state: &State,
    options: &[DamageAssignmentOption],
    earlier: &[DamageAssignment],
    assignments: &[DamageAssignment],
) -> Result<(), CombatError> {
    let available: BTreeMap<_, _> = options
        .iter()
        .map(|option| (option.source, option))
        .collect();
    let mut amounts = BTreeMap::<ObjectRef, u64>::new();
    let mut used = BTreeSet::new();
    for row in assignments {
        if row.amount == 0
            || !used.insert((row.source, row.target))
            || !available
                .get(&row.source)
                .is_some_and(|group| group.targets.contains(&row.target))
        {
            return Err(invalid_selection(
                "Invalid combat damage source, target or amount",
            ));
        }
        *amounts.entry(row.source).or_default() += u64::from(row.amount);
    }
    for option in options {
        if amounts.get(&option.source).copied().unwrap_or(0) != u64::from(option.amount) {
            return Err(invalid_selection(
                "A combat source must assign its entire damage amount",
            ));
        }
    }

    for option in options {
        let Some(spill) = option.spill_target else {
            continue;
        };
        if assignments
            .iter()
            .any(|row| row.source == option.source && row.target == spill)
        {
            for &target in &option.targets {
                if let DamageTarget::Object(object) = target
                    && target != spill
                {
                    validate_trample(catalog, state, object, earlier.iter().chain(assignments))?;
                }
            }
        }
    }

    Ok(())
}

pub(super) fn validate_checkpoint(catalog: &Catalog, state: &State) -> Result<(), CombatError> {
    let Some(step) = &state.combat.damage else {
        if !state.combat.ordinary_second_damage.is_empty() {
            return Err(invalid_state("First-strike roster has no damage step"));
        }
        return Ok(());
    };
    let valid_actor_list = step.actors.iter().copied().collect::<BTreeSet<_>>();
    if valid_actor_list.len() != step.actors.len()
        || step.cursor > step.actors.len()
        || (step.finished && step.cursor != step.actors.len())
        || step
            .actors
            .iter()
            .any(|actor| state.player(*actor).is_err())
    {
        return Err(invalid_state("Invalid recorded combat damage cursor"));
    }
    if let Some(id) = step.receipt {
        let stage = damage_stage_facts(state).ok_or_else(|| invalid_state("Damage receipt lacks its checked stage"))?;
        let matched = events::event_at(state, id).is_some_and(|event| matches!(
            &event.kind,
            EventKind::Combat(super::CombatEvent::DamageCommitted { turn, step, first_strike, damage })
                if *turn == state.turn_sequence() && *step == stage.index
                    && *first_strike == stage.first_strike && !damage.is_empty()
                    && damage.iter().all(|member| *member < id)
        ));
        if !step.finished || !matched {
            return Err(invalid_state("Saved damage receipt differs from its checked stage"));
        }
    }
    if step.finished {
        return Ok(());
    }

    let creatures = current_combatants(catalog, state)?;
    let mut inspected = Vec::new();
    let mut actors_seen = 0;
    for actor in crate::game::scheduler::apnap_order(state) {
        let options = build_options(catalog, state, &creatures, actor, step.step)?;
        if options.is_empty() {
            continue;
        }
        if step.actors.get(actors_seen) != Some(&actor) {
            return Err(invalid_state(
                "Restored combat damage actors differ from live APNAP order",
            ));
        }
        if actors_seen < step.cursor {
            let saved = &step.assignments[inspected.len()..];
            let count = saved
                .iter()
                .take_while(|assignment| options.iter().any(|option| option.source == assignment.source))
                .count();
            let announced = &saved[..count];
            if announced
                .windows(2)
                .any(|pair| (pair[0].source, pair[0].target) >= (pair[1].source, pair[1].target))
            {
                return Err(invalid_state(
                    "Unordered restored combat damage assignments",
                ));
            }
            validate_assignments(catalog, state, &options, &inspected, announced)
                .map_err(|error| invalid_state(error.detail))?;
            inspected.extend_from_slice(announced);
        }
        actors_seen += 1;
    }
    if actors_seen != step.actors.len() || inspected.len() != step.assignments.len() {
        return Err(invalid_state(
            "Unaccounted restored combat damage actors or assignments",
        ));
    }
    Ok(())
}

/// Creature lethal threshold before prevention and replacement. Trample
/// combat assignment and a trample-excess effect share this creature term.
pub(super) fn remaining_creature_lethal(toughness: i32, marked: u32, deathtouch: bool) -> u32 {
    let remaining = (toughness.max(0) as u32).saturating_sub(marked);
    if deathtouch {
        remaining.min(1)
    } else {
        remaining
    }
}

fn validate_trample<'a>(
    catalog: &Catalog,
    state: &State,
    target: ObjectRef,
    assignments: impl Iterator<Item = &'a DamageAssignment>,
) -> Result<(), CombatError> {
    let card = state.object(target)?;
    let creature = effective_creature(state, catalog, target)?
        .ok_or_else(|| invalid_state("A combat damage blocker is no longer present"))?;
    let mut assigned = 0_u64;
    let mut deathtouch = false;
    for row in assignments.filter(|row| row.target == DamageTarget::Object(target)) {
        assigned += u64::from(row.amount);
        deathtouch |= effective_creature(state, catalog, row.source)?
            .is_some_and(|source| source.has_keyword(Keyword::Deathtouch));
    }
    if assigned
        < u64::from(remaining_creature_lethal(
            creature.toughness,
            card.marked_damage,
            deathtouch,
        ))
    {
        return Err(invalid_selection(
            "Trample requires lethal damage assigned to every blocker",
        ));
    }
    Ok(())
}

fn fully_assigned(state: &State) -> Result<&DamageStepState, CombatError> {
    state
        .combat
        .damage
        .as_ref()
        .filter(|step| !step.finished && step.cursor == step.actors.len())
        .ok_or_else(|| invalid_state("Combat damage is incomplete or already committed"))
}

pub fn damage_proposals(
    catalog: &Catalog,
    state: &State,
) -> Result<Vec<DamageProposal>, CombatError> {
    let step = fully_assigned(state)?;
    step.assignments
        .iter()
        .map(|row| {
            let card = state.object(row.source)?;
            let facts = current_characteristics(state, catalog, row.source)?
                .filter(|facts| {
                    facts.zone == crate::game::state::Zone::Battlefield && facts.power.is_some()
                })
                .ok_or_else(|| invalid_state("A combat damage source is no longer present"))?;
            Ok(DamageProposal {
                source: DamageSource::from_facts_for_catalog(&facts, card.commander, catalog),
                target: row.target,
                amount: row.amount,
                combat: true,
            })
        })
        .collect()
}

/// Record the positive combat events from the single committed damage transaction.
/// The stored stage describes these atoms even after the turn advances or restores.
pub fn finish_damage_step_with_receipt(
    state: &mut State,
    damage: Vec<EventId>,
) -> Result<Option<EventId>, CombatError> {
    if state.combat.beginning.is_none() || damage.is_empty() {
        finish_damage_step(state)?;
        return Ok(None);
    }
    fully_assigned(state)?;
    if damage.windows(2).any(|pair| pair[0] >= pair[1])
        || damage.iter().any(|id| {
            !matches!(
                events::event_at(state, *id).map(|event| &event.kind),
                Some(EventKind::Damage { combat: true, dealt, .. }) if *dealt > 0
            )
        })
    {
        return Err(invalid_state(
            "Combat damage receipt does not match its actual damage rows",
        ));
    }
    let declaration = super::attack_scope_receipt(state).ok_or_else(|| {
        invalid_state("Positive combat damage needs its exact current combat occurrence")
    })?;
    if damage[0] <= declaration {
        return Err(invalid_state(
            "Combat damage predates its current declaration",
        ));
    }
    let (step, first_strike) = public_damage_step(state);
    if step == 0 {
        return Err(invalid_state(
            "Combat damage receipt needs an active damage step",
        ));
    }
    let event = EventKind::Combat(super::CombatEvent::DamageCommitted {
        turn: state.turn_sequence(),
        step,
        first_strike,
        damage,
    });
    let id = events::emit_caused(state, declaration, event)?;
    finish_damage_step(state)?;
    if !state.rules_profile().is_established() {
        let stage = state.combat.damage.as_mut()
            .ok_or_else(|| invalid_state("Committed combat damage lost its stage"))?;
        stage.receipt = Some(id);
    }
    Ok(Some(id))
}

pub fn finish_damage_step(state: &mut State) -> Result<(), CombatError> {
    fully_assigned(state)?;
    let step = state
        .combat
        .damage
        .as_mut()
        .ok_or_else(|| invalid_state("Missing combat damage step"))?;
    step.finished = true;
    Ok(())
}
