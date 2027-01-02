//! Cast offers for a priority window or a resolving parent spell.
//! The quote owns the price. Each route supplies its own view for targeting.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;
use super::grouped_targets::DeclarationSlot;

use super::*;

pub fn append_cast_offers<'a>(
    host: &'a dyn ActionsCastingHost,
    state: &'a State,
    catalog: &'a Catalog,
    player: &Player,
    context: PriorityContext,
    card: &Card,
    printed: &CardDefinition,
    frame: &CharacteristicRead<'a>,
    funding: &[funding::FundingGroup],
    resolution: Option<crate::game::scheduler::child_cast::ChildMana>,
    offers: &mut Vec<Offer>,
) -> Result<(), Error> {
    let window = CastWindow {
        host,
        state,
        catalog,
        player,
        context,
        card,
        printed,
        resolution,
    };
    for quote in host.quotes_for_window(
        state,
        catalog,
        player,
        context,
        card,
        printed,
        &[],
        resolution,
    )? {
        let source = card.reference();
        let reserved = harmonize::funding(funding, quote.harmonize);
        let funding = reserved.as_ref();
        if quote.path.prepared()
            && (!quote.ability.targets.is_empty() || !quote.ability.target_groups.is_empty())
        {
            // A Prepared spell targets as the inset copy, with a lifetime local to this quote.
            let (preview, copy) = prepared_cast::target_preview(host, state, catalog, player.id, source)?;
            let read = CharacteristicRead::with_host(&preview, catalog, host);
            window.append_quote(quote, &read, copy, funding, offers)?;
        } else if quote.path.method == CastMethod::Bestow {
            let read = CharacteristicRead::with_host(state, catalog, host).with_bestow_announcement(
                crate::game::layers::CastingSubject {
                    source,
                    actor: player.id,
                    origin: card.zone,
                },
            );
            window.append_quote(quote, &read, source, funding, offers)?;
        } else {
            window.append_quote(quote, frame, source, funding, offers)?;
        }
    }
    Ok(())
}

struct CastWindow<'a> {
    host: &'a dyn ActionsCastingHost,
    state: &'a State,
    catalog: &'a Catalog,
    player: &'a Player,
    context: PriorityContext,
    card: &'a Card,
    printed: &'a CardDefinition,
    resolution: Option<crate::game::scheduler::child_cast::ChildMana>,
}

