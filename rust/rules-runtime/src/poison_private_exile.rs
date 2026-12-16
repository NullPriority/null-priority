use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_poison_private_exile_body(text: &str) -> bool {
    text.eq_ignore_ascii_case("Each opponent who has three or more poison counters exiles the top card of their library face down. You may look at and play those cards for as long as they remain exiled, and you may spend mana as though it were mana of any color to cast those spells.")
}

#[pyfunction]
fn native_poison_private_exile_owners(
    actor: &str,
    ordered: Vec<(String, i64)>,
) -> PyResult<Vec<String>> {
    let mut seen = std::collections::HashSet::new();
    if actor.is_empty()
        || !ordered.iter().any(|(seat, _)| seat == actor)
        || ordered
            .iter()
            .any(|(seat, poison)| seat.is_empty() || *poison < 0 || !seen.insert(seat.clone()))
    {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "Private poison exile requires distinct current players and valid counters",
        ));
    }
    Ok(ordered
        .into_iter()
        .filter_map(|(seat, poison)| {
            if seat != actor && poison >= 3 {
                Some(seat)
            } else {
                None
            }
        })
        .collect())
}

#[pyfunction]
fn native_private_bottom_body(text: &str) -> bool {
    text.replace('’', "'").eq_ignore_ascii_case("Exile the bottom card of each opponent's library face down. For as long as those cards remain exiled, you may look at them, you may cast permanent spells from among them, and you may spend mana as though it were mana of any color to cast those spells.")
}

#[pyfunction]
fn native_private_permanent_face(line: &str) -> bool {
    let types = line
        .split('—')
        .next()
        .unwrap_or_default()
        .to_ascii_lowercase();
    let mut permanent = false;
    for word in types.split_whitespace() {
        match word {
            "land" | "instant" | "sorcery" | "//" => return false,
            "artifact" | "battle" | "creature" | "enchantment" | "planeswalker" => permanent = true,
            _ => (),
        }
    }
    permanent
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_private_bottom_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_private_permanent_face, module)?)?;
    module.add_function(wrap_pyfunction!(native_poison_private_exile_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_poison_private_exile_owners,
        module
    )?)?;
    Ok(())
}
