use _np_rules_native::type_cast_grant::{Candidate, Grant, SpellType};
use pyo3::prelude::*;

const TYPES: [SpellType; 8] = [
    SpellType::Artifact,
    SpellType::Battle,
    SpellType::Creature,
    SpellType::Enchantment,
    SpellType::Instant,
    SpellType::Kindred,
    SpellType::Planeswalker,
    SpellType::Sorcery,
];

fn name(kind: SpellType) -> String {
    format!("{kind:?}")
}

fn parse(value: &str) -> Option<SpellType> {
    TYPES
        .into_iter()
        .find(|kind| name(*kind).eq_ignore_ascii_case(value))
}

#[pyfunction]
#[pyo3(signature = (grant_key, candidate_key, objects, current, spent, type_line, selected=None))]
fn exile_type_allowances(
    grant_key: (String, String, u64),
    candidate_key: (String, String, u64),
    objects: Vec<String>,
    current: &str,
    spent: Vec<String>,
    type_line: &str,
    selected: Option<&str>,
) -> Option<Vec<String>> {
    let ids: Vec<_> = objects.iter().map(String::as_str).collect();
    let used: Vec<_> = spent.iter().map(|v| parse(v)).collect::<Option<_>>()?;
    let grant = Grant {
        resolution: &grant_key.0,
        seat: &grant_key.1,
        turn: grant_key.2,
        exile_objects: &ids,
        spent: &used,
    };
    let mut types = Vec::new();
    let mut land = false;
    for word in type_line.split('—').next()?.split_whitespace() {
        land |= word.eq_ignore_ascii_case("land");
        if let Some(kind) = parse(word) {
            types.push(kind);
        }
    }
    let candidate = Candidate {
        resolution: &candidate_key.0,
        seat: &candidate_key.1,
        turn: candidate_key.2,
        current_exile_object: current,
        land,
        spell_types: &types,
    };
    let result = match selected {
        Some(value) => grant.spend(&candidate, parse(value)?)?,
        None => grant.choices(&candidate),
    };
    Some(result.into_iter().map(name).collect())
}

#[pyfunction]
fn is_type_grant_body(body: &str) -> bool {
    body.eq_ignore_ascii_case(concat!(
        "Exile the top eight cards of your library. You may put a land card from among ",
        "them onto the battlefield. Until end of turn, for each nonland card type, ",
        "you may cast a spell of that type from among the exiled cards without paying its mana cost."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_type_grant_body, module)?)?;
    module.add_function(wrap_pyfunction!(exile_type_allowances, module)?)?;
    Ok(())
}
