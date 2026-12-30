//! Fixed and selectable mana producers grouped by their one-use physical source.

use super::{activation, definition, reject};
use crate::game::artifacts::{AbilityId, AbilityKind, ActivationResult, Catalog, ManaBundle};
use crate::game::state::{ObjectRef, Player, State, Zone};
use crate::game::wire::{ChoiceValue, Error, ErrorCode, ManaModeId};
use crate::mana_search::{Pool, select_unit_sources};
use crate::mana_solver::{
    SolverDemand, SolverMode, SolverOutcome, SolverSource, can_cover_fixed_deficits_flow,
    solve_mana_plan,
};

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct FundingStep {
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub mode: ManaModeId,
    pub bundle: ManaBundle,
}

impl FundingStep {
    pub(super) fn choice(&self, legacy: bool) -> ChoiceValue {
        if legacy {
            ChoiceValue::ManaSource {
                source: self.source,
                ability: self.ability.clone(),
            }
        } else {
            ChoiceValue::ManaSourceMode {
                source: self.source,
                ability: self.ability.clone(),
                mode: self.mode,
            }
        }
    }
}

#[derive(Debug)]
pub(super) struct FundingGroup {
    pub source: ObjectRef,
    pub modes: Vec<FundingStep>,
}

pub(super) fn discover(
    state: &State,
    catalog: &Catalog,
    player: &Player,
) -> Result<Vec<FundingGroup>, Error> {
    let mut groups = Vec::new();
    for &id in state.objects_in(player.id, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Battlefield object is missing"))?;
        let definition = definition(catalog, card)?;
        let source = card.reference();
        let mut modes = Vec::new();
        for ability in &definition.abilities {
            let AbilityKind::Activated { activation: spec } = &ability.kind else {
                continue;
            };
            let ActivationResult::Mana(output) = &spec.result else {
                continue;
            };
            if activation::available(state, catalog, player, card, spec, None)? {
                modes.extend(
                    activation::mana_modes(state, catalog, player.id, output)?
                        .into_iter()
                        .map(|(mode, bundle)| FundingStep {
                            source,
                            ability: ability.id.clone(),
                            mode,
                            bundle,
                        }),
                );
            }
        }
        if modes.is_empty() {
            continue;
        }
        if modes.len() > 1 && modes.iter().any(|mode| total(mode.bundle) > 1) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Mutually exclusive multi-unit bundles are outside the closed funding family",
            ));
        }
        groups.push(FundingGroup { source, modes });
    }
    Ok(groups)
}

fn total(bundle: ManaBundle) -> i64 {
    bundle.into_iter().map(i64::from).sum()
}

pub(super) fn plus(pool: Pool, bundle: ManaBundle) -> Pool {
    std::array::from_fn(|index| pool[index] + i64::from(bundle[index]))
}

/// Bound whole payment windows without conflating a color envelope with a witness.
pub(super) fn upper_pool(start: Pool, groups: &[&FundingGroup]) -> Result<Pool, Error> {
    let mut upper = start;
    for group in groups {
        let maxima = std::array::from_fn(|idx| {
            group
                .modes
                .iter()
                .map(|mode| mode.bundle[idx])
                .max()
                .unwrap_or_default()
        });
        upper = plus(upper, maxima);
    }
    if upper.iter().any(|&quantity| quantity > i64::from(u32::MAX)) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Mana funding exceeds the native pool quantity bound",
        ));
    }
    Ok(upper)
}

