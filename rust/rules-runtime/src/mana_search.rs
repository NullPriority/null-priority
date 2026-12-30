//! Search the engine's ordered payment offers without crossing into Python per node.

use std::collections::HashMap;

pub type Pool = [i64; 6];
pub const COLORS: [&str; 6] = ["W", "U", "B", "R", "G", "C"];
pub type Choice = (usize, usize);
pub type Bonus = (u8, Option<u8>, Pool, bool);
type VisitKey = (usize, Pool, Pool, u128);
const SEARCH_LIMIT: usize = 250_000;

pub(crate) fn is_nonnegative_pool(pool: Pool) -> bool {
    pool.iter().all(|&amount| amount >= 0)
}

pub(crate) fn pool_sum_i128(pool: Pool) -> i128 {
    pool.into_iter().map(i128::from).sum()
}

pub(crate) fn checked_pool_sum(pool: Pool) -> Option<i64> {
    pool.into_iter().try_fold(0i64, i64::checked_add)
}

pub(crate) fn pool_color_mask(pool: Pool) -> u8 {
    let mut bits = 0u8;
    for (i, &amt) in pool.iter().enumerate() {
        if amt > 0 {
            bits |= 1 << i;
        }
    }
    bits
}

pub(crate) fn checked_add_pools(left: Pool, right: Pool) -> Option<Pool> {
    let mut out = [0i64; 6];
    for i in 0..6 {
        out[i] = left[i].checked_add(right[i])?;
    }
    Some(out)
}

pub(crate) fn checked_sub_pools(left: Pool, right: Pool) -> Option<Pool> {
    let mut out = [0i64; 6];
    for i in 0..6 {
        out[i] = left[i].checked_sub(right[i])?;
    }
    Some(out)
}

pub(crate) fn pool_satisfies_snow_demand(
    pool: Pool,
    snow: Pool,
    fixed: Pool,
    reserve: Pool,
    generic: i64,
    snow_required: i64,
) -> Option<bool> {
    if generic < 0
        || snow_required < 0
        || !is_nonnegative_pool(pool)
        || !is_nonnegative_pool(snow)
        || !is_nonnegative_pool(fixed)
        || !is_nonnegative_pool(reserve)
    {
        return Some(false);
    }
    let mut unreserved = 0i128;
    let mut eligible_snow = 0i128;
    for i in 0..6 {
        let surplus = i128::from(pool[i]) - i128::from(fixed[i]) - i128::from(reserve[i]);
        if surplus < 0 {
            return Some(false);
        }
        unreserved += surplus;
        eligible_snow += surplus.min(i128::from(snow[i]));
    }
    let snow_req = i128::from(snow_required);
    let generic_req = i128::from(generic);
    // With ordinary color permissions, snow units may come from any color
    // after its fixed costs and reserve. The surplus bounds are independent.
    Some(eligible_snow >= snow_req && unreserved >= generic_req + snow_req)
}

pub(crate) fn pool_satisfies_required(pool: Pool, required: Pool, generic: i64) -> bool {
    if generic < 0 || !is_nonnegative_pool(pool) || !is_nonnegative_pool(required) {
        return false;
    }
    let mut surplus = 0i128;
    for (available, needed) in pool.into_iter().zip(required) {
        if available < needed {
            return false;
        }
        surplus += i128::from(available - needed);
    }
    surplus >= i128::from(generic)
}

pub(crate) fn pool_satisfies_demand(pool: Pool, fixed: Pool, reserve: Pool, generic: i64) -> bool {
    pool_satisfies_snow_demand(pool, [0; 6], fixed, reserve, generic, 0).unwrap_or(false)
}

