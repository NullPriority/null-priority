//! Declared casting price operands. The snapshot supplies all capacity.

use super::grouped_targets::addon_slot;
use super::payment::{Price, invalid_selection, number_range_slot, single_number};
use super::{cast_costs::CastQuote, choice_values, funding};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::{CostSpec, DeclaredAddon};
use crate::game::state::{Player, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub(super) const X_SLOT: &str = "x";
pub(super) const KICKER_SLOT: &str = "kicker";
const BASE: &str = "base";
const PAID: &str = "pay";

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
pub(super) struct Terms {
    pub announced_x: Option<u32>,
    pub kicker_paid: bool,
    pub addon: Option<DeclaredAddon>,
}

impl Terms {
    pub(super) fn read(
        spec: Option<&CostSpec>,
        selection: &Selection,
        complete: bool,
    ) -> Result<Self, Error> {
        let x_allowed = spec.is_some_and(|cost| cost.x_units != 0);
        let kicker_allowed = spec.is_some_and(|cost| cost.kicker.is_some());
        let announced_x = if x_allowed {
            match single_number(selection, X_SLOT, "An admitted exact X is required")? {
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
        let addon = if let Some(addon) = spec.and_then(|cost| cost.addons.first()) {
            match single_number(
                selection,
                &addon_slot(addon.slot),
                "An exact repeatable price count is required",
            )? {
                Some(value) => Some(DeclaredAddon {
                    slot: addon.slot,
                    repetitions: value,
                }),
                None if !complete => None,
                None => {
                    return Err(invalid_selection(
                        "An exact repeatable price count is required",
                    ));
                }
            }
        } else {
            None
        };
        Ok(Self {
            announced_x,
            kicker_paid,
            addon,
        })
    }

    pub(super) fn price(self, quote: &CastQuote<'_>) -> Price {
        let spec = quote.ability.costs.as_ref();
        let mut price = quote.before_reduction;
        if let Some(cost) = spec {
            if let Some(x) = self.announced_x {
                price = price.add_generic(i64::from(x) * i64::from(cost.x_units));
            }
            if self.kicker_paid {
                price = price.add_fixed(
                    cost.kicker
                        .as_ref()
                        .expect("kicker declaration was validated"),
                );
            }
            if let Some(addon) = self.addon {
                let approved = cost
                    .addons
                    .iter()
                    .find(|price| price.slot == addon.slot)
                    .expect("repeatable price declaration was validated");
                price = price.add_repetitions(&approved.mana, addon.repetitions);
            }
        }
        price.reduce_generic(quote.reduction)
    }

    pub(super) fn checked_price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        if quote.path.method != CastMethod::Printed && self.announced_x.is_some_and(|x| x != 0) {
            return Err(invalid_selection(
                "This fixed alternate price requires X to be zero",
            ));
        }
        Ok(self.price(quote))
    }
}

pub(super) struct OfferedPrice {
    pub declaration: Vec<ChoiceSlot>,
    pub payment: Vec<ChoiceSlot>,
}

pub(super) fn offer(
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    sources: &[funding::FundingGroup],
    addon_ceiling: Option<u32>,
) -> Result<Option<OfferedPrice>, Error> {
    let for_price =
        |price| super::spell_payment(state, player, catalog, price, quote.spend_scope, sources);
    let base = for_price(quote.price)?;
    if !base.payable() {
        return Ok(None);
    }
    let mut declaration = Vec::new();
    let mut payment = base.slots()?;
    let Some(spec) = quote.ability.costs.as_ref() else {
        return Ok(Some(OfferedPrice {
            declaration,
            payment,
        }));
    };
    if spec.x_units > 0 {
        let capacity = (upper_generic_capacity(player, sources, quote.reduction)?
            / i64::from(spec.x_units))
            .min(i64::from(u32::MAX)) as u32;
        // The closed fixed price has no X-dependent reducers or targets.
        // Compute an optimistic numeric bound, then prove its feasible prefix.
        let high = if quote.path.method == CastMethod::Printed {
            capacity
        } else {
            0
        };
        let low = maximum_affordable(high, |x| {
            let price = Terms {
                announced_x: Some(x),
                kicker_paid: false,
                addon: None,
            }
            .price(quote);
            Ok(for_price(price)?.payable())
        })?;
        declaration.push(numeric_slot(X_SLOT.into(), low));
        let highest = Terms {
            announced_x: Some(low),
            kicker_paid: false,
            addon: None,
        }
        .price(quote);
        merge_payment_slots(&mut payment, for_price(highest)?.slots()?);
    }
    if spec.kicker.is_some() {
        let paid = Terms {
            announced_x: None,
            kicker_paid: true,
            addon: None,
        }
        .price(quote);
        let paid = for_price(paid)?;
        if paid.payable() {
            declaration.push(ChoiceSlot {
                id: KICKER_SLOT.into(),
                min: 0,
                max: 1,
                options: [BASE, PAID]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            });
            merge_payment_slots(&mut payment, paid.slots()?);
        }
    }
    if let Some(addon) = spec.addons.first() {
        let limit = addon_bound(
            state,
            quote,
            player,
            catalog,
            sources,
            Terms::default(),
            addon_ceiling,
        )?;
        declaration.push(numeric_slot(addon_slot(addon.slot), limit));
        if limit != 0 {
            let highest = Terms {
                addon: Some(DeclaredAddon {
                    slot: addon.slot,
                    repetitions: limit,
                }),
                ..Terms::default()
            };
            merge_payment_slots(&mut payment, for_price(highest.price(quote))?.slots()?);
        }
    }
    Ok(Some(OfferedPrice {
        declaration,
        payment,
    }))
}

fn upper_generic_capacity(
    player: &Player,
    sources: &[funding::FundingGroup],
    reduction: i64,
) -> Result<i64, Error> {
    let groups: Vec<_> = sources.iter().collect();
    let upper = funding::upper_pool(player.mana.map(i64::from), &groups)?;
    Ok(upper.into_iter().sum::<i64>().saturating_add(reduction))
}

pub(super) fn numeric_slot(id: String, maximum: u32) -> ChoiceSlot {
    number_range_slot(id, 1, 0, maximum, Some(0))
}

/// Exact affordable repeat count with the other accepted price terms fixed.
pub(super) fn addon_bound(
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    sources: &[funding::FundingGroup],
    fixed: Terms,
    target_ceiling: Option<u32>,
) -> Result<u32, Error> {
    let addon = quote
        .ability
        .costs
        .as_ref()
        .and_then(|cost| cost.addons.first())
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing repeatable price slot"))?;
    let unit =
        i64::from(addon.mana.generic) + addon.mana.colored.into_iter().map(i64::from).sum::<i64>();
    if unit == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Repeatable price slot requires a positive mana cost",
        ));
    }
    let capacity = (upper_generic_capacity(player, sources, quote.reduction)? / unit)
        .min(i64::from(target_ceiling.unwrap_or(u32::MAX))) as u32;
    maximum_affordable(capacity, |repetitions| {
        let terms = Terms {
            addon: Some(DeclaredAddon {
                slot: addon.slot,
                repetitions,
            }),
            ..fixed
        };
        Ok(super::spell_payment(
            state,
            player,
            catalog,
            terms.checked_price(quote)?,
            quote.spend_scope,
            sources,
        )?
        .payable())
    })
}

fn maximum_affordable(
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

pub(super) fn merge_payment_slots(all: &mut Vec<ChoiceSlot>, alternative: Vec<ChoiceSlot>) {
    for slot in alternative {
        let Some(existing) = all.iter_mut().find(|item| item.id == slot.id) else {
            all.push(slot);
            continue;
        };
        for option in slot.options {
            if let ChoiceValue::NumberRange {
                minimum, maximum, ..
            } = option
            {
                if let [
                    ChoiceValue::NumberRange {
                        minimum: lower,
                        maximum: upper,
                        ..
                    },
                ] = existing.options.as_mut_slice()
                {
                    *lower = (*lower).min(minimum);
                    *upper = (*upper).max(maximum);
                }
            } else if !existing.options.contains(&option) {
                existing.options.push(option);
            }
        }
    }
}
