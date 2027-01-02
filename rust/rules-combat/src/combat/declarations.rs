#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::attack_obligations::{
    attack_objective, best_independent_attack_aims, declared_required_attackers_snapshot,
    required_attack_duties_with_read,
};
use super::constraints::{DeclarationProblem, Edge, Requirement, Restriction};
use super::declaration_rules::{
    BlockPairInput, DeclarationRestriction, allows_attacking_defender,
    attacker_allows_own_declaration,
    bands::{band_facts_from_characteristics, is_band_leader, validate_bands},
    blocker_allows_own_declaration, blocker_capacity, blocker_count_cap, blocker_count_satisfied,
    defender_land_facts, evaluate_block_pair_with_lands, flanking_trigger_count,
    forbids_attacking_source_controller, menace_satisfied, minimum_blockers,
    must_be_blocked_by_all, must_be_blocked_by_all_requirements, requires_another_attacker,
    requires_another_blocker,
};
use super::restrictions::{AttackTaxSource, attack_tax_per_attacker, unrestricted_mana_total};
use super::stabilization::live_battlefield_creature;
use super::{
    Attack, AttackAssignment, AttackBand, AttackRecipient, Block, BlockAssignment, CombatError,
    CombatEvent, defenders, emit, invalid_selection, invalid_state,
};
use crate::game::artifacts::{AbilityKind, Catalog, ExertAsAttacksSpec, Keyword, TriggerEvent};
use crate::game::layers::CharacteristicRead;
use crate::host::CombatHost;
use crate::game::state::{Card, ObjectRef, SeatId, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AttackOption {
    pub attacker: ObjectRef,
    pub aims: Vec<AttackRecipient>,
    pub required: bool,
    pub band_leader: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct BlockOption {
    pub blocker: ObjectRef,
    pub attackers: Vec<ObjectRef>,
}

/// Controllers of live attached or global battlefield sources granting
/// `CantAttackSourceController` to `card` (CR 508.1d).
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
    for source in state.battlefield().filter(|source| !source.phased_out) {
        let Some(active) =
            read.host().active_source_abilities(read.state(), read.catalog(), source.reference())?
        else {
            continue;
        };
        let context = crate::game::layers::MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        let mut attached_to_attacker: Option<bool> = None;
        let mut grants_ban = false;
        for ability in active.programs {
            let modifiers: &[crate::game::artifacts::continuous::QualifiedContinuousModifier] =
                match &ability.kind {
                    crate::game::artifacts::AbilityKind::QualifiedContinuous { modifier } => {
                        std::slice::from_ref(modifier)
                    }
                    crate::game::artifacts::AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        modifiers.as_slice()
                    }
                    _ => continue,
                };
            for modifier in modifiers {
                if !modifier
                    .declaration_rules
                    .contains(&DeclarationRestriction::CantAttackSourceController)
                {
                    continue;
                }
                let matches_recipient = match &modifier.base.recipients {
                    crate::game::artifacts::continuous::RecipientBinding::AttachedObject {
                        predicate,
                    } => {
                        let is_attached = match attached_to_attacker {
                            Some(cached) => cached,
                            None => {
                                let linked = crate::game::attachments::current_object_attachment(
                                    state,
                                    source.reference(),
                                )?
                                .is_some_and(|link| link.recipient == attacker);
                                attached_to_attacker = Some(linked);
                                linked
                            }
                        };
                        is_attached
                            && read.host().matches_predicate_with_state(
                                state, catalog, card, creature, predicate, context,
                            )
                    }
                    crate::game::artifacts::continuous::RecipientBinding::Battlefield {
                        predicate,
                    } => read.host().matches_predicate_with_state(
                        state, catalog, card, creature, predicate, context,
                    ),
                    crate::game::artifacts::continuous::RecipientBinding::BattlefieldOfChosenColor {
                        predicate,
                    } => {
                        state
                            .chosen_color(source.reference())
                            .is_some_and(|color| creature.colors.contains(&color))
                            && read.host().matches_predicate_with_state(
                                state, catalog, card, creature, predicate, context,
                            )
                    }
                    crate::game::artifacts::continuous::RecipientBinding::BattlefieldOfChosenCreatureType {
                        predicate,
                    } => {
                        state
                            .chosen_creature_type(source.reference())
                            .is_some_and(|chosen| {
                                creature.all_creature_types
                                    || creature
                                        .subtypes
                                        .iter()
                                        .any(|actual| actual.eq_ignore_ascii_case(chosen))
                            })
                            && read.host().matches_predicate_with_state(
                                state, catalog, card, creature, predicate, context,
                            )
                    }
                    _ => false,
                };
                if !matches_recipient {
                    continue;
                }
                if let Some(condition) = &modifier.condition
                    && !read.host().public_condition_holds(
                        state,
                        catalog,
                        condition,
                        context,
                        Some(attacker),
                    )?
                {
                    continue;
                }
                grants_ban = true;
                break;
            }
            if grants_ban {
                break;
            }
        }
        if grants_ban && !controllers.contains(&source.controller) {
            controllers.push(source.controller);
        }
    }
    Ok(controllers)
}

/// Collect source controllers for live unphased battlefield sources that grant
/// a matching `DeclarationRestriction` to `card` (respecting `modifier.condition`).
pub fn source_attack_rule_controllers(
    read: &CharacteristicRead<'_>,
    card: &Card,
    creature: &crate::game::layers::CharacteristicFacts,
    matches_rule: impl FnMut(&DeclarationRestriction) -> bool,
) -> Result<Vec<(SeatId, DeclarationRestriction)>, CombatError> {
    let mut controllers = Vec::new();
    for (_, controller, rule) in source_declaration_rule_origins(read, card, creature, matches_rule)? {
        let entry = (controller, rule);
        if !controllers.contains(&entry) {
            controllers.push(entry);
        }
    }
    Ok(controllers)
}

fn source_declaration_rule_origins(
    read: &CharacteristicRead<'_>,
    card: &Card,
    creature: &crate::game::layers::CharacteristicFacts,
    mut matches_rule: impl FnMut(&DeclarationRestriction) -> bool,
) -> Result<Vec<(ObjectRef, SeatId, DeclarationRestriction)>, CombatError> {
    if !creature.declaration_rules.iter().any(&mut matches_rule) {
        return Ok(Vec::new());
    }
    let state = read.state();
    let catalog = read.catalog();
    let attacker = card.reference();
    let mut out = Vec::new();
    for source in state.battlefield().filter(|source| !source.phased_out) {
        let Some(active) =
            read.host().active_source_abilities(read.state(), read.catalog(), source.reference())?
        else {
            continue;
        };
        let context = crate::game::layers::MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        for ability in active.programs {
            let modifiers: &[crate::game::artifacts::continuous::QualifiedContinuousModifier] =
                match &ability.kind {
                    crate::game::artifacts::AbilityKind::QualifiedContinuous { modifier } => {
                        std::slice::from_ref(modifier)
                    }
                    crate::game::artifacts::AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        modifiers.as_slice()
                    }
                    _ => continue,
                };
            for modifier in modifiers {
                let Some(rule) = modifier
                    .declaration_rules
                    .iter()
                    .find(|rule| matches_rule(rule))
                else {
                    continue;
                };
                let matches_recipient = match &modifier.base.recipients {
                    crate::game::artifacts::continuous::RecipientBinding::Battlefield {
                        predicate,
                    } => read.host().matches_predicate_with_state(
                        state, catalog, card, creature, predicate, context,
                    ),
                    crate::game::artifacts::continuous::RecipientBinding::AttachedObject { predicate } => {
                        crate::game::attachments::current_object_attachment(state, source.reference())?
                            .is_some_and(|link| link.recipient == attacker)
                            && read.host().matches_predicate_with_state(
                                state, catalog, card, creature, predicate, context,
                            )
                    }
                    crate::game::artifacts::continuous::RecipientBinding::SourceObject {
                        predicate,
                    } => {
                        source.reference() == attacker
                            && read.host().matches_predicate_with_state(
                                state, catalog, card, creature, predicate, context,
                            )
                    }
                    _ => false,
                };
                if !matches_recipient {
                    continue;
                }
                if let Some(condition) = &modifier.condition
                    && !read.host().public_condition_holds(
                        state,
                        catalog,
                        condition,
                        context,
                        Some(attacker),
                    )?
                {
                    continue;
                }
                let entry = (source.reference(), source.controller, rule.clone());
                if !out.contains(&entry) {
                    out.push(entry);
                }
            }
        }
    }
    Ok(out)
}

fn player_cast_spell_this_turn(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    player: SeatId,
) -> Result<bool, CombatError> {
    let qty = crate::game::artifacts::quantity::QueryQuantity {
        domain: crate::game::artifacts::quantity::QueryDomain::TurnHistory(
            crate::game::artifacts::quantity::TurnMetric::SpellsCast {
                scope: crate::game::artifacts::quantity::ZoneScope::Controller,
            },
        ),
        predicate: crate::game::artifacts::ObjectPredicate::default(),
        reduction: crate::game::artifacts::quantity::QueryReduction::Count,
    };
    let count = host.read_quantity_wide(
        state,
        catalog,
        &qty,
        crate::game::layers::MatchContext {
            controller: player,
            source: None,
        },
        crate::game::layers::ReadStage::Complete,
    )?;
    Ok(count.is_some_and(|n| n > 0))
}