pub fn select_unit_sources(
    colors: &[usize],
    starting: Pool,
    fixed: Pool,
    reserve: Pool,
    target_total: i64,
) -> Option<Vec<usize>> {
    if target_total < 0
        || !is_nonnegative_pool(starting)
        || !is_nonnegative_pool(fixed)
        || !is_nonnegative_pool(reserve)
    {
        return None;
    }
    let mut deficits = std::array::from_fn::<_, 6, _>(|index| {
        (i128::from(fixed[index]) + i128::from(reserve[index]) - i128::from(starting[index])).max(0)
    });
    let mut capacity = [0usize; 6];
    for &color in colors {
        *capacity.get_mut(color)? += 1;
    }
    if deficits
        .iter()
        .zip(capacity)
        .any(|(&required, available)| required > available as i128)
    {
        return None;
    }
    let mut required: i128 = deficits.iter().sum();
    let total: i128 = starting.into_iter().map(i128::from).sum();
    let count = usize::try_from(required.max(i128::from(target_total) - total)).ok()?;
    if count > colors.len() {
        return None;
    }
    let mut chosen = Vec::with_capacity(count);
    for (position, &color) in colors.iter().enumerate() {
        if chosen.len() == count {
            break;
        }
        if deficits[color] > 0 {
            deficits[color] -= 1;
            required -= 1;
        } else if chosen.len() as i128 + required == count as i128 {
            continue;
        }
        chosen.push(position);
    }
    Some(chosen)
}

pub fn unrestricted_snow_payment(
    pool: Pool,
    snowy: Pool,
    fixed: Pool,
    reserve: Pool,
    generic: i64,
    required: i64,
) -> Option<Pool> {
    if generic < 0
        || required < 0
        || !is_nonnegative_pool(pool)
        || !is_nonnegative_pool(snowy)
        || !is_nonnegative_pool(fixed)
        || !is_nonnegative_pool(reserve)
    {
        return None;
    }
    let surplus = std::array::from_fn::<_, 6, _>(|index| {
        i128::from(pool[index]) - i128::from(fixed[index]) - i128::from(reserve[index])
    });
    if surplus.iter().any(|&amount| amount < 0)
        || surplus.iter().sum::<i128>() < i128::from(generic) + i128::from(required)
    {
        return None;
    }
    let mut order = [0, 1, 2, 3, 4, 5];
    order.sort_unstable_by_key(|&index| {
        std::cmp::Reverse((surplus[index], index == 5, COLORS[index]))
    });
    let mut remaining = required;
    let mut allocation = [0; 6];
    for index in order {
        let amount = i128::from(remaining)
            .min(surplus[index])
            .min(i128::from(snowy[index])) as i64;
        allocation[index] = amount;
        remaining -= amount;
    }
    (remaining == 0).then_some(allocation)
}

pub fn ordinary_mana_payment(
    pool: Pool,
    fixed: Pool,
    generic: i64,
    explicit: Option<Pool>,
) -> Option<(Pool, Pool)> {
    if generic < 0 || !is_nonnegative_pool(fixed) || !is_nonnegative_pool(pool) {
        return None;
    }
    let mut spent = explicit.unwrap_or(fixed);
    let mut remaining = [0; 6];
    for color in 0..6 {
        if spent[color] < fixed[color] || spent[color] > pool[color] {
            return None;
        }
        remaining[color] = pool[color] - spent[color];
    }
    if explicit.is_some() {
        let extra: i128 = spent
            .into_iter()
            .zip(fixed)
            .map(|(sum, need)| i128::from(sum - need))
            .sum();
        return (extra == i128::from(generic)).then_some((remaining, spent));
    }

    let mut due = generic;
    for color in [5, 0, 1, 2, 3, 4] {
        let amount = remaining[color].min(due);
        remaining[color] -= amount;
        spent[color] += amount;
        due -= amount;
    }
    (due == 0).then_some((remaining, spent))
}

pub struct ManaPaymentBundles {
    fixed: Pool,
    capacity: Pool,
    next: Option<Pool>,
}

impl ManaPaymentBundles {
    pub fn new(pool: Pool, fixed: Pool, generic: i64) -> Self {
        let capacity =
            std::array::from_fn(|color| pool[color].checked_sub(fixed[color]).unwrap_or(-1));
        let mut bundles = Self {
            fixed,
            capacity,
            next: None,
        };
        if generic < 0
            || !is_nonnegative_pool(fixed)
            || !is_nonnegative_pool(capacity)
            || capacity
                .iter()
                .map(|&amount| i128::from(amount))
                .sum::<i128>()
                < i128::from(generic)
        {
            return bundles;
        }
        let mut first = [0; 6];
        bundles.fill_from(&mut first, 0, generic);
        bundles.next = Some(first);
        bundles
    }

