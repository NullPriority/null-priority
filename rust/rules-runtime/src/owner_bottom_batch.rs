#[cfg(feature = "python")]
use pyo3::exceptions::PyValueError;
#[cfg(feature = "python")]
use pyo3::prelude::*;
use std::collections::BTreeSet;

type Group = (String, Vec<String>);

fn groups(
    seats: Vec<String>,
    rows: Vec<(String, String, bool)>,
    answers: Vec<Vec<String>>,
) -> Result<(Vec<Group>, Vec<String>), &'static str> {
    let mut owners: Vec<Group> = seats.into_iter().map(|seat| (seat, Vec::new())).collect();
    let mut seen = BTreeSet::new();
    let mut tokens = Vec::new();
    if owners.iter().map(|v| &v.0).collect::<BTreeSet<_>>().len() != owners.len() {
        return Err("Duplicate seat");
    }
    for (seat, id, token) in rows {
        let group = owners
            .iter_mut()
            .find(|v| v.0 == seat)
            .ok_or("Inactive owner")?;
        if id.is_empty() || !seen.insert(id.clone()) {
            return Err("Invalid incarnation");
        }
        if token {
            tokens.push(id);
        } else {
            group.1.push(id);
        }
    }
    let mut pending = Vec::new();
    let mut answers = answers.into_iter();
    let mut result = Vec::new();
    for (seat, mut cards) in owners {
        if cards.len() > 1 {
            if let Some(answer) = answers.next() {
                if answer.len() != cards.len()
                    || answer.iter().collect::<BTreeSet<_>>() != cards.iter().collect()
                {
                    return Err("Order every owned card once");
                }
                cards = answer;
            } else {
                pending.push((seat, cards));
                continue;
            }
        }
        result.extend(cards);
    }
    if answers.next().is_some() {
        return Err("Unexpected library order");
    }
    result.extend(tokens);
    Ok((pending, result))
}

#[cfg(feature = "python")]
#[pyfunction]
fn owner_bottom_batch(
    seats: Vec<String>,
    rows: Vec<(String, String, bool)>,
    answers: Vec<Vec<String>>,
) -> PyResult<(Vec<Group>, Vec<String>)> {
    groups(seats, rows, answers).map_err(PyValueError::new_err)
}

#[cfg(feature = "python")]
pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(owner_bottom_batch, module)?)
}

#[test]
fn bottom_kernel() {
    let seats = vec!["B".to_string(), "A".to_string()];
    let rows = vec![
        ("A".into(), "a".into(), false),
        ("B".into(), "b".into(), false),
        ("B".into(), "c".into(), false),
        ("A".into(), "t".into(), true),
    ];
    assert!(
        groups(
            seats.clone(),
            rows.clone(),
            vec![vec!["b".into(), "a".into()]]
        )
        .is_err()
    );
    let (pending, order) = groups(seats, rows, vec![vec!["c".into(), "b".into()]]).unwrap();
    assert!(pending.is_empty());
    assert_eq!(order, ["c", "b", "a", "t"]);
}
