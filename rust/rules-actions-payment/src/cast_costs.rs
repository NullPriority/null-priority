//! Timing, prospective spell facts and frozen total cost.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

mod declared_targets;
mod opponent_limits;

use crate::data_ext::CardDefinitionExt as _;
use crate::host::{ActionsPaymentHost, AdditionalCastDiscount, CastPath, HarmonizeChoice, OriginAuthority};
use crate::game::actions::payment::Price;
use crate::game::actions::resources::{SpendContext, SpendScope};
use crate::game::actions::{PriorityContext, definition};
use crate::game::artifacts::action_targets::AffectedSpellController;
use crate::game::artifacts::cost::CostPaymentModifier;
use crate::game::artifacts::object_predicate::{DamageHistoryFilter, StackItemFilter, TargetPredicateFilter};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardDefinition, CardType, Catalog,
    CastCostModifier, CastPermission, ManaColor, ManaCost, ObjectPredicate,
};
use crate::game::events::{DamageTarget, EventKind, event_time, has_event_time, journal};
use crate::game::layers::{
    CastingSubject, CharacteristicRead, MatchContext, ReadStage,
};
use crate::game::scheduler::{StackEntry, StackKind, stack};
use std::collections::BTreeSet;

use crate::game::state::{Card, FaceState, ObjectRef, PermittedPlayPrice, Player, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Offer, Target};

#[derive(Clone)]
pub struct CastQuote<'a> {
    pub ability: std::borrow::Cow<'a, AbilityDefinition>,
    pub price: Price,
    pub before_reduction: Price,
    pub reduction: i64,
    pub minimum_mana_floor: u16,
    pub spend_scope: SpendScope,
    pub default_destination: Zone,
    pub path: CastPath,
    pub printed_symbol: Option<crate::game::artifacts::cost::PrintedSymbolPayment>,
    pub offering: Option<crate::game::actions::offering::Choice>,
    pub harmonize: Option<HarmonizeChoice>,
    pub colored_life_sources: Vec<crate::game::actions::colored_life::Authority>,
    pub static_payments: Vec<crate::game::artifacts::static_payment::StaticCastPaymentSource>,
}

impl CastQuote<'_> {
    /// Only an admitted selected sacrifice can activate its cast-price term.
    pub fn with_bargain_reduction(mut self, selected: bool) -> Self {
        let amount = self.ability.costs.as_ref().and_then(|cost| cost.bargain.as_ref())
            .map_or(0, |bargain| bargain.generic_reduction);
        if selected && amount != 0 {
            self.reduction = self.reduction.saturating_add(i64::from(amount));
            self.price = self.adjust_total(self.before_reduction);
        }
        self
    }

    /// All mana additions supplied to this quote precede the fixed source floor.
    pub fn adjust_total(&self, base: Price) -> Price {
        self.adjust_total_with_life_reductions(base, [0; 5])
    }

    pub fn adjust_total_with_life_reductions(&self, base: Price, reductions: [i64; 5]) -> Price {
        let base = base.adjust_colors(reductions.map(|amount| -amount));
        let reduced = apply_generic_reduction(base, self.reduction);
        let reduced = self.offering.map_or(reduced, |payment| reduced.reduce_offering(payment.credit));
        apply_total_floor(reduced, i64::from(self.minimum_mana_floor))
    }

    pub fn payment_modifiers(&self, host: &dyn ActionsPaymentHost, state: &State, actor: SeatId) -> Vec<CostPaymentModifier> {
        let mut modifiers = host.payment_modifiers(
            state, actor, self.ability.costs.as_ref(),
        );
        for source in &self.static_payments {
            let modifier = source.grant.modifier();
            if !modifiers.contains(&modifier) {
                modifiers.push(modifier);
            }
        }
        modifiers
    }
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
        // The permission selects the zero printed base route, with its fixed alternative {2}.
        Some(PermittedPlayPrice::AirbendTwo) => 2,
        _ => 0,
    };
    let before = Price::new(base, prior).add_generic(increase).add_generic(tax);
    (before, apply_generic_reduction(before, reduction))
}

pub fn cast_quotes<'a>(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
) -> Result<Vec<CastQuote<'a>>, Error> {
    cast_quotes_with_targets(host, state, catalog, player, context, card, printed, &[])
}

pub fn cast_quotes_with_targets<'a>(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
    targets: &[Target],
) -> Result<Vec<CastQuote<'a>>, Error> {
    quotes_for_window(host, state, catalog, player, context, card, printed, targets, None)
}

