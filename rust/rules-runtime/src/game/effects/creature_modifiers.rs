//! Closed stat changes backed by the resolving target or controller cohort.

use super::{EffectProgress, bindings, completed, effect_error, invalid_state};
use crate::game::artifacts::instruction::{
    CreatureCohortModifierPlan, CreatureModifierPlan, CreatureSubtypeSet, DeathExileScope,
};
use crate::game::artifacts::{CardType, Catalog, ControllerRelation, Keyword, ObjectPredicate};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::events;
use crate::game::layers::{self, CharacteristicRead, MatchContext, Modifier};
use crate::game::scheduler::StackEntry;
use crate::game::state::{State, Zone};
use crate::game::wire::Error;

pub(super) fn set_controller_base_to_x(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &crate::game::artifacts::quantity::AmountExpr,
    all_creature_types: bool,
) -> Result<bool, Error> {
    let value = super::amounts::signed_value(state, catalog, entry, amount)?;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let recipients = layers::select_battlefield(state, catalog, &predicate, MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    })?;
    for object in &recipients {
        layers::set_source_characteristics_for_duration(
            state, catalog, *object, Some(value), Some(value), None, None, None, Vec::new(),
            false, false, false, layers::Duration::UntilEndOfTurn,
        )?;
    }
    if all_creature_types {
        layers::add_creature_subtype_set_until_end_of_turn(
            state, catalog, &recipients, CreatureSubtypeSet::All, None,
        )?;
    }
    Ok(!recipients.is_empty())
}

pub(super) fn apply_target(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    plan: &CreatureModifierPlan,
) -> Result<EffectProgress, Error> {
    let Some(target) = bindings::legal_bound_object(state, catalog, entry, 0)? else {
        return Ok(completed(false));
    };
    let actor = entry.object.controller;
    let current = CharacteristicRead::new(state, catalog);
    let Some(facts) = current.current(target)? else {
        return Ok(completed(false));
    };
    let count_matching =
        |predicate: &dyn Fn(&layers::CharacteristicFacts) -> bool| -> Result<i32, Error> {
            let mut count = 0i32;
            for &id in state.objects_in(actor, Zone::Graveyard) {
                let card = state
                    .card(id)
                    .ok_or_else(|| invalid_state("graveyard count lost its object"))?;
                if current
                    .current(card.reference())?
                    .is_some_and(|facts| predicate(&facts))
                {
                    count = count
                        .checked_add(1)
                        .ok_or_else(|| invalid_state("graveyard count exceeds stat range"))?;
                }
            }
            Ok(count)
        };
    let stats = |n| Modifier {
        power: n,
        toughness: n,
        ..Modifier::default()
    };
    let flying = |n| Modifier {
        power: n,
        toughness: n,
        keywords: vec![Keyword::Flying],
        ..Modifier::default()
    };
    let modifier = match plan {
        CreatureModifierPlan::TrampleAndMustBeBlocked => Modifier {
            power: 7,
            toughness: 7,
            keywords: vec![Keyword::Trample],
            ..Modifier::default()
        },
        CreatureModifierPlan::FlyingAndSpiderLife => flying(2),
        CreatureModifierPlan::GrowAndDrawIfToxic => stats(2),
        CreatureModifierPlan::CombatGrowthIfToxic => stats(if facts.toxic_value > 0 { 2 } else { 1 }),
        CreatureModifierPlan::FlyingAndAllSubtypesBaseFour => flying(0),
        CreatureModifierPlan::ShrinkByTargetControllerHand => {
            let cards = state.objects_in(facts.controller, Zone::Hand).len();
            stats(-i32::try_from(7usize.saturating_sub(cards)).unwrap_or(0))
        }
        CreatureModifierPlan::ShrinkAndExileOnDeath { amount } => stats(-i32::from(*amount)),
        CreatureModifierPlan::ShrinkByGraveyardCreaturesAndExileOnDeath => {
            stats(-count_matching(&|facts| {
                facts.has_type(CardType::Creature)
            })?)
        }
        CreatureModifierPlan::GrowBySameNameInGraveyard { name } => {
            let count = count_matching(&|facts| facts.name.eq_ignore_ascii_case(name))?;
            let amount = count
                .checked_mul(2)
                .and_then(|n| n.checked_add(3))
                .ok_or_else(|| invalid_state("named-card modifier exceeds stat range"))?;
            stats(amount)
        }
    };
    if modifier.is_valid() {
        layers::add_until_end_of_turn(state, catalog, target, modifier)?;
    }
    match plan {
        CreatureModifierPlan::TrampleAndMustBeBlocked => {
            layers::add_declaration_restriction_until_end_of_turn(
                state,
                catalog,
                target,
                DeclarationRestriction::MustBeBlockedIfAble,
            )?;
        }
        CreatureModifierPlan::FlyingAndSpiderLife => {
            if layers::current_characteristics(state, catalog, target)?.is_some_and(|facts| {
                facts.all_creature_types
                    || facts
                        .subtypes
                        .iter()
                        .any(|name| name.eq_ignore_ascii_case("spider"))
            }) {
                let source = bindings::source_facts(state, catalog, entry)?;
                events::apply_life_gain(state, catalog, actor, 2, source)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        CreatureModifierPlan::GrowAndDrawIfToxic => {
            if toxic_target(state, catalog, entry)? {
                return super::draws::start(state, catalog, entry, actor, 1);
            }
        }
        CreatureModifierPlan::FlyingAndAllSubtypesBaseFour => {
            layers::set_base_pt_until_end_of_turn(state, catalog, target, 4, 4)?;
            layers::add_creature_subtype_set_until_end_of_turn(
                state,
                catalog,
                &[target],
                CreatureSubtypeSet::All,
                None,
            )?;
        }
        CreatureModifierPlan::ShrinkAndExileOnDeath { .. }
        | CreatureModifierPlan::ShrinkByGraveyardCreaturesAndExileOnDeath => {
            let turn = state.turn_sequence();
            events::mark_death_exile(
                &mut state.death_exile_marks,
                target,
                DeathExileScope::TargetIncarnation,
                turn,
            );
        }
        _ => {}
    }
    Ok(completed(true))
}

pub(super) fn apply_cohort(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    plan: CreatureCohortModifierPlan,
) -> Result<EffectProgress, Error> {
    let context = MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    };
    let controller_creatures = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let creatures = layers::select_battlefield(state, catalog, &controller_creatures, context)?;
    let stats = |n| Modifier {
        power: n,
        toughness: n,
        ..Modifier::default()
    };
    let base = match plan {
        CreatureCohortModifierPlan::GrowAndMustBeBlocked => 3,
        CreatureCohortModifierPlan::GrowWithCitizenVigilance => 2,
        CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth => 0,
    };
    let changed = !creatures.is_empty();
    if changed && base != 0 {
        layers::add_until_end_of_turn_set(state, catalog, &creatures, stats(base))?;
    }
    match plan {
        CreatureCohortModifierPlan::IndestructibleWithMainPhaseGrowth => {
            if !changed {
                return Ok(completed(false));
            }
            let grow = super::path::cast_during_own_main_phase(state, entry)?;
            layers::add_until_end_of_turn_set(
                state,
                catalog,
                &creatures,
                Modifier {
                    keywords: vec![Keyword::Indestructible],
                    ..Modifier::default()
                },
            )?;
            if grow {
                let placed = creatures
                    .iter()
                    .map(|&object| crate::game::events::ResolvedCounterLeg {
                        object,
                        counter: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                        amount: 1,
                        direction: crate::game::events::CounterDirection::Place,
                        cause: super::cause(entry),
                    })
                    .collect();
                super::commit_counter_legs(state, catalog, entry, placed)?;
                layers::add_until_end_of_turn_set(
                    state,
                    catalog,
                    &creatures,
                    Modifier {
                        keywords: vec![Keyword::Vigilance],
                        ..Modifier::default()
                    },
                )?;
            }
            Ok(completed(true))
        }
        CreatureCohortModifierPlan::GrowAndMustBeBlocked => {
            for creature in creatures {
                layers::add_declaration_restriction_until_end_of_turn(
                    state,
                    catalog,
                    creature,
                    DeclarationRestriction::MustBeBlockedIfAble,
                )?;
            }
            Ok(completed(changed))
        }
        CreatureCohortModifierPlan::GrowWithCitizenVigilance => {
            // This clause reads the board after the first modifier. A Citizen
            // can be a noncreature Kindred permanent.
            let filter = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                subtypes_all: vec!["citizen".into()],
                ..ObjectPredicate::default()
            };
            let citizens = layers::select_battlefield(state, catalog, &filter, context)?;
            let more = !citizens.is_empty();
            if more {
                layers::apply_citizen_bonus_until_end_of_turn(state, catalog, &citizens)?;
            }
            Ok(completed(changed || more))
        }
    }
}

