//! Paid-cost quotes and exact spend from the realized native pool.

use super::{choice_values, funding};
use funding::{FundingGroup, FundingStep};
use serde::{Deserialize, Serialize};

use crate::game::artifacts::ManaCost;
use crate::game::state::{ManaPool, ObjectRef};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use crate::mana_search::{Pool, ordinary_mana_payment};
use crate::mana_solver::SolverDemand;

pub(super) const PAYMENT: &str = "payment";
pub(super) const MANA_SOURCES: &str = "mana_sources";
const AUTO: &str = "auto";
const MANUAL: &str = "manual";
const SPEND: [&str; 6] = [
    "spend_w", "spend_u", "spend_b", "spend_r", "spend_g", "spend_c",
];
const RESERVE: [&str; 6] = [
    "reserve_w",
    "reserve_u",
    "reserve_b",
    "reserve_r",
    "reserve_g",
    "reserve_c",
];

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Price {
    generic: i64,
    fixed: Pool,
}

impl Price {
    pub(super) fn new(mana: &ManaCost, prior_command_casts: u32) -> Self {
        Self {
            generic: i64::from(mana.generic) + 2 * i64::from(prior_command_casts),
            fixed: mana.colored.map(i64::from),
        }
    }

    pub(super) fn reduce_generic(self, reduction: i64) -> Self {
        Self {
            generic: (self.generic - reduction).max(0),
            ..self
        }
    }

    fn total(self) -> i64 {
        self.fixed.iter().sum::<i64>() + self.generic
    }

    fn demand(self, reserve: Pool) -> SolverDemand {
        SolverDemand {
            fixed: self.fixed,
            generic: self.generic,
            reserve,
        }
    }

    pub(super) fn advice(self) -> (ManaPool, u64) {
        (self.fixed.map(|amount| amount as u32), self.generic as u64)
    }
}

#[derive(Debug)]
pub(super) struct PaymentPlan {
    pub steps: Vec<FundingStep>,
    pub remaining: ManaPool,
    pub spent: ManaPool,
}

pub(super) struct PaymentWindow<'a> {
    start: Pool,
    price: Price,
    groups: Vec<&'a FundingGroup>,
    upper: Pool,
    legacy: bool,
}

struct Intent {
    manual: bool,
    reserve: Pool,
    spend: [Option<i64>; 6],
}

impl Intent {
    fn read(selection: &Selection) -> Result<Self, Error> {
        let manual = match choice_values(selection, PAYMENT) {
            [] => false,
            [ChoiceValue::Option { id }] if id == AUTO => false,
            [ChoiceValue::Option { id }] if id == MANUAL => true,
            _ => return Err(invalid("Expected an offered payment method")),
        };
        let mut reserve = [0; 6];
        let mut spend = [None; 6];
        for index in 0..6 {
            reserve[index] = number(selection, RESERVE[index])?.unwrap_or(0);
            spend[index] = number(selection, SPEND[index])?;
        }
        if !manual
            && (spend.iter().any(Option::is_some)
                || !choice_values(selection, MANA_SOURCES).is_empty())
        {
            return Err(invalid(
                "Explicit spend or mana sources require manual payment",
            ));
        }
        Ok(Self {
            manual,
            reserve,
            spend,
        })
    }

    fn is_spending(&self) -> bool {
        self.spend.iter().any(Option::is_some)
    }
}

fn number(selection: &Selection, slot: &str) -> Result<Option<i64>, Error> {
    match choice_values(selection, slot) {
        [] => Ok(None),
        [ChoiceValue::Number { value }] => Ok(Some(i64::from(*value))),
        _ => Err(invalid("Expected one numeric payment amount")),
    }
}

fn invalid(message: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}

fn slot(id: &str, max: u16, options: Vec<ChoiceValue>) -> ChoiceSlot {
    ChoiceSlot {
        id: id.into(),
        min: 0,
        max,
        options,
    }
}

fn range(min: i64, max: i64) -> ChoiceValue {
    ChoiceValue::NumberRange {
        minimum: min as u32,
        maximum: max as u32,
        suggested: None,
    }
}

impl<'a> PaymentWindow<'a> {
    pub(super) fn new(
        start: ManaPool,
        price: Price,
        discovered: &'a [FundingGroup],
        reserved: Option<ObjectRef>,
        legacy: bool,
    ) -> Result<Self, Error> {
        let start = start.map(i64::from);
        let groups: Vec<_> = discovered
            .iter()
            .filter(|group| Some(group.source) != reserved)
            .collect();
        let upper = if price.total() == 0 {
            start
        } else {
            funding::upper_pool(start, &groups)?
        };
        Ok(Self {
            start,
            price,
            groups,
            upper,
            legacy,
        })
    }