pub fn quotes_for_window<'a>(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &'a CardDefinition,
    targets: &[Target],
    resolving: Option<crate::game::scheduler::child_cast::ChildMana>,
) -> Result<Vec<CastQuote<'a>>, Error> {
    let floor = active_mana_floor(host, state, catalog)?;
    let paths = if resolving.is_some() {
        host.cast_paths_for_window(state, catalog, player, context, card, printed, resolving)?
    } else {
        host.cast_source_paths(state, catalog, player, context, card, printed)?
    };
    if paths.is_empty() {
        return Ok(Vec::new());
    }
    let legendary_sorcery_enforced = state.rules_profile().action_modes().legendary_sorcery
        == np_rules_state_data::actions::LegendarySorceryRule::ControlledLegendaryEnabler;
    let disguise = crate::game::artifacts::cast_permissions::CastMethod::Disguise;
    let mut quotes = Vec::with_capacity(paths.len());
    let mut previous_face_quote = None;
    for path in paths {
        // Bestow changes the prospective types even for the same physical face.
        // Never reuse the ordinary creature quote for an Aura or vice versa.
        let bestow = path.method == crate::game::artifacts::cast_permissions::CastMethod::Bestow;
        let face_down = path.method == disguise;
        let key = (path.face, bestow, face_down);
        if previous_face_quote.as_ref().is_none_or(|(previous, _)| *previous != key) {
            let computed = generic_reduction(
                host, state, catalog, card, player, targets, path.face, bestow, face_down,
            )?;
            previous_face_quote = Some((key, computed));
        }
        let (_, (increase, reduction, colors, spend_scope, default_destination, ref colored_life_sources)) =
            *previous_face_quote.as_ref().expect("active path has its face and method quote");
        let secondary = match path.face {
            FaceState::Front => None,
            FaceState::Back => printed.secondary_face.as_ref(),
        };
        let is_legendary = secondary.map_or(printed.legendary, |face| face.legendary);
        let is_sorcery = secondary.map_or_else(
            || printed.has_type(CardType::Sorcery),
            |face| face.card_types.contains(&CardType::Sorcery),
        );
        if path.method != disguise
            && legendary_sorcery_enforced
            && is_legendary
            && is_sorcery
            && !controls_legendary_spell_enabler(host, state, catalog, player)?
        {
            continue;
        }
        let abilities = secondary.map_or(printed.abilities.as_slice(), |face| {
            face.abilities.as_slice()
        });
        let disguise_program = (path.method == disguise).then(|| host.disguise_spell_program());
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
        let ability: std::borrow::Cow<'a, AbilityDefinition> = match path.alternate_ability.as_deref() {
            None => match disguise_program {
                Some(program) => std::borrow::Cow::Owned(program),
                None => std::borrow::Cow::Borrowed(
                    secondary
                        .map_or_else(
                            || printed.spell_ability(),
                            |face| {
                                face.abilities
                                    .iter()
                                    .find(|ability| ability.kind == AbilityKind::Spell)
                            },
                        )
                        .ok_or_else(|| {
                            Error::new(ErrorCode::InvalidArtifact, "Missing native spell program")
                        })?,
                ),
            },
            Some(id) => std::borrow::Cow::Borrowed(
                abilities
                    .iter()
                    .find(|program| {
                        program.id == id
                            && matches!(
                                program.kind,
                                AbilityKind::OverloadedSpell { .. }
                                    | AbilityKind::CleavedSpell { .. }
                                    | AbilityKind::AwakenedSpell { .. }
                            )
                    })
                    .ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidArtifact,
                            if path.method == crate::game::artifacts::cast_permissions::CastMethod::Cleave {
                                "Missing bound cleaved spell program"
                            } else if path.method == crate::game::artifacts::cast_permissions::CastMethod::Awaken {
                                "Missing bound Awaken spell program"
                            } else {
                                "Missing bound overloaded spell program"
                            },
                        )
                    })?,
            ),
        };
        let ability_ref: &AbilityDefinition = &ability;
        let permission = path.permission().map(|id| {
            state.play_permission_for(player.id, card.reference())
                .filter(|(gid, _)| *gid == id)
                .map(|(_, price)| price)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Cast lost its quoted play permission"))
        }).transpose()?;
        let reduction = if path.method == crate::game::artifacts::cast_permissions::CastMethod::Flashback
            && has_commander_flashback(printed, path.face)
        {
            reduction.saturating_add(i64::from(host.commander_flashback_reduction(state, catalog, player.id)?))
        } else { reduction };
        let before_increase = if path.method == crate::game::artifacts::cast_permissions::CastMethod::GraveyardPaid
            && crate::game::artifacts::cast_permissions::graveyard_payment(printed, ability_ref)
                .is_some_and(|(_, _, _, creature_surcharge)| creature_surcharge)
        {
            let mut surcharge = 0i64;
            for &id in state.objects_in(player.id, Zone::Graveyard) {
                if id == card.reference().id {
                    continue;
                }
                let other = state.card(id)
                    .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Missing graveyard price operand"))?;
                if other.physical.is_some()
                    && host.current_characteristics(state, catalog, other.reference())?
                        .is_some_and(|facts| facts.has_type(CardType::Creature))
                {
                    surcharge += 1;
                }
            }
            increase + surcharge
        } else {
            increase
        };
        let (before_reduction, _) =
            quoted_prices(&path.base, prior, before_increase, reduction, permission);
        let spend_scope = match (card.zone, permission) {
            (Zone::Exile, Some(PermittedPlayPrice::PrintedAnyColor)) =>
                SpendScope::ExiledSpellAnyColor(spend_scope.context()),
            (Zone::Exile, Some(PermittedPlayPrice::PrintedAnyType)) =>
                SpendScope::ExiledSpellAnyType(spend_scope.context()),
            _ => spend_scope,
        };
        let before_reduction = before_reduction.adjust_colors(colors);
        let before_reduction = match ability.costs.as_ref().and_then(|spec| spec.per_target_mana.as_ref()) {
            Some(fee) => before_reduction.add_repetitions(&fee.mana, fee.charged_targets(targets.len())?),
            None => before_reduction,
        };
        let raw_price = apply_generic_reduction(before_reduction, reduction);
        let price = apply_total_floor(raw_price, i64::from(floor));
        let mut priced: std::borrow::Cow<'a, AbilityDefinition> = match ability {
            std::borrow::Cow::Borrowed(ab) => {
                crate::game::artifacts::cast_permissions::priced_spell(printed, ab, path.method)?
            }
            std::borrow::Cow::Owned(ref ab) => std::borrow::Cow::Owned(
                crate::game::artifacts::cast_permissions::priced_spell(printed, ab, path.method)?
                    .into_owned(),
            ),
        };
        if let Some(crate::game::scheduler::child_cast::ChildMana::Alternative { x_units, .. }) = resolving {
            let costs = priced.to_mut().costs.get_or_insert_with(Default::default);
            if (x_units > 0) != (costs.x_units > 0) {
                return Err(Error::new(ErrorCode::InvalidArtifact, "Child alternate X differs from the authored spell"));
            }
            costs.x_units = x_units;
            // The closed alternative base is the complete mana price.
            costs.extended_mana = None;
        }
        let static_payments = host.active_static_payment_grants(
            state, catalog, player.id, card, path.face, path.method,
        )?;
        if path.method == crate::game::artifacts::CastMethod::Harmonize {
            let with_tap = std::borrow::Cow::Owned(host.harmonize_priced_spell(printed, ability_ref, true)?);
            for tap in host.harmonize_choices(state, catalog, player.id, card.reference(), &with_tap)? {
                let reduced = reduction.saturating_add(i64::from(tap.power.max(0)));
                quotes.push(CastQuote {
                    ability: with_tap.clone(),
                    price: apply_total_floor(apply_generic_reduction(before_reduction, reduced), i64::from(floor)),
                    before_reduction,
                    reduction: reduced,
                    minimum_mana_floor: floor,
                    spend_scope,
                    default_destination,
                    path: path.clone(),
                    printed_symbol: None,
                    offering: None,
                    harmonize: Some(tap),
                    colored_life_sources: colored_life_sources.clone(),
                    static_payments: static_payments.clone(),
                });
            }
            quotes.push(CastQuote {
                ability: priced, price, before_reduction, reduction, minimum_mana_floor: floor,
                spend_scope, default_destination, path: path.clone(),
                printed_symbol: None,
                offering: None, harmonize: None, static_payments,
                colored_life_sources: colored_life_sources.clone(),
            });
        } else if path.method == crate::game::artifacts::CastMethod::Offering {
            for offering in crate::game::actions::offering::choices(host, state, catalog, player.id, card.reference(), &priced)? {
                quotes.push(CastQuote {
                    ability: priced.clone(),
                    price: apply_total_floor(raw_price.reduce_offering(offering.credit), i64::from(floor)),
                    before_reduction,
                    reduction,
                    minimum_mana_floor: floor,
                    spend_scope,
                    default_destination,
                    path: path.clone(),
                    printed_symbol: None,
                    offering: Some(offering),
                    harmonize: None,
                    colored_life_sources: colored_life_sources.clone(),
                    static_payments: static_payments.clone(),
                });
            }
        } else {
            let path_prepared = path.prepared();
            let path_method = path.method;
            let quote = CastQuote {
                ability: priced, price, before_reduction, reduction, minimum_mana_floor: floor,
                spend_scope, default_destination, path,
                offering: None,
                harmonize: None,
                colored_life_sources: colored_life_sources.clone(),
                static_payments,
                printed_symbol: None,
            };
            if (resolving.is_none() || resolving.is_some_and(|mana| mana.is_printed_face()))
                && !path_prepared
                && path_method == crate::game::artifacts::CastMethod::Printed
                && catalog.schema_version() >= 6
                && crate::game::actions::uses_native_prepayment_placement(state)
                && let Some(payments) = crate::game::actions::printed_symbol::branches(quote.ability.costs.as_ref())
            {
                for payment in payments {
                    if resolving.is_some_and(|mana| mana.printed_symbol() != Some(payment)) {
                        continue;
                    }
                    if !host.can_pay_life_with_catalog(
                        state, catalog, player.id, crate::game::actions::printed_symbol::life_cost(Some(payment)),
                    )? {
                        continue;
                    }
                    let mut branch = quote.clone();
                    branch.printed_symbol = Some(payment);
                    branch.before_reduction = crate::game::actions::printed_symbol::add_mana(before_reduction, payment);
                    branch.price = branch.adjust_total(branch.before_reduction);
                    quotes.push(branch);
                }
            } else {
                quotes.push(quote);
            }
        }
    }
    Ok(quotes)
}

