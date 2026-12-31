use super::attack_obligations::{
    attack_objective, best_independent_attack_aims, declared_required_attackers_snapshot,
    required_attack_duties_with_rules,
};
use super::constraints::{DeclarationProblem, Edge, Requirement, Restriction};
use super::declaration_rules::{
    BlockPairInput, DeclarationRestriction, attacker_allows_own_declaration,
    bands::{band_facts_from_characteristics, is_band_leader, validate_bands},
    blocker_allows_own_declaration, blocker_capacity, blocker_count_cap, blocker_count_satisfied,
    defender_land_subtypes, evaluate_block_pair, flanking_trigger_count,
    forbids_attacking_source_controller, menace_satisfied, minimum_blockers,
    must_be_blocked_by_all, must_be_blocked_by_all_requirements, requires_another_attacker,
};
use super::restrictions::{AttackTaxSource, attack_tax_per_attacker, unrestricted_mana_total};
use super::stabilization::live_battlefield_creature;
use super::{
    Attack, AttackAssignment, AttackBand, AttackRecipient, Block, BlockAssignment, CombatError,
    CombatEvent, defenders, emit, invalid_selection, invalid_state,
};
use crate::game::actions::creature_can_attack_or_use_tap;
use crate::game::artifacts::{Catalog, Keyword};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{Card, ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AttackOption {
    pub attacker: ObjectRef,
    pub aims: Vec<AttackRecipient>,
    pub required: bool,
    pub(super) band_leader: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BlockOption {
    pub blocker: ObjectRef,
    pub attackers: Vec<ObjectRef>,
}

/// Controllers of live attached sources granting `CantAttackSourceController` to `card`.
fn source_controller_attack_bans(
    read: &CharacteristicRead<'_>,
    card: &Card,
    creature: &crate::game::layers::CharacteristicFacts,
) -> Result<Vec<SeatId>, CombatError> {
    if !creature
        .declaration_rules
        .contains(&DeclarationRestriction::CantAttackSourceController)
    {
        return Ok(Vec::new());
    }
    let state = read.state();
    let catalog = read.catalog();
    let attacker = card.reference();
    let mut controllers = Vec::new();
    for &attachment_ref in &card.attachments {
        let Some(link) =
            crate::game::attachments::current_object_attachment(state, attachment_ref)?
        else {
            continue;
        };
        if link.recipient != attacker {
            continue;
        }
        let attachment = state.object(attachment_ref)?;
        let Some(definition) = catalog.card(&attachment.definition) else {
            continue;
        };
        let modifier_grants_ban =
            |modifier: &crate::game::artifacts::continuous::QualifiedContinuousModifier| {
                matches!(
                    modifier.base.recipients,
                    crate::game::artifacts::continuous::RecipientBinding::AttachedObject { .. }
                ) && modifier
                    .declaration_rules
                    .contains(&DeclarationRestriction::CantAttackSourceController)
            };
        let grants_ban = definition.abilities.iter().any(|ability| match &ability.kind {
            crate::game::artifacts::AbilityKind::QualifiedContinuous { modifier } => {
                modifier_grants_ban(modifier)
            }
            crate::game::artifacts::AbilityKind::QualifiedContinuousGroup { modifiers } => {
                modifiers.iter().any(modifier_grants_ban)
            }
            _ => false,
        });
        if grants_ban && !controllers.contains(&attachment.controller) {
            controllers.push(attachment.controller);
        }
    }
    Ok(controllers)
}

/// Shared attacker legality gate for one untapped creature controlled by `actor`.
fn evaluate_attacker_candidate(
    read: &CharacteristicRead<'_>,
    state: &State,
    actor: SeatId,
    card: &Card,
    aims: &[AttackRecipient],
    required_attackers: &BTreeSet<ObjectRef>,
    taxes: &[AttackTaxSource],
    available_mana: u32,
) -> Result<Option<AttackOption>, CombatError> {
    let attacker = card.reference();
    let Some(creature) = live_battlefield_creature(read, attacker, Some(actor))? else {
        return Ok(None);
    };
    if creature.power.is_none() || creature.toughness.is_none() {
        return Err(invalid_state(
            "A current creature lacks combat power or toughness",
        ));
    }
    if !creature_can_attack_or_use_tap(state, actor, card, creature.has_keyword(Keyword::Haste))?
        || !attacker_allows_own_declaration(read, &creature)?
    {
        return Ok(None);
    }
    let banned_controllers = source_controller_attack_bans(read, card, &creature)?;
    let filtered_aims: Vec<AttackRecipient>;
    let aims: &[AttackRecipient] = if banned_controllers.is_empty() {
        aims
    } else {
        filtered_aims = aims
            .iter()
            .copied()
            .filter(|&aim| {
                !banned_controllers
                    .iter()
                    .any(|&controller| forbids_attacking_source_controller(&creature, controller, aim))
            })
            .collect();
        if filtered_aims.is_empty() {
            return Ok(None);
        }
        &filtered_aims
    };
    let duties = required_attack_duties_with_rules(
        card,
        required_attackers.contains(&attacker),
        &creature.declaration_rules,
    );
    let (aims, required) = if taxes.is_empty() {
        let objective = attack_objective(attacker, aims, duties);
        best_independent_attack_aims(attacker, aims, &objective)
    } else {
        let affordable: Vec<AttackRecipient> = aims
            .iter()
            .copied()
            .filter(|&aim| attack_tax_per_attacker(taxes, aim) <= available_mana)
            .collect();
        if affordable.is_empty() {
            return Ok(None);
        }
        let free: Vec<AttackRecipient> = affordable
            .iter()
            .copied()
            .filter(|&aim| attack_tax_per_attacker(taxes, aim) == 0)
            .collect();
        // CR 508.1d / 508.1h: a player is never forced to pay an attack tax to
        // satisfy an attack requirement, so evaluate mandatory duty optima only
        // on untaxed aims while keeping affordable taxed aims selectable.
        let objective = attack_objective(attacker, &free, duties);
        let (best_free, required) = best_independent_attack_aims(attacker, &free, &objective);
        let best_free_set: BTreeSet<_> = best_free.into_iter().collect();
        let offered: Vec<AttackRecipient> = affordable
            .into_iter()
            .filter(|aim| {
                attack_tax_per_attacker(taxes, *aim) > 0 || best_free_set.contains(aim)
            })
            .collect();
        (offered, required)
    };
    Ok(Some(AttackOption {
        attacker,
        aims,
        required,
        band_leader: is_band_leader(&creature),
    }))
}

fn costed_attack_edges(
    taxes: &[AttackTaxSource],
    options: &[AttackOption],
) -> BTreeSet<Edge<AttackRecipient>> {
    if taxes.is_empty() {
        return BTreeSet::new();
    }
    options
        .iter()
        .flat_map(|option| {
            option.aims.iter().copied().filter_map(move |opponent| {
                (attack_tax_per_attacker(taxes, opponent) > 0).then_some(Edge {
                    source: option.attacker,
                    opponent,
                })
            })
        })
        .collect()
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
    let taxes = combat.attack_taxes();
    let available_mana = if taxes.is_empty() {
        0
    } else {
        unrestricted_mana_total(state, actor)?
    };
    let mut offers = Vec::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor && !card.tapped && !combat.is_attacking(card.reference()))
    {
        if let Some(option) = evaluate_attacker_candidate(
            &read,
            state,
            actor,
            card,
            &aims,
            &combat.required_attackers,
            taxes,
            available_mana,
        )? {
            offers.push(option);
        }
    }
    offers.sort_by_key(|option| option.attacker);
    // Avoid combinatorial search on large boards when no solo attacker is blocked by RequiresAnother.
    if offers.len() == 1
        && read
            .current(offers[0].attacker)?
            .is_some_and(|facts| requires_another_attacker(&facts))
    {
        let costed = costed_attack_edges(taxes, &offers);
        let possible = attack_problem_with_costs(catalog, state, &offers, costed)?
            .optimum(&BTreeSet::new())?
            .possible_edges;
        for option in &mut offers {
            option.aims.retain(|&opponent| {
                possible.contains(&Edge {
                    source: option.attacker,
                    opponent,
                })
            });
        }
        offers.retain(|option| !option.aims.is_empty());
    }
    Ok(offers)
}

fn build_edges<A: Copy + Ord>(
    groups: impl IntoIterator<Item = (ObjectRef, impl IntoIterator<Item = A>)>,
) -> BTreeSet<Edge<A>> {
    groups
        .into_iter()
        .flat_map(|(source, opponents)| {
            opponents
                .into_iter()
                .map(move |opponent| Edge { source, opponent })
        })
        .collect()
}

/// Unified attack declaration constraint problem with optional tax/payment hook edges.
pub(super) fn attack_problem_with_costs(
    catalog: &Catalog,
    state: &State,
    options: &[AttackOption],
    costed: BTreeSet<Edge<AttackRecipient>>,
) -> Result<DeclarationProblem<AttackRecipient>, CombatError> {
    let read = CharacteristicRead::new(state, catalog);
    let edges = build_edges(
        options
            .iter()
            .map(|option| (option.attacker, option.aims.iter().copied())),
    );
    let mut restrictions = Vec::new();
    for option in options {
        if let Some(facts) = read.current(option.attacker)?
            && requires_another_attacker(&facts)
        {
            restrictions.push(Restriction::RequiresAnother {
                source: option.attacker,
            });
        }
    }
    let mut requirements = Vec::new();
    for option in options {
        if !costed.is_empty() {
            let card = state.object(option.attacker)?;
            let rules = read.current(option.attacker)?;
            let duties = required_attack_duties_with_rules(
                card,
                state.combat.required_attackers.contains(&option.attacker),
                rules
                    .as_ref()
                    .map_or(&[], |facts| facts.declaration_rules.as_slice()),
            );
            if !duties.is_empty() {
                requirements.extend(attack_objective(option.attacker, &option.aims, duties));
            }
        } else if option.required {
            let acceptable: BTreeSet<_> = option
                .aims
                .iter()
                .copied()
                .map(|opponent| Edge {
                    source: option.attacker,
                    opponent,
                })
                .collect();
            requirements.push(Requirement { acceptable });
        }
    }
    Ok(DeclarationProblem {
        edges,
        capacities: BTreeMap::new(),
        costed,
        restrictions,
        requirements,
    })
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
        let Some(facts) = live_battlefield_creature(&read, source, Some(actor))? else {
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

fn validate_declared_bands(
    read: &CharacteristicRead<'_>,
    assignments: &[AttackAssignment],
    bands: &[AttackBand],
) -> Result<(), CombatError> {
    if bands.is_empty() {
        return Ok(());
    }
    let selected: BTreeMap<_, _> = assignments
        .iter()
        .map(|row| (row.attacker, row.recipient()))
        .collect();
    let mut facts = BTreeMap::new();
    for &member in selected.keys() {
        let current = read
            .current(member)?
            .ok_or_else(|| invalid_state("Band member lacks current facts"))?;
        facts.insert(member, band_facts_from_characteristics(&current));
    }
    validate_bands(bands, &selected, &facts)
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
    let read = CharacteristicRead::new(state, catalog);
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
        let creature = live_battlefield_creature(&read, assignment.attacker, None)?
            .ok_or_else(|| invalid_state("A declared attacker no longer exists"))?;
        if !creature.has_keyword(Keyword::Vigilance) {
            to_tap.push(assignment.attacker);
        }
    }
    let taxes = state.combat.attack_taxes().to_vec();
    let costed = costed_attack_edges(&taxes, options);
    let mut has_requires_another = false;
    for option in options {
        if read
            .current(option.attacker)?
            .is_some_and(|facts| requires_another_attacker(&facts))
        {
            has_requires_another = true;
            break;
        }
    }
    if has_requires_another || !costed.is_empty() {
        let chosen: BTreeSet<_> = assignments
            .iter()
            .map(|row| Edge {
                source: row.attacker,
                opponent: row.recipient(),
            })
            .collect();
        let authorized_paid: BTreeSet<_> = chosen.intersection(&costed).copied().collect();
        attack_problem_with_costs(catalog, state, options, costed)?
            .validate_selection(&chosen, &authorized_paid)?;
    } else {
        super::attack_obligations::required_attack_is_satisfied(
            options
                .iter()
                .filter(|option| option.required)
                .map(|option| option.attacker),
            &declared,
        )?;
    }
    validate_declared_bands(&read, &assignments, &bands)?;
    let declared_required =
        declared_required_attackers_snapshot(&read, actor, &state.combat.required_attackers)?;
    drop(read);
    if !taxes.is_empty() {
        super::restrictions::validate_and_pay_attack_tax(state, actor, &taxes, &assignments)?;
    }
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
    let land_subtypes = defender_land_subtypes(&read, actor)?;
    let mut attacks = Vec::new();
    for attack in state
        .combat
        .attacks()
        .filter(|attack| attack.defender == actor)
    {
        if let Some(creature) = live_battlefield_creature(&read, attack.attacker, None)? {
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
        let Some(creature) = live_battlefield_creature(&read, blocker, Some(actor))? else {
            continue;
        };
        if !blocker_allows_own_declaration(&read, &creature)? {
            continue;
        }
        let mut attackers = Vec::new();
        for (attacker, abilities) in &attacks {
            let input = BlockPairInput {
                attacker,
                blocker: &creature,
                attacker_abilities: abilities.as_slice(),
                defender_land_subtypes: &land_subtypes,
            };
            if evaluate_block_pair(&input)?.is_some() {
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
            let count = possible_blockers
                .get(&attacker.reference)
                .copied()
                .unwrap_or_default();
            minimum_blockers(attacker).is_some_and(|min| {
                let min = usize::from(min);
                (count > 0 && count < min)
                    || blocker_count_cap(attacker).is_some_and(|max| usize::from(max) < min)
            })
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
    let has_static_block_req = if state.combat.blocking_requirements.is_empty() {
        has_static_blocking_requirement(&read, &options)?
    } else {
        false
    };
    if !state.combat.blocking_requirements.is_empty() || has_static_block_req {
        let possible = blocking_problem_with_costs(catalog, state, &options, BTreeSet::new())?
            .optimum(&BTreeSet::new())?
            .possible_edges;
        for option in &mut options {
            option.attackers.retain(|&opponent| possible.contains(&Edge { source: option.blocker, opponent }));
        }
        options.retain(|option| !option.attackers.is_empty());
    }
    Ok(options)
}

fn has_static_blocking_requirement(
    read: &CharacteristicRead<'_>,
    options: &[BlockOption],
) -> Result<bool, CombatError> {
    let mut seen_attackers = BTreeSet::new();
    for option in options {
        if live_battlefield_creature(read, option.blocker, None)?.is_some_and(|creature| {
            creature
                .declaration_rules
                .contains(&DeclarationRestriction::BlockEachCombatIfAble)
        }) {
            return Ok(true);
        }
        for &attacker in &option.attackers {
            if seen_attackers.insert(attacker)
                && live_battlefield_creature(read, attacker, None)?.is_some_and(|creature| {
                    creature
                        .declaration_rules
                        .contains(&DeclarationRestriction::MustBeBlockedIfAble)
                        || must_be_blocked_by_all(&creature)
                })
            {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

/// Unified blocking declaration constraint problem with optional tax/payment hook edges.
pub(super) fn blocking_problem_with_costs(
    catalog: &Catalog,
    state: &State,
    options: &[BlockOption],
    costed: BTreeSet<Edge<ObjectRef>>,
) -> Result<DeclarationProblem<ObjectRef>, CombatError> {
    let read = CharacteristicRead::new(state, catalog);
    let edges = build_edges(
        options
            .iter()
            .map(|option| (option.blocker, option.attackers.iter().copied())),
    );
    let mut requirements: Vec<Requirement<ObjectRef>> = state
        .combat
        .blocking_requirements
        .iter()
        .map(|requirement| requirement.objective(edges.iter().copied()))
        .collect();
    let mut restrictions = Vec::new();
    let attackers: BTreeSet<_> = edges.iter().map(|edge| edge.opponent).collect();
    for opponent in attackers {
        if let Some(creature) = live_battlefield_creature(&read, opponent, None)? {
            if let Some(minimum) = minimum_blockers(&creature) {
                restrictions.push(Restriction::MinimumWhenUsed { opponent, minimum });
            }
            if let Some(maximum) = blocker_count_cap(&creature) {
                restrictions.push(Restriction::Maximum { opponent, maximum });
            }
            if creature
                .declaration_rules
                .contains(&DeclarationRestriction::MustBeBlockedIfAble)
            {
                let acceptable: BTreeSet<_> = edges
                    .iter()
                    .copied()
                    .filter(|edge| edge.opponent == opponent)
                    .collect();
                if !acceptable.is_empty() {
                    requirements.push(Requirement { acceptable });
                }
            }
            if must_be_blocked_by_all(&creature) {
                requirements.extend(must_be_blocked_by_all_requirements(
                    opponent,
                    edges.iter().copied(),
                ));
            }
        }
    }
    let mut capacities = BTreeMap::new();
    for option in options {
        if let Some(creature) = live_battlefield_creature(&read, option.blocker, None)? {
            let cap = blocker_capacity(&creature).unwrap_or(u16::MAX);
            if cap != 1 {
                capacities.insert(option.blocker, cap);
            }
            if creature
                .declaration_rules
                .contains(&DeclarationRestriction::BlockEachCombatIfAble)
            {
                let acceptable: BTreeSet<_> = edges
                    .iter()
                    .copied()
                    .filter(|edge| edge.source == option.blocker)
                    .collect();
                if !acceptable.is_empty() {
                    requirements.push(Requirement { acceptable });
                }
            }
        }
    }
    Ok(DeclarationProblem {
        edges,
        capacities,
        costed,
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
    let mut declared_pairs = BTreeSet::new();
    let mut assigned_by_blocker = BTreeMap::<ObjectRef, usize>::new();
    let mut block_counts = BTreeMap::<ObjectRef, usize>::new();
    for assignment in &assignments {
        if !declared_pairs.insert((assignment.blocker, assignment.attacker))
            || !by_blocker
                .get(&assignment.blocker)
                .is_some_and(|option| option.attackers.contains(&assignment.attacker))
        {
            return Err(invalid_selection(
                "A declared blocker or its attacker is illegal",
            ));
        }
        *assigned_by_blocker.entry(assignment.blocker).or_default() += 1;
        *block_counts.entry(assignment.attacker).or_default() += 1;
    }
    let has_static_block_req = {
        let read = CharacteristicRead::new(state, catalog);
        for (&blocker, &count) in &assigned_by_blocker {
            if let Some(creature) = live_battlefield_creature(&read, blocker, None)?
                && let Some(max) = blocker_capacity(&creature)
                && count > usize::from(max)
            {
                return Err(invalid_selection(
                    "A creature cannot block more attackers than its block capacity",
                ));
            }
        }
        for (&attacker, &count) in &block_counts {
            if let Some(creature) = live_battlefield_creature(&read, attacker, None)? {
                if !menace_satisfied(&creature, count) {
                    return Err(invalid_selection(
                        "A creature with menace requires at least two blockers",
                    ));
                }
                if !blocker_count_satisfied(&creature, count) {
                    return Err(invalid_selection(
                        "A creature cannot be blocked by more than its maximum allowed blockers",
                    ));
                }
            }
        }
        if state.combat.blocking_requirements.is_empty() {
            has_static_blocking_requirement(&read, options)?
        } else {
            false
        }
    };

    if !state.combat.blocking_requirements.is_empty() || has_static_block_req {
        let chosen = assignments
            .iter()
            .map(|block| Edge {
                source: block.blocker,
                opponent: block.attacker,
            })
            .collect();
        blocking_problem_with_costs(catalog, state, options, BTreeSet::new())?
            .validate_selection(&chosen, &BTreeSet::new())?;
    }
    let effective_pairs: Vec<BlockAssignment> = if !state.combat.attack_bands.is_empty() {
        let live: BTreeSet<_> = state.combat.attacks().map(|row| row.attacker).collect();
        super::declaration_rules::bands::expand_block_edges(
            &assignments,
            &state.combat.attack_bands,
            &live,
        )
    } else {
        assignments.clone()
    };
    let mut flanking_penalties = BTreeMap::<ObjectRef, u32>::new();
    {
        let read = CharacteristicRead::new(state, catalog);
        for pair in &effective_pairs {
            let Some(attacker) = live_battlefield_creature(&read, pair.attacker, None)? else {
                continue;
            };
            let Some(blocker) = live_battlefield_creature(&read, pair.blocker, None)? else {
                continue;
            };
            let triggers = flanking_trigger_count(&attacker, &blocker);
            if triggers > 0 {
                let entry = flanking_penalties.entry(pair.blocker).or_default();
                *entry = entry.saturating_add(triggers as u32);
            }
        }
    }
    assignments.sort_by_key(|assignment| (assignment.blocker, assignment.attacker));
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
    for (blocker, count) in flanking_penalties {
        let delta = i32::try_from(count)
            .map_err(|_| invalid_state("Flanking trigger count exceeded supported range"))?;
        crate::game::layers::add_until_end_of_turn(
            state,
            catalog,
            blocker,
            crate::game::layers::Modifier {
                power: -delta,
                toughness: -delta,
                keywords: Vec::new(),
            },
        )?;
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6_with_tokens,
    };
    use crate::game::combat::begin_combat;
    use crate::game::layers::add_declaration_restriction_until_end_of_turn;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);

    fn test_uuid(id: &str) -> String {
        let mut hex = String::with_capacity(32);
        for byte in id.bytes().chain(std::iter::repeat(0u8)).take(16) {
            use std::fmt::Write;
            let _ = write!(hex, "{byte:02x}");
        }
        format!(
            "{}-{}-{}-{}-{}",
            &hex[0..8],
            &hex[8..12],
            &hex[12..16],
            &hex[16..20],
            &hex[20..32]
        )
    }

    fn creature_def(id: &str, power: i32, toughness: i32) -> CardDefinition {
        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        CardDefinition {
            id: uuid.clone(),
            name: id.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: Some(power),
            toughness: Some(toughness),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    fn setup_block_step(
        attackers: &[(&str, i32, i32)],
        blockers: &[(&str, i32, i32, bool)],
    ) -> (Catalog, State, Vec<ObjectRef>, Vec<ObjectRef>) {
        let mut defs = Vec::with_capacity(attackers.len() + blockers.len());
        let mut cards = Vec::with_capacity(attackers.len() + blockers.len());
        for &(id, power, toughness) in attackers {
            defs.push(creature_def(id, power, toughness));
            cards.push(FixtureCard {
                definition: test_uuid(id),
                owner: A,
                controller: A,
                zone: Zone::Battlefield,
                tapped: true,
                commander: false,
            });
        }
        for &(id, power, toughness, tapped) in blockers {
            defs.push(creature_def(id, power, toughness));
            cards.push(FixtureCard {
                definition: test_uuid(id),
                owner: B,
                controller: B,
                zone: Zone::Battlefield,
                tapped,
                commander: false,
            });
        }
        let catalog = fixture_catalog_v6_with_tokens(defs, vec![]).unwrap();
        let fixture = Fixture {
            game_id: "combat-declarations-wave7ac".into(),
            seed: 1,
            first_player: A,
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
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let find = |id: &str| {
            let uuid = test_uuid(id);
            state
                .battlefield()
                .find(|card| card.definition == uuid)
                .unwrap()
                .reference()
        };
        let attacker_refs: Vec<ObjectRef> = attackers.iter().map(|&(id, _, _)| find(id)).collect();
        let blocker_refs: Vec<ObjectRef> = blockers.iter().map(|&(id, _, _, _)| find(id)).collect();
        begin_combat(&mut state);
        state.combat.attackers_declared = true;
        state.combat.had_attackers = !attacker_refs.is_empty();
        state.combat.attacks = attacker_refs
            .iter()
            .copied()
            .map(|attacker| Attack {
                assignment: AttackAssignment {
                    attacker,
                    defender: B,
                    permanent: None,
                },
                was_blocked: false,
                recipient_removed: false,
                entry_receipt: None,
            })
            .collect();
        (catalog, state, attacker_refs, blocker_refs)
    }

    #[test]
    fn must_be_blocked_by_all_requires_all_eligible_blockers_and_respects_eligibility() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("lure", 2, 2), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b_tapped", 2, 2, true),
                ("b_cant", 2, 2, false),
            ],
        );
        let (lure, plain) = (attackers[0], attackers[1]);
        let (b1, b2, b_tapped, b_cant) = (blockers[0], blockers[1], blockers[2], blockers[3]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::MustBeBlockedByAllIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            b_cant,
            DeclarationRestriction::CantBlock,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![lure],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![lure],
                },
            ]
        );
        assert!(
            offers
                .iter()
                .all(|opt| opt.blocker != b_tapped && opt.blocker != b_cant)
        );
        let problem = blocking_problem_with_costs(&catalog, &state, &offers, BTreeSet::new())
            .unwrap();
        assert_eq!(problem.requirements.len(), 2);

        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_err());
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: b1,
                    attacker: lure,
                }],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: lure,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: plain,
                    },
                ],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: lure,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: lure,
                    },
                ],
            )
            .is_ok()
        );

        // Evasion: flying lure only requires flyers to block; ground blocker stays free.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("lure", 2, 2), ("plain", 2, 2)],
            &[("b_fly", 2, 2, false), ("b_ground", 2, 2, false)],
        );
        let (lure, plain) = (attackers[0], attackers[1]);
        let (b_fly, b_ground) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::MustBeBlockedByAllIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lure,
            DeclarationRestriction::Flying,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            b_fly,
            DeclarationRestriction::Flying,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b_fly,
                    attackers: vec![lure],
                },
                BlockOption {
                    blocker: b_ground,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: b_fly,
                    attacker: lure,
                }],
            )
            .is_ok()
        );
    }

    #[test]
    fn minimum_blockers_prunes_impossible_menace_and_conflicts_with_block_cap() {
        // Only 2 blockers available against MinimumBlockers(3) + MustBeBlockedIfAble.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[("b1", 2, 2, false), ("b2", 2, 2, false)],
        );
        let (triple, plain) = (attackers[0], attackers[1]);
        let (b1, b2) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());

        // With 3 eligible blockers, MinimumWhenUsed(3) + MustBeBlockedIfAble forces all 3.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b3", 2, 2, false),
            ],
        );
        let (triple, plain) = (attackers[0], attackers[1]);
        let (b1, b2, b3) = (blockers[0], blockers[1], blockers[2]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![triple],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![triple],
                },
                BlockOption {
                    blocker: b3,
                    attackers: vec![triple],
                },
            ]
        );
        let problem = blocking_problem_with_costs(&catalog, &state, &offers, BTreeSet::new())
            .unwrap();
        assert!(problem.restrictions.contains(&Restriction::MinimumWhenUsed {
            opponent: triple,
            minimum: 3,
        }));
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: triple,
                    },
                ],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: b1,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b2,
                        attacker: triple,
                    },
                    BlockAssignment {
                        blocker: b3,
                        attacker: triple,
                    },
                ],
            )
            .is_ok()
        );

        // Adding BlockCap(2) conflicts with MinimumBlockers(3) even with 3 blockers available.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("triple", 3, 3), ("plain", 2, 2)],
            &[
                ("b1", 2, 2, false),
                ("b2", 2, 2, false),
                ("b3", 2, 2, false),
            ],
        );
        let (triple, plain) = (attackers[0], attackers[1]);
        let (b1, b2, b3) = (blockers[0], blockers[1], blockers[2]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MinimumBlockers { minimum: 3 },
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::MustBeBlockedIfAble,
        )
        .unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            triple,
            DeclarationRestriction::BlockCap { maximum: 2 },
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(
            offers,
            vec![
                BlockOption {
                    blocker: b1,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b2,
                    attackers: vec![plain],
                },
                BlockOption {
                    blocker: b3,
                    attackers: vec![plain],
                },
            ]
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());
    }

    #[test]
    fn cant_attack_source_controller_blocks_aura_controller_but_allows_third_player() {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::{AuraEnchant, ObjectPredicate};
        use crate::game::layers::Modifier;
        use crate::game::state::AttachmentTarget;

        const C: SeatId = SeatId(2);
        let pin = "1".repeat(64);
        let vow_uuid = test_uuid("vow_of_test");
        let enchant_creature = AuraEnchant {
            ability: format!("{vow_uuid}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let vow_def = CardDefinition {
            id: vow_uuid.clone(),
            name: "vow_of_test".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["aura".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: Some(enchant_creature.clone()),
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(
                    format!("{vow_uuid}:spell"),
                    AbilityKind::Spell,
                    vec![enchant_creature.target_requirement()],
                    vec![],
                ),
                fixture_ability(
                    format!("{vow_uuid}:static"),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![CardType::Creature],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier {
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: vec![
                                DeclarationRestriction::CantAttackSourceController,
                            ],
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                        },
                    },
                    vec![],
                    vec![],
                ),
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        };
        let catalog = fixture_catalog_v6_with_tokens(
            vec![creature_def("attacker", 2, 2), vow_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-declarations-vow".into(),
            seed: 1,
            first_player: A,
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
                FixturePlayer {
                    label: "C".into(),
                    life: 40,
                },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("attacker"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: vow_uuid.clone(),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let attacker = state
            .battlefield()
            .find(|card| card.definition == test_uuid("attacker"))
            .unwrap()
            .reference();
        let vow = state
            .battlefield()
            .find(|card| card.definition == vow_uuid)
            .unwrap()
            .reference();
        state.object_mut(attacker).unwrap().attachments.insert(vow);
        state.object_mut(vow).unwrap().attached_to = Some(AttachmentTarget::Object(attacker));
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, attacker);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);

        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker,
                    defender: B,
                    permanent: None,
                }],
            )
            .is_err()
        );
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker,
                    defender: C,
                    permanent: None,
                }],
            )
            .is_ok()
        );
    }
}
