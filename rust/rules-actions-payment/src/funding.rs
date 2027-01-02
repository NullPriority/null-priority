//! Fixed and selectable mana producers grouped by their one-use physical source.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::data_ext::CardDefinitionExt as _;
use crate::game::actions::resources::{Funds, SpendScope};
use std::collections::{BTreeMap, BTreeSet, HashSet};

use crate::game::actions::{definition, payment::MANA_SOURCES, reject};
use crate::host::ActionsPaymentHost;
use crate::game::artifacts::{
    AbilityId, AbilityKind, ActivationResult, Catalog, ManaBundle, ManaColor, ManaSpendRestriction,
};
use crate::game::events::{ManaLotSpec, ManaProductionProposal};
use crate::game::layers::CharacteristicRead;
use crate::game::state::{ObjectRef, Player, SeatId, State, Zone};
use crate::game::wire::{ChoiceValue, Error, ErrorCode, ErrorContext, ManaModeId};
use np_mana::mana_search::{Pool, select_unit_sources};
use np_mana::mana_solver::{
    SolverDemand, SolverMode, SolverOutcome, SolverSource, can_cover_fixed_deficits_flow,
    solve_mana_plan,
};

pub const MAX_ORDERED_VISITS: usize = 200_000;
const MAX_UNPRICED_VISITS: usize = 200_000;

enum SearchOutcome<T> {
    Found(T),
    Infeasible,
    Exhausted,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FundingStep {
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub mode: ManaModeId,
    pub input: Option<ManaColor>,
    pub restriction: Option<ManaSpendRestriction>,
    pub bundle: ManaBundle,
    pub quoted_lots: Option<Vec<ManaLotSpec>>,
    pub self_damage: u32,
}

impl FundingStep {
    pub fn choice(&self, legacy: bool) -> ChoiceValue {
        if let Some(input) = self.input {
            ChoiceValue::PaidManaSource {
                source: self.source,
                ability: self.ability.clone(),
                mode: self.mode,
                input,
            }
        } else if legacy {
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
    pub fn after_scoped(&self, pool: Funds) -> Option<Funds> {
        pool.after_lots(self.input, self.output_lots())
    }

    pub fn after(&self, pool: Pool) -> Option<Pool> {
        self.after_scoped(Funds::ordinary(pool)).map(Funds::total)
    }

    pub fn output_lots(
        &self,
    ) -> impl Iterator<Item = (ManaBundle, Option<ManaSpendRestriction>, bool)> + '_ {
        self.quoted_lots
            .iter()
            .flat_map(|lots| {
                lots.iter()
                    .map(|lot| (lot.bundle, lot.restriction.clone(), lot.snow))
            })
            .chain(
                self.quoted_lots
                    .is_none()
                    .then(|| (self.bundle, self.restriction.clone(), false)),
            )
    }

    fn gross(&self, color: usize) -> i64 {
        self.output_lots()
            .fold(0i64, |sum, (bundle, _, _)| sum.saturating_add(i64::from(bundle[color])))
    }

    fn snow_gain(&self) -> Pool {
        let mut result = [0; 6];
        for (bundle, _, snow) in self.output_lots() {
            if snow {
                result = plus(result, bundle);
            }
        }
        result
    }

    fn special_output(&self) -> bool {
        self.restriction.is_some()
            || self
                .quoted_lots
                .as_ref()
                .is_some_and(|lots| match lots.as_slice() {
                    [] => self.bundle != [0; 6],
                    [lot] => {
                        lot.bundle != self.bundle
                            || lot.provider != self.source
                            || lot.ability != self.ability
                            || lot.restriction.is_some()
                            || lot.snow
                    }
                    _ => true,
                })
    }

    pub fn input_bundle(&self) -> Option<ManaBundle> {
        self.input.map(|color| {
            let mut input = [0; 6];
            input[color.index()] = 1;
            input
        })
    }

    pub fn proposal_with_tap(
        &self,
        actor: SeatId,
        paid_input: Option<ManaBundle>,
        paid_tap: bool,
    ) -> ManaProductionProposal {
        ManaProductionProposal {
            actor,
            source: self.source,
            ability: self.ability.clone(),
            paid_tap,
            replaced_bundle: self.bundle,
            input_spent: self.input_bundle().or(paid_input),
            restriction: self.restriction.clone(),
        }
    }

    pub fn proposal_for_catalog(
        &self,
        host: &dyn ActionsPaymentHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        paid_input: Option<ManaBundle>,
    ) -> Result<ManaProductionProposal, Error> {
        let invalid = || Error::new(ErrorCode::InvalidState, "Funding step lost its live mana ability");
        let card = state.object(self.source)?;
        if state.synthetic_token_form(card.reference()).is_some() {
            return Err(invalid());
        }
        let printed = definition(catalog, card)?;
        let synthesized;
        let ability = if let Some(ability) = printed
            .live_programs(card)
            .iter()
            .find(|ability| ability.id == self.ability)
        {
            ability
        } else {
            synthesized = host.synthesized_intrinsic_mana_ability(state, catalog, card, &self.ability)?
                .ok_or_else(invalid)?;
            &synthesized
        };
        let AbilityKind::Activated { activation } = &ability.kind else {
            return Err(invalid());
        };
        if !matches!(activation.result, ActivationResult::Mana(_)) {
            return Err(invalid());
        }
        Ok(self.proposal_with_tap(actor, paid_input, activation.cost.tap_source))
    }

    pub fn proposal(
        &self,
        actor: SeatId,
        paid_input: Option<ManaBundle>,
    ) -> ManaProductionProposal {
        self.proposal_with_tap(actor, paid_input, true)
    }

    fn solver_price(&self) -> Option<(Pool, i64)> {
        self.input.map(|color| {
            let mut price = [0; 6];
            price[color.index()] = 1;
            (price, 0)
        })
    }
}

#[derive(Clone, Debug)]
pub struct FundingGroup {
    pub source: ObjectRef,
    pub modes: Vec<FundingStep>,
}

pub fn discover(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    player: &Player,
) -> Result<Vec<FundingGroup>, Error> {
    discover_in(&CharacteristicRead::new(host, state, catalog), player)
}

/// Share immutable source facts with the other offers in this priority window.
pub fn discover_in(
    frame: &CharacteristicRead<'_>,
    player: &Player,
) -> Result<Vec<FundingGroup>, Error> {
    let host = frame.host();
    let state = frame.state();
    let catalog = frame.catalog();
    let mut groups = Vec::new();
    for &id in state.objects_in(player.id, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Battlefield object is missing"))?;
        if state.synthetic_token_form(card.reference()).is_some() {
            continue;
        }
        let definition = definition(catalog, card)?;
        let source = card.reference();
        let mut modes = Vec::new();
        let intrinsic = host.synthesized_intrinsic_mana_abilities(state, catalog, card)?;
        for ability in definition.live_programs(card).iter().chain(intrinsic.iter()) {
            let AbilityKind::Activated { activation: spec } = &ability.kind else {
                continue;
            };
            let ActivationResult::Mana(output) = &spec.result else {
                continue;
            };
            if !host.activation_available_in(state, catalog, player, card, spec, &ability.id, None)?
                || spec.cost.has_non_mana_payment()
                || spec.requirements.source_counter.is_some()
                || !spec.requirements.price_options.is_empty()
                || ability.costs.is_some()
                || (!spec.cost.tap_source && !spec.cost.sacrifice_source)
            {
                continue;
            }
            let outputs = host.mana_modes(state, catalog, player.id, card.reference(), output)?;
            for (mode, bundle) in outputs {
                let step = FundingStep {
                    source,
                    ability: ability.id.clone(),
                    mode,
                    input: None,
                    restriction: spec.spend_restriction.clone(),
                    bundle,
                    quoted_lots: None,
                    self_damage: spec.requirements.mana_self_damage.unwrap_or(0),
                };
                if spec.cost.costs_mana() {
                    // `FundingStep.input: Option<ManaColor>`,
                    // `ChoiceValue::PaidManaSource`, and `activation::produce`
                    // (`spent[color.index()] = 1`) all encode exactly one unit
                    // of input mana. Keep multi-generic costs (e.g.
                    // *Kaleidostone* `{5}`) fail-closed here until those owners
                    // carry multi-mana input bundles so we never undercharge.
                    if spec.cost.mana.generic == 1 && spec.cost.mana.colored == [0; 6] {
                        modes.extend(ManaColor::ALL.map(|input| FundingStep {
                            input: Some(input),
                            ..step.clone()
                        }));
                    }
                } else {
                    modes.push(step);
                }
            }
        }
        if modes.is_empty() {
            continue;
        }
        // Ensure every offered step on the same physical source has a distinct
        // (ability, mode, input) identity. Priced sources with any subset of
        // generic inputs, multiple fixed bundles, mixed free/paid modes, and
        // mutually exclusive multi-unit bundles are all handled downstream by
        // the exact solver and bounded branch-and-bound fallbacks.
        {
            let mut seen_steps = BTreeSet::new();
            for step in &modes {
                if !seen_steps.insert((step.ability.as_str(), step.mode, step.input)) {
                    return Err(Error::new(
                        ErrorCode::InvalidState,
                        "Duplicate mana funding mode discovered on the same source",
                    ));
                }
            }
        }
        if catalog.schema_version() >= 4 {
            for step in &mut modes {
                let proposal = step.proposal_for_catalog(host, state, catalog, player.id, None)?;
                step.quoted_lots = Some(host.quote_mana_lots(state, catalog, &proposal).map_err(Error::from)?);
            }
        }
        groups.push(FundingGroup { source, modes });
    }
    Ok(groups)
}

fn total(bundle: ManaBundle) -> i64 {
    bundle.into_iter().map(i64::from).sum()
}

pub fn plus(pool: Pool, bundle: ManaBundle) -> Pool {
    std::array::from_fn(|index| pool[index].saturating_add(i64::from(bundle[index])))
}

/// Bound whole payment windows without conflating a color envelope with a witness.
pub fn upper_pool(start: Pool, groups: &[&FundingGroup]) -> Result<Pool, Error> {
    let mut upper = start;
    for group in groups {
        for (index, amount) in upper.iter_mut().enumerate() {
            let gain = group
                .modes
                .iter()
                .map(|mode| mode.gross(index))
                .max()
                .unwrap_or_default();
            *amount = amount.checked_add(gain).ok_or_else(|| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Mana funding exceeds the native pool quantity bound",
                )
            })?;
        }
    }
    if upper.iter().any(|&quantity| quantity > i64::from(u32::MAX)) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Mana funding exceeds the native pool quantity bound",
        ));
    }
    Ok(upper)
}

