//! Battlefield activation submodule: `offers`.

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

fn max_affordable_x(host: &dyn ActionsCastingHost,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    mana: &crate::game::artifacts::ManaCost,
    snow: u16,
    x_units: u16,
    discovered: &[FundingGroup],
) -> Result<u32, Error> {
    let upper = host.funding_upper_pool(player.mana.map(i64::from), discovered)?;
    let total = upper
        .into_iter()
        .fold(0i64, |sum, amount| sum.saturating_add(amount));
    let mut high = (total.max(0) / i64::from(x_units)).min(i64::from(u32::MAX)) as u32;
    let mut low = 0u32;
    while low < high {
        let middle = high - (high - low) / 2;
        let extra = i64::from(middle).saturating_mul(i64::from(x_units));
        if window_for_price(host,
            state,
            player,
            catalog,
            card,
            spec,
            mana,
            snow,
            extra,
            None,
            discovered,
        )?
            .payable()
        {
            low = middle;
        } else {
            high = middle - 1;
        }
    }
    Ok(low)
}

fn available_price_slots(host: &dyn ActionsCastingHost,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    costs: Option<&crate::game::artifacts::cost::CostSpec>,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let x_units = costs.map_or(0, |cost| cost.x_units);
    let x_min = costs.map_or(0, |cost| cost.x_min);
    if !has_price_options(spec) {
        let payment = window(host, state, player, catalog, card, spec, discovered)?;
        if let Some(bound) = spec.requirements.waterbend {
            let candidates = waterbend_candidates(
                &CharacteristicRead::with_host(state, catalog, host), player.id, card.reference(), spec.cost.tap_source,
            )?;
            let maximum = bound.min(payment.generic_due()?).min(u16::try_from(candidates.len()).unwrap_or(u16::MAX));
            let Some(minimum) = waterbend_minimum(&payment, &candidates, maximum, discovered)? else {
                return Ok(None);
            };
            let mut slots = Vec::new();
            if maximum > 0 {
                slots.push(ChoiceSlot {
                    id: WATERBEND_SLOT.into(), min: minimum, max: maximum,
                    options: candidates.into_iter().map(|object| ChoiceValue::CostObject { object }).collect(),
                });
            }
            slots.extend(payment.slots()?);
            return Ok(Some(slots));
        }
        if !payment.payable() {
            return Ok(None);
        }
        let mut slots = payment.slots()?;
        if costs.is_some_and(|cost| cost.loyalty_x) {
            let maximum = state.counter_kind_count(card.reference(), CounterKind::Loyalty)?;
            slots.insert(0, crate::actions::declaration::numeric_slot(crate::actions::declaration::X_SLOT.into(), maximum));
        }
        if x_units > 0 {
            let max_x = max_affordable_x(host,
                state,
                player,
                catalog,
                card,
                spec,
                &spec.cost.mana,
                0,
                x_units,
                discovered,
            )?;
            if max_x < u32::from(x_min) {
                return Ok(None);
            }
            if max_x > 0 {
                let max_extra = i64::from(max_x).saturating_mul(i64::from(x_units));
                crate::actions::declaration::merge_payment_slots(
                    &mut slots,
                    window_for_price(host,
                        state,
                        player,
                        catalog,
                        card,
                        spec,
                        &spec.cost.mana,
                        0,
                        max_extra,
                        None,
                        discovered,
                    )?
                    .slots()?,
                );
            }
            slots.insert(
                0,
                if x_min > 0 {
                    crate::actions::payment::number_range_slot(
                        crate::actions::declaration::X_SLOT.into(),
                        1,
                        u32::from(x_min),
                        max_x,
                        Some(u32::from(x_min)),
                    )
                } else {
                    crate::actions::declaration::numeric_slot(crate::actions::declaration::X_SLOT.into(), max_x)
                },
            );
        }
        return Ok(Some(slots));
    }
    let mut slots = Vec::new();
    let mut options = Vec::new();
    let mut max_x = 0u32;
    for &choice in &spec.requirements.price_options {
        if !price_is_available(host, state, catalog, choice, player)? {
            continue;
        }
        let window = window_for_price(host,
            state,
            player,
            catalog,
            card,
            spec,
            &choice.mana,
            choice.snow,
            0,
            None,
            discovered,
        )?;
        if window.payable() {
            if x_units > 0 {
                let option_max_x = max_affordable_x(host,
                    state,
                    player,
                    catalog,
                    card,
                    spec,
                    &choice.mana,
                    choice.snow,
                    x_units,
                    discovered,
                )?;
                if option_max_x < u32::from(x_min) {
                    continue;
                }
                max_x = max_x.max(option_max_x);
                options.push(price_value(choice));
                crate::actions::declaration::merge_payment_slots(&mut slots, window.slots()?);
                if option_max_x > 0 {
                    let max_extra = i64::from(option_max_x).saturating_mul(i64::from(x_units));
                    crate::actions::declaration::merge_payment_slots(
                        &mut slots,
                        window_for_price(host,
                            state,
                            player,
                            catalog,
                            card,
                            spec,
                            &choice.mana,
                            choice.snow,
                            max_extra,
                            None,
                            discovered,
                        )?
                        .slots()?,
                    );
                }
            } else {
                options.push(price_value(choice));
                crate::actions::declaration::merge_payment_slots(&mut slots, window.slots()?);
            }
        }
    }
    if options.is_empty() {
        return Ok(None);
    }
    if x_units > 0 {
        slots.insert(
            0,
            if x_min > 0 {
                crate::actions::payment::number_range_slot(
                    crate::actions::declaration::X_SLOT.into(),
                    1,
                    u32::from(x_min),
                    max_x,
                    Some(u32::from(x_min)),
                )
            } else {
                crate::actions::declaration::numeric_slot(crate::actions::declaration::X_SLOT.into(), max_x)
            },
        );
    }
    slots.insert(
        0,
        ChoiceSlot {
            id: PRICE_SLOT.into(),
            min: 1,
            max: 1,
            options,
        },
    );
    Ok(Some(slots))
}

