//! Finite typed declaration constraints reused by attack and block authority.

use crate::game::state::ObjectRef;
use crate::game::wire::{Error, ErrorCode};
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
        let domains: Vec<_> = choices.into_iter().collect();
        let mut search = Search {
            problem: self,
            domains: &domains,
            optimum: None,
            visited: 0,
        };
        search.visit(0, 0, 0, &mut BTreeSet::new())?;
        search.optimum.ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "No declaration satisfies its mandatory constraints",
            )
        })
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
            })
    }
}

struct Search<'a, A: Copy + Ord> {
    problem: &'a DeclarationProblem<A>,
    domains: &'a [(ObjectRef, Vec<Edge<A>>)],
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
        let limit = self.problem.capacity(*source);
        self.visit(source_index + 1, 0, 0, current)?;
        if count < limit {
            for (index, edge) in options.iter().copied().enumerate().skip(next) {
                current.insert(edge);
                self.visit(source_index, index + 1, count + 1, current)?;
                current.remove(&edge);
            }
        }
        Ok(())
    }

    fn record(&mut self, current: &BTreeSet<Edge<A>>) {
        let score = self.problem.score(current);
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
}
