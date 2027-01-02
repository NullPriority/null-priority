use np_python_bridge::python_scalar_bridge::{Value, attr, call, fields, frozen_map, get, map, truth};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyModule, PyTuple};

const ENTRY_OWNER: &str = "quorune.rules.graveyard_entry_counters";
const FIRST_ENTRY: &str = "controlled_graveyard_creature_entry_first_v1";

#[pyfunction]
fn native_graveyard_creature_entry_counter(text: &str) -> Option<String> {
    let lower = text.to_lowercase();
    let rest=lower.strip_prefix("whenever one or more creatures you control enter, if one or more of them entered from a graveyard or was cast from a graveyard, put two +1/+1 counters on ")?;
    let source = rest.strip_suffix('.')?;
    if source.is_empty() || source.trim() != source {
        return None;
    }
    Some(source.to_owned())
}

#[pyclass(module = "_np_rules_native")]
pub(super) struct GraveyardEntryCounters;

#[pymethods]
impl GraveyardEntryCounters {
    #[staticmethod]
    fn condition(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        Ok(fields!(py, "field" => FIRST_ENTRY, "op" => "eq", "value" => true))
    }

    #[staticmethod]
    fn effect(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        Ok(
            fields!(py, "op" => "place_counters", "card" => "$source.zone_object",
            "counter" => "+1/+1", "amount" => 2, "source" => "$source"),
        )
    }

    #[staticmethod]
    fn condition_actual(
        value: &Value<'_>,
        context: &Value<'_>,
        source: &Value<'_>,
    ) -> PyResult<bool> {
        let py = value.py();
        if !map(value)? || !frozen_map(value)?.eq(frozen_map(Self::condition(py)?.as_any())?)? {
            return Err(PyValueError::new_err(
                "Graveyard-origin entry condition changed",
            ));
        }
        let members = call(
            py,
            "quorune.rules.unpaid_creature_entry",
            "graveyard_copy_members",
            (context,),
            Some(
                &fields!(py, "controller" => source.getattr("controller")?, "excluded_id" => "__no_source_exclusion__"),
            ),
        )?;
        Ok(truth(&members)?
            && members
                .get_item(0)?
                .get_item("identity")?
                .eq(get(context, "card_object_identity")?)?)
    }

    #[staticmethod]
    fn runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        let py = program.py();
        let condition = program.getattr("event_condition")?;
        let declared = call(
            py,
            "builtins",
            "getattr",
            (program, "capability_dependencies", PyTuple::empty(py)),
            None,
        )?;
        if !declared.contains(attr(py, ENTRY_OWNER, "CAPABILITY")?)?
            && !(map(&condition)? && get(&condition, "field")?.eq(FIRST_ENTRY)?)
        {
            return Ok(PyTuple::empty(py).into_any());
        }
        let effects = program.getattr("effects")?;
        if !program.getattr("event")?.eq("permanent.enter")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !truth(
                &program
                    .getattr("ability_id")?
                    .call_method1("startswith", ("trigger:",))?,
            )?
            || !map(&condition)?
            || !frozen_map(&condition)?.eq(frozen_map(Self::condition(py)?.as_any())?)?
            || effects.len()? != 1
            || !frozen_map(&effects.get_item(0)?)?.eq(frozen_map(Self::effect(py)?.as_any())?)?
            || !program.getattr("target_schema")?.is_none()
            || !program.getattr("cost_schema")?.is_none()
            || truth(&program.getattr("handlers")?)?
            || !program.getattr("trigger_limit")?.is_none()
            || !program.getattr("coverage")?.contains(attr(
                py,
                "quorune.ability_fragments",
                "CURRENT_ABILITY_FRAGMENT_COVERAGE",
            )?)?
        {
            return Err(PyValueError::new_err(
                "Graveyard-origin batch requires its original controlled creature entry and source counters",
            ));
        }
        attr(py, ENTRY_OWNER, "DEPENDENCIES")
    }
}

#[pyfunction]
fn native_graveyard_cast_three_others(text: &str) -> bool {
    text.to_lowercase()
        == "once during each of your turns, you may cast a creature spell from your graveyard by exiling three other cards from your graveyard in addition to paying its other costs."
}

