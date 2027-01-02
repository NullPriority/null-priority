use std::collections::HashSet;

use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};
use pyo3::{intern, prelude::*};

use _np_rules_native::projection_delta::{self, DiffTree, Operation, PatchTree, Shape, Slot, Tree};
use crate::python_read_copy::{
    copy_characteristic_read, copy_characteristic_snapshot, is_exact_wire_scalar,
};

fn display_list<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyList>> {
    if value.is_none() {
        return Some(PyList::empty(value.py()));
    }
    if let Ok(list) = value.cast_exact::<PyList>() {
        return list
            .iter()
            .all(|item| is_exact_wire_scalar(&item))
            .then(|| list.get_slice(0, list.len()));
    }
    let tuple = value.cast_exact::<PyTuple>().ok()?;
    tuple
        .iter()
        .all(|item| is_exact_wire_scalar(&item))
        .then(|| tuple.to_list())
}

#[pyfunction]
pub fn merge_projected_card_display<'py>(
    display: &Bound<'py, PyDict>,
    evaluation: &Bound<'py, PyAny>,
    fields: &Bound<'py, PyTuple>,
) -> PyResult<bool> {
    let Ok(evaluation) = evaluation.cast_exact::<PyDict>() else {
        return Ok(false);
    };
    // Speculative reads must not trigger equality on custom dictionary keys.
    if !display.is_exact_instance_of::<PyDict>()
        || !display
            .iter()
            .chain(evaluation.iter())
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
    {
        return Ok(false);
    }
    let py = display.py();
    let missing = py.None().into_bound(py);
    let mut override_printed = false;
    let mut updates = Vec::with_capacity(fields.len());
    for row in fields.iter() {
        let (name, key, required) =
            row.extract::<(Bound<'py, PyString>, Bound<'py, PyString>, bool)>()?;
        let field_name = name.to_str()?;
        let Some(printed) = display.get_item(&key)? else {
            return Ok(false);
        };
        let current = match evaluation.get_item(&name)? {
            Some(value) => value,
            None if required => return Ok(false),
            None => missing.clone(),
        };
        let next = if field_name == "keywords" {
            let Some(next) = display_list(&current) else {
                return Ok(false);
            };
            let Ok(printed) = printed.cast_exact::<PyList>() else {
                return Ok(false);
            };
            if !printed.iter().all(|item| is_exact_wire_scalar(&item)) {
                return Ok(false);
            }
            next.into_any()
        } else {
            if !is_exact_wire_scalar(&printed) || !is_exact_wire_scalar(&current) {
                return Ok(false);
            }
            if field_name == "oracle_text" {
                let replacement = evaluation
                    .get_item(intern!(py, "display_oracle_text"))?
                    .unwrap_or_else(|| current.clone());
                if !is_exact_wire_scalar(&replacement) {
                    return Ok(false);
                }
                replacement
            } else {
                current.clone()
            }
        };
        override_printed = override_printed || current.ne(&printed)?;
        updates.push((key, next));
    }
    let colors = evaluation
        .get_item(intern!(py, "colors"))?
        .unwrap_or(missing);
    let Some(colors) = display_list(&colors) else {
        return Ok(false);
    };
    // Update only after the entire supported shape has been checked. Replacing
    // existing entries preserves their original position in the public wire.
    for (key, value) in updates {
        display.set_item(key, value)?;
    }
    display.set_item(intern!(py, "colors"), colors)?;
    display.set_item(intern!(py, "_characteristic_override"), override_printed)?;
    Ok(true)
}

struct PythonTree<'py> {
    py: Python<'py>,
    projected_snapshot: bool,
}

impl<'py> Tree for PythonTree<'py> {
    type Value = Bound<'py, PyAny>;

    fn shape(&self, value: &Self::Value) -> Option<Shape> {
        if let Ok(array) = value.cast_exact::<PyList>() {
            Some(Shape::Array(array.len()))
        } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            Some(Shape::Tuple(tuple.len()))
        } else if value.is_exact_instance_of::<PyDict>() {
            Some(Shape::Object)
        } else if value.is_none()
            || value.is_exact_instance_of::<PyBool>()
            || value.is_exact_instance_of::<PyInt>()
            || value.is_exact_instance_of::<PyString>()
            || value
                .cast_exact::<PyFloat>()
                .is_ok_and(|number| number.value().is_finite())
        {
            Some(Shape::Scalar)
        } else {
            None
        }
    }

    fn child(&self, value: &Self::Value, slot: Slot<'_>) -> Option<Self::Value> {
        match slot {
            Slot::Index(index) => {
                if let Ok(array) = value.cast_exact::<PyList>() {
                    array.get_item(index).ok()
                } else {
                    value.cast_exact::<PyTuple>().ok()?.get_item(index).ok()
                }
            }
            Slot::Key(key) => value.cast_exact::<PyDict>().ok()?.get_item(key).ok()?,
        }
    }
}

