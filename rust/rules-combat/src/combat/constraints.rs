//! Finite typed declaration constraints reused by attack and block authority.

use crate::game::state::ObjectRef;
use crate::game::wire::{Error, ErrorCode};
use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub struct Edge<A> {
    pub source: ObjectRef,
    pub opponent: A,
}

/// A distinct authored requirement is satisfied by any one of its exact
/// applicable edges. Overlapping authored requirements remain independent.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Requirement<A: Ord> {
    pub acceptable: BTreeSet<Edge<A>>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Restriction<A> {
    MinimumWhenUsed { opponent: A, minimum: u16 },
    Maximum { opponent: A, maximum: u16 },
    RequiresAnother { source: ObjectRef },
    /// Distinct declared creatures, independent of how many edges each selects.
    /// A named participant activates the bounds only if it is declared.
    Participants { source: Option<ObjectRef>, minimum: usize, maximum: usize },
}

/// The domain is already restricted by exact actors, current layers, and
/// still payable issued costs. Costed options contribute to the comparison
/// only on the separately authorized elected prefix.
pub struct DeclarationProblem<A: Copy + Ord> {
    pub edges: BTreeSet<Edge<A>>,
    pub capacities: BTreeMap<ObjectRef, u16>,
    pub costed: BTreeSet<Edge<A>>,
    pub restrictions: Vec<Restriction<A>>,
    pub requirements: Vec<Requirement<A>>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct OptimalDeclaration<A: Ord> {
    pub satisfied: usize,
    pub example: BTreeSet<Edge<A>>,
    pub possible_edges: BTreeSet<Edge<A>>,
    pub mandatory_participants: BTreeSet<ObjectRef>,
}

impl<A: Copy + Ord> DeclarationProblem<A> {
    pub fn validate_selection(
        &self,
        declared: &BTreeSet<Edge<A>>,
        authorized_paid: &BTreeSet<Edge<A>>,
    ) -> Result<(), Error> {
        if !declared.is_subset(&self.edges)
            || declared
                .intersection(&self.costed)
                .any(|edge| !authorized_paid.contains(edge))
            || !self.restrictions_hold(declared)
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Declaration violates its current constraints or payment",
            ));
        }
        if self.requirements.is_empty() {
            return Ok(());
        }
        let elected: BTreeSet<_> = declared.intersection(&self.costed).copied().collect();
        if self.score(declared) != self.optimum(&elected)?.satisfied {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Declaration does not satisfy the greatest attainable number of requirements",
            ));
        }
        Ok(())
    }

    pub fn optimum(
        &self,
        elected_costs: &BTreeSet<Edge<A>>,
    ) -> Result<OptimalDeclaration<A>, Error> {
        let mut choices = BTreeMap::<ObjectRef, Vec<Edge<A>>>::new();
        for edge in &self.edges {
            if !self.costed.contains(edge) || elected_costs.contains(edge) {
                choices.entry(edge.source).or_default().push(*edge);
            }
        }
        let mut min_opp = BTreeMap::<A, usize>::new();
        let mut max_opp = BTreeMap::<A, usize>::new();
        let mut requires_another = BTreeSet::<ObjectRef>::new();
        let mut coupled_counts = false;
        for rule in &self.restrictions {
            match *rule {
                Restriction::MinimumWhenUsed { opponent, minimum } => {
                    let entry = min_opp.entry(opponent).or_default();
                    *entry = (*entry).max(usize::from(minimum));
                }
                Restriction::Maximum { opponent, maximum } => {
                    let entry = max_opp.entry(opponent).or_insert(usize::MAX);
                    *entry = (*entry).min(usize::from(maximum));
                }
                Restriction::Participants { .. } => coupled_counts = true,
                Restriction::RequiresAnother { source } => {
                    requires_another.insert(source);
                }
            }
        }

        // Fixed-point unit propagation removes edges and sources that can
        // never belong to any legal declaration.
        let mut domains: Vec<(ObjectRef, Vec<Edge<A>>)> = choices.into_iter().collect();
        loop {
            let mut changed = false;
            let max_possible = self.max_possible_by_opponent(&domains);
            for (_, opts) in &mut domains {
                let before = opts.len();
                opts.retain(|edge| {
                    let max = max_opp.get(&edge.opponent).copied().unwrap_or(usize::MAX);
                    let min = min_opp.get(&edge.opponent).copied().unwrap_or(0);
                    let avail = max_possible.get(&edge.opponent).copied().unwrap_or(0);
                    max > 0 && min <= max && avail >= min
                });
                if opts.len() != before {
                    changed = true;
                }
            }
            let before_sources = domains.len();
            domains.retain(|(source, opts)| self.capacity(*source) > 0 && !opts.is_empty());
            if domains.len() != before_sources {
                changed = true;
            }
            if domains.len() <= 1 {
                let before_sources = domains.len();
                domains.retain(|(source, _)| !requires_another.contains(source));
                if domains.len() != before_sources {
                    changed = true;
                }
            }
            if !changed {
                break;
            }
        }

        let surviving_edges: BTreeSet<Edge<A>> = domains
            .iter()
            .flat_map(|(_, opts)| opts.iter().copied())
            .collect();
        let active_requirements: Vec<usize> = self
            .requirements
            .iter()
            .enumerate()
            .filter_map(|(idx, req)| (!req.acceptable.is_disjoint(&surviving_edges)).then_some(idx))
            .collect();
        // With only participant counts, all surviving aims for one source are
        // interchangeable. A source can join a declaration of size n exactly
        // when it permits n and at least n distinct sources permit that size.
        if coupled_counts && active_requirements.is_empty()
            && self.restrictions.iter().all(|rule| matches!(rule,
                Restriction::Participants { source: Some(_), .. }
                | Restriction::Participants { source: None, minimum: 0, .. }
                | Restriction::RequiresAnother { .. }))
        {
            let mut bounds: BTreeMap<_, _> = domains.iter()
                .map(|(source, _)| {
                    let min = if requires_another.contains(source) { 2 } else { 1 };
                    (*source, (min, domains.len()))
                }).collect();
            let mut cap = domains.len();
            for rule in &self.restrictions {
                if let Restriction::Participants { source, minimum, maximum } = *rule {
                    if let Some(id) = source {
                        if let Some((lo, hi)) = bounds.get_mut(&id) {
                            *lo = (*lo).max(minimum);
                            *hi = (*hi).min(maximum);
                        }
                    } else {
                        cap = cap.min(maximum);
                    }
                }
            }
            let mut possible = BTreeSet::new();
            for n in 1..=cap {
                let eligible = || bounds.iter().filter_map(|(&id, &(lo, hi))| {
                    (lo <= n && n <= hi).then_some(id)
                });
                if eligible().take(n).count() == n {
                    possible.extend(eligible());
                    if possible.len() == bounds.len() {
                        break;
                    }
                }
            }
            return Ok(OptimalDeclaration {
                satisfied: 0,
                example: BTreeSet::new(),
                possible_edges: surviving_edges.into_iter()
                    .filter(|edge| possible.contains(&edge.source))
                    .collect(),
                mandatory_participants: BTreeSet::new(),
            });
        }
        // With no duties or lower bounds, any single edge witnesses its own
        // feasibility. Avoid enumerating every optional subset on wide boards.
        if coupled_counts && active_requirements.is_empty()
            && self.restrictions.iter().all(|rule| matches!(rule,
                Restriction::Participants { minimum: 0, .. } | Restriction::Maximum { .. }))
        {
            return Ok(OptimalDeclaration {
                satisfied: 0,
                example: BTreeSet::new(),
                possible_edges: surviving_edges.into_iter()
                    .filter(|edge| self.restrictions_hold(&BTreeSet::from([*edge])))
                    .collect(),
                mandatory_participants: BTreeSet::new(),
            });
        }
        let req_edges: BTreeSet<Edge<A>> = active_requirements
            .iter()
            .flat_map(|&idx| self.requirements[idx].acceptable.iter().copied())
            .collect();
        let max_possible = self.max_possible_by_opponent(&domains);
        let any_requires_another = domains
            .iter()
            .any(|(source, _)| requires_another.contains(source));

        // When no surviving source requires another participant, sources whose
        // edges touch no active requirement and no active restriction can be
        // decoupled cleanly: their empty choice is optimal for `satisfied` and
        // `mandatory_participants`, while all of their edges remain in
        // `possible_edges`.
        let mut coupled = Vec::new();
        let mut decoupled_edges = BTreeSet::new();
        for (source, opts) in domains {
            let is_decoupled = !coupled_counts && !any_requires_another
                && opts.iter().all(|edge| {
                    !req_edges.contains(edge)
                        && min_opp.get(&edge.opponent).copied().unwrap_or(0) == 0
                        && max_opp.get(&edge.opponent).copied().unwrap_or(usize::MAX)
                            >= max_possible.get(&edge.opponent).copied().unwrap_or(0)
                });
            if is_decoupled {
                decoupled_edges.extend(opts);
            } else {
                coupled.push((source, opts));
            }
        }

        if coupled.is_empty() {
            return Ok(OptimalDeclaration {
                satisfied: 0,
                example: BTreeSet::new(),
                possible_edges: decoupled_edges,
                mandatory_participants: BTreeSet::new(),
            });
        }

        // Branch on the most constrained and requirement-dense sources first so
        // the incumbent score tightens immediately.
        coupled.sort_by_key(|(source, opts)| {
            let req_touch = active_requirements
                .iter()
                .filter(|&&idx| {
                    opts.iter()
                        .any(|edge| self.requirements[idx].acceptable.contains(edge))
                })
                .count();
            (!requires_another.contains(source), Reverse(req_touch), opts.len(), *source)
        });

        let mut opp_ids = BTreeMap::<A, usize>::new();
        let mut opp_min = Vec::new();
        let mut opp_max = Vec::new();
        let mut edge_opp = Vec::with_capacity(coupled.len());
        let mut edge_reqs = Vec::with_capacity(coupled.len());
        let mut req_max_source = vec![0usize; active_requirements.len()];
        for (source_idx, (_, opts)) in coupled.iter().enumerate() {
            let mut src_opps = Vec::with_capacity(opts.len());
            let mut src_reqs = Vec::with_capacity(opts.len());
            for edge in opts {
                let opp_idx = match opp_ids.get(&edge.opponent).copied() {
                    Some(existing) => existing,
                    None => {
                        let id = opp_min.len();
                        opp_ids.insert(edge.opponent, id);
                        opp_min.push(min_opp.get(&edge.opponent).copied().unwrap_or(0));
                        opp_max.push(max_opp.get(&edge.opponent).copied().unwrap_or(usize::MAX));
                        id
                    }
                };
                src_opps.push(opp_idx);
                let reqs: Vec<usize> = active_requirements
                    .iter()
                    .enumerate()
                    .filter_map(|(pos, &req_idx)| {
                        if self.requirements[req_idx].acceptable.contains(edge) {
                            req_max_source[pos] = req_max_source[pos].max(source_idx);
                            Some(pos)
                        } else {
                            None
                        }
                    })
                    .collect();
                src_reqs.push(reqs);
            }
            edge_opp.push(src_opps);
            edge_reqs.push(src_reqs);
        }

        let num_opps = opp_min.len();
        let mut suffix_opp_cap = vec![vec![0usize; num_opps]; coupled.len() + 1];
        for source_idx in (0..coupled.len()).rev() {
            let (source, _) = &coupled[source_idx];
            let cap = self.capacity(*source);
            let mut counts = vec![0usize; num_opps];
            for &opp_idx in &edge_opp[source_idx] {
                counts[opp_idx] += 1;
            }
            for opp_idx in 0..num_opps {
                suffix_opp_cap[source_idx][opp_idx] =
                    suffix_opp_cap[source_idx + 1][opp_idx] + counts[opp_idx].min(cap);
            }
        }

        let mut search = Search {
            problem: self,
            domains: &coupled,
            opp_min: &opp_min,
            opp_max: &opp_max,
            edge_opp: &edge_opp,
            edge_reqs: &edge_reqs,
            req_max_source: &req_max_source,
            suffix_opp_cap: &suffix_opp_cap,
            dest_count: vec![0usize; num_opps],
            committed_opps: 0,
            req_sat: vec![0usize; active_requirements.len()],
            current_score: 0,
            optimum: None,
            visited: 0,
        };
        search.visit(0, 0, 0, &mut BTreeSet::new())?;
        let mut best = search.optimum.ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "No declaration satisfies its mandatory constraints",
            )
        })?;
        best.possible_edges.extend(decoupled_edges);
        Ok(best)
    }

    fn max_possible_by_opponent(
        &self,
        domains: &[(ObjectRef, Vec<Edge<A>>)],
    ) -> BTreeMap<A, usize> {
        let mut max_possible = BTreeMap::<A, usize>::new();
        for (source, opts) in domains {
            let cap = self.capacity(*source);
            if cap == 0 {
                continue;
            }
            let mut per_source = BTreeMap::<A, usize>::new();
            for edge in opts {
                *per_source.entry(edge.opponent).or_default() += 1;
            }
            for (opp, count) in per_source {
                *max_possible.entry(opp).or_default() += count.min(cap);
            }
        }
        max_possible
    }

    fn capacity(&self, source: ObjectRef) -> usize {
        usize::from(self.capacities.get(&source).copied().unwrap_or(1))
    }

    fn score(&self, declared: &BTreeSet<Edge<A>>) -> usize {
        self.requirements
            .iter()
            .filter(|row| !row.acceptable.is_disjoint(declared))
            .count()
    }

    fn restrictions_hold(&self, declared: &BTreeSet<Edge<A>>) -> bool {
        let mut source_count = BTreeMap::<ObjectRef, usize>::new();
        let mut destination_count = BTreeMap::<A, usize>::new();
        for edge in declared {
            *source_count.entry(edge.source).or_default() += 1;
            *destination_count.entry(edge.opponent).or_default() += 1;
        }
        source_count
            .iter()
            .all(|(source, count)| *count <= self.capacity(*source))
            && self.restrictions.iter().all(|rule| match *rule {
                Restriction::MinimumWhenUsed { opponent, minimum } => destination_count
                    .get(&opponent)
                    .is_none_or(|count| *count >= usize::from(minimum)),
                Restriction::Maximum { opponent, maximum } => destination_count
                    .get(&opponent)
                    .is_none_or(|count| *count <= usize::from(maximum)),
                Restriction::RequiresAnother { source } => {
                    !source_count.contains_key(&source) || source_count.len() >= 2
                }
                Restriction::Participants { source, minimum, maximum } => {
                    source.is_some_and(|id| !source_count.contains_key(&id))
                        || (minimum..=maximum).contains(&source_count.len())
                }
            })
    }
}

