//! Live layer-six evaluation of a spell's own scoped conditional Flash.

use crate::game::artifacts::CardDefinitionExt as _;
use super::forms::EarlyFacts;
use super::{MatchContext, public_condition_holds};
use crate::game::artifacts::{AbilityKind, Catalog, LiveAbilityPrograms};
use crate::game::state::{Card, SeatId, State, Zone};
use crate::game::wire::Error;

pub(super) fn holds(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6
        || !matches!(card.zone, Zone::Battlefield | Zone::Stack)
        || early.ability_loss_at.is_some()
    {
        return Ok(false);
    }
    let Some(printed) = early.printed else {
        return Ok(false);
    };
    let context = MatchContext {
        controller: card.controller,
        source: Some(card.reference()),
    };
    holds_in(
        state,
        catalog,
        printed.live_programs(card),
        context,
        card.zone,
    )
}

pub(super) fn prospective(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    early: &EarlyFacts<'_>,
    actor: SeatId,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Ok(false);
    }
    let Some(printed) = early.printed else {
        return Ok(false);
    };
    let context = MatchContext {
        controller: actor,
        source: Some(card.reference()),
    };
    holds_in(
        state,
        catalog,
        LiveAbilityPrograms::single(&printed.abilities),
        context,
        Zone::Stack,
    )
}

fn holds_in(
    state: &State,
    catalog: &Catalog,
    programs: LiveAbilityPrograms<'_>,
    context: MatchContext,
    zone: Zone,
) -> Result<bool, Error> {
    for program in programs {
        if let AbilityKind::ConditionalFlashKeyword { scope, condition } = &program.kind
            && *scope == zone
            && public_condition_holds(state, catalog, condition, context, None)?
        {
            return Ok(true);
        }
    }
    Ok(false)
}
