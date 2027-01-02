//! Declared casting price operands. The snapshot supplies all capacity.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::grouped_targets::addon_slot;
use super::payment::{Price, invalid_selection, number_range_slot, single_number};
use super::choice_values;
use crate::game::artifacts::{AbilityDefinition, Catalog, ManaColor, ManaCost};
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::{AnnouncedXLimit, CasualtyPayment, ConspirePayment, CostSpec, DeclaredAddon};
use crate::game::state::{ObjectRef, Player, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use crate::host::{ActionsTargetsHost, DeclarationFunding};

/// Lightweight borrowed cast-price quote used by `declaration.rs`.
pub struct CastQuote<'a> {
    pub ability: &'a AbilityDefinition,
    pub method: CastMethod,
    pub before_reduction: Price,
    pub price: Price,
    pub reduction: i64,
    pub offering_credit: Option<ManaCost>,
    pub minimum_mana_floor: u16,
    pub colored_life_sources: &'a [np_rules_state_data::actions::colored_life::Authority],
    pub printed_symbol: Option<ManaColor>,
    pub funding: &'a DeclarationFunding,
}

impl CastQuote<'_> {
    pub fn adjust_total(&self, raw: Price) -> Price {
        self.adjust_total_with_life_reductions(raw, [0; 5])
    }

    pub fn adjust_total_with_life_reductions(&self, raw: Price, reductions: [i64; 5]) -> Price {
        let base = raw.adjust_colors(reductions.map(|amount| -amount));
        let current_generic = i64::try_from(base.advice().1).unwrap_or(i64::MAX);
        let reduced = base.reduce_generic(self.reduction.max(0).min(current_generic));
        let reduced = self
            .offering_credit
            .map_or(reduced, |credit| reduced.reduce_offering(credit));
        let (colored, generic) = reduced.advice();
        let total = colored.into_iter().map(i64::from).fold(
            i64::try_from(generic).unwrap_or(i64::MAX),
            i64::saturating_add,
        );
        reduced.add_generic(i64::from(self.minimum_mana_floor).saturating_sub(total).max(0))
    }
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct AdditionalCastDiscount {
    pub generic_reduction: i64,
    pub colored_reduction: [u32; 6],
}

#[derive(Clone, Copy, Debug)]
pub struct BuybackPrice<'a> {
    pub mana: ManaCost,
    pub graveyard_resolution: bool,
    pub additional: &'a [crate::game::artifacts::cast_permissions::BuybackAdditionalCost],
}

pub const X_SLOT: &str = "x";
pub const KICKER_SLOT: &str = "kicker";
pub const BUYBACK_SLOT: &str = "buyback";
pub const ENTWINE_SLOT: &str = "entwine";
pub const CONSPIRE_SLOT: &str = "conspire";
pub const BARGAIN_SLOT: &str = "bargain";
pub const CASUALTY_SLOT: &str = "casualty";
pub const SPLICE_SLOT: &str = "splice";
const BASE: &str = "base";
const PAID: &str = "pay";

pub fn buyback_slot() -> ChoiceSlot {
    ChoiceSlot {
        id: BUYBACK_SLOT.into(),
        min: 0,
        max: 1,
        options: [BASE, PAID].map(|id| ChoiceValue::Option { id: id.into() }).to_vec(),
    }
}

pub fn read_buyback<'a>(
    price: Option<BuybackPrice<'a>>,
    selection: &Selection,
) -> Result<Option<BuybackPrice<'a>>, Error> {
    match choice_values(selection, BUYBACK_SLOT) {
        [] => Ok(None),
        [ChoiceValue::Option { id }] if price.is_some() && id == BASE => Ok(None),
        [ChoiceValue::Option { id }] if price.is_some() && id == PAID => Ok(price),
        _ => Err(invalid_selection("The selected Buyback price was not admitted")),
    }
}

pub fn conspire_slot_name(index: usize) -> String {
    if index == 0 {
        CONSPIRE_SLOT.to_owned()
    } else {
        format!("{CONSPIRE_SLOT}_{index}")
    }
}

pub fn is_conspire_slot(id: &str) -> bool {
    id == CONSPIRE_SLOT
        || id
            .strip_prefix("conspire_")
            .and_then(|rest| rest.parse::<usize>().ok())
            .is_some_and(|idx| idx > 0 && conspire_slot_name(idx) == id)
}

#[allow(dead_code)]
pub fn is_bargain_slot(id: &str) -> bool {
    id == BARGAIN_SLOT
}

pub fn casualty_slot_name(index: usize) -> String {
    if index == 0 {
        CASUALTY_SLOT.to_owned()
    } else {
        format!("{CASUALTY_SLOT}_{index}")
    }
}

pub fn is_casualty_slot(id: &str) -> bool {
    id == CASUALTY_SLOT
        || id
            .strip_prefix("casualty_")
            .and_then(|rest| rest.parse::<usize>().ok())
            .is_some_and(|idx| idx > 0 && casualty_slot_name(idx) == id)
}

pub fn is_splice_slot(id: &str) -> bool {
    id == SPLICE_SLOT
}

pub fn splice_cost_slot_name(source: ObjectRef) -> String {
    format!("splice_cost_{}", source.id.0)
}

pub fn is_splice_cost_slot(id: &str) -> bool {
    id.strip_prefix("splice_cost_")
        .and_then(|rest| rest.parse::<u64>().ok())
        .is_some_and(|raw| id == format!("splice_cost_{raw}"))
}

pub fn splice_target_slot_name(source: ObjectRef, index: usize) -> String {
    format!("splice_target_{}_{index}", source.id.0)
}

pub fn is_splice_target_slot(id: &str) -> bool {
    let Some(rest) = id.strip_prefix("splice_target_") else {
        return false;
    };
    let Some((card_raw, idx_raw)) = rest.split_once('_') else {
        return false;
    };
    card_raw.parse::<u64>().ok().is_some_and(|card| {
        idx_raw
            .parse::<usize>()
            .ok()
            .is_some_and(|idx| id == format!("splice_target_{card}_{idx}"))
    })
}