struct Search<'a, A: Copy + Ord> {
    problem: &'a DeclarationProblem<A>,
    domains: &'a [(ObjectRef, Vec<Edge<A>>)],
    opp_min: &'a [usize],
    opp_max: &'a [usize],
    edge_opp: &'a [Vec<usize>],
    edge_reqs: &'a [Vec<Vec<usize>>],
    req_max_source: &'a [usize],
    suffix_opp_cap: &'a [Vec<usize>],
    dest_count: Vec<usize>,
    committed_opps: usize,
    req_sat: Vec<usize>,
    current_score: usize,
    optimum: Option<OptimalDeclaration<A>>,
    visited: usize,
}

impl<A: Copy + Ord> Search<'_, A> {
    fn visit(
        &mut self,
        source_index: usize,
        next: usize,
        count: usize,
        current: &mut BTreeSet<Edge<A>>,
    ) -> Result<(), Error> {
        self.visited += 1;
        if self.visited > 200_000 {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "The exact declaration requirement search exceeded its supported bound",
            ));
        }
        let domains = self.domains;
        let Some((source, options)) = domains.get(source_index) else {
            if self.problem.restrictions_hold(current) {
                self.record(current);
            }
            return Ok(());
        };
        // A maximum, once exceeded, cannot be repaired by assigning more edges.
        if self.problem.restrictions.iter().any(|rule| {
            let Restriction::Participants { source, maximum, .. } = rule else {
                return false;
            };
            current.len() > *maximum
                && source.is_none_or(|id| current.iter().any(|e| e.source == id))
                && current.iter().map(|e| e.source).collect::<BTreeSet<_>>().len() > *maximum
        }) {
            return Ok(());
        }
        let limit = self.problem.capacity(*source);
        let remaining_slots = limit - count;

        // Unit propagation / forced-assignment pruning for any opponent with an
        // active MinimumWhenUsed obligation that is not yet met.
        let mut can_skip = true;
        let mut only_forced = false;
        let mut forced_opps = Vec::new();
        if self.committed_opps > 0 {
            let mut total_must_here = 0usize;
            for opp_idx in 0..self.opp_min.len() {
                let min = self.opp_min[opp_idx];
                let current_dest = self.dest_count[opp_idx];
                if current_dest == 0 || current_dest >= min {
                    continue;
                }
                let need = min - current_dest;
                let after = self.suffix_opp_cap[source_index + 1][opp_idx];
                let here = options
                    .iter()
                    .enumerate()
                    .skip(next)
                    .filter(|(idx, _)| self.edge_opp[source_index][*idx] == opp_idx)
                    .count();
                if here.min(remaining_slots) + after < need {
                    return Ok(());
                }
                if after < need {
                    total_must_here += need - after;
                    forced_opps.push(opp_idx);
                }
            }
            if total_must_here > remaining_slots {
                return Ok(());
            }
            can_skip = total_must_here == 0;
            only_forced = total_must_here > 0 && total_must_here == remaining_slots;
        }

        // Strict upper-bound pruning preserves all optimal ties for
        // `possible_edges` and `mandatory_participants`.
        if let Some(best) = &self.optimum {
            let mut potential = 0usize;
            for (req_pos, &max_src) in self.req_max_source.iter().enumerate() {
                if self.req_sat[req_pos] > 0 {
                    continue;
                }
                if max_src > source_index {
                    potential += 1;
                } else if max_src == source_index && remaining_slots > 0 {
                    let still_possible = (next..options.len()).any(|idx| {
                        let opp_idx = self.edge_opp[source_index][idx];
                        self.dest_count[opp_idx] < self.opp_max[opp_idx]
                            && self.edge_reqs[source_index][idx].contains(&req_pos)
                    });
                    if still_possible {
                        potential += 1;
                    }
                }
            }
            if self.current_score + potential < best.satisfied {
                return Ok(());
            }
        }

        if can_skip {
            self.visit(source_index + 1, 0, 0, current)?;
        }
        if remaining_slots > 0 {
            for (index, edge) in options.iter().copied().enumerate().skip(next) {
                let opp_idx = self.edge_opp[source_index][index];
                if self.dest_count[opp_idx] >= self.opp_max[opp_idx] {
                    continue;
                }
                if only_forced && !forced_opps.contains(&opp_idx) {
                    continue;
                }
                current.insert(edge);
                self.push_edge(source_index, index, opp_idx);
                if count + 1 == limit {
                    self.visit(source_index + 1, 0, 0, current)?;
                } else {
                    self.visit(source_index, index + 1, count + 1, current)?;
                }
                self.pop_edge(source_index, index, opp_idx);
                current.remove(&edge);
            }
        }
        Ok(())
    }

    fn push_edge(&mut self, source_index: usize, opt_index: usize, opp_idx: usize) {
        let min = self.opp_min[opp_idx];
        let prev = self.dest_count[opp_idx];
        let next = prev + 1;
        self.dest_count[opp_idx] = next;
        let was_committed = prev > 0 && prev < min;
        let is_committed = next > 0 && next < min;
        if is_committed && !was_committed {
            self.committed_opps += 1;
        } else if was_committed && !is_committed {
            self.committed_opps -= 1;
        }
        for &req_pos in &self.edge_reqs[source_index][opt_index] {
            if self.req_sat[req_pos] == 0 {
                self.current_score += 1;
            }
            self.req_sat[req_pos] += 1;
        }
    }

    fn pop_edge(&mut self, source_index: usize, opt_index: usize, opp_idx: usize) {
        let min = self.opp_min[opp_idx];
        let prev = self.dest_count[opp_idx];
        let next = prev - 1;
        self.dest_count[opp_idx] = next;
        let was_committed = prev > 0 && prev < min;
        let is_committed = next > 0 && next < min;
        if is_committed && !was_committed {
            self.committed_opps += 1;
        } else if was_committed && !is_committed {
            self.committed_opps -= 1;
        }
        for &req_pos in &self.edge_reqs[source_index][opt_index] {
            self.req_sat[req_pos] -= 1;
            if self.req_sat[req_pos] == 0 {
                self.current_score -= 1;
            }
        }
    }

    fn record(&mut self, current: &BTreeSet<Edge<A>>) {
        let score = self.current_score;
        let participants: BTreeSet<_> = current.iter().map(|edge| edge.source).collect();
        match &mut self.optimum {
            Some(best) if score < best.satisfied => {}
            Some(best) if score == best.satisfied => {
                best.possible_edges.extend(current.iter().copied());
                best.mandatory_participants
                    .retain(|source| participants.contains(source));
            }
            _ => {
                self.optimum = Some(OptimalDeclaration {
                    satisfied: score,
                    example: current.clone(),
                    possible_edges: current.clone(),
                    mandatory_participants: participants,
                })
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::{ObjectId, SeatId};

    fn exact(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    #[test]
    fn wide_participant_bounds_preserve_all_feasible_aims() {
        let edges: BTreeSet<_> = (1..=12).flat_map(|id| {
            (1..=3).map(move |seat| Edge { source: exact(id), opponent: SeatId(seat) })
        }).collect();
        let mut problem = DeclarationProblem {
            edges: edges.clone(),
            capacities: BTreeMap::new(),
            costed: BTreeSet::new(),
            restrictions: vec![
                Restriction::Participants { source: Some(exact(1)), minimum: 3, maximum: usize::MAX },
                Restriction::Participants { source: Some(exact(2)), minimum: 0, maximum: 1 },
                Restriction::RequiresAnother { source: exact(3) },
            ],
            requirements: vec![],
        };
        let none = BTreeSet::new();
        assert_eq!(problem.optimum(&none).unwrap().possible_edges, edges);
        problem.restrictions.push(Restriction::Participants { source: None, minimum: 0, maximum: 2 });
        let best = problem.optimum(&none).unwrap();
        assert!(best.mandatory_participants.is_empty());
        assert_eq!(best.possible_edges, edges.into_iter().filter(|e| e.source != exact(1)).collect());
        problem.restrictions.push(Restriction::Participants { source: None, minimum: 0, maximum: 0 });
        assert!(problem.optimum(&none).unwrap().possible_edges.is_empty());
    }

    #[test]
    fn participant_bounds_count_distinct_sources_and_optimize_conflicting_duties() {
        let first = Edge { source: exact(1), opponent: SeatId(1) };
        let extra = Edge { source: exact(1), opponent: SeatId(2) };
        let second = Edge { source: exact(2), opponent: SeatId(1) };
        let third = Edge { source: exact(3), opponent: SeatId(2) };
        let mut problem = DeclarationProblem {
            edges: BTreeSet::from([first, extra, second, third]),
            capacities: BTreeMap::from([(exact(1), 2)]),
            costed: BTreeSet::new(),
            restrictions: vec![Restriction::Participants { source: None, minimum: 0, maximum: 1 }],
            requirements: vec![],
        };
        let empty = BTreeSet::new();
        assert!(problem.validate_selection(&BTreeSet::from([first, extra]), &empty).is_ok());
        assert!(problem.validate_selection(&BTreeSet::from([first, third]), &empty).is_err());
        problem.restrictions = vec![Restriction::Participants {
            source: Some(exact(1)), minimum: 3, maximum: usize::MAX,
        }];
        assert!(problem.validate_selection(&BTreeSet::from([first, extra, second]), &empty).is_err());
        assert!(problem.validate_selection(&BTreeSet::from([first, second, third]), &empty).is_ok());
        assert!(problem.validate_selection(&BTreeSet::from([second]), &empty).is_ok());
        problem.restrictions = vec![Restriction::Participants {
            source: Some(exact(1)), minimum: 0, maximum: 1,
        }];
        problem.requirements = [first, second, third].into_iter()
            .map(|edge| Requirement { acceptable: BTreeSet::from([edge]) }).collect();
        let optimum = problem.optimum(&empty).unwrap();
        assert_eq!(optimum.satisfied, 2);
        assert_eq!(optimum.possible_edges, BTreeSet::from([second, third]));
        assert!(problem.validate_selection(&BTreeSet::from([first]), &empty).is_err());
    }

    #[test]
    fn mandatory_block_cannot_override_menace_and_paid_options_are_not_required() {
        let first = Edge {
            source: exact(1),
            opponent: SeatId(4),
        };
        let second = Edge {
            source: exact(2),
            opponent: SeatId(4),
        };
        let problem = DeclarationProblem {
            edges: BTreeSet::from([first, second]),
            capacities: BTreeMap::new(),
            costed: BTreeSet::from([second]),
            restrictions: vec![Restriction::MinimumWhenUsed {
                opponent: SeatId(4),
                minimum: 2,
            }],
            requirements: vec![Requirement {
                acceptable: BTreeSet::from([first]),
            }],
        };
        let no_payment = problem.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(no_payment.satisfied, 0);
        assert!(no_payment.possible_edges.is_empty());
        assert!(
            problem
                .validate_selection(&BTreeSet::new(), &BTreeSet::new())
                .is_ok()
        );
        assert!(
            problem
                .validate_selection(&BTreeSet::from([first]), &BTreeSet::new())
                .is_err()
        );
        assert!(
            problem
                .validate_selection(&BTreeSet::from([first, second]), &BTreeSet::from([second]))
                .is_ok()
        );
    }

    #[test]
    fn one_fighter_can_choose_among_equally_maximal_declarations() {
        let one = Edge {
            source: exact(3),
            opponent: SeatId(2),
        };
        let other = Edge {
            source: exact(3),
            opponent: SeatId(3),
        };
        let problem = DeclarationProblem {
            edges: BTreeSet::from([one, other]),
            capacities: BTreeMap::new(),
            costed: BTreeSet::new(),
            restrictions: vec![],
            requirements: vec![
                Requirement {
                    acceptable: BTreeSet::from([one]),
                },
                Requirement {
                    acceptable: BTreeSet::from([other]),
                },
            ],
        };
        let best = problem.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(best.satisfied, 1);
        assert_eq!(best.possible_edges, BTreeSet::from([one, other]));
        assert_eq!(best.mandatory_participants, BTreeSet::from([exact(3)]));
        assert!(
            problem
                .validate_selection(&BTreeSet::from([one]), &BTreeSet::new())
                .is_ok()
        );
        assert!(
            problem
                .validate_selection(&BTreeSet::from([other]), &BTreeSet::new())
                .is_ok()
        );
        assert!(
            problem
                .validate_selection(&BTreeSet::new(), &BTreeSet::new())
                .is_err()
        );
    }

    #[test]
    fn decoupled_commander_board_solves_without_search_blowup() {
        let mut edges = BTreeSet::new();
        for id in 10..30 {
            edges.insert(Edge {
                source: exact(id),
                opponent: SeatId(1),
            });
        }
        let menace_a = Edge {
            source: exact(1),
            opponent: SeatId(2),
        };
        let menace_b = Edge {
            source: exact(2),
            opponent: SeatId(2),
        };
        edges.insert(menace_a);
        edges.insert(menace_b);
        let problem = DeclarationProblem {
            edges,
            capacities: BTreeMap::new(),
            costed: BTreeSet::new(),
            restrictions: vec![Restriction::MinimumWhenUsed {
                opponent: SeatId(2),
                minimum: 2,
            }],
            requirements: vec![Requirement {
                acceptable: BTreeSet::from([menace_a]),
            }],
        };
        let best = problem.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(best.satisfied, 1);
        assert!(best.possible_edges.contains(&menace_a));
        assert!(best.possible_edges.contains(&menace_b));
        assert!(best.possible_edges.contains(&Edge {
            source: exact(29),
            opponent: SeatId(1),
        }));
        assert_eq!(
            best.mandatory_participants,
            BTreeSet::from([exact(1), exact(2)])
        );
    }

    #[test]
    fn unit_propagation_eliminates_impossible_minimum_and_requires_another() {
        let lone_menace = Edge {
            source: exact(1),
            opponent: SeatId(9),
        };
        let lone_partner = Edge {
            source: exact(2),
            opponent: SeatId(1),
        };
        let problem = DeclarationProblem {
            edges: BTreeSet::from([lone_menace, lone_partner]),
            capacities: BTreeMap::new(),
            costed: BTreeSet::new(),
            restrictions: vec![
                Restriction::MinimumWhenUsed {
                    opponent: SeatId(9),
                    minimum: 2,
                },
                Restriction::RequiresAnother { source: exact(2) },
            ],
            requirements: vec![
                Requirement {
                    acceptable: BTreeSet::from([lone_menace]),
                },
                Requirement {
                    acceptable: BTreeSet::from([lone_partner]),
                },
            ],
        };
        let best = problem.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(best.satisfied, 0);
        assert!(best.example.is_empty());
        assert!(best.possible_edges.is_empty());
        assert!(best.mandatory_participants.is_empty());
    }

    #[test]
    fn conflicting_must_be_blocked_respects_menace_and_block_cap() {
        let block_menace = Edge {
            source: exact(1),
            opponent: SeatId(10),
        };
        let block_other = Edge {
            source: exact(1),
            opponent: SeatId(20),
        };
        // With only 1 blocker (capacity 1), menace (min 2) is unattainable so
        // the blocker must satisfy the non-menace MustBeBlockedIfAble attacker.
        let single_cap = DeclarationProblem {
            edges: BTreeSet::from([block_menace, block_other]),
            capacities: BTreeMap::from([(exact(1), 1)]),
            costed: BTreeSet::new(),
            restrictions: vec![Restriction::MinimumWhenUsed {
                opponent: SeatId(10),
                minimum: 2,
            }],
            requirements: vec![
                Requirement {
                    acceptable: BTreeSet::from([block_menace]),
                },
                Requirement {
                    acceptable: BTreeSet::from([block_other]),
                },
            ],
        };
        let best = single_cap.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(best.satisfied, 1);
        assert_eq!(best.possible_edges, BTreeSet::from([block_other]));
        assert_eq!(best.mandatory_participants, BTreeSet::from([exact(1)]));
        assert!(
            single_cap
                .validate_selection(&BTreeSet::from([block_menace]), &BTreeSet::new())
                .is_err()
        );
        assert!(
            single_cap
                .validate_selection(&BTreeSet::from([block_other]), &BTreeSet::new())
                .is_ok()
        );

        // Two conflicting MustBeBlockedIfAble attackers without menace are both
        // satisfied when a single blocker has BlockCap 2.
        let dual_cap = DeclarationProblem {
            edges: BTreeSet::from([block_menace, block_other]),
            capacities: BTreeMap::from([(exact(1), 2)]),
            costed: BTreeSet::new(),
            restrictions: vec![],
            requirements: vec![
                Requirement {
                    acceptable: BTreeSet::from([block_menace]),
                },
                Requirement {
                    acceptable: BTreeSet::from([block_other]),
                },
            ],
        };
        let best_dual = dual_cap.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(best_dual.satisfied, 2);
        assert_eq!(
            best_dual.example,
            BTreeSet::from([block_menace, block_other])
        );
        assert!(
            dual_cap
                .validate_selection(&BTreeSet::from([block_other]), &BTreeSet::new())
                .is_err()
        );
    }

    #[test]
    fn taxed_attack_and_maximum_restriction_limit_requirements() {
        let taxed_a = Edge {
            source: exact(1),
            opponent: SeatId(2),
        };
        let free_b = Edge {
            source: exact(2),
            opponent: SeatId(2),
        };
        let problem = DeclarationProblem {
            edges: BTreeSet::from([taxed_a, free_b]),
            capacities: BTreeMap::new(),
            costed: BTreeSet::from([taxed_a]),
            restrictions: vec![Restriction::Maximum {
                opponent: SeatId(2),
                maximum: 1,
            }],
            requirements: vec![
                Requirement {
                    acceptable: BTreeSet::from([taxed_a]),
                },
                Requirement {
                    acceptable: BTreeSet::from([free_b]),
                },
            ],
        };
        // Without paying the tax, only free_b is available and required.
        let unpaid = problem.optimum(&BTreeSet::new()).unwrap();
        assert_eq!(unpaid.satisfied, 1);
        assert_eq!(unpaid.possible_edges, BTreeSet::from([free_b]));
        assert!(
            problem
                .validate_selection(&BTreeSet::from([free_b]), &BTreeSet::new())
                .is_ok()
        );
        // Even if taxed_a is paid, Maximum(1) prevents both from attacking the
        // same opponent simultaneously.
        assert!(
            problem
                .validate_selection(&BTreeSet::from([taxed_a, free_b]), &BTreeSet::from([taxed_a]))
                .is_err()
        );
        assert!(
            problem
                .validate_selection(&BTreeSet::from([taxed_a]), &BTreeSet::from([taxed_a]))
                .is_ok()
        );
    }
}
