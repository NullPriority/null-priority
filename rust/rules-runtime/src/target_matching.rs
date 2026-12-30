//! Check whether the required slots have distinct legal references and evaluate
//! checked target predicate qualifiers aligned with `battlefield::matches`.
use crate::battlefield::{Plan, Row, matches as matches_battlefield};
use std::collections::HashMap;

const MAX_SLOTS: usize = 512;
const MAX_OFFERS: usize = 32_768;

/// Normalized target facts supplied by the rules owner for predicate matching.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TargetFacts {
    pub row: Row,
    pub owner: String,
    pub controller: String,
    pub reference: String,
    pub commander: bool,
    pub token: bool,
    pub tapped: bool,
    pub equipped: bool,
    pub enchanted: bool,
    pub goaded: bool,
    pub mana_value: Option<i64>,
    pub keywords: Vec<String>,
    pub counters: Vec<(String, u64)>,
}

/// Target predicate qualifiers extending `battlefield::Plan` (`zones`, `types`,
/// `subtypes_all`/`any`/`none`, `supertypes`, `colors_all`/`any`/`none`,
/// `colorless`, `include_phased`) with checked bounds and state/counter guards.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TargetPredicate {
    pub plan: Plan,
    pub owner: Option<String>,
    pub controller: Option<String>,
    pub nonowner_control: bool,
    pub excluded_controllers: Vec<String>,
    pub exclude_ref: Option<String>,
    pub keywords_all: Vec<String>,
    pub keywords_none: Vec<String>,
    pub tapped: Option<bool>,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub mana_value_max: Option<i64>,
    pub equipped: Option<bool>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub has_any_counter: Option<bool>,
    pub counter_absence: Option<String>,
}

impl Default for TargetPredicate {
    fn default() -> Self {
        Self {
            plan: (
                Vec::new(),
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                None,
                false,
            ),
            owner: None,
            controller: None,
            nonowner_control: false,
            excluded_controllers: Vec::new(),
            exclude_ref: None,
            keywords_all: Vec::new(),
            keywords_none: Vec::new(),
            tapped: None,
            commander: None,
            token: None,
            mana_value_max: None,
            equipped: None,
            enchanted: None,
            goaded: None,
            has_any_counter: None,
            counter_absence: None,
        }
    }
}

fn is_valid_counter_name(name: &str) -> bool {
    if name.is_empty() || !name.is_ascii() {
        return false;
    }
    let bytes = name.as_bytes();
    if bytes[0] == b' ' || bytes[bytes.len() - 1] == b' ' {
        return false;
    }
    let mut prev_space = false;
    for &b in bytes {
        if b.is_ascii_uppercase() || (b.is_ascii_whitespace() && b != b' ') {
            return false;
        }
        if b == b' ' {
            if prev_space {
                return false;
            }
            prev_space = true;
        } else {
            prev_space = false;
        }
    }
    true
}

fn checked_counter_total(counters: &[(String, u64)], filter: Option<&str>) -> Option<u128> {
    let mut total = 0u128;
    for (name, count) in counters {
        if !is_valid_counter_name(name) {
            return None;
        }
        if filter.is_none_or(|wanted| name == wanted) {
            total = total.checked_add(u128::from(*count))?;
        }
    }
    Some(total)
}

/// Evaluates whether `facts` satisfy every qualifier on `predicate`.
/// Fails closed on negative mana-value bounds, missing mana value when bounded,
/// invalid counter names, or counter-sum overflow.
pub fn target_matches_predicate(facts: &TargetFacts, predicate: &TargetPredicate) -> bool {
    if !matches_battlefield(&facts.row, &predicate.plan) {
        return false;
    }
    if predicate
        .owner
        .as_deref()
        .is_some_and(|expected| expected.is_empty() || facts.owner != expected)
    {
        return false;
    }
    if predicate
        .controller
        .as_deref()
        .is_some_and(|expected| expected.is_empty() || facts.controller != expected)
    {
        return false;
    }
    if predicate.nonowner_control
        && (facts.owner.is_empty()
            || facts.controller.is_empty()
            || facts.owner == facts.controller)
    {
        return false;
    }
    if predicate
        .excluded_controllers
        .iter()
        .any(|excluded| excluded == &facts.controller)
    {
        return false;
    }
    if predicate.exclude_ref.as_deref() == Some(facts.reference.as_str()) {
        return false;
    }
    if predicate
        .keywords_all
        .iter()
        .any(|req| !facts.keywords.iter().any(|k| k.eq_ignore_ascii_case(req)))
    {
        return false;
    }
    if predicate
        .keywords_none
        .iter()
        .any(|forbid| facts.keywords.iter().any(|k| k.eq_ignore_ascii_case(forbid)))
    {
        return false;
    }
    if predicate.tapped.is_some_and(|expected| facts.tapped != expected)
        || predicate
            .commander
            .is_some_and(|expected| facts.commander != expected)
        || predicate.token.is_some_and(|expected| facts.token != expected)
        || predicate
            .equipped
            .is_some_and(|expected| facts.equipped != expected)
        || predicate
            .enchanted
            .is_some_and(|expected| facts.enchanted != expected)
        || predicate
            .goaded
            .is_some_and(|expected| facts.goaded != expected)
    {
        return false;
    }
    if let Some(max_mv) = predicate.mana_value_max {
        if max_mv < 0 {
            return false;
        }
        let Some(actual_mv) = facts.mana_value else {
            return false;
        };
        if actual_mv < 0 || actual_mv > max_mv {
            return false;
        }
    }
    if let Some(expected_any) = predicate.has_any_counter {
        let Some(total) = checked_counter_total(&facts.counters, None) else {
            return false;
        };
        if (total > 0) != expected_any {
            return false;
        }
    }
    if let Some(absent_name) = predicate.counter_absence.as_deref() {
        if !is_valid_counter_name(absent_name) {
            return false;
        }
        let Some(count) = checked_counter_total(&facts.counters, Some(absent_name)) else {
            return false;
        };
        if count != 0 {
            return false;
        }
    }
    true
}

