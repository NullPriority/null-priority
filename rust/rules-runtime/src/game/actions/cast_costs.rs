//! Timing, prospective spell facts and frozen total cost.

use super::cast_paths::{CastPath, offered_cast_route, source_paths};
use super::payment::Price;
use super::resources::SpendScope;
use super::{PriorityContext, definition};
use crate::game::artifacts::cost::DeclaredAddon;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog, CastCostModifier, ManaCost,
};
use crate::game::layers::{
    CastingSubject, CharacteristicRead, MatchContext, ReadStage, casting_characteristics, matches,
    read_quantity_wide,
};
use crate::game::scheduler::{StackEntry, StackKind};
use std::collections::BTreeSet;

use crate::game::state::{Card, ObjectRef, Player, SeatId, State, Zone};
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
                price: apply_generic_reduction(before_reduction, reduction),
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

/// Apply only generic cost reductions, leaving every colored mana pip strictly intact.
pub(super) fn apply_generic_reduction(price: Price, reduction: i64) -> Price {
    price.reduce_generic(reduction.max(0))
}

/// Compute the total non-reducible colored mana floor across a base (printed or
/// alternate) mana cost plus any committed kicker or repeatable add-on costs.
pub(super) fn required_colored_mana(
    base: &ManaCost,
    ability: &AbilityDefinition,
    kicker_paid: bool,
    addons: &[DeclaredAddon],
    label: &str,
) -> Result<[u32; 6], Error> {
    let invalid = |detail| Error::new(ErrorCode::InvalidState, detail);
    let mut required = [0u32; 6];
    for (slot, added) in required.iter_mut().zip(base.colored) {
        *slot = slot
            .checked_add(u32::from(added))
            .ok_or_else(|| invalid(format!("{label} colored mana requirement overflowed")))?;
    }
    if kicker_paid {
        let Some(kicker) = ability.costs.as_ref().and_then(|spec| spec.kicker.as_ref()) else {
            return Err(invalid(format!(
                "{label} kicker payment lacks its authored kicker price"
            )));
        };
        for (slot, added) in required.iter_mut().zip(kicker.colored) {
            *slot = slot
                .checked_add(u32::from(added))
                .ok_or_else(|| {
                    invalid(format!(
                        "{label} kicker colored mana requirement overflowed"
                    ))
                })?;
        }
    }
    for declared in addons {
        let Some(approved) = ability
            .costs
            .as_ref()
            .and_then(|spec| spec.addons.iter().find(|addon| addon.slot == declared.slot))
        else {
            return Err(invalid(format!(
                "{label} repeatable addon receipt lacks its authored price slot"
            )));
        };
        for (slot, unit) in required.iter_mut().zip(approved.mana.colored) {
            let term = u32::from(unit)
                .checked_mul(declared.repetitions)
                .ok_or_else(|| {
                    invalid(format!("{label} repeatable addon colored mana overflowed"))
                })?;
            *slot = slot.checked_add(term).ok_or_else(|| {
                invalid(format!(
                    "{label} repeatable addon colored mana total overflowed"
                ))
            })?;
        }
    }
    Ok(required)
}

/// Fail-closed check ensuring committed mana payment satisfies every colored pip.
pub(super) fn validate_colored_mana_floor(
    mana_spent: &[u32; 6],
    required_colored: [u32; 6],
    label: &str,
) -> Result<(), Error> {
    if mana_spent
        .iter()
        .zip(required_colored)
        .any(|(&spent, required)| spent < required)
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            format!("{label} cast paid less colored mana than its alternate cost requires"),
        ));
    }
    Ok(())
}

fn evaluate_modifier_reduction(
    state: &State,
    catalog: &Catalog,
    modifier: &CastCostModifier,
    context: MatchContext,
) -> Result<i64, Error> {
    let units = match &modifier.quantity {
        Some(quantity) => {
            let stage = if quantity.needs_completed_stats() {
                ReadStage::Complete
            } else {
                ReadStage::StablePublic
            };
            read_quantity_wide(state, catalog, quantity, context, stage)?.ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Cast reduction count is unavailable",
                )
            })?
        }
        None => 1,
    };
    // No generic price represented by Price can exceed i64::MAX.
    // Capping a larger discount preserves the same final floor.
    Ok(i64::from(modifier.generic_reduction).saturating_mul(units.max(0)))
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
                let reduction = evaluate_modifier_reduction(state, catalog, modifier, context)?;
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

/// Fail-closed validator for Escape's alternate cast origin and "exile N other
/// cards from your graveyard" payment (CR 702.138a). Rejects missing, zero,
/// underpaid, overpaid, duplicate, self-exiling, hidden, or foreign-zone cards.
#[allow(dead_code)]
pub(crate) fn validate_escape_graveyard_cost(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    exile_other_count: u16,
    chosen_exiles: &[ObjectRef],
) -> Result<(), Error> {
    if exile_other_count == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Escape graveyard cost requires a positive exile count",
        ));
    }
    let source_card = state.object(source)?;
    if source_card.physical.is_none()
        || source_card.face_down
        || source_card.zone != Zone::Graveyard
        || source_card.owner != actor
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Escape requires the actor's physical face-up card in the graveyard",
        ));
    }
    if chosen_exiles.len() != usize::from(exile_other_count) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Escape requires the exact count of other graveyard cards to exile",
        ));
    }
    let mut seen = BTreeSet::new();
    for &chosen in chosen_exiles {
        if chosen.id == source.id {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape cannot exile the spell card being cast to pay its own cost",
            ));
        }
        if !seen.insert(chosen.id) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape exile payment requires distinct graveyard cards",
            ));
        }
        let card = state.object(chosen)?;
        if card.zone != Zone::Graveyard || card.owner != actor || !card.known_to.contains(&actor) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape exile payment must choose known cards from the actor's own graveyard",
            ));
        }
    }
    Ok(())
}