fn has_multi_unit(groups: &[&FundingGroup]) -> bool {
    groups
        .iter()
        .any(|group| group.modes.len() > 1 && group.modes.iter().any(|mode| total(mode.bundle) > 1))
}

/// Exact feasibility for fixed simultaneous bundles, unit alternatives,
/// mutually exclusive multi-unit bundles, and priced sources.
pub fn payable(start: Pool, groups: &[&FundingGroup], demand: SolverDemand) -> bool {
    if groups
        .iter()
        .any(|group| group.modes.iter().any(|mode| mode.input.is_some()))
    {
        if rated_plan(start, groups, demand).is_some() {
            return true;
        }
        return matches!(
            exact_ordered_outcome(Funds::ordinary(start), groups, demand, SpendScope::Other, 0),
            SearchOutcome::Found(_)
        );
    }
    free_payable(start, groups, demand)
}

fn free_payable(start: Pool, groups: &[&FundingGroup], demand: SolverDemand) -> bool {
    matches!(
        free_payable_outcome(start, groups, demand),
        SearchOutcome::Found(())
    )
}

fn unit_mask(modes: &[FundingStep]) -> usize {
    modes.iter().fold(0usize, |mask, mode| {
        mode.bundle
            .iter()
            .enumerate()
            .fold(mask, |mask, (index, &amount)| {
                mask | (usize::from(amount != 0) << index)
            })
    })
}

fn mask_buckets(masks: [i64; 64]) -> Vec<(u8, i64)> {
    masks
        .into_iter()
        .enumerate()
        .skip(1)
        .filter(|(_, count)| *count > 0)
        .map(|(mask, count)| (mask as u8, count))
        .collect()
}

fn can_cover_with_unit_buckets(
    pool: Pool,
    demand: SolverDemand,
    unit_capacity: i64,
    unit_buckets: &[(u8, i64)],
) -> bool {
    if pool.iter().sum::<i64>() + unit_capacity < demand.total_required() {
        return false;
    }
    let deficit = std::array::from_fn(|c| (demand.fixed[c] + demand.reserve[c] - pool[c]).max(0));
    can_cover_fixed_deficits_flow(deficit, unit_buckets)
}