/// Checks whether a list of `(minimum, predicate)` target slots can be
/// assigned distinct legal references from `candidates`.
pub fn match_distinct_targets(
    candidates: &[TargetFacts],
    slots: &[(usize, TargetPredicate)],
) -> Option<bool> {
    let groups: Vec<(usize, Vec<&str>)> = slots
        .iter()
        .map(|(min, pred)| {
            let matching = candidates
                .iter()
                .filter(|facts| target_matches_predicate(facts, pred))
                .map(|facts| facts.reference.as_str())
                .collect();
            (*min, matching)
        })
        .collect();
    distinct_target_assignment(&groups)
}

fn claim(
    slot: usize,
    options: &[&[usize]],
    owner: &mut [Option<usize>],
    seen: &mut [usize],
    search: usize,
) -> bool {
    for &reference in options[slot] {
        if owner[reference].is_none() {
            owner[reference] = Some(slot);
            return true;
        }
    }
    for &reference in options[slot] {
        if seen[reference] == search {
            continue;
        }
        seen[reference] = search;
        let previous = owner[reference].expect("unassigned references were handled first");
        if claim(previous, options, owner, seen, search) {
            owner[reference] = Some(slot);
            return true;
        }
    }
    false
}

enum OfferGroupBound {
    Ready,
    Skip,
    Unsatisfiable,
}

fn accumulate_offer_bounds(
    minimum: usize,
    count: usize,
    required: &mut usize,
    offered: &mut usize,
) -> Option<OfferGroupBound> {
    if count < minimum {
        return Some(OfferGroupBound::Unsatisfiable);
    }
    if minimum == 0 {
        return Some(OfferGroupBound::Skip);
    }
    *required = required.checked_add(minimum)?;
    *offered = offered.checked_add(count)?;
    if *required > MAX_SLOTS || *offered > MAX_OFFERS {
        return None;
    }
    Some(OfferGroupBound::Ready)
}

pub fn distinct_target_assignment(groups: &[(usize, Vec<&str>)]) -> Option<bool> {
    let mut references = HashMap::new();
    let mut domains = Vec::new();
    let mut required = 0usize;
    let mut offers = 0usize;
    for (minimum, candidates) in groups {
        match accumulate_offer_bounds(*minimum, candidates.len(), &mut required, &mut offers)? {
            OfferGroupBound::Unsatisfiable => return Some(false),
            OfferGroupBound::Skip => continue,
            OfferGroupBound::Ready => {}
        }
        let mut domain = Vec::with_capacity(candidates.len());
        for &reference in candidates {
            let index = references.len();
            domain.push(*references.entry(reference).or_insert(index));
        }
        domain.sort_unstable();
        domain.dedup();
        if domain.len() < *minimum {
            return Some(false);
        }
        domains.push((*minimum, domain));
    }
    if references.len() < required {
        return Some(false);
    }
    domains.sort_unstable_by_key(|(_, domain)| domain.len());
    let options: Vec<_> = domains
        .iter()
        .flat_map(|(count, domain)| std::iter::repeat_n(domain.as_slice(), *count))
        .collect();
    let mut owners = vec![None; references.len()];
    let mut seen = vec![0; references.len()];
    Some((0..options.len()).all(|slot| claim(slot, &options, &mut owners, &mut seen, slot + 1)))
}

