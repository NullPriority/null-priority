//! Live layer-six evaluation of a spell's own scoped conditional Flash.

use crate::host::prelude::*;

use super::forms::EarlyFacts;
use super::{MatchContext, public_condition_holds};
use np_rules_state_data::artifacts::{AbilityKind, Catalog};
use crate::host::LiveAbilityPrograms;
use np_rules_state_data::state::{Card, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

pub(super) fn holds(host: &dyn LayerHost, 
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
    holds_in(host, 
        state,
        catalog,
        printed.live_programs(card),
        context,
        card.zone,
    )
}

pub(super) fn prospective(host: &dyn LayerHost, 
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
    holds_in(host, 
        state,
        catalog,
        LiveAbilityPrograms::single(&printed.abilities),
        context,
        Zone::Stack,
    )
}

fn holds_in(host: &dyn LayerHost, 
    state: &State,
    catalog: &Catalog,
    programs: LiveAbilityPrograms<'_>,
    context: MatchContext,
    zone: Zone,
) -> Result<bool, Error> {
    for program in programs {
        if let AbilityKind::ConditionalFlashKeyword { scope, condition } = &program.kind
            && *scope == zone
            && public_condition_holds(host, state, catalog, condition, context, None)?
        {
            return Ok(true);
        }
    }
    Ok(false)
}