/// Resolve the public characteristic after installing the modifier. The pending
/// draw's validation uses this same read while the resolving frame is held.
pub(super) fn toxic_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    let Some(target) = bindings::current_bound_target(state, entry, 0)? else {
        return Ok(false);
    };
    let crate::game::wire::Target::Object { object } = target else {
        return Ok(false);
    };
    Ok(layers::current_characteristics(state, catalog, object)?
        .is_some_and(|facts| facts.zone == Zone::Battlefield && facts.toxic_value > 0))
}

/// Freeze the whole cohort once. Subsequent proliferate choices must neither
/// add new subjects to the prevention set nor drop those that lose counters.
pub(super) fn protect_countered(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    use events::{
        DamageModifierEffect, DamageScope, DamageTarget, NewDamageModifier, PreventionAmount,
    };
    let actor = entry.object.controller;
    let recipients = state
        .battlefield()
        .filter(|card| {
            !card.phased_out && card.controller == actor && state.has_any_counter(card.reference())
        })
        .map(|card| card.reference())
        .collect::<Vec<_>>();
    if recipients.is_empty() {
        return Ok(completed(false));
    }
    layers::add_until_end_of_turn_set(
        state,
        catalog,
        &recipients,
        Modifier {
            keywords: vec![Keyword::Hexproof, Keyword::Indestructible],
            ..Modifier::default()
        },
    )?;
    let expires_after_turn = Some(crate::game::scheduler::turn(state).number);
    for target in recipients {
        events::register_damage_modifier(
            state,
            NewDamageModifier {
                scope: DamageScope::Target(DamageTarget::Object(target)),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::All,
                    aftermath: None,
                },
                label: "Prevent all damage to this permanent this turn".into(),
                expires_after_turn,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            },
        )
        .map_err(|error| effect_error(entry, error))?;
    }
    Ok(completed(true))
}