    pub(super) fn payable(&self) -> bool {
        funding::payable(self.start, &self.groups, self.price.demand([0; 6]))
    }

    pub(super) fn slots(&self) -> Result<Vec<ChoiceSlot>, Error> {
        if self.price.total() == 0 {
            return Ok(Vec::new());
        }
        let mut slots = vec![slot(
            PAYMENT,
            1,
            [AUTO, MANUAL]
                .map(|id| ChoiceValue::Option { id: id.into() })
                .to_vec(),
        )];
        if !self.groups.is_empty() {
            let max = u16::try_from(self.groups.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Too many simultaneous mana sources",
                )
            })?;
            let modes = self
                .groups
                .iter()
                .flat_map(|group| group.modes.iter().map(|mode| mode.choice(self.legacy)))
                .collect();
            slots.push(slot(MANA_SOURCES, max, modes));
        }
        for color in 0..6 {
            let minimum = self.price.fixed[color];
            let maximum = self.upper[color].min(minimum + self.price.generic);
            if maximum > minimum {
                slots.push(slot(SPEND[color], 1, vec![range(minimum, maximum)]));
            }
            if !self.legacy && self.upper[color] > minimum {
                slots.push(slot(
                    RESERVE[color],
                    1,
                    vec![range(0, self.upper[color] - minimum)],
                ));
            }
        }
        Ok(slots)
    }

    pub(super) fn plan(&self, selection: &Selection) -> Result<PaymentPlan, Error> {
        #[cfg(feature = "native-profile")]
        let _profile = crate::game::profile::scope("actions.payment");
        let intent = Intent::read(selection)?;
        let (pool, steps) = if intent.manual {
            funding::manual_prefix(
                self.start,
                &self.groups,
                choice_values(selection, MANA_SOURCES),
                self.legacy,
            )?
        } else {
            let steps = funding::automatic(
                self.start,
                &self.groups,
                self.price.demand(intent.reserve),
                self.legacy,
            )?;
            let pool = steps
                .iter()
                .try_fold(self.start, |pool, step| step.after(pool))
                .ok_or_else(|| invalid("Automatic payment lost its ordered mana input"))?;
            (pool, steps)
        };
        let (remaining, spent) = self
            .balances(pool, &intent)
            .ok_or_else(|| invalid("The payment does not cover the exact cost and reserve"))?;
        Ok(PaymentPlan {
            steps,
            remaining: checked_pool(remaining)?,
            spent: checked_pool(spent)?,
        })
    }

    fn balances(&self, pool: Pool, intent: &Intent) -> Option<(Pool, Pool)> {
        let spendable = std::array::from_fn(|index| pool[index] - intent.reserve[index]);
        if spendable.iter().any(|&value| value < 0) {
            return None;
        }
        let explicit = intent.is_spending().then(|| {
            std::array::from_fn(|index| intent.spend[index].unwrap_or(self.price.fixed[index]))
        });
        let (remaining, spent) =
            ordinary_mana_payment(spendable, self.price.fixed, self.price.generic, explicit)?;
        Some((
            std::array::from_fn(|index| remaining[index] + intent.reserve[index]),
            spent,
        ))
    }

    pub(super) fn quote(
        &self,
        prefix: &Selection,
        offered: &[ChoiceSlot],
        mut next: Vec<ChoiceSlot>,
        choices_complete: bool,
    ) -> Result<PaymentQuote, Error> {
        let intent = Intent::read(prefix)?;
        let (pool, chosen) = funding::manual_prefix(
            self.start,
            &self.groups,
            choice_values(prefix, MANA_SOURCES),
            self.legacy,
        )?;
        let remaining = funding::remaining(&self.groups, &chosen);
        let can_declare = |reserve| {
            if intent.is_spending() {
                spend_range(pool, self.price, reserve, &intent.spend, None).is_some()
            } else {
                funding::payable(pool, &remaining, self.price.demand(reserve))
            }
        };
        if !can_declare(intent.reserve) {
            return Err(invalid("The payment prefix cannot be completed"));
        }

        let can_finish = choices_complete
            && if intent.manual {
                self.balances(pool, &intent).is_some()
            } else {
                true
            };
        if offered.iter().any(|slot| slot.id == PAYMENT)
            && choice_values(prefix, PAYMENT).is_empty()
        {
            next.push(slot(
                PAYMENT,
                1,
                [AUTO, MANUAL]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            ));
        }
        if intent.manual && !intent.is_spending() {
            let options: Vec<_> = remaining
                .iter()
                .enumerate()
                .flat_map(|(index, group)| {
                    let rest: Vec<_> = remaining
                        .iter()
                        .copied()
                        .enumerate()
                        .filter_map(|(position, group)| (position != index).then_some(group))
                        .collect();
                    let demand = self.price.demand(intent.reserve);
                    group
                        .modes
                        .iter()
                        .filter(|mode| {
                            mode.after(pool)
                                .is_some_and(|next| funding::payable(next, &rest, demand))
                        })
                        .map(|mode| mode.choice(self.legacy))
                        .collect::<Vec<_>>()
                })
                .collect();
            if !options.is_empty() {
                // A dependent quote's funding offer describes the next step.
                next.push(slot(MANA_SOURCES, 1, options));
            }
        }
        for color in 0..6 {
            if intent.manual
                && intent.spend[color].is_none()
                && offered.iter().any(|slot| slot.id == SPEND[color])
                && let Some((minimum, maximum)) =
                    spend_range(pool, self.price, intent.reserve, &intent.spend, Some(color))
            {
                next.push(slot(SPEND[color], 1, vec![range(minimum, maximum)]));
            }
            if choice_values(prefix, RESERVE[color]).is_empty()
                && offered.iter().any(|slot| slot.id == RESERVE[color])
            {
                let mut low = 0i64;
                let mut high = self.upper[color] - self.price.fixed[color];
                while low < high {
                    let sample = (low + high + 1) / 2;
                    let mut reserve = intent.reserve;
                    reserve[color] = sample;
                    if can_declare(reserve) {
                        low = sample;
                    } else {
                        high = sample - 1;
                    }
                }
                next.push(slot(RESERVE[color], 1, vec![range(0, low)]));
            }
        }
        Ok(PaymentQuote { next, can_finish })
    }
}

