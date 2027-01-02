//! Decode the reference table of a packed capability evidence shard. This is a
//! representation fast path only. Python still checks the metadata, coverage,
//! fingerprints and policy, and owns all diagnostics for rejected inputs.
use _np_rules_native::canonical_wire::write_string;
use crate::python_canonical_wire::canonical_json;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyInt, PyList, PyString};
use std::collections::{BTreeSet, HashSet};

type Identity = (String, String, String);
type Packed<'py> = (Bound<'py, PyBytes>, Identity, Identity, Vec<Vec<String>>);

struct Group {
    capability: String,
    prefix: String,
    middle: String,
    classes: BTreeSet<String>,
}

fn ordinal(row: &Bound<'_, PyList>, index: usize) -> Option<usize> {
    row.get_item(index)
        .ok()?
        .cast_exact::<PyInt>()
        .ok()?
        .extract()
        .ok()
}

fn metadata(common: &Bound<'_, PyDict>) -> Option<Group> {
    if common.len() != 4 {
        return None;
    }
    let field = |name: &str| common.get_item(name).ok().flatten();
    let capability = field("capability_id")?
        .cast_exact::<PyString>()
        .ok()?
        .to_str()
        .ok()?
        .to_owned();
    let note = field("applicability_note")?;
    let rules = field("official_rule_ids")?;
    let profiles = field("supported_profiles")?;
    rules.cast_exact::<PyList>().ok()?;
    profiles.cast_exact::<PyList>().ok()?;
    let mut prefix = String::from("{\"applicability_note\":");
    write_string(
        &mut prefix,
        note.cast_exact::<PyString>().ok()?.to_str().ok()?,
    );
    prefix.push_str(",\"capability_id\":");
    write_string(&mut prefix, &capability);
    prefix.push_str(",\"evidence_class\":");
    let middle = format!(
        ",\"official_rule_ids\":{},\"supported_profiles\":{},\"test_id\":",
        canonical_json(&rules)?,
        canonical_json(&profiles)?,
    );
    Some(Group {
        capability,
        prefix,
        middle,
        classes: BTreeSet::new(),
    })
}

/// Return an expanded, canonical JSON array interior and the distinct evidence
/// classes used in each group. No per-reference Python dictionaries are made.
#[pyfunction]
pub fn packed_evidence_rows<'py>(
    py: Python<'py>,
    groups: &Bound<'py, PyAny>,
    tests: &Bound<'py, PyAny>,
    count: &Bound<'py, PyAny>,
) -> Option<Packed<'py>> {
    let groups = groups.cast_exact::<PyList>().ok()?;
    let tests = tests.cast_exact::<PyList>().ok()?;
    let count = count.cast_exact::<PyInt>().ok()?.extract::<usize>().ok()?;
    if count == 0 || count > 250_000 || groups.len() > count || tests.len() > count {
        return None;
    }
    let tests: Vec<String> = tests
        .iter()
        .map(|test| {
            Some(
                test.cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()?
                    .to_owned(),
            )
        })
        .collect::<Option<_>>()?;
    if tests.iter().collect::<HashSet<_>>().len() != tests.len() {
        return None;
    }
    let mut used = vec![false; tests.len()];
    let mut rows = vec![None; count];
    let mut columns = Vec::with_capacity(groups.len());
    for (index, value) in groups.iter().enumerate() {
        let group = value.cast_exact::<PyDict>().ok()?;
        if group.len() != 2 {
            return None;
        }
        let common = group.get_item("common").ok()??;
        let mut data = metadata(common.cast_exact::<PyDict>().ok()?)?;
        let references = group.get_item("references").ok()??;
        let references = references.cast_exact::<PyList>().ok()?;
        if references.is_empty() {
            return None;
        }
        for value in references.iter() {
            let reference = value.cast_exact::<PyList>().ok()?;
            if reference.len() != 3 {
                return None;
            }
            let position = ordinal(reference, 0)?;
            let slot = rows.get_mut(position)?;
            if slot.is_some() {
                return None;
            }
            let class = reference
                .get_item(1)
                .ok()?
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()?
                .to_owned();
            let test = ordinal(reference, 2)?;
            *used.get_mut(test)? = true;
            if !data.classes.contains(&class) {
                data.classes.insert(class.clone());
            }
            *slot = Some((index, class, test));
        }
        columns.push(data);
    }
    if used.contains(&false) {
        return None;
    }

    let mut body = String::with_capacity(count * 256);
    let mut previous = None;
    let mut first = None;
    for row in &rows {
        let (group, class, test) = row.as_ref()?;
        let data = &columns[*group];
        let id = (&data.capability, class, &tests[*test]);
        if let Some(prior) = previous {
            if prior >= id {
                return None;
            }
            body.push(',');
        } else {
            first = Some((id.0.clone(), id.1.clone(), id.2.clone()));
        }
        previous = Some(id);
        if body.len() + data.prefix.len() + data.middle.len() + 6 * (class.len() + id.2.len())
            > 64 << 20
        {
            return None;
        }
        body.push_str(&data.prefix);
        write_string(&mut body, class);
        body.push_str(&data.middle);
        write_string(&mut body, id.2);
        body.push('}');
    }
    let (capability, class, test) = previous?;
    let last = (capability.clone(), class.clone(), test.clone());
    let coverage = columns
        .into_iter()
        .map(|g| g.classes.into_iter().collect())
        .collect();
    Some((PyBytes::new(py, body.as_bytes()), first?, last, coverage))
}