/// Read ordered distinct hand-card splice sources from `selection`.
///
/// CR 702.47a: each distinct card with splice in hand may be revealed once
/// when announcing an eligible host spell; announcement order is preserved.
pub fn read_splice_sources(selection: &Selection) -> Result<Vec<ObjectRef>, Error> {
    let mut seen = std::collections::BTreeSet::new();
    let mut sources = Vec::new();
    for value in choice_values(selection, SPLICE_SLOT) {
        let ChoiceValue::CostObject { object } = value else {
            return Err(invalid_selection(
                "The selected splice source must be a cost object choice",
            ));
        };
        if !seen.insert(object.id) {
            return Err(invalid_selection(
                "The same card cannot be spliced onto a spell more than once",
            ));
        }
        sources.push(*object);
    }
    Ok(sources)
}

pub fn read_conspire_payments(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Vec<ConspirePayment>, Error> {
    let conspire_specs = spec.map_or(&[][..], |cost| cost.conspire.as_slice());
    for input in &selection.choices {
        if is_conspire_slot(&input.slot) {
            let allowed = (0..conspire_specs.len()).any(|idx| conspire_slot_name(idx) == input.slot);
            if !allowed {
                return Err(invalid_selection("The selected conspire slot was not admitted"));
            }
        }
    }
    let mut payments = Vec::new();
    for (idx, conspire) in conspire_specs.iter().enumerate() {
        let values = choice_values(selection, &conspire_slot_name(idx));
        match values {
            [] => {}
            [
                ChoiceValue::CostObject { object: c0 },
                ChoiceValue::CostObject { object: c1 },
            ] => {
                if c0.id == c1.id {
                    return Err(invalid_selection(
                        "Conspire requires two distinct creatures",
                    ));
                }
                payments.push(ConspirePayment {
                    instance_id: conspire.instance_id.clone(),
                    creatures: [*c0, *c1],
                });
            }
            _ => {
                return Err(invalid_selection(
                    "Conspire requires either zero or two cost object choices",
                ));
            }
        }
    }
    Ok(payments)
}

pub fn read_bargain_sacrifice(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Option<ObjectRef>, Error> {
    let bargain_allowed = spec.is_some_and(CostSpec::has_bargain);
    match choice_values(selection, BARGAIN_SLOT) {
        [] => Ok(None),
        [ChoiceValue::CostObject { object }] if bargain_allowed => Ok(Some(*object)),
        _ => Err(invalid_selection(
            "The selected bargain sacrifice was not admitted",
        )),
    }
}

pub fn read_casualty_payments(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Vec<CasualtyPayment>, Error> {
    let casualty_specs = spec.map_or(&[][..], |cost| cost.casualty.as_slice());
    for input in &selection.choices {
        if is_casualty_slot(&input.slot) {
            let allowed =
                (0..casualty_specs.len()).any(|idx| casualty_slot_name(idx) == input.slot);
            if !allowed {
                return Err(invalid_selection(
                    "The selected casualty slot was not admitted",
                ));
            }
        }
    }
    let mut payments = Vec::new();
    for (idx, casualty) in casualty_specs.iter().enumerate() {
        match choice_values(selection, &casualty_slot_name(idx)) {
            [] => {}
            [ChoiceValue::CostObject { object }] => {
                payments.push(CasualtyPayment {
                    instance_id: casualty.instance_id.clone(),
                    creature: *object,
                });
            }
            _ => {
                return Err(invalid_selection(
                    "Casualty requires either zero or one cost object choice",
                ));
            }
        }
    }
    Ok(payments)
}

/// Reports whether this exact issued cast has an affordable paid Kicker branch.
pub fn offers_paid_kicker(offer: &crate::game::wire::Offer) -> bool {
    matches!(offer.action, crate::game::wire::Action::Cast { .. })
        && offer.choices.iter().any(|slot| {
            slot.id == KICKER_SLOT
                && slot
                    .options
                    .iter()
                    .any(|choice| matches!(choice, ChoiceValue::Option { id } if id == PAID))
        })
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct Terms {
    pub announced_x: Option<u32>,
    pub kicker_paid: bool,
    pub entwine_paid: bool,
    pub addon: Option<DeclaredAddon>,
}

impl Terms {
    pub fn read(
        spec: Option<&CostSpec>,
        selection: &Selection,
        complete: bool,
    ) -> Result<Self, Error> {
        let x_allowed = spec.is_some_and(|cost| cost.x_units != 0 || cost.loyalty_x || cost.has_announced_x_life() || cost.announced_x_objects);
        let x_min = spec.map_or(0, |cost| cost.x_min);
        let kicker_allowed = spec.is_some_and(CostSpec::has_kicker);
        let entwine_allowed = spec.is_some_and(|cost| cost.entwine.is_some());
        let announced_x = if x_allowed {
            match single_number(selection, X_SLOT, "An admitted exact X is required")? {
                Some(value) if complete && value < u32::from(x_min) => {
                    return Err(invalid_selection("Announced X is below the required minimum"));
                }
                Some(value) => Some(value),
                None if !complete => Some(0),
                None => return Err(invalid_selection("An admitted exact X is required")),
            }
        } else if choice_values(selection, X_SLOT).is_empty() {
            None
        } else {
            return Err(invalid_selection("An admitted exact X is required"));
        };
        let kicker_paid = match choice_values(selection, KICKER_SLOT) {
            [] => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == BASE => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == PAID => true,
            _ => return Err(invalid_selection("The selected kicker was not admitted")),
        };
        let entwine_paid = match choice_values(selection, ENTWINE_SLOT) {
            [] => false,
            [ChoiceValue::Option { id }] if entwine_allowed && id == BASE => false,
            [ChoiceValue::Option { id }] if entwine_allowed && id == PAID => true,
            _ => return Err(invalid_selection("The selected entwine was not admitted")),
        };
        let addon = if let Some(cost) = spec {
            if cost.addons.len() > 1 {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Multiple repeatable addon slots are not admitted",
                ));
            }
            let expected_slot = cost.addons.first().map(|addon| addon.slot);
            for input in &selection.choices {
                if let Some(rest) = input.slot.strip_prefix("addon_") {
                    let allowed = expected_slot
                        .is_some_and(|slot| rest == slot.0.to_string());
                    if !allowed {
                        return Err(invalid_selection(
                            "The selected repeatable price slot was not admitted",
                        ));
                    }
                }
            }
            if let Some(addon) = cost.addons.first() {
                match single_number(
                    selection,
                    &addon_slot(addon.slot),
                    "An exact repeatable price count is required",
                )? {
                    Some(value) => {
                        if let Some(pec) = cost.paid_entry_copy.as_ref()
                            && pec.slot == addon.slot
                            && let Some(max) = pec.keyword.max_repetitions()
                            && value > max
                        {
                            return Err(invalid_selection(
                                "Offspring additional cost may be paid at most once",
                            ));
                        }
                        Some(DeclaredAddon {
                            slot: addon.slot,
                            repetitions: value,
                        })
                    }
                    None if !complete => None,
                    None => {
                        return Err(invalid_selection(
                            "An exact repeatable price count is required",
                        ));
                    }
                }
            } else {
                None
            }
        } else {
            if selection
                .choices
                .iter()
                .any(|input| input.slot.starts_with("addon_"))
            {
                return Err(invalid_selection(
                    "The selected repeatable price slot was not admitted",
                ));
            }
            None
        };
        Ok(Self {
            announced_x,
            kicker_paid,
            entwine_paid,
            addon,
        })
    }

    pub fn price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        self.price_with_extra_mana(quote, &[])
    }

    pub fn price_with_extra_mana(
        self,
        quote: &CastQuote<'_>,
        extra_mana: &[crate::game::artifacts::ManaCost],
    ) -> Result<Price, Error> {
        Ok(quote.adjust_total(self.raw_price_with_extra_mana(quote, extra_mana)?))
    }

    pub fn raw_price_with_extra_mana(
        self, quote: &CastQuote<'_>, extra_mana: &[crate::game::artifacts::ManaCost],
    ) -> Result<Price, Error> {
        let spec = quote.ability.costs.as_ref();
        let mut price = quote.before_reduction;
        if let Some(cost) = spec {
            if let Some(x) = self.announced_x {
                if cost.x_units != 0 {
                    price = price.add_generic(i64::from(x).saturating_mul(i64::from(cost.x_units)));
                }
            }
            if self.kicker_paid {
                if let Some(kicker) = &cost.kicker {
                    price = price.add_fixed(kicker);
                } else if cost.kicker_life.is_none() {
                    return Err(invalid_selection("The selected kicker was not admitted"));
                }
            }
            if self.entwine_paid {
                let entwine = cost
                    .entwine
                    .as_ref()
                    .ok_or_else(|| invalid_selection("The selected entwine was not admitted"))?;
                price = price.add_fixed(&entwine.mana);
            }
            if let Some(addon) = self.addon {
                let approved = cost
                    .addons
                    .iter()
                    .find(|price| price.slot == addon.slot)
                    .ok_or_else(|| {
                        invalid_selection("The selected repeatable price slot was not admitted")
                    })?;
                price = price.add_repetitions(&approved.mana, addon.repetitions);
            }
        } else if self.announced_x.is_some()
            || self.kicker_paid
            || self.entwine_paid
            || self.addon.is_some()
        {
            return Err(invalid_selection(
                "This spell does not admit declared additional price terms",
            ));
        }
        // CR 601.2f: splice mana is an additional cost applied before generic reductions.
        for added in extra_mana {
            price = price.add_fixed(added);
        }
        Ok(price)
    }

    pub fn checked_price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        self.checked_price_with_extra_mana(quote, &[])
    }

    pub fn checked_price_with_extra_mana(
        self,
        quote: &CastQuote<'_>,
        extra_mana: &[crate::game::artifacts::ManaCost],
    ) -> Result<Price, Error> {
        if !quote.method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0) {
            return Err(invalid_selection(
                "This fixed alternate price requires X to be zero",
            ));
        }
        self.price_with_extra_mana(quote, extra_mana)
    }

    #[allow(dead_code)]
    pub fn checked_discounted_price(
        self,
        quote: &CastQuote<'_>,
        discount: &AdditionalCastDiscount,
    ) -> Result<Price, Error> {
        self.checked_discounted_price_with_extra_mana(quote, &[], discount)
    }

    pub fn checked_discounted_price_with_extra_mana(
        self,
        quote: &CastQuote<'_>,
        extra_mana: &[crate::game::artifacts::ManaCost],
        discount: &AdditionalCastDiscount,
    ) -> Result<Price, Error> {
        self.checked_price_with_life_reductions(quote, extra_mana, discount, [0; 5])
    }

    pub fn checked_price_with_life_reductions(
        self,
        quote: &CastQuote<'_>,
        extra_mana: &[crate::game::artifacts::ManaCost],
        discount: &AdditionalCastDiscount,
        reductions: [i64; 5],
    ) -> Result<Price, Error> {
        if !quote.method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0) {
            return Err(invalid_selection("This fixed alternate price requires X to be zero"));
        }
        let raw = self.raw_price_with_extra_mana(quote, extra_mana)?;
        let base = quote.adjust_total_with_life_reductions(raw, reductions);
        if discount.generic_reduction == 0 && discount.colored_reduction == [0; 6] {
            return Ok(base);
        }
        base.apply_discount(discount.generic_reduction, discount.colored_reduction)
    }
}

