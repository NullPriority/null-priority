//! Timing, prospective spell facts and frozen total cost.

use super::payment::Price;
use super::resources::SpendScope;
use super::{PriorityContext, definition};
use crate::game::artifacts::{AbilityDefinition, CardDefinition, CardType, Catalog};
use crate::game::layers::{
    CastingSubject, MatchContext, ReadStage, casting_characteristics, matches, read_quantity_wide,
};
use crate::game::state::{Card, CommanderDesignationId, Player, State, Zone};
use crate::game::wire::{Error, ErrorCode};

pub(super) struct CastQuote<'a> {
    pub ability: &'a AbilityDefinition,
    pub price: Price,
    pub before_reduction: Price,
    pub reduction: i64,
    pub spend_scope: SpendScope,
    pub commander: Option<CommanderDesignationId>,
}

pub(super) fn cast_quote<'a>(
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
) -> Result<Option<CastQuote<'a>>, Error> {
    if card.owner != player.id
        || card.physical.is_none()
        || card.face_down
        || printed.has_type(CardType::Land)
        || (!printed.has_type(CardType::Instant) && !context.sorcery_timing())
    {
        return Ok(None);
    }
    let commander = match card.zone {
        Zone::Hand => None,
        Zone::Command if card.commander.is_some() => card.commander,
        _ => return Ok(None),
    };
    let prior = commander
        .and_then(|id| player.commander_casts.get(&id))
        .copied()
        .unwrap_or_default();
    if prior == u32::MAX {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Commander cast count overflow",
        ));
    }
    let ability = printed
        .spell_ability()
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell program"))?;
    let cost = printed
        .mana_cost
        .as_ref()
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell price"))?;
    let (reduction, spend_scope) = generic_reduction(state, catalog, card, player)?;
    let before_reduction = Price::new(cost, prior);
    Ok(Some(CastQuote {
        ability,
        price: before_reduction.reduce_generic(reduction),
        before_reduction,
        reduction,
        spend_scope,
        commander,
    }))
}

fn generic_reduction(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    player: &Player,
) -> Result<(i64, SpendScope), Error> {
    let casting = || {
        casting_characteristics(
            state,
            catalog,
            CastingSubject {
                source: card.reference(),
                actor: player.id,
                origin: card.zone,
            },
        )
    };
    let mut subject = (catalog.schema_version() >= 4).then(casting).transpose()?;
    let spend_scope = if subject
        .as_ref()
        .is_some_and(|facts| facts.has_type(CardType::Creature))
    {
        SpendScope::CreatureSpell
    } else {
        SpendScope::Other
    };
    let mut total = 0i64;
    let ambient = state
        .battlefield()
        .filter(|source| source.controller == player.id && !source.phased_out && !source.face_down)
        .map(|source| (source, false));
    for (source, own_spell) in std::iter::once((card, true)).chain(ambient) {
        for modifier in definition(catalog, source)?.cast_cost_modifiers() {
            if modifier.applies_to_self != own_spell {
                continue;
            }
            if subject.is_none() {
                subject = Some(casting()?);
            }
            let facts = subject
                .as_ref()
                .expect("the first modifier prepares spell facts");
            let context = MatchContext {
                controller: player.id,
                source: Some(source.reference()),
            };
            if matches(facts, &modifier.predicate, context) {
                let units = match &modifier.quantity {
                    Some(quantity) => {
                        let stage = if quantity.needs_completed_stats() {
                            ReadStage::Complete
                        } else {
                            ReadStage::StablePublic
                        };
                        read_quantity_wide(state, catalog, quantity, context, stage)?.ok_or_else(
                            || {
                                Error::new(
                                    ErrorCode::InvalidArtifact,
                                    "Cast reduction count is unavailable",
                                )
                            },
                        )?
                    }
                    None => 1,
                };
                // No generic price represented by Price can exceed i64::MAX.
                // Capping a larger discount preserves the same final floor.
                let reduction = i64::from(modifier.generic_reduction).saturating_mul(units.max(0));
                total = total.saturating_add(reduction);
            }
        }
    }
    Ok((total, spend_scope))
}
