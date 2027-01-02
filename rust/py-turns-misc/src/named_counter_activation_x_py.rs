pub mod python {
    #[pyo3::pyfunction(signature = (available, requested=None))]
    pub fn named_counter_activation_x(available: u64, requested: Option<u64>) -> Option<u64> {
        _np_rules_native::named_counter_activation_x::named_counter_activation_x(
            available, requested,
        )
    }
}
