//! Timing, prospective spell facts and frozen total cost.

use super::cast_paths::{AdditionalCastDiscount, CastPath, offered_cast_route, source_paths};
use super::payment::Price;
use super::resources::{SpendContext, SpendScope};
use super::{PriorityContext, definition};
use crate::game::artifacts::action_targets::AffectedSpellController;
use crate::game::artifacts::cost::CostPaymentModifier;
use crate::game::artifacts::object_predicate::DamageHistoryFilter;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog,
    CastCostModifier, CastPermission, ManaCost, ObjectPredicate,
};
use crate::game::events::{DamageTarget, EventKind, event_time, has_event_time, journal};
use crate::game::layers::predicates::matches_with_state;
use crate::game::layers::{
    CastingSubject, CharacteristicRead, MatchContext, ReadStage, casting_characteristics, matches,
    public_condition_holds, read_quantity_wide,
};
use crate::game::scheduler::{StackEntry, StackKind};
use std::collections::BTreeSet;

use crate::game::state::{Card, FaceState, ObjectRef, PermittedPlayPrice, Player, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Offer, Target};

pub(super) struct CastQuote<'a> {
    pub ability: std::borrow::Cow<'a, AbilityDefinition>,
    pub price: Price,
    pub before_reduction: Price,
    pub reduction: i64,
    pub spend_scope: SpendScope,
    pub default_destination: Zone,
    pub path: CastPath<'a>,
}

/// Preserve increases when declaration terms are recomputed for a payment
/// prefix or for commitment. The alternative cost replaces only the base.
fn quoted_prices(
    base: &ManaCost,
    prior: u32,
    increase: i64,
    reduction: i64,
    permission: Option<PermittedPlayPrice>,
) -> (Price, Price) {
    let tax = match permission {
        Some(PermittedPlayPrice::PrintedPlusGenericTax { generic }) => i64::from(generic),
        _ => 0,
    };
    let before = Price::new(base, prior).add_generic(increase).add_generic(tax);
    (before, apply_generic_reduction(before, reduction))
}

pub(super) fn cast_quotes<'a>(
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
) -> Result<Vec<CastQuote<'a>>, Error> {
    cast_quotes_with_targets(state, catalog, player, context, card, printed, &[])
}

pub(super) fn cast_quotes_with_targets<'a>(
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
    targets: &[Target],
) -> Result<Vec<CastQuote<'a>>, Error> {
    let paths = source_paths(state, catalog, player, context, card, printed)?;
    if paths.is_empty() {
        return Ok(Vec::new());
    }
    let legendary_sorcery_enforced = state.rules_profile().action_modes().legendary_sorcery()
        == super::LegendarySorceryRule::ControlledLegendaryEnabler;
    let (increase, reduction, colors, spend_scope, default_destination) =
        generic_reduction(state, catalog, card, player, targets)?;
    let mut quotes = Vec::with_capacity(paths.len());
    for path in paths {
        let secondary = match path.face {
            FaceState::Front => None,
            FaceState::Back => printed.secondary_face.as_ref(),
        };
        let is_legendary = secondary.map_or(printed.legendary, |face| face.legendary);
        let is_sorcery = secondary.map_or_else(
            || printed.has_type(CardType::Sorcery),
            |face| face.card_types.contains(&CardType::Sorcery),
        );
        if legendary_sorcery_enforced
            && is_legendary
            && is_sorcery
            && !controls_legendary_spell_enabler(state, catalog, player)?
        {
            continue;
        }
        let abilities = secondary.map_or(printed.abilities.as_slice(), |face| {
            face.abilities.as_slice()
        });
        let normal = secondary
            .map_or_else(
                || printed.spell_ability(),
                |face| {
                    face.abilities
                        .iter()
                        .find(|ability| ability.kind == AbilityKind::Spell)
                },
            )
            .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing native spell program"))?;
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
            Some(id) => abilities
                .iter()
                .find(|program| {
                    program.id == id
                        && matches!(
                            program.kind,
                            AbilityKind::OverloadedSpell { .. } | AbilityKind::CleavedSpell { .. }
                        )
                })
                .ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        if path.method == crate::game::artifacts::cast_permissions::CastMethod::Cleave {
                            "Missing bound cleaved spell program"
                        } else {
                            "Missing bound overloaded spell program"
                        },
                    )
                })?,
        };
        let permission = path.permission().map(|id| {
            state.play_permission(player.id, card.reference())
                .filter(|grant| grant.id == id)
                .map(|grant| grant.price)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Cast lost its quoted play permission"))
        }).transpose()?;
        let (before_reduction, _) =
            quoted_prices(&path.base, prior, increase, reduction, permission);
        let spend_scope = if card.zone == Zone::Exile
            && permission == Some(PermittedPlayPrice::PrintedAnyColor)
        {
            SpendScope::ExiledSpellAnyColor(spend_scope.context())
        } else {
            spend_scope
        };
        let before_reduction = before_reduction.adjust_colors(colors);
        let price = apply_generic_reduction(before_reduction, reduction);
        quotes.push(CastQuote {
            ability: crate::game::artifacts::cast_permissions::priced_spell(printed, ability, path.method)?,
            price,
            before_reduction,
            reduction,
            spend_scope,
            default_destination,
            path,
        });
    }
    Ok(quotes)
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