fn free_payable_unit_only(start: Pool, groups: &[&FundingGroup], demand: SolverDemand) -> bool {
    if demand.satisfied_by(start) {
        return true;
    }
    let mut fixed_pool = start;
    let mut capacity = 0;
    let mut masks = [0i64; 64];
    for group in groups {
        let [one] = group.modes.as_slice() else {
            let mask = unit_mask(&group.modes);
            if mask != 0 {
                masks[mask] += 1;
                capacity += 1;
            }
            continue;
        };
        fixed_pool = plus(fixed_pool, one.bundle);
    }
    let buckets = mask_buckets(masks);
    can_cover_with_unit_buckets(fixed_pool, demand, capacity, &buckets)
}

fn free_payable_outcome(
    start: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
) -> SearchOutcome<()> {
    if demand.satisfied_by(start) {
        return SearchOutcome::Found(());
    }
    if !has_multi_unit(groups) {
        return if free_payable_unit_only(start, groups, demand) {
            SearchOutcome::Found(())
        } else {
            SearchOutcome::Infeasible
        };
    }
    match unpriced_multi_unit_solve(start, groups, demand, false) {
        SearchOutcome::Found(_) => SearchOutcome::Found(()),
        SearchOutcome::Infeasible => SearchOutcome::Infeasible,
        SearchOutcome::Exhausted => SearchOutcome::Exhausted,
    }
}

fn unpriced_multi_unit_solve(
    start: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    want_witness: bool,
) -> SearchOutcome<Vec<FundingStep>> {
    let mut fixed_pool = start;
    let mut fixed_steps = Vec::new();
    let mut unit_groups = Vec::new();
    let mut unit_capacity = 0i64;
    let mut unit_color_cap = [0i64; 6];
    let mut masks = [0i64; 64];
    let mut reduced_multi: Vec<Vec<&FundingStep>> = Vec::new();

    for &group in groups {
        match group.modes.as_slice() {
            [] => {}
            [one] => {
                fixed_pool = plus(fixed_pool, one.bundle);
                if want_witness && total(one.bundle) > 0 {
                    fixed_steps.push(one.clone());
                }
            }
            modes if modes.iter().all(|mode| total(mode.bundle) <= 1) => {
                let mask = unit_mask(modes);
                if mask != 0 {
                    masks[mask] += 1;
                    unit_capacity += 1;
                    for (color, cap) in unit_color_cap.iter_mut().enumerate() {
                        if (mask >> color) & 1 != 0 {
                            *cap += 1;
                        }
                    }
                    unit_groups.push(group);
                }
            }
            modes => {
                // Deduplicate identical bundles and prune strictly dominated
                // modes within the same unpriced physical source.
                let mut candidates: Vec<&FundingStep> =
                    modes.iter().filter(|mode| total(mode.bundle) > 0).collect();
                candidates.sort_by(|a, b| {
                    total(b.bundle)
                        .cmp(&total(a.bundle))
                        .then_with(|| a.bundle.cmp(&b.bundle))
                });
                let mut kept: Vec<&FundingStep> = Vec::new();
                for candidate in candidates {
                    let dominated = kept.iter().any(|existing| {
                        (0..6).all(|color| existing.bundle[color] >= candidate.bundle[color])
                    });
                    if !dominated {
                        kept.push(candidate);
                    }
                }
                match kept.as_slice() {
                    [] => {}
                    [only] => {
                        fixed_pool = plus(fixed_pool, only.bundle);
                        if want_witness {
                            fixed_steps.push((*only).clone());
                        }
                    }
                    _ => reduced_multi.push(kept),
                }
            }
        }
    }

    let buckets = mask_buckets(masks);

    // Group sources sharing the exact same bundle shape so identical sources
    // select mode indices in non-decreasing order (eliminating k! permutations).
    let mut by_shape: BTreeMap<Vec<ManaBundle>, Vec<Vec<&FundingStep>>> = BTreeMap::new();
    for kept in reduced_multi {
        let shape: Vec<ManaBundle> = kept.iter().map(|step| step.bundle).collect();
        by_shape.entry(shape).or_default().push(kept);
    }
    let classes: Vec<Vec<Vec<&FundingStep>>> = by_shape.into_values().collect();
    let class_max_color: Vec<Pool> = classes
        .iter()
        .map(|class| {
            let mut max = [0i64; 6];
            if let Some(first) = class.first() {
                for (color, slot) in max.iter_mut().enumerate() {
                    *slot = first
                        .iter()
                        .map(|step| i64::from(step.bundle[color]))
                        .max()
                        .unwrap_or(0);
                }
            }
            max
        })
        .collect();
    let class_max_total: Vec<i64> = classes
        .iter()
        .map(|class| {
            class
                .first()
                .and_then(|first| first.iter().map(|step| total(step.bundle)).max())
                .unwrap_or(0)
        })
        .collect();
    let mut suffix_max_color = vec![[0i64; 6]; classes.len() + 1];
    let mut suffix_max_total = vec![0i64; classes.len() + 1];
    for idx in (0..classes.len()).rev() {
        let count = classes[idx].len() as i64;
        for color in 0..6 {
            suffix_max_color[idx][color] = suffix_max_color[idx + 1][color]
                .saturating_add(class_max_color[idx][color].saturating_mul(count));
        }
        suffix_max_total[idx] = suffix_max_total[idx + 1]
            .saturating_add(class_max_total[idx].saturating_mul(count));
    }

    let mut chosen = Vec::new();
    let mut visited = 0usize;
    let search = MultiUnitSearch {
        classes: &classes,
        class_max_color: &class_max_color,
        class_max_total: &class_max_total,
        suffix_max_color: &suffix_max_color,
        suffix_max_total: &suffix_max_total,
        unit_buckets: &buckets,
        unit_capacity,
        unit_color_cap,
        demand,
    };
    match search.visit(0, 0, 0, fixed_pool, &mut chosen, &mut visited) {
        SearchOutcome::Found(leaf_pool) => {
            if !want_witness {
                return SearchOutcome::Found(Vec::new());
            }
            let Some(unit_steps) = unit_witness(leaf_pool, &unit_groups, demand) else {
                return SearchOutcome::Infeasible;
            };
            fixed_steps.extend(chosen);
            fixed_steps.extend(unit_steps);
            SearchOutcome::Found(fixed_steps)
        }
        SearchOutcome::Infeasible => SearchOutcome::Infeasible,
        SearchOutcome::Exhausted => SearchOutcome::Exhausted,
    }
}