fn has_target_power_price(spec: &ActivationSpec) -> bool {
    spec.requirements.local_mana_adjustment.as_ref()
        .is_some_and(|adjustment| adjustment.scaling.is_target_creature_power())
}

pub fn quote_stack_payment(host: &dyn ActionsCastingHost,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    card: &Card,
    spec: &ActivationSpec,
    discovered: &[FundingGroup],
    offer: &Offer,
    prefix: &Selection,
    mut required: Vec<ChoiceSlot>,
    complete: bool,
) -> Result<crate::actions::PaymentQuote, Error> {
    if has_target_power_price(spec) && choice_values(prefix, "target_0").is_empty() {
        return Ok(crate::actions::PaymentQuote {
            next: required, can_finish: false, price: None, updates: Vec::new(),
        });
    }
    if has_price_options(spec) && choice_values(prefix, PRICE_SLOT).is_empty() {
        required.extend(
            offer
                .choices
                .iter()
                .filter(|slot| slot.id == PRICE_SLOT)
                .cloned(),
        );
        return Ok(crate::actions::PaymentQuote {
            next: required,
            can_finish: false,
            price: None,
            updates: Vec::new(),
        });
    }
    let ability_costs = match &offer.action {
        crate::game::wire::Action::Activate { ability, .. } => definition(catalog, card)?
            .live_programs(card)
            .iter()
            .find(|entry| entry.id == *ability)
            .and_then(|entry| entry.costs.as_ref()),
        _ => None,
    };
    let mut split_updates = Vec::new();
    if let Some((colors, count, exact)) = mana_allocation(host, state, catalog, player.id, card.reference(), spec)? {
        let (bundle, remaining) = storage_split(colors, count, prefix, complete)?;
        let submitted = colors.iter().filter(|color| !choice_values(prefix, storage_slot(**color)).is_empty()).count();
        if exact && submitted == colors.len() && remaining != 0 {
            return Err(reject("Mana allocation must use the entire live amount"));
        }
        for &color in colors {
            let slot = storage_range(color, remaining + bundle[color.index()]);
            if let Some(next) = required.iter_mut().find(|next| next.id == slot.id) {
                *next = slot.clone();
            }
            split_updates.push(crate::actions::QuoteDomainUpdate::constrained(&slot));
        }
    }
    let terms = host.declaration_terms_read(ability_costs, prefix, complete)?;
    if ability_costs.is_some_and(|cost| cost.loyalty_x)
        && terms.announced_x.unwrap_or(0) > state.counter_kind_count(card.reference(), CounterKind::Loyalty)?
    {
        return Err(reject("Announced X exceeds source loyalty"));
    }
    let x_units = ability_costs.map_or(0, |cost| cost.x_units);
    let extra_generic = if x_units > 0 {
        i64::from(terms.announced_x.unwrap_or(0)).saturating_mul(i64::from(x_units))
    } else {
        0
    };
    let choice = selected_price(host, state, catalog, spec, player, prefix)?;
    let mana = resolve_price_mana(spec, &choice);
    let snow = choice.map_or(0, |option| option.snow);
    let declared_targets: Vec<ObjectRef> = prefix
        .choices
        .iter()
        .filter(|entry| entry.slot.starts_with("target"))
        .flat_map(|entry| entry.values.iter())
        .filter_map(|val| match val {
            ChoiceValue::Target {
                target: crate::game::wire::Target::Object { object },
            } => Some(*object),
            _ => None,
        })
        .collect();
    let payment = window_for_price(host,
        state,
        player,
        catalog,
        card,
        spec,
        mana,
        snow,
        extra_generic,
        Some(&declared_targets),
        discovered,
    )?;
    let payment = if spec.requirements.waterbend.is_some() {
        let taps = selected_waterbend(host, state, catalog, player.id, card.reference(), spec, prefix)?;
        if required.iter().any(|slot| slot.id == WATERBEND_SLOT) {
            return Ok(crate::actions::PaymentQuote {
                next: required, can_finish: false, price: None, updates: Vec::new(),
            });
        }
        payment.with_waterbend(&taps)?
    } else { payment };
    let mut quote = payment.quote(prefix, &offer.choices, required, complete)?;
    quote.updates.extend(split_updates);
    Ok(quote)
}