/// Apply only generic cost reductions, clamping at `{0}` generic so
/// `Price.generic` never goes negative and every colored mana pip stays intact.
#[allow(dead_code)]
pub(super) fn apply_generic_reduction(price: Price, reduction: i64) -> Price {
    let current_generic = i64::try_from(price.advice().1).unwrap_or(i64::MAX);
    price.reduce_generic(reduction.max(0).min(current_generic))
}

/// Full CR 601.2f total-cost ordering:
/// 1. Base or chosen alternate mana cost
/// 2. Additional fixed mana costs (e.g. Kicker, Buyback, addons)
/// 3. Commander tax and other generic increases
/// 4. Generic reductions (clamped so generic >= 0 and colored pips stay intact)
/// 5. Minimum total mana floor (e.g. Trinisphere), clamped >= 0.
pub(super) fn ordered_total_mana_price_with_additional(
    base_or_alternate: &ManaCost,
    additional: Option<&ManaCost>,
    prior_commander_casts: u32,
    additional_generic: i64,
    reduction: i64,
    minimum_total_floor: Option<i64>,
) -> Price {
    let mut price = Price::new(base_or_alternate, prior_commander_casts);
    if let Some(extra) = additional {
        price = price.add_fixed(extra);
    }
    price = price.add_generic(additional_generic.max(0));
    let current_generic = i64::try_from(price.advice().1).unwrap_or(i64::MAX);
    price = price.reduce_generic(reduction.max(0).min(current_generic));
    if let Some(floor) = minimum_total_floor {
        let clamped_floor = floor.max(0);
        let current = price.advice();
        let colored_sum = current
            .0
            .iter()
            .fold(0i64, |sum, &v| sum.saturating_add(i64::from(v)));
        let total = colored_sum.saturating_add(i64::try_from(current.1).unwrap_or(i64::MAX));
        if total < clamped_floor {
            price = price.add_generic(clamped_floor.saturating_sub(total));
        }
    }
    price
}

/// CR 601.2f total-cost ordering helper: base/alternate cost -> commander tax &
/// generic increases -> generic reductions (never lowering colored pips) ->
/// optional minimum total floor (e.g. Trinisphere).
pub(super) fn ordered_total_mana_price(
    base: &ManaCost,
    prior_commander_casts: u32,
    additional_generic: i64,
    reduction: i64,
    minimum_total_floor: Option<i64>,
) -> Price {
    ordered_total_mana_price_with_additional(
        base,
        None,
        prior_commander_casts,
        additional_generic,
        reduction,
        minimum_total_floor,
    )
}

fn evaluate_modifier_delta(
    state: &State,
    catalog: &Catalog,
    modifier: &CastCostModifier,
    context: MatchContext,
) -> Result<(i64, i64), Error> {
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
    // Capping a larger adjustment preserves the same final floor.
    let count = units.max(0);
    Ok((
        i64::from(modifier.generic_increase).saturating_mul(count),
        i64::from(modifier.generic_reduction).saturating_mul(count),
    ))
}