struct MultiUnitSearch<'a> {
    classes: &'a [Vec<Vec<&'a FundingStep>>],
    class_max_color: &'a [Pool],
    class_max_total: &'a [i64],
    suffix_max_color: &'a [Pool],
    suffix_max_total: &'a [i64],
    unit_buckets: &'a [(u8, i64)],
    unit_capacity: i64,
    unit_color_cap: Pool,
    demand: SolverDemand,
}

impl<'a> MultiUnitSearch<'a> {
    fn visit(
        &self,
        class_idx: usize,
        within_idx: usize,
        min_mode_idx: usize,
        pool: Pool,
        chosen: &mut Vec<FundingStep>,
        visited: &mut usize,
    ) -> SearchOutcome<Pool> {
        *visited += 1;
        if *visited > MAX_UNPRICED_VISITS {
            return SearchOutcome::Exhausted;
        }
        if class_idx == self.classes.len() {
            return if can_cover_with_unit_buckets(
                pool,
                self.demand,
                self.unit_capacity,
                self.unit_buckets,
            ) {
                SearchOutcome::Found(pool)
            } else {
                SearchOutcome::Infeasible
            };
        }
        let class = &self.classes[class_idx];
        if within_idx == class.len() {
            return self.visit(class_idx + 1, 0, 0, pool, chosen, visited);
        }
        let rem_in_class = (class.len() - within_idx) as i64;
        let rem_total = self.suffix_max_total[class_idx + 1]
            .saturating_add(self.class_max_total[class_idx].saturating_mul(rem_in_class));
        if pool
            .iter()
            .fold(0i64, |sum, &v| sum.saturating_add(v))
            .saturating_add(rem_total)
            .saturating_add(self.unit_capacity)
            < self.demand.total_required()
        {
            return SearchOutcome::Infeasible;
        }
        for color in 0..6 {
            let rem_color = self.suffix_max_color[class_idx + 1][color]
                .saturating_add(self.class_max_color[class_idx][color].saturating_mul(rem_in_class));
            if pool[color]
                .saturating_add(rem_color)
                .saturating_add(self.unit_color_cap[color])
                < self.demand.fixed[color].saturating_add(self.demand.reserve[color])
            {
                return SearchOutcome::Infeasible;
            }
        }
        let modes = &class[within_idx];
        for (mode_idx, mode) in modes.iter().enumerate().skip(min_mode_idx) {
            chosen.push((*mode).clone());
            match self.visit(
                class_idx,
                within_idx + 1,
                mode_idx,
                plus(pool, mode.bundle),
                chosen,
                visited,
            ) {
                SearchOutcome::Found(leaf_pool) => return SearchOutcome::Found(leaf_pool),
                SearchOutcome::Exhausted => return SearchOutcome::Exhausted,
                SearchOutcome::Infeasible => {}
            }
            chosen.pop();
        }
        SearchOutcome::Infeasible
    }
}

fn unit_witness(
    mut pool: Pool,
    unit_groups: &[&FundingGroup],
    demand: SolverDemand,
) -> Option<Vec<FundingStep>> {
    let mut steps = Vec::new();
    for (index, group) in unit_groups.iter().enumerate() {
        if demand.satisfied_by(pool) {
            break;
        }
        let tail = &unit_groups[index + 1..];
        if free_payable_unit_only(pool, tail, demand) {
            continue;
        }
        let mode = group
            .modes
            .iter()
            .find(|mode| free_payable_unit_only(plus(pool, mode.bundle), tail, demand))?;
        pool = plus(pool, mode.bundle);
        steps.push(mode.clone());
    }
    demand.satisfied_by(pool).then_some(steps)
}

pub fn manual_prefix(
    start: Pool,
    groups: &[&FundingGroup],
    choices: &[ChoiceValue],
    legacy: bool,
) -> Result<(Pool, Vec<FundingStep>), Error> {
    manual_prefix_scoped(Funds::ordinary(start), groups, choices, legacy)
        .map(|(pool, steps)| (pool.total(), steps))
}

pub fn manual_prefix_scoped(
    start: Funds,
    groups: &[&FundingGroup],
    choices: &[ChoiceValue],
    legacy: bool,
) -> Result<(Funds, Vec<FundingStep>), Error> {
    let mut chosen = Vec::<FundingStep>::with_capacity(choices.len());
    let mut used = std::collections::BTreeSet::new();
    let mut pool = start;
    for choice in choices {
        let source = match choice {
            ChoiceValue::ManaSource { source, .. } if legacy => *source,
            ChoiceValue::ManaSourceMode { source, .. } if !legacy => *source,
            ChoiceValue::PaidManaSource { source, .. } if !legacy => *source,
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
        let invalid_step = |detail| {
            Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
                slot: Some(MANA_SOURCES.into()),
                source: Some(mode.source),
                ability: Some(mode.ability.clone()),
                controller: None,
            })
        };
        if !used.insert(source) {
            return Err(invalid_step("A physical source cannot fund the cost twice"));
        }
        pool = mode.after_scoped(pool).ok_or_else(|| {
            invalid_step("The chosen mana source input is unavailable at this step")
        })?;
        chosen.push(mode.clone());
    }
    Ok((pool, chosen))
}

pub fn remaining<'a>(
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
                    snow_gain: mode.snow_gain(),
                    price: mode.solver_price(),
                    life_loss: i64::from(mode.self_damage),
                    life_payment_only: 0,
                    consumed: false,
                    conditional: false,
                    flexibility_cost: SolverMode::default_flexibility_cost(gain, color_count),
                }
            })
            .collect();
        let snow = modes.iter().any(|mode| mode.snow_gain != [0; 6]);
        sources.push(SolverSource {
            id,
            ref_rank: index as u32,
            class_id: 0,
            snow,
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
        if !seen.insert(step.source_id) {
            return None;
        }
        let mode = groups
            .get(usize::from(step.source_id))?
            .modes
            .get(step.mode_index)?;
        if step.payment != mode.solver_price().map_or([0; 6], |(price, _)| price) {
            return None;
        }
        pool = mode.after(pool)?;
        result.push(mode.clone());
    }
    demand.satisfied_by(pool).then_some(result)
}

