//! Battlefield activation submodule: `payment_window`.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

#[allow(unused_imports)]
use crate::game::artifacts::CardDefinitionExt as _;
#[allow(unused_imports)]
use std::collections::BTreeSet;

#[allow(unused_imports)]
use crate::actions::funding::{FundingGroup, FundingStep};
#[allow(unused_imports)]
use crate::actions::payment::{PaymentPlan, PaymentWindow, Price};
#[allow(unused_imports)]
use crate::actions::resources::{SpendContext, SpendScope};
#[allow(unused_imports)]
use crate::actions::{
    ActionOutcome, PaidCostReceipt, PriorityContext, TargetContext, choice_values, definition,
    live_player, reject,
};
#[allow(unused_imports)]
use crate::host::ActionsCastingHost;
#[allow(unused_imports)]
use crate::game::artifacts::action_targets::AffectedSpellController;
#[allow(unused_imports)]
use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
#[allow(unused_imports)]
use crate::game::artifacts::activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationPriceOption, ActivationRequirements,
    ActivationUseLimit, AttachmentActivation, ManaAdjustmentDirection, PaidActivationPrice,
};
#[allow(unused_imports)]
use crate::game::artifacts::cost::{CostSlotId, PaidObjectCost};
#[allow(unused_imports)]
use crate::game::artifacts::entry::BasicLandType;
#[allow(unused_imports)]
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationAbilityScope, ActivationAccess,
    ActivationCostModifier, ActivationResult, ActivationSubjectRelation,
    ActivationTargetCondition, ActivationTargetRelation, ActivationTiming, CardType, Catalog,
    CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput,
};
#[allow(unused_imports)]
use crate::game::effects::static_permissions::{StaticManaSpendingMode, StaticPermissionSource};
#[allow(unused_imports)]
use crate::game::events::{
    CounterDirection, DepartureCause, DepartureDemand, EventKind, PaidCounterRemoval,
    PaidDepartureKind, ResolvedCounterLeg, ZoneProposal, counter_name,
};
#[allow(unused_imports)]
use crate::game::layers::{CharacteristicRead, MatchContext, ReadStage};
#[allow(unused_imports)]
use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step, turn};
#[allow(unused_imports)]
use crate::game::state::{
    AttachmentTarget, Card, ManaSourceLot, ObjectRef, Player, PlayerCounterName,
    ReversibleManaStamp, SeatId, SpentManaPortion, State, Zone,
};
#[allow(unused_imports)]
use crate::game::wire::{
    Action, ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection,
};
#[allow(unused_imports)]
use super::*;

/// Two integer lanes describe every split without enumerating O(X²) bundles.
/// Their sum is the announced X, so no independently submitted cost can drift.
pub(crate) fn storage_slot(color: ManaColor) -> &'static str {
    ["storage_white", "storage_blue", "storage_black", "storage_red", "storage_green", "storage_colorless"][color.index()]
}

pub fn is_storage_slot(id: &str) -> bool {
    ManaColor::ALL[..5].iter().any(|color| storage_slot(*color) == id)
}

pub(crate) fn storage_range(color: ManaColor, maximum: u32) -> ChoiceSlot {
    crate::actions::payment::number_range_slot(storage_slot(color).into(), 1, 0, maximum, Some(0))
}

pub(crate) fn storage_split(
    colors: &[ManaColor],
    available: u32,
    selection: &Selection,
    complete: bool,
) -> Result<(ManaBundle, u32), Error> {
    let mut bundle = [0; 6];
    let mut remaining = available;
    for &color in colors {
        match choice_values(selection, storage_slot(color)) {
            [] if !complete => continue,
            [ChoiceValue::Number { value }] if *value <= remaining => {
                bundle[color.index()] = *value;
                remaining -= *value;
            }
            _ => return Err(reject("Mana allocation exceeds the live amount or lacks a color")),
        }
    }
    Ok((bundle, remaining))
}