impl DiffTree for PythonTree<'_> {
    fn keys(&self, value: &Self::Value) -> Option<Vec<String>> {
        value
            .cast_exact::<PyDict>()
            .ok()?
            .iter()
            .map(|(key, _)| Some(key.cast_exact::<PyString>().ok()?.to_str().ok()?.to_owned()))
            .collect()
    }

    fn identical(&self, old: &Self::Value, new: &Self::Value) -> bool {
        old.is(new)
    }

    fn scalar_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool> {
        old.eq(new).ok()
    }

    fn identity(&self, value: &Self::Value) -> Option<Option<String>> {
        match value.cast_exact::<PyString>() {
            Ok(text) => Some(Some(text.to_str().ok()?.to_owned())),
            Err(_) => Some(None),
        }
    }

    fn container_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool> {
        // The projection producer builds trees of builtin data. Reuse CPython's
        // bulk equality for those containers without visiting each field over FFI.
        self.projected_snapshot.then(|| old.eq(new).ok()).flatten()
    }
}

impl PatchTree for PythonTree<'_> {
    fn null(&self) -> Self::Value {
        self.py.None().into_bound(self.py)
    }

    fn detach(&self, value: &Self::Value) -> Option<Self::Value> {
        copy_characteristic_read(value, true).ok()?
    }

    fn edit(
        &self,
        parent: &mut Self::Value,
        slot: Slot<'_>,
        operation: Operation,
        value: Option<Self::Value>,
    ) -> Option<()> {
        match slot {
            Slot::Index(index) => {
                let array = parent.cast_exact::<PyList>().ok()?;
                match operation {
                    Operation::Add => array
                        .insert(index, value.unwrap_or_else(|| self.null()))
                        .ok()?,
                    Operation::Remove => array.del_item(index).ok()?,
                    Operation::Replace => array
                        .set_item(index, value.unwrap_or_else(|| self.null()))
                        .ok()?,
                }
            }
            Slot::Key(key) => {
                let object = parent.cast_exact::<PyDict>().ok()?;
                match operation {
                    Operation::Remove => object.del_item(key).ok()?,
                    Operation::Add | Operation::Replace => {
                        if operation == Operation::Replace && !object.contains(key).ok()? {
                            return None;
                        }
                        object
                            .set_item(key, value.unwrap_or_else(|| self.null()))
                            .ok()?;
                    }
                }
            }
        }
        Some(())
    }
}

#[pyfunction]
#[pyo3(signature = (old, new, path, *, projected_snapshot=false))]
pub fn diff_projection<'py>(
    old: &Bound<'py, PyAny>,
    new: Bound<'py, PyAny>,
    path: &str,
    projected_snapshot: bool,
) -> Option<Bound<'py, PyList>> {
    let py = old.py();
    let tree = PythonTree {
        py,
        projected_snapshot,
    };
    let edits = projection_delta::diff(&tree, old, new, path)?;
    let output = PyList::empty(py);
    for edit in edits {
        let row = PyDict::new(py);
        row.set_item("op", edit.operation.name()).ok()?;
        row.set_item("path", edit.path).ok()?;
        if let Some(value) = edit.value {
            row.set_item("value", tree.detach(&value)?).ok()?;
        }
        output.append(row).ok()?;
    }
    Some(output)
}

#[pyfunction]
pub fn patch_projection<'py>(
    document: &Bound<'py, PyAny>,
    operations: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyAny>,)> {
    let rows: Vec<_> = if let Ok(array) = operations.cast_exact::<PyList>() {
        array.iter().collect()
    } else {
        operations.cast_exact::<PyTuple>().ok()?.iter().collect()
    };
    let tree = PythonTree {
        py: document.py(),
        projected_snapshot: false,
    };
    let mut result = tree.detach(document)?;
    for raw in rows {
        let raw = raw.cast_exact::<PyDict>().ok()?;
        if !raw
            .iter()
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
        {
            return None;
        }
        let operation = raw.get_item("op").ok()??;
        let operation = Operation::parse(operation.cast_exact::<PyString>().ok()?.to_str().ok()?)?;
        let path = raw.get_item("path").ok()??;
        let path = path.cast_exact::<PyString>().ok()?.to_str().ok()?;
        projection_delta::apply(
            &tree,
            &mut result,
            operation,
            path,
            raw.get_item("value").ok()?.as_ref(),
        )?;
    }
    Some((result,))
}