#[cfg(feature = "python")]
pub(crate) mod python {
    use super::{OfferGroupBound, accumulate_offer_bounds, distinct_target_assignment};
    use pyo3::prelude::*;
    use pyo3::types::{PyInt, PyList, PySequence, PyString, PyTuple};
    use std::collections::{HashMap, HashSet};

    #[pyfunction]
    pub fn same_controller_target_pair(
        left: Vec<(String, Option<String>)>,
        right: Vec<(String, Option<String>)>,
        distinct: bool,
    ) -> bool {
        let mut by_controller: HashMap<_, (&str, bool)> = HashMap::new();
        for (reference, controller) in &right {
            let offer = by_controller
                .entry(controller.as_deref())
                .or_insert((reference, false));
            offer.1 |= offer.0 != reference;
        }
        left.iter().any(|(reference, controller)| {
            by_controller
                .get(&controller.as_deref())
                .is_some_and(|&(other, alternative)| !distinct || other != reference || alternative)
        })
    }

    #[pyfunction]
    pub fn target_assignments_feasible(rows: &Bound<'_, PyTuple>) -> Vec<Option<bool>> {
        rows.iter()
            .map(|row| target_assignment_feasible(row.cast_exact::<PyTuple>().ok()?))
            .collect()
    }

    struct Offer<'py> {
        minimum: usize,
        count: usize,
        candidates: Bound<'py, PySequence>,
    }

    impl<'py> Offer<'py> {
        fn candidate(&self, index: usize) -> Option<Bound<'py, PyString>> {
            self.candidates
                .get_item(index)
                .ok()?
                .cast_into_exact::<PyString>()
                .ok()
        }
    }

    fn greedy_assigns(offers: &[Offer<'_>]) -> Option<bool> {
        let mut selected = HashSet::new();
        for offer in offers {
            let mut remaining = offer.minimum;
            for index in 0..offer.count {
                if remaining == 0 {
                    break;
                }
                let reference = offer.candidate(index)?;
                let reference = reference.to_str().ok()?;
                if !selected.contains(reference) {
                    selected.insert(reference.to_owned());
                    remaining -= 1;
                }
            }
            if remaining != 0 {
                return Some(false);
            }
        }
        Some(true)
    }

    #[pyfunction]
    pub fn target_assignment_feasible(groups: &Bound<'_, PyTuple>) -> Option<bool> {
        let mut rows = Vec::with_capacity(groups.len());
        let mut required = 0usize;
        let mut offered = 0usize;
        for group in groups.iter() {
            let pair = group.cast_exact::<PyTuple>().ok()?;
            if pair.len() != 2 {
                return None;
            }
            let minimum = pair
                .get_item(0)
                .ok()?
                .cast_into_exact::<PyInt>()
                .ok()?
                .extract::<usize>()
                .ok()?;
            let candidates = pair.get_item(1).ok()?;
            if !(candidates.is_exact_instance_of::<PyList>()
                || candidates.is_exact_instance_of::<PyTuple>())
            {
                return None;
            }
            let candidates = candidates.cast_into::<PySequence>().ok()?;
            let count = candidates.len().ok()?;
            match accumulate_offer_bounds(minimum, count, &mut required, &mut offered)? {
                OfferGroupBound::Unsatisfiable => return Some(false),
                OfferGroupBound::Skip => continue,
                OfferGroupBound::Ready => {}
            }
            rows.push(Offer {
                minimum,
                count,
                candidates,
            });
        }
        if greedy_assigns(&rows)? {
            return Some(true);
        }
        let materialized = rows
            .iter()
            .map(|offer| {
                Some((
                    offer.minimum,
                    (0..offer.count)
                        .map(|index| offer.candidate(index))
                        .collect::<Option<Vec<_>>>()?,
                ))
            })
            .collect::<Option<Vec<_>>>()?;
        let borrowed = materialized
            .iter()
            .map(|(minimum, row)| {
                Some((
                    *minimum,
                    row.iter()
                        .map(|item| item.to_str().ok())
                        .collect::<Option<Vec<_>>>()?,
                ))
            })
            .collect::<Option<Vec<_>>>()?;
        distinct_target_assignment(&borrowed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_an_augmenting_path_and_detects_overlapping_shortages() {
        let overlapping = vec![
            (1, vec!["B", "A"]),
            (1, vec!["B", "C"]),
            (1, vec!["B", "C"]),
        ];
        assert_eq!(distinct_target_assignment(&overlapping), Some(true));
        let shortage = vec![
            (2, vec!["A", "B"]),
            (1, vec!["A", "B"]),
            (1, vec!["X", "Y", "Z"]),
        ];
        assert_eq!(distinct_target_assignment(&shortage), Some(false));
        assert_eq!(
            distinct_target_assignment(&[(2, vec!["A", "A"])]),
            Some(false)
        );
    }

    fn base_facts(reference: &str) -> TargetFacts {
        TargetFacts {
            row: (
                "battlefield".into(),
                vec!["creature".into()],
                vec!["elf".into(), "warrior".into()],
                Vec::new(),
                vec!["G".into(), "W".into()],
                false,
            ),
            owner: "p1".into(),
            controller: "p2".into(),
            reference: reference.into(),
            commander: true,
            token: false,
            tapped: true,
            equipped: true,
            enchanted: false,
            goaded: true,
            mana_value: Some(3),
            keywords: vec!["Flying".into(), "Vigilance".into()],
            counters: vec![("+1/+1".into(), 2)],
        }
    }

    #[test]
    fn target_predicate_evaluates_all_new_qualifiers_and_bounds() {
        let facts = base_facts("obj:1");
        let pred = TargetPredicate {
            plan: (
                vec!["battlefield".into()],
                (vec!["creature".into()], Vec::new(), Vec::new()),
                (vec!["elf".into(), "warrior".into()], Vec::new(), vec!["goblin".into()]),
                (Vec::new(), Vec::new()),
                (Vec::new(), vec!["G".into()], vec!["B".into()]),
                Some(false),
                false,
            ),
            owner: Some("p1".into()),
            controller: Some("p2".into()),
            nonowner_control: true,
            keywords_all: vec!["flying".into()],
            keywords_none: vec!["hexproof".into()],
            tapped: Some(true),
            commander: Some(true),
            token: Some(false),
            mana_value_max: Some(3),
            equipped: Some(true),
            enchanted: Some(false),
            goaded: Some(true),
            has_any_counter: Some(true),
            counter_absence: Some("stun".into()),
            ..TargetPredicate::default()
        };
        assert!(target_matches_predicate(&facts, &pred));

        // Flip each qualifier one at a time and confirm rejection.
        let mut wrong = pred.clone();
        wrong.owner = Some("p2".into());
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.keywords_none = vec!["vigilance".into()];
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.plan.2.0 = vec!["elf".into(), "shaman".into()];
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.plan.2.2 = vec!["warrior".into()];
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.plan.4.1 = vec!["R".into()];
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.plan.4.2 = vec!["W".into()];
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.plan.5 = Some(true);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.mana_value_max = Some(2);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.mana_value_max = Some(-1);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.equipped = Some(false);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.enchanted = Some(true);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.goaded = Some(false);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.has_any_counter = Some(false);
        assert!(!target_matches_predicate(&facts, &wrong));

        wrong = pred.clone();
        wrong.counter_absence = Some("+1/+1".into());
        assert!(!target_matches_predicate(&facts, &wrong));

        // Fail closed on unnormalized counter name or overflow.
        wrong = pred.clone();
        wrong.counter_absence = Some("Stun".into());
        assert!(!target_matches_predicate(&facts, &wrong));

        let mut overflow = base_facts("obj:2");
        overflow.counters = vec![("+1/+1".into(), u64::MAX), ("charge".into(), 1)];
        assert!(target_matches_predicate(&overflow, &pred));
        // Duplicate rows summing past u128 are impossible with usize slices,
        // verify missing mana_value fails closed when mana_value_max is set.
        let mut no_mv = base_facts("obj:3");
        no_mv.mana_value = None;
        assert!(!target_matches_predicate(&no_mv, &pred));

        // Zero-count counter still satisfies has_any_counter=false and counter_absence.
        let mut zero_counter = base_facts("obj:4");
        zero_counter.counters = vec![("stun".into(), 0)];
        let absent_pred = TargetPredicate {
            has_any_counter: Some(false),
            counter_absence: Some("stun".into()),
            ..TargetPredicate::default()
        };
        assert!(target_matches_predicate(&zero_counter, &absent_pred));

        // Colorless check matches empty color list.
        let mut colorless = base_facts("obj:5");
        colorless.row.4.clear();
        let cl_pred = TargetPredicate {
            plan: (
                vec!["battlefield".into()],
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                (Vec::new(), Vec::new()),
                (Vec::new(), Vec::new(), Vec::new()),
                Some(true),
                false,
            ),
            ..TargetPredicate::default()
        };
        assert!(target_matches_predicate(&colorless, &cl_pred));

        // Distinct assignment integrates with predicate matching.
        let a = base_facts("obj:a");
        let mut b = base_facts("obj:b");
        b.goaded = false;
        let goaded_pred = TargetPredicate {
            goaded: Some(true),
            ..TargetPredicate::default()
        };
        assert_eq!(
            match_distinct_targets(&[a.clone(), b.clone()], &[(1, goaded_pred.clone()), (1, TargetPredicate::default())]),
            Some(true)
        );
        assert_eq!(
            match_distinct_targets(&[a, b], &[(2, goaded_pred)]),
            Some(false)
        );
    }
}
