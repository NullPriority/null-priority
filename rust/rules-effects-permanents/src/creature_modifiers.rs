//! Closed stat changes backed by the resolving target or controller cohort.

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::artifacts::instruction::{CreatureCohortModifierPlan, CreatureModifierPlan, CreatureSubtypeSet, DeathExileScope};
use crate::artifacts::{CardType, Catalog, ControllerRelation, CounterKind, Keyword, ObjectPredicate, quantity::AmountExpr};
use crate::combat::declaration_rules::DeclarationRestriction;
use crate::compat::CharacteristicFactsAccessExt as _;
use crate::events::{DamageModifierEffect, DamageScope, DamageTarget, NewDamageModifier, PreventionAmount};
use crate::host::{CounterDirection, EffectsPermanentsHost, LayerDuration, MatchContext, Modifier, ResolvedCounterLeg};
use crate::scheduler::StackEntry;
use crate::state::{State, Zone};
use crate::wire::{Error, Target};

pub fn set_controller_base_to_x(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, all_creature_types: bool) -> Result<bool, Error> {
    let value = host.signed_amount(state, catalog, entry, amount)?;
    let pred = ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController, types_all: vec![CardType::Creature], ..Default::default() };
    let recipients = host.select_battlefield(state, catalog, &pred, MatchContext { controller: entry.object.controller, source: entry.object.source })?;
    for object in &recipients {
        host.set_source_characteristics_for_duration(state, catalog, *object, Some(value), Some(value), None, None, None, Vec::new(), false, false, false, LayerDuration::UntilEndOfTurn)?;
    }
    if all_creature_types { host.add_creature_subtype_set_until_end_of_turn(state, catalog, &recipients, CreatureSubtypeSet::All, None)?; }
    Ok(!recipients.is_empty())
}

pub fn apply_target(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: &CreatureModifierPlan) -> Result<EffectProgress, Error> {
    let Some(target) = host.legal_bound_object(state, catalog, entry, 0)? else { return Ok(completed(false)); };
    let actor = entry.object.controller;
    let Some(facts) = host.current_characteristics(state, catalog, target)? else { return Ok(completed(false)); };
    let count_matching = |pred: &dyn Fn(&crate::layers::CharacteristicFacts) -> bool| -> Result<i32, Error> {
        let mut count = 0i32;
        for &id in state.objects_in(actor, Zone::Graveyard) {
            let card = state.card(id).ok_or_else(|| invalid_state("graveyard count lost its object"))?;
            if host.current_characteristics(state, catalog, card.reference())?.is_some_and(|f| pred(&f)) {
                count = count.checked_add(1).ok_or_else(|| invalid_state("graveyard count exceeds stat range"))?;
            }
        }
        Ok(count)
    };
    let stats = |n| Modifier { power: n, toughness: n, ..Modifier::default() };
    let flying = |n| Modifier { power: n, toughness: n, keywords: vec![Keyword::Flying], ..Modifier::default() };
    let modifier = match plan {
        CreatureModifierPlan::TrampleAndMustBeBlocked => Modifier { power: 7, toughness: 7, keywords: vec![Keyword::Trample], ..Modifier::default() },
        CreatureModifierPlan::FlyingAndSpiderLife => flying(2),
        CreatureModifierPlan::GrowAndDrawIfToxic => stats(2),
        CreatureModifierPlan::CombatGrowthIfToxic => stats(if facts.toxic_value > 0 { 2 } else { 1 }),
        CreatureModifierPlan::FlyingAndAllSubtypesBaseFour => flying(0),
        CreatureModifierPlan::ShrinkByTargetControllerHand => stats(-i32::try_from(7usize.saturating_sub(state.objects_in(facts.controller, Zone::Hand).len())).unwrap_or(0)),
        CreatureModifierPlan::ShrinkAndExileOnDeath { amount } => stats(-i32::from(*amount)),
        CreatureModifierPlan::ShrinkByGraveyardCreaturesAndExileOnDeath => stats(-count_matching(&|f| f.has_type(CardType::Creature))?),
        CreatureModifierPlan::GrowBySameNameInGraveyard { name } => {
            let count = count_matching(&|f| f.name.eq_ignore_ascii_case(name))?;
            stats(count.checked_mul(2).and_then(|n| n.checked_add(3)).ok_or_else(|| invalid_state("named-card modifier exceeds stat range"))?)
        }
    };
    if modifier.is_valid() { host.add_until_end_of_turn(state, catalog, target, modifier)?; }
    match plan {
        CreatureModifierPlan::TrampleAndMustBeBlocked => { host.add_declaration_restriction_until_end_of_turn(state, catalog, target, DeclarationRestriction::MustBeBlockedIfAble)?; }
        CreatureModifierPlan::FlyingAndSpiderLife => {
            if host.current_characteristics(state, catalog, target)?.is_some_and(|f| f.all_creature_types || f.subtypes.iter().any(|n| n.eq_ignore_ascii_case("spider"))) {
                let source = host.source_facts(state, catalog, entry)?;
                host.apply_life_gain(state, catalog, actor, 2, source).map_err(|e| effect_error(entry, e))?;
            }
        }
        CreatureModifierPlan::GrowAndDrawIfToxic => if toxic_target(host, state, catalog, entry)? { return host.start_draws(state, catalog, entry, actor, 1); },
        CreatureModifierPlan::FlyingAndAllSubtypesBaseFour => {
            host.set_base_pt_until_end_of_turn(state, catalog, target, 4, 4)?;
            host.add_creature_subtype_set_until_end_of_turn(state, catalog, &[target], CreatureSubtypeSet::All, None)?;
        }
        CreatureModifierPlan::ShrinkAndExileOnDeath { .. } | CreatureModifierPlan::ShrinkByGraveyardCreaturesAndExileOnDeath => {
            let turn = state.turn_sequence();
            host.mark_death_exile(&mut state.death_exile_marks, target, DeathExileScope::TargetIncarnation, turn);
        }
        _ => {}
    }
    Ok(completed(true))
}

