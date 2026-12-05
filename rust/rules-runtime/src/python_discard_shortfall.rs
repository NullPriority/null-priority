use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashSet;

/// Count the original affected participants without an authenticated discard.
#[pyfunction]
pub fn discard_shortfall_count(obligated: Vec<String>, committed: Vec<String>) -> PyResult<usize> {
    let required: HashSet<_> = obligated.iter().collect();
    let paid: HashSet<_> = committed.iter().collect();
    if required.len() != obligated.len()
        || paid.len() != committed.len()
        || obligated.iter().any(String::is_empty)
        || !paid.is_subset(&required)
    {
        return Err(PyValueError::new_err(
            "Invalid affected discard participants",
        ));
    }
    Ok(required.difference(&paid).count())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts_only_unfulfilled_participants() {
        assert_eq!(
            discard_shortfall_count(vec!["B".into(), "C".into(), "D".into()], vec!["C".into()])
                .unwrap(),
            2
        );
        assert_eq!(discard_shortfall_count(vec![], vec![]).unwrap(), 0);
        assert!(discard_shortfall_count(vec!["B".into()], vec!["C".into()]).is_err());
        assert!(discard_shortfall_count(vec!["B".into(), "B".into()], vec![]).is_err());
    }
}
