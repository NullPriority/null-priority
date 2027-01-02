//! Full-runtime integration tests retained after wiring `np-rules-combat`.

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::{ObjectId, ObjectRef, SeatId};
    use np_rules_combat::combat::constraints::{
        DeclarationProblem, Edge, Requirement, Restriction,
    };
    use std::collections::{BTreeMap, BTreeSet};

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
