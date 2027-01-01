//! Case solve trigger and exact-incarnation solved designation (CR 719).

use super::{EffectProgress, completed, effect_error, invalid_artifact};
use crate::game::artifacts::trigger::PlayerRelation;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, Operation, TriggerEvent,
};
use crate::game::events::{
    self, Cardinality, InterveningCondition, SourceRoster, StepPlayer, Subscription, Timing,
};
use crate::game::layers::PermanentStatusChange;
use crate::game::scheduler::{StackEntry, StackKind, Step};
use crate::game::state::{Card, State};
use crate::game::wire::Error;

pub(crate) use np_card_program::vocabulary::cases::is_printed_case;

pub(crate) fn is_case(catalog: &Catalog, card: &Card) -> bool {
    catalog.card(&card.definition).is_some_and(is_printed_case)
}

pub(crate) fn solve_condition_holds(
    state: &State, catalog: &Catalog, source: crate::game::state::ObjectRef,
    controller: crate::game::state::SeatId, condition: events::CaseSolveCondition,
) -> Result<bool, events::EventError> {
    use crate::game::artifacts::quantity::{EffectiveStat, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope};
    use crate::game::artifacts::{ControllerRelation, ObjectPredicate};
    use crate::game::layers::{MatchContext, ReadStage, read_quantity_wide};
    use crate::game::state::Zone;
    use events::CaseSolveCondition as Solve;

    let mut predicate = ObjectPredicate::default();
    let (domain, reduction, minimum) = match condition {
        Solve::DistinctCreaturesAttacked { minimum } => {
            let count = crate::game::layers::distinct_attackers_this_turn(state, None)
                .map_err(events::EventError::Dependency)?;
            return Ok(count >= usize::from(minimum));
        }
        Solve::InstantOrSorcerySpellsCast { minimum } =>
            (QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast { scope: ZoneScope::Controller }), QueryReduction::Count, minimum),
        Solve::LifeGained { minimum } =>
            (QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }), QueryReduction::Count, minimum),
        Solve::ControlledPermanentColors { minimum } =>
            (QueryDomain::Battlefield, QueryReduction::DistinctColors, u16::from(minimum)),
        Solve::ControlledLands { minimum } => {
            predicate.types_all = vec![CardType::Land];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledArtifacts { minimum } => {
            predicate.types_all = vec![CardType::Artifact];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledDetectives { minimum } => {
            predicate.subtypes_all = vec!["detective".into()];
            (QueryDomain::Battlefield, QueryReduction::Count, minimum)
        }
        Solve::ControlledCreaturePower { minimum } => {
            predicate.types_all = vec![CardType::Creature];
            (QueryDomain::Battlefield, QueryReduction::Sum(EffectiveStat::Power), minimum)
        }
    };
    if domain == QueryDomain::Battlefield {
        predicate.zones = vec![Zone::Battlefield];
        predicate.controller = ControllerRelation::ContextController;
    }
    let quantity = QueryQuantity { domain, reduction, predicate };
    let stage = if quantity.needs_completed_stats() { ReadStage::Complete } else { ReadStage::StablePublic };
    let count = read_quantity_wide(state, catalog, &quantity, MatchContext {
        controller, source: Some(source),
    }, stage).map_err(events::EventError::Dependency)?;
    Ok(count.is_some_and(|count| count >= i64::from(minimum)))
}



pub(crate) use np_card_program::vocabulary::cases::validate_card_roles;

pub(crate) use np_card_program::vocabulary::cases::valid_solve_ability;

pub(super) fn resolve_solve(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if entry.object.kind != StackKind::TriggeredAbility
        || !entry
            .object
            .program
            .ability
            .as_deref()
            .and_then(|key| catalog.ability(key))
            .is_some_and(|ability| valid_solve_ability(catalog, ability))
    {
        return Err(invalid_artifact("invalid resolving Case solve program"));
    }
    let Some(source) = entry.object.source else {
        return Ok(completed(false));
    };
    if !events::intervening_condition_holds(state, catalog, entry)
        .map_err(|error| effect_error(entry, error))?
    {
        return Ok(completed(false));
    }
    state
        .commit_permanent_status_change(source, PermanentStatusChange::SolveCase)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}