fn checked_pool(pool: Pool) -> Result<ManaPool, Error> {
    let mut checked = [0; 6];
    for (slot, quantity) in checked.iter_mut().zip(pool) {
        *slot = u32::try_from(quantity).map_err(|_| {
            Error::new(
                ErrorCode::InvalidState,
                "Mana quantity exceeds the native pool bound",
            )
        })?;
    }
    Ok(checked)
}

/// Exact interval for the next spend quantity once the funding prefix is closed.
fn spend_range(
    pool: Pool,
    price: Price,
    reserve: Pool,
    spend: &[Option<i64>; 6],
    offered_color: Option<usize>,
) -> Option<(i64, i64)> {
    let mut generic = price.generic;
    let mut optional = 0i64;
    let mut color_bounds = (0, 0);
    for color in 0..6 {
        let floor = price.fixed[color];
        let limit = pool[color] - reserve[color];
        if limit < floor {
            return None;
        }
        if let Some(amount) = spend[color] {
            if amount < floor || amount > limit {
                return None;
            }
            generic -= amount - floor;
        } else if offered_color == Some(color) {
            color_bounds = (floor, limit);
        } else {
            optional += limit - floor;
        }
    }
    if generic < 0 || generic > optional + color_bounds.1 - color_bounds.0 {
        return None;
    }
    Some((
        color_bounds.0 + (generic - optional).max(0),
        color_bounds.0 + generic.min(color_bounds.1 - color_bounds.0),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spend_range_stays_exact_for_an_already_chosen_color_and_reserve() {
        let price = Price {
            generic: 3,
            fixed: [0, 1, 0, 0, 0, 0],
        };
        let pool = [4, 1, 2, 0, 0, 0];
        let reserve = [1, 0, 0, 0, 0, 0];
        assert_eq!(
            spend_range(pool, price, reserve, &[None; 6], Some(0)),
            Some((1, 3))
        );
        let spent = [Some(2), None, None, None, None, None];
        assert_eq!(
            spend_range(pool, price, reserve, &spent, Some(2)),
            Some((1, 1))
        );
        assert!(
            spend_range(
                pool,
                price,
                reserve,
                &[Some(4), None, None, None, None, None],
                Some(2)
            )
            .is_none()
        );
    }

    #[test]
    fn large_reserve_and_spend_ranges_remain_compact() {
        let price = Price::new(
            &ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            2_000_000_000,
        );
        let window =
            PaymentWindow::new([4_000_000_001, 0, 0, 0, 0, 0], price, &[], None, false).unwrap();
        assert!(window.payable());
        let slots = window.slots().unwrap();
        assert_eq!(slots.len(), 3);
        assert_eq!(slots[1].options, vec![range(0, 4_000_000_001)]);
        let quote = window
            .quote(&Selection::default(), &slots, Vec::new(), true)
            .unwrap();
        assert!(quote.can_finish);
        assert_eq!(
            quote
                .next
                .iter()
                .find(|slot| slot.id == "reserve_w")
                .unwrap()
                .options,
            vec![range(0, 0)]
        );
    }
}