pub fn offered_quote<'a>(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    ability: &str,
    offer: &Offer,
) -> Result<Option<CastQuote<'a>>, Error> {
    let Some(route) = host.offered_cast_route(offer) else {
        return Ok(None);
    };
    Ok(cast_quotes(
        host,
        state,
        catalog,
        player,
        context,
        card,
        definition(catalog, card)?,
    )?
    .into_iter()
    .find(|quote| quote.ability.id == ability && quote.path.offered_route() == route
        && quote.offering.is_none_or(|offering| crate::game::actions::offering::matches_offer(offer, offering.subject))
        && (quote.path.method != crate::game::artifacts::CastMethod::Harmonize
            || host.harmonize_matches_offer(offer, quote.harmonize))
        && host.prepared_cast_matches_offer(offer, quote.path.prepared_hybrid())
        && crate::game::actions::printed_symbol::matches_offer(offer, quote.printed_symbol)))
}

pub fn has_commander_flashback(card: &CardDefinition, face: FaceState) -> bool {
    let programs = match face {
        FaceState::Front => card.abilities.as_slice(),
        FaceState::Back => card.secondary_face.as_ref().map_or(&[][..], |back| back.abilities.as_slice()),
    };
    programs.iter().any(|program| matches!(program.kind, AbilityKind::CastPermission {
        permission: CastPermission::CommanderFlashback { .. }
    }))
}

