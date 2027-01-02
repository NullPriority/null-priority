use std::collections::HashMap;

use pyo3::exceptions::{PyKeyError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

const TOKEN_ALIASES: &str = "
    SELECT DISTINCT card.oracle_id
      FROM aliases alias JOIN cards card ON card.oracle_id=alias.oracle_id
     WHERE alias.normalized_alias=? AND card.layout IN ('token', 'double_faced_token')
     ORDER BY card.oracle_id";

fn token_oracles(database: &Bound<'_, PyAny>, label: &str) -> PyResult<Vec<String>> {
    let rows = database
        .getattr("connection")?
        .call_method1("execute", (TOKEN_ALIASES, (label,)))?;
    rows.try_iter()?
        .map(|row| row?.get_item("oracle_id")?.extract())
        .collect()
}

fn is_printing_uuid(value: &str) -> bool {
    value.len() == 36
        && value.bytes().enumerate().all(|(index, byte)| {
            if matches!(index, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_hexdigit()
            }
        })
}

fn url_has_printing(uri: &str, printing: &str) -> bool {
    let path = uri.split(['?', '#']).next().unwrap_or_default();
    path.rsplit('/')
        .next()
        .and_then(|name| name.split_once('.'))
        .is_some_and(|(uuid, _)| uuid == printing)
}

fn matching_printing(database: &Bound<'_, PyAny>, oracle: &str, printing: &str) -> PyResult<bool> {
    let rows = database.call_method1("image_uris", (oracle,))?;
    for row in rows.try_iter()? {
        let row = row?;
        for size in ["normal", "png", "small", "large", "art_crop"] {
            if let Some(uri) = row.get_item(size)?.extract::<Option<String>>()?
                && url_has_printing(&uri, printing)
            {
                return Ok(true);
            }
        }
    }
    let card = database.call_method1("by_oracle_id", (oracle,))?;
    let id = card.getattr("raw")?.call_method1("get", ("id",))?;
    Ok(id.extract::<Option<String>>()?.as_deref() == Some(printing))
}

fn select_token<'a>(
    candidates: &'a [String],
    exact: &'a [String],
    explicit: Option<&'a str>,
    has_printing: bool,
) -> Option<&'a str> {
    if let Some(oracle) = explicit {
        return (candidates.iter().any(|candidate| candidate == oracle)
            && (exact.is_empty() || exact.iter().any(|candidate| candidate == oracle)))
        .then_some(oracle);
    }
    let matches = if has_printing { exact } else { candidates };
    match matches {
        [oracle] => Some(oracle),
        _ => None,
    }
}

#[pyfunction]
pub fn resolve_saved_deck_card<'py>(
    database: &Bound<'py, PyAny>,
    entry: &Bound<'py, PyAny>,
    normalized_name: &str,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if entry.getattr("board")?.extract::<String>()? != "tokens" {
        let lookup_options = PyDict::new(database.py());
        lookup_options.set_item("fuzzy", false)?;
        return match database.call_method(
            "lookup",
            (entry.getattr("name")?,),
            Some(&lookup_options),
        ) {
            Ok(card) => Ok(Some(card)),
            Err(error) if error.is_instance_of::<PyKeyError>(database.py()) => Ok(None),
            Err(error) => Err(error),
        };
    }

    let mut candidates = token_oracles(database, normalized_name)?;
    if candidates.is_empty()
        && let Some(short) = normalized_name.strip_suffix(" token")
    {
        candidates = token_oracles(database, short)?;
    }
    let explicit = entry
        .getattr("token_oracle_id")?
        .extract::<Option<String>>()?;
    let printing = entry.getattr("printing")?;
    let printing_id = if printing.is_none() {
        String::new()
    } else {
        let scryfall = printing
            .getattr("scryfall_id")?
            .extract::<Option<String>>()?;
        let provider = printing
            .getattr("provider_id")?
            .extract::<Option<String>>()?;
        scryfall
            .filter(|id| !id.is_empty())
            .or(provider)
            .unwrap_or_default()
            .to_ascii_lowercase()
    };
    let has_printing = is_printing_uuid(&printing_id);
    let mut exact = Vec::new();
    if has_printing {
        for oracle in &candidates {
            if matching_printing(database, oracle, &printing_id)? {
                exact.push(oracle.clone());
            }
        }
    }
    select_token(&candidates, &exact, explicit.as_deref(), has_printing)
        .map(|oracle| database.call_method1("by_oracle_id", (oracle,)))
        .transpose()
}

