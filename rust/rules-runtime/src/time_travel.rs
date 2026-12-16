#[cfg(feature = "python")]
use pyo3::prelude::*;

// zone, owner, controller, phased out, has suspend, time counters
type Subject = (String, String, String, bool, bool, u64);

#[cfg_attr(feature = "python", pyfunction)]
fn time_travel(actor: &str, subjects: Vec<Subject>) -> Vec<usize> {
    subjects
        .into_iter()
        .enumerate()
        .filter_map(
            |(index, (zone, owner, controller, phased, suspend, count))| {
                let eligible = match zone.as_str() {
                    "battlefield" => controller == actor && !phased,
                    "exile" => owner == actor && suspend,
                    _ => false,
                };
                (eligible && count > 0).then_some(index)
            },
        )
        .collect()
}

#[cfg_attr(feature = "python", pyfunction)]
fn shared_type_recipients(types: Vec<Vec<String>>) -> Vec<usize> {
    let Some(first) = types.first() else {
        return vec![];
    };
    let wanted: std::collections::HashSet<_> = first.iter().collect();
    types
        .iter()
        .enumerate()
        .filter_map(|(index, row)| {
            (index == 0 || row.iter().any(|kind| wanted.contains(kind))).then_some(index)
        })
        .collect()
}

#[test]
fn shared_type_includes_target_once() {
    assert_eq!(
        shared_type_recipients(vec![vec![], vec!["Elf".into()]]),
        vec![0]
    );
    let row = vec!["Elf".into(), "Druid".into()];
    assert_eq!(
        shared_type_recipients(vec![row.clone(), row, vec!["Human".into()]]),
        vec![0, 1]
    );
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(shared_type_recipients, module)?)?;
    module.add("TIME_TRAVEL_ABI", 1)?;
    module.add_function(wrap_pyfunction!(time_travel, module)?)
}

#[test]
fn time_kernel() {
    let row = |zone: &str, owner: &str, controller: &str, phased, suspend, count| {
        (
            zone.to_owned(),
            owner.to_owned(),
            controller.to_owned(),
            phased,
            suspend,
            count,
        )
    };
    assert_eq!(
        time_travel(
            "A",
            vec![
                row("battlefield", "B", "A", false, false, 1),
                row("battlefield", "A", "B", false, false, 1),
                row("exile", "A", "B", false, true, 1),
                row("exile", "A", "A", false, false, 1),
                row("exile", "A", "A", false, true, 0),
                row("battlefield", "A", "A", true, false, 1),
                row("hand", "A", "A", false, true, 1),
            ]
        ),
        vec![0, 2]
    );
}