#[pyfunction]
pub fn projected_oracle_prefixes<'py>(views: &Bound<'py, PyTuple>) -> Option<Bound<'py, PySet>> {
    let prefixes = PySet::empty(views.py()).ok()?;
    for view in views.iter() {
        collect_oracle_prefixes(&view, &prefixes, 0)?;
    }
    Some(prefixes)
}

fn collect_oracle_prefixes<'py>(
    value: &Bound<'py, PyAny>,
    prefixes: &Bound<'py, PySet>,
    depth: usize,
) -> Option<()> {
    if depth >= projection_delta::MAX_DEPTH {
        return None;
    }
    // Subclass iteration and lookup belong to the general Python reader.
    if value.is_instance_of::<PyDict>() {
        let object = value.cast_exact::<PyDict>().ok()?;
        // Reading exact keys from the table invokes no custom comparisons.
        for (key, child) in object.iter() {
            if key.cast_exact::<PyString>().ok()?.to_str().ok()? == "cid" && !child.is_none() {
                let prefix = child.cast_exact::<PyString>().ok()?;
                if !prefix.to_str().ok()?.is_empty() {
                    prefixes.add(prefix).ok()?;
                }
            }
            collect_oracle_prefixes(&child, prefixes, depth + 1)?;
        }
    } else if value.is_instance_of::<PyList>() {
        let array = value.cast_exact::<PyList>().ok()?;
        for child in array.iter() {
            collect_oracle_prefixes(&child, prefixes, depth + 1)?;
        }
    }
    Some(())
}

pub(crate) const PROJECTION_PACKET_ABI: i32 = 1;

pub(crate) fn prefix_eight(value: &str) -> &str {
    match value.char_indices().nth(8) {
        Some((end, _)) => &value[..end],
        None => value,
    }
}

#[cfg(test)]
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum DefinitionPlan<'a> {
    IdentityOnly(&'a str),
    Fetch { oracle_id: &'a str },
}

#[cfg(test)]
pub(crate) fn plan_projection_definitions<'a>(
    visible: impl IntoIterator<Item = &'a str>,
    ambiguous: &HashSet<&'a str>,
    seen_oracles: impl IntoIterator<Item = &'a str>,
) -> Vec<(String, DefinitionPlan<'a>)> {
    let seen: HashSet<&'a str> = seen_oracles.into_iter().collect();
    let mut newly_visible: Vec<&'a str> = visible
        .into_iter()
        .filter(|oracle_id| !seen.contains(oracle_id))
        .collect();
    let mut plans: Vec<(String, DefinitionPlan<'a>)> = ambiguous
        .iter()
        .map(|prefix| ((*prefix).to_owned(), DefinitionPlan::IdentityOnly(prefix)))
        .collect();
    if !newly_visible.is_empty() {
        let previous_keys: HashSet<&'a str> = seen.into_iter().map(prefix_eight).collect();
        newly_visible.sort_unstable();
        newly_visible.dedup();
        for oracle_id in newly_visible {
            let prefix = prefix_eight(oracle_id);
            if ambiguous.contains(prefix) {
                continue;
            }
            if previous_keys.contains(prefix) {
                plans.push((prefix.to_owned(), DefinitionPlan::IdentityOnly(prefix)));
            } else {
                plans.push((prefix.to_owned(), DefinitionPlan::Fetch { oracle_id }));
            }
        }
    }
    plans.sort_by(|left, right| left.0.cmp(&right.0));
    plans
}

fn append_event_cards<'py>(
    row: &Bound<'py, PyAny>,
    cards_key: &Bound<'py, PyString>,
    empty: &Bound<'py, PyTuple>,
    out: &Bound<'py, PyList>,
) -> PyResult<()> {
    let cards = if let Ok(dict) = row.cast_exact::<PyDict>() {
        match dict.get_item(cards_key)? {
            Some(value) => value,
            None => return Ok(()),
        }
    } else {
        row.call_method1(intern!(row.py(), "get"), (cards_key, empty))?
    };
    if let Ok(list) = cards.cast_exact::<PyList>() {
        for card in list.iter() {
            out.append(card)?;
        }
    } else if let Ok(tuple) = cards.cast_exact::<PyTuple>() {
        for card in tuple.iter() {
            out.append(card)?;
        }
    } else {
        for card in cards.try_iter()? {
            out.append(card?)?;
        }
    }
    Ok(())
}

