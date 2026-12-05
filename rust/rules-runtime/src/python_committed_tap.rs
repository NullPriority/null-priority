use pyo3::prelude::*;

type TapSnapshot = (String, bool, bool, bool);

/// A real tap requires the same present, phased-in battlefield incarnation on
/// both sides of the canonical host mutation.
#[pyfunction]
pub fn committed_tap_transition(
    expected: &str,
    before: Option<TapSnapshot>,
    after: Option<TapSnapshot>,
) -> bool {
    matches!(before, Some((id, true, false, false)) if id == expected)
        && matches!(after, Some((id, true, false, true)) if id == expected)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn requires_one_untapped_to_tapped_transition_on_the_original_object() {
        let before = ("object@2".to_owned(), true, false, false);
        let after = ("object@2".to_owned(), true, false, true);
        assert!(committed_tap_transition(
            "object@2",
            Some(before.clone()),
            Some(after.clone())
        ));
        assert!(!committed_tap_transition(
            "object@2",
            Some(after.clone()),
            Some(after.clone())
        ));
        assert!(!committed_tap_transition(
            "object@1",
            Some(before.clone()),
            Some(after)
        ));
        assert!(!committed_tap_transition("object@2", Some(before), None));
    }
}