impl<'a> CastWindow<'a> {
    /// Price the offered target domain. The exact declaration is repriced on submission.
    fn price_for_targets(
        &self,
        quote: cast_costs::CastQuote<'a>,
        choices: &mut [ChoiceSlot],
        funding: &[funding::FundingGroup],
    ) -> Result<Option<cast_costs::CastQuote<'a>>, Error> {
        let Self {
            host,
            state,
            catalog,
            player,
            context: context_window,
            card,
            printed,
            resolution,
        } = *self;
        // An otherwise unaffordable spell can be cast for less by
        // selecting a qualifying target. Price only actual candidates.
        let mut quote = quote;
        use crate::game::artifacts::action_targets::CastPriceRule;
        use crate::game::artifacts::object_predicate::{StackItemFilter, TargetPredicateFilter};
        let has_self_stack_reduction = !quote.path.prepared()
            && printed.cast_cost_modifiers().any(|modifier| {
                modifier.applies_to_self
                    && (matches!(
                        modifier.rule,
                        Some(CastPriceRule::InstantOrSorceryTargetColors { .. })
                    ) || modifier.target_condition.as_ref().is_some_and(|predicate| {
                        matches!(
                            predicate.target_predicate,
                            Some(TargetPredicateFilter::StackItem(
                                StackItemFilter::TargetsControlledCreatureWithPowerAtLeast(_)
                            ))
                        )
                    }))
            });
        let ambient_target_discount = state.battlefield().any(|permanent| {
            catalog
                .card(&permanent.definition)
                .is_some_and(|definition| {
                    definition
                        .cast_cost_modifiers()
                        .any(|modifier| modifier.has_target_discount())
                })
        });
        if quote.ability.targets.len() == 1
            && quote.ability.target_groups.is_empty()
            && quote.ability.modes.is_empty()
            && !spell_payment(self.host, 
                state,
                player,
                catalog,
                quote.price,
                quote.spend_scope,
                funding,
            )?
            .payable()
            && (has_self_stack_reduction || ambient_target_discount)
        {
            let route = quote.path.offered_route();
            let mut payable_targets = Vec::new();
            let mut found_payable = false;
            for value in choices.iter().flat_map(|slot| slot.options.iter()) {
                let ChoiceValue::Target { target } = value else {
                    continue;
                };
                if let Some(candidate) = host.quotes_for_window(
                    state,
                    catalog,
                    player,
                    context_window,
                    card,
                    printed,
                    &[*target],
                    resolution,
                )?
                .into_iter()
                .find(|candidate| {
                    candidate.ability.id == quote.ability.id
                        && candidate.path.offered_route() == route
                        && candidate.offering == quote.offering
                        && candidate.harmonize == quote.harmonize
                        && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                            && candidate.printed_symbol == quote.printed_symbol
                }) {
                    let payable = spell_payment(self.host, 
                        state,
                        player,
                        catalog,
                        candidate.price,
                        candidate.spend_scope,
                        funding,
                    )?
                    .payable();
                    if payable && has_self_stack_reduction {
                        payable_targets.push(*target);
                    }
                    if (payable && !found_payable)
                        || (payable == found_payable && candidate.reduction > quote.reduction)
                    {
                        found_payable = payable;
                        quote = candidate;
                    }
                }
            }
            if has_self_stack_reduction {
                let Some(slot) = choices.iter_mut().find(|slot| slot.id == "target_0") else {
                    return Ok(None);
                };
                slot.options.retain(|option| {
                    matches!(option,
                    ChoiceValue::Target { target } if payable_targets.contains(target))
                });
                if slot.options.is_empty() {
                    return Ok(None);
                }
            }
        }
        if let Some(fee) = quote
            .ability
            .costs
            .as_ref()
            .and_then(|cost| cost.per_target_mana.clone())
        {
            let slot = choices
                .iter_mut()
                .find(|slot| {
                    slot.id
                        == grouped_targets::target_slot(
                            crate::game::artifacts::action_targets::TargetGroupId(0),
                        )
                })
                .ok_or_else(|| reject("Per-target mana lacks its target domain"))?;
            // A set of individually valid targets bounds every possible generic discount.
            // Use the bound only for the offer. Exact quote and commit price the selections.
            let has_target_discount =
                state
                    .battlefield()
                    .chain(std::iter::once(card))
                    .any(|source| {
                        catalog.card(&source.definition).is_some_and(|definition| {
                            definition
                                .cast_cost_modifiers()
                                .any(|modifier| modifier.has_target_discount())
                        })
                    });
            if has_target_discount {
                let possible_targets = slot
                    .options
                    .iter()
                    .filter_map(|choice| match choice {
                        ChoiceValue::Target { target } => Some(*target),
                        _ => None,
                    })
                    .collect::<Vec<_>>();
                let route = quote.path.offered_route();
                if let Some(bound) = host.quotes_for_window(
                    state,
                    catalog,
                    player,
                    context_window,
                    card,
                    printed,
                    &possible_targets,
                    resolution,
                )?
                .into_iter()
                .find(|candidate| {
                    candidate.ability.id == quote.ability.id
                        && candidate.path.offered_route() == route
                        && candidate.offering == quote.offering
                        && candidate.harmonize == quote.harmonize
                        && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                            && candidate.printed_symbol == quote.printed_symbol
                }) {
                    quote.reduction = quote.reduction.max(bound.reduction);
                    quote.price = quote.adjust_total(quote.before_reduction);
                }
            }
            slot.max = self.host.maximum_affordable(u32::from(slot.max), &mut |count| {
                let price = quote.adjust_total(quote.before_reduction
                    .add_repetitions(&fee.mana, fee.charged_targets(count as usize)?));
                Ok(
                    spell_payment(self.host, state, player, catalog, price, quote.spend_scope, funding)?
                        .payable(),
                )
            })? as u16;
        }
        // Independent groups may legitimately collect a discount over several
        // choices. Offer from the public upper bound, then reprice the exact
        // declaration before selecting any funding or committing the cast.
        if ambient_target_discount
            && quote.ability.targets.len() != 1
            && quote
                .ability
                .costs
                .as_ref()
                .is_none_or(|cost| cost.per_target_mana.is_none())
            && !spell_payment(self.host, 
                state,
                player,
                catalog,
                quote.price,
                quote.spend_scope,
                funding,
            )?
            .payable()
        {
            let domain = choices
                .iter()
                .flat_map(|slot| slot.options.iter())
                .filter_map(|choice| match choice {
                    ChoiceValue::Target { target } => Some(*target),
                    _ => None,
                })
                .collect::<Vec<_>>();
            if !domain.is_empty()
                && let Some(bound) = host.quotes_for_window(
                    state,
                    catalog,
                    player,
                    context_window,
                    card,
                    printed,
                    &domain,
                    resolution,
                )?
                .into_iter()
                .find(|candidate| {
                    candidate.ability.id == quote.ability.id
                        && candidate.path.offered_route() == quote.path.offered_route()
                        && candidate.offering == quote.offering
                        && candidate.harmonize == quote.harmonize
                        && candidate.path.prepared_hybrid() == quote.path.prepared_hybrid()
                            && candidate.printed_symbol == quote.printed_symbol
                })
                && bound.reduction > quote.reduction
            {
                quote.reduction = bound.reduction;
                quote.price = quote.adjust_total(quote.before_reduction);
            }
        }
        Ok(Some(quote))
    }

    /// Bind reserved payments to this quote before exposing any additional choices.
    fn object_costs(
        &self,
        quote: &cast_costs::CastQuote<'a>,
        frame: &CharacteristicRead<'_>,
        choices: &mut Vec<ChoiceSlot>,
    ) -> Result<Option<(Vec<ChoiceSlot>, i64)>, Error> {
        let Self {
            host,
            state,
            catalog,
            player,
            card,
            ..
        } = *self;
        let actor = &player.id;
        let source = card.reference();
        let modifiers = quote.payment_modifiers(host, state, *actor);
        let modifier_slots = if catalog.schema_version() >= 6 {
            self.host.offer_modifier_slots(frame, *actor, source, &modifiers)?
        } else {
            Vec::new()
        };
        let modifier_generic_capacity = self.host.max_modifier_generic_discount(&modifier_slots);
        if let Some(cost) = quote.ability.costs.as_ref() {
            let fixed_alternate = fixed_alternate::quote_payment(self.printed, quote);
            if fixed_alternate.is_none()
                && self.host.spell_cost_blocker_for_method(cost, quote.path.prepared_hybrid(), quote.printed_symbol.is_some(), quote.path.method)?.is_some()
            {
                return Ok(None);
            }
            if self.host.sacrifice_or_mana(cost).is_none() {
                let life_origin = if quote.path.method == CastMethod::GraveyardPaid {
                    object_payment::LifeCostOrigin::PaidGraveyard
                } else {
                    fixed_alternate.map_or(object_payment::LifeCostOrigin::Battlefield,
                        object_payment::LifeCostOrigin::FixedAlternate)
                };
                let Some(mut additional) = self.host.offer_slots_with_life_origin(
                    frame, *actor, source, cost, life_origin,
                )?
                else {
                    return Ok(None);
                };
                if let Some(offering) = quote.offering {
                    let [slot] = additional.as_mut_slice() else {
                        return Err(reject("Offering requires one exact payment slot"));
                    };
                    let value = ChoiceValue::CostObject {
                        object: offering.subject,
                    };
                    if !slot.options.contains(&value) {
                        return Ok(None);
                    }
                    slot.options = vec![value];
                }
                if let Some(harmonize) = quote.harmonize {
                    let [slot] = additional.as_mut_slice() else {
                        return Err(reject("Harmonize requires one exact creature tap slot"));
                    };
                    let value = ChoiceValue::CostObject {
                        object: harmonize.subject,
                    };
                    if !slot.options.contains(&value) {
                        return Ok(None);
                    }
                    slot.options = vec![value];
                }
                choices.extend(additional);
            }
        }
        Ok(Some((modifier_slots, modifier_generic_capacity)))
    }

    fn append_quote(
        &self,
        quote: cast_costs::CastQuote<'a>,
        frame: &CharacteristicRead<'_>,
        target_source: ObjectRef,
        funding: &[funding::FundingGroup],
        offers: &mut Vec<Offer>,
    ) -> Result<(), Error> {
        let Self {
            host,
            state,
            catalog,
            player,
            context: _,
            card,
            printed,
            resolution,
        } = *self;
        let actor = &player.id;
        let source = card.reference();
        let context = TargetContext::announcing(*actor, target_source);
        let Some(mut choices) =
            self.host.offer_ability_targets(frame, context, quote.ability.as_ref())?
        else {
            return Ok(());
        };
        let Some(quote) = self.price_for_targets(quote, &mut choices, funding)? else {
            return Ok(());
        };
        let addon_ceiling = self.host.addon_target_ceiling(frame, context, quote.ability.as_ref())?;
        let Some((modifier_slots, modifier_generic_capacity)) =
            self.object_costs(&quote, frame, &mut choices)?
        else {
            return Ok(());
        };
        let entwine_legal = quote
            .ability
            .costs
            .as_ref()
            .is_some_and(CostSpec::has_entwine)
            && self.host.entwine_modes_legal(frame, context, quote.ability.as_ref())?;
        let kicker_object = quote
            .ability
            .costs
            .as_ref()
            .filter(|cost| cost.kicker_object.is_some());
        let kicker_slot = match kicker_object {
            Some(cost) => self.host.offer_kicker_object(frame, *actor, source, cost)?,
            None => None,
        };
        let price_options = |quote: &cast_costs::CastQuote<'_>| self.host.declaration_offer(
            state, quote, player, catalog, funding, addon_ceiling, modifier_generic_capacity,
            entwine_legal, kicker_object.is_none() || kicker_slot.is_some(),
        );
        let mut prices = price_options(&quote)?;
        if quote.ability.costs.as_ref().and_then(|cost| cost.bargain.as_ref())
            .is_some_and(|cost| cost.generic_reduction != 0)
            && choices.iter().any(|slot| slot.id == declaration::BARGAIN_SLOT)
        {
            if let Some(discounted) = price_options(&quote.clone().with_bargain_reduction(true))? {
                if let Some(base) = &mut prices {
                    declaration::merge_payment_slots(&mut base.payment, discounted.payment);
                } else {
                    prices = Some(discounted);
                }
            } else {
                choices.retain(|slot| slot.id != declaration::BARGAIN_SLOT);
            }
        }
        self.host.convoke_augment_offer(state, catalog, player, &quote, funding, &modifier_slots, &mut prices)?;
        let Some(mut prices) = prices else { return Ok(()); };
        if let Some(mut slot) = kicker_slot
            && prices
                .declaration
                .iter()
                .any(|choice| choice.id == declaration::KICKER_SLOT)
        {
            slot.min = 0;
            choices.push(slot);
        }
        if let Some(cost) = quote
            .ability
            .costs
            .as_ref()
            .filter(|spec| spec.announced_x_objects)
        {
            let id = object_payment::slot_name(crate::game::artifacts::cost::CostSlotId(0));
            let mut ceiling = choices
                .iter()
                .find(|slot| slot.id == id)
                .map(|slot| u32::from(slot.max))
                .ok_or_else(|| reject("Missing X payment domain"))?;
            for lane in &choices {
                if matches!(
                    self.host.declaration_slot(&lane.id),
                    Some(DeclarationSlot::TargetGroup(_))
                ) {
                    ceiling = ceiling.min(u32::from(lane.max));
                }
            }
            if cost.x_units == 0 {
                prices.declaration.push(declaration::numeric_slot(
                    declaration::X_SLOT.into(),
                    ceiling,
                ));
            } else {
                let slot = prices
                    .declaration
                    .iter_mut()
                    .find(|s| s.id == declaration::X_SLOT)
                    .ok_or_else(|| reject("Missing printed X price"))?;
                let [ChoiceValue::NumberRange { maximum, .. }] = slot.options.as_mut_slice() else {
                    return Err(reject("Malformed printed X domain"));
                };
                *maximum = (*maximum).min(ceiling);
            }
        }
        match self.host.escape_exile_slot(
            state,
            *actor,
            source,
            printed,
            quote.ability.costs.as_ref(),
            quote.path.method,
        )? {
            EscapeSlotOffer::NotEscape => {}
            EscapeSlotOffer::Unpayable => return Ok(()),
            EscapeSlotOffer::Slot(slot) => choices.push(slot),
        }
        if !self.host.restrict_affordable_x_targets(
            frame,
            &quote.ability.targets,
            &prices.declaration,
            &mut choices,
        )? {
            return Ok(());
        }
        let mut payment_slots = prices.payment;
        if let Some(buyback) = self.host.buyback_price(catalog.schema_version(), printed, quote.path.face)
            .filter(|price| price.for_quote(&quote))
            && let Some(mut buyback_objects) = self.host.buyback_object_slots(frame, *actor, source, buyback)?
        {
            let price = declaration::Terms::default()
                .checked_price_with_extra_mana(&quote, std::slice::from_ref(&buyback.mana))?;
            let window = spell_payment(self.host, state, player, catalog, price, quote.spend_scope, funding)?;
            let generic =
                i64::try_from(price.advice().1.saturating_sub(price.snow().max(0) as u64))
                    .unwrap_or(i64::MAX);
            let discount = modifier_generic_capacity.min(generic).max(0);
            let funded = if !window.payable() && discount > 0 {
                spell_payment(self.host, 
                    state,
                    player,
                    catalog,
                    price.apply_discount(discount, [0; 6])?,
                    quote.spend_scope,
                    funding,
                )?
            } else {
                window
            };
            if funded.payable() {
                prices.declaration.push(declaration::buyback_slot());
                for slot in &mut buyback_objects {
                    slot.min = 0;
                }
                choices.extend(buyback_objects);
                declaration::merge_payment_slots(&mut payment_slots, funded.slots()?);
            }
        }
        if let Some((object, mana)) = quote
            .ability
            .costs
            .as_ref()
            .and_then(|c| self.host.sacrifice_or_mana(c))
        {
            if quote.path.method != CastMethod::Printed || card.zone != Zone::Hand {
                return Ok(());
            }
            let price =
                declaration::Terms::default().checked_price_with_extra_mana(&quote, &[mana])?;
            let window = spell_payment(self.host, state, player, catalog, price, quote.spend_scope, funding)?;
            let Some(slot) = self.host.sacrifice_or_mana_slot(
                frame,
                *actor,
                source,
                object,
                window.payable(),
            )?
            else {
                return Ok(());
            };
            if window.payable() {
                declaration::merge_payment_slots(&mut payment_slots, window.slots()?);
            }
            choices.push(slot);
        }
        if catalog.schema_version() >= 6 && quote.path.method != CastMethod::Disguise {
            let splice_offer =
                self.host.offer_splice_slots(frame, *actor, source, printed, quote.path.face)?;
            if !splice_offer.slots.is_empty() {
                for mana in &splice_offer.extra_mana {
                    let extra_price = declaration::Terms::default()
                        .price_with_extra_mana(&quote, std::slice::from_ref(mana))?;
                    let extra_window = spell_payment(self.host, 
                        state,
                        player,
                        catalog,
                        extra_price,
                        quote.spend_scope,
                        funding,
                    )?;
                    if extra_window.payable() {
                        declaration::merge_payment_slots(&mut payment_slots, extra_window.slots()?);
                    }
                }
                choices.extend(splice_offer.slots);
            }
        }
        choices.extend(modifier_slots);
        choices.extend(quote.path.offered_route().slot());
        if let Some(color) = quote.path.prepared_hybrid() {
            choices.push(prepared_cast::hybrid_slot(color));
        }
        if let Some(symbol) = quote.printed_symbol {
            choices.push(super::printed_symbol::slot(symbol));
        }
        choices.extend(prices.declaration);
        if quote
            .ability
            .costs
            .as_ref()
            .and_then(|spec| spec.gift)
            .is_some_and(|gift| matches!(gift.kind,
                crate::game::artifacts::cost::GiftKind::Octopus | crate::game::artifacts::cost::GiftKind::Fish))
        {
            let options = gift_options(*actor, state.live_seats());
            if !options.is_empty() {
                choices.push(ChoiceSlot {
                    id: GIFT_PROMISE.into(),
                    min: 0,
                    max: 1,
                    options: options.into_iter().map(|(_, value)| value).collect(),
                });
            }
        }
        choices.extend(payment_slots);
        if resolution.is_none() {
            choices.extend(stack_note_slot(state));
        }
        add_offer(
            offers,
            Action::Cast {
                source,
                ability: quote.ability.id.clone(),
            },
            choices,
        )?;
        Ok(())
    }
}
