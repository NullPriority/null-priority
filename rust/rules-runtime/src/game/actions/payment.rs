//! Paid-cost quotes and exact spend from the realized native pool.

use super::resources::{Funds, ScopedSpend, SpendScope};
use super::{choice_values, funding};
use funding::{FundingGroup, FundingStep};
use serde::{Deserialize, Serialize};

use crate::game::artifacts::{Catalog, ManaColor, ManaCost};
use crate::game::state::{ManaPool, ObjectRef, Player, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use crate::mana_search::{Pool, ordinary_mana_payment, unrestricted_snow_payment};
use crate::mana_solver::SolverDemand;

pub(super) const PAYMENT: &str = "payment";
pub(super) const MANA_SOURCES: &str = "mana_sources";
const AUTO: &str = "auto";
const MANUAL: &str = "manual";
const SPEND: [&str; 6] = [
    "spend_w", "spend_u", "spend_b", "spend_r", "spend_g", "spend_c",
];
const RESTRICT: [&str; 6] = [
    "restrict_w",
    "restrict_u",
    "restrict_b",
    "restrict_r",
    "restrict_g",
    "restrict_c",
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: QuotedSlotDomain,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain {
    Unchanged,
    Inactive,
    Constrained {
        min: u16,
        max: u16,
        options: Vec<ChoiceValue>,
    },
}

impl QuoteDomainUpdate {
    pub(super) fn constrained(slot: &ChoiceSlot) -> Self {
        Self {
            slot: slot.id.clone(),
            domain: QuotedSlotDomain::Constrained {
                min: slot.min,
                max: slot.max,
                options: slot.options.clone(),
            },
        }
    }

    pub(super) fn inactive(slot: String) -> Self {
        Self {
            slot,
            domain: QuotedSlotDomain::Inactive,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuotedManaPrice {
    pub generic: u64,
    pub colored: ManaPool,
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Price {
    generic: i64,
    fixed: Pool,
    snow: i64,
}

impl Price {
    pub(super) fn new(mana: &ManaCost, prior_command_casts: u32) -> Self {
        Self {
            generic: i64::from(mana.generic)
                .saturating_add(2i64.saturating_mul(i64::from(prior_command_casts))),
            fixed: mana.colored.map(i64::from),
            snow: 0,
        }
    }

    /// Apply spending authority only after all cost increases, additional
    /// costs and reductions. Snow stays exact, and any-color keeps explicit colorless pips.
    pub(super) fn spending_demand(mut self, scope: SpendScope) -> Self {
        let any_type = matches!(scope, SpendScope::ExiledSpellAnyType(_));
        if any_type || matches!(scope, SpendScope::ExiledSpellAnyColor(_)) {
            self.generic = self.generic.max(0);
            for color in ManaColor::ALL {
                if any_type || color != ManaColor::Colorless {
                    self.generic = self.generic.saturating_add(self.fixed[color.index()]);
                    self.fixed[color.index()] = 0;
                }
            }
        }
        self
    }

    pub(super) fn with_snow(self, snow: u16) -> Self {
        Self {
            snow: self.snow.saturating_add(i64::from(snow)),
            ..self
        }
    }

    pub(super) fn snow(self) -> i64 {
        self.snow
    }

    /// Apply a validated payment-modifier discount (Convoke, Delve, Improvise,
    /// Affinity) without overpaying or touching snow or unmatching colors.
    #[allow(dead_code)]
    pub(super) fn apply_discount(
        self,
        generic_reduction: i64,
        colored_reduction: [u32; 6],
    ) -> Result<Self, Error> {
        if generic_reduction < 0 {
            return Err(invalid("Cost reduction cannot be negative"));
        }
        let generic = self
            .generic
            .checked_sub(generic_reduction)
            .filter(|&remaining| remaining >= 0)
            .ok_or_else(|| {
                invalid("Payment discount exceeds the remaining generic mana cost")
            })?;
        let mut fixed = self.fixed;
        for color in 0..6 {
            let cut = i64::from(colored_reduction[color]);
            fixed[color] = fixed[color]
                .checked_sub(cut)
                .filter(|&remaining| remaining >= 0)
                .ok_or_else(|| {
                    invalid("Colored payment discount exceeds the required colored mana")
                })?;
        }
        Ok(Self {
            generic,
            fixed,
            snow: self.snow,
        })
    }

    /// Preserve signed adjustments through additional mana costs. Each
    /// color is floored separately only when the final price is known.
    pub(super) fn adjust_colors(mut self, delta: [i64; 5]) -> Self {
        for (pip, change) in self.fixed.iter_mut().zip(delta) {
            *pip = pip.saturating_add(change);
        }
        self
    }

    pub(super) fn reduce_offering(mut self, credit: ManaCost) -> Self {
        let mut generic = i64::from(credit.generic);
        for (pip, reduction) in self.fixed.iter_mut().zip(credit.colored) {
            let available = i64::from(reduction);
            let matched = available.min((*pip).max(0));
            *pip -= matched;
            generic += available - matched;
        }
        self.reduce_generic(generic)
    }

    pub(super) fn reduce_generic(self, reduction: i64) -> Self {
        Self {
            generic: self.generic.saturating_sub(reduction.max(0)),
            fixed: self.fixed.map(|value| value.max(0)),
            ..self
        }
    }

    pub(super) fn add_generic(self, amount: i64) -> Self {
        Self {
            generic: self.generic.saturating_add(amount.max(0)),
            ..self
        }
    }

    pub(super) fn add_fixed(self, added: &ManaCost) -> Self {
        self.add_repetitions(added, 1)
    }

    pub(super) fn add_repetitions(self, added: &ManaCost, repetitions: u32) -> Self {
        let repetitions = i64::from(repetitions);
        Self {
            generic: self
                .generic
                .saturating_add(i64::from(added.generic).saturating_mul(repetitions)),
            fixed: std::array::from_fn(|index| {
                self.fixed[index]
                    .saturating_add(i64::from(added.colored[index]).saturating_mul(repetitions))
            }),
            snow: self.snow,
        }
    }

    fn total(self) -> i64 {
        self.fixed
            .iter()
            .fold(self.generic.saturating_add(self.snow), |sum, &amount| {
                sum.saturating_add(amount)
            })
    }

    fn flexible_generic(self) -> i64 {
        self.generic.saturating_add(self.snow)
    }

    fn demand(self, reserve: Pool) -> SolverDemand {
        SolverDemand {
            fixed: self.fixed,
            generic: self.generic,
            reserve,
        }
    }

    fn quote(self) -> QuotedManaPrice {
        let (colored, generic) = self.advice();
        QuotedManaPrice { generic, colored }
    }

    pub(super) fn advice(self) -> (ManaPool, u64) {
        (
            self.fixed
                .map(|amount| amount.clamp(0, i64::from(u32::MAX)) as u32),
            self.generic.max(0).saturating_add(self.snow.max(0)) as u64,
        )
    }
}

#[derive(Debug)]
pub(super) struct PaymentPlan {
    pub scope: SpendScope,
    pub steps: Vec<FundingStep>,
    pub remaining: ManaPool,
    pub spent: ManaPool,
    pub restricted_spent: ManaPool,
    pub snow_unrestricted: ManaPool,
    pub snow_creature_only: ManaPool,
}

/// CR 107.4 atomic mana symbols for hybrid, twobrid, Phyrexian, snow,
/// colorless, colored, and generic mana cost resolution without flattening.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ManaPip {
    Generic(u16),
    Colored(ManaColor),
    Hybrid(ManaColor, ManaColor),
    Twobrid(ManaColor),
    Phyrexian(ManaColor),
    HybridPhyrexian(ManaColor, ManaColor),
    Snow,
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct ComplexManaPayment {
    pub spent: ManaPool,
    pub life_paid: u32,
    pub snow_spent: u16,
}

const MAX_COMPLEX_PIP_VISITS: usize = 50_000;

/// Exact solver for complex CR 107.4 mana pips (`{A/B}`, `{2/C}`, `{C/P}`,
/// `{A/B/P}`, `{S}`, `{C}`, colored, and generic).
///
/// Enforces CR 601.2f ordering: generic `reduction` applies strictly to generic
/// debt (including the `{2}` branch of `{2/C}`), never to colored, snow, or
/// Phyrexian pips. Snow pips consume authenticated `snow_available` units.
#[allow(dead_code)]
pub(super) fn solve_complex_mana_pips(
    available: ManaPool,
    snow_available: ManaPool,
    available_life: u32,
    pips: &[ManaPip],
    reduction: u64,
) -> Option<ComplexManaPayment> {
    if reduction > 0 {
        return solve_complex_mana_with_reduction(
            available,
            snow_available,
            available_life,
            pips,
            reduction,
        );
    }
    if (0..6).any(|c| snow_available[c] > available[c]) {
        return None;
    }
    let mut fixed = [0u32; 6];
    let mut base_generic: u64 = 0;
    let mut snow_count: u16 = 0;
    let mut flexible = Vec::new();
    for &pip in pips {
        match pip {
            ManaPip::Generic(n) => {
                base_generic = base_generic.checked_add(u64::from(n))?;
            }
            ManaPip::Colored(color) => {
                let slot = &mut fixed[color.index()];
                *slot = slot.checked_add(1)?;
            }
            ManaPip::Snow => {
                snow_count = snow_count.checked_add(1)?;
            }
            other @ (ManaPip::Hybrid(..)
            | ManaPip::Twobrid(_)
            | ManaPip::Phyrexian(_)
            | ManaPip::HybridPhyrexian(..)) => {
                flexible.push(other);
            }
        }
    }
    let mut remaining = [0u32; 6];
    for c in 0..6 {
        remaining[c] = available[c].checked_sub(fixed[c])?;
    }
    // Order Phyrexian/hybrid pips before twobrid so branching prunes early.
    flexible.sort_by_key(|pip| match pip {
        ManaPip::Phyrexian(_) => 0u8,
        ManaPip::Hybrid(..) => 1,
        ManaPip::HybridPhyrexian(..) => 2,
        ManaPip::Twobrid(_) => 3,
        _ => 4,
    });
    let mut visits = 0usize;
    let mut state = ComplexSearchState {
        available,
        snow_available,
        available_life,
        snow_count,
        flexible: &flexible,
        visits: &mut visits,
    };
    state.visit(0, remaining, base_generic, 0)
}

struct ComplexSearchState<'a> {
    available: ManaPool,
    snow_available: ManaPool,
    available_life: u32,
    snow_count: u16,
    flexible: &'a [ManaPip],
    visits: &'a mut usize,
}

impl ComplexSearchState<'_> {
    fn finish(
        &self,
        remaining: ManaPool,
        extra_generic: u64,
        life_paid: u32,
    ) -> Option<ComplexManaPayment> {
        // Compute remaining after fixed + flexible choices.
        let fixed_and_flex: ManaPool =
            std::array::from_fn(|c| self.available[c].saturating_sub(remaining[c]));
        let total_avail: u64 = remaining.iter().map(|&v| u64::from(v)).sum();
        let snow_needed = i64::from(self.snow_count);
        if total_avail < extra_generic.checked_add(u64::from(self.snow_count))? {
            return None;
        }
        let mut after_snow = remaining;
        if snow_needed > 0 {
            // Check snow mana availability respecting already-spent fixed/flex pips.
            // Prefer non-snow units for fixed/flex, leaving max snow available.
            let snow_cap: Pool = std::array::from_fn(|c| {
                i64::from(self.snow_available[c].min(remaining[c]))
            });
            let allocation = unrestricted_snow_payment(
                remaining.map(i64::from),
                snow_cap,
                [0; 6],
                [0; 6],
                i64::try_from(extra_generic).ok()?,
                snow_needed,
            )?;
            for c in 0..6 {
                after_snow[c] = after_snow[c].checked_sub(u32::try_from(allocation[c]).ok()?)?;
            }
        }
        // Pay generic mana preferring non-snow units to preserve snow provenance.
        let mut due = extra_generic;
        let mut after_generic = after_snow;
        let non_snow_avail: [u32; 6] = std::array::from_fn(|c| {
            let remaining_snow = self.snow_available[c]
                .saturating_sub(self.available[c].saturating_sub(after_snow[c]));
            after_snow[c].saturating_sub(remaining_snow)
        });
        for pass in 0..2 {
            for color in [5, 0, 1, 2, 3, 4] {
                if due == 0 {
                    break;
                }
                let pool_cap = if pass == 0 {
                    non_snow_avail[color]
                } else {
                    after_generic[color]
                };
                let take = u64::from(pool_cap).min(due) as u32;
                after_generic[color] -= take;
                due -= u64::from(take);
            }
        }
        if due != 0 {
            return None;
        }
        let spent = std::array::from_fn(|c| self.available[c].saturating_sub(after_generic[c]));
        debug_assert!((0..6).all(|c| spent[c] >= fixed_and_flex[c]));
        Some(ComplexManaPayment {
            spent,
            life_paid,
            snow_spent: self.snow_count,
        })
    }

    fn visit(
        &mut self,
        index: usize,
        remaining: ManaPool,
        generic_debt: u64,
        life_paid: u32,
    ) -> Option<ComplexManaPayment> {
        *self.visits = self.visits.saturating_add(1);
        if *self.visits > MAX_COMPLEX_PIP_VISITS {
            return None;
        }
        if index == self.flexible.len() {
            return self.finish(remaining, generic_debt, life_paid);
        }
        let pip = self.flexible[index];
        let try_color = |this: &mut Self, color: ManaColor| -> Option<ComplexManaPayment> {
            let c = color.index();
            if remaining[c] == 0 {
                return None;
            }
            let mut next = remaining;
            next[c] -= 1;
            this.visit(index + 1, next, generic_debt, life_paid)
        };
        let try_life = |this: &mut Self| -> Option<ComplexManaPayment> {
            let next_life = life_paid.checked_add(2)?;
            if next_life > this.available_life {
                return None;
            }
            this.visit(index + 1, remaining, generic_debt, next_life)
        };
        match pip {
            ManaPip::Hybrid(a, b) => {
                try_color(self, a).or_else(|| (b != a).then(|| try_color(self, b)).flatten())
            }
            ManaPip::Twobrid(c) => try_color(self, c).or_else(|| {
                let next_generic = generic_debt.checked_add(2)?;
                self.visit(index + 1, remaining, next_generic, life_paid)
            }),
            ManaPip::Phyrexian(c) => try_color(self, c).or_else(|| try_life(self)),
            ManaPip::HybridPhyrexian(a, b) => try_color(self, a)
                .or_else(|| (b != a).then(|| try_color(self, b)).flatten())
                .or_else(|| try_life(self)),
            _ => None,
        }
    }
}

/// Apply generic `reduction` inside `solve_complex_mana_pips` by reducing
/// `Generic` pips first and then twobrid `{2}` branches (never colored/snow/Phyrexian).
#[allow(dead_code)]
pub(super) fn solve_complex_mana_with_reduction(
    available: ManaPool,
    snow_available: ManaPool,
    available_life: u32,
    pips: &[ManaPip],
    reduction: u64,
) -> Option<ComplexManaPayment> {
    if reduction == 0 {
        return solve_complex_mana_pips(available, snow_available, available_life, pips, 0);
    }
    if (0..6).any(|c| snow_available[c] > available[c]) {
        return None;
    }
    let mut fixed = [0u32; 6];
    let mut base_generic: u64 = 0;
    let mut snow_count: u16 = 0;
    let mut flexible = Vec::new();
    for &pip in pips {
        match pip {
            ManaPip::Generic(n) => {
                base_generic = base_generic.checked_add(u64::from(n))?;
            }
            ManaPip::Colored(color) => {
                let slot = &mut fixed[color.index()];
                *slot = slot.checked_add(1)?;
            }
            ManaPip::Snow => {
                snow_count = snow_count.checked_add(1)?;
            }
            other => flexible.push(other),
        }
    }
    let mut remaining = [0u32; 6];
    for c in 0..6 {
        remaining[c] = available[c].checked_sub(fixed[c])?;
    }
    let mut visits = 0usize;
    let mut state = ComplexSearchState {
        available,
        snow_available,
        available_life,
        snow_count,
        flexible: &flexible,
        visits: &mut visits,
    };
    let reduced_base = base_generic.saturating_sub(reduction);
    // Reduce twobrid `{2}` branches only when chosen as generic debt.
    // We model this by computing the final generic debt as
    // `max(0, base_generic + 2 * twobrid_as_generic - reduction)`.
    if reduction <= base_generic {
        return state.visit(0, remaining, reduced_base, 0);
    }
    // Search all twobrid choices while tracking cumulative generic debt before reduction.
    fn visit_reduced(
        state: &mut ComplexSearchState<'_>,
        index: usize,
        remaining: ManaPool,
        raw_generic: u64,
        reduction: u64,
        life_paid: u32,
    ) -> Option<ComplexManaPayment> {
        *state.visits = state.visits.saturating_add(1);
        if *state.visits > MAX_COMPLEX_PIP_VISITS {
            return None;
        }
        if index == state.flexible.len() {
            return state.finish(remaining, raw_generic.saturating_sub(reduction), life_paid);
        }
        let pip = state.flexible[index];
        let try_color = |s: &mut ComplexSearchState<'_>, color: ManaColor| {
            let c = color.index();
            if remaining[c] == 0 {
                return None;
            }
            let mut next = remaining;
            next[c] -= 1;
            visit_reduced(s, index + 1, next, raw_generic, reduction, life_paid)
        };
        let try_life = |s: &mut ComplexSearchState<'_>| {
            let next_life = life_paid.checked_add(2)?;
            if next_life > s.available_life {
                return None;
            }
            visit_reduced(s, index + 1, remaining, raw_generic, reduction, next_life)
        };
        match pip {
            ManaPip::Hybrid(a, b) => {
                try_color(state, a).or_else(|| (b != a).then(|| try_color(state, b)).flatten())
            }
            ManaPip::Twobrid(c) => {
                let next_generic = raw_generic.checked_add(2)?;
                // Prefer reducing generic cost first when reduction covers the {2} branch.
                if reduction > raw_generic {
                    visit_reduced(state, index + 1, remaining, next_generic, reduction, life_paid)
                        .or_else(|| try_color(state, c))
                } else {
                    try_color(state, c).or_else(|| {
                        visit_reduced(state, index + 1, remaining, next_generic, reduction, life_paid)
                    })
                }
            }
            ManaPip::Phyrexian(c) => try_color(state, c).or_else(|| try_life(state)),
            ManaPip::HybridPhyrexian(a, b) => try_color(state, a)
                .or_else(|| (b != a).then(|| try_color(state, b)).flatten())
                .or_else(|| try_life(state)),
            _ => None,
        }
    }
    visit_reduced(&mut state, 0, remaining, base_generic, reduction, 0)
}

#[derive(Clone)]
pub(super) struct PaymentWindow<'a> {
    start: Funds,
    scope: SpendScope,
    price: Price,
    groups: Vec<&'a FundingGroup>,
    upper: Pool,
    legacy: bool,
}

#[derive(Clone, Copy)]
struct Intent {
    manual: bool,
    reserve: Pool,
    spend: [Option<i64>; 6],
    restrict: [Option<u32>; 6],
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
        let mut restrict = [None; 6];
        for index in 0..6 {
            reserve[index] = number(selection, RESERVE[index])?.unwrap_or(0);
            spend[index] = number(selection, SPEND[index])?;
            restrict[index] = number(selection, RESTRICT[index])?.map(|value| value as u32);
        }
        if !manual
            && (spend.iter().any(Option::is_some)
                || restrict.iter().any(Option::is_some)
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
            restrict,
        })
    }

    fn is_spending(&self) -> bool {
        self.spend.iter().any(Option::is_some) || self.chooses_tier()
    }

    fn chooses_tier(&self) -> bool {
        self.restrict.iter().any(Option::is_some)
    }
}