pub fn offer_choices(host: &dyn ActionsCastingHost,
    frame: &CharacteristicRead<'_>,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    ability: &AbilityDefinition,
    discovered: &[FundingGroup],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let state = frame.state();
    let catalog = frame.catalog();
    let AbilityKind::Activated { activation: spec } = &ability.kind else {
        return Ok(None);
    };
    if !available_in(host,
        frame,
        player,
        card,
        spec,
        &ability.id,
        Some(context),
    )? {
        return Ok(None);
    }
    match &spec.result {
        ActivationResult::Mana(output) => {
            if ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0) {
                return Ok(None);
            }
            let mut choices = Vec::new();
            if let Some((colors, count, _)) = mana_allocation(host, state, catalog, player.id, card.reference(), spec)? {
                choices.extend(colors.iter().copied().map(|color| storage_range(color, count)));
            } else if matches!(output, ManaOutput::Scalar { amount: np_card_program::artifacts::activation::ScalarManaAmount::PaidSacrificeManaValue, .. }) {
                if !matches!(
                    output.bound_color_domain(),
                    Some(crate::game::artifacts::activation::ManaColorDomain::FixedColors(colors))
                        if colors.len() == 1
                ) {
                    return Ok(None);
                }
            } else {
                let modes = available_mana_modes(host, state, catalog, player, card.reference(), output)?;
                if modes.is_empty() {
                    return Ok(None);
                }
                if modes.len() > 1 {
                    choices.push(ChoiceSlot {
                        id: OUTPUT_SLOT.into(),
                        min: 1,
                        max: 1,
                        options: modes
                            .into_iter()
                            .map(|(mode, _)| ChoiceValue::ManaOutput { mode })
                            .collect(),
                    });
                }
            }
            if has_price_options(spec)
                || spec.cost.costs_mana()
                || matches!(
                    spec.requirements
                        .local_mana_adjustment
                        .as_ref()
                        .map(|adj| adj.direction),
                    Some(ManaAdjustmentDirection::Increase)
                )
            {
                let Some(payment) = available_price_slots(host,
                    state,
                    player,
                    catalog,
                    card,
                    spec,
                    ability.costs.as_ref(),
                    discovered,
                )?
                else {
                    return Ok(None);
                };
                choices.extend(payment);
            }
            if let Some(costs) = ability.costs.as_ref() {
                let Some(slots) =
                    host.offer_object_slots(frame, player.id, card.reference(), costs)?
                else {
                    return Ok(None);
                };
                choices.extend(slots);
            }
            Ok(Some(choices))
        }
        ActivationResult::Stack => {
            if has_target_power_price(spec) {
                let context = TargetContext::announcing(player.id, card.reference());
                let Some(mut choices) = host.offer_ability_targets(frame, context, ability)?
                else { return Ok(None) };
                let [target] = choices.as_mut_slice() else {
                    return Err(reject("Target-power price requires one independent target slot"));
                };
                let mut payable = Vec::new();
                let mut payment = Vec::new();
                for option in &target.options {
                    let ChoiceValue::Target { target: crate::game::wire::Target::Object { object } } = option
                    else { return Err(reject("Target-power price requires an object selection")); };
                    let window = window_for_price(host,
                        state, player, catalog, card, spec, &spec.cost.mana, 0, 0,
                        Some(std::slice::from_ref(object)), discovered,
                    )?;
                    if window.payable() {
                        payable.push(option.clone());
                        crate::actions::declaration::merge_payment_slots(&mut payment, window.slots()?);
                    }
                }
                if payable.is_empty() { return Ok(None) }
                target.options = payable;
                choices.extend(payment);
                return Ok(Some(choices));
            }
            let Some(mut payment) = available_price_slots(host,
                state,
                player,
                catalog,
                card,
                spec,
                ability.costs.as_ref(),
                discovered,
            )?
            else {
                return Ok(None);
            };
            let context = TargetContext::announcing(player.id, card.reference());
            let mut choices = if ability.costs.as_ref().is_some_and(|price| price.loyalty_x)
                && !ability.target_groups.is_empty()
            {
                use crate::game::artifacts::action_targets::TargetCount;
                let [group] = ability.target_groups.as_slice() else {
                    return Err(reject("Loyalty X requires exactly one target group"));
                };
                if !matches!(group.count, TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:false }) {
                    return Err(reject("Loyalty X requires an exact target count"));
                }
                // The initial domain is the union of all affordable X values.
                // The quote, declaration and restore retain the exact X group.
                let mut domain = group.clone();
                domain.count = TargetCount::UpTo(u16::MAX);
                let Some(mut slots) = host.group_slots(frame, context, &[domain])?
                else { return Ok(None) };
                let [target] = slots.as_mut_slice() else { return Err(reject("Invalid loyalty target domain")) };
                let maximum = state.counter_kind_count(card.reference(), CounterKind::Loyalty)?
                    .min(u32::from(target.max));
                target.max = maximum as u16;
                let x_slot = payment.iter_mut().find(|slot| slot.id == crate::actions::declaration::X_SLOT)
                    .ok_or_else(|| reject("Missing loyalty X choice"))?;
                *x_slot = crate::actions::declaration::numeric_slot(crate::actions::declaration::X_SLOT.into(), maximum);
                slots
            } else {
                let Some(slots) = host.offer_ability_targets(frame, context, ability)?
                else { return Ok(None) };
                slots
            };
            if !host.restrict_affordable_x_targets(
                frame, &ability.targets, &payment, &mut choices,
            )? {
                return Ok(None);
            }
            let mut payment = payment;
            if host.exact_x_destroy_group(ability) {
                let [targets] = choices.as_slice() else { return Ok(None) };
                let capacity = u32::from(targets.max);
                let Some(index) = payment.iter().position(|slot| slot.id == crate::actions::declaration::X_SLOT)
                else { return Ok(None) };
                let mut x = payment.remove(index);
                let [ChoiceValue::NumberRange { minimum, maximum, suggested }] = x.options.as_mut_slice()
                else { return Ok(None) };
                *maximum = (*maximum).min(capacity);
                if *maximum < *minimum { return Ok(None) }
                if let Some(value) = suggested {
                    *value = (*value).clamp(*minimum, *maximum);
                }
                choices.insert(0, x);
            }
            if let Some(costs) = ability.costs.as_ref() {
                let Some(slots) =
                    host.offer_object_slots(frame, player.id, card.reference(), costs)?
                else {
                    return Ok(None);
                };
                choices.extend(slots);
            }
            if let Some(required_power) = spec.cost.crew_power {
                let candidates = crew_candidates(host, frame, player.id, card.reference())?;
                if candidates.is_empty()
                    || !can_crew(host, state, catalog, player.id, card.reference(), required_power)?
                {
                    return Ok(None);
                }
                let max = u16::try_from(candidates.len()).map_err(|_| {
                    Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Too many simultaneous crew candidates",
                    )
                })?;
                choices.push(ChoiceSlot {
                    id: CREW_SLOT.into(),
                    min: 1,
                    max,
                    options: candidates
                        .into_iter()
                        .map(|(object, _)| ChoiceValue::CostObject { object })
                        .collect(),
                });
            }
            if let Some(required_power) = spec.requirements.saddle_threshold {
                let candidates = saddle_candidates(host, frame, player.id, card.reference())?;
                if candidates.is_empty()
                    || !can_saddle(host, state, catalog, player.id, card.reference(), required_power)?
                {
                    return Ok(None);
                }
                let max = u16::try_from(candidates.len()).map_err(|_| {
                    Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Too many simultaneous saddle candidates",
                    )
                })?;
                choices.push(ChoiceSlot {
                    id: SADDLE_SLOT.into(),
                    min: 1,
                    max,
                    options: candidates
                        .into_iter()
                        .map(|(object, _)| ChoiceValue::CostObject { object })
                        .collect(),
                });
            }
            if let Some(slot) =
                host.ninjutsu_offer_return_slot(state, catalog, player.id, spec)?
            {
                choices.push(slot);
            } else if np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation(spec) {
                return Ok(None);
            }
            choices.extend(payment);
            choices.extend(crate::actions::stack_note_slot(state));
            Ok(Some(choices))
        }
    }
}