#[pyfunction]
pub fn collect_activity_cards<'py>(events: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyList>> {
    let py = events.py();
    let out = PyList::empty(py);
    let cards_key = intern!(py, "cards");
    let empty = PyTuple::empty(py);
    if let Ok(event_list) = events.cast_exact::<PyList>() {
        for row in event_list.iter() {
            append_event_cards(&row, cards_key, &empty, &out)?;
        }
    } else {
        for row in events.try_iter()? {
            append_event_cards(&row?, cards_key, &empty, &out)?;
        }
    }
    Ok(out)
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn begin_projection_packet<'py>(
    protocol_version: &Bound<'py, PyString>,
    principal: &Bound<'py, PyString>,
    full: bool,
    cached: bool,
    base_view_hash: &Bound<'py, PyAny>,
    current_view_hash: &Bound<'py, PyAny>,
    snapshot: &Bound<'py, PyAny>,
    cursor_snapshot: &Bound<'py, PyAny>,
    decision: &Bound<'py, PyAny>,
    parallel_search_views: &Bound<'py, PyAny>,
    deepcopy_fn: &Bound<'py, PyAny>,
    use_native_copy: bool,
) -> PyResult<Option<(Bound<'py, PyDict>, Bound<'py, PyAny>)>> {
    let py = protocol_version.py();
    let rev_key = intern!(py, "rev");
    let event_key = intern!(py, "event");
    let rev = if let Ok(snapshot_dict) = snapshot.cast_exact::<PyDict>() {
        snapshot_dict
            .get_item(rev_key)?
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("rev"))?
    } else {
        snapshot.get_item(rev_key)?
    };

    let payload = PyDict::new(py);
    payload.set_item(intern!(py, "v"), protocol_version)?;
    payload.set_item(
        intern!(py, "mode"),
        if full {
            intern!(py, "full")
        } else {
            intern!(py, "delta")
        },
    )?;
    payload.set_item(intern!(py, "principal"), principal)?;
    payload.set_item(
        intern!(py, "base"),
        if full {
            py.None().into_bound(py)
        } else {
            base_view_hash.clone()
        },
    )?;
    payload.set_item(intern!(py, "view"), current_view_hash)?;

    if full {
        let detached = if use_native_copy {
            copy_characteristic_snapshot(snapshot, deepcopy_fn, true, None)?
        } else {
            deepcopy_fn.call1((snapshot,))?
        };
        payload.set_item(intern!(py, "state"), detached)?;
    } else {
        payload.set_item(rev_key, &rev)?;
        let event = if let Ok(snapshot_dict) = snapshot.cast_exact::<PyDict>() {
            snapshot_dict
                .get_item(event_key)?
                .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("event"))?
        } else {
            snapshot.get_item(event_key)?
        };
        payload.set_item(event_key, event)?;
        let patch = if cached {
            PyList::empty(py)
        } else {
            match diff_projection(cursor_snapshot, snapshot.clone(), "", true) {
                Some(edits) => edits,
                None => return Ok(None),
            }
        };
        payload.set_item(intern!(py, "patch"), patch)?;
    }

    payload.set_item(intern!(py, "decision"), decision)?;
    if !parallel_search_views.is_none() {
        let parallel_len = parallel_search_views.len()?;
        if parallel_len > 0 {
            payload.set_item(intern!(py, "parallel_search_views"), parallel_search_views)?;
        }
        if parallel_len > 1 && !decision.is_none() {
            let ctx = decision.get_item(intern!(py, "ctx"))?;
            ctx.set_item(intern!(py, "parallel_search_views"), parallel_search_views)?;
        }
    }
    payload.set_item(intern!(py, "view_revision"), rev)?;

    let previews = if decision.is_none() {
        PyList::empty(py).into_any()
    } else {
        let ctx = decision.get_item(intern!(py, "ctx"))?;
        if let Ok(ctx_dict) = ctx.cast_exact::<PyDict>() {
            match ctx_dict.get_item(intern!(py, "preview_cards"))? {
                Some(cards) => cards,
                None => PyList::empty(py).into_any(),
            }
        } else {
            ctx.call_method1(
                intern!(py, "get"),
                (intern!(py, "preview_cards"), PyList::empty(py)),
            )?
        }
    };
    Ok(Some((payload, previews)))
}