/// The sum is either removable storage counters or an exact live output.
pub(crate) fn mana_allocation<'a>(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    spec: &'a ActivationSpec,
) -> Result<Option<(&'a [ManaColor], u32, bool)>, Error> {
    if let Some((amount, colors)) = spec.live_allocation() {
        let count = host.scalar_mana_live_amount(state, catalog, actor, source, amount)?;
        return Ok(Some((colors, count, true)));
    }
    if let Some(colors) = spec.allocated_storage_colors() {
        return Ok(Some((colors, state.counter_kind_count(source, CounterKind::Storage)?, false)));
    }
    Ok(None)
}

pub(crate) fn available_mana_modes(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    source: ObjectRef,
    output: &ManaOutput,
) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
    let mut modes = host.mana_modes(state, catalog, player.id, source, output)?;
    modes.retain(|(_, bundle)| pool_accepts(player, *bundle));
    Ok(modes)
}


pub(crate) fn read_mana_mode(
    player: &Player,
    modes: &[(ManaModeId, ManaBundle)],
    selection: &Selection,
) -> Result<(ManaModeId, ManaBundle), Error> {
    let choices = choice_values(selection, OUTPUT_SLOT);
    let selected = match (modes, choices) {
        ([only], []) => Some(*only),
        (_, [ChoiceValue::ManaOutput { mode }]) => modes
            .iter()
            .find(|(candidate, _)| candidate == mode)
            .copied(),
        _ => None,
    };
    selected
        .filter(|(_, bundle)| pool_accepts(player, *bundle))
        .ok_or_else(|| Error::new(ErrorCode::InvalidSelection, "Select an offered mana output"))
}

pub(crate) fn pool_accepts(player: &Player, bundle: ManaBundle) -> bool {
    player
        .mana
        .into_iter()
        .zip(bundle)
        .all(|(previous, added)| previous.checked_add(added).is_some())
}

pub fn window<'a>(host: &'a dyn ActionsCastingHost,
    state: &'a State,
    player: &'a Player,
    catalog: &'a Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    window_for_price(host,
        state,
        player,
        catalog,
        card,
        spec,
        &spec.cost.mana,
        0,
        0,
        None,
        discovered,
    )
}

pub(crate) fn window_for_price<'a>(host: &'a dyn ActionsCastingHost,
    state: &'a State,
    player: &'a Player,
    catalog: &'a Catalog,
    card: &Card,
    spec: &ActivationSpec,
    mana: &crate::game::artifacts::ManaCost,
    snow: u16,
    extra_generic: i64,
    declared_targets: Option<&[ObjectRef]>,
    discovered: &'a [FundingGroup],
) -> Result<PaymentWindow<'a>, Error> {
    let locally_adjusted = adjusted_activation_mana(host,
        state,
        catalog,
        player.id,
        card.reference(),
        *mana,
        spec.requirements.local_mana_adjustment.as_ref(),
        declared_targets,
    )?;
    let adjusted_mana = apply_global_activation_cost_modifiers(host,
        state,
        catalog,
        player.id,
        card.reference(),
        spec,
        locally_adjusted,
        declared_targets,
    )?;
    let mut adjusted_mana = adjusted_mana;
    if spec.requirements.pay_mana_of_source_chosen_color {
        let color = state.chosen_color(card.reference()).ok_or_else(||
            reject("Activation lacks its source's current chosen color"))?;
        debug_assert_eq!(extra_generic, 0, "chosen-color price has no variable addend");
        let slot = &mut adjusted_mana.colored[color.index()];
        *slot = slot.checked_add(adjusted_mana.generic).ok_or_else(||
            reject("Adjusted chosen-color payment exceeds the supported range"))?;
        adjusted_mana.generic = 0;
    }
    let spend_scope = if catalog.schema_version() >= 6 {
        let source_facts = CharacteristicRead::with_host(state, catalog, host).current(card.reference())?;
        let (source_types, source_subtypes, all_creature_types) = source_facts.as_ref()
            .map(|facts| (facts.types.as_slice(), facts.subtypes.as_slice(), facts.all_creature_types))
            .unwrap_or_default();
        SpendScope::Context(
            SpendContext::activated_ability(source_types.iter().copied())
                .with_activation_zone(card.zone)
                .with_subtypes(source_subtypes.iter().map(String::as_str))
                .with_all_creature_types(all_creature_types)
                .with_activation_spend_facts(
                    source_facts.as_ref().map(|facts| facts.colors.as_slice()),
                    spec.requirements.attachment == Some(AttachmentActivation::Equip),
                ),
        )
    } else {
        SpendScope::Other
    };
    PaymentWindow::for_player(host,
        state,
        player,
        catalog,
        spend_scope,
        Price::new(&adjusted_mana, 0)
            .with_snow(snow)
            .add_generic(extra_generic),
        discovered,
        (spec.cost.reserves_source() || spec.requirements.source_payment.is_some())
            .then_some(card.reference()),
        catalog.schema_version() == 1,
    )
}

