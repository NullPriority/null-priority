use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use std::collections::HashSet;

/// Rows are frozen before movement. Committed IDs represent actual new exile incarnations.
#[pyfunction]
pub fn exiled_power_by_controller(
    seats: Vec<String>,
    frozen: Vec<(String, String, i32)>,
    committed: Vec<String>,
) -> PyResult<Vec<(String, i64)>> {
    let mut remaining: HashSet<_> = committed.iter().collect();
    let mut seen = HashSet::new();
    let mut totals = vec![0_i64; seats.len()];
    if remaining.len() != committed.len()
        || seats.iter().collect::<HashSet<_>>().len() != seats.len()
    {
        return Err(PyValueError::new_err("duplicate exile result or seat"));
    }
    for (id, controller, power) in frozen {
        let applies = remaining.remove(&id);
        if !seen.insert(id) {
            return Err(PyValueError::new_err("duplicate frozen creature"));
        }
        if applies {
            let index = seats
                .iter()
                .position(|seat| seat == &controller)
                .ok_or_else(|| PyValueError::new_err("unknown former controller"))?;
            totals[index] += i64::from(power);
        }
    }
    if !remaining.is_empty() {
        return Err(PyValueError::new_err("missing battlefield snapshot"));
    }
    Ok(seats
        .into_iter()
        .zip(totals.into_iter().map(|n| n.max(0)))
        .collect())
}

#[test]
fn signed_total_before_floor_excludes_redirects() {
    let result = exiled_power_by_controller(
        vec!["B".into(), "A".into()],
        vec![
            ("1".into(), "A".into(), 5),
            ("2".into(), "A".into(), -2),
            ("3".into(), "B".into(), 9),
        ],
        vec!["1".into(), "2".into()],
    )
    .unwrap();
    assert_eq!(result, vec![("B".into(), 0), ("A".into(), 3)]);
}
