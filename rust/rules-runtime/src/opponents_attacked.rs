#[cfg(feature = "python")]
use pyo3::exceptions::PyValueError;
#[cfg(feature = "python")]
use pyo3::prelude::*;
use std::collections::BTreeSet;

type Declaration = (String, String, String);

fn count_opponents(
    controller: &str,
    declarations: Vec<Declaration>,
) -> Result<usize, &'static str> {
    if controller.is_empty() {
        return Err("Missing attack controller");
    }
    let mut players = BTreeSet::new();
    for (actor, kind, recipient) in declarations {
        if actor.is_empty() || recipient.is_empty() {
            return Err("Incomplete declaration");
        }
        match kind.as_str() {
            "planeswalker" | "battle" => continue,
            "player" if recipient != actor => {
                if actor == controller {
                    players.insert(recipient);
                }
            }
            _ => return Err("Invalid attack recipient"),
        }
    }
    Ok(players.len())
}

#[cfg(feature = "python")]
#[pyfunction]
fn opponents_attacked(controller: &str, declarations: Vec<Declaration>) -> PyResult<usize> {
    count_opponents(controller, declarations).map_err(PyValueError::new_err)
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(opponents_attacked, module)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn battle_kernel() {
        let rows = [
            ("A", "player", "B"),
            ("A", "player", "B"),
            ("A", "battle", "D"),
            ("A", "planeswalker", "E"),
            ("C", "player", "F"),
            ("A", "player", "C"),
        ]
        .into_iter()
        .map(|(a, k, t)| (a.into(), k.into(), t.into()))
        .collect();
        assert_eq!(count_opponents("A", rows).unwrap(), 2);
        assert_eq!(count_opponents("A", vec![]).unwrap(), 0);
    }
}
