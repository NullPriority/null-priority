pub(crate) mod python {
    use pyo3::prelude::*;

    #[pyfunction]
    #[pyo3(signature = (first, second, *, ordinal_links=false))]
    pub fn paired_kicker_extra_costs(
        first: _np_rules_native::paired_kicker::ManaPrice,
        second: _np_rules_native::paired_kicker::ManaPrice,
        ordinal_links: bool,
    ) -> Option<Vec<_np_rules_native::paired_kicker::PaidPrice>> {
        if ordinal_links {
            _np_rules_native::paired_kicker::ordinal_costs(first, second)
        } else {
            _np_rules_native::paired_kicker::paired_kicker_extra_costs(first, second)
        }
    }
}