pub(crate) fn price_value(option: ActivationPriceOption) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("price_{}", option.id.0),
    }
}

pub(crate) fn price_is_available(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    option: ActivationPriceOption,
    player: &Player,
) -> Result<bool, Error> {
    if option.snow != 0 && catalog.schema_version() < 6 {
        return Ok(false);
    }
    host.can_pay_life_with_catalog(state, catalog, player.id, option.life).map_err(Error::from)
}

pub(crate) fn selected_price(host: &dyn ActionsCastingHost,
    state: &State,
    catalog: &Catalog,
    spec: &ActivationSpec,
    player: &Player,
    selection: &Selection,
) -> Result<Option<ActivationPriceOption>, Error> {
    if !has_price_options(spec) {
        return Ok(None);
    }
    let [received] = choice_values(selection, PRICE_SLOT) else {
        return Err(reject("Select one issued activation price"));
    };
    for &option in &spec.requirements.price_options {
        if price_value(option) == *received && price_is_available(host, state, catalog, option, player)? {
            return Ok(Some(option));
        }
    }
    Err(reject("The selected activation price is unavailable"))
}

fn validate_price_option_receipt(
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
    paid: &PaidCostReceipt,
    choice: PaidActivationPrice,
    activation: &ActivationSpec,
    invalid: impl Fn() -> Error,
) -> Result<(), Error> {
    let price = activation
        .requirements
        .price_options
        .get(usize::from(choice.option.0))
        .filter(|price| price.id == choice.option)
        .ok_or_else(&invalid)?;
    let expected_total = u64::from(price.mana.generic)
        + u64::from(price.snow)
        + price.mana.colored.into_iter().map(u64::from).sum::<u64>();
    if paid
        .mana_spent
        .iter()
        .zip(price.mana.colored)
        .any(|(&spent, fixed)| spent < u32::from(fixed))
        || paid.mana_spent.into_iter().map(u64::from).sum::<u64>() != expected_total
    {
        return Err(invalid());
    }
    if price.snow > 0
        && state.rules_profile().edition()
            == crate::game::rules_profile::RulesEdition::StateAuthority
    {
        let snow_spent: u64 = paid
            .spent_sources
            .iter()
            .filter(|portion| {
                portion.production_event.is_some_and(|event_id| {
                    crate::game::events::event_at(state, event_id).is_some_and(|event| {
                        matches!(
                            &event.kind,
                            EventKind::ManaProduced { snow: true, .. }
                                | EventKind::TriggeredManaProduced { snow: true, .. }
                        )
                    })
                })
            })
            .map(|portion| portion.amounts.into_iter().map(u64::from).sum::<u64>())
            .sum();
        if snow_spent < u64::from(price.snow) {
            return Err(invalid());
        }
    }
    match (price.life, choice.life_payment) {
        (0, None) => Ok(()),
        (amount, Some(id))
            if amount != 0
                && entry.action_announcement.is_some_and(|announced| id.0 < announced.0)
                && crate::game::events::event_at(state, id).is_some_and(|event| {
                    matches!(
                        &event.kind,
                        EventKind::ActivationLifePaid {
                            seat,
                            source,
                            ability,
                            amount: observed,
                        } if *seat == paid.payer
                            && *source == paid.announced_source
                            && *ability == paid.ability
                            && *observed == amount
                    )
                }) =>
        {
            Ok(())
        }
        _ => Err(invalid()),
    }
}

