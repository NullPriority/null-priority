pub(crate) mod python {
    use _np_rules_native::navigator_search::*;
    use pyo3::prelude::*;
    use pyo3::types::{PyInt, PyList, PyTuple};

    fn integer<T: TryFrom<i64>>(item: &Bound<'_, PyAny>) -> Option<T> {
        if !item.is_exact_instance_of::<PyInt>() {
            return None;
        }
        T::try_from(item.extract::<i64>().ok()?).ok()
    }

    // Bound both dimensions before copying. Do not run arbitrary iterable,
    // integer-conversion or indexing hooks supplied by callers.
    fn rows<T>(
        value: &Bound<'_, PyAny>,
        limit: usize,
        item: impl Fn(&Bound<'_, PyAny>) -> Option<T>,
    ) -> Option<Vec<T>> {
        if !value.is_exact_instance_of::<PyList>() && !value.is_exact_instance_of::<PyTuple>() {
            return None;
        }
        let n = value.len().ok()?;
        if n > limit {
            return None;
        }
        (0..n).map(|i| item(&value.get_item(i).ok()?)).collect()
    }

    /// Rank compact offered-play indices only. Invalid facts return ([], 0, True).
    #[pyfunction(name = "navigator_search")]
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn rank(
        py: Python<'_>,
        scores: &Bound<'_, PyAny>,
        prices: &Bound<'_, PyAny>,
        floating: &Bound<'_, PyAny>,
        sources: &Bound<'_, PyAny>,
        conflicts: &Bound<'_, PyAny>,
        rewards: &Bound<'_, PyAny>,
        future: &Bound<'_, PyAny>,
        max_nodes: &Bound<'_, PyAny>,
        depth: &Bound<'_, PyAny>,
        width: &Bound<'_, PyAny>,
        keep: &Bound<'_, PyAny>,
    ) -> Ranking {
        let parse = || {
            let offers = Offers {
                scores: rows(scores, PLAYS, integer)?,
                prices: rows(prices, PLAYS, |p| rows(p, COLORS + 1, integer))?,
                floating: rows(floating, COLORS, integer)?,
                sources: rows(sources, SOURCES, integer)?,
                conflicts: rows(conflicts, PLAYS, integer)?,
                rewards: rows(rewards, PLAYS, |r| rows(r, PLAYS, integer))?,
                future: rows(future, PLAYS, |r| rows(r, PLAYS, integer))?,
            };
            let limits = Limits {
                max_nodes: integer(max_nodes)?,
                depth: integer(depth)?,
                width: integer(width)?,
                keep: integer(keep)?,
            };
            Some((offers, limits))
        };
        let Some((offers, limits)) = parse() else {
            return INVALID;
        };
        py.detach(move || search(offers, limits))
    }
}