/// Apply generic reductions without touching colored pips.
#[allow(dead_code)]
pub fn apply_generic_reduction(price: Price, reduction: i64) -> Price {
    let current_generic = i64::try_from(price.advice().1).unwrap_or(i64::MAX);
    price.reduce_generic(reduction.max(0).min(current_generic))
}

/// Full CR 601.2f total-cost ordering:
/// 1. Base or chosen alternate mana cost
/// 2. Additional fixed mana costs (e.g. Kicker, Buyback, addons)
/// 3. Commander tax and other generic increases
/// 4. Generic reductions (clamped so generic >= 0 and colored pips stay intact)
/// 5. Minimum total mana floor (e.g. Trinisphere), clamped >= 0.
pub fn ordered_total_mana_price_with_additional(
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
    apply_total_floor(price, minimum_total_floor.unwrap_or_default())
}

fn apply_total_floor(price: Price, floor: i64) -> Price {
    let (colored, generic) = price.advice();
    let total = colored.into_iter().map(i64::from).fold(
        i64::try_from(generic).unwrap_or(i64::MAX), i64::saturating_add,
    );
    price.add_generic(floor.saturating_sub(total).max(0))
}

fn active_mana_floor(host: &dyn ActionsPaymentHost, state: &State, catalog: &Catalog) -> Result<u16, Error> {
    if catalog.schema_version() < 6 {
        return Ok(0);
    }
    let _frame = CharacteristicRead::new(host, state, catalog);
    let mut floor = 0;
    for source in state.battlefield().filter(|card| !card.tapped && !card.phased_out) {
        let Some(active) = host.active_source_abilities(state, catalog, source.reference())? else { continue; };
        for ability in active.programs {
            if let AbilityKind::UntappedSpellManaFloor { minimum } = ability.kind
                && let Some(owner_def) = catalog.card(&active.registry_owner)
                && host.component_ability_active(state, catalog, source, owner_def, &ability.id)
            {
                floor = floor.max(minimum);
            }
        }
    }
    Ok(floor)
}