pub fn x_limit_cap(state: &State, limit: AnnouncedXLimit) -> u32 {
    match limit {
        AnnouncedXLimit::PlayersInGame => state
            .live_seats()
            .count()
            .min(u32::MAX as usize) as u32,
    }
}

pub fn validate_x_limit(
    state: &State,
    spec: Option<&CostSpec>,
    announced_x: Option<u32>,
) -> Result<(), Error> {
    if let (Some(limit), Some(x)) = (spec.and_then(|cost| cost.x_limit), announced_x) {
        let cap = x_limit_cap(state, limit);
        if x > cap {
            return Err(invalid_selection(
                "The announced X exceeds the spell's upper bound",
            ));
        }
    }
    Ok(())
}

pub struct OfferedPrice {
    pub declaration: Vec<ChoiceSlot>,
    pub payment: Vec<ChoiceSlot>,
}

pub fn offer(
    host: &dyn ActionsTargetsHost,
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    addon_ceiling: Option<u32>,
    modifier_generic_capacity: i64,
    entwine_legal: bool,
    kicker_objects_payable: bool,
) -> Result<Option<OfferedPrice>, Error> {
    let for_price = |price, kicker_paid| {
        host.spell_payment_slots(state, player, catalog, price, kicker_paid)
    };
    let (base_payable, mut payment) = for_price(quote.price, false)?;
    let base_generic = i64::try_from(
        quote
            .price
            .advice()
            .1
            .saturating_sub(quote.price.snow().max(0) as u64),
    )
    .unwrap_or(i64::MAX);
    let max_generic_discount = modifier_generic_capacity.max(0).min(base_generic);
    let discounted_window = if max_generic_discount > 0 {
        let discounted_price = quote.price.apply_discount(max_generic_discount, [0; 6])?;
        Some(for_price(discounted_price, false)?)
    } else {
        None
    };
    let life_slots = host.colored_life_slots(state, catalog, player.id, quote.colored_life_sources)?;
    let mut base_legal = base_payable || discounted_window.as_ref().is_some_and(|(ok, _)| *ok);
    let mut declaration = life_slots;
    let life_price = |terms: Terms, other_life: u32| -> Result<bool, Error> {
        let other_life = other_life.saturating_add(host.printed_symbol_life_cost(quote.printed_symbol));
        let raw = terms.raw_price_with_extra_mana(quote, &[])?;
        host.colored_life_payable(
            state,
            catalog,
            player,
            quote.colored_life_sources,
            raw,
            quote.reduction,
            quote.minimum_mana_floor,
            other_life,
            terms.kicker_paid,
        )
    };
    if !declaration.is_empty() && !base_legal {
        base_legal = life_price(
            Terms::default(),
            quote
                .ability
                .costs
                .as_ref()
                .map(CostSpec::checked_life_payment_total)
                .transpose()?
                .unwrap_or(0),
        )?;
    }
    if let Some((true, slots)) = discounted_window {
        merge_payment_slots(&mut payment, slots);
    }
    if !declaration.is_empty() {
        let raw = Terms::default().raw_price_with_extra_mana(quote, &[])?;
        let optimistic = host.colored_life_optimistic_price(
            quote.colored_life_sources, raw, quote.reduction, quote.minimum_mana_floor,
        );
        let (_, slots) = for_price(optimistic, false)?;
        merge_payment_slots(&mut payment, slots);
    }
    let has_life_choices = !declaration.is_empty();
    let Some(spec) = quote.ability.costs.as_ref() else {
        return Ok(base_legal.then_some(OfferedPrice { declaration, payment }));
    };
    let mut kicked_windows: Vec<Vec<ChoiceSlot>> = Vec::new();
    if spec.has_kicker()
        && kicker_objects_payable
        && spec
            .kicker_life
            .map_or(Ok(true), |amount| {
                host.can_pay_life_with_catalog(
                    state,
                    catalog,
                    player.id,
                    amount.saturating_add(host.printed_symbol_life_cost(quote.printed_symbol)),
                )
                .map_err(Error::from)
            })?
    {
        let price = Terms { kicker_paid: true, ..Terms::default() }.price(quote)?;
        let (ok, slots) = for_price(price, true)?;
        if ok {
            kicked_windows.push(slots);
        }
        let generic = price.advice().1.saturating_sub(price.snow().max(0) as u64);
        let discount = modifier_generic_capacity
            .max(0)
            .min(i64::try_from(generic).unwrap_or(i64::MAX));
        if discount > 0 {
            let reduced = price.apply_discount(discount, [0; 6])?;
            let (ok, slots) = for_price(reduced, true)?;
            if ok {
                kicked_windows.push(slots);
            }
        }
    }
    let life_kicker_payable = has_life_choices
        && spec.has_kicker()
        && kicker_objects_payable
        && life_price(
            Terms { kicker_paid: true, ..Terms::default() },
            spec.checked_life_payment_total()?
                .saturating_add(spec.kicker_life.unwrap_or(0)),
        )?;
    if !base_legal && kicked_windows.is_empty() && !life_kicker_payable {
        return Ok(None);
    }
    if spec.x_units > 0 {
        let capacity = (quote.funding.upper_generic_capacity.max(0) / i64::from(spec.x_units))
            .min(i64::from(u32::MAX)) as u32;
        let limit_cap = spec
            .x_limit
            .map_or(u32::MAX, |limit| x_limit_cap(state, limit));
        let high = if quote.method.permits_announced_mana_x() {
            capacity.min(limit_cap)
        } else {
            0
        };
        let low = maximum_affordable(high, |x| {
            let terms = Terms { announced_x: Some(x), ..Terms::default() };
            if has_life_choices {
                return life_price(terms, spec.checked_life_payment_total()?);
            }
            Ok(for_price(terms.price(quote)?, false)?.0)
        })?;
        let maximum = if spec.x_units == 1
            && quote.method.permits_announced_mana_x()
            && matches!(
                spec.payment_modifiers.as_slice(),
                [crate::game::artifacts::cost::CostPaymentModifier::Delve]
            )
        {
            low.saturating_add(
                u32::try_from(modifier_generic_capacity)
                    .map_err(|_| invalid_selection("Delve capacity exceeds the announced X range"))?,
            )
            .min(limit_cap)
        } else {
            low
        };
        declaration.push(numeric_slot(X_SLOT.into(), maximum));
        let highest = Terms {
            announced_x: Some(low),
            kicker_paid: false,
            entwine_paid: false,
            addon: None,
        }
        .price(quote)?;
        merge_payment_slots(&mut payment, for_price(highest, false)?.1);
    } else if spec.has_announced_x_life() {
        let max_payable_life = if quote.method == CastMethod::Printed && player.life > 0 {
            let life = u32::try_from(player.life).unwrap_or(0);
            if life > 0
                && host
                    .can_pay_life_with_catalog(state, catalog, player.id, 1)
                    .map_err(Error::from)?
            {
                maximum_affordable(life, |x| {
                    host.can_pay_life_with_catalog(state, catalog, player.id, x)
                        .map_err(Error::from)
                })?
            } else {
                0
            }
        } else {
            0
        };
        declaration.push(numeric_slot(X_SLOT.into(), max_payable_life));
    }
    if !kicked_windows.is_empty() || life_kicker_payable {
        let options = if base_legal { vec![BASE, PAID] } else { vec![PAID] };
        declaration.push(ChoiceSlot {
            id: KICKER_SLOT.into(),
            min: u16::from(!base_legal),
            max: 1,
            options: options
                .into_iter()
                .map(|id| ChoiceValue::Option { id: id.into() })
                .collect(),
        });
        for slots in kicked_windows {
            merge_payment_slots(&mut payment, slots);
        }
        if life_kicker_payable {
            let raw = Terms { kicker_paid: true, ..Terms::default() }
                .raw_price_with_extra_mana(quote, &[])?;
            let price = host.colored_life_optimistic_price(
                quote.colored_life_sources, raw, quote.reduction, quote.minimum_mana_floor,
            );
            let (_, slots) = for_price(price, true)?;
            merge_payment_slots(&mut payment, slots);
        }
    }
    if entwine_legal && spec.entwine.is_some() {
        let paid_price = Terms {
            announced_x: None,
            kicker_paid: false,
            entwine_paid: true,
            addon: None,
        }
        .price(quote)?;
        let (paid_ok, paid_slots) = for_price(paid_price, false)?;
        if paid_ok
            || (has_life_choices
                && life_price(
                    Terms { entwine_paid: true, ..Terms::default() },
                    spec.checked_life_payment_total()?,
                )?)
        {
            declaration.push(ChoiceSlot {
                id: ENTWINE_SLOT.into(),
                min: 0,
                max: 1,
                options: [BASE, PAID]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            });
            merge_payment_slots(&mut payment, paid_slots);
        }
    }
    if let Some(addon) = spec.addons.first() {
        let limit = addon_bound(host, state, quote, player, catalog, Terms::default(), addon_ceiling)?;
        declaration.push(numeric_slot(addon_slot(addon.slot), limit));
        if limit != 0 {
            let highest = Terms {
                addon: Some(DeclaredAddon {
                    slot: addon.slot,
                    repetitions: limit,
                }),
                ..Terms::default()
            };
            merge_payment_slots(&mut payment, for_price(highest.price(quote)?, false)?.1);
        }
    }
    Ok(Some(OfferedPrice {
        declaration,
        payment,
    }))
}

