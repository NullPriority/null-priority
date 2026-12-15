use pyo3::prelude::*;
use pyo3::types::PyModule;

#[pyfunction]
fn native_three_subtype_private_selection(text: &str) -> bool {
    text.eq_ignore_ascii_case("Look at the top six cards of your library. You may reveal an Angel card, a Demon card, and/or a Dragon card from among them and put them into your hand. Put the rest on the bottom of your library in a random order.")
}

#[pyfunction]
fn native_excluded_creature_subtype_library_term(text: &str) -> Option<&str> {
    text.strip_prefix("non-")?.strip_suffix(" creature")
}

#[pyfunction]
fn native_distinct_dragon_search_excluded_name(text: &str) -> Option<&str> {
    const PREFIX: &str = "Search your library for up to five Dragon cards not named ";
    const SUFFIX: &str =
        " that each have different names, reveal them, put them into your hand, then shuffle.";
    let normalized = text.to_ascii_lowercase();
    if !normalized.starts_with(&PREFIX.to_ascii_lowercase())
        || !normalized.ends_with(&SUFFIX.to_ascii_lowercase())
    {
        return None;
    }
    let name = text.get(PREFIX.len()..text.len() - SUFFIX.len())?;
    (!name.is_empty() && name.trim() == name && !name.contains('\n') && !name.contains('\r'))
        .then_some(name)
}

#[pyfunction]
fn native_distinct_basic_or_town_search(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Search your library for up to two basic land cards and/or Town cards with different names, ",
        "put them onto the battlefield tapped, then shuffle."
    ))
}

#[pyfunction]
fn native_unrestricted_third_from_top_library_search(text: &str) -> bool {
    text.eq_ignore_ascii_case(
        "Search your library for a card, then shuffle and put that card third from the top.",
    )
}

#[pyfunction]
fn native_counted_search_library_depth(destination: &str) -> Option<u8> {
    (destination == "library_third").then_some(3)
}

#[pyfunction]
fn native_reveal_to_top_library_window(text: &str) -> Option<&str> {
    let normalized = text.to_ascii_lowercase();
    let rest = normalized.strip_prefix("look at the top ")?;
    let (count, result) = rest.split_once(" cards of your library. ")?;
    const RESULT: &str = concat!(
        "you may reveal a creature or land card from among them and put it on top of your library. ",
        "put the rest on the bottom of your library in a random order."
    );
    if result != RESULT {
        return None;
    }
    text.get("look at the top ".len().."look at the top ".len() + count.len())
}

#[pyfunction]
fn native_damage_window_planeswalker_subtype(text: &str) -> Option<String> {
    let normalized = text.to_ascii_lowercase();
    let subtype = normalized
        .strip_prefix(concat!(
            "look at that many cards from the top of your library. ",
            "you may reveal a creature card or "
        ))?
        .strip_suffix(concat!(
            " planeswalker card from among them and put it into your hand. ",
            "put the rest on the bottom of your library in a random order."
        ))?;
    (!subtype.is_empty() && subtype.bytes().all(|value| value.is_ascii_lowercase()))
        .then(|| subtype.to_owned())
}

#[pyfunction]
fn native_revealed_top_random_bottom_response(fields: Vec<String>, cards_are_list: bool) -> bool {
    cards_are_list
        && fields
            .iter()
            .all(|field| matches!(field.as_str(), "action" | "choice_schema" | "cards"))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_three_subtype_private_selection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_excluded_creature_subtype_library_term,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_distinct_dragon_search_excluded_name,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_distinct_basic_or_town_search,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_unrestricted_third_from_top_library_search,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_counted_search_library_depth,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_reveal_to_top_library_window,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_damage_window_planeswalker_subtype,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_revealed_top_random_bottom_response,
        module
    )?)?;
    Ok(())
}