/// CR 601.2f total-cost ordering helper: base/alternate cost -> commander tax &
/// generic increases -> generic reductions (never lowering colored pips) ->
/// optional minimum total floor (e.g. Trinisphere).
pub fn ordered_total_mana_price(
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
    host: &dyn ActionsPaymentHost,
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
            host.read_quantity_wide(state, catalog, quantity, context, stage)?.ok_or_else(|| {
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
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    predicate: &ObjectPredicate,
    context: MatchContext,
    targets: &[Target],
) -> Result<bool, Error> {
    if targets.is_empty() {
        return Ok(false);
    }
    let frame = CharacteristicRead::new(host, state, catalog);
    for target in targets {
        if let Target::Stack { stack: id } = *target
            && let Some(TargetPredicateFilter::StackItem(
                filter @ StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(_),
            )) = predicate.target_predicate
        {
            if let Some(entry) = stack(state).iter().find(|entry| entry.id == id)
                && host.stack_item_targets_match(
                    state, catalog,
                    crate::host::TargetContext {
                        actor: context.controller, source: context.source, source_stack: None,
                    },
                    entry,
                    filter,
                )?
            {
                return Ok(true);
            }
            continue;
        }
        let Target::Object { object } = *target else {
            continue;
        };
        let Ok(card) = state.object(object) else {
            continue;
        };
        let Some(facts) = frame.current(object)? else {
            continue;
        };
        if !host.matches_with_state(state, catalog, card, &facts, predicate, context) {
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

fn spell_has_x_cost(ability: &AbilityDefinition) -> bool {
    ability.costs.as_ref().is_some_and(|cost|
        cost.x_units > 0 || cost.extended_mana.as_ref().is_some_and(|mana| mana.x_count > 0))
}

fn is_first_own_x_spell(host: &dyn ActionsPaymentHost, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> {
    if !has_event_time(state) {
        return Err(Error::new(ErrorCode::InvalidState, "first X spell requires committed cast times"));
    }
    for row in journal(state) {
        let EventKind::SpellCast { seat, ability, .. } = &row.kind else { continue; };
        if *seat != actor
            || event_time(state, row.id).is_none_or(|stamp| stamp.turn_sequence != state.turn_sequence())
            || *ability == host.disguise_spell_program().id
        {
            continue;
        }
        if host.cast_has_printed_x(catalog, ability) {
            return Ok(false);
        }
    }
    Ok(true)
}

fn is_first_face_down_creature_cast(host: &dyn ActionsPaymentHost, state: &State, caster: SeatId) -> Result<bool, Error> {
    let concealed_ability = &host.disguise_spell_program().id;
    let already_cast = host.current_turn_events(state)?.iter().any(|event| {
        matches!(&event.kind, EventKind::SpellCast { seat, ability, facts: Some(facts), .. }
            if *seat == caster && ability == concealed_ability && facts.has_type(CardType::Creature))
    });
    Ok(!already_cast)
}

fn is_first_matching_spell(
    host: &dyn ActionsPaymentHost,
    state: &State, caster: SeatId, predicate: &ObjectPredicate, context: MatchContext,
) -> Result<bool, Error> {
    if !has_event_time(state) {
        return Err(Error::new(ErrorCode::InvalidState, "spell ordinal requires timed casts"));
    }
    for row in journal(state) {
        let EventKind::SpellCast { seat, source, facts, .. } = &row.kind else { continue; };
        if *seat != caster || event_time(state, row.id).is_none_or(|stamp| stamp.turn_sequence != state.turn_sequence()) {
            continue;
        }
        let facts = facts.as_ref().filter(|facts| facts.reference == *source && facts.controller == caster)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "matching spell ordinal lacks committed cast facts"))?;
        if host.matches_facts(facts, predicate, context) {
            return Ok(false);
        }
    }
    Ok(true)
}

fn controlled_creature_type_discount(
    host: &dyn ActionsPaymentHost,
    state: &State, catalog: &Catalog, caster: SeatId, unit: u16, maximum: u16,
) -> Result<i64, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    let creature_types = np_card_program::vocabulary::CREATURE_SUBTYPES;
    let mut kinds = BTreeSet::new();
    for permanent in state.battlefield().filter(|card| card.controller == caster && !card.phased_out) {
        let Some(facts) = frame.current(permanent.reference())? else { continue; };
        if facts.has_type(CardType::Creature) {
            if facts.all_creature_types {
                kinds.extend(creature_types.iter().copied().map(str::to_owned));
                break;
            }
            kinds.extend(facts.subtypes.iter().map(|kind| kind.to_ascii_lowercase()).filter(|kind|
                creature_types.binary_search(&kind.as_str()).is_ok()));
        }
    }
    Ok(((kinds.len() as i64) * i64::from(unit)).min(i64::from(maximum)))
}

fn generic_reduction(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    card: &Card,
    player: &Player,
    targets: &[Target],
    face: FaceState,
    bestow: bool,
    face_down: bool,
) -> Result<(i64, i64, [i64; 5], SpendScope, Zone, Vec<crate::game::actions::colored_life::Authority>), Error> {
    let casting = || {
        let subject = CastingSubject {
            source: card.reference(),
            actor: player.id,
            origin: card.zone,
        };
        if face_down {
            host.prospective_disguise_facts(state, catalog, subject)
        } else {
            host.casting_characteristics_for_method(state, catalog, subject, face, bestow)
        }
    };
    let preparing_inset = card.zone == Zone::Battlefield && face == FaceState::Back;
    let mut subject = (catalog.schema_version() >= 4).then(casting).transpose()?;
    let default_destination = match subject.as_ref() {
        Some(facts) => spell_destination(|kind| facts.has_type(kind)),
        None => {
            let printed = definition(catalog, card)?;
            spell_destination(|kind| printed.has_type(kind))
        }
    };
    let printed_cost_has_x = if face_down || subject.is_none() {
        false
    } else {
        let printed = definition(catalog, card)?;
        let primary = printed.spell_ability();
        let secondary = printed.secondary_face.as_ref().and_then(|face| face.abilities.iter()
            .find(|ability| ability.kind == AbilityKind::Spell));
        match face {
            FaceState::Front => primary,
            FaceState::Back => secondary,
        }.and_then(|program| program.costs.as_ref()).is_some_and(|cost| cost.x_units > 0)
    };
    let spend_scope = match subject.as_ref() {
        Some(facts) => SpendScope::Context(
            SpendContext::spell(
                facts.types.iter().copied(),
                facts.colors.iter().copied(),
                card.zone,
                false,
            )
            .with_spell_identity(
                facts.legendary,
                facts.has_keyword(crate::game::artifacts::Keyword::Devoid),
                preparing_inset || card.owner == player.id,
            )
            .with_subtypes(facts.subtypes.iter().map(String::as_str))
            .with_all_creature_types(facts.all_creature_types)
            .with_prospective_cast(face_down, facts.mana_value, printed_cost_has_x)
            .with_own_commander(!preparing_inset && card.owner == player.id && card.commander.is_some()),
        ),
        None => SpendScope::Other,
    };
    let mut colors = [0i64; 5];
    let mut total_increase = 0i64;
    let mut colored_life_sources = Vec::new();
    let mut total_reduction = 0i64;
    let ambient = state
        .battlefield()
        .filter(|source| {
            !source.phased_out
                && !source.face_down
                && state.synthetic_token_form(source.reference()).is_none()
        })
        .map(|source| (source, false));
    for (source, own_spell) in (!face_down && !preparing_inset).then_some((card, true)).into_iter().chain(ambient) {
        let source_def = definition(catalog, source)?;
        for ability in source_def.live_programs(source) {
            let AbilityKind::CastCost { modifier } = &ability.kind else {
                continue;
            };
            if !own_spell
                && !host.component_ability_active(
                    state,
                    catalog,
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
            let controller = if own_spell { player.id } else { source.controller };
            if !modifier_applies_to_caster(modifier.affected_controller, controller, player.id)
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
                if !host.public_effect_condition_holds(
                    state, catalog, condition, condition_context, None,
                )? {
                    continue;
                }
            }
            if let Some(target_condition) = &modifier.target_condition {
                if !own_spell
                    && !CharacteristicRead::new(host, state, catalog)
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
                    host,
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
            if host.matches_facts(facts, &modifier.predicate, context) {
                use crate::game::artifacts::action_targets::CastPriceRule;
                if !own_spell && modifier.rule.is_some()
                    && !CharacteristicRead::new(host, state, catalog)
                        .ability_available(source.reference(), &ability.id)?
                {
                    continue;
                }
                match &modifier.rule {
                    Some(CastPriceRule::OptionalLifeColoredReduction { color }) => {
                        colored_life_sources.push(crate::game::actions::colored_life::Authority {
                            source: source.reference(), ability: ability.id.clone(), color: *color,
                        });
                        continue;
                    }
                    Some(CastPriceRule::AuraOnAttachedObject) => {
                        if !declared_targets::includes_attached_object(state, source, targets) {
                            continue;
                        }
                    }
                    Some(CastPriceRule::InstantOrSorceryTargetColors { reduction }) => {
                        if !declared_targets::includes_instant_or_sorcery(host, state, catalog, targets)? {
                            continue;
                        }
                        for (total, amount) in colors.iter_mut().zip(reduction) {
                            *total = total.saturating_sub(i64::from(*amount));
                        }
                    }
                    Some(CastPriceRule::DistinctTargets { creatures_only }) => {
                        let count = declared_targets::distinct_count(host, state, catalog, targets, *creatures_only)?;
                        total_increase = total_increase.saturating_add(count.saturating_mul(i64::from(modifier.generic_increase)));
                        total_reduction = total_reduction.saturating_add(count.saturating_mul(i64::from(modifier.generic_reduction)));
                        continue;
                    }
                    Some(CastPriceRule::NotCastersTurn) if state.active_player() == player.id => continue,
                    Some(CastPriceRule::ChosenCreatureType { colored_reduction }) => {
                        let Some(chosen) = state.chosen_creature_type(source.reference()) else {
                            continue;
                        };
                        if !facts.all_creature_types && !facts.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case(chosen)) {
                            continue;
                        }
                        for (total, reduction) in colors.iter_mut().zip(colored_reduction) {
                            *total = total.saturating_sub(i64::from(*reduction));
                        }
                    }
                    Some(CastPriceRule::OpponentColorlessLandCount) => {
                        let count = host.opponent_colorless_land_count(
                            state, catalog, player.id,
                        )?;
                        total_reduction = total_reduction.saturating_add(i64::from(count));
                        continue;
                    }
                    Some(CastPriceRule::ControllerCommanderCasts) => {
                        let count = player.commander_casts.values()
                            .fold(0i64, |total, &casts| total.saturating_add(i64::from(casts)));
                        total_reduction = total_reduction.saturating_add(count);
                        continue;
                    }
                    Some(CastPriceRule::ControllerLifeBelowStart) => {
                        let missing = i64::from(state.config().starting_life) - i64::from(player.life);
                        total_reduction = total_reduction.saturating_add(
                            missing.max(0).saturating_mul(i64::from(modifier.generic_reduction)),
                        );
                        continue;
                    }
                    Some(CastPriceRule::BattlefieldAndPlayerCounters) => {
                        let mut count = 0i64;
                        for active in state.players.as_slice().iter().filter(|seat| seat.in_game) {
                            let total = state.player_counter_total(active.id)?;
                            count = count.saturating_add(i64::try_from(total).unwrap_or(i64::MAX));
                        }
                        for permanent in state.battlefield().filter(|card| !card.phased_out) {
                            for amount in permanent.counters.values() {
                                count = count.saturating_add(i64::from(*amount));
                            }
                        }
                        total_reduction = total_reduction.saturating_add(
                            count.saturating_mul(i64::from(modifier.generic_reduction)),
                        );
                        continue;
                    }
                    Some(CastPriceRule::OpponentBattlefieldCountAdvantage { card_type, minimum }) => {
                        let (own, maximum) = public_battlefield_count_pair(host, state, catalog, player.id, *card_type)?;
                        if maximum.saturating_sub(own) < i64::from(*minimum) {
                            continue;
                        }
                    }
                    Some(CastPriceRule::MaximumOpponentBattlefieldCount { card_type }) => {
                        let (_, maximum) = public_battlefield_count_pair(host, state, catalog, player.id, *card_type)?;
                        total_reduction = total_reduction.saturating_add(
                            maximum.saturating_mul(i64::from(modifier.generic_reduction)),
                        );
                        continue;
                    }
                    Some(CastPriceRule::OpponentWithoutBasicLand) => {
                        if !opponent_limits::land_threshold(host, state, catalog, player.id, None)? {
                            continue;
                        }
                    }
                    Some(CastPriceRule::OpponentLandThreshold { minimum }) => {
                        if !opponent_limits::land_threshold(host, state, catalog, player.id, Some(*minimum))? {
                            continue;
                        }
                    }
                    Some(CastPriceRule::OpponentGraveyardThreshold { minimum }) => {
                        let condition = crate::game::artifacts::quantity::PublicCondition::OpponentGraveyardCountAtLeast {
                            minimum: *minimum,
                        };
                        if !host.public_condition_holds(state, catalog, &condition, context, None)? {
                            continue;
                        }
                    }
                    Some(CastPriceRule::OpponentWithEmptyHand) => {
                        if !state.players.as_slice().iter().any(|opponent| {
                            opponent.in_game && opponent.id != player.id
                                && state.objects_in(opponent.id, Zone::Hand).is_empty()
                        }) {
                            continue;
                        }
                    }
                    Some(CastPriceRule::OpponentCastTwoSpells) => {
                        if !has_event_time(state) {
                            return Err(Error::new(ErrorCode::InvalidState, "opponent cast threshold requires timed casts"));
                        }
                        if state.players.as_slice().iter().any(|opponent| {
                            opponent.in_game && opponent.id != player.id
                                && journal(state).iter().filter(|row| {
                                    matches!(row.kind, EventKind::SpellCast { seat, .. } if seat == opponent.id)
                                        && event_time(state, row.id).is_some_and(|stamp| stamp.turn_sequence == state.turn_sequence())
                                }).take(2).count() == 2
                        }) {
                            colors[ManaColor::Blue.index()] = colors[ManaColor::Blue.index()].saturating_sub(1);
                        }
                    }
                    Some(CastPriceRule::ColoredPerObject { color }) => {
                        let quantity = modifier.quantity.as_ref().ok_or_else(|| {
                            Error::new(ErrorCode::InvalidArtifact, "colored per-object reduction requires a quantity")
                        })?;
                        let stage = if quantity.needs_completed_stats() {
                            ReadStage::Complete
                        } else {
                            ReadStage::StablePublic
                        };
                        let units = host.read_quantity_wide(state, catalog, quantity, context, stage)?
                            .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "colored reduction count is unavailable"))?;
                        colors[color.index()] = colors[color.index()].saturating_sub(units.max(0));
                        continue;
                    }
                    Some(CastPriceRule::FirstFaceDownCreature) => {
                        if !face_down || !is_first_face_down_creature_cast(host, state, player.id)? {
                            continue;
                        }
                    }
                    Some(CastPriceRule::FirstOwnXSpell) => {
                        let printed = definition(catalog, card)?;
                        let subject = match face {
                            FaceState::Front => printed.spell_ability(),
                            FaceState::Back => printed.secondary_face.as_ref().and_then(|back|
                                back.abilities.iter().find(|program| program.kind == AbilityKind::Spell)),
                        };
                        if face_down || !subject.is_some_and(spell_has_x_cost)
                            || !is_first_own_x_spell(host, state, catalog, player.id)?
                        {
                            continue;
                        }
                    }
                    Some(CastPriceRule::FirstMatchingSpell) => {
                        if !is_first_matching_spell(host, state, player.id, &modifier.predicate, context)? {
                            continue;
                        }
                    }
                    Some(CastPriceRule::ControlledCreatureTypes { maximum }) => {
                        total_reduction = total_reduction.saturating_add(controlled_creature_type_discount(
                            host, state, catalog, player.id, modifier.generic_reduction, *maximum,
                        )?);
                        continue;
                    }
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
                    Some(CastPriceRule::AdventurePermanent) => {
                        let definition = definition(catalog, card)?;
                        if face != FaceState::Front || face_down
                            || definition.layout != crate::game::artifacts::CardLayout::Adventure
                            || !definition.secondary_face.as_ref().is_some_and(|adventure|
                                adventure.card_types.iter().any(|kind|
                                    matches!(kind, CardType::Instant | CardType::Sorcery)))
                        {
                            continue;
                        }
                    }
                    Some(CastPriceRule::Colored { adjustment }) => {
                        for (total, delta) in colors.iter_mut().zip(adjustment) {
                            *total = total.saturating_add(i64::from(*delta));
                        }
                    }
                    Some(CastPriceRule::IndependentThresholds { conditions }) => {
                        for condition in conditions.iter() {
                            if host.public_condition_holds(state, catalog, condition, context, None)? {
                                total_reduction = total_reduction.saturating_add(1);
                            }
                        }
                        continue;
                    }
                    _ => {}
                }
                let (increase, reduction) =
                    evaluate_modifier_delta(host, state, catalog, modifier, context)?;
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
        let frame = CharacteristicRead::new(host, state, catalog);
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
        let granted = host.next_spell_cost_reduction(state, player.id, facts, face_down);
        total_reduction = total_reduction.saturating_add(granted);
    }
    colored_life_sources.sort();
    Ok((total_increase, total_reduction, colors, spend_scope, default_destination, colored_life_sources))
}

fn public_battlefield_count_pair(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    caster: SeatId,
    card_type: CardType,
) -> Result<(i64, i64), Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    let mut counts = std::collections::BTreeMap::<SeatId, i64>::new();
    for card in state.battlefield().filter(|card| !card.phased_out) {
        if frame.current(card.reference())?.is_some_and(|facts| facts.has_type(card_type)) {
            let count = counts.entry(card.controller).or_default();
            *count = count.saturating_add(1);
        }
    }
    let maximum = state.players.as_slice().iter().filter(|seat| seat.in_game && seat.id != caster)
        .filter_map(|seat| counts.get(&seat.id).copied()).max().unwrap_or(0);
    Ok((counts.get(&caster).copied().unwrap_or(0), maximum))
}

fn controls_legendary_spell_enabler(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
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

#[derive(Clone, Copy)]
pub struct BuybackPrice<'a> {
    pub mana: ManaCost,
    pub graveyard_resolution: bool,
    pub additional: &'a [crate::game::artifacts::cast_permissions::BuybackAdditionalCost],
}

impl BuybackPrice<'_> {
    pub fn life(self) -> u32 {
        use crate::game::artifacts::cast_permissions::BuybackAdditionalCost;
        match self.additional.first() {
            Some(BuybackAdditionalCost::LifePayment { amount }) => *amount,
            _ => 0,
        }
    }

    pub fn for_quote(self, quote: &CastQuote<'_>) -> bool {
        if self.additional.is_empty() {
            return quote.default_destination == Zone::Battlefield
                || (quote.default_destination == Zone::Graveyard && self.graveyard_resolution);
        }
        quote.default_destination == Zone::Graveyard && quote.ability.costs.is_none()
    }

    pub fn object_spec(self) -> crate::game::artifacts::cost::CostSpec {
        use crate::game::artifacts::cast_permissions::BuybackAdditionalCost;
        let mut spec = crate::game::artifacts::cost::CostSpec::default();
        for term in self.additional {
            match term {
                BuybackAdditionalCost::Selected { term } => spec.objects.push(
                    crate::game::artifacts::cost::ObjectCost::Selected { term: term.clone() },
                ),
                BuybackAdditionalCost::RandomDiscard { count } => spec.random_discard = *count,
                BuybackAdditionalCost::LifePayment { .. } => {}
            }
        }
        spec
    }

    pub fn paid_ability<'a>(self, mut ability: std::borrow::Cow<'a, AbilityDefinition>)
        -> Result<std::borrow::Cow<'a, AbilityDefinition>, Error>
    {
        if self.additional.is_empty() { return Ok(ability); }
        if ability.costs.is_some() {
            return Err(Error::new(ErrorCode::InvalidState, "Buyback overlaps another supplemental spell price"));
        }
        let spec = self.object_spec();
        if !spec.objects.is_empty() || spec.random_discard != 0 {
            ability.to_mut().costs = Some(spec);
        }
        Ok(ability)
    }
}

