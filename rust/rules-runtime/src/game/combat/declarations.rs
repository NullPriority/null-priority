use super::attack_obligations::{AttackDuty, attack_objective};
use super::constraints::{DeclarationProblem, Edge, Restriction};
use super::declaration_rules::{
    allows_block_assignment, allows_own_declaration,
    bands::{BandingFacts, validate_bands},
};
use super::protection::{ProtectionSource, protected_from};
use super::{
    Attack, AttackAssignment, AttackBand, AttackRecipient, Block, BlockAssignment, CombatError, CombatEvent,
    defenders, emit, invalid_selection, invalid_state,
};
use crate::game::actions::creature_can_attack_or_use_tap;
use crate::game::artifacts::{AbilityKind, CardType, Catalog, Keyword};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext, effective_creature, matches};
use crate::game::wire::{ChoiceSlot, ChoiceValue};
use crate::game::state::{ObjectRef, SeatId, State};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AttackOption {
    pub attacker: ObjectRef,
    pub aims: Vec<AttackRecipient>,
    pub required: bool,
    band_leader: bool,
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
    if !state.live_seats().any(|seat| seat == actor) {
        return Ok(Vec::new());
    }
    let read = CharacteristicRead::new(state, catalog);
    let aims = super::aims::candidates(&read, actor)?;
    if aims.is_empty() {
        return Ok(Vec::new());
    }
    let mut offers = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.tapped && !combat.is_attacking(card.reference()))
    {
        let attacker = card.reference();
        let Some(creature) = read
            .current(attacker)?
            .filter(|facts| facts.has_type(CardType::Creature))
        else {
            continue;
        };
        if creature.power.is_none() || creature.toughness.is_none() {
            return Err(invalid_state(
                "A current creature lacks combat power or toughness",
            ));
        }
        if !creature.has_keyword(Keyword::Defender)
            && creature_can_attack_or_use_tap(
                state,
                actor,
                card,
                creature.has_keyword(Keyword::Haste),
            )?
            && allows_own_declaration(&read, &creature)?
        {
            let duties = attack_duties(card, combat.required_attackers.contains(&attacker));
            let objective = attack_objective(attacker, &aims, duties);
            let (aims, required) = best_independent_attack_options(attacker, &aims, &objective);
            offers.push(AttackOption {
                attacker,
                aims,
                required,
                band_leader: creature.has_keyword(Keyword::Banding) || !creature.band_qualities.is_empty(),
            });
        }
    }
    offers.sort_by_key(|option| option.attacker);
    Ok(offers)
}

fn attack_duties(card: &crate::game::state::Card, granted: bool) -> Vec<AttackDuty> {
    let mut duties = Vec::new();
    if granted {
        duties.push(AttackDuty::AttacksIfAble);
    }
    duties.extend(card.goad_designations().iter().map(|goad| AttackDuty::GoadedBy(goad.goader)));
    duties
}

fn best_independent_attack_options(
    attacker: ObjectRef,
    aims: &[AttackRecipient],
    objective: &[super::constraints::Requirement<AttackRecipient>],
) -> (Vec<AttackRecipient>, bool) {
    let score = |opponent| {
        objective.iter().filter(|row| row.acceptable.contains(&Edge { source: attacker, opponent })).count()
    };
    let best = aims.iter().copied().map(score).max().unwrap_or(0);
    (aims.iter().copied().filter(|aim| score(*aim) == best).collect(), best > 0)
}

/// Enlist uses the control-duration and untapped-creature conditions, not
/// general attack legality. An eligible creature with defender can enlist.
pub fn enlist_candidates(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    chosen_attackers: &BTreeSet<ObjectRef>,
) -> Result<Vec<ObjectRef>, CombatError> {
    if state.combat.attacking_player != Some(actor) || state.combat.attackers_declared
        || crate::game::scheduler::turn(state).step != crate::game::scheduler::Step::DeclareAttackers
    {
        return Ok(Vec::new());
    }
    let read = CharacteristicRead::new(state, catalog);
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| card.controller == actor && !card.tapped) {
        let source = card.reference();
        if chosen_attackers.contains(&source) {
            continue;
        }
        let Some(facts) = read.current(source)?.filter(|facts| facts.has_type(CardType::Creature)) else {
            continue;
        };
        if creature_can_attack_or_use_tap(state, actor, card, facts.has_keyword(Keyword::Haste))? {
            result.push(source);
        }
    }
    result.sort_unstable();
    Ok(result)
}

