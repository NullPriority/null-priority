//! Recognize the ordered removal and connive result following a committed Convoke.

use std::collections::BTreeSet;

pub(crate) fn matches_result(text: &str) -> bool {
    text.trim()
        .eq_ignore_ascii_case("Each creature that convoked this spell connives.")
}

pub(crate) fn distinct_paid_refs(paid: &[String], committed: &[String]) -> bool {
    let distinct: BTreeSet<&String> = paid.iter().collect();
    distinct.len() == paid.len() && paid.iter().all(|reference| committed.contains(reference))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_distinct_contributions_in_the_actual_tap_commit_count() {
        let a = "a".to_owned();
        let b = "b".to_owned();
        assert!(distinct_paid_refs(&[a.clone()], &[a.clone(), b.clone()]));
        assert!(!distinct_paid_refs(&[a.clone(), a.clone()], &[a]));
        assert!(!distinct_paid_refs(&[b], &[]));
    }
}
