use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashSet;

#[pyfunction]
pub fn greatest_committed_discard(rows: Vec<(String, u32)>) -> PyResult<(u32, Vec<String>)> {
    let mut seen = HashSet::new();
    let mut greatest = 0;
    let mut players = Vec::new();
    for (player, value) in rows {
        if player.is_empty() || !seen.insert(player.clone()) {
            return Err(PyValueError::new_err(
                "Invalid committed discard participant",
            ));
        }
        if value > greatest {
            greatest = value;
            players.clear();
        }
        if value == greatest && value > 0 {
            players.push(player);
        }
    }
    Ok((greatest, players))
}

#[test]
fn greatest_discard_ties_and_empty() {
    assert_eq!(
        greatest_committed_discard(vec![("B".into(), 1), ("C".into(), 3), ("D".into(), 3)])
            .unwrap(),
        (3, vec!["C".into(), "D".into()])
    );
    assert_eq!(greatest_committed_discard(vec![]).unwrap(), (0, vec![]));
    assert_eq!(
        greatest_committed_discard(vec![("B".into(), 0)]).unwrap(),
        (0, vec![])
    );
    assert!(greatest_committed_discard(vec![("B".into(), 1), ("B".into(), 2)]).is_err());
}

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