fn band_slot_id(source: ObjectRef) -> String {
    format!("band:{}", super::declaration_slot_id(source))
}

pub(super) fn attack_band_slots(options: &[AttackOption]) -> Vec<ChoiceSlot> {
    if !options.iter().any(|option| option.band_leader) {
        return Vec::new();
    }
    options.iter().map(|option| ChoiceSlot {
        id: band_slot_id(option.attacker),
        min: 0,
        max: 1,
        options: vec![ChoiceValue::NumberRange {
            minimum: 1,
            maximum: options.len() as u32,
            suggested: None,
        }],
    }).collect()
}

pub(super) fn take_attack_band_choices(
    options: &[AttackOption],
    selection: &mut super::SlotInputs<'_>,
) -> Result<Vec<AttackBand>, CombatError> {
    let mut bands = BTreeMap::<u32, Vec<ObjectRef>>::new();
    if options.iter().any(|option| option.band_leader) {
        for option in options {
            let Some(values) = selection.remove(band_slot_id(option.attacker).as_str()) else {
                continue;
            };
            match values {
                [] => {}
                [ChoiceValue::Number { value }] if *value > 0 && *value as usize <= options.len() =>
                    bands.entry(*value).or_default().push(option.attacker),
                _ => return Err(invalid_selection("An attacker can select at most one issued band")),
            }
        }
    }
    Ok(bands.into_values().map(|members| AttackBand { members }).collect())
}

pub(super) fn current_band_facts(facts: &CharacteristicFacts) -> BandingFacts {
    BandingFacts {
        ordinary: facts.has_keyword(Keyword::Banding),
        legendary: facts.legendary,
        colors: facts.colors.clone(),
        creature_subtypes: facts.subtypes.clone(),
        keywords: facts.keywords.clone(),
        bands_with: facts.band_qualities.clone(),
    }
}

pub(super) fn validate_saved_bands(state: &State) -> Result<(), CombatError> {
    let Some(beginning) = super::beginning_combat_receipt(state) else {
        return if state.combat.attack_bands.is_empty() { Ok(()) } else {
            Err(invalid_state("Saved attack bands have no combat occurrence"))
        };
    };
    let last = crate::game::events::events_after(state, beginning).iter().rev().find(|event| matches!(
        event.kind, crate::game::events::EventKind::Combat(CombatEvent::AttackBandsDeclared{..}|CombatEvent::AttackBandsCleared{..})
    ));
    let expected = match last.map(|event| &event.kind) {
        Some(crate::game::events::EventKind::Combat(CombatEvent::AttackBandsDeclared { bands, .. })) => bands.as_slice(),
        _ => &[],
    };
    if expected != state.combat.attack_bands.as_slice() {
        return Err(invalid_state("Saved attack bands differ from their committed declaration"));
    }
    Ok(())
}

pub fn declare_attackers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
) -> Result<(), CombatError> {
    let options = attacker_offers(catalog, state, actor)?;
    commit_attackers(catalog, state, actor, &options, assignments.to_vec(), Vec::new())
}

