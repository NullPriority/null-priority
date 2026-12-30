use super::declaration_rules::allows_block_assignment;
use super::protection::{ProtectionSource, protected_from};
use super::{
    Attack, AttackAssignment, Block, BlockAssignment, CombatError, CombatEvent, defenders, emit,
    invalid_selection, invalid_state,
};
use crate::game::actions::creature_can_attack_or_use_tap;
use crate::game::artifacts::{AbilityKind, CardType, Catalog, Keyword};
use crate::game::layers::{CharacteristicRead, MatchContext, effective_creature, matches};
use crate::game::state::{ObjectRef, SeatId, State};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AttackOption {
    pub attacker: ObjectRef,
    pub defenders: Vec<SeatId>,
    pub required: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BlockOption {
    pub blocker: ObjectRef,
    pub attackers: Vec<ObjectRef>,
}

pub fn attacker_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<AttackOption>, CombatError> {
    let combat = &state.combat;
    if combat.attacking_player != Some(actor) || combat.attackers_declared {
        return Err(invalid_state(
            "Attacker declaration is not open for this player",
        ));
    }
    let defenders: Vec<SeatId> = state.live_seats().filter(|seat| *seat != actor).collect();
    if !state.live_seats().any(|seat| seat == actor) || defenders.is_empty() {
        return Ok(Vec::new());
    }

    let mut offers = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.tapped)
    {
        let attacker = card.reference();
        let Some(creature) = effective_creature(state, catalog, attacker)? else {
            continue;
        };
        if !creature.has_keyword(Keyword::Defender)
            && creature_can_attack_or_use_tap(state, actor, card, &creature)?
        {
            offers.push(AttackOption {
                attacker,
                defenders: defenders.clone(),
                required: combat.required_attackers.contains(&attacker),
            });
        }
    }
    offers.sort_by_key(|option| option.attacker);
    Ok(offers)
}

pub fn declare_attackers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
) -> Result<(), CombatError> {
    let options = attacker_offers(catalog, state, actor)?;
    commit_attackers(catalog, state, actor, &options, assignments.to_vec())
}

pub(super) fn commit_attackers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[AttackOption],
    mut assignments: Vec<AttackAssignment>,
) -> Result<(), CombatError> {
    let by_attacker: BTreeMap<ObjectRef, &AttackOption> = options
        .iter()
        .map(|option| (option.attacker, option))
        .collect();
    let mut declared = BTreeSet::new();
    let mut to_tap = Vec::new();
    for assignment in &assignments {
        if !declared.insert(assignment.attacker)
            || !by_attacker
                .get(&assignment.attacker)
                .is_some_and(|option| option.defenders.contains(&assignment.defender))
        {
            return Err(invalid_selection(
                "A declared attacker or its defender is illegal",
            ));
        }
        let creature = effective_creature(state, catalog, assignment.attacker)?
            .ok_or_else(|| invalid_state("A declared attacker no longer exists"))?;
        if !creature.has_keyword(Keyword::Vigilance) {
            to_tap.push(assignment.attacker);
        }
    }
    super::attack_obligations::required_attack_is_satisfied(
        options
            .iter()
            .filter(|option| option.required)
            .map(|option| option.attacker),
        &declared,
    )?;
    to_tap.sort_unstable();
    let record_taps = state.combat.beginning.is_some();
    if !record_taps {
        for &attacker in &to_tap {
            state.set_tapped(attacker, true)?;
        }
    }
    assignments.sort_by_key(|assignment| assignment.attacker);
    state.combat.attackers_declared = true;
    state.combat.had_attackers = !assignments.is_empty();
    state.combat.attacks = assignments
        .iter()
        .copied()
        .map(|assignment| Attack {
            assignment,
            was_blocked: false,
        })
        .collect();
    if assignments.is_empty() {
        return Ok(());
    }
    if record_taps {
        crate::game::events::commit_ordinary_taps(
            state,
            catalog,
            &to_tap,
            true,
            crate::game::events::CommittedTapCause::Attack,
        )?;
    }
    super::attack_events::publish(catalog, state, actor, assignments)
}