    fn fill_from(&self, bundle: &mut Pool, start: usize, mut remaining: i64) {
        for (amount, cap) in bundle[start..].iter_mut().zip(&self.capacity[start..]) {
            *amount = remaining.min(*cap);
            remaining -= *amount;
        }
    }
}

impl Iterator for ManaPaymentBundles {
    type Item = Pool;

    fn next(&mut self) -> Option<Pool> {
        let generic = self.next.take()?;
        let mut tail_used = generic[5];
        let mut tail_capacity = i128::from(self.capacity[5]);
        for index in (0..5).rev() {
            // The next descending bundle changes the latest color that can
            // give a unit to its suffix, then maximizes that suffix in order.
            if generic[index] > 0 && i128::from(tail_used) < tail_capacity {
                let mut next = generic;
                next[index] -= 1;
                self.fill_from(&mut next, index + 1, tail_used + 1);
                self.next = Some(next);
                break;
            }
            tail_used += generic[index];
            tail_capacity += i128::from(self.capacity[index]);
        }
        Some(std::array::from_fn(|color| {
            self.fixed[color] + generic[color]
        }))
    }
}

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct Mode {
    pub base: Pool,
    pub multipliers: Vec<(u8, i64)>,
    pub bonuses: Vec<Bonus>,
    pub base_fundable: bool,
    pub conditional: bool,
    pub consumed: bool,
    pub life: i64,
}

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct Source {
    pub index: u8,
    pub snow: bool,
    pub modes: Vec<Mode>,
}

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct Demand {
    pub fixed: Pool,
    pub reserve: Pool,
    pub generic: i64,
    pub snow: i64,
}

fn departed(mask: u128, id: u8) -> bool {
    mask & (1u128 << id) != 0
}

fn funding(mode: &Mode, snow_source: bool, mask: u128) -> Option<(Pool, Pool)> {
    let mut paid = [0; 6];
    if mode.base_fundable {
        let factor = mode
            .multipliers
            .iter()
            .filter(|(id, _)| !departed(mask, *id))
            .try_fold(1i64, |current, (_, value)| current.checked_mul(*value))?;
        for i in 0..6 {
            paid[i] = mode.base[i].checked_mul(factor)?;
        }
    }
    let mut snow = if snow_source { paid } else { [0; 6] };
    for (provider, modifier, extra, snowy) in &mode.bonuses {
        if !departed(mask, *provider) && !modifier.is_some_and(|id| departed(mask, id)) {
            for i in 0..6 {
                paid[i] = paid[i].checked_add(extra[i])?;
                if *snowy {
                    snow[i] = snow[i].checked_add(extra[i])?;
                }
            }
        }
    }
    Some((paid, snow))
}

fn sufficient(pool: Pool, snow: Pool, need: &Demand) -> Option<bool> {
    pool_satisfies_snow_demand(pool, snow, need.fixed, need.reserve, need.generic, need.snow)
}

struct Search<'a> {
    groups: &'a [Source],
    demand: &'a Demand,
    suffix_capacity: Vec<i64>,
    provider_mask: u128,
    target_total: i64,
    prefer_lower_life: bool,
    visited: HashMap<VisitKey, (usize, i64)>,
    best: Option<(Vec<Choice>, (usize, i64))>,
    visits: usize,
}