pub(super) fn single_number(
    selection: &Selection,
    slot: &str,
    detail: &str,
) -> Result<Option<u32>, Error> {
    match choice_values(selection, slot) {
        [] => Ok(None),
        [ChoiceValue::Number { value }] => Ok(Some(*value)),
        _ => Err(invalid_selection(detail)),
    }
}

fn number(selection: &Selection, slot: &str) -> Result<Option<i64>, Error> {
    single_number(selection, slot, "Expected one numeric payment amount")
        .map(|value| value.map(i64::from))
}

pub(super) fn invalid_selection(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}

fn invalid(message: &str) -> Error {
    invalid_selection(message)
}

pub(super) fn number_range_slot(
    id: String,
    min: u16,
    minimum: u32,
    maximum: u32,
    suggested: Option<u32>,
) -> ChoiceSlot {
    ChoiceSlot {
        id,
        min,
        max: 1,
        options: vec![ChoiceValue::NumberRange {
            minimum,
            maximum,
            suggested,
        }],
    }
}

fn slot(id: &str, max: u16, options: Vec<ChoiceValue>) -> ChoiceSlot {
    ChoiceSlot {
        id: id.into(),
        min: 0,
        max,
        options,
    }
}

fn payment_method_slot() -> ChoiceSlot {
    slot(
        PAYMENT,
        1,
        [AUTO, MANUAL]
            .map(|id| ChoiceValue::Option { id: id.into() })
            .to_vec(),
    )
}

