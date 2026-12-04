use std::collections::HashSet;
use wasm_bindgen::prelude::wasm_bindgen;

struct Subset<'a> {
    refs: HashSet<&'a str>,
    selected_count: usize,
    maximum: f64,
}

impl Subset<'_> {
    fn allows(&self, added: Option<&str>) -> bool {
        let additional = usize::from(added.is_some_and(|reference| self.refs.contains(reference)));
        (self.selected_count + additional) as f64 <= self.maximum
    }
}

#[wasm_bindgen(js_name = referenceSelectionIssues)]
pub fn reference_selection_issues(
    selected: Vec<String>,
    legal: Vec<String>,
    maximal: Vec<String>,
    distinct: bool,
    minimum: f64,
    maximum: f64,
    cardinalities: Option<Vec<f64>>,
    subset_refs: Vec<String>,
    subset_sizes: Vec<u32>,
    subset_maxima: Vec<f64>,
) -> Option<Vec<String>> {
    if subset_sizes.len() != subset_maxima.len() {
        return None;
    }
    let mut remaining = subset_refs.as_slice();
    let mut subsets = Vec::with_capacity(subset_sizes.len());
    for (size, maximum) in subset_sizes.into_iter().zip(subset_maxima) {
        let (refs, rest) = remaining.split_at_checked(size as usize)?;
        let refs: HashSet<&str> = refs.iter().map(String::as_str).collect();
        let selected_count = selected
            .iter()
            .filter(|reference| refs.contains(reference.as_str()))
            .count();
        subsets.push(Subset {
            refs,
            selected_count,
            maximum,
        });
        remaining = rest;
    }
    if !remaining.is_empty() {
        return None;
    }

    let count = selected.len() as f64;
    let selected_refs: HashSet<&str> = selected.iter().map(String::as_str).collect();
    let legal_refs: HashSet<&str> = legal.iter().map(String::as_str).collect();
    let fits_limits = subsets.iter().all(|subset| subset.allows(None));
    let needs_another = fits_limits
        && maximal.iter().any(|reference| {
            !selected_refs.contains(reference.as_str())
                && subsets.iter().all(|subset| subset.allows(Some(reference)))
        });
    let issues = [
        (
            cardinalities.is_some_and(|sizes| !sizes.contains(&count)),
            "cardinality",
        ),
        (
            distinct && selected_refs.len() != selected.len(),
            "distinct",
        ),
        (count < minimum, "minimum"),
        (count > maximum, "maximum"),
        (!selected_refs.is_subset(&legal_refs), "unavailable"),
        (!fits_limits, "subset"),
        (needs_another, "maximal"),
    ];
    Some(
        issues
            .into_iter()
            .filter(|(applies, _)| *applies)
            .map(|(_, issue)| issue.to_owned())
            .collect(),
    )
}