pub(super) fn commit_attackers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[AttackOption],
    mut assignments: Vec<AttackAssignment>,
    bands: Vec<AttackBand>,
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
                .is_some_and(|option| option.aims.contains(&assignment.recipient()))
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
    let read = CharacteristicRead::new(state, catalog);
    if !bands.is_empty() {
        let selected: BTreeMap<_, _> = assignments.iter().map(|row| (row.attacker, row.recipient())).collect();
        let mut facts = BTreeMap::new();
        for &member in selected.keys() {
            let current = read.current(member)?.ok_or_else(|| invalid_state("Band member lacks current facts"))?;
            facts.insert(member, current_band_facts(&current));
        }
        validate_bands(&bands, &selected, &facts)?;
    }
    let declared_required = state.battlefield()
        .filter(|card| card.controller == actor && !card.phased_out)
        .filter(|card| !attack_duties(card, state.combat.required_attackers.contains(&card.reference())).is_empty())
        .map(|card| {
            Ok(read.current(card.reference())?
                .filter(|facts| facts.has_type(CardType::Creature))
                .map(|facts| facts.reference))
        })
        .collect::<Result<Vec<_>, CombatError>>()?
        .into_iter().flatten().collect();
    state.combat.declared_required_attackers = declared_required;
    to_tap.sort_unstable();
    let record_taps = state.combat.beginning.is_some();
    if !record_taps {
        for &attacker in &to_tap {
            state.set_tapped(attacker, true)?;
        }
    }
    assignments.sort_by_key(|assignment| assignment.attacker);
    state.combat.attackers_declared = true;
    state.combat.had_attackers |= !assignments.is_empty();
    state.combat.attacks.extend(assignments.iter().copied().map(|assignment| Attack {
        assignment,
        was_blocked: false,
        recipient_removed: false,
        entry_receipt: None,
    }));
    state.combat.attacks.sort_by_key(|row| row.assignment.attacker);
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
    state.combat.attack_bands = bands;
    super::attack_events::publish(catalog, state, actor, assignments)?;
    if !state.combat.attack_bands.is_empty() {
        let declaration = state.combat.declaration
            .ok_or_else(|| invalid_state("An attack band lacks its exact declaration"))?;
        let bands = state.combat.attack_bands.clone();
        crate::game::events::emit_caused(
            state, declaration,
            crate::game::events::EventKind::Combat(CombatEvent::AttackBandsDeclared { declaration, bands }),
        )?;
    }
    Ok(())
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
        if !allows_own_declaration(&read, &creature)? {
            continue;
        }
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
    if !state.combat.blocking_requirements.is_empty() {
        let possible = blocking_problem(catalog, state, &options)?.optimum(&BTreeSet::new())?.possible_edges;
        for option in &mut options {
            option.attackers.retain(|&opponent| possible.contains(&Edge { source: option.blocker, opponent }));
        }
        options.retain(|option| !option.attackers.is_empty());
    }
    Ok(options)
}

fn blocking_problem(
    catalog: &Catalog,
    state: &State,
    options: &[BlockOption],
) -> Result<DeclarationProblem<ObjectRef>, CombatError> {
    let edges: BTreeSet<_> = options.iter().flat_map(|option| option.attackers.iter().copied().map(|opponent| {
        Edge { source: option.blocker, opponent }
    })).collect();
    let mut restrictions = Vec::new();
    let attackers: BTreeSet<_> = edges.iter().map(|edge| edge.opponent).collect();
    for opponent in attackers {
        if effective_creature(state, catalog, opponent)?.is_some_and(|creature| creature.has_keyword(Keyword::Menace)) {
            restrictions.push(Restriction::MinimumWhenUsed { opponent, minimum: 2 });
        }
    }
    let requirements = state.combat.blocking_requirements.iter().map(|requirement| requirement.objective(edges.iter().copied())).collect();
    Ok(DeclarationProblem {
        edges,
        capacities: BTreeMap::new(),
        costed: BTreeSet::new(),
        restrictions,
        requirements,
    })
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

    if !state.combat.blocking_requirements.is_empty() {
        let chosen = assignments.iter().map(|block| Edge { source: block.blocker, opponent: block.attacker }).collect();
        blocking_problem(catalog, state, options)?.validate_selection(&chosen, &BTreeSet::new())?;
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
    if !state.combat.attack_bands.is_empty() {
        let blocked: BTreeSet<_> = state.combat.effective_blocks().iter().map(|pair| pair.attacker).collect();
        for attack in &mut state.combat.attacks {
            attack.was_blocked |= blocked.contains(&attack.assignment.attacker);
        }
    }
    emit(
        state,
        CombatEvent::BlockersDeclared {
            player: actor,
            blockers: assignments,
            automatic: options.is_empty(),
        },
    )
}
