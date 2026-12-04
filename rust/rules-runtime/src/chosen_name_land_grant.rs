//! Live Land recipients that have an independently resolved public name.

use std::collections::BTreeSet;

type Identity = (String, String);
type LandFacts = (String, String, bool, Vec<String>);

pub fn chosen_name_lands(chosen_name: &str, objects: Vec<LandFacts>) -> Option<Vec<Identity>> {
    if chosen_name.is_empty() {
        return None;
    }
    let mut seen = BTreeSet::new();
    let mut recipients = BTreeSet::new();
    for (physical, logical, land, names) in objects {
        if physical.is_empty() || logical.is_empty() || !seen.insert(physical.clone()) {
            return None;
        }
        if land && names.iter().any(|name| name == chosen_name) {
            recipients.insert((physical, logical));
        }
    }
    Some(recipients.into_iter().collect())
}

#[cfg(feature = "python")]
pub mod python {
    #[pyo3::pyfunction]
    pub fn chosen_name_lands(
        chosen_name: &str,
        objects: Vec<super::LandFacts>,
    ) -> Option<Vec<super::Identity>> {
        super::chosen_name_lands(chosen_name, objects)
    }
}

#[cfg(test)]
mod tests {
    use super::chosen_name_lands;

    #[test]
    fn requires_both_the_live_type_and_public_name() {
        let object = |id: &str, land, name: &str| {
            (id.into(), format!("{id}:current"), land, vec![name.into()])
        };
        assert_eq!(
            chosen_name_lands(
                "slate crossing",
                vec![
                    object("z", true, "slate crossing"),
                    object("a", true, "slate crossing"),
                    object("b", false, "slate crossing"),
                    object("c", true, "old name"),
                ]
            ),
            Some(vec![
                ("a".into(), "a:current".into()),
                ("z".into(), "z:current".into())
            ]),
        );
        assert_eq!(
            chosen_name_lands(
                "slate crossing",
                vec![
                    object("z", true, "slate crossing"),
                    object("z", true, "slate crossing"),
                ]
            ),
            None
        );
    }
}