#[pyfunction]
fn native_distinct_cost_groups(groups: Vec<(usize, Vec<String>)>) -> bool {
    use std::collections::{HashMap, HashSet};
    fn augment(
        slot: usize,
        slots: &[Vec<String>],
        owners: &mut HashMap<String, usize>,
        seen: &mut HashSet<String>,
    ) -> bool {
        for candidate in &slots[slot] {
            if !seen.insert(candidate.clone()) {
                continue;
            }
            if owners
                .get(candidate)
                .copied()
                .map_or(true, |old| augment(old, slots, owners, seen))
            {
                owners.insert(candidate.clone(), slot);
                return true;
            }
        }
        false
    }
    let mut slots = Vec::new();
    for (count, candidates) in groups {
        if count > candidates.len() {
            return false;
        }
        for _ in 0..count {
            slots.push(candidates.clone());
        }
    }
    slots.sort_by_key(Vec::len);
    let mut owners = HashMap::new();
    for slot in 0..slots.len() {
        if !augment(slot, &slots, &mut owners, &mut HashSet::new()) {
            return false;
        }
    }
    true
}

#[pyfunction]
fn native_available_unreserved_references(
    candidates: Vec<String>,
    excluded: Vec<String>,
) -> Vec<String> {
    use std::collections::HashSet;
    let excluded: HashSet<_> = excluded.into_iter().collect();
    candidates
        .into_iter()
        .filter(|reference| !excluded.contains(reference))
        .collect()
}

#[pyfunction]
fn native_exact_three_references(selected: Vec<String>, candidates: Vec<String>) -> bool {
    use std::collections::HashSet;
    let legal: HashSet<_> = candidates.into_iter().collect();
    let mut unique = HashSet::new();
    selected.len() == 3
        && selected
            .into_iter()
            .all(|reference| legal.contains(&reference) && unique.insert(reference))
}

#[pyfunction]
fn native_collect_cost_references(groups: Vec<Vec<String>>) -> Vec<String> {
    use std::collections::BTreeSet;
    groups
        .into_iter()
        .flatten()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

#[pyfunction]
fn native_owned_trigger_cast_scope(text: &str) -> Option<&'static str> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_ascii_lowercase();
    if normalized
        == concat!(
            "you may cast target instant, sorcery, or artifact card from your graveyard without paying its mana cost. ",
            "if an instant or sorcery spell cast this way would be put into your graveyard, exile it instead."
        )
    {
        return Some("artifact_instant_sorcery_exile_nonpermanent");
    }
    let subject = normalized
        .strip_prefix("you may cast target ")?
        .strip_suffix(concat!(
            " from your graveyard without paying its mana cost. ",
            "if that spell would be put into your graveyard, exile it instead."
        ))?;
    match subject {
        "instant or sorcery card" => Some("instant_sorcery"),
        "instant or sorcery card with mana value 3 or less" => Some("instant_sorcery_mv3"),
        "instant or sorcery card with mana value 4 or less" => Some("instant_sorcery_mv4"),
        "artifact, instant, or sorcery card with mana value 4 or less" => {
            Some("artifact_instant_sorcery_mv4")
        }
        _ => None,
    }
}

#[pyfunction]
fn native_owned_entry_instant_cast_text(text: &str) -> bool {
    text.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "You may cast target instant card from your graveyard without paying its mana cost. ",
            "If that spell would be put into your graveyard, exile it instead.",
        ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<GraveyardEntryCounters>()?;
    module.add_function(wrap_pyfunction!(native_owned_trigger_cast_scope, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_owned_entry_instant_cast_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_graveyard_creature_entry_counter,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_graveyard_cast_three_others,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_distinct_cost_groups, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_available_unreserved_references,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_exact_three_references, module)?)?;
    module.add_function(wrap_pyfunction!(native_collect_cost_references, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn additional_costs_cannot_reuse_reserved_cards() {
        assert_eq!(
            native_available_unreserved_references(vec!["a".into(), "b".into()], vec!["b".into()]),
            vec!["a"]
        );
        assert!(!native_exact_three_references(
            vec!["a".into(), "a".into(), "b".into()],
            vec!["a".into(), "b".into(), "c".into()]
        ));
        assert!(native_exact_three_references(
            vec!["a".into(), "b".into(), "c".into()],
            vec!["a".into(), "b".into(), "c".into()]
        ));
    }
}