fn resolve_entry<'py>(
    database: &Bound<'py, PyAny>,
    entry: &Bound<'py, PyAny>,
    normalize: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let name: String = normalize.call1((entry.getattr("name")?,))?.extract()?;
    resolve_saved_deck_card(database, entry, &name)
}

#[pyfunction]
pub fn saved_deck_artwork_faces<'py>(
    database: &Bound<'py, PyAny>,
    entries: &Bound<'py, PyAny>,
    normalize: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyList>> {
    let mut positions = HashMap::new();
    let mut cards = Vec::<(Bound<'py, PyAny>, Vec<usize>)>::new();
    for (index, entry) in entries.try_iter()?.enumerate() {
        if let Some(card) = resolve_entry(database, &entry?, normalize)? {
            let oracle: String = card.getattr("oracle_id")?.extract()?;
            let position = *positions.entry(oracle).or_insert(cards.len());
            if position == cards.len() {
                cards.push((card, vec![index]));
            } else {
                cards[position].1.push(index);
            }
        }
    }
    let choices = PyList::empty(database.py());
    for (card, indices) in cards {
        let name: String = card.getattr("name")?.extract()?;
        let faces = card.getattr("faces")?;
        let mut names = Vec::new();
        for face in faces.try_iter()? {
            let value = face?.call_method1("get", ("name",))?;
            names.push(if value.is_truthy()? {
                value.str()?.to_str()?.to_owned()
            } else {
                name.clone()
            });
        }
        if names.is_empty() {
            names.push(name.clone());
        }
        let row = PyDict::new(database.py());
        row.set_item("oracle", card.getattr("oracle_id")?)?;
        row.set_item("name", name)?;
        row.set_item("entry_indices", indices)?;
        row.set_item("faces", names)?;
        choices.append(row)?;
    }
    Ok(choices)
}

#[pyfunction]
pub fn project_saved_token_oracles(
    database: &Bound<'_, PyAny>,
    entries: &Bound<'_, PyAny>,
    published: &Bound<'_, PyAny>,
    normalize: &Bound<'_, PyAny>,
) -> PyResult<()> {
    if entries.len()? != published.len()? {
        return Err(PyValueError::new_err(
            "Saved and published deck rows differ",
        ));
    }
    for (index, entry) in entries.try_iter()?.enumerate() {
        let entry = entry?;
        if entry.getattr("board")?.extract::<String>()? == "tokens" {
            let projection = published.get_item(index)?;
            if let Some(token) = resolve_entry(database, &entry, normalize)? {
                projection.set_item("token_oracle_id", token.getattr("oracle_id")?)?;
            } else {
                projection.call_method1("pop", ("token_oracle_id", database.py().None()))?;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pinned_printing_resolves_a_same_name_variant_without_guessing() {
        let candidates = ["first".into(), "second".into()];
        let exact = ["second".into()];
        assert_eq!(
            select_token(&candidates, &exact, None, true),
            Some("second")
        );
        assert_eq!(select_token(&candidates, &exact, Some("first"), true), None);
        assert_eq!(select_token(&candidates, &[], None, true), None);
        assert_eq!(select_token(&candidates, &[], None, false), None);
        assert_eq!(
            select_token(&candidates, &[], Some("second"), false),
            Some("second")
        );
    }

    #[test]
    fn a_cdn_printing_id_must_be_the_file_name() {
        let id = "2a3d4bf9-2107-4686-8df5-cd7c934d0691";
        assert!(is_printing_uuid(id));
        assert!(url_has_printing(
            &format!("https://cards.scryfall.io/normal/front/2/a/{id}.jpg?123"),
            id
        ));
        assert!(!url_has_printing(
            &format!("https://cards.scryfall.io/other.jpg?image={id}.jpg"),
            id
        ));
    }
}