/// Exact feasibility for fixed simultaneous bundles plus unit alternatives.
///
/// Positive modes are free. Credit single-output bundles for a quote. A
/// remaining multi-mode source can contribute exactly one unit, so total
/// capacity is independent of how its unit's color is assigned.
pub(super) fn payable(start: Pool, groups: &[&FundingGroup], demand: SolverDemand) -> bool {
    if demand.satisfied_by(start) {
        return true;
    }
    let mut fixed_pool = start;
    let mut capacity = 0;
    let mut masks = [0i64; 64];
    for group in groups {
        let [one] = group.modes.as_slice() else {
            let mask = group.modes.iter().fold(0usize, |mask, mode| {
                mode.bundle
                    .iter()
                    .enumerate()
                    .fold(mask, |mask, (index, &amount)| {
                        mask | (usize::from(amount != 0) << index)
                    })
            });
            if mask != 0 {
                masks[mask] += 1;
                capacity += 1;
            }
            continue;
        };
        fixed_pool = plus(fixed_pool, one.bundle);
    }
    if fixed_pool.iter().sum::<i64>() + capacity < demand.total_required() {
        return false;
    }
    let deficit =
        std::array::from_fn(|c| (demand.fixed[c] + demand.reserve[c] - fixed_pool[c]).max(0));
    let buckets: Vec<_> = masks
        .into_iter()
        .enumerate()
        .skip(1)
        .filter(|(_, count)| *count > 0)
        .map(|(mask, count)| (mask as u8, count))
        .collect();
    can_cover_fixed_deficits_flow(deficit, &buckets)
}

pub(super) fn manual_prefix(
    start: Pool,
    groups: &[&FundingGroup],
    choices: &[ChoiceValue],
    legacy: bool,
) -> Result<(Pool, Vec<FundingStep>), Error> {
    let mut chosen = Vec::<FundingStep>::with_capacity(choices.len());
    let mut used = std::collections::BTreeSet::new();
    let mut pool = start;
    for choice in choices {
        let source = match choice {
            ChoiceValue::ManaSource { source, .. } if legacy => *source,
            ChoiceValue::ManaSourceMode { source, .. } if !legacy => *source,
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Expected an authorized mana funding mode",
                ));
            }
        };
        let mode = groups
            .iter()
            .find(|group| group.source == source)
            .and_then(|group| {
                group
                    .modes
                    .iter()
                    .find(|mode| mode.choice(legacy) == *choice)
            })
            .ok_or_else(|| reject("The chosen mana source or mode is no longer available"))?;
        if !used.insert(source) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "A physical source cannot fund the cost twice",
            ));
        }
        pool = plus(pool, mode.bundle);
        chosen.push(mode.clone());
    }
    Ok((pool, chosen))
}

pub(super) fn remaining<'a>(
    groups: &[&'a FundingGroup],
    chosen: &[FundingStep],
) -> Vec<&'a FundingGroup> {
    groups
        .iter()
        .copied()
        .filter(|group| !chosen.iter().any(|step| step.source == group.source))
        .collect()
}

fn legacy_plan(
    start: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
) -> Option<Vec<FundingStep>> {
    let colors = groups
        .iter()
        .map(|group| {
            let [mode] = group.modes.as_slice() else {
                return None;
            };
            (total(mode.bundle) == 1)
                .then(|| mode.bundle.iter().position(|&value| value != 0))
                .flatten()
        })
        .collect::<Option<Vec<_>>>()?;
    let chosen = select_unit_sources(
        &colors,
        start,
        demand.fixed,
        demand.reserve,
        demand.total_required(),
    )?;
    Some(
        chosen
            .into_iter()
            .map(|index| groups[index].modes[0].clone())
            .collect(),
    )
}

fn rated_plan(
    start: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
) -> Option<Vec<FundingStep>> {
    let mut sources = Vec::with_capacity(groups.len());
    for (index, group) in groups.iter().enumerate() {
        let id = u16::try_from(index).ok()?;
        let color_count = group
            .modes
            .iter()
            .fold([false; 6], |seen, mode| {
                std::array::from_fn(|index| seen[index] || mode.bundle[index] != 0)
            })
            .into_iter()
            .filter(|present| *present)
            .count() as u32;
        let modes: Vec<_> = group
            .modes
            .iter()
            .map(|mode| {
                let gain = mode.bundle.map(i64::from);
                SolverMode {
                    gain,
                    snow_gain: [0; 6],
                    price: None,
                    life_loss: 0,
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: SolverMode::default_flexibility_cost(gain, color_count),
                }
            })
            .collect();
        sources.push(SolverSource {
            id,
            ref_rank: index as u32,
            class_id: 0,
            snow: false,
            treasure: false,
            consumed_matters: false,
            modes,
        });
    }
    let SolverOutcome::Optimal(plan) =
        solve_mana_plan(start, &sources, demand, &[], [2, 2, 2, 2, 2, 0], None, None)
    else {
        return None;
    };
    let mut pool = start;
    let mut seen = std::collections::BTreeSet::new();
    let mut result = Vec::with_capacity(plan.steps.len());
    for step in plan.steps {
        if !seen.insert(step.source_id) || step.payment != [0; 6] {
            return None;
        }
        let mode = groups
            .get(usize::from(step.source_id))?
            .modes
            .get(step.mode_index)?;
        pool = plus(pool, mode.bundle);
        result.push(mode.clone());
    }
    demand.satisfied_by(pool).then_some(result)
}