fn range(min: i64, max: i64) -> ChoiceValue {
    let cap = i64::from(u32::MAX);
    ChoiceValue::NumberRange {
        minimum: min.clamp(0, cap) as u32,
        maximum: max.clamp(0, cap) as u32,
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
        Self::with_scope(
            start,
            [0; 6],
            SpendScope::Other,
            price,
            discovered,
            reserved,
            legacy,
        )
    }

    pub(super) fn with_scope(
        start: ManaPool,
        restricted: ManaPool,
        scope: SpendScope,
        price: Price,
        discovered: &'a [FundingGroup],
        reserved: Option<ObjectRef>,
        legacy: bool,
    ) -> Result<Self, Error> {
        let start = Funds::from_pool(start, restricted)?;
        let groups: Vec<_> = discovered
            .iter()
            .filter(|group| Some(group.source) != reserved)
            .collect();
        let upper = if price.total() == 0 {
            start.total()
        } else {
            funding::upper_pool(start.total(), &groups)?
        };
        Ok(Self {
            start,
            scope,
            price,
            groups,
            upper,
            legacy,
        })
    }

    pub(super) fn for_player(
        state: &State,
        player: &Player,
        catalog: &Catalog,
        scope: SpendScope,
        price: Price,
        discovered: &'a [FundingGroup],
        reserved: Option<ObjectRef>,
        legacy: bool,
    ) -> Result<Self, Error> {
        let restricted = if catalog.schema_version() >= 4 {
            state.restricted_mana_pool(player.id).map_err(Error::from)?
        } else {
            [0; 6]
        };
        let start = if catalog.schema_version() >= 6 {
            let snow_unrestricted = state.snow_pool(player.id, false).map_err(Error::from)?;
            let (eligible, eligible_snow) = state.eligible_restricted_mana(
                player.id, &|rule| scope.permits_restriction(rule),
            ).map_err(Error::from)?;
            Funds::from_pool_with_snow(
                player.mana, restricted, snow_unrestricted, eligible_snow,
            )?.bind_scope(scope, eligible)?
        } else {
            Funds::from_pool(player.mana, restricted)?
        };
        let groups: Vec<_> = discovered
            .iter()
            .filter(|group| Some(group.source) != reserved)
            .collect();
        let upper = if price.total() == 0 {
            start.total()
        } else {
            funding::upper_pool(start.total(), &groups)?
        };
        Ok(Self {
            start,
            scope,
            price,
            groups,
            upper,
            legacy,
        })
    }

    pub(super) fn is_free(&self) -> bool {
        self.price.total() == 0
    }

    pub(super) fn generic_due(&self) -> Result<u16, Error> {
        u16::try_from(self.price.generic).map_err(|_| invalid("Invalid adjusted generic cost"))
    }

    /// Apply substitutions only after increases and reductions, then remove
    /// the exact selected incarnations from automatic and manual funding.
    pub(super) fn with_waterbend(mut self, taps: &[ObjectRef]) -> Result<Self, Error> {
        if taps.len() > usize::from(self.generic_due()?) {
            return Err(invalid("Waterbend exceeds the remaining generic price"));
        }
        self.price = self.price.reduce_generic(taps.len() as i64);
        self.groups.retain(|group| !taps.contains(&group.source));
        self.upper = if self.price.total() == 0 {
            self.start.total()
        } else {
            funding::upper_pool(self.start.total(), &self.groups)?
        };
        Ok(self)
    }

    pub(super) fn payable(&self) -> bool {
        funding::payable_scoped_with_snow(
            self.start,
            &self.groups,
            self.price.demand([0; 6]),
            self.scope,
            self.price.snow(),
        )
    }

    pub(super) fn slots(&self) -> Result<Vec<ChoiceSlot>, Error> {
        if self.is_free() {
            return Ok(Vec::new());
        }
        let mut slots = vec![payment_method_slot()];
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
            let maximum = self.upper[color].min(minimum + self.price.flexible_generic());
            if maximum > minimum {
                slots.push(slot(SPEND[color], 1, vec![range(minimum, maximum)]));
            }
            if self.start.has_eligible_restricted(self.scope)
                || funding::includes_eligible_restricted(&self.groups, self.scope)
            {
                let limit = self.upper[color].min(minimum + self.price.flexible_generic());
                if limit > 0 {
                    slots.push(slot(RESTRICT[color], 1, vec![range(0, limit)]));
                }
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
        self.check_free_price(selection, &intent)?;
        let (pool, steps) = if intent.manual {
            funding::manual_prefix_scoped(
                self.start,
                &self.groups,
                choice_values(selection, MANA_SOURCES),
                self.legacy,
            )?
        } else {
            let steps = funding::automatic_scoped_with_snow(
                self.start,
                &self.groups,
                self.price.demand(intent.reserve),
                self.scope,
                self.price.snow(),
                self.legacy,
            )?;
            let pool = steps
                .iter()
                .try_fold(self.start, |pool, step| step.after_scoped(pool))
                .ok_or_else(|| invalid("Automatic payment lost its ordered mana input"))?;
            (pool, steps)
        };
        let (remaining, allocation, snow_unrestricted, snow_creature_only) = self
            .balances(pool, &intent)
            .ok_or_else(|| invalid("The payment does not cover the exact cost and reserve"))?;
        Ok(PaymentPlan {
            scope: self.scope,
            steps,
            remaining: checked_pool(remaining)?,
            spent: allocation.total,
            restricted_spent: allocation.creature_only,
            snow_unrestricted,
            snow_creature_only,
        })
    }

    fn check_free_price(&self, selection: &Selection, intent: &Intent) -> Result<(), Error> {
        if self.is_free()
            && (!choice_values(selection, MANA_SOURCES).is_empty()
                || intent.reserve != [0; 6]
                || intent.is_spending())
        {
            return Err(invalid(
                "The selected zero price does not allow a payment commitment",
            ));
        }
        Ok(())
    }

    fn balances(
        &self,
        pool: Funds,
        intent: &Intent,
    ) -> Option<(Pool, ScopedSpend, ManaPool, ManaPool)> {
        let spendable = pool.spendable(self.scope, intent.reserve)?;
        let explicit = intent.spend.iter().any(Option::is_some).then(|| {
            std::array::from_fn(|index| intent.spend[index].unwrap_or(self.price.fixed[index]))
        });
        let spent = if self.price.snow > 0 && explicit.is_none() {
            let snow_cap = pool.snow_spendable(self.scope, intent.reserve)?;
            let snow_alloc = unrestricted_snow_payment(
                spendable,
                snow_cap,
                self.price.fixed,
                [0; 6],
                self.price.generic,
                self.price.snow,
            )?;
            let mut effective_fixed = [0i64; 6];
            for color in 0..6 {
                effective_fixed[color] = self.price.fixed[color].checked_add(snow_alloc[color])?;
            }
            ordinary_mana_payment(spendable, effective_fixed, self.price.generic, None)?.1
        } else {
            ordinary_mana_payment(
                spendable,
                self.price.fixed,
                self.price.generic.checked_add(self.price.snow)?,
                explicit,
            )?
            .1
        };
        let (allocation, snow_unrestricted, snow_creature_only) = pool.allocate_snow(
            self.scope,
            spent,
            intent.reserve,
            intent.restrict,
            self.price.fixed,
            self.price.snow,
        )?;
        let total = pool.total();
        Some((
            std::array::from_fn(|color| total[color] - spent[color]),
            allocation,
            snow_unrestricted,
            snow_creature_only,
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
        self.check_free_price(prefix, &intent)?;
        if self.is_free() {
            return Ok(PaymentQuote {
                updates: Vec::new(),
                next,
                can_finish: choices_complete,
                price: Some(self.price.quote()),
            });
        }
        let (pool, chosen) = funding::manual_prefix_scoped(
            self.start,
            &self.groups,
            choice_values(prefix, MANA_SOURCES),
            self.legacy,
        )?;
        let remaining = funding::remaining(&self.groups, &chosen);
        let can_declare = |reserve| {
            if intent.chooses_tier() {
                self.balances(pool, &Intent { reserve, ..intent }).is_some()
            } else if intent.is_spending() {
                pool.spendable(self.scope, reserve).is_some_and(|available| {
                    if spend_range(available, self.price, [0; 6], &intent.spend, None).is_none() {
                        return false;
                    }
                    if self.price.snow == 0 {
                        return true;
                    }
                    let Some(snow_cap) = pool.snow_spendable(self.scope, reserve) else {
                        return false;
                    };
                    let mut snow_room = 0i64;
                    for color in 0..6 {
                        let floor = self.price.fixed[color];
                        let extra = match intent.spend[color] {
                            Some(amount) => amount - floor,
                            None => available[color] - floor,
                        };
                        if extra < 0 {
                            return false;
                        }
                        snow_room = snow_room.saturating_add(extra.min(snow_cap[color]));
                    }
                    snow_room >= self.price.snow
                })
            } else {
                funding::payable_scoped_with_snow(
                    pool,
                    &remaining,
                    self.price.demand(reserve),
                    self.scope,
                    self.price.snow(),
                )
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
            next.push(payment_method_slot());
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
                            mode.after_scoped(pool).is_some_and(|next| {
                                funding::payable_scoped_with_snow(
                                    next,
                                    &rest,
                                    demand,
                                    self.scope,
                                    self.price.snow(),
                                )
                            })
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
                && let Some(available) = pool.spendable(self.scope, intent.reserve)
                && let Some((minimum, maximum)) =
                    spend_range(available, self.price, [0; 6], &intent.spend, Some(color))
            {
                next.push(slot(SPEND[color], 1, vec![range(minimum, maximum)]));
            }
            if intent.manual
                && intent.restrict[color].is_none()
                && offered.iter().any(|slot| slot.id == RESTRICT[color])
                && let Some((_, paid, _, _)) = self.balances(pool, &intent)
                && let Some((min, max)) =
                    pool.restricted_range(self.scope, color, i64::from(paid.total[color]))
            {
                next.push(slot(
                    RESTRICT[color],
                    1,
                    vec![range(i64::from(min), i64::from(max))],
                ));
            }
            if choice_values(prefix, RESERVE[color]).is_empty()
                && offered.iter().any(|slot| slot.id == RESERVE[color])
            {
                let mut low = 0i64;
                let mut high = self.upper[color] - self.price.fixed[color];
                while low < high {
                    let sample = high - (high - low) / 2;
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
        Ok(PaymentQuote {
            updates: Vec::new(),
            next,
            can_finish,
            price: Some(self.price.quote()),
        })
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
    let mut generic = price.flexible_generic();
    let mut optional = 0i64;
    let mut color_bounds = (0, 0);
    for color in 0..6 {
        let floor = price.fixed[color];
        let limit = pool[color].checked_sub(reserve[color])?;
        if limit < floor {
            return None;
        }
        if let Some(amount) = spend[color] {
            if amount < floor || amount > limit {
                return None;
            }
            generic = generic.checked_sub(amount - floor)?;
        } else if offered_color == Some(color) {
            color_bounds = (floor, limit);
        } else {
            optional = optional.checked_add(limit - floor)?;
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
    fn exiled_spell_spending_preserves_colorless_snow_and_restrictions() {
        let original = Price { generic: 2, fixed: [1, 1, 0, 0, 0, 1], snow: 1 };
        let scope = SpendScope::ExiledSpellAnyColor(SpendScope::CreatureSpell.context());
        let flexible = original.spending_demand(scope);
        assert_eq!(flexible.generic, 4);
        assert_eq!(flexible.fixed, [0, 0, 0, 0, 0, 1]);
        assert_eq!(flexible.snow(), 1);
        assert!(scope.allows_restricted());
        assert_eq!(original.spending_demand(SpendScope::Other).fixed, original.fixed);
        assert_eq!(original.reduce_generic(10).spending_demand(scope).generic, 2);
    }

    #[test]
    fn spend_range_stays_exact_for_an_already_chosen_color_and_reserve() {
        let price = Price {
            generic: 3,
            fixed: [0, 1, 0, 0, 0, 0],
            snow: 0,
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

    #[test]
    fn complex_mana_solver_handles_hybrid_twobrid_phyrexian_snow_and_reduction() {
        // {W/U}{2/R}{G/P}{S}
        let pips = [
            ManaPip::Hybrid(ManaColor::White, ManaColor::Blue),
            ManaPip::Twobrid(ManaColor::Red),
            ManaPip::Phyrexian(ManaColor::Green),
            ManaPip::Snow,
        ];
        // Pay {W/U} with U, {2/R} with 2 generic (reduced to 0!), {G/P} with 2 life, {S} with snow C.
        let paid = solve_complex_mana_with_reduction(
            [0, 1, 0, 0, 0, 1],
            [0, 0, 0, 0, 0, 1],
            4,
            &pips,
            2,
        )
        .unwrap();
        assert_eq!(paid.spent, [0, 1, 0, 0, 0, 1]);
        assert_eq!(paid.life_paid, 2);
        assert_eq!(paid.snow_spent, 1);

        // Fails without authenticated snow mana even when colorless is available.
        assert!(
            solve_complex_mana_with_reduction([0, 1, 0, 0, 0, 1], [0; 6], 4, &pips, 2).is_none()
        );

        // Fails when life is insufficient for Phyrexian pip and no green mana exists.
        assert!(
            solve_complex_mana_with_reduction(
                [0, 1, 0, 0, 0, 1],
                [0, 0, 0, 0, 0, 1],
                1,
                &pips,
                2,
            )
            .is_none()
        );

        // Hybrid Phyrexian {W/B/P}: prefers mana when available, life fallback when not.
        let hp = [ManaPip::HybridPhyrexian(ManaColor::White, ManaColor::Black)];
        let mana_hp = solve_complex_mana_with_reduction([0, 0, 1, 0, 0, 0], [0; 6], 4, &hp, 0)
            .unwrap();
        assert_eq!(mana_hp.spent, [0, 0, 1, 0, 0, 0]);
        assert_eq!(mana_hp.life_paid, 0);
        let life_hp = solve_complex_mana_with_reduction([0; 6], [0; 6], 2, &hp, 0).unwrap();
        assert_eq!(life_hp.spent, [0; 6]);
        assert_eq!(life_hp.life_paid, 2);

        // Reduction never lowers colored, colorless, snow, or Phyrexian pips.
        let strict_c = [ManaPip::Colored(ManaColor::Colorless), ManaPip::Snow];
        assert!(
            solve_complex_mana_with_reduction([2, 0, 0, 0, 0, 0], [2, 0, 0, 0, 0, 0], 10, &strict_c, 5)
                .is_none()
        );
        // Preserves snow unit when non-snow generic mana is available.
        let mixed = [ManaPip::Generic(1), ManaPip::Snow];
        let pres = solve_complex_mana_with_reduction(
            [1, 0, 0, 0, 0, 1],
            [0, 0, 0, 0, 0, 1],
            10,
            &mixed,
            0,
        )
        .unwrap();
        assert_eq!(pres.spent, [1, 0, 0, 0, 0, 1]);
        assert_eq!(pres.snow_spent, 1);

        // Negative reduction cannot raise a Price.
        let price = Price::new(
            &ManaCost {
                generic: 2,
                colored: [0; 6],
            },
            0,
        )
        .reduce_generic(-5);
        assert_eq!(price.advice().1, 2);
    }
}
