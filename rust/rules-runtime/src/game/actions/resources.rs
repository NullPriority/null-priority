//! Detached resources for one scoped mana quote or an ordered funding prefix.

use crate::game::artifacts::{ManaBundle, ManaColor, ManaSpendRestriction};
use crate::game::wire::{Error, ErrorCode};
use crate::mana_search::Pool;
use crate::mana_solver::SolverDemand;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum SpendScope {
    CreatureSpell,
    Other,
}

/// Quote-only projection of the one State pool and its attributed restricted units.
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub(super) struct Funds {
    total: Pool,
    creature_only: Pool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ScopedSpend {
    pub total: ManaBundle,
    pub creature_only: ManaBundle,
}

impl Funds {
    pub(super) fn ordinary(total: Pool) -> Self {
        Self {
            total,
            creature_only: [0; 6],
        }
    }

    pub(super) fn from_pool(total: ManaBundle, creature_only: ManaBundle) -> Result<Self, Error> {
        if total
            .iter()
            .zip(creature_only)
            .any(|(&total, restricted)| restricted > total)
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Restricted mana exceeds the actual pool",
            ));
        }
        Ok(Self {
            total: total.map(i64::from),
            creature_only: creature_only.map(i64::from),
        })
    }

    pub(super) fn total(self) -> Pool {
        self.total
    }

    pub(super) fn has_restricted(self) -> bool {
        self.creature_only != [0; 6]
    }

    fn unrestricted(self, color: usize) -> i64 {
        self.total[color] - self.creature_only[color]
    }

    /// Add only output actually computed by the shared mana production owner.
    /// The input is paid under the producer activation scope before its output.
    pub(super) fn after(
        mut self,
        input: Option<ManaColor>,
        lots: impl IntoIterator<Item = (ManaBundle, Option<ManaSpendRestriction>)>,
    ) -> Option<Self> {
        if let Some(color) = input {
            let color = color.index();
            if self.unrestricted(color) == 0 {
                return None;
            }
            self.total[color] -= 1;
        }
        for (units, restriction) in lots {
            for (color, amount) in units.into_iter().enumerate() {
                self.total[color] = self.total[color].checked_add(i64::from(amount))?;
                if self.total[color] > i64::from(u32::MAX) {
                    return None;
                }
                if restriction == Some(ManaSpendRestriction::CreatureSpellOnly) {
                    self.creature_only[color] += i64::from(amount);
                }
            }
        }
        Some(self)
    }

    /// Reserve is an exact aggregate to keep. An ineligible lot may be left
    /// to meet reserve, but it cannot contribute to the cost itself.
    pub(super) fn spendable(self, scope: SpendScope, reserve: Pool) -> Option<Pool> {
        let mut spendable = [0; 6];
        for (color, amount) in spendable.iter_mut().enumerate() {
            let reserve = reserve[color];
            if reserve < 0 || self.total[color] < reserve {
                return None;
            }
            let eligible = match scope {
                SpendScope::CreatureSpell => self.total[color],
                SpendScope::Other => self.unrestricted(color),
            };
            *amount = eligible.min(self.total[color] - reserve);
        }
        Some(spendable)
    }

    pub(super) fn satisfies(self, scope: SpendScope, demand: SolverDemand) -> bool {
        self.spendable(scope, demand.reserve).is_some_and(|pool| {
            SolverDemand {
                reserve: [0; 6],
                ..demand
            }
            .satisfied_by(pool)
        })
    }

    pub(super) fn restricted_range(
        self,
        scope: SpendScope,
        color: usize,
        spent: i64,
    ) -> Option<(u32, u32)> {
        let unrestricted = self.unrestricted(color);
        let ceiling = match scope {
            SpendScope::CreatureSpell => self.creature_only[color],
            SpendScope::Other => 0,
        };
        if spent < 0 {
            return None;
        }
        let min = (spent - unrestricted).max(0);
        let max = spent.min(ceiling);
        if min > max {
            return None;
        }
        Some((u32::try_from(min).ok()?, u32::try_from(max).ok()?))
    }

    /// Leave the authoritative retirement of eligible lots to State.
    /// Default to spending eligible restricted units first, while explicit
    /// class counts preserve either spendable tier when the proof allows it.
    pub(super) fn allocate(
        self,
        scope: SpendScope,
        spent: Pool,
        reserve: Pool,
        chosen: [Option<u32>; 6],
    ) -> Option<ScopedSpend> {
        let allowed = self.spendable(scope, reserve)?;
        let mut total = [0; 6];
        let mut creature_only = [0; 6];
        for color in 0..6 {
            let amount = spent[color];
            if amount > allowed[color] {
                return None;
            }
            let (min, max) = self.restricted_range(scope, color, amount)?;
            let restricted = chosen[color].unwrap_or(max);
            if !(min..=max).contains(&restricted) {
                return None;
            }
            total[color] = u32::try_from(amount).ok()?;
            creature_only[color] = restricted;
        }
        Some(ScopedSpend {
            total,
            creature_only,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const GREEN: usize = 4;
    const GREEN_UNIT: ManaBundle = [0, 0, 0, 0, 1, 0];
    const GREEN_I64: Pool = [0, 0, 0, 0, 1, 0];
    const SIMIC: ManaBundle = [0, 1, 0, 0, 1, 0];

    #[test]
    fn creature_only_output_is_not_the_seed_of_a_paid_mana_activation() {
        let funds = Funds::from_pool(GREEN_UNIT, GREEN_UNIT).unwrap();
        let demand = SolverDemand {
            fixed: GREEN_I64,
            generic: 0,
            reserve: [0; 6],
        };
        assert!(funds.satisfies(SpendScope::CreatureSpell, demand));
        assert!(!funds.satisfies(SpendScope::Other, demand));
        assert!(
            funds
                .after(Some(ManaColor::Green), [(SIMIC, None)])
                .is_none()
        );
        let funded = funds.after(None, [(GREEN_UNIT, None)]).unwrap();
        let filtered = funded
            .after(Some(ManaColor::Green), [(SIMIC, None)])
            .unwrap();
        assert_eq!(
            filtered.spendable(SpendScope::Other, [0; 6]),
            Some(SIMIC.map(i64::from))
        );
        assert!(filtered.has_restricted());
    }

    #[test]
    fn choose_exact_tier_preserves_the_other_mana_without_changing_total_spend() {
        let funds = Funds::from_pool([0, 0, 0, 0, 2, 0], GREEN_UNIT).unwrap();
        let auto = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, [None; 6])
            .unwrap();
        assert_eq!(auto.creature_only, GREEN_UNIT);
        let mut manual = [None; 6];
        manual[GREEN] = Some(0);
        let paid = funds
            .allocate(SpendScope::CreatureSpell, GREEN_I64, GREEN_I64, manual)
            .unwrap();
        assert_eq!(paid.total, auto.total);
        assert_eq!(paid.creature_only, [0; 6]);
        manual[GREEN] = Some(1);
        assert!(
            funds
                .allocate(SpendScope::Other, GREEN_I64, GREEN_I64, manual)
                .is_none()
        );
    }
}
