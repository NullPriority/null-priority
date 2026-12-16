//! Private role memberships and an injective assignment for the chosen subset.
#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg_attr(feature = "python", pyfunction)]
fn paired_land_search_roles(rows: Vec<(String, Vec<String>)>) -> (Vec<Vec<String>>, bool) {
    let roles: Vec<Vec<String>> = rows
        .iter()
        .map(|(_, types)| {
            ["forest", "plains"]
                .into_iter()
                .filter(|role| types.iter().any(|value| value.as_str() == *role))
                .map(String::from)
                .collect()
        })
        .collect();
    let legal = match roles.as_slice() {
        [] => true,
        [one] => !one.is_empty(),
        [a, b] => rows[0].0 != rows[1].0 && a.iter().any(|x| b.iter().any(|y| x != y)),
        _ => false,
    };
    (roles, legal)
}

#[cfg(feature = "python")]
pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(paired_land_search_roles, module)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn distinct_subtype_slots() {
        let dual = ("a".into(), vec!["forest".into(), "plains".into()]);
        let forest: (String, Vec<String>) = ("b".into(), vec!["forest".into()]);
        assert!(paired_land_search_roles(vec![dual.clone(), forest.clone()]).1);
        assert!(!paired_land_search_roles(vec![dual.clone(), dual]).1);
        assert!(!paired_land_search_roles(vec![("c".into(), forest.1.clone()), forest]).1);
    }
}