pub(super) fn automatic(
    mut pool: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    legacy: bool,
) -> Result<Vec<FundingStep>, Error> {
    if demand.satisfied_by(pool) {
        return Ok(Vec::new());
    }
    if !payable(pool, groups, demand) {
        return Err(reject("Not enough mana for this cost and reserve"));
    }
    if legacy {
        return legacy_plan(pool, groups, demand).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Historical funding quote and plan differ",
            )
        });
    }
    if let Some(ranked) = rated_plan(pool, groups, demand) {
        return Ok(ranked);
    }
    // Rank search can reach its budget. Construct a verified witness using
    // the exact bounded domain test, independent of rank-search exhaustion.
    let mut result = Vec::new();
    for (index, group) in groups.iter().enumerate() {
        if demand.satisfied_by(pool) {
            break;
        }
        let tail = &groups[index + 1..];
        if payable(pool, tail, demand) {
            continue;
        }
        let Some(mode) = group
            .modes
            .iter()
            .find(|mode| payable(plus(pool, mode.bundle), tail, demand))
        else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Funding feasibility did not yield a legal step",
            ));
        };
        pool = plus(pool, mode.bundle);
        result.push(mode.clone());
    }
    if !demand.satisfied_by(pool) {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Funding feasibility did not yield a complete plan",
        ));
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ManaColor;
    use crate::game::state::ObjectId;

    fn group(id: u64, outputs: &[ManaColor]) -> FundingGroup {
        let source = ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let modes = outputs
            .iter()
            .map(|&color| {
                let mut bundle = [0; 6];
                bundle[color.index()] = 1;
                FundingStep {
                    source,
                    ability: format!("source-{id}:{}", color.index()),
                    mode: ManaModeId::Color(color),
                    bundle,
                }
            })
            .collect();
        FundingGroup { source, modes }
    }

    #[test]
    fn color_totals_cannot_assign_two_modes_to_one_physical_source() {
        let flexible = group(1, &[ManaColor::Blue, ManaColor::Red]);
        let fixed = group(2, &[ManaColor::Green]);
        let groups = [&flexible, &fixed];
        let ask = SolverDemand {
            fixed: [0, 1, 0, 1, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        assert_eq!(upper_pool([0; 6], &groups).unwrap(), [0, 1, 0, 1, 1, 0]);
        assert!(!payable([0; 6], &groups, ask));
        let choices: Vec<_> = flexible
            .modes
            .iter()
            .map(|mode| mode.choice(false))
            .collect();
        assert!(manual_prefix([0; 6], &groups, &choices, false).is_err());
    }

    #[test]
    fn exact_funding_and_reserve_find_the_unique_two_source_assignment() {
        let first = group(1, &[ManaColor::White, ManaColor::Blue]);
        let second = group(2, &[ManaColor::White]);
        let ask = SolverDemand {
            fixed: [0, 1, 0, 0, 0, 0],
            generic: 0,
            reserve: [1, 0, 0, 0, 0, 0],
        };
        let steps = automatic([0; 6], &[&first, &second], ask, false).unwrap();
        assert!(
            steps.iter().any(|step| step.source == first.source
                && step.mode == ManaModeId::Color(ManaColor::Blue))
        );
        assert!(
            steps.iter().any(|step| step.source == second.source
                && step.mode == ManaModeId::Color(ManaColor::White))
        );
    }
}