impl Search<'_> {
    fn visit(
        &mut self,
        index: usize,
        pool: Pool,
        snow: Pool,
        chosen: &mut Vec<Choice>,
        mask: u128,
        life: i64,
    ) -> Option<()> {
        self.visits += 1;
        if self.visits > SEARCH_LIMIT {
            return None;
        }
        let score = (chosen.len(), life);
        if self.best.as_ref().is_some_and(|(_, value)| score >= *value) {
            return Some(());
        }
        // For ordinary payments, surplus colors are interchangeable. Only
        // normalize the lookup key, keeping the first exact winning plan.
        let mask = mask & self.provider_mask;
        let key = if self.demand.snow == 0 {
            let mut needed = [0; 6];
            for (i, amount) in needed.iter_mut().enumerate() {
                *amount = pool[i].min(self.demand.fixed[i].checked_add(self.demand.reserve[i])?);
            }
            (index, needed, [checked_pool_sum(pool)?, 0, 0, 0, 0, 0], mask)
        } else {
            (index, pool, snow, mask)
        };
        let previous = self.visited.get(&key);
        if previous.is_some_and(|value| *value <= score) {
            return Some(());
        }
        if previous.is_some() || self.visited.len() < 32_768 {
            self.visited.insert(key, score);
        }
        if sufficient(pool, snow, self.demand)? {
            self.best = Some((chosen.clone(), score));
            return Some(());
        }
        if index == self.groups.len()
            || checked_pool_sum(pool)?.checked_add(self.suffix_capacity[index])? < self.target_total
        {
            return Some(());
        }
        let group = &self.groups[index];
        let mut projections = Vec::with_capacity(group.modes.len());
        for (mode_index, mode) in group.modes.iter().enumerate() {
            let (gain, snow_gain) = funding(mode, group.snow, mask)?;
            let fixed = (0..6)
                .map(|i| gain[i].min(self.demand.fixed[i]))
                .try_fold(0i64, i64::checked_add)?;
            projections.push((
                (fixed, checked_pool_sum(gain)?, !mode.conditional),
                mode_index,
                gain,
                snow_gain,
            ));
        }
        projections.sort_by(|left, right| right.0.cmp(&left.0));
        for (_, mode_index, gain, snow_gain) in projections {
            let mode = &group.modes[mode_index];
            let next = checked_add_pools(pool, gain)?;
            let next_snow = checked_add_pools(snow, snow_gain)?;
            chosen.push((index, mode_index));
            self.visit(
                index + 1,
                next,
                next_snow,
                chosen,
                if mode.consumed {
                    mask | (1u128 << group.index)
                } else {
                    mask
                },
                life.checked_add(if self.prefer_lower_life { mode.life } else { 0 })?,
            )?;
            chosen.pop();
        }
        self.visit(index + 1, pool, snow, chosen, mask, life)
    }
}

