//! Case solve trigger and exact-incarnation solved designation (CR 719).

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{EffectProgress, completed, effect_error, invalid_artifact};
use crate::host::{EffectsCoreHost, MatchContext, PermanentStatusChange, ReadStage};
use np_card_program::artifacts::{
    CardType, ControllerRelation, ObjectPredicate,
};
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::quantity::{
    EffectiveStat, QueryDomain, QueryQuantity, QueryReduction, TurnMetric, ZoneScope,
};
pub use np_card_program::event_spec::subscriptions::CaseSolveCondition;
pub use np_card_program::vocabulary::cases::{
    is_printed_case, valid_solve_ability, validate_card_roles,
};
use np_rules_state_data::events::{self, EventError};
use np_rules_state_data::scheduler::{StackEntry, StackKind};
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

pub fn is_case(catalog: &Catalog, card: &Card) -> bool {
    catalog.card(&card.definition).is_some_and(is_printed_case)
}

pub fn solve_condition_holds(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    controller: SeatId,
    condition: CaseSolveCondition,
) -> Result<bool, EventError> {
    use CaseSolveCondition as Solve;

    let mut predicate = ObjectPredicate::default();
    let (domain, reduction, minimum) = match condition {
        Solve::DistinctCreaturesAttacked { minimum } => {
            let count = host
                .distinct_attackers_this_turn(state, None)
                .map_err(EventError::Dependency)?;
            return Ok(count >= usize::from(minimum));
        }
        Solve::InstantOrSorcerySpellsCast { minimum } => (
            QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::Controller,
            }),
            QueryReduction::Count,
            minimum,
        ),
        Solve::LifeGained { minimum } => (
            QueryDomain::TurnHistory(TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            }),
            QueryReduction::Count,
            minimum,
        ),
        Solve::ControlledPermanentColors { minimum } => (
            QueryDomain::Battlefield,
            QueryReduction::DistinctColors,
            u16::from(minimum),
        ),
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
            (
                QueryDomain::Battlefield,
                QueryReduction::Sum(EffectiveStat::Power),
                minimum,
            )
        }
    };
    if domain == QueryDomain::Battlefield {
        predicate.zones = vec![Zone::Battlefield];
        predicate.controller = ControllerRelation::ContextController;
    }
    let quantity = QueryQuantity {
        domain,
        reduction,
        predicate,
    };
    let stage = if quantity.needs_completed_stats() {
        ReadStage::Complete
    } else {
        ReadStage::StablePublic
    };
    let count = host
        .read_quantity_wide(
            state,
            catalog,
            &quantity,
            MatchContext {
                controller,
                source: Some(source),
            },
            stage,
        )
        .map_err(EventError::Dependency)?;
    Ok(count.is_some_and(|count| count >= i64::from(minimum)))
}

pub fn resolve_solve(
    host: &dyn EffectsCoreHost,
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
    if !host
        .intervening_condition_holds(state, catalog, entry)
        .map_err(|error| effect_error(entry, error))?
    {
        return Ok(completed(false));
    }
    host.commit_permanent_status_change(state, source, PermanentStatusChange::SolveCase)
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}