// Group equivalent payment effects, including per-lot requirements and Snow
// provenance. Each chosen action still retains its exact provider and rider refs.
type ModeTable = Vec<(
    Option<ManaColor>,
    Vec<(ManaBundle, Option<ManaSpendRestriction>, bool)>,
)>;

fn exact_ordered_outcome(
    start: Funds,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    scope: SpendScope,
    snow_required: i64,
) -> SearchOutcome<Vec<FundingStep>> {
    let mut by_table: BTreeMap<ModeTable, Vec<&FundingGroup>> = BTreeMap::new();
    for group in groups {
        let mut shape = group
            .modes
            .iter()
            .map(|mode| (mode.input, mode.output_lots().collect()))
            .collect::<Vec<_>>();
        shape.sort_unstable();
        by_table.entry(shape).or_default().push(group);
    }
    let mut classes: Vec<_> = by_table.into_values().collect();
    if snow_required > 0 {
        classes.sort_by_key(|groups| {
            !groups
                .iter()
                .any(|group| group.modes.iter().any(|mode| mode.snow_gain() != [0; 6]))
        });
    }
    let mut used = vec![0; classes.len()];
    let mut visited = HashSet::new();
    let mut witness = Vec::new();
    let mut visited_count = 0usize;
    match ordered_visit(
        start,
        demand,
        scope,
        snow_required,
        &classes,
        &mut used,
        &mut visited,
        &mut witness,
        &mut visited_count,
    ) {
        SearchOutcome::Found(()) => SearchOutcome::Found(witness),
        SearchOutcome::Infeasible => SearchOutcome::Infeasible,
        SearchOutcome::Exhausted => SearchOutcome::Exhausted,
    }
}

#[allow(clippy::too_many_arguments)]
fn ordered_visit(
    pool: Funds,
    demand: SolverDemand,
    scope: SpendScope,
    snow_required: i64,
    classes: &[Vec<&FundingGroup>],
    used: &mut [usize],
    visited: &mut HashSet<(Vec<usize>, Funds)>,
    witness: &mut Vec<FundingStep>,
    visited_count: &mut usize,
) -> SearchOutcome<()> {
    *visited_count += 1;
    if *visited_count > MAX_ORDERED_VISITS {
        return SearchOutcome::Exhausted;
    }
    if pool.satisfies_with_snow(scope, demand, snow_required) {
        return SearchOutcome::Found(());
    }
    // Gross positive outputs are an optimistic bound. Spending a price
    // first cannot improve the bound; legality always uses after().
    let mut upper = pool.total();
    let mut upper_snow = pool.snow_total();
    for (class, &used) in classes.iter().zip(used.iter()) {
        if let Some(group) = class.get(used) {
            let remaining_count = (class.len() - used) as i64;
            for (color, quantity) in upper.iter_mut().enumerate() {
                let max = group
                    .modes
                    .iter()
                    .map(|mode| mode.gross(color))
                    .max()
                    .unwrap_or(0);
                *quantity = quantity.saturating_add(max.saturating_mul(remaining_count));
            }
            if snow_required > 0 {
                for (color, quantity) in upper_snow.iter_mut().enumerate() {
                    let max_snow = group
                        .modes
                        .iter()
                        .map(|mode| mode.snow_gain()[color])
                        .max()
                        .unwrap_or(0);
                    *quantity = quantity.saturating_add(max_snow.saturating_mul(remaining_count));
                }
            }
        }
    }
    let upper_ok = if snow_required > 0 {
        demand.satisfied_by_with_snow(upper, upper_snow, snow_required)
    } else {
        demand.satisfied_by(upper)
    };
    if !upper_ok {
        return SearchOutcome::Infeasible;
    }
    if !visited.insert((used.to_vec(), pool)) {
        return SearchOutcome::Infeasible;
    }
    for (index, class) in classes.iter().enumerate() {
        let Some(group) = class.get(used[index]) else {
            continue;
        };
        for mode in &group.modes {
            let Some(next_pool) = mode.after_scoped(pool) else {
                continue;
            };
            used[index] += 1;
            witness.push(mode.clone());
            match ordered_visit(
                next_pool,
                demand,
                scope,
                snow_required,
                classes,
                used,
                visited,
                witness,
                visited_count,
            ) {
                SearchOutcome::Found(()) => return SearchOutcome::Found(()),
                SearchOutcome::Exhausted => return SearchOutcome::Exhausted,
                SearchOutcome::Infeasible => {}
            }
            witness.pop();
            used[index] -= 1;
        }
    }
    SearchOutcome::Infeasible
}

pub fn includes_eligible_restricted(groups: &[&FundingGroup], scope: SpendScope) -> bool {
    groups.iter().any(|group| group.modes.iter().any(|mode| {
        mode.output_lots().any(|(_, rule, _)| {
            rule.as_ref().is_some_and(|rule| scope.permits_restriction(rule))
        })
    }))
}

fn requires_scoped_search(
    pool: Funds,
    groups: &[&FundingGroup],
    scope: SpendScope,
    snow_required: i64,
) -> bool {
    pool.has_restricted()
        || scope.context().requires_snow
        || snow_required > 0
        || groups
            .iter()
            .any(|group| group.modes.iter().any(FundingStep::special_output))
}

fn finish_search(
    outcome: SearchOutcome<Vec<FundingStep>>,
    infeasible_detail: &str,
    exhausted_detail: &str,
) -> Result<Vec<FundingStep>, Error> {
    match outcome {
        SearchOutcome::Found(plan) => Ok(plan),
        SearchOutcome::Infeasible => Err(reject(infeasible_detail)),
        SearchOutcome::Exhausted => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            exhausted_detail,
        )),
    }
}

pub fn payable_scoped(
    pool: Funds,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    scope: SpendScope,
) -> bool {
    payable_scoped_with_snow(pool, groups, demand, scope, 0)
}

pub fn payable_scoped_with_snow(
    pool: Funds,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    scope: SpendScope,
    snow_required: i64,
) -> bool {
    if snow_required < 0 {
        return false;
    }
    if requires_scoped_search(pool, groups, scope, snow_required) {
        return matches!(
            exact_ordered_outcome(pool, groups, demand, scope, snow_required),
            SearchOutcome::Found(_)
        );
    }
    payable(pool.total(), groups, demand)
}