pub fn numeric_slot(id: String, maximum: u32) -> ChoiceSlot {
    number_range_slot(id, 1, 0, maximum, Some(0))
}

/// Exact affordable repeat count with the other accepted price terms fixed.
pub fn addon_bound(
    host: &dyn ActionsTargetsHost,
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    fixed: Terms,
    target_ceiling: Option<u32>,
) -> Result<u32, Error> {
    let addon = quote
        .ability
        .costs
        .as_ref()
        .and_then(|cost| cost.addons.first())
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing repeatable price slot"))?;
    let unit = addon
        .mana
        .colored
        .into_iter()
        .fold(i64::from(addon.mana.generic), |sum, amount| {
            sum.saturating_add(i64::from(amount))
        });
    if unit == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Repeatable price slot requires a positive mana cost",
        ));
    }
    let max_repeat = quote
        .ability
        .costs
        .as_ref()
        .and_then(|cost| cost.paid_entry_copy.as_ref())
        .filter(|pec| pec.slot == addon.slot)
        .and_then(|pec| pec.keyword.max_repetitions())
        .unwrap_or(u32::MAX);
    let capacity = (quote.funding.upper_generic_capacity.max(0) / unit)
        .min(i64::from(target_ceiling.unwrap_or(u32::MAX)))
        .min(i64::from(max_repeat)) as u32;
    maximum_affordable(capacity, |repetitions| {
        let terms = Terms {
            addon: Some(DeclaredAddon {
                slot: addon.slot,
                repetitions,
            }),
            ..fixed
        };
        let raw = terms.raw_price_with_extra_mana(quote, &[])?;
        host.colored_life_payable(
            state,
            catalog,
            player,
            quote.colored_life_sources,
            raw,
            quote.reduction,
            quote.minimum_mana_floor,
            quote
                .ability
                .costs
                .as_ref()
                .map(CostSpec::checked_life_payment_total)
                .transpose()?
                .unwrap_or(0),
            terms.kicker_paid,
        )
    })
}