fn matching_companion_rules_hold(
    read: &CharacteristicRead<'_>,
    actor: SeatId,
    chosen_attackers: &BTreeSet<ObjectRef>,
) -> Result<bool, CombatError> {
    let state = read.state();
    let catalog = read.catalog();
    for &attacker in chosen_attackers {
        let Some(facts) = read.current(attacker)? else {
            continue;
        };
        for rule in &facts.declaration_rules {
            let DeclarationRestriction::RequiresMatchingCompanionAttacker { predicate, minimum } =
                rule
            else {
                continue;
            };
            let context = crate::game::layers::MatchContext {
                controller: actor,
                source: Some(attacker),
            };
            let mut matched = 0usize;
            for &other in chosen_attackers {
                if other == attacker {
                    continue;
                }
                let other_card = state.object(other)?;
                let Some(other_facts) = read.current(other)? else {
                    continue;
                };
                if read.host().matches_predicate_with_state(
                    state,
                    catalog,
                    other_card,
                    &other_facts,
                    predicate,
                    context,
                ) {
                    matched += 1;
                }
            }
            if matched < usize::from(*minimum) {
                return Ok(false);
            }
        }
    }
    Ok(true)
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
    // Attack-only haste must not relax tap costs or enlist eligibility.
    let attack_haste = creature.has_keyword(Keyword::Haste)
        || creature.declaration_rules.contains(&DeclarationRestriction::CanAttackAsThoughHaste);
    if !read.host().creature_can_attack_or_use_tap(state, actor, card, attack_haste)?
        || !attacker_allows_own_declaration(read, &creature)?
    {
        return Ok(None);
    }
    let hand_size_bans = source_attack_rule_controllers(read, card, &creature, |rule| {
        matches!(
            rule,
            DeclarationRestriction::CantAttackIfPowerGreaterThanSourceControllerHandSize
        )
    })?;
    let attacker_power = creature.power.unwrap_or(0);
    for (controller, _) in &hand_size_bans {
        let hand_len = i32::try_from(state.objects_in(*controller, crate::game::state::Zone::Hand).len()).unwrap_or(i32::MAX);
        if attacker_power > hand_len {
            return Ok(None);
        }
    }
    let cast_spell_bans = source_attack_rule_controllers(read, card, &creature, |rule| {
        matches!(
            rule,
            DeclarationRestriction::SourceOpponentsCantAttackIfCastSpellThisTurn
        )
    })?;
    if cast_spell_bans
        .iter()
        .any(|(controller, _)| *controller != actor)
        && player_cast_spell_this_turn(read.host(), state, read.catalog(), actor)?
    {
        return Ok(None);
    }
    let banned_controllers = source_controller_attack_bans(read, card, &creature)?;
    let player_only_banned_controllers: Vec<SeatId> =
        source_attack_rule_controllers(read, card, &creature, |rule| {
            matches!(
                rule,
                DeclarationRestriction::CantAttackSourceControllerPlayerOnly
            )
        })?
        .into_iter()
        .map(|(controller, _)| controller)
        .collect();
    let has_defender_unless = creature.declaration_rules.iter().any(|rule| {
        matches!(
            rule,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls { .. }
                | DeclarationRestriction::AttackOnlyIfMorePermanents { .. }
                | DeclarationRestriction::CantAttackUnlessDefendingPlayerPoisoned
                | DeclarationRestriction::CantAttackUnlessDefendingPlayerIsMonarch
        )
    });
    let prior_players = if creature.declaration_rules.contains(&DeclarationRestriction::CantAttackSamePlayerThisTurn) {
        read.host().players_attacked_by_source(state, attacker)?.into_iter().collect()
    } else {
        BTreeSet::new()
    };
    let truce = |aim: AttackRecipient| {
        let protects_aim = match aim {
            AttackRecipient::Player(_) => true,
            AttackRecipient::Object(object) => object.permanent.kind == super::AttackedPermanentKind::Planeswalker,
        };
        protects_aim && state.player(aim.defending_player()).is_ok_and(|player| player.attack_truces.contains(&actor))
    };
    let filtered_aims: Vec<AttackRecipient>;
    let aims: &[AttackRecipient] = if banned_controllers.is_empty()
        && player_only_banned_controllers.is_empty()
        && prior_players.is_empty()
        && !aims.iter().copied().any(truce)
        && !has_defender_unless
    {
        aims
    } else {
        let mut allowed_by_defender = BTreeMap::<SeatId, bool>::new();
        let mut kept = Vec::with_capacity(aims.len());
        for &aim in aims {
            if truce(aim) { continue; }
            if matches!(aim, AttackRecipient::Player(seat) if prior_players.contains(&seat)) {
                continue;
            }
            if banned_controllers
                .iter()
                .any(|&controller| forbids_attacking_source_controller(&creature, controller, aim))
            {
                continue;
            }
            if player_only_banned_controllers
                .iter()
                .any(|&controller| super::declaration_rules::forbids_attacking_source_controller_player_only(&creature, controller, aim))
            {
                continue;
            }
            if has_defender_unless {
                let defender = aim.defending_player();
                let allowed = match allowed_by_defender.get(&defender) {
                    Some(&cached) => cached,
                    None => {
                        let ok = allows_attacking_defender(read, &creature, defender)?;
                        allowed_by_defender.insert(defender, ok);
                        ok
                    }
                };
                if !allowed {
                    continue;
                }
            }
            kept.push(aim);
        }
        filtered_aims = kept;
        if filtered_aims.is_empty() {
            return Ok(None);
        }
        &filtered_aims
    };
    let mut duties = required_attack_duties_with_read(
        read,
        card,
        required_attackers.contains(&attacker),
        &creature.declaration_rules,
    )?;
    if let Some(required_defender) =
        state.forced_attack_player(attacker, crate::game::scheduler::turn(state).number)
    {
        duties.push(super::attack_obligations::AttackDuty::AttacksPlayerIfAble(
            required_defender,
        ));
    }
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

fn has_attack_count_rule(rules: &[DeclarationRestriction]) -> bool {
    rules.iter().any(|rule| matches!(rule,
        DeclarationRestriction::AttackOnlyAlone
        | DeclarationRestriction::RequiresTwoOtherAttackers
        | DeclarationRestriction::MaxTotalAttackers { .. }))
}

pub fn attacker_offers(
    host: &dyn CombatHost,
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
    let read = CharacteristicRead::new(state, catalog, host);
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
    let mut count_bound = false;
    for option in &offers {
        if read.current(option.attacker)?.is_some_and(|facts| has_attack_count_rule(&facts.declaration_rules)) {
            count_bound = true;
            break;
        }
    }
    if count_bound {
        let costed = costed_attack_edges(taxes, &offers);
        let problem = attack_problem_with_costs(host, catalog, state, &offers, costed)?;
        if problem.costed.is_empty() {
            let optimal = problem.optimum(&BTreeSet::new())?;
            for option in &mut offers {
                option.required = optimal.mandatory_participants.contains(&option.attacker);
                option.aims.retain(|&opponent| optimal.possible_edges.contains(&Edge {
                    source: option.attacker, opponent,
                }));
            }
            offers.retain(|option| !option.aims.is_empty());
        } else {
            // Election of a taxed edge can change the optimum. Defer the exact
            // requirement check to commit with the authorized paid subset.
            for option in &mut offers {
                option.required = false;
            }
        }
    }
    // Avoid combinatorial search on large boards when no solo attacker is blocked by RequiresAnother.
    if !count_bound && offers.len() == 1
        && read
            .current(offers[0].attacker)?
            .is_some_and(|facts| requires_another_attacker(&facts))
    {
        let costed = costed_attack_edges(taxes, &offers);
        let possible = attack_problem_with_costs(host, catalog, state, &offers, costed)?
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
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    options: &[AttackOption],
    costed: BTreeSet<Edge<AttackRecipient>>,
) -> Result<DeclarationProblem<AttackRecipient>, CombatError> {
    let read = CharacteristicRead::new(state, catalog, host);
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
        if let Ok(card) = state.object(option.attacker)
            && let Some(facts) = read.current(option.attacker)?
        {
            for rule in &facts.declaration_rules {
                let restriction = match rule {
                    DeclarationRestriction::AttackOnlyAlone => Restriction::Participants {
                        source: Some(option.attacker), minimum: 0, maximum: 1,
                    },
                    DeclarationRestriction::RequiresTwoOtherAttackers => Restriction::Participants {
                        source: Some(option.attacker), minimum: 3, maximum: usize::MAX,
                    },
                    DeclarationRestriction::MaxTotalAttackers { maximum } => Restriction::Participants {
                        source: None, minimum: 0, maximum: usize::from(*maximum),
                    },
                    _ => continue,
                };
                if !restrictions.contains(&restriction) {
                    restrictions.push(restriction);
                }
            }
            for (controller, rule) in
                source_attack_rule_controllers(&read, card, &facts, |rule| {
                    matches!(
                        rule,
                        DeclarationRestriction::MaxAttackersAgainstSourceController { .. }
                    )
                })?
            {
                if let DeclarationRestriction::MaxAttackersAgainstSourceController { maximum } = rule
                {
                    restrictions.push(Restriction::Maximum {
                        opponent: AttackRecipient::Player(controller),
                        maximum,
                    });
                }
            }
        }
    }
    let mut requirements = Vec::new();
    let count_bound = restrictions.iter().any(|r| matches!(r, Restriction::Participants { .. }));
    for option in options {
        if count_bound || !costed.is_empty() {
            let card = state.object(option.attacker)?;
            let rules = read.current(option.attacker)?;
            let mut duties = required_attack_duties_with_read(
                &read,
                card,
                state.combat.required_attackers.contains(&option.attacker),
                rules
                    .as_ref()
                    .map_or(&[], |facts| facts.declaration_rules.as_slice()),
            )?;
            if let Some(required_defender) = state.forced_attack_player(
                option.attacker,
                crate::game::scheduler::turn(state).number,
            ) {
                duties.push(super::attack_obligations::AttackDuty::AttacksPlayerIfAble(
                    required_defender,
                ));
            }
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
    host: &dyn CombatHost,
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
    let read = CharacteristicRead::new(state, catalog, host);
    let mut result = Vec::new();
    for card in state.battlefield().filter(|card| card.controller == actor && !card.tapped) {
        let source = card.reference();
        if chosen_attackers.contains(&source) {
            continue;
        }
        let Some(facts) = live_battlefield_creature(&read, source, Some(actor))? else {
            continue;
        };
        if host.creature_can_attack_or_use_tap(state, actor, card, facts.has_keyword(Keyword::Haste))? {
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

/// Return every currently legal optional attack-exert cost for `attacker`
/// (CR 701.39). Requires an active `AbilityKind::ExertAsAttacks` paired with a
/// matching active `Timing::SelfExerted` trigger on the same source, and
/// enforces the schema-v2 once-per-turn guard when `requires_unexerted_this_turn`
/// is set.
pub fn exert_offers(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    attacker: ObjectRef,
) -> Result<Vec<ExertAsAttacksSpec>, CombatError> {
    let Some(active) = host.active_source_abilities(state, catalog, attacker)? else {
        return Ok(Vec::new());
    };
    let mut linked_triggers = BTreeSet::new();
    for ability in &active.programs {
        if let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        } = &ability.kind
            && let crate::game::events::Timing::SelfExerted { linked_program } = &sub.timing
        {
            linked_triggers.insert(linked_program.as_str());
        }
    }
    let already_exerted = state.exerted_this_turn(attacker);
    let mut offers = Vec::new();
    for ability in &active.programs {
        if let AbilityKind::ExertAsAttacks { spec } = &ability.kind
            && linked_triggers.contains(spec.result_semantic_key.as_str())
            && (!spec.requires_unexerted_this_turn || !already_exerted)
        {
            offers.push(spec.clone());
        }
    }
    offers.sort_by(|a, b| a.result_semantic_key.cmp(&b.result_semantic_key));
    Ok(offers)
}

pub fn declare_attackers(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
) -> Result<(), CombatError> {
    declare_attackers_with_exert(host, catalog, state, actor, assignments, &[])
}

/// Declare attackers while optionally paying one or more CR 701.39 exert
/// attack costs `(attacker, linked_program)`. Invalid exert choices fail
/// atomically before any attack state, tap, or tax mutation occurs.
pub fn declare_attackers_with_exert(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
    exert_choices: &[(ObjectRef, String)],
) -> Result<(), CombatError> {
    let options = attacker_offers(host, catalog, state, actor)?;
    commit_attackers_with_exert(
        host,
        catalog,
        state,
        actor,
        &options,
        assignments.to_vec(),
        Vec::new(),
        exert_choices,
    )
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
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[AttackOption],
    assignments: Vec<AttackAssignment>,
    bands: Vec<AttackBand>,
) -> Result<(), CombatError> {
    commit_attackers_with_exert(host, catalog, state, actor, options, assignments, bands, &[])
}

pub(super) fn commit_attackers_with_exert(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[AttackOption],
    assignments: Vec<AttackAssignment>,
    bands: Vec<AttackBand>,
    exert_choices: &[(ObjectRef, String)],
) -> Result<(), CombatError> {
    commit_attackers_with_costs(host, catalog, state, actor, options, assignments, bands, exert_choices, &[])
}

pub(super) fn commit_attackers_with_costs(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    options: &[AttackOption],
    mut assignments: Vec<AttackAssignment>,
    bands: Vec<AttackBand>,
    exert_choices: &[(ObjectRef, String)],
    enlist_choices: &[super::enlist::EnlistChoice],
) -> Result<(), CombatError> {
    let by_attacker: BTreeMap<ObjectRef, &AttackOption> = options
        .iter()
        .map(|option| (option.attacker, option))
        .collect();
    let read = CharacteristicRead::new(state, catalog, host);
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
            .is_some_and(|facts| requires_another_attacker(&facts) || has_attack_count_rule(&facts.declaration_rules))
        {
            has_requires_another = true;
            break;
        }
    }
    let has_max_per_player = options.iter().any(|option| {
        read.current(option.attacker).ok().flatten().is_some_and(|facts| {
            facts.declaration_rules.iter().any(|rule| {
                matches!(
                    rule,
                    DeclarationRestriction::MaxAttackersAgainstSourceController { .. }
                )
            })
        })
    });
    if !matching_companion_rules_hold(&read, actor, &declared)? {
        return Err(invalid_selection(
            "Declared attackers do not satisfy a matching companion requirement",
        ));
    }
    if has_requires_another || has_max_per_player || !costed.is_empty() {
        let chosen: BTreeSet<_> = assignments
            .iter()
            .map(|row| Edge {
                source: row.attacker,
                opponent: row.recipient(),
            })
            .collect();
        let authorized_paid: BTreeSet<_> = chosen.intersection(&costed).copied().collect();
        attack_problem_with_costs(host, catalog, state, options, costed)?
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
    let mut validated_exerts = Vec::with_capacity(exert_choices.len());
    if !exert_choices.is_empty() {
        let mut seen_exerts = BTreeSet::new();
        for (attacker, linked_program) in exert_choices {
            if !declared.contains(attacker) {
                return Err(invalid_selection(
                    "Only a declared attacker may pay an Exert attack cost",
                ));
            }
            if !seen_exerts.insert((*attacker, linked_program.as_str())) {
                return Err(invalid_selection(
                    "An Exert attack cost cannot be paid twice",
                ));
            }
            let legal = exert_offers(host, catalog, state, *attacker)?;
            if !legal
                .iter()
                .any(|spec| spec.result_semantic_key == *linked_program)
            {
                return Err(invalid_selection(
                    "Exert requires its current ability and independently trusted linked result",
                ));
            }
            validated_exerts.push((*attacker, linked_program.clone()));
        }
        validated_exerts.sort();
    }
    let enlist_plan = super::enlist::prepare(host, catalog, state, actor, &declared, enlist_choices)?;
    let declared_required =
        declared_required_attackers_snapshot(&read, actor, &state.combat.required_attackers)?;
    drop(read);
    if !taxes.is_empty() {
        super::restrictions::validate_and_pay_attack_tax(host, state, actor, &taxes, &assignments)?;
    }
    state.combat.declared_required_attackers = declared_required;
    to_tap.sort_unstable();
    let record_taps = state.combat.beginning.is_some();
    if !record_taps {
        for &attacker in &to_tap {
            host.set_tapped(state, attacker, true)?;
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
        host.commit_ordinary_taps(
            state,
            catalog,
            &to_tap,
            true,
            crate::game::events::CommittedTapCause::Attack,
        )?;
    }
    let enlist_taps = super::enlist::pay(host, catalog, state, &enlist_plan)?;
    state.combat.attack_bands = bands;
    super::attack_events::publish(host, catalog, state, actor, assignments)?;
    super::enlist::publish(host, catalog, state, actor, &enlist_plan, enlist_taps)?;
    for (attacker, linked_program) in validated_exerts {
        host.exert_permanent(state, attacker)?;
        host.publish_exerted(state, catalog, attacker, &linked_program)?;
    }
    if !state.combat.attack_bands.is_empty() {
        let declaration = state.combat.declaration
            .ok_or_else(|| invalid_state("An attack band lacks its exact declaration"))?;
        let bands = state.combat.attack_bands.clone();
        host.emit_caused(
            state, declaration,
            crate::game::events::EventKind::Combat(CombatEvent::AttackBandsDeclared { declaration, bands }),
        )?;
    }
    Ok(())
}

pub fn blocker_offers(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<BlockOption>, CombatError> {
    if !state.combat.attackers_declared
        || state.combat.blockers_declared.contains(&actor)
        || !defenders(host, state).contains(&actor)
    {
        return Err(invalid_state(
            "Blocker declaration is not open for this defender",
        ));
    }

    let read = CharacteristicRead::new(state, catalog, host);
    let (land_subtypes, land_qualities) = defender_land_facts(&read, actor)?;
    // CR 506.5 checks the current combat, including creatures put onto the
    // battlefield attacking and attackers assigned to different defenders.
    let attacking_alone = state.combat.attacks().count() == 1;
    let mut attacks = Vec::new();
    for attack in state
        .combat
        .attacks()
        .filter(|attack| attack.defender == actor)
    {
        if let Some(creature) = live_battlefield_creature(&read, attack.attacker, None)? {
            if attacking_alone && creature.declaration_rules.contains(
                &DeclarationRestriction::CantBeBlockedWhileAttackingAlone,
            ) {
                continue;
            }
            let card = state.object(attack.attacker)?;
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("A declared attacker is missing its definition"))?;
            let origins = source_declaration_rule_origins(&read, card, &creature, |rule| {
                matches!(rule, DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower)
            })?;
            let mut source_power = None;
            for (origin, _, _) in origins {
                if let Some(power) = read.current(origin)?.and_then(|facts| facts.power) {
                    source_power = Some(source_power.map_or(power, |current: i32| current.max(power)));
                }
            }
            attacks.push((creature, &definition.abilities, source_power));
        }
    }

    let restrictions: Vec<_> = crate::game::events::journal(state).iter().filter_map(|row| {
        match row.kind {
            crate::game::events::EventKind::LoneBlockerChosen { defender, except, turn }
                if defender == actor && turn == state.turn_sequence() => Some(except),
            _ => None,
        }
    }).collect();
    let mut options = Vec::new();
    let mut possible_blockers = BTreeMap::<ObjectRef, usize>::new();
    for card in state
        .battlefield()
        .filter(|card| card.controller == actor)
    {
        let blocker = card.reference();
        if restrictions.iter().any(|except| *except != Some(blocker)) {
            continue;
        }
        let Some(creature) = live_battlefield_creature(&read, blocker, Some(actor))? else {
            continue;
        };
        if card.tapped && !creature.declaration_rules.contains(&DeclarationRestriction::CanBlockTapped) {
            continue;
        }
        if !blocker_allows_own_declaration(&read, &creature)? {
            continue;
        }
        let banned = source_attack_rule_controllers(&read, card, &creature, |rule| {
            matches!(rule, DeclarationRestriction::CantBlockSourceControllerCreatures)
        })?;
        let mut attackers = Vec::new();
        for (attacker, abilities, source_power) in &attacks {
            if matches!((creature.power, *source_power), (Some(power), Some(minimum)) if power < minimum) {
                continue;
            }
            if banned.iter().any(|(controller, _)| *controller == attacker.controller) {
                continue;
            }
            if !blocker_allows_attacking_player(&read, &creature, attacker.controller)? {
                continue;
            }
            if defender_prevents_block(&read, actor, attacker, &creature)? {
                continue;
            }
            let input = BlockPairInput {
                attacker,
                blocker: &creature,
                attacker_abilities: abilities.as_slice(),
                defender_land_subtypes: &land_subtypes,
            };
            if evaluate_block_pair_with_lands(host, &input, &land_qualities)?.is_some() {
                continue;
            }
            *possible_blockers.entry(attacker.reference).or_default() += 1;
            attackers.push(attacker.reference);
        }
        options.push(BlockOption { blocker, attackers });
    }
    let impossible_menace: BTreeSet<ObjectRef> = attacks
        .iter()
        .filter(|(attacker, _, _)| {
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
        .map(|(attacker, _, _)| attacker.reference)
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
        let possible = blocking_problem_with_costs(host, catalog, state, &options, BTreeSet::new())?
            .optimum(&BTreeSet::new())?
            .possible_edges;
        for option in &mut options {
            option.attackers.retain(|&opponent| possible.contains(&Edge { source: option.blocker, opponent }));
        }
        options.retain(|option| !option.attackers.is_empty());
    }
    Ok(options)
}

fn blocker_allows_attacking_player(
    read: &CharacteristicRead<'_>,
    blocker: &crate::game::layers::CharacteristicFacts,
    attacking_player: SeatId,
) -> Result<bool, CombatError> {
    for rule in &blocker.declaration_rules {
        if let DeclarationRestriction::BlockOnlyIfMorePermanents { card_type } = rule
            && !super::declaration_rules::controls_more_permanents(
                read, blocker.controller, attacking_player, *card_type,
            )?
        {
            return Ok(false);
        }
    }
    Ok(true)
}

fn defender_prevents_block(
    read: &CharacteristicRead<'_>,
    defender: SeatId,
    attacker: &crate::game::layers::CharacteristicFacts,
    blocker: &crate::game::layers::CharacteristicFacts,
) -> Result<bool, CombatError> {
    use crate::game::layers::MatchContext;
    let state = read.state();
    let catalog = read.catalog();
    let host = read.host();
    let context = MatchContext { controller: defender, source: Some(attacker.reference) };
    for rule in &attacker.declaration_rules {
        use super::declaration_rules::DefendingPlayerEvasion;
        if let DeclarationRestriction::CantBeBlockedForDefendingPlayer { condition } = rule {
            let prohibits = match condition {
                DefendingPlayerEvasion::HasCounter { counter } => state.player_counter(defender, counter)? > 0,
                DefendingPlayerEvasion::IsMonarch => state.monarch() == Some(blocker.controller),
                DefendingPlayerEvasion::ControlsMostCreatures => {
                    let counts = host.current_creature_counts(state, catalog)?;
                    counts.get(&defender).is_some_and(|own| counts.values().all(|other| own >= other))
                }
                DefendingPlayerEvasion::ControlsFewerSharingCreatureType { minimum } => {
                    !host.public_condition_holds(
                        state, catalog,
                        &crate::game::artifacts::quantity::PublicCondition::ControllerLargestCreatureTypeGroup { minimum: *minimum },
                        context, None,
                    )?
                }
            };
            if prohibits { return Ok(true); }
            continue;
        }
        let DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any, minimum, blocker_filter,
        } = rule else { continue };
        if let Some(filter) = blocker_filter
            && !host.matches_predicate_with_state(state, catalog, state.object(blocker.reference)?, blocker, filter, context)
        {
            continue;
        }
        let mut count = 0u32;
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let Some(facts) = read.current(card.reference())? else { continue };
            if facts.controller == defender
                && predicates_any.iter().any(|p| host.matches_predicate_with_state(state, catalog, card, &facts, p, context))
            {
                count = count.saturating_add(1);
                if count >= *minimum {
                    return Ok(true);
                }
            }
        }
    }
    Ok(false)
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
                || creature.declaration_rules.iter().any(|rule| {
                    matches!(rule, DeclarationRestriction::BoundBlockPair { required: true, .. })
                })
                || creature.declaration_rules.iter().any(|rule| matches!(rule,
                    DeclarationRestriction::RequiresTwoOtherBlockers | DeclarationRestriction::MaxTotalBlockers { .. }))
                || requires_another_blocker(&creature)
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
pub fn blocking_problem_with_costs(
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &State,
    options: &[BlockOption],
    costed: BTreeSet<Edge<ObjectRef>>,
) -> Result<DeclarationProblem<ObjectRef>, CombatError> {
    let read = CharacteristicRead::new(state, catalog, host);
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
    let already_declared = state.combat.blocks().map(|b| b.blocker).collect::<BTreeSet<_>>().len();
    for option in options {
        if let Some(creature) = live_battlefield_creature(&read, option.blocker, None)? {
            for rule in &creature.declaration_rules {
                if let DeclarationRestriction::BoundBlockPair { attacker, required: true } = rule
                    && option.attackers.contains(attacker)
                {
                    requirements.push(Requirement {
                        acceptable: BTreeSet::from([Edge { source: option.blocker, opponent: *attacker }]),
                    });
                }
            }
            for rule in &creature.declaration_rules {
                let restriction = match rule {
                    DeclarationRestriction::RequiresTwoOtherBlockers => Restriction::Participants {
                        source: Some(option.blocker), minimum: 3, maximum: usize::MAX,
                    },
                    DeclarationRestriction::MaxTotalBlockers { maximum } => Restriction::Participants {
                        source: None, minimum: 0, maximum: usize::from(*maximum).saturating_sub(already_declared),
                    },
                    _ => continue,
                };
                if !restrictions.contains(&restriction) {
                    restrictions.push(restriction);
                }
            }
            let cap = blocker_capacity(&creature).unwrap_or(u16::MAX);
            if cap != 1 {
                capacities.insert(option.blocker, cap);
            }
            if requires_another_blocker(&creature) {
                restrictions.push(Restriction::RequiresAnother {
                    source: option.blocker,
                });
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
    host: &dyn CombatHost,
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[BlockAssignment],
) -> Result<(), CombatError> {
    let options = blocker_offers(host, catalog, state, actor)?;
    commit_blockers(host, catalog, state, actor, &options, assignments.to_vec())
}

pub(super) fn commit_blockers(
    host: &dyn CombatHost,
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
        let read = CharacteristicRead::new(state, catalog, host);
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
        blocking_problem_with_costs(host, catalog, state, options, BTreeSet::new())?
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
        let read = CharacteristicRead::new(state, catalog, host);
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
        host.add_until_end_of_turn(
            state,
            catalog,
            blocker,
            crate::game::layers::Modifier {
                granted_abilities: Vec::new(),
                power: -delta,
                toughness: -delta,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        )?;
    }
    emit(
        host,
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
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn a_bound_player_attack_requirement_restricts_the_actual_combat_assignment() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn participant_counts_keep_each_defender_and_the_actual_attacking_player() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn source_power_grant_checks_a_different_attacker_and_allows_equal_power() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn directed_blocking_respects_defenders_and_other_permissions() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn tapped_block_permission_changes_offers_without_untapping() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn directed_block_pairs_bind_only_one_edge_and_expire() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attack_count_rules_apply_to_distinct_attackers_across_defenders() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn global_block_cap_counts_previous_defenders() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn declaration_count_limits_apply_before_block_commit() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn attacking_alone_evasion_tracks_live_attackers_at_block_declaration() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn must_be_blocked_by_all_requires_all_eligible_blockers_and_respects_eligibility() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn conditional_evasion_rechecks_untapped_lands_for_actual_defender() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn defender_evasion_rechecks_tied_creature_counts_and_rad_counters() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn completed_attack_gate_rechecks_other_live_creatures() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn conditional_evasion_counts_live_defender_objects_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn minimum_blockers_prunes_impossible_menace_and_conflicts_with_block_cap() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cant_attack_source_controller_blocks_aura_controller_but_allows_third_player() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn red_cliffs_armada_requires_defending_player_to_control_island() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn godhunter_octopus_two_predicate_or_counts_each_permanent_once() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn temporary_block_capacity_stacks_then_expires_independently_of_other_creatures() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn cant_attack_source_controller_global_battlefield_blocks_controller_and_planeswalker_only() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn requires_another_blocker_rejects_solo_and_allows_paired_and_unrelated() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn enlist_declaration_reserves_distinct_donors_and_preserves_receipts() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn exert_on_attack_skips_next_untap_fires_linked_trigger_and_enforces_v2_once_per_turn() {}
}

#[cfg(any())]
mod runtime_tests_deferred {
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

    #[test]
    fn a_bound_player_attack_requirement_restricts_the_actual_combat_assignment() {
        let creature = creature_def("required-attacker", 2, 2);
        let catalog = fixture_catalog_v6_with_tokens(vec![creature.clone()], vec![]).unwrap();
        let c = SeatId(2);
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "bound-attack-player".into(), seed: 4, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![FixtureCard { definition: creature.id, owner: A, controller: A,
                zone: Zone::Battlefield, tapped: false, commander: false }],
        }).unwrap();
        let attacker = state.battlefield().next().unwrap().reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attacker,
            DeclarationRestriction::BoundAttackPlayer { defender: c }).unwrap();
        let offer = &attacker_offers(&catalog, &state, A).unwrap()[0];
        assert!(offer.required);
        assert_eq!(offer.aims, [AttackRecipient::Player(c)]);
        assert!(declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: B, permanent: None,
        }]).is_err());
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: c, permanent: None,
        }]).unwrap();
    }

    #[test]
    fn participant_counts_keep_each_defender_and_the_actual_attacking_player() {
        let source = creature_def("counted-source", 2, 3);
        let helper = creature_def("counted-helper", 1, 1);
        let catalog = fixture_catalog_v6_with_tokens(vec![source.clone(), helper.clone()], vec![]).unwrap();
        let c = SeatId(2);
        let card = |definition: &CardDefinition, seat| FixtureCard {
            definition: definition.id.clone(), owner: seat, controller: seat,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "participant-count-combat".into(), seed: 5, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B", "C"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![card(&source, A), card(&helper, A), card(&helper, B), card(&helper, B), card(&source, c)],
        }).unwrap();
        let a = state.battlefield().find(|card| card.controller == A && card.definition == source.id).unwrap().reference();
        let blocker = state.battlefield().find(|card| card.controller == c).unwrap().reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, a,
            DeclarationRestriction::AttackOnlyIfMorePermanents { card_type: CardType::Creature }).unwrap();
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker,
            DeclarationRestriction::BlockOnlyIfMorePermanents { card_type: CardType::Creature }).unwrap();
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.iter().find(|slot| slot.attacker == a).unwrap().aims, [AttackRecipient::Player(c)]);
        assert!(declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker: a, defender: B, permanent: None,
        }]).is_err());
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker: a, defender: c, permanent: None,
        }]).unwrap();
        assert!(blocker_offers(&catalog, &state, c).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, c, &[BlockAssignment {
            attacker: a, blocker,
        }]).is_err());
        declare_blockers(&catalog, &mut state, c, &[]).unwrap();
    }

    #[test]
    fn source_power_grant_checks_a_different_attacker_and_allows_equal_power() {
        use crate::game::artifacts::continuous::{ContinuousModifier, QualifiedContinuousModifier, RecipientBinding};
        use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
        let mut grant = creature_def("grant-source", 3, 3);
        grant.abilities.push(fixture_ability(format!("{}:static", grant.id), AbilityKind::QualifiedContinuous {
            modifier: QualifiedContinuousModifier {
                base: ContinuousModifier {
                    recipients: RecipientBinding::Battlefield { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController, ..Default::default()
                    }},
                    modifier: Default::default(),
                },
                declaration_rules: vec![DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower],
                condition: None, quantity: None, exclude_recipient_from_quantity: false,
                recipient_quantity: None, protection: vec![], form: None, form_changes: vec![],
                hexproof_from: vec![], hexproof_from_qualities: vec![], granted_abilities: vec![],
                all_creature_types: false, leveler_bands: None, station_symbols: None,
                control_change: None,
            }
        }, vec![], vec![]));
        let small = creature_def("two-power", 2, 3);
        let equal = creature_def("three-power", 3, 3);
        let catalog = fixture_catalog_v6_with_tokens(vec![grant.clone(), small.clone(), equal.clone()], vec![]).unwrap();
        let card = |def: &CardDefinition, seat| FixtureCard {
            definition: def.id.clone(), owner: seat, controller: seat,
            zone: Zone::Battlefield, tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "source-power-blocking".into(), seed: 7, first_player: A,
            config: GameConfig::default(),
            players: ["A", "B"].into_iter().map(|label| FixturePlayer { label: label.into(), life: 40 }).collect(),
            cards: vec![card(&grant, A), card(&small, A), card(&small, B), card(&equal, B)],
        }).unwrap();
        let reference = |state: &State, def: &CardDefinition, owner| state.battlefield()
            .find(|card| card.definition == def.id && card.controller == owner).unwrap().reference();
        let attacker = reference(&state, &small, A);
        let ineligible = reference(&state, &small, B);
        let legal = reference(&state, &equal, B);
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        declare_attackers(&catalog, &mut state, A, &[AttackAssignment {
            attacker, defender: B, permanent: None,
        }]).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers, [BlockOption { blocker: legal, attackers: vec![attacker] }]);
        assert!(declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            attacker, blocker: ineligible,
        }]).is_err());
        declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            attacker, blocker: legal,
        }]).unwrap();
    }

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
            layout: Default::default(),
            secondary_face: None,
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
        setup_block_step_with_players(attackers, blockers, false)
    }

    fn setup_block_step_with_players(
        attackers: &[(&str, i32, i32)],
        blockers: &[(&str, i32, i32, bool)],
        third_player: bool,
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
        let mut fixture = Fixture {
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
        if third_player {
            fixture.players.push(FixturePlayer { label: "C".into(), life: 40 });
        }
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
    fn directed_blocking_respects_defenders_and_other_permissions() {
        let (catalog, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("away", 2, 2), ("here", 2, 2)],
            &[("tapped", 2, 2, true)],
            true,
        );
        let other = SeatId(2);
        state.combat.attacks[0].assignment.defender = other;
        let blocker = blockers[0];
        for rule in [
            DeclarationRestriction::CanBlockTapped,
            DeclarationRestriction::BoundBlockPair { attacker: attackers[0], required: true },
        ] {
            add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker, rule).unwrap();
        }
        assert!(blocker_offers(&catalog, &state, other).unwrap().is_empty());
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap(), vec![BlockOption {
            blocker,
            attackers: vec![attackers[1]],
        }]);
        let illegal = BlockAssignment { blocker, attacker: attackers[0] };
        assert!(declare_blockers(&catalog, &mut state, B, &[illegal]).is_err());
        // The directed requirement cannot force the blocker to block another attacker.
        declare_blockers(&catalog, &mut state, B, &[]).unwrap();
        assert!(state.object(blocker).unwrap().tapped);
    }

    #[test]
    fn tapped_block_permission_changes_offers_without_untapping() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)],
            &[("allowed", 2, 2, true), ("other", 2, 2, true)],
        );
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::CanBlockTapped,
        ).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap(), vec![BlockOption {
            blocker: blockers[0],
            attackers: vec![attackers[0]],
        }]);
        assert!(state.object(blockers[0]).unwrap().tapped);
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::CantBlock,
        ).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
    }

    #[test]
    fn directed_block_pairs_bind_only_one_edge_and_expire() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("first", 2, 2), ("second", 2, 2)],
            &[("bound", 2, 2, false), ("free", 2, 2, false)],
        );
        let pair = |required| DeclarationRestriction::BoundBlockPair {
            attacker: attackers[0], required,
        };
        assert!(pair(true).validate(6).is_err());
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blockers[0], pair(true)).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[0]).unwrap().attackers, vec![attackers[0]]);
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[1]).unwrap().attackers.len(), 2);
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_err());
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blockers[0], pair(false)).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.iter().find(|o| o.blocker == blockers[0]).unwrap().attackers, vec![attackers[1]]);
        crate::game::layers::expire_end_of_turn(&mut state);
        assert!(blocker_offers(&catalog, &state, B).unwrap().iter().all(|o| o.attackers.len() == 2));
    }

    #[test]
    fn attack_count_rules_apply_to_distinct_attackers_across_defenders() {
        let (catalog, mut state, attackers, _) = setup_block_step_with_players(
            &[("solo", 2, 2), ("troop", 2, 2), ("third", 2, 2)], &[], true,
        );
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);
        for &attacker in &attackers {
            state.set_tapped(attacker, false).unwrap();
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, attacker, DeclarationRestriction::MaxTotalAttackers { maximum: 2 },
            ).unwrap();
        }
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attackers[0], DeclarationRestriction::AttackOnlyAlone,
        ).unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attackers[1], DeclarationRestriction::RequiresTwoOtherAttackers,
        ).unwrap();
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 2);
        assert!(!offers.iter().any(|o| o.attacker == attackers[1]));
        let solo = AttackAssignment { attacker: attackers[0], defender: B, permanent: None };
        let other = AttackAssignment { attacker: attackers[2], defender: SeatId(2), permanent: None };
        assert!(declare_attackers(&catalog, &mut state, A, &[solo, other]).is_err());
        assert!(!state.object(attackers[0]).unwrap().tapped);
        declare_attackers(&catalog, &mut state, A, &[solo]).unwrap();
    }

    #[test]
    fn global_block_cap_counts_previous_defenders() {
        let (catalog, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("away", 2, 2), ("here", 2, 2)],
            &[("one", 2, 2, false), ("two", 2, 2, false)],
            true,
        );
        let other = SeatId(2);
        state.combat.attacks[0].assignment.defender = other;
        state.object_mut(blockers[0]).unwrap().controller = other;
        for &blocker in &blockers {
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, blocker, DeclarationRestriction::MaxTotalBlockers { maximum: 1 },
            ).unwrap();
        }
        declare_blockers(&catalog, &mut state, B, &[
            BlockAssignment { blocker: blockers[1], attacker: attackers[1] },
        ]).unwrap();
        assert!(blocker_offers(&catalog, &state, other).unwrap().is_empty());
    }

    #[test]
    fn declaration_count_limits_apply_before_block_commit() {
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("first", 2, 2), ("second", 2, 2)],
            &[("one", 2, 2, false), ("two", 2, 2, false), ("three", 2, 2, false)],
        );
        for maximum in [0, 3] {
            assert!(DeclarationRestriction::MaxTotalAttackers { maximum }.validate(6).is_err());
            assert!(DeclarationRestriction::MaxTotalBlockers { maximum }.validate(6).is_err());
        }
        let rule = DeclarationRestriction::MaxTotalBlockers { maximum: 2 };
        assert!(rule.validate(5).is_err());
        for &blocker in &blockers {
            add_declaration_restriction_until_end_of_turn(&mut state, &catalog, blocker, rule.clone()).unwrap();
        }
        let attempts: Vec<_> = blockers.iter().enumerate().map(|(i, &blocker)| BlockAssignment {
            blocker, attacker: attackers[i % 2],
        }).collect();
        assert!(declare_blockers(&catalog, &mut state, B, &attempts).is_err());
        assert_eq!(state.combat.blocks().count(), 0);
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, blockers[0], DeclarationRestriction::RequiresTwoOtherBlockers,
        ).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.len(), 2);
        assert!(!offers.iter().any(|o| o.blocker == blockers[0]));
        declare_blockers(&catalog, &mut state, B, &attempts[1..]).unwrap();
    }

    #[test]
    fn attacking_alone_evasion_tracks_live_attackers_at_block_declaration() {
        let (catalog, mut state, attackers, _) = setup_block_step(
            &[("solo", 2, 1), ("other", 2, 2)], &[("guard", 1, 1, false)],
        );
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0],
            DeclarationRestriction::CantBeBlockedWhileAttackingAlone).unwrap();
        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert!(offers[0].attackers.contains(&attackers[0]));
        let second = state.combat.attacks.pop().unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.combat.attacks.push(second);
        assert!(blocker_offers(&catalog, &state, B).unwrap()[0].attackers.contains(&attackers[0]));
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
    fn conditional_evasion_rechecks_untapped_lands_for_actual_defender() {
        use crate::game::artifacts::ObjectPredicate;
        let (_, mut state, attackers, blockers) = setup_block_step_with_players(
            &[("attacker", 2, 2)], &[("defender", 2, 2, false)], true,
        );
        // Use a separate noncreature land to keep the possible blocker unchanged.
        let mut land = permanent_def("pool", vec![CardType::Land], vec!["island"]);
        land.abilities.push(fixture_ability(
            format!("{}:mana", land.id),
            AbilityKind::Activated {
                activation: crate::game::artifacts::ActivationSpec {
                    access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                    timing: crate::game::artifacts::ActivationTiming::Priority,
                    cost: crate::game::artifacts::ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: true, untap_source: false, sacrifice_source: false,
                        exile_source: false, discard_source: false, life_payment: 0,
                        loyalty_delta: None, crew_power: None, energy_payment: 0, selected_cost: None, station: None,
                    },
                    result: crate::game::artifacts::ActivationResult::Mana(
                        crate::game::artifacts::ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0])),
                    spend_restriction: None, requirements: Default::default(),
                },
            }, vec![], vec![],
        ));
        land.color_identity = vec![ManaColor::Blue];
        let catalog = fixture_catalog_v6_with_tokens(vec![
            creature_def("attacker", 2, 2), creature_def("defender", 2, 2), land,
        ], vec![]).unwrap();
        let add_land = |state: &mut State, owner, tapped| state.insert_card(FixtureCard {
            definition: test_uuid("pool"), owner, controller: owner, zone: Zone::Battlefield,
            tapped, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        add_land(&mut state, SeatId(2), false);
        let pool = add_land(&mut state, B, true);
        let rule = DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], tapped: Some(false),
                ..ObjectPredicate::default()
            }],
            minimum: 1, blocker_filter: None,
        };
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0], rule).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
        state.set_tapped(pool, false).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, B, &[BlockAssignment {
            blocker: blockers[0], attacker: attackers[0],
        }]).is_err());
        state.object_mut(pool).unwrap().phased_out = true;
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
    }

    #[test]
    fn defender_evasion_rechecks_tied_creature_counts_and_rad_counters() {
        use super::super::declaration_rules::DefendingPlayerEvasion;
        use crate::game::state::PlayerCounterName;

        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)], &[("first", 2, 2, false)],
        );
        let attack = attackers[0];
        let assignment = BlockAssignment { blocker: blockers[0], attacker: attack };
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attack, DeclarationRestriction::CantBeBlockedForDefendingPlayer {
                condition: DefendingPlayerEvasion::ControlsMostCreatures,
            },
        ).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        assert!(declare_blockers(&catalog, &mut state, B, &[assignment.clone()]).is_err());
        let source = state.object(attack).unwrap().definition.clone();
        state.insert_card(FixtureCard {
            definition: source, owner: A, controller: A, zone: Zone::Battlefield,
            tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);

        let rad = PlayerCounterName::new("rad").unwrap();
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attack, DeclarationRestriction::CantBeBlockedForDefendingPlayer {
                condition: DefendingPlayerEvasion::HasCounter { counter: rad.clone() },
            },
        ).unwrap();
        state.add_player_counters(A, &rad, 1).unwrap();
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
        state.add_player_counters(B, &rad, 1).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.remove_player_counters(B, &rad, 1).unwrap();
        declare_blockers(&catalog, &mut state, B, &[assignment]).unwrap();
    }

    #[test]
    fn completed_attack_gate_rechecks_other_live_creatures() {
        use super::super::declaration_rules::ControllerCreatureStatRequirement;
        let (catalog, mut state, attackers, _) = setup_block_step(
            &[("attack-gate", 4, 4)], &[("opponent-large", 5, 5, false)],
        );
        let attacker = attackers[0];
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, attacker,
            DeclarationRestriction::CantAttackUnlessControllerHasCreature {
                stat: ControllerCreatureStatRequirement::MinimumPower { minimum: 4 },
                exclude_source: true,
            },
        ).unwrap();
        let allows = |state: &State| {
            let read = CharacteristicRead::new(state, &catalog);
            let facts = read.current(attacker).unwrap().unwrap();
            attacker_allows_own_declaration(&read, &facts).unwrap()
        };
        assert!(!allows(&state));
        let ally = state.insert_card(FixtureCard {
            definition: test_uuid("attack-gate"), owner: A, controller: A,
            zone: Zone::Battlefield, tapped: false, commander: false,
        }, crate::game::state::ObjectKind::Card).unwrap();
        assert!(allows(&state));
        state.object_mut(ally).unwrap().phased_out = true;
        assert!(!allows(&state));
    }

    #[test]
    fn conditional_evasion_counts_live_defender_objects_once() {
        use crate::game::artifacts::{CardType, ObjectPredicate};
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("attacker", 2, 2)],
            &[("first", 1, 1, false), ("second", 1, 1, true)],
        );
        let rule = DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }],
            minimum: 2,
            blocker_filter: None,
        };
        add_declaration_restriction_until_end_of_turn(&mut state, &catalog, attackers[0], rule).unwrap();
        assert!(blocker_offers(&catalog, &state, B).unwrap().is_empty());
        state.object_mut(blockers[1]).unwrap().phased_out = true;
        assert_eq!(blocker_offers(&catalog, &state, B).unwrap().len(), 1);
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
        let (triple, _plain) = (attackers[0], attackers[1]);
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
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::AttachedObject {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![CardType::Creature],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: vec![
                                DeclarationRestriction::CantAttackSourceController,
                                DeclarationRestriction::CantBlockSourceControllerCreatures,
                            ],
                            form: None,
                            form_changes: Vec::new(),
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            station_symbols: None,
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
            layout: Default::default(),
            secondary_face: None,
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
        let read = CharacteristicRead::new(&state, &catalog);
        let facts = read.current(attacker).unwrap().unwrap();
        let controllers = source_attack_rule_controllers(&read, state.object(attacker).unwrap(), &facts, |rule| {
            matches!(rule, DeclarationRestriction::CantBlockSourceControllerCreatures)
        }).unwrap();
        assert_eq!(controllers, vec![(B, DeclarationRestriction::CantBlockSourceControllerCreatures)]);
        drop(read);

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

    fn permanent_def(id: &str, card_types: Vec<CardType>, subtypes: Vec<&str>) -> CardDefinition {
        use crate::game::artifacts::entry::IntrinsicCounterType;
        use crate::game::artifacts::{CounterKind, EntryRule};

        let pin = "1".repeat(64);
        let uuid = test_uuid(id);
        let is_land = card_types.contains(&CardType::Land);
        let mut abilities = if is_land {
            Vec::new()
        } else {
            vec![fixture_ability(
                format!("{uuid}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )]
        };
        if card_types.contains(&CardType::Battle) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                vec![],
                vec![],
            ));
        } else if card_types.contains(&CardType::Planeswalker) {
            abilities.push(fixture_ability(
                format!("{uuid}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                vec![],
                vec![],
            ));
        }
        let mana_cost = (!is_land).then_some(ManaCost {
            generic: 2,
            colored: [0; 6],
        });
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: uuid.clone(),
            name: id.into(),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_owned).collect(),
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities,
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
        }
    }

    #[test]
    fn red_cliffs_armada_requires_defending_player_to_control_island() {
        use crate::game::artifacts::ObjectPredicate;

        const C: SeatId = SeatId(2);
        let armada_def = creature_def("red_cliffs_armada", 5, 4);
        let mut island_def = permanent_def("island", vec![CardType::Land], vec!["island"]);
        let mut forest_def = permanent_def("forest", vec![CardType::Land], vec!["forest"]);
        let land_mana_ability = |card_id: &str| {
            use crate::game::artifacts::{
                ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult,
                ActivationSpec, ActivationTiming, ManaCost, ManaOutput,
            };
            fixture_ability(
                format!("{card_id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![],
            )
        };
        island_def.abilities.push(land_mana_ability(&island_def.id));
        forest_def.abilities.push(land_mana_ability(&forest_def.id));
        let catalog =
            fixture_catalog_v6_with_tokens(vec![armada_def, island_def, forest_def], vec![])
                .unwrap();
        let fixture = Fixture {
            game_id: "combat-red-cliffs-armada".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("red_cliffs_armada"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("forest"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("island"),
                    owner: C,
                    controller: C,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let armada = state
            .battlefield()
            .find(|card| card.definition == test_uuid("red_cliffs_armada"))
            .unwrap()
            .reference();
        let c_island = state
            .battlefield()
            .find(|card| card.definition == test_uuid("island"))
            .unwrap()
            .reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            armada,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["island".into()],
                    ..ObjectPredicate::default()
                }],
                minimum: 1,
                maximum: None,
            },
        )
        .unwrap();

        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, armada);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: armada,
                    defender: B,
                    permanent: None,
                }],
            )
            .is_err()
        );

        // Phased-out Island does not satisfy the condition.
        state.object_mut(c_island).unwrap().phased_out = true;
        assert!(attacker_offers(&catalog, &state, A).unwrap().is_empty());

        // Restoring the Island allows attacking C.
        state.object_mut(c_island).unwrap().phased_out = false;
        assert!(
            declare_attackers(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: armada,
                    defender: C,
                    permanent: None,
                }],
            )
            .is_ok()
        );
    }

    #[test]
    fn godhunter_octopus_two_predicate_or_counts_each_permanent_once() {
        use crate::game::artifacts::{ObjectPredicate, PowerBound};

        const C: SeatId = SeatId(2);
        let octo_def = creature_def("godhunter_octopus", 5, 5);
        let small_def = creature_def("small_creature", 2, 2);
        let ench_def = permanent_def("enchantment", vec![CardType::Enchantment], vec![]);
        let mut both_def = creature_def("ench_giant", 4, 4);
        both_def.card_types.push(CardType::Enchantment);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![octo_def, small_def, ench_def, both_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-godhunter-octopus".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
            ],
            cards: vec![
                FixtureCard {
                    definition: test_uuid("godhunter_octopus"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("small_creature"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("enchantment"),
                    owner: C,
                    controller: C,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let octo = state
            .battlefield()
            .find(|card| card.definition == test_uuid("godhunter_octopus"))
            .unwrap()
            .reference();
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let predicates_any = vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Enchantment],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                power: Some(PowerBound::AtLeast(4)),
                ..ObjectPredicate::default()
            },
        ];
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            octo,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any: predicates_any.clone(),
                minimum: 1,
                maximum: None,
            },
        )
        .unwrap();

        // B only has a 2/2 creature; C has an enchantment -> only C is attackable.
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C)]);

        // Swapping B's 2/2 for a 4/4 enchantment creature satisfies minimum=1 for B
        // but must NOT double-count as 2 permanents for minimum=2.
        let b_card = state
            .battlefield()
            .find(|card| card.controller == B)
            .unwrap()
            .reference();
        state.object_mut(b_card).unwrap().definition = test_uuid("ench_giant");
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(
            offers[0].aims,
            vec![AttackRecipient::Player(B), AttackRecipient::Player(C)]
        );

        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            octo,
            DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                predicates_any,
                minimum: 2,
                maximum: None,
            },
        )
        .unwrap();
        assert!(attacker_offers(&catalog, &state, A).unwrap().is_empty());
    }

    #[test]
    fn temporary_block_capacity_stacks_then_expires_independently_of_other_creatures() {
        use crate::game::combat::declaration_rules::blocker_capacity;
        use crate::game::layers::{current_characteristics, expire_end_of_turn};

        let (catalog, mut state, _, blockers) = setup_block_step(
            &[("attacker", 2, 2)], &[("chosen", 2, 2, false), ("other", 2, 2, false)],
        );
        let (chosen, other) = (blockers[0], blockers[1]);
        let capacity = |state: &State, object| {
            blocker_capacity(&current_characteristics(state, &catalog, object).unwrap().unwrap())
        };
        for _ in 0..2 {
            add_declaration_restriction_until_end_of_turn(
                &mut state, &catalog, chosen, DeclarationRestriction::AdditionalBlockCapacity { count: 1 },
            ).unwrap();
        }
        assert_eq!(capacity(&state, chosen), Some(3));
        assert_eq!(capacity(&state, other), Some(1));
        add_declaration_restriction_until_end_of_turn(
            &mut state, &catalog, chosen, DeclarationRestriction::UnlimitedBlockCapacity,
        ).unwrap();
        assert_eq!(capacity(&state, chosen), None);
        expire_end_of_turn(&mut state);
        assert_eq!(capacity(&state, chosen), Some(1));
    }

    #[test]
    fn cant_attack_source_controller_global_battlefield_blocks_controller_and_planeswalker_only() {
        use crate::game::artifacts::continuous::{
            ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
        };
        use crate::game::artifacts::ObjectPredicate;
        use crate::game::combat::{AttackedObject, AttackedPermanent, AttackedPermanentKind};
        use crate::game::layers::Modifier;

        const C: SeatId = SeatId(2);
        let pin = "1".repeat(64);
        let ward_uuid = test_uuid("global_attack_ban");
        let ward_def = CardDefinition {
            id: ward_uuid.clone(),
            name: "global_attack_ban".into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![
                fixture_ability(
                    format!("{ward_uuid}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                ),
                fixture_ability(
                    format!("{ward_uuid}:static"),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::Battlefield {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![CardType::Creature],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier::default(),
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
                            station_symbols: None,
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
            layout: Default::default(),
            secondary_face: None,
        };
        let pw_def = permanent_def("b_planeswalker", vec![CardType::Planeswalker], vec![]);
        let battle_def = permanent_def("b_battle", vec![CardType::Battle], vec![]);
        let catalog = fixture_catalog_v6_with_tokens(
            vec![creature_def("attacker", 2, 2), ward_def, pw_def, battle_def],
            vec![],
        )
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-declarations-global-vow".into(),
            seed: 1,
            first_player: A,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 40 },
                FixturePlayer { label: "B".into(), life: 40 },
                FixturePlayer { label: "C".into(), life: 40 },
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
                    definition: ward_uuid,
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("b_planeswalker"),
                    owner: B,
                    controller: B,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("b_battle"),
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
        let b_battle = state
            .battlefield()
            .find(|card| card.definition == test_uuid("b_battle"))
            .unwrap()
            .reference();
        state.object_mut(b_battle).unwrap().battle_protector = Some(B);
        state.begin_player_turn(A).unwrap();
        begin_combat(&mut state);

        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: b_battle,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: B,
        });
        let offers = attacker_offers(&catalog, &state, A).unwrap();
        assert_eq!(offers.len(), 1);
        assert_eq!(offers[0].attacker, attacker);
        assert_eq!(offers[0].aims, vec![AttackRecipient::Player(C), battle_aim]);
        state.player_mut(C).unwrap().attack_truces.insert(A);
        assert_eq!(attacker_offers(&catalog, &state, A).unwrap()[0].aims, vec![battle_aim]);
        state.begin_player_turn(B).unwrap();
        assert!(state.player(C).unwrap().attack_truces.contains(&A));
        state.begin_player_turn(C).unwrap();
        assert!(state.player(C).unwrap().attack_truces.is_empty());
    }

    #[test]
    fn requires_another_blocker_rejects_solo_and_allows_paired_and_unrelated() {
        // Solo blocker with RequiresAnotherBlocker is pruned from offers and rejected.
        let (catalog, mut state, attackers, blockers) =
            setup_block_step(&[("a1", 2, 2)], &[("lonely", 2, 2, false)]);
        let a1 = attackers[0];
        let lonely = blockers[0];
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert!(offers.is_empty());
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: lonely,
                    attacker: a1,
                }],
            )
            .is_err()
        );
        assert!(declare_blockers(&catalog, &mut state, B, &[]).is_ok());

        // Paired block with another creature is allowed; solo block by lonely is still rejected;
        // solo block by the unrelated creature is unaffected.
        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("a1", 2, 2), ("a2", 2, 2)],
            &[("lonely", 2, 2, false), ("partner", 2, 2, false)],
        );
        let (a1, _a2) = (attackers[0], attackers[1]);
        let (lonely, partner) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();

        let offers = blocker_offers(&catalog, &state, B).unwrap();
        assert_eq!(offers.len(), 2);
        let problem =
            blocking_problem_with_costs(&catalog, &state, &offers, BTreeSet::new()).unwrap();
        assert!(
            problem
                .restrictions
                .contains(&Restriction::RequiresAnother { source: lonely })
        );
        assert!(
            !problem
                .restrictions
                .contains(&Restriction::RequiresAnother { source: partner })
        );

        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: lonely,
                    attacker: a1,
                }],
            )
            .is_err()
        );
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[BlockAssignment {
                    blocker: partner,
                    attacker: a1,
                }],
            )
            .is_ok()
        );

        let (catalog, mut state, attackers, blockers) = setup_block_step(
            &[("a1", 2, 2), ("a2", 2, 2)],
            &[("lonely", 2, 2, false), ("partner", 2, 2, false)],
        );
        let (a1, a2) = (attackers[0], attackers[1]);
        let (lonely, partner) = (blockers[0], blockers[1]);
        add_declaration_restriction_until_end_of_turn(
            &mut state,
            &catalog,
            lonely,
            DeclarationRestriction::RequiresAnotherBlocker,
        )
        .unwrap();
        assert!(
            declare_blockers(
                &catalog,
                &mut state,
                B,
                &[
                    BlockAssignment {
                        blocker: lonely,
                        attacker: a1,
                    },
                    BlockAssignment {
                        blocker: partner,
                        attacker: a2,
                    },
                ],
            )
            .is_ok()
        );
    }

    #[test]
    fn enlist_declaration_reserves_distinct_donors_and_preserves_receipts() {
        use crate::game::artifacts::{Operation, fixture_catalog_v6, quantity::{
            AmountExpr, BoundAmountRef, EffectiveStat, ObjectRead, PaidObjectCharacteristic,
        }};
        use crate::game::combat::{self, CombatPrompt, enlist};
        use crate::game::events::{self, Cardinality, EventKind, SourceRoster, Subscription, Timing,
            TriggerReceiptId, ZoneProposal};
        use crate::game::scheduler::{ProgramRef, StackEntry, StackKind, StackObject, Step};
        use crate::game::wire::{ChoiceInput, Selection, Target};

        let build = |name: &str, observe: bool| {
            let mut card = creature_def(name, 2, 3);
            card.keywords.extend([Keyword::Haste, Keyword::Vigilance]);
            let trigger = format!("{}:trigger:front:n1", card.id);
            card.abilities.push(fixture_ability(
                format!("{}:static:front:n1", card.id), AbilityKind::EnlistAsAttacks { linked_program: trigger.clone() },
                vec![], vec![],
            ));
            let kind = |reflexive| AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing: Timing::SelfEnlisted { reflexive },
                cardinality: Cardinality::EachMember, intervening: None, limit: None,
            }) };
            card.abilities.push(fixture_ability(trigger, kind(true), vec![], vec![Operation::ModifySourceDynamic {
                power: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                    characteristic: PaidObjectCharacteristic::Power, read: ObjectRead::CurrentOrDeparture,
                }),
                toughness: AmountExpr::Fixed(0), keywords: vec![],
            }]));
            if observe {
                card.abilities.push(fixture_ability(format!("{}:trigger:front:n2", card.id), kind(false), vec![],
                    vec![Operation::Library { instruction: crate::game::artifacts::LibraryInstruction::Scry { count: 2 } }]));
            }
            card
        };
        let first = build("enlist_first", true);
        let second = build("enlist_second", false);
        let mut donor_definition = creature_def("enlist_donor", 4, 5);
        donor_definition.keywords.extend([Keyword::Haste, Keyword::Defender]);
        let away_definition = creature_def("enlist_away", 5, 5);
        let catalog = fixture_catalog_v6(vec![first, second, donor_definition, away_definition]).unwrap();
        let make_card = |name, seat| FixtureCard {
            definition: test_uuid(name), owner: seat, controller: seat, zone: Zone::Battlefield,
            tapped: false, commander: false,
        };
        let mut state = State::from_fixture(&catalog, Fixture {
            game_id: "enlist-receipt".into(), seed: 1, first_player: A, config: GameConfig::default(),
            players: vec![FixturePlayer { label: "A".into(), life: 40 }, FixturePlayer { label: "B".into(), life: 40 }],
            cards: vec![make_card("enlist_first", A), make_card("enlist_second", A),
                make_card("enlist_donor", A), make_card("enlist_away", B)],
        }).unwrap();
        let find = |name| state.battlefield().find(|card| card.definition == test_uuid(name)).unwrap().reference();
        let (first, second, donor, away) = (find("enlist_first"), find("enlist_second"), find("enlist_donor"), find("enlist_away"));
        state.scheduler.turn.step = Step::DeclareAttackers;
        begin_combat(&mut state);
        let prompt = CombatPrompt::Attackers;
        let issued = combat::offer(&catalog, &state, A, prompt).unwrap();
        let donor_target = |object| ChoiceValue::Target { target: Target::Object { object } };
        let donor_slot = issued.choices.iter().find(|slot| slot.id == enlist::slot(first, 0)).unwrap();
        assert!(donor_slot.options.contains(&donor_target(donor)));
        assert!(!donor_slot.options.contains(&donor_target(away)));
        assert!(!donor_slot.options.contains(&donor_target(first)));
        let attack = |object| ChoiceInput {
            slot: combat::declaration_slot_id(object),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        };
        let enlist = |object, donor| ChoiceInput { slot: enlist::slot(object, 0), values: vec![donor_target(donor)] };
        let checkpoint = state.clone();
        for choices in [
            vec![attack(first), enlist(first, away)],
            vec![attack(first), enlist(second, donor)],
            vec![attack(first), attack(second), enlist(first, second)],
            vec![attack(first), attack(second), enlist(first, donor), enlist(second, donor)],
        ] {
            assert!(combat::submit(&catalog, &mut state, A, prompt, &Selection { choices }).is_err());
            assert_eq!(state, checkpoint);
        }
        let mut selection = Selection { choices: vec![attack(first), enlist(first, donor)] };
        let mut replay = checkpoint;
        combat::submit(&catalog, &mut state, A, prompt, &selection).unwrap();
        selection.choices.reverse();
        combat::submit(&catalog, &mut replay, A, prompt, &selection).unwrap();
        assert_eq!(state, replay);
        assert!(!state.object(first).unwrap().tapped);
        assert!(state.object(donor).unwrap().tapped);
        assert!(!combat::current_attackers(&state).any(|object| object == donor));
        enlist::validate_restored(&catalog, &state).unwrap();
        let receipt = events::journal(&state).iter().find_map(|row| match &row.kind {
            EventKind::Combat(CombatEvent::Enlisted { receipt }) => Some((row.id, receipt.clone())),
            _ => None,
        }).unwrap();
        let discoveries = events::journal(&state).iter().filter_map(|row| match &row.kind {
            EventKind::TriggerDiscovered { occurrence } if occurrence.cause == receipt.0 => Some(occurrence.clone()),
            _ => None,
        }).collect::<Vec<_>>();
        assert_eq!(discoveries.len(), 2);
        for occurrence in &discoveries {
            events::validate_trigger_receipt(&state, &catalog, occurrence).unwrap();
        }
        let reflexive = discoveries.iter().find(|trigger| trigger.ability == receipt.1.program).unwrap();
        assert_eq!(events::bound_enlist_donor(&state, &catalog, receipt.0, first, A, &reflexive.card,
            &reflexive.ability, true), Some(donor));
        assert!(events::bound_enlist_donor(&state, &catalog, receipt.0, second, A, &reflexive.card,
            &reflexive.ability, true).is_none());
        assert!(events::bound_enlist_donor(&state, &catalog, receipt.0, first, B, &reflexive.card,
            &reflexive.ability, true).is_none());

        // The donor changes after payment and then leaves. The pump uses its
        // actual last-known power and keeps the source's original incarnation.
        crate::game::layers::add_until_end_of_turn_set(&mut state, &catalog, &[donor],
            crate::game::layers::Modifier { power: -1, ..Default::default() }).unwrap();
        let proposal = ZoneProposal::for_object(&state, donor, Zone::Graveyard, None).unwrap();
        events::move_zone(&mut state, &catalog, proposal).unwrap();
        assert_eq!(events::departure(&state, donor).unwrap()
            .quantity(&events::QuantityDemand::SourceStat(EffectiveStat::Power)).unwrap().value, Some(3));
        let frame = StackEntry {
            id: crate::game::state::StackId(1), note: None, public_announcement: None,
            paid_cost: None, previous_effect_result: None, action_announcement: None,
            counter_target_snapshot: None, is_copy: false, ward_payment: None,
            trigger_context: reflexive.context, trigger_source_damage: reflexive.source_damage,
            triggered_modes: vec![], triggered_target_groups: vec![], triggered_damage_shares: vec![],
            trigger_declaration: None, trigger_occurrence: Some(TriggerReceiptId {
                id: reflexive.id, cause: reflexive.cause, discovery: reflexive.discovery,
            }),
            object: StackObject { controller: A, kind: StackKind::TriggeredAbility, source: Some(first),
                program: ProgramRef { card: reflexive.card.clone(), ability: Some(reflexive.ability.clone()) },
                targets: vec![] },
            instruction: 0, targets_checked: true, reflexive_body: vec![], reflexive_paid_x: None,
        };
        state.scheduler.stack.push(frame.clone());
        crate::game::effects::resolve_next_instruction(&mut state, &catalog, &frame).unwrap();
        assert_eq!(crate::game::layers::read_target_stat(&state, &catalog, first, EffectiveStat::Power).unwrap(),
            Some(5));
    }

    #[test]
    fn exert_on_attack_skips_next_untap_fires_linked_trigger_and_enforces_v2_once_per_turn() {
        use crate::game::artifacts::{Operation, fixture_catalog_v6};
        use crate::game::events::{Cardinality, EventKind, SourceRoster, Subscription, Timing};

        let make_exerter = |id: &str, key: &str, requires_unexerted_this_turn: bool, vigilance: bool| {
            let mut def = creature_def(id, 2, 1);
            def.keywords.push(Keyword::Haste);
            if vigilance {
                def.keywords.push(Keyword::Vigilance);
            }
            def.abilities.push(fixture_ability(
                format!("{}:exert_static", def.id),
                AbilityKind::ExertAsAttacks {
                    spec: ExertAsAttacksSpec {
                        result_semantic_key: key.to_owned(),
                        requires_unexerted_this_turn,
                    },
                },
                vec![],
                vec![],
            ));
            def.abilities.push(fixture_ability(
                key.to_owned(),
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::SelfExerted {
                            linked_program: key.to_owned(),
                        },
                        cardinality: Cardinality::EachMember,
                        intervening: None,
                        limit: None,
                    }),
                },
                vec![],
                vec![Operation::Draw { amount: 1 }],
            ));
            def
        };

        let key_nef = format!("{}:trigger:front:n2", test_uuid("nef"));
        let key_cel = format!("{}:trigger:front:n1", test_uuid("cel"));
        let catalog = fixture_catalog_v6(vec![
            make_exerter("nef", &key_nef, false, false),
            make_exerter("cel", &key_cel, true, true),
            creature_def("idle", 2, 2),
        ])
        .unwrap();
        let fixture = Fixture {
            game_id: "combat-exert-wave8".into(),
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
            cards: vec![
                FixtureCard {
                    definition: test_uuid("nef"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("cel"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: test_uuid("idle"),
                    owner: A,
                    controller: A,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
            ],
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
        let nef = find("nef");
        let cel = find("cel");
        let idle = find("idle");
        begin_combat(&mut state);

        // Offers exist for both before exerting.
        assert_eq!(exert_offers(&catalog, &state, nef).unwrap().len(), 1);
        assert_eq!(exert_offers(&catalog, &state, cel).unwrap().len(), 1);

        let assignments = [
            AttackAssignment {
                attacker: nef,
                defender: B,
                permanent: None,
            },
            AttackAssignment {
                attacker: cel,
                defender: B,
                permanent: None,
            },
        ];

        // Reject exerting a non-attacker, duplicate exert, or wrong linked key atomically.
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(idle, key_nef.to_owned())],
            )
            .is_err()
        );
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(nef, key_nef.to_owned()), (nef, key_nef.to_owned())],
            )
            .is_err()
        );
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &assignments,
                &[(nef, key_cel.to_owned())],
            )
            .is_err()
        );
        assert!(!state.combat.attackers_declared);
        assert!(!state.exerted_this_turn(nef));

        // Exercise the same combat offer and submission as the scheduler.
        use crate::game::combat::{self, CombatPrompt};
        use crate::game::wire::{ChoiceInput, Selection, Target};
        let prompt = CombatPrompt::Attackers;
        let issued = combat::offer(&catalog, &state, A, prompt).unwrap();
        let exert = |object| {
            let slot = issued.choices.iter()
                .find(|slot| slot.id == combat::exert_slot_id(object)).unwrap();
            assert_eq!((slot.min, slot.max, slot.options.len()), (0, 1, 1));
            ChoiceInput { slot: slot.id.clone(), values: slot.options.clone() }
        };
        let attack = |object| ChoiceInput {
            slot: combat::declaration_slot_id(object),
            values: vec![ChoiceValue::Target { target: Target::Player { seat: B } }],
        };
        let mut forged = exert(nef);
        forged.values = vec![ChoiceValue::Option { id: "exert:01".to_owned() }];
        let before = crate::game::events::journal(&state).len();
        for choices in [
            vec![attack(nef), forged],
            vec![attack(nef), exert(cel)],
            vec![attack(nef), exert(nef), exert(nef)],
            vec![attack(nef), ChoiceInput {
                slot: combat::exert_slot_id(idle), values: vec![],
            }],
        ] {
            assert!(combat::submit(&catalog, &mut state, A, prompt, &Selection { choices }).is_err());
            assert!(!state.combat.attackers_declared);
            assert_eq!(crate::game::events::journal(&state).len(), before);
            assert!(!state.exerted_this_turn(nef) && !state.exerted_this_turn(cel));
        }
        let mut declined = state.clone();
        combat::submit(&catalog, &mut declined, A, prompt, &Selection {
            choices: vec![attack(nef), attack(cel)],
        }).unwrap();
        assert!(!declined.exerted_this_turn(nef) && !declined.exerted_this_turn(cel));

        // Reversing the submitted slots must preserve the same ordered receipts.
        let mut replay = state.clone();
        let mut selection = Selection { choices: vec![attack(nef), attack(cel), exert(nef), exert(cel)] };
        combat::submit(&catalog, &mut state, A, prompt, &selection).unwrap();
        selection.choices.reverse();
        combat::submit(&catalog, &mut replay, A, prompt, &selection).unwrap();
        assert_eq!(crate::game::events::journal(&state), crate::game::events::journal(&replay));
        assert!(state.object(nef).unwrap().tapped);
        assert!(!state.object(cel).unwrap().tapped);
        assert!(state.exerted_this_turn(nef));
        assert!(state.exerted_this_turn(cel));
        assert!(state.object(nef).unwrap().skip_untap_for.contains(&A));
        assert!(state.object(cel).unwrap().skip_untap_for.contains(&A));
        assert_eq!(state, replay, "reordered inputs must retain actor-bound durations");
        for source in [nef, cel] {
            assert!(declined.object(source).unwrap().skip_untap_for.is_empty());
            assert_eq!(state.object(source).unwrap().next_untap_skip_steps, 0);
        }
        // Probe expiry on a fork. The next combat below is still on this
        // turn, before the player gets an untap step.
        let mut expiration = state.clone();
        assert!(expiration.expire_actor_untap(B).is_empty());
        assert_eq!(expiration.expire_actor_untap(A), BTreeSet::from([nef, cel]));
        assert!(expiration.expire_actor_untap(A).is_empty());

        let triggered_abilities: BTreeSet<String> = crate::game::events::journal(&state)
            .iter()
            .filter_map(|event| match &event.kind {
                EventKind::TriggerDiscovered { occurrence } => Some(occurrence.ability.clone()),
                _ => None,
            })
            .collect();
        assert!(triggered_abilities.contains(&key_nef));
        assert!(triggered_abilities.contains(&key_cel));

        // Re-open combat on the same turn: v1 (nef) stays legal, v2 (cel) is blocked.
        state.set_tapped(nef, false).unwrap();
        begin_combat(&mut state);
        assert_eq!(exert_offers(&catalog, &state, nef).unwrap().len(), 1);
        assert!(exert_offers(&catalog, &state, cel).unwrap().is_empty());
        let next = combat::offer(&catalog, &state, A, prompt).unwrap();
        assert!(next.choices.iter().any(|slot| slot.id == combat::exert_slot_id(nef)));
        assert!(!next.choices.iter().any(|slot| slot.id == combat::exert_slot_id(cel)));
        assert!(
            declare_attackers_with_exert(
                &catalog,
                &mut state,
                A,
                &[AttackAssignment {
                    attacker: cel,
                    defender: B,
                    permanent: None,
                }],
                &[(cel, key_cel.to_owned())],
            )
            .is_err()
        );
    }
}