/// Resolve the sole optional printed Buyback price on the selected cast face.
pub fn buyback_price(version: u16, printed: &CardDefinition, face: FaceState)
    -> Option<BuybackPrice<'_>>
{
    if version < 6 { return None; }
    let (types, abilities) = match face {
        FaceState::Front => (&printed.card_types, &printed.abilities),
        FaceState::Back => {
            let face = printed.secondary_face.as_ref()?;
            (&face.card_types, &face.abilities)
        }
    };
    let mut permissions = abilities.iter().filter_map(|ability| match &ability.kind {
        AbilityKind::CastPermission { permission: permission @ CastPermission::Buyback { .. } } => {
            Some(permission)
        }
        _ => None,
    });
    let (mana, additional) = permissions.next()?.buyback_live_price()?;
    let graveyard_resolution = types.iter().any(|kind| matches!(kind, CardType::Instant | CardType::Sorcery));
    if permissions.next().is_some() || types.contains(&CardType::Land)
        || (!additional.is_empty() && !graveyard_resolution)
    {
        return None;
    }
    Some(BuybackPrice { mana, additional, graveyard_resolution })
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
pub fn spell_default_destination(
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
    // Copies have no paid cast receipt, so use the registered face of the
    // exact copied program rather than reclassifying the other half.
    let secondary = printed.secondary_face.as_ref().filter(|face| {
        entry.object.program.ability.as_deref().is_some_and(|id|
            face.abilities.iter().any(|ability| ability.id == id))
    });
    Ok(spell_destination(|kind| secondary.map_or_else(
        || printed.has_type(kind),
        |face| face.card_types.contains(&kind),
    )))
}

/// Single authoritative candidate check shared by Escape offering,
/// announcement validation, and commitment.
pub fn escape_candidate_is_valid(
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

pub fn can_pay_escape_graveyard_cost(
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
pub fn validate_escape_graveyard_cost(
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
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    #[ignore = "requires full np-rules-native"]
    fn cleave_price_keeps_permission_tax_and_increases_through_commit() {
        #[cfg(any())]
        {
            use crate::host::OriginAuthority;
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
                    offering: None,
                    harmonize: None, printed_symbol: None, colored_life_sources: Vec::new(),
                    static_payments: vec![],
                    ability: std::borrow::Cow::Borrowed(&ability), price, before_reduction, reduction: 1, minimum_mana_floor: 0,
                    spend_scope: SpendScope::Other, default_destination: Zone::Graveyard,
                    path: CastPath {
                        method: CastMethod::Cleave, authority: OriginAuthority::Ordinary, base,
                        alternate_ability: Some(ability.id.clone()), face: FaceState::Front,
                    },
                };
                assert_eq!(quote.price.advice(), ([0, 1, 0, 0, 0, 0], expected));
                let actual = Terms::default().checked_price(&quote).unwrap();
                assert_eq!(actual.advice(), quote.price.advice());
                let reduced = quoted_prices(&base, 0, 2, 99, permission).1;
                assert_eq!(reduced.advice(), ([0, 1, 0, 0, 0, 0], 0));
            }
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