pub fn apply_cohort(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: CreatureCohortModifierPlan) -> Result<EffectProgress, Error> {
    let context = MatchContext { controller: entry.object.controller, source: entry.object.source };
    let creatures = host.select_battlefield(state, catalog, &ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController, types_all: vec![CardType::Creature], ..Default::default() }, context)?;
    let stats = |n| Modifier { power: n, toughness: n, ..Modifier::default() };
    let base = match plan { CreatureCohortModifierPlan::GrowAndMustBeBlocked => 3, CreatureCohortModifierPlan::GrowWithCitizenVigilance => 2, CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth => 0 };
    let changed = !creatures.is_empty();
    if changed && base != 0 { host.add_until_end_of_turn_set(state, catalog, &creatures, stats(base))?; }
    match plan {
        CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth => {
            if !changed { return Ok(completed(false)); }
            let grow = host.cast_during_own_main_phase(state, entry)?;
            host.add_until_end_of_turn_set(state, catalog, &creatures, Modifier { keywords: vec![Keyword::Indestructible], ..Modifier::default() })?;
            if grow {
                let legs = creatures.iter().map(|&object| ResolvedCounterLeg { object, counter: CounterKind::PlusOnePlusOne, amount: 1, direction: CounterDirection::Place, cause: super::cause(entry) }).collect();
                let prepared = host.prepare_resolved_counters_with_actor(state, legs, Some(entry.object.controller)).map_err(|e| effect_error(entry, e))?;
                host.commit_counters_with_catalog(state, catalog, prepared).map_err(|e| effect_error(entry, e))?;
                host.add_until_end_of_turn_set(state, catalog, &creatures, Modifier { keywords: vec![Keyword::Vigilance], ..Modifier::default() })?;
            }
            Ok(completed(true))
        }
        CreatureCohortModifierPlan::GrowAndMustBeBlocked => {
            for creature in creatures { host.add_declaration_restriction_until_end_of_turn(state, catalog, creature, DeclarationRestriction::MustBeBlockedIfAble)?; }
            Ok(completed(changed))
        }
        CreatureCohortModifierPlan::GrowWithCitizenVigilance => {
            let citizens = host.select_battlefield(state, catalog, &ObjectPredicate { zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController, subtypes_all: vec!["citizen".into()], ..Default::default() }, context)?;
            let more = !citizens.is_empty();
            if more { host.apply_citizen_bonus_until_end_of_turn(state, catalog, &citizens)?; }
            Ok(completed(changed || more))
        }
    }
}

pub fn toxic_target(host: &dyn EffectsPermanentsHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
    let Some(Target::Object { object }) = host.current_bound_target(state, entry, 0)? else { return Ok(false); };
    Ok(host.current_characteristics(state, catalog, object)?.is_some_and(|f| f.zone == Zone::Battlefield && f.toxic_value > 0))
}

pub fn protect_countered(host: &dyn EffectsPermanentsHost, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    let recipients: Vec<_> = state.battlefield().filter(|c| !c.phased_out && c.controller == actor && host.has_any_counter(state, c.reference())).map(|c| c.reference()).collect();
    if recipients.is_empty() { return Ok(completed(false)); }
    host.add_until_end_of_turn_set(state, catalog, &recipients, Modifier { keywords: vec![Keyword::Hexproof, Keyword::Indestructible], ..Modifier::default() })?;
    let expires_after_turn = Some(state.scheduler.turn.number);
    for target in recipients {
        host.register_damage_modifier(state, NewDamageModifier {
            scope: DamageScope::Target(DamageTarget::Object(target)),
            effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
            label: "Prevent all damage to this permanent this turn".into(), expires_after_turn,
            combat: None, application_group: None, source: None, scope_filter: None, aftermath_token: None,
        }).map_err(|e| effect_error(entry, e))?;
    }
    Ok(completed(true))
}