pub fn select_mana_sources(
    groups: &[Source],
    initial: Pool,
    snow: Pool,
    demand: &Demand,
    prefer_lower_life: bool,
) -> Option<(bool, Vec<Choice>, usize)> {
    if groups.len() > 128
        || !is_nonnegative_pool(initial)
        || !is_nonnegative_pool(snow)
        || !is_nonnegative_pool(demand.fixed)
        || !is_nonnegative_pool(demand.reserve)
        || demand.generic < 0
        || demand.snow < 0
        || groups.iter().any(|source| {
            source.index >= 128
                || source.modes.is_empty()
                || source.modes.iter().any(|mode| {
                    mode.multipliers.iter().any(|(id, _)| *id >= 128)
                        || mode.bonuses.iter().any(|(id, modifier, ..)| {
                            *id >= 128 || modifier.is_some_and(|i| i >= 128)
                        })
                })
        })
    {
        return None;
    }
    // A sacrificed source matters to later outputs only when referenced
    // by a multiplier or a triggered bonus. Identical Treasures can merge.
    let mut provider_mask = 0u128;
    let mut suffix_capacity = vec![0i64; groups.len() + 1];
    for index in (0..groups.len()).rev() {
        let mut upper = 0;
        for mode in &groups[index].modes {
            for &(provider, _) in &mode.multipliers {
                provider_mask |= 1u128 << provider;
            }
            for &(provider, modifier, ..) in &mode.bonuses {
                provider_mask |= 1u128 << provider;
                if let Some(id) = modifier {
                    provider_mask |= 1u128 << id;
                }
            }
            upper = upper.max(checked_pool_sum(funding(mode, false, 0)?.0)?);
        }
        suffix_capacity[index] = suffix_capacity[index + 1].checked_add(upper)?;
    }
    let target_total = checked_pool_sum(demand.fixed)?
        .checked_add(demand.generic)?
        .checked_add(demand.snow)?
        .checked_add(checked_pool_sum(demand.reserve)?)?;
    let mut search = Search {
        groups,
        demand,
        suffix_capacity,
        provider_mask,
        target_total,
        prefer_lower_life,
        visited: HashMap::new(),
        best: None,
        visits: 0,
    };
    search.visit(0, initial, snow, &mut Vec::new(), 0, 0)?;
    Some((
        search.best.is_some(),
        search.best.map(|(plan, _)| plan).unwrap_or_default(),
        search.visits,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordinary_debit_keeps_priority_and_validates_declared_payment() {
        let pool = [2, 2, 0, 0, 0, 3];
        let fixed = [0, 1, 0, 0, 0, 0];
        assert_eq!(
            ordinary_mana_payment(pool, fixed, 4, None),
            Some(([1, 1, 0, 0, 0, 0], [1, 1, 0, 0, 0, 3])),
        );
        assert_eq!(
            ordinary_mana_payment(pool, fixed, 4, Some([2, 2, 0, 0, 0, 1])),
            Some(([0, 0, 0, 0, 0, 2], [2, 2, 0, 0, 0, 1])),
        );
        assert_eq!(
            ordinary_mana_payment(pool, fixed, 4, Some([1, 0, 0, 0, 0, 3])),
            None
        );
    }

    #[test]
    fn flexible_sacrifices_share_equivalent_surplus_states() {
        let sources = (0..20)
            .map(|index| Source {
                index,
                snow: false,
                modes: (0..5)
                    .map(|color| {
                        let mut base = [0; 6];
                        base[color] = 1;
                        Mode {
                            base,
                            multipliers: vec![],
                            bonuses: vec![],
                            base_fundable: true,
                            conditional: false,
                            consumed: true,
                            life: 0,
                        }
                    })
                    .collect(),
            })
            .collect::<Vec<_>>();
        let demand = Demand {
            fixed: [0, 0, 2, 0, 0, 0],
            reserve: [0; 6],
            generic: 16,
            snow: 0,
        };
        let (ok, choices, visits) =
            select_mana_sources(&sources, [0; 6], [0; 6], &demand, false).unwrap();
        assert!(ok);
        assert_eq!(choices.len(), 18);
        assert!(visits < 5000);
    }

    #[test]
    fn exact_payments_visit_only_valid_bundles_in_descending_order() {
        let pool = [2, 2, 0, 1, 0, 0];
        let fixed = [0, 1, 0, 0, 0, 0];
        let actual: Vec<_> = ManaPaymentBundles::new(pool, fixed, 2).collect();
        assert_eq!(
            actual,
            [
                [2, 1, 0, 0, 0, 0],
                [1, 2, 0, 0, 0, 0],
                [1, 1, 0, 1, 0, 0],
                [0, 2, 0, 1, 0, 0],
            ]
        );
        assert!(ManaPaymentBundles::new(pool, fixed, 5).next().is_none());
    }

    fn mode(base: Pool) -> Mode {
        Mode {
            base,
            multipliers: vec![],
            bonuses: vec![],
            base_fundable: true,
            conditional: false,
            consumed: false,
            life: 0,
        }
    }

    #[test]
    fn paid_plan_keeps_the_source_of_the_required_bonus() {
        let green = [0, 0, 0, 0, 2, 0];
        let consume = Mode {
            consumed: true,
            ..mode(green)
        };
        let preserve = Mode {
            life: 2,
            ..mode(green)
        };
        let groups = [
            Source {
                index: 0,
                snow: false,
                modes: vec![consume, preserve],
            },
            Source {
                index: 1,
                snow: true,
                modes: vec![Mode {
                    bonuses: vec![(0, None, [0, 1, 0, 0, 0, 0], false)],
                    ..mode([1, 0, 0, 0, 0, 0])
                }],
            },
        ];
        let demand = Demand {
            fixed: [0, 1, 0, 0, 2, 0],
            reserve: [0; 6],
            generic: 0,
            snow: 1,
        };
        let (selected, choices, _) =
            select_mana_sources(&groups, [0; 6], [0; 6], &demand, true).unwrap();
        assert!(selected);
        assert_eq!(choices, [(0, 1), (1, 0)]);
    }
}