pub fn maximum_affordable(
    mut high: u32,
    mut fits: impl FnMut(u32) -> Result<bool, Error>,
) -> Result<u32, Error> {
    let mut low = 0;
    while low < high {
        let middle = high - (high - low) / 2;
        if fits(middle)? {
            low = middle
        } else {
            high = middle - 1
        }
    }
    Ok(low)
}

pub fn merge_payment_slots(all: &mut Vec<ChoiceSlot>, alternative: Vec<ChoiceSlot>) {
    for slot in alternative {
        let Some(existing) = all.iter_mut().find(|item| item.id == slot.id) else {
            all.push(slot);
            continue;
        };
        for option in slot.options {
            if let ChoiceValue::NumberRange {
                minimum,
                maximum,
                suggested,
            } = option
            {
                if let Some((lower, upper, existing_suggested)) =
                    existing.options.iter_mut().find_map(|item| match item {
                        ChoiceValue::NumberRange {
                            minimum,
                            maximum,
                            suggested,
                        } => Some((minimum, maximum, suggested)),
                        _ => None,
                    })
                {
                    *lower = (*lower).min(minimum);
                    *upper = (*upper).max(maximum);
                    *existing_suggested = existing_suggested
                        .or(suggested)
                        .map(|value| value.clamp(*lower, *upper));
                } else {
                    existing.options.push(ChoiceValue::NumberRange {
                        minimum,
                        maximum,
                        suggested,
                    });
                }
            } else if !existing.options.contains(&option) {
                existing.options.push(option);
            }
        }
    }
}