pub fn automatic_scoped(
    pool: Funds,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    scope: SpendScope,
    legacy: bool,
) -> Result<Vec<FundingStep>, Error> {
    automatic_scoped_with_snow(pool, groups, demand, scope, 0, legacy)
}

pub fn automatic_scoped_with_snow(
    pool: Funds,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    scope: SpendScope,
    snow_required: i64,
    legacy: bool,
) -> Result<Vec<FundingStep>, Error> {
    if snow_required < 0 {
        return Err(reject("Snow mana requirement cannot be negative"));
    }
    if requires_scoped_search(pool, groups, scope, snow_required) {
        return finish_search(
            exact_ordered_outcome(pool, groups, demand, scope, snow_required),
            "Not enough eligible ordered mana for this cost and reserve",
            "Ordered mana funding search exceeded its supported bound",
        );
    }
    automatic(pool.total(), groups, demand, legacy)
}

pub fn automatic(
    mut pool: Pool,
    groups: &[&FundingGroup],
    demand: SolverDemand,
    legacy: bool,
) -> Result<Vec<FundingStep>, Error> {
    if demand.satisfied_by(pool) {
        return Ok(Vec::new());
    }
    if !legacy
        && groups
            .iter()
            .any(|group| group.modes.iter().any(|mode| mode.input.is_some()))
    {
        if let Some(plan) = rated_plan(pool, groups, demand) {
            return Ok(plan);
        }
        return finish_search(
            exact_ordered_outcome(Funds::ordinary(pool), groups, demand, SpendScope::Other, 0),
            "Not enough ordered mana for this cost and reserve",
            "Ordered mana funding search exceeded its supported bound",
        );
    }
    match free_payable_outcome(pool, groups, demand) {
        SearchOutcome::Found(()) => {}
        SearchOutcome::Infeasible => {
            return Err(reject("Not enough mana for this cost and reserve"));
        }
        SearchOutcome::Exhausted => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Mana funding search exceeded its supported bound",
            ));
        }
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
    if has_multi_unit(groups) {
        return match unpriced_multi_unit_solve(pool, groups, demand, true) {
            SearchOutcome::Found(plan) => {
                let mut check_pool = pool;
                for step in &plan {
                    check_pool = plus(check_pool, step.bundle);
                }
                if !demand.satisfied_by(check_pool) {
                    return Err(Error::new(
                        ErrorCode::InvalidState,
                        "Funding feasibility did not yield a complete plan",
                    ));
                }
                Ok(plan)
            }
            SearchOutcome::Infeasible => Err(Error::new(
                ErrorCode::InvalidState,
                "Funding feasibility did not yield a legal step",
            )),
            SearchOutcome::Exhausted => Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Mana funding search exceeded its supported bound",
            )),
        };
    }
    let mut result = Vec::new();
    for (index, group) in groups.iter().enumerate() {
        if demand.satisfied_by(pool) {
            break;
        }
        let tail = &groups[index + 1..];
        if free_payable_unit_only(pool, tail, demand) {
            continue;
        }
        let Some(mode) = group
            .modes
            .iter()
            .find(|mode| free_payable_unit_only(plus(pool, mode.bundle), tail, demand))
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
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn restricted_auto_funding_uses_the_same_rule_as_explicit_lots() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn waterbend_selected_taps_cannot_fund_the_balance() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn color_totals_cannot_assign_two_modes_to_one_physical_source() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn exact_funding_and_reserve_find_the_unique_two_source_assignment() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn fixed_priced_sources_cannot_spend_unproduced_mana_or_a_reserved_seed() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn distinct_priced_sources_chain_in_order_but_never_duplicate_one_source() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn priced_subset_inputs_and_mutually_exclusive_multi_unit_bundles_are_exact() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn discover_chains_cr305_6_synthesized_intrinsic_mana_abilities_for_auto_funding() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn discover_fails_closed_for_multi_generic_priced_mana_abilities() {}
}

