//! Timing, prospective spell facts and frozen total cost.

use super::cast_paths::{CastPath, offered_cast_route, source_paths};
use super::payment::Price;
use super::resources::SpendScope;
use super::{PriorityContext, definition};
use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog};
use crate::game::layers::{
    CastingSubject, CharacteristicRead, MatchContext, ReadStage, casting_characteristics, matches,
    read_quantity_wide,
};
use crate::game::scheduler::{StackEntry, StackKind};
use crate::game::state::{Card, Player, State, Zone};
use crate::game::wire::{Error, ErrorCode, Offer};

pub(super) struct CastQuote<'a> {
    pub ability: &'a AbilityDefinition,
    pub price: Price,
    pub before_reduction: Price,
    pub reduction: i64,
    pub spend_scope: SpendScope,
    pub default_destination: Zone,
    pub path: CastPath<'a>,
}

pub(super) fn cast_quotes<'a>(
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
) -> Result<Vec<CastQuote<'a>>, Error> {
    let paths = source_paths(state, player, context, card, printed)?;
    if paths.is_empty() {
        return Ok(Vec::new());
    }
    if state.rules_profile().action_modes().legendary_sorcery()
        == super::LegendarySorceryRule::ControlledLegendaryEnabler
        && printed.legendary
        && printed.has_type(CardType::Sorcery)
        && !controls_legendary_spell_enabler(state, catalog, player)?
    {
        return Ok(Vec::new());
    }
    let normal = printed
        .spell_ability()
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell program"))?;
    let (reduction, spend_scope, default_destination) =
        generic_reduction(state, catalog, card, player)?;
    paths
        .into_iter()
        .map(|path| {
            let prior = path
                .commander()
                .and_then(|id| player.commander_casts.get(&id))
                .copied()
                .unwrap_or_default();
            if prior == u32::MAX {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "Commander cast count overflow",
                ));
            }
            let ability = match path.alternate_ability {
                None => normal,
                Some(id) => printed
                    .abilities
                    .iter()
                    .find(|program| {
                        program.id == id
                            && matches!(program.kind, AbilityKind::OverloadedSpell { .. })
                    })
                    .ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidArtifact,
                            "Missing bound overloaded spell program",
                        )
                    })?,
            };
            let before_reduction = Price::new(&path.base, prior);
            Ok(CastQuote {
                ability,
                price: before_reduction.reduce_generic(reduction),
                before_reduction,
                reduction,
                spend_scope,
                default_destination,
                path,
            })
        })
        .collect()
}

pub(super) fn offered_quote<'a>(
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    ability: &str,
    offer: &Offer,
) -> Result<Option<CastQuote<'a>>, Error> {
    let Some(route) = offered_cast_route(offer) else {
        return Ok(None);
    };
    Ok(cast_quotes(
        state,
        catalog,
        player,
        context,
        card,
        definition(catalog, card)?,
    )?
    .into_iter()
    .find(|quote| quote.ability.id == ability && quote.path.offered_route() == route))
}

fn generic_reduction(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    player: &Player,
) -> Result<(i64, SpendScope, Zone), Error> {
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
    let default_destination = match subject.as_ref() {
        Some(facts) => spell_destination(|kind| facts.has_type(kind)),
        None => {
            let printed = definition(catalog, card)?;
            spell_destination(|kind| printed.has_type(kind))
        }
    };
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
    Ok((total, spend_scope, default_destination))
}

fn controls_legendary_spell_enabler(
    state: &State,
    catalog: &Catalog,
    player: &Player,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    for permanent in state
        .battlefield()
        .filter(|card| card.controller == player.id && !card.phased_out)
    {
        if frame.current(permanent.reference())?.is_some_and(|facts| {
            facts.legendary
                && (facts.has_type(CardType::Creature) || facts.has_type(CardType::Planeswalker))
        }) {
            return Ok(true);
        }
    }
    Ok(false)
}

fn spell_destination(has_type: impl Fn(CardType) -> bool) -> Zone {
    if has_type(CardType::Instant) || has_type(CardType::Sorcery) {
        Zone::Graveyard
    } else {
        Zone::Battlefield
    }
}

/// The successful resolution destination sealed by the actual cast. This
/// does not decide fizzles, counters or replacement effects such as flashback.
pub(crate) fn spell_default_destination(
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Zone, Error> {
    if entry.object.kind != StackKind::Spell {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Only a physical spell has a cast destination",
        ));
    }
    if let Some(destination) = entry
        .paid_cost
        .as_ref()
        .and_then(|paid| paid.default_destination)
    {
        return Ok(destination);
    }
    let printed = catalog.card(&entry.object.program.card).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Resolving card definition is missing",
        )
    })?;
    Ok(spell_destination(|kind| printed.has_type(kind)))
}