#[pyfunction]
pub fn finalize_projection_packet<'py>(
    payload: &Bound<'py, PyDict>,
    events: &Bound<'py, PyAny>,
    visible: &Bound<'py, PySet>,
    ambiguous: &Bound<'py, PySet>,
    seen_oracles: &Bound<'py, PySet>,
    read_definition: &Bound<'py, PyAny>,
    packet_no: &Bound<'py, PyAny>,
) -> PyResult<()> {
    let py = payload.py();
    let cid_key = intern!(py, "cid");
    let mut ambiguous_set: HashSet<String> = HashSet::with_capacity(ambiguous.len());
    let mut definitions: Vec<(String, Bound<'py, PyAny>)> =
        Vec::with_capacity(ambiguous.len() + visible.len());
    for entry in ambiguous.iter() {
        let prefix = entry.cast_exact::<PyString>()?.to_str()?.to_owned();
        let row = PyDict::new(py);
        row.set_item(cid_key, &prefix)?;
        ambiguous_set.insert(prefix.clone());
        definitions.push((prefix, row.into_any()));
    }

    let mut newly_visible: Vec<String> = Vec::new();
    for entry in visible.iter() {
        if !seen_oracles.contains(&entry)? {
            newly_visible.push(entry.cast_exact::<PyString>()?.to_str()?.to_owned());
        }
    }
    if !newly_visible.is_empty() {
        let mut previous_keys: HashSet<String> = HashSet::with_capacity(seen_oracles.len());
        for entry in seen_oracles.iter() {
            let text = entry.cast_exact::<PyString>()?.to_str()?;
            previous_keys.insert(prefix_eight(text).to_owned());
        }
        newly_visible.sort_unstable();
        for oracle_id in &newly_visible {
            let prefix = prefix_eight(oracle_id);
            if ambiguous_set.contains(prefix) {
                continue;
            }
            if previous_keys.contains(prefix) {
                let row = PyDict::new(py);
                row.set_item(cid_key, prefix)?;
                definitions.push((prefix.to_owned(), row.into_any()));
            } else {
                let definition = read_definition.call1((oracle_id.as_str(),))?;
                let cid_obj = if let Ok(def_dict) = definition.cast_exact::<PyDict>() {
                    def_dict
                        .get_item(cid_key)?
                        .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("cid"))?
                } else {
                    definition.get_item(cid_key)?
                };
                let sort_key = cid_obj.cast_exact::<PyString>()?.to_str()?.to_owned();
                definitions.push((sort_key, definition));
            }
        }
    }
    if !definitions.is_empty() {
        definitions.sort_by(|left, right| left.0.cmp(&right.0));
        let defs_list = PyList::empty(py);
        for (_, definition) in definitions {
            defs_list.append(definition)?;
        }
        payload.set_item(intern!(py, "defs"), defs_list)?;
    }

    let has_events = if let Ok(list) = events.cast_exact::<PyList>() {
        !list.is_empty()
    } else {
        events.is_truthy()?
    };
    if has_events {
        payload.set_item(intern!(py, "events"), events)?;
    }
    payload.set_item(intern!(py, "pkt"), packet_no)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn prefix_eight_slices_unicode_chars() {
        assert_eq!(prefix_eight("12345678-rest"), "12345678");
        assert_eq!(prefix_eight("short"), "short");
        assert_eq!(prefix_eight("éééééééé-tail"), "éééééééé");
    }

    #[test]
    fn plan_projection_definitions_matches_collision_and_sort_rules() {
        let ambiguous = HashSet::from(["cccccccc"]);
        let seen = ["aaaaaaaa-old", "dddddddd-seen"];
        let visible = [
            "dddddddd-seen",
            "bbbbbbbb-new",
            "aaaaaaaa-new",
            "cccccccc-ambig",
        ];
        let plan = plan_projection_definitions(visible, &ambiguous, seen);
        assert_eq!(
            plan,
            vec![
                (
                    "aaaaaaaa".to_owned(),
                    DefinitionPlan::IdentityOnly("aaaaaaaa")
                ),
                (
                    "bbbbbbbb".to_owned(),
                    DefinitionPlan::Fetch {
                        oracle_id: "bbbbbbbb-new",
                    },
                ),
                (
                    "cccccccc".to_owned(),
                    DefinitionPlan::IdentityOnly("cccccccc")
                ),
            ]
        );
    }

    #[test]
    fn plan_projection_definitions_empty_when_all_seen() {
        let ambiguous = HashSet::new();
        let seen = ["aaaaaaaa-1"];
        let visible = ["aaaaaaaa-1"];
        assert!(plan_projection_definitions(visible, &ambiguous, seen).is_empty());
    }
}