// Preserved verbatim from rules-runtime (requires full np-rules-native fixtures/runtime):
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use crate::game::actions::*;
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
                    input: None,
                    restriction: None,
                    bundle,
                    quoted_lots: None,
                    self_damage: 0,
                }
            })
            .collect();
        FundingGroup { source, modes }
    }

    #[test]
    fn restricted_auto_funding_uses_the_same_rule_as_explicit_lots() {
        let mut source = group(5, &[ManaColor::Green]);
        source.modes[0].restriction = Some(ManaSpendRestriction::AbilityAny);
        let demand = SolverDemand { fixed: [0, 0, 0, 0, 1, 0], generic: 0, reserve: [0; 6] };
        let activation = SpendScope::Context(crate::game::resources::SpendContext::activated_ability([]));
        for (scope, legal) in [(SpendScope::CreatureSpell, false), (activation, true)] {
            let start = Funds::ordinary([0; 6]).bind_scope(scope, [0; 6]).unwrap();
            assert_eq!(payable_scoped_with_snow(start, &[&source], demand, scope, 0), legal);
            assert_eq!(automatic_scoped_with_snow(start, &[&source], demand, scope, 0, false).is_ok(), legal);
        }
    }

    #[test]
    fn waterbend_selected_taps_cannot_fund_the_balance() {
        use crate::game::actions::payment::{PaymentWindow, Price, MANA_SOURCES, PAYMENT};
        use crate::game::artifacts::ManaCost;
        use crate::game::wire::{ChoiceInput, Selection};
        let groups = [group(1, &[ManaColor::Red]), group(2, &[ManaColor::Blue])];
        let price = Price::new(&ManaCost { generic: 2, colored: [0; 6] }, 0);
        let window = PaymentWindow::new([0; 6], price, &groups, None, false).unwrap()
            .with_waterbend(&[groups[0].source]).unwrap();
        let plan = window.plan(&Selection::default()).unwrap();
        assert_eq!(plan.steps.len(), 1);
        assert_eq!(plan.steps[0].source, groups[1].source);
        let manual = |index: usize| Selection { choices: vec![
            ChoiceInput { slot: PAYMENT.into(), values: vec![ChoiceValue::Option { id: "manual".into() }] },
            ChoiceInput { slot: MANA_SOURCES.into(), values: vec![groups[index].modes[0].choice(false)] },
        ] };
        assert!(window.plan(&manual(0)).is_err());
        assert!(window.plan(&manual(1)).is_ok());
        let blocked = PaymentWindow::new([0; 6], price, &groups, Some(groups[1].source), false).unwrap()
            .with_waterbend(&[groups[0].source]).unwrap();
        assert!(!blocked.payable());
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

#[cfg(test)]
mod priced_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::ObjectId;

    fn signet(id: u64) -> FundingGroup {
        let source = ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let modes = ManaColor::ALL
            .into_iter()
            .map(|input| FundingStep {
                source,
                ability: format!("priced:{id}"),
                mode: ManaModeId::Fixed,
                input: Some(input),
                restriction: None,
                bundle: [0, 1, 0, 0, 1, 0],
                quoted_lots: None,
                self_damage: 0,
            })
            .collect();
        FundingGroup { source, modes }
    }

    #[test]
    fn fixed_priced_sources_cannot_spend_unproduced_mana_or_a_reserved_seed() {
        let signet = signet(1);
        let requirement = SolverDemand {
            fixed: [0, 1, 0, 0, 1, 0],
            generic: 0,
            reserve: [0; 6],
        };
        assert!(!payable([0; 6], &[&signet], requirement));
        let seed = [0, 0, 0, 1, 0, 0];
        let fund = automatic(seed, &[&signet], requirement, false).unwrap();
        assert_eq!(fund.len(), 1);
        assert_eq!(fund[0].input, Some(ManaColor::Red));
        assert_eq!(fund[0].after(seed), Some([0, 1, 0, 0, 1, 0]));
        let reserve_seed = SolverDemand {
            reserve: seed,
            ..requirement
        };
        assert!(!payable(seed, &[&signet], reserve_seed));
    }

    #[test]
    fn distinct_priced_sources_chain_in_order_but_never_duplicate_one_source() {
        let first = signet(1);
        let second = signet(2);
        let by_input = |group: &FundingGroup, color| {
            group
                .modes
                .iter()
                .find(|mode| mode.input == Some(color))
                .unwrap()
                .choice(false)
        };
        let seed = [0, 0, 1, 0, 0, 0];
        let sources = [&first, &second];
        let steps = [
            by_input(&first, ManaColor::Black),
            by_input(&second, ManaColor::Green),
        ];
        let (pool, actual) = manual_prefix(seed, &sources, &steps, false).unwrap();
        assert_eq!(actual.len(), 2);
        assert_eq!(pool, [0, 2, 0, 0, 1, 0]);
        assert!(
            manual_prefix(
                seed,
                &sources,
                &steps.into_iter().rev().collect::<Vec<_>>(),
                false
            )
            .is_err()
        );
        let duplicate = [
            by_input(&first, ManaColor::Black),
            by_input(&first, ManaColor::Green),
        ];
        assert!(manual_prefix(seed, &sources, &duplicate, false).is_err());
    }

    #[test]
    fn priced_subset_inputs_and_mutually_exclusive_multi_unit_bundles_are_exact() {
        let source = ObjectRef {
            id: ObjectId(9),
            incarnation: 1,
        };
        // Only a 2-color subset of ManaColor::ALL as generic inputs.
        let subset_priced = FundingGroup {
            source,
            modes: [ManaColor::Red, ManaColor::Green]
                .into_iter()
                .map(|input| FundingStep {
                    source,
                    ability: "subset:9".into(),
                    mode: ManaModeId::Fixed,
                    input: Some(input),
                    restriction: None,
                    bundle: [1, 0, 0, 1, 0, 0],
                    quoted_lots: None,
                    self_damage: 0,
                })
                .collect(),
        };
        let demand = SolverDemand {
            fixed: [1, 0, 0, 1, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        assert!(!payable([0, 1, 0, 0, 0, 0], &[&subset_priced], demand));
        assert!(payable([0, 0, 0, 1, 0, 0], &[&subset_priced], demand));

        // Mutually exclusive multi-unit bundles ({U}{U} vs {R}{R}).
        let multi_source = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let multi = FundingGroup {
            source: multi_source,
            modes: vec![
                FundingStep {
                    source: multi_source,
                    ability: "multi:10".into(),
                    mode: ManaModeId::Color(ManaColor::Blue),
                    input: None,
                    restriction: None,
                    bundle: [0, 2, 0, 0, 0, 0],
                    quoted_lots: None,
                    self_damage: 0,
                },
                FundingStep {
                    source: multi_source,
                    ability: "multi:10".into(),
                    mode: ManaModeId::Color(ManaColor::Red),
                    input: None,
                    restriction: None,
                    bundle: [0, 0, 0, 2, 0, 0],
                    quoted_lots: None,
                    self_damage: 0,
                },
            ],
        };
        let blue_two = SolverDemand {
            fixed: [0, 2, 0, 0, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let split = SolverDemand {
            fixed: [0, 1, 0, 1, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        assert!(payable([0; 6], &[&multi], blue_two));
        assert!(!payable([0; 6], &[&multi], split));
        let steps = automatic([0; 6], &[&multi], blue_two, false).unwrap();
        assert_eq!(steps.len(), 1);
        assert_eq!(steps[0].bundle, [0, 2, 0, 0, 0, 0]);
        assert!(automatic([0; 6], &[&multi], split, false).is_err());

        assert_eq!(
            upper_pool([i64::from(u32::MAX), 1, 0, 0, 0, 0], &[&multi])
                .unwrap()
                .len(),
            6
        );
        assert_eq!(
            upper_pool([i64::from(u32::MAX) + 1, 0, 0, 0, 0, 0], &[&multi])
                .unwrap_err()
                .code,
            ErrorCode::UnsupportedCapability,
        );
    }
}

#[cfg(test)]
mod intrinsic_discovery_tests {
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn discover_chains_cr305_6_synthesized_intrinsic_mana_abilities_for_auto_funding() {}
    #[test]
    #[ignore = "requires full np-rules-native"]
    fn discover_fails_closed_for_multi_generic_priced_mana_abilities() {}
}

// Preserved verbatim from rules-runtime (requires full np-rules-native fixtures/runtime):
#[cfg(any())]
mod intrinsic_discovery_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use crate::game::actions::*;
    use crate::game::artifacts::continuous::AttachedFormChange;
    use crate::game::artifacts::entry::BasicLandType;
    use crate::game::artifacts::{
        ActivationAccess, ActivationCost, ActivationRequirements, ActivationSpec, ActivationTiming,
        CardDefinition, CardProvenance, CardType, ContinuousModifier, ControllerRelation, ManaCost,
        ManaOutput, ObjectPredicate, QualifiedContinuousModifier, RecipientBinding,
        fixture_ability, fixture_catalog, fixture_catalog_v6,
    };
    use crate::game::layers::Modifier;
    use crate::game::state::{FixtureCard, GameConfig, ObjectKind};

    fn prov() -> CardProvenance {
        CardProvenance {
            oracle_source_hash: "a".repeat(64),
            rulings_source_hash: "b".repeat(64),
            card_program_fingerprint: "c".repeat(64),
            commander_legal: true,
        }
    }

    fn desert_def(id: &str) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Desert Wastes".into(),
            card_types: vec![CardType::Land],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: vec!["desert".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: Vec::new(),
            colors: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([
                            0, 0, 0, 0, 0, 1,
                        ])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: prov(),
            saga_final_chapter: None,
        }
    }

    #[test]
    fn discover_chains_cr305_6_synthesized_intrinsic_mana_abilities_for_auto_funding() {
        let omen_id = "95000000-0000-0000-0000-000000000001";
        let desert_id = "95000000-0000-0000-0000-000000000002";

        let omen = CardDefinition {
            id: omen_id.into(),
            name: "Dryad Omen".into(),
            card_types: vec![CardType::Enchantment],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: vec![ManaColor::Green],
            colors: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{omen_id}:fixture:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{omen_id}:static:front:n1"),
                    AbilityKind::QualifiedContinuous {
                        modifier: QualifiedContinuousModifier {
                            control_change: None,
                            base: ContinuousModifier {
                                recipients: RecipientBinding::Battlefield {
                                    predicate: ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        controller: ControllerRelation::ContextController,
                                        types_all: vec![CardType::Land],
                                        ..ObjectPredicate::default()
                                    },
                                },
                                modifier: Modifier {
                                    granted_abilities: Vec::new(),
                                    power: 0,
                                    toughness: 0,
                                    keywords: Vec::new(),
                                    remove_keywords: Vec::new(),
                                    protection: Vec::new(),
                                },
                            },
                            condition: None,
                            quantity: None,
                            exclude_recipient_from_quantity: false,
                            recipient_quantity: None,
                            protection: Vec::new(),
                            declaration_rules: Vec::new(),
                            form: None,
                            form_changes: vec![AttachedFormChange::AddBasicLandTypes {
                                basic_types: vec![
                                    BasicLandType::Plains,
                                    BasicLandType::Island,
                                    BasicLandType::Swamp,
                                    BasicLandType::Mountain,
                                    BasicLandType::Forest,
                                ],
                            }],
                            hexproof_from: Vec::new(),
                            hexproof_from_qualities: Vec::new(),
                            granted_abilities: Vec::new(),
                            all_creature_types: false,
                            leveler_bands: None,
                            station_symbols: None,
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };

        let desert = desert_def(desert_id);
        let v6 = fixture_catalog_v6(vec![omen, desert.clone()]).expect("v6 catalog");
        let v3 = fixture_catalog(vec![desert]).expect("v3 catalog");

        let mut state = State::empty(
            "funding-cr305-6".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("A".into(), 40), ("B".into(), 40)],
        )
        .expect("empty state");
        let land_ref = state
            .insert_card(
                FixtureCard {
                    definition: desert_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert land");
        state
            .insert_card(
                FixtureCard {
                    definition: omen_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert omen");

        let player = state.player(SeatId(0)).expect("seat 0");
        let groups = discover(&state, &v6, player).expect("discover v6");
        assert_eq!(groups.len(), 1);
        assert_eq!(groups[0].source, land_ref);
        assert_eq!(groups[0].modes.len(), 6);

        let refs: Vec<&FundingGroup> = groups.iter().collect();
        let need_blue = SolverDemand {
            fixed: [0, 1, 0, 0, 0, 0],
            generic: 0,
            reserve: [0; 6],
        };
        let plan = automatic([0; 6], &refs, need_blue, false).expect("auto-fund blue");
        assert_eq!(plan.len(), 1);
        assert_eq!(plan[0].source, land_ref);
        assert_eq!(plan[0].bundle, [0, 1, 0, 0, 0, 0]);

        // Schema v3 catalog only supports desert without Dryad Omen (only printed {C} remains).
        let mut state_v3 = State::empty(
            "funding-cr305-6-v3".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("A".into(), 40), ("B".into(), 40)],
        )
        .expect("empty v3 state");
        let land_ref_v3 = state_v3
            .insert_card(
                FixtureCard {
                    definition: desert_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert v3 land");
        let player_v3 = state_v3.player(SeatId(0)).expect("seat 0 v3");
        let groups_v3 = discover(&state_v3, &v3, player_v3).expect("discover v3");
        assert_eq!(groups_v3.len(), 1);
        assert_eq!(groups_v3[0].source, land_ref_v3);
        assert_eq!(groups_v3[0].modes.len(), 1);
        assert_eq!(groups_v3[0].modes[0].bundle, [0, 0, 0, 0, 0, 1]);
    }

    #[test]
    fn discover_fails_closed_for_multi_generic_priced_mana_abilities() {
        let kaleidostone_id = "95000000-0000-0000-0000-000000000003";
        let kaleidostone = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: kaleidostone_id.into(),
            name: "Kaleidostone".into(),
            card_types: vec![CardType::Artifact],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            color_identity: Vec::new(),
            colors: Vec::new(),
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{kaleidostone_id}:fixture:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{kaleidostone_id}:mana"),
                    AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 5,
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
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([
                                1, 1, 1, 1, 1, 0,
                            ])),
                            spend_restriction: None,
                            requirements: ActivationRequirements::default(),
                        },
                    },
                    Vec::new(),
                    Vec::new(),
                ),
            ],
            source: prov(),
            saga_final_chapter: None,
        };
        let v6 = fixture_catalog_v6(vec![kaleidostone]).expect("v6 catalog");
        let mut state = State::empty(
            "funding-kaleidostone-fail-closed".into(),
            1,
            SeatId(0),
            GameConfig::default(),
            [("A".into(), 40), ("B".into(), 40)],
        )
        .expect("empty state");
        state
            .insert_card(
                FixtureCard {
                    definition: kaleidostone_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .expect("insert kaleidostone");
        let player = state.player(SeatId(0)).expect("seat 0");
        assert!(discover(&state, &v6, player).expect("discover").is_empty());
    }
}