pub fn blocker_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<BlockOption>, CombatError> {
    if !state.combat.attackers_declared
        || state.combat.blockers_declared.contains(&actor)
        || !defenders(state).contains(&actor)
    {
        return Err(invalid_state(
            "Blocker declaration is not open for this defender",
        ));
    }

    let read = CharacteristicRead::new(state, catalog);
    let mut attacks = Vec::new();
    for attack in state
        .combat
        .attacks()
        .filter(|attack| attack.defender == actor)
    {
        if let Some(creature) = read
            .current(attack.attacker)?
            .filter(|facts| facts.has_type(CardType::Creature))
        {
            let card = state.object(attack.attacker)?;
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("A declared attacker is missing its definition"))?;
            attacks.push((creature, &definition.abilities));
        }
    }

    let mut options = Vec::new();
    let mut possible_blockers = BTreeMap::<ObjectRef, usize>::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.tapped)
    {
        let blocker = card.reference();
        let Some(creature) = read
            .current(blocker)?
            .filter(|facts| facts.has_type(CardType::Creature))
        else {
            continue;
        };
        let reaches_flying =
            creature.has_keyword(Keyword::Flying) || creature.has_keyword(Keyword::Reach);
        let source = ProtectionSource::from_facts(&creature);
        let mut attackers = Vec::new();
        for (attacker, abilities) in &attacks {
            if (attacker.has_keyword(Keyword::Flying) && !reaches_flying)
                || protected_from(&attacker.protection, Some(source))?
                || !allows_block_assignment(attacker, &creature)
                || abilities.iter().any(|ability| match &ability.kind {
                    AbilityKind::BlockerRestriction { restriction } => matches(
                        &creature,
                        &restriction.predicate,
                        MatchContext {
                            controller: attacker.controller,
                            source: Some(attacker.reference),
                        },
                    ),
                    _ => false,
                })
            {
                continue;
            }
            *possible_blockers.entry(attacker.reference).or_default() += 1;
            attackers.push(attacker.reference);
        }
        options.push(BlockOption { blocker, attackers });
    }
    let impossible_menace: BTreeSet<ObjectRef> = attacks
        .iter()
        .filter(|(attacker, _)| {
            attacker.has_keyword(Keyword::Menace)
                && possible_blockers
                    .get(&attacker.reference)
                    .copied()
                    .unwrap_or_default()
                    < 2
        })
        .map(|(attacker, _)| attacker.reference)
        .collect();
    for option in &mut options {
        option
            .attackers
            .retain(|attacker| !impossible_menace.contains(attacker));
    }
    options.retain(|option| !option.attackers.is_empty());
    options.sort_by_key(|option| option.blocker);
    Ok(options)
}

pub fn declare_blockers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[BlockAssignment],
) -> Result<(), CombatError> {
    let options = blocker_offers(catalog, state, actor)?;
    commit_blockers(catalog, state, actor, &options, assignments.to_vec())
}

pub(super) fn commit_blockers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[BlockOption],
    mut assignments: Vec<BlockAssignment>,
) -> Result<(), CombatError> {
    let by_blocker: BTreeMap<ObjectRef, &BlockOption> = options
        .iter()
        .map(|option| (option.blocker, option))
        .collect();
    let mut declared = BTreeSet::new();
    let mut block_counts = BTreeMap::<ObjectRef, usize>::new();
    for assignment in &assignments {
        if !declared.insert(assignment.blocker)
            || !by_blocker
                .get(&assignment.blocker)
                .is_some_and(|option| option.attackers.contains(&assignment.attacker))
        {
            return Err(invalid_selection(
                "A declared blocker or its attacker is illegal",
            ));
        }
        *block_counts.entry(assignment.attacker).or_default() += 1;
    }
    for (&attacker, &count) in &block_counts {
        if count == 1
            && effective_creature(state, catalog, attacker)?
                .is_some_and(|creature| creature.has_keyword(Keyword::Menace))
        {
            return Err(invalid_selection(
                "A creature with menace requires at least two blockers",
            ));
        }
    }

    assignments.sort_by_key(|assignment| assignment.blocker);
    state.combat.blockers_declared.insert(actor);
    for attack in &mut state.combat.attacks {
        attack.was_blocked |= block_counts.contains_key(&attack.assignment.attacker);
    }
    state
        .combat
        .blocks
        .extend(assignments.iter().copied().map(|assignment| Block {
            assignment,
            controller: actor,
        }));
    emit(
        state,
        CombatEvent::BlockersDeclared {
            player: actor,
            blockers: assignments,
            automatic: options.is_empty(),
        },
    )
}
