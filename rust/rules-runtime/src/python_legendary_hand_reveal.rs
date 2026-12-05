use pyo3::prelude::*;

#[pyfunction]
fn matches_legendary_hand_reveal(text: &str) -> bool {
    text.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(concat!(
        "Whenever you cast a legendary spell from your hand, exile cards from the top of your library ",
        "until you exile a legendary nonland card with lesser mana value. ",
        "You may cast that card without paying its mana cost. ",
        "Put the rest on the bottom of your library in a random order.",
    ))
}

#[pyfunction]
fn original_legendary_reveal_candidate(
    types: Vec<String>,
    supertypes: Vec<String>,
    value: f64,
    upper: f64,
) -> bool {
    value.is_finite()
        && upper.is_finite()
        && value >= 0.0
        && value < upper
        && !types.iter().any(|kind| kind == "land")
        && supertypes.iter().any(|kind| kind == "legendary")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(matches_legendary_hand_reveal, module)?)?;
    module.add_function(wrap_pyfunction!(
        original_legendary_reveal_candidate,
        module
    )?)?;
    Ok(())
}