pub fn validate_paid_activation_price(host: &dyn ActionsCastingHost,
    state: &State,
    entry: &crate::game::scheduler::StackEntry,
    ability: &AbilityDefinition,
) -> Result<(), Error> {
    let invalid = || {
        Error::new(
            ErrorCode::InvalidState,
            "Activation price does not match its committed receipt",
        )
    };
    let paid = entry.paid_cost.as_ref();
    let choice = paid.and_then(|receipt| receipt.activation_price);
    let AbilityKind::Activated { activation } = &ability.kind else {
        if let Some(choice) = choice {
            let paid = paid.ok_or_else(invalid)?;
            let has_announced_x_life = ability
                .costs
                .as_ref()
                .is_some_and(crate::game::artifacts::cost::CostSpec::has_announced_x_life);
            // The cast-method validator checks the printed amount, event and origin.
            let has_permission_life = entry.object.kind == StackKind::Spell
                && matches!(paid.declaration.cast_method,
                    crate::game::artifacts::cast_permissions::CastMethod::Flashback
                    | crate::game::artifacts::cast_permissions::CastMethod::GraveyardPaid);
            let has_paid_life_kicker = entry.object.kind == StackKind::Spell
                && matches!(ability.kind, AbilityKind::Spell) && paid.declaration.kicker_paid
                && ability.costs.as_ref().is_some_and(|cost| cost.kicker_life.is_some());
            if !has_announced_x_life && !has_permission_life && !has_paid_life_kicker {
                return Err(invalid());
            }
            let base_required = host
                .validate_life_payment_receipt(paid, ability.costs.as_ref())
                .map_err(|_| invalid())?;
            let Some(event_id) = choice.life_payment else {
                return Err(invalid());
            };
            if event_id.0 == 0 || choice.option.0 != 0 {
                return Err(invalid());
            }
            if !has_permission_life && base_required == 0 {
                return Err(invalid());
            }
            if paid.payer != entry.object.controller {
                return Err(invalid());
            }
            if !entry
                .action_announcement
                .is_some_and(|announced| event_id.0 < announced.0)
            {
                return Err(invalid());
            }
            let observed = crate::game::events::event_at(state, event_id).and_then(|event| {
                match &event.kind {
                    EventKind::LifeChanged { seat, delta } if *seat == paid.payer && *delta < 0 => {
                        u32::try_from(-i64::from(*delta)).ok()
                    }
                    EventKind::LifeLost { seat, amount, .. } if *seat == paid.payer => {
                        Some(*amount)
                    }
                    _ => None,
                }
            });
            let Some(observed) = observed else {
                return Err(invalid());
            };
            if observed == 0 || observed > i32::MAX as u32 {
                return Err(invalid());
            }
            let matches_total = if (has_announced_x_life || has_paid_life_kicker) && observed == base_required {
                base_required > 0
            } else if has_permission_life {
                // `validate_paid_activation_price` has no `Catalog` parameter, so
                // it cannot read `CastPermission::Flashback.life_payment` directly.
                // Allow a strictly positive excess above `base_required` here;
                // `validate_cast_method_receipt` -> `validate_flashback_life_payment_event` or the paid graveyard branch
                // enforces schema v6+ and exact equality against
                // `flashback_life + ability_fixed_life + ability_x_life`.
                observed > base_required
            } else {
                false
            };
            return if matches_total { Ok(()) } else { Err(invalid()) };
        }
        if let Some(paid) = paid {
            host.validate_life_payment_receipt(paid, ability.costs.as_ref())
                .map_err(|_| invalid())?;
        }
        return Ok(());
    };
    if !has_price_options(activation) {
        return if choice.is_none() {
            Ok(())
        } else {
            Err(invalid())
        };
    }
    let paid = paid.ok_or_else(invalid)?;
    let choice = choice.ok_or_else(invalid)?;
    validate_price_option_receipt(state, entry, paid, choice, activation, invalid)
}

