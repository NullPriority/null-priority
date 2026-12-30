//! Declared casting price operands. The snapshot supplies all capacity.

use super::payment::Price;
use super::{cast_costs::CastQuote, choice_values, funding};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::CostSpec;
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
}

impl Terms {
    pub(super) fn read(
        spec: Option<&CostSpec>,
        selection: &Selection,
        complete: bool,
    ) -> Result<Self, Error> {
        let x_allowed = spec.is_some_and(|cost| cost.x_units != 0);
        let kicker_allowed = spec.is_some_and(|cost| cost.kicker.is_some());
        let announced_x = match choice_values(selection, X_SLOT) {
            [] if x_allowed && !complete => Some(0),
            [] if !x_allowed => None,
            [ChoiceValue::Number { value }] if x_allowed => Some(*value),
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "An admitted exact X is required",
                ));
            }
        };
        let kicker_paid = match choice_values(selection, KICKER_SLOT) {
            [] => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == BASE => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == PAID => true,
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "The selected kicker was not admitted",
                ));
            }
        };
        Ok(Self {
            announced_x,
            kicker_paid,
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
        }
        price.reduce_generic(quote.reduction)
    }

    pub(super) fn checked_price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        if quote.path.method != CastMethod::Printed && self.announced_x.is_some_and(|x| x != 0) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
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
        let all: Vec<_> = sources.iter().collect();
        let upper = funding::upper_pool(player.mana.map(i64::from), &all)?;
        // The closed fixed price has no X-dependent reducers or targets.
        // Compute an optimistic numeric bound, then prove its feasible prefix.
        let mut high = if quote.path.method == CastMethod::Printed {
            upper
                .into_iter()
                .sum::<i64>()
                .saturating_add(quote.reduction)
                .min(i64::from(u32::MAX)) as u32
        } else {
            0
        };
        let mut low = 0;
        while low < high {
            let x = high - (high - low) / 2;
            let price = Terms {
                announced_x: Some(x),
                kicker_paid: false,
            }
            .price(quote);
            if for_price(price)?.payable() {
                low = x;
            } else {
                high = x - 1;
            }
        }
        declaration.push(ChoiceSlot {
            id: X_SLOT.into(),
            min: 1,
            max: 1,
            options: vec![ChoiceValue::NumberRange {
                minimum: 0,
                maximum: low,
                suggested: Some(0),
            }],
        });
        let highest = Terms {
            announced_x: Some(low),
            kicker_paid: false,
        }
        .price(quote);
        merge_payment_slots(&mut payment, for_price(highest)?.slots()?);
    }
    if spec.kicker.is_some() {
        let paid = Terms {
            announced_x: None,
            kicker_paid: true,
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
    Ok(Some(OfferedPrice {
        declaration,
        payment,
    }))
}

fn merge_payment_slots(all: &mut Vec<ChoiceSlot>, alternative: Vec<ChoiceSlot>) {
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