fn modifier_applies_to_caster(
    affected_controller: AffectedSpellController,
    source_controller: SeatId,
    caster: SeatId,
) -> bool {
    match affected_controller {
        AffectedSpellController::SourceController => source_controller == caster,
        AffectedSpellController::Opponents => source_controller != caster,
        AffectedSpellController::AllPlayers => true,
    }
}

fn declared_target_matches_predicate(
    state: &State,
    catalog: &Catalog,
    predicate: &ObjectPredicate,
    context: MatchContext,
    targets: &[Target],
) -> Result<bool, Error> {
    if targets.is_empty() {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(state, catalog);
    for target in targets {
        let Target::Object { object } = *target else {
            continue;
        };
        let Ok(card) = state.object(object) else {
            continue;
        };
        let Some(facts) = frame.current(object)? else {
            continue;
        };
        if !matches_with_state(state, catalog, card, &facts, predicate, context) {
            continue;
        }
        if let Some(filter) = predicate.damage_history
            && !matches_damage_history(state, object, context.controller, filter)
        {
            continue;
        }
        if predicate.target_predicate.is_some() {
            continue;
        }
        return Ok(true);
    }
    Ok(false)
}

// Mirrors `targets::matches_damage_history` (private to `targets.rs`).
// `layers::matches_with_state` does not evaluate `ObjectPredicate::damage_history`.
fn matches_damage_history(
    state: &State,
    target_ref: ObjectRef,
    actor: SeatId,
    filter: DamageHistoryFilter,
) -> bool {
    // Fail closed when the journal lacks event-time history to scope damage to this turn.
    if !has_event_time(state) {
        return false;
    }
    let turn_sequence = state.turn_sequence();
    journal(state).iter().any(|row| {
        let matches_kind = match filter {
            DamageHistoryFilter::WasDealtDamage => matches!(
                row.kind,
                EventKind::Damage {
                    target: DamageTarget::Object(recipient),
                    dealt,
                    ..
                } if dealt > 0 && recipient == target_ref
            ),
            DamageHistoryFilter::DealtDamageToActor => matches!(
                row.kind,
                EventKind::Damage {
                    source,
                    target: DamageTarget::Player(seat),
                    dealt,
                    ..
                } if dealt > 0 && source.object == Some(target_ref) && seat == actor
            ),
            DamageHistoryFilter::DealtDamage => matches!(
                row.kind,
                EventKind::Damage { source, dealt, .. }
                    if dealt > 0 && source.object == Some(target_ref)
            ),
        };
        matches_kind
            && event_time(state, row.id).is_some_and(|ts| ts.turn_sequence == turn_sequence)
    })
}

fn generic_reduction(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    player: &Player,
    targets: &[Target],
) -> Result<(i64, i64, [i64; 5], SpendScope, Zone), Error> {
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
    let spend_scope = match subject.as_ref() {
        Some(facts) => SpendScope::Context(
            SpendContext::spell(
                facts.types.iter().copied(),
                facts.colors.iter().copied(),
                card.zone,
                false,
            )
            .with_subtypes(facts.subtypes.iter().map(String::as_str)),
        ),
        None => SpendScope::Other,
    };
    let mut colors = [0i64; 5];
    let mut total_increase = 0i64;
    let mut total_reduction = 0i64;
    let ambient = state
        .battlefield()
        .filter(|source| {
            !source.phased_out
                && !source.face_down
                && state.synthetic_token_form(source.reference()).is_none()
        })
        .map(|source| (source, false));
    for (source, own_spell) in std::iter::once((card, true)).chain(ambient) {
        let source_def = definition(catalog, source)?;
        for ability in &source_def.abilities {
            let AbilityKind::CastCost { modifier } = &ability.kind else {
                continue;
            };
            if !own_spell
                && !crate::game::layers::class_level_ability_active(
                    source,
                    source_def,
                    &ability.id,
                )
            {
                continue;
            }
            if modifier.applies_to_self != own_spell {
                continue;
            }
            if !modifier_applies_to_caster(modifier.affected_controller, source.controller, player.id)
            {
                continue;
            }
            if let Some(condition) = &modifier.condition {
                let condition_context = MatchContext {
                    controller: if own_spell {
                        player.id
                    } else {
                        source.controller
                    },
                    source: Some(source.reference()),
                };
                if !public_condition_holds(state, catalog, condition, condition_context, None)? {
                    continue;
                }
            }
            if let Some(target_condition) = &modifier.target_condition {
                if !own_spell
                    && !CharacteristicRead::new(state, catalog)
                        .ability_available(source.reference(), &ability.id)?
                {
                    continue;
                }
                let target_context = MatchContext {
                    controller: if own_spell {
                        player.id
                    } else {
                        source.controller
                    },
                    source: Some(source.reference()),
                };
                if !declared_target_matches_predicate(
                    state,
                    catalog,
                    target_condition,
                    target_context,
                    targets,
                )? {
                    continue;
                }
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
                use crate::game::artifacts::action_targets::CastPriceRule;
                if !own_spell && modifier.rule.is_some()
                    && !CharacteristicRead::new(state, catalog)
                        .ability_available(source.reference(), &ability.id)?
                {
                    continue;
                }
                match &modifier.rule {
                    Some(CastPriceRule::SecondSpell) => {
                        if !has_event_time(state) {
                            return Err(Error::new(ErrorCode::InvalidState, "spell ordinal requires timed casts"));
                        }
                        let prior = journal(state).iter().filter(|row| {
                            matches!(row.kind, EventKind::SpellCast { seat, .. } if seat == player.id)
                                && event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == state.turn_sequence())
                        }).take(2).count();
                        if prior != 1 { continue; }
                    }
                    Some(CastPriceRule::FromGraveyard) if card.zone != Zone::Graveyard => continue,
                    Some(CastPriceRule::OutsideHand) if card.zone == Zone::Hand => continue,
                    Some(CastPriceRule::Colored { adjustment }) => {
                        for (total, delta) in colors.iter_mut().zip(adjustment) {
                            *total = total.saturating_add(i64::from(*delta));
                        }
                    }
                    Some(CastPriceRule::IndependentThresholds { conditions }) => {
                        for condition in conditions.iter() {
                            if public_condition_holds(state, catalog, condition, context, None)? {
                                total_reduction = total_reduction.saturating_add(1);
                            }
                        }
                        continue;
                    }
                    _ => {}
                }
                let (increase, reduction) =
                    evaluate_modifier_delta(state, catalog, modifier, context)?;
                total_increase = total_increase.saturating_add(increase);
                total_reduction = total_reduction.saturating_add(reduction);
            }
        }
    }
    // CR 702.41: Affinity reduces only generic cost by {1} for each controlled
    // non-phased-out permanent matching its structured predicate. Deduplicate
    // identical predicates across CastPermission::Affinity and CostSpec.payment_modifiers.
    let mut affinity_predicates: Vec<&ObjectPredicate> = Vec::new();
    for ability in if state.synthetic_token_form(card.reference()).is_some() {
        &[][..]
    } else {
        definition(catalog, card)?.abilities.as_slice()
    } {
        if let AbilityKind::CastPermission {
            permission: CastPermission::Affinity { predicate, .. },
        } = &ability.kind
            && !affinity_predicates.contains(&predicate)
        {
            affinity_predicates.push(predicate);
        }
        if matches!(ability.kind, AbilityKind::Spell)
            && let Some(spec) = &ability.costs
        {
            for modifier in &spec.payment_modifiers {
                if let CostPaymentModifier::Affinity { predicate, .. } = modifier
                    && !affinity_predicates.contains(&predicate)
                {
                    affinity_predicates.push(predicate);
                }
            }
        }
    }
    if !affinity_predicates.is_empty() {
        let frame = CharacteristicRead::new(state, catalog);
        for predicate in affinity_predicates {
            let discount = AdditionalCastDiscount::affinity_for_predicate(
                &frame,
                player.id,
                card.reference(),
                predicate,
            )?;
            total_reduction = total_reduction.saturating_add(discount.generic_reduction);
        }
    }
    if state.has_live_next_spell_cost_grants(player.id) {
        if subject.is_none() {
            subject = Some(casting()?);
        }
        let facts = subject
            .as_ref()
            .expect("next-spell cost grant prepares spell facts");
        let granted = state.next_spell_cost_reduction(player.id, facts, card.face_down);
        total_reduction = total_reduction.saturating_add(granted);
    }
    Ok((total_increase, total_reduction, colors, spend_scope, default_destination))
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

/// Single authoritative candidate check shared by Escape offering,
/// announcement validation, and commitment.
pub(super) fn escape_candidate_is_valid(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    candidate: ObjectRef,
) -> bool {
    if candidate.id == source.id {
        return false;
    }
    let Ok(card) = state.object(candidate) else {
        return false;
    };
    card.zone == Zone::Graveyard
        && card.owner == actor
        && card.physical.is_some()
        && !card.face_down
        && card.known_to.contains(&actor)
}

pub(super) fn can_pay_escape_graveyard_cost(
    state: &State,
    actor: SeatId,
    source: ObjectRef,
    exile_other_count: u16,
) -> bool {
    let needed = usize::from(exile_other_count);
    if needed == 0 {
        return false;
    }
    let mut candidates = Vec::with_capacity(needed);
    for &id in state.objects_in(actor, Zone::Graveyard) {
        let Some(card) = state.card(id) else {
            continue;
        };
        let candidate = card.reference();
        if escape_candidate_is_valid(state, actor, source, candidate) {
            candidates.push(candidate);
            if candidates.len() == needed {
                break;
            }
        }
    }
    validate_escape_graveyard_cost(state, actor, source, exile_other_count, &candidates).is_ok()
}

/// Fail-closed validator for Escape's alternate cast origin and "exile N other
/// cards from your graveyard" payment (CR 702.138a). Rejects missing, zero,
/// underpaid, overpaid, duplicate, self-exiling, hidden, or foreign-zone cards.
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
        if !escape_candidate_is_valid(state, actor, source, chosen) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Escape exile payment must choose known cards from the actor's own graveyard",
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cleave_price_keeps_permission_tax_and_increases_through_commit() {
        use crate::game::actions::cast_paths::OriginAuthority;
        use crate::game::actions::declaration::Terms;
        use crate::game::artifacts::cast_permissions::CastMethod;
        let base = ManaCost { generic: 2, colored: [0, 1, 0, 0, 0, 0] };
        let ability = crate::game::artifacts::fixture_ability(
            "test:alternate", AbilityKind::CleavedSpell { mana: base }, vec![], vec![],
        );
        for (permission, expected) in [
            (None, 3),
            (Some(PermittedPlayPrice::Printed), 3),
            (Some(PermittedPlayPrice::PrintedAnyColor), 3),
            (Some(PermittedPlayPrice::PrintedPlusGenericTax { generic: 2 }), 5),
        ] {
            let (before_reduction, price) = quoted_prices(&base, 0, 2, 1, permission);
            let quote = CastQuote {
                ability: std::borrow::Cow::Borrowed(&ability), price, before_reduction, reduction: 1,
                spend_scope: SpendScope::Other, default_destination: Zone::Graveyard,
                path: CastPath {
                    method: CastMethod::Cleave, authority: OriginAuthority::Ordinary, base,
                    alternate_ability: Some(&ability.id), face: FaceState::Front,
                },
            };
            assert_eq!(quote.price.advice(), ([0, 1, 0, 0, 0, 0], expected));
            let actual = Terms::default().checked_price(&quote).unwrap();
            assert_eq!(actual.advice(), quote.price.advice());
            let reduced = quoted_prices(&base, 0, 2, 99, permission).1;
            assert_eq!(reduced.advice(), ([0, 1, 0, 0, 0, 0], 0));
        }
    }

    #[test]
    fn ordered_total_mana_price_follows_cr_601_2f_without_reducing_colored_pips() {
        let base = ManaCost {
            generic: 1,
            colored: [0, 2, 0, 0, 0, 0],
        };
        // {1}{U}{U} + commander tax {2} + increase {1} - reduction {3} = {1}{U}{U}
        let price = ordered_total_mana_price(&base, 1, 1, 3, None);
        assert_eq!(price.advice(), ([0, 2, 0, 0, 0, 0], 1));

        // Large reduction reduces generic to 0, leaving {U}{U} strictly intact.
        let reduced = ordered_total_mana_price(&base, 0, 0, 100, None);
        assert_eq!(reduced.advice(), ([0, 2, 0, 0, 0, 0], 0));

        // Trinisphere floor raises total to 3 after reductions.
        let floored = ordered_total_mana_price(&base, 0, 0, 100, Some(3));
        assert_eq!(floored.advice(), ([0, 2, 0, 0, 0, 0], 1));

        // Huge negative reduction is ignored.
        let neg = ordered_total_mana_price(&base, 0, -5, -10, None);
        assert_eq!(neg.advice(), ([0, 2, 0, 0, 0, 0], 1));

        // Additional cost is added before reductions, and reductions never create negative debt.
        let extra = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let with_extra =
            ordered_total_mana_price_with_additional(&base, Some(&extra), 0, 1, 2, Some(3));
        assert_eq!(with_extra.advice(), ([0, 2, 0, 1, 0, 0], 2));

        // Trinisphere floor of 3 does not add generic mana when colored total is already 3.
        let already_three =
            ordered_total_mana_price_with_additional(&base, Some(&extra), 0, 0, 100, Some(3));
        assert_eq!(already_three.advice(), ([0, 2, 0, 1, 0, 0], 0));

        // Negative floor is clamped to 0.
        let neg_floor = ordered_total_mana_price(&base, 0, 0, 100, Some(-4));
        assert_eq!(neg_floor.advice(), ([0, 2, 0, 0, 0, 0], 0));
    }

    #[test]
    fn colored_cast_adjustment_preserves_generic_and_additional_pips() {
        let base = ManaCost { generic: 2, colored: [0, 0, 1, 0, 0, 0] };
        let adjusted = Price::new(&base, 0).adjust_colors([-1, 0, -1, 0, 0]);
        assert_eq!(apply_generic_reduction(adjusted, 0).advice(), ([0; 6], 2));
        let extra = ManaCost { generic: 0, colored: [2, 0, 0, 0, 0, 0] };
        assert_eq!(apply_generic_reduction(adjusted.add_fixed(&extra), 1).advice(),
            ([1, 0, 0, 0, 0, 0], 1));
        assert_eq!(apply_generic_reduction(adjusted.adjust_colors([0, 0, 1, 0, 0]), 0).advice(),
            ([0, 0, 1, 0, 0, 0], 2));
    }

    #[test]
    fn affected_spell_controller_filters_and_applies_increase_before_reduction() {
        assert!(modifier_applies_to_caster(
            AffectedSpellController::SourceController,
            SeatId(0),
            SeatId(0),
        ));
        assert!(!modifier_applies_to_caster(
            AffectedSpellController::SourceController,
            SeatId(0),
            SeatId(1),
        ));
        assert!(!modifier_applies_to_caster(
            AffectedSpellController::Opponents,
            SeatId(0),
            SeatId(0),
        ));
        assert!(modifier_applies_to_caster(
            AffectedSpellController::Opponents,
            SeatId(0),
            SeatId(1),
        ));
        assert!(modifier_applies_to_caster(
            AffectedSpellController::AllPlayers,
            SeatId(0),
            SeatId(0),
        ));
        assert!(modifier_applies_to_caster(
            AffectedSpellController::AllPlayers,
            SeatId(0),
            SeatId(1),
        ));

        let base = ManaCost {
            generic: 0,
            colored: [0, 1, 0, 0, 0, 0],
        };
        // Increase {+1} before reduction {-1} yields {U} (not {0} generic ignored then +1).
        let taxed_and_reduced = ordered_total_mana_price(&base, 0, 1, 1, None);
        assert_eq!(taxed_and_reduced.advice(), ([0, 1, 0, 0, 0, 0], 0));
    }
}