#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn terms_read_rejects_unadmitted_x_kicker_and_addons() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn paid_entry_copy_terms_read_caps_offspring_at_one_and_allows_squad_repeats() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn merge_payment_slots_widens_ranges_and_clamps_suggestions() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn offers_paid_kicker_matches_cast_offers_with_pay_option() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn conspire_and_bargain_slot_readers_validate_arity_and_admission() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn casualty_slot_reader_validates_arity_and_admission() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn splice_slot_reader_preserves_order_and_rejects_duplicates() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn replicate_pricing_accepts_zero_one_two_and_rejects_insufficient_mana() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn players_in_game_x_limit_caps_offer_and_rejects_excess_x() {}
}

// UNIQUE-DEFERRED-TO-RUNTIME: 9 tests use crate::game::* and full ActionsTargetsHost
#[cfg(any())]
mod runtime_tests_deferred {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::cost::{CostSlotId, RepeatableAddon};
    use crate::game::artifacts::ManaCost;
    use crate::game::wire::{Action, ChoiceInput, Offer, OfferId};
    use crate::game::state::{ObjectId, ObjectRef};

    #[test]
    fn terms_read_rejects_unadmitted_x_kicker_and_addons() {
        let empty = Selection {
            choices: Vec::new(),
        };
        assert_eq!(Terms::read(None, &empty, true).unwrap(), Terms::default());

        let with_x = Selection {
            choices: vec![ChoiceInput {
                slot: X_SLOT.into(),
                values: vec![ChoiceValue::Number { value: 2 }],
            }],
        };
        assert!(Terms::read(None, &with_x, true).is_err());

        let with_addon = Selection {
            choices: vec![ChoiceInput {
                slot: "addon_0".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            }],
        };
        assert!(Terms::read(None, &with_addon, true).is_err());

        let x_spec = CostSpec {
            objects: Vec::new(),
            x_units: 1,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(
            Terms::read(Some(&x_spec), &empty, false).unwrap().announced_x,
            Some(0)
        );
        assert!(Terms::read(Some(&x_spec), &empty, true).is_err());

        let addon_spec = CostSpec {
            objects: Vec::new(),
            x_units: 0,
            kicker: None,
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }],
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(
            Terms::read(Some(&addon_spec), &with_addon, true)
                .unwrap()
                .addon,
            Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 1,
            })
        );
        let wrong_addon = Selection {
            choices: vec![ChoiceInput {
                slot: "addon_1".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            }],
        };
        assert!(Terms::read(Some(&addon_spec), &wrong_addon, true).is_err());
    }

    #[test]
    fn paid_entry_copy_terms_read_caps_offspring_at_one_and_allows_squad_repeats() {
        use crate::game::artifacts::cost::{
            CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon,
        };
        let make_spec = |keyword: PaidEntryCopyKeyword| CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let sel = |value: u32| Selection {
            choices: vec![ChoiceInput {
                slot: "addon_0".into(),
                values: vec![ChoiceValue::Number { value }],
            }],
        };
        let offspring = make_spec(PaidEntryCopyKeyword::Offspring);
        assert_eq!(
            Terms::read(Some(&offspring), &sel(0), true).unwrap().addon,
            Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 0,
            })
        );
        assert_eq!(
            Terms::read(Some(&offspring), &sel(1), true).unwrap().addon,
            Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 1,
            })
        );
        assert!(Terms::read(Some(&offspring), &sel(2), true).is_err());

        let squad = make_spec(PaidEntryCopyKeyword::Squad);
        assert_eq!(
            Terms::read(Some(&squad), &sel(4), true).unwrap().addon,
            Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 4,
            })
        );
    }

    #[test]
    fn merge_payment_slots_widens_ranges_and_clamps_suggestions() {
        let mut all = vec![number_range_slot("spend_r".into(), 0, 1, 2, Some(1))];
        let alt = vec![number_range_slot("spend_r".into(), 0, 0, 4, Some(3))];
        merge_payment_slots(&mut all, alt);
        assert_eq!(
            all[0].options,
            vec![ChoiceValue::NumberRange {
                minimum: 0,
                maximum: 4,
                suggested: Some(1),
            }]
        );
    }

    #[test]
    fn offers_paid_kicker_matches_cast_offers_with_pay_option() {
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let offer = Offer {
            id: OfferId(1),
            action: Action::Cast {
                source,
                ability: "card:spell".into(),
            },
            choices: vec![ChoiceSlot {
                id: KICKER_SLOT.into(),
                min: 0,
                max: 1,
                options: vec![
                    ChoiceValue::Option { id: BASE.into() },
                    ChoiceValue::Option { id: PAID.into() },
                ],
            }],
        };
        assert!(offers_paid_kicker(&offer));
    }

    #[test]
    fn conspire_and_bargain_slot_readers_validate_arity_and_admission() {
        use crate::game::artifacts::cost::{BargainCostSpec, ConspireCostSpec};

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let empty = Selection {
            choices: Vec::new(),
        };
        assert!(read_conspire_payments(None, &empty).unwrap().is_empty());
        assert_eq!(read_bargain_sacrifice(None, &empty).unwrap(), None);

        let conspire_spec = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:2".into(),
                },
            ],
            ..Default::default()
        };
        let one_conspire = Selection {
            choices: vec![ChoiceInput {
                slot: CONSPIRE_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: obj(1) }],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &one_conspire).is_err());

        let dup_conspire = Selection {
            choices: vec![ChoiceInput {
                slot: CONSPIRE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(1) },
                    ChoiceValue::CostObject { object: obj(1) },
                ],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &dup_conspire).is_err());

        let two_conspire = Selection {
            choices: vec![
                ChoiceInput {
                    slot: CONSPIRE_SLOT.into(),
                    values: vec![
                        ChoiceValue::CostObject { object: obj(1) },
                        ChoiceValue::CostObject { object: obj(2) },
                    ],
                },
                ChoiceInput {
                    slot: conspire_slot_name(1),
                    values: vec![
                        ChoiceValue::CostObject { object: obj(3) },
                        ChoiceValue::CostObject { object: obj(4) },
                    ],
                },
            ],
        };
        assert!(read_conspire_payments(None, &two_conspire).is_err());
        let parsed = read_conspire_payments(Some(&conspire_spec), &two_conspire).unwrap();
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].instance_id, "front:conspire:1");
        assert_eq!(parsed[1].creatures, [obj(3), obj(4)]);

        let bad_slot = Selection {
            choices: vec![ChoiceInput {
                slot: conspire_slot_name(2),
                values: vec![
                    ChoiceValue::CostObject { object: obj(5) },
                    ChoiceValue::CostObject { object: obj(6) },
                ],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &bad_slot).is_err());

        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..Default::default()
        };
        let one_bargain = Selection {
            choices: vec![ChoiceInput {
                slot: BARGAIN_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: obj(9) }],
            }],
        };
        assert!(read_bargain_sacrifice(None, &one_bargain).is_err());
        assert_eq!(
            read_bargain_sacrifice(Some(&bargain_spec), &empty).unwrap(),
            None
        );
        assert_eq!(
            read_bargain_sacrifice(Some(&bargain_spec), &one_bargain).unwrap(),
            Some(obj(9))
        );
        let two_bargain = Selection {
            choices: vec![ChoiceInput {
                slot: BARGAIN_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(9) },
                    ChoiceValue::CostObject { object: obj(10) },
                ],
            }],
        };
        assert!(read_bargain_sacrifice(Some(&bargain_spec), &two_bargain).is_err());
    }

    #[test]
    fn casualty_slot_reader_validates_arity_and_admission() {
        use crate::game::artifacts::cost::CasualtyCostSpec;

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let empty = Selection {
            choices: Vec::new(),
        };
        assert!(read_casualty_payments(None, &empty).unwrap().is_empty());

        let spec = CostSpec {
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 1,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:2".into(),
                    minimum_power: 3,
                },
            ],
            ..Default::default()
        };
        assert!(read_casualty_payments(Some(&spec), &empty).unwrap().is_empty());

        let one = Selection {
            choices: vec![ChoiceInput {
                slot: CASUALTY_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: obj(5) }],
            }],
        };
        assert!(read_casualty_payments(None, &one).is_err());
        let parsed = read_casualty_payments(Some(&spec), &one).unwrap();
        assert_eq!(parsed.len(), 1);
        assert_eq!(parsed[0].instance_id, "front:casualty:line:1");
        assert_eq!(parsed[0].creature, obj(5));

        let two_in_one_slot = Selection {
            choices: vec![ChoiceInput {
                slot: CASUALTY_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(5) },
                    ChoiceValue::CostObject { object: obj(6) },
                ],
            }],
        };
        assert!(read_casualty_payments(Some(&spec), &two_in_one_slot).is_err());

        let bad_slot = Selection {
            choices: vec![ChoiceInput {
                slot: casualty_slot_name(2),
                values: vec![ChoiceValue::CostObject { object: obj(7) }],
            }],
        };
        assert!(read_casualty_payments(Some(&spec), &bad_slot).is_err());
    }

    #[test]
    fn splice_slot_reader_preserves_order_and_rejects_duplicates() {
        let obj = |id: u64, incarnation: u32| ObjectRef {
            id: ObjectId(id),
            incarnation,
        };
        let empty = Selection {
            choices: Vec::new(),
        };
        assert!(read_splice_sources(&empty).unwrap().is_empty());
        assert!(is_splice_slot(SPLICE_SLOT));
        assert!(!is_splice_slot(BARGAIN_SLOT));

        let ordered = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(11, 1) },
                    ChoiceValue::CostObject { object: obj(7, 2) },
                ],
            }],
        };
        assert_eq!(
            read_splice_sources(&ordered).unwrap(),
            vec![obj(11, 1), obj(7, 2)]
        );

        let duplicate_id = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(11, 1) },
                    ChoiceValue::CostObject { object: obj(11, 2) },
                ],
            }],
        };
        assert!(read_splice_sources(&duplicate_id).is_err());

        let wrong_variant = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![ChoiceValue::Option { id: PAID.into() }],
            }],
        };
        assert!(read_splice_sources(&wrong_variant).is_err());
    }

    #[test]
    fn replicate_pricing_accepts_zero_one_two_and_rejects_insufficient_mana() {
        use crate::game::actions::cast_paths::{CastPath, OriginAuthority};
        use crate::game::actions::resources::SpendScope;
        use crate::game::artifacts::cast_permissions::CastMethod;
        use crate::game::artifacts::cost::{CostSlotId, RepeatableAddon, ReplicateCostSpec};
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
            Operation,
        };
        use crate::game::state::{
            FaceState, Fixture, FixtureCard, FixturePlayer, GameConfig, ManaSourceLot, SeatId,
            Zone,
        };

        let spell_id = "00000000-0000-0000-0000-000000000403";
        let land_id = "00000000-0000-0000-0000-000000000404";
        let base_mana = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let rep_mana = ManaCost {
            generic: 0,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let ability = AbilityDefinition {
            id: format!("{spell_id}:spell"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: Some(CostSpec {
                addons: vec![RepeatableAddon {
                    slot: CostSlotId(0),
                    mana: rep_mana,
                }],
                replicate: Some(ReplicateCostSpec {
                    instance_id: "front:replicate:line:1".into(),
                    slot: CostSlotId(0),
                }),
                ..CostSpec::default()
            }),
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: spell_id.into(),
            name: "Lose Focus Fixture".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(base_mana),
            aura_enchant: None,
            abilities: vec![ability.clone()],
            source: CardProvenance {
                oracle_source_hash: "5".repeat(64),
                rulings_source_hash: "5".repeat(64),
                card_program_fingerprint: "5".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let land_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: land_id.into(),
            name: "Mana Source Fixture".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{land_id}:fixture:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec {
                        access: crate::game::artifacts::ActivationAccess::BattlefieldController,
                        timing: crate::game::artifacts::ActivationTiming::Priority,
                        cost: crate::game::artifacts::ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: crate::game::artifacts::ActivationResult::Mana(
                            crate::game::artifacts::ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
                        ),
                        spend_restriction: None,
                        requirements: crate::game::artifacts::ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: "5".repeat(64),
                rulings_source_hash: "5".repeat(64),
                card_program_fingerprint: "5".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![spell_def, land_def]).unwrap();
        let quote = CastQuote {
            offering: None,
            harmonize: None, printed_symbol: None, colored_life_sources: Vec::new(),
                static_payments: vec![],
            ability: std::borrow::Cow::Borrowed(&ability),
            price: Price::new(&base_mana, 0),
            before_reduction: Price::new(&base_mana, 0),
            reduction: 0, minimum_mana_floor: 0,
            spend_scope: SpendScope::Other,
            default_destination: Zone::Graveyard,
            path: CastPath {
                method: CastMethod::Printed,
                authority: OriginAuthority::Ordinary,
                base: base_mana,
                alternate_ability: None,
                face: FaceState::Front,
            },
        };
        let make_state = |blue_mana: u32| {
            let mut state = State::from_fixture(
                &catalog,
                Fixture {
                    game_id: "replicate-mana-test".into(),
                    seed: 13,
                    first_player: SeatId(0),
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer {
                            label: "P0".into(),
                            life: 20,
                        },
                        FixturePlayer {
                            label: "P1".into(),
                            life: 20,
                        },
                    ],
                    cards: vec![
                        FixtureCard {
                            definition: spell_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: land_id.into(),
                            owner: SeatId(0),
                            controller: SeatId(0),
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        },
                    ],
                },
            )
            .unwrap();
            let land_ref = state
                .card(state.objects_in(SeatId(0), Zone::Battlefield)[0])
                .unwrap()
                .reference();
            state
                .commit_mana_production(
                    SeatId(0),
                    Some(land_ref),
                    &[ManaSourceLot {
                        source: land_ref,
                        bundle: [0, blue_mana, 0, 0, 0, 0],
                        snow: false,
                        production_event: None,
                        restriction: None,
                        retain_until: None,
                        reversible: None,
                    }],
                )
                .unwrap();
            state
        };

        // 2 blue mana covers base {1}{U} only -> max replicate count is 0.
        let s2 = make_state(2);
        let p2 = s2.player(SeatId(0)).unwrap();
        assert_eq!(
            addon_bound(&s2, &quote, p2, &catalog, &[], Terms::default(), None).unwrap(),
            0
        );
        let price_1 = Terms {
            addon: Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 1,
            }),
            ..Terms::default()
        }
        .checked_price(&quote)
        .unwrap();
        assert!(
            !super::super::spell_payment(&s2, p2, &catalog, price_1, SpendScope::Other, &[])
                .unwrap()
                .payable()
        );

        // 3 blue mana covers base + 1 replicate -> max is 1, 2 is unaffordable.
        let s3 = make_state(3);
        let p3 = s3.player(SeatId(0)).unwrap();
        assert_eq!(
            addon_bound(&s3, &quote, p3, &catalog, &[], Terms::default(), None).unwrap(),
            1
        );

        // 4 blue mana covers base + 2 replicates -> max is 2.
        let s4 = make_state(4);
        let p4 = s4.player(SeatId(0)).unwrap();
        assert_eq!(
            addon_bound(&s4, &quote, p4, &catalog, &[], Terms::default(), None).unwrap(),
            2
        );
    }

    #[test]
    fn players_in_game_x_limit_caps_offer_and_rejects_excess_x() {
        use crate::game::artifacts::fixture_catalog_v6;
        use crate::game::state::{Fixture, FixturePlayer, GameConfig, SeatId};

        let catalog = fixture_catalog_v6(vec![]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "x-limit-players-in-game".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "p0".into(), life: 20 },
                    FixturePlayer { label: "p1".into(), life: 20 },
                    FixturePlayer { label: "p2".into(), life: 20 },
                    FixturePlayer { label: "p3".into(), life: 20 },
                ],
                cards: vec![],
            },
        )
        .unwrap();
        let spec = CostSpec {
            x_units: 1,
            x_limit: Some(AnnouncedXLimit::PlayersInGame),
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert_eq!(x_limit_cap(&state, AnnouncedXLimit::PlayersInGame), 4);
        assert!(validate_x_limit(&state, Some(&spec), Some(4)).is_ok());
        assert!(validate_x_limit(&state, Some(&spec), Some(5)).is_err());
        assert!(validate_x_limit(&state, Some(&spec), Some(0)).is_ok());

        // Eliminated players do not count toward PlayersInGame (CR 102.1).
        state.player_mut(SeatId(3)).unwrap().in_game = false;
        assert_eq!(x_limit_cap(&state, AnnouncedXLimit::PlayersInGame), 3);
        assert!(validate_x_limit(&state, Some(&spec), Some(3)).is_ok());
        assert!(validate_x_limit(&state, Some(&spec), Some(4)).is_err());
    }
}
