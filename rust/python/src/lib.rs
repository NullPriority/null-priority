//! Python extension crate (`np-python`, cdylib module `_np_rules_native`).
//!
//! Restores the complete pre-extraction `_np_rules_native` PyO3 contract
//! (all 44 ABI constants, 41 non-ABI constants, 1,308 functions, 97 classes,
//! and `NativeGameCatalog`/`NativeGame` behind `native-game`) over the pure-Rust
//! `np-rules-native` engine crate and domain PyO3 sub-crates.

#![recursion_limit = "256"]
#![allow(unused_imports)] // Preserves module-level re-exports across extracted PyO3 crates.

use pyo3::prelude::*;
use pyo3::types::{PyAny, PyDict, PyString, PyTuple, PyType};

mod generated_decoders_py;
mod generated_intent_dispatch;
mod generated_rules_py;
#[cfg(feature = "native-game")]
mod python_game;
pub use np_python_bridge::python_recursion;
pub use np_python_bridge::python_scalar_bridge;
pub use np_python_bridge::small_cardinal;

#[pyfunction]
fn native_paid_counter_price(x: u32) -> Option<u32> {
    _np_rules_native::variable_counter_allocation::counter_payment(x, 2).map(|payment| payment.generic)
}

#[pyfunction]
fn native_counter_slots(total: u32, shares: Vec<u32>, live: Vec<bool>) -> Option<Vec<Option<u32>>> {
    _np_rules_native::variable_counter_allocation::counter_slots(total, &shares, &live)
}

#[pymodule(name = "_np_rules_native")]
fn np_rules_native_module(module: &Bound<'_, PyModule>) -> PyResult<()> {
    #[cfg(feature = "native-game")]
    python_game::register(module)?;

    module.add_function(wrap_pyfunction!(native_paid_counter_price, module)?)?;
    module.add_function(wrap_pyfunction!(native_counter_slots, module)?)?;

    np_py_combat::register(module)?;
    np_py_costs::register(module)?;
    np_py_scalars_targets::register(module)?;
    np_py_spells::register(module)?;
    np_py_state::register(module)?;
    np_py_tokens_destroy::register(module)?;
    np_py_turns_misc::register(module)?;
    np_py_wire::register(module)?;
    np_py_zones::register(module)?;

    module.add("LOCKED_EFFECTS_ABI", 1)?;
    module.add("SCOPED_LAYER_CACHE_ABI", 3)?;
    module.add("CONVOKE_SEARCH_ABI", 3)?;
    module.add(
        "CONVOKE_MANA_KEYS",
        PyTuple::new(module.py(), _np_rules_native::convoke::MANA_KEYS)?,
    )?;
    module.add(
        "CONVOKE_PAYMENT_SYMBOLS",
        PyTuple::new(module.py(), _np_rules_native::convoke::PAYMENT_SYMBOLS)?,
    )?;
    module.add("MANA_SEARCH_ABI", 3)?;
    module.add(
        "MANA_SEARCH_COLORS",
        PyTuple::new(module.py(), _np_rules_native::mana_search::COLORS)?,
    )?;
    module.add("MANA_FUNDING_BUNDLES_ABI", 1)?;
    module.add("ORDINARY_MANA_PAYMENT_ABI", 1)?;
    module.add("UNIT_MANA_QUOTE_ABI", 1)?;
    module.add("TRIGGERED_MANA_CHOICE_ABI", 1)?;
    module.add("TARGET_ASSIGNMENT_ABI", 1)?;
    module.add("LINKED_TARGET_PAIR_ABI", 1)?;
    module.add("COMMAND_WIRE_ABI", 1)?;
    module.add("GENERATED_RULES_ABI", 2)?;
    module.add("GENERATED_WIRE_ABI", 1)?;
    module.add("GENERATED_DECODERS_ABI", 1)?;
    module.add("CHARACTERISTIC_READ_COPY_ABI", 2)?;
    module.add("FROZEN_SLOT_SNAPSHOT_ABI", 1)?;
    module.add("SELECTIVE_CHARACTERISTIC_ABI", 2)?;
    module.add("ORACLE_PROGRAM_SELECTION_ABI", 2)?;
    module.add("TRANSACTION_SNAPSHOT_ABI", 1)?;
    module.add("EMPTY_TRANSACTION_CARD_FIELDS_ABI", 1)?;
    module.add("CATALOG_READ_ABI", 1)?;
    module.add("THAW_FROZEN_VALUE_ABI", 2)?;
    module.add("FREEZE_RULES_VALUE_ABI", 1)?;
    module.add("ABILITY_FRAGMENT_ORDER_ABI", 3)?;
    module.add("CANONICAL_WIRE_ABI", 1)?;
    module.add("CANONICAL_BYTES_ABI", 1)?;
    module.add("CANONICAL_SEALED_ABI", 1)?;
    module.add("ACTIVATION_DESCRIPTOR_ABI", 1)?;
    module.add("RULES_DESCRIPTOR_CACHE_ABI", 1)?;
    module.add("STATIC_COMPONENT_PRESENCE_ABI", 2)?;
    module.add("OBJECT_QUERY_ABI", 8)?;
    module.add("OBSERVER_INTEREST_ABI", 1)?;
    module.add("PROJECTION_DELTA_ABI", 1)?;
    module.add("CAPABILITY_CLOSURE_ABI", 1)?;
    generated_intent_dispatch::install(module)?;
    module.add("PUBLIC_POWER_TOTALS_ABI", 3)?;
    module.add_function(wrap_pyfunction!(python::public_power_totals, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::public_characteristic_reduce,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python::greatest_mana_value_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(python::public_seat_count_compare, module)?)?;
    module.add_function(wrap_pyfunction!(python::public_seat_counts, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::count_characteristic_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(python::object_query_positions, module)?)?;
    module.add("AFFECTED_PERMANENTS_ABI", 1)?;
    module.add_function(wrap_pyfunction!(python::select_affected_positions, module)?)?;
    module.add_function(wrap_pyfunction!(python::object_query_count, module)?)?;
    module.add_class::<python::ProgramInterest>()?;
    module.add_class::<python::LockedEffects>()?;
    module.add("ORDERED_FIXED_MANA_ABI", 1)?;
    module.add_function(wrap_pyfunction!(python::validated_command_fields, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::activation_end_combat_step_permitted,
        module
    )?)?;
    generated_rules_py::install(module)?;
    generated_decoders_py::python::install(module)?;
    Ok(())
}

mod python {
    use _np_rules_native::battlefield::{self, Plan, Row};
    use _np_rules_native::command;
    use _np_rules_native::locked_effects::LockedEffectIndex;
    use _np_rules_native::object_query::StaticQuery;
    use _np_rules_native::observer_interest::ObserverInterest;
    use np_py_combat::affected_permanents_py;
    use np_py_combat::object_query_py::{self, ObjectQueryPlan};
    use pyo3::prelude::*;
    use pyo3::types::{PyDict, PyInt, PyString, PyTuple, PyType};

    #[pyclass(frozen)]
    pub struct ProgramInterest(ObserverInterest);

    #[pymethods]
    impl ProgramInterest {
        #[new]
        fn new(oracles: Vec<String>) -> Self {
            Self(ObserverInterest::prepare(oracles))
        }

        fn contains(&self, oracle: &str) -> bool {
            self.0.contains(oracle)
        }
    }

    #[pyfunction]
    pub fn count_characteristic_matches(
        rows: Vec<(Row, bool)>,
        plans: Vec<(Plan, Option<bool>)>,
    ) -> usize {
        rows.iter()
            .filter(|(row, token)| {
                plans.iter().any(|(plan, required_token)| {
                    required_token.is_none_or(|expected| expected == *token)
                        && battlefield::matches(row, plan)
                })
            })
            .count()
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan=None, frozen_map_type=None))]
    pub fn public_power_totals<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: Option<PyRef<'_, ObjectQueryPlan>>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<(i64, usize)> {
        np_py_combat::python_power_aggregate::public_power_totals_from_rows(
            rows,
            row_type,
            plan.as_ref().map(|p| &p.0),
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, stat, reduction, min_value=None, frozen_map_type=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn public_characteristic_reduce<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        stat: u8,
        reduction: u8,
        min_value: Option<i64>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<i64> {
        np_py_combat::python_power_aggregate::public_characteristic_reduce_from_rows(
            rows,
            row_type,
            &plan.0,
            stat,
            reduction,
            min_value,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, frozen_map_type=None))]
    pub fn greatest_mana_value_positions<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        np_py_combat::python_power_aggregate::greatest_mana_value_positions_from_rows(
            rows,
            row_type,
            &plan.0,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, controller, active_seats, cmp_mode, frozen_map_type=None))]
    #[allow(clippy::too_many_arguments)]
    pub fn public_seat_count_compare<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        controller: &str,
        active_seats: &Bound<'py, PyTuple>,
        cmp_mode: u8,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<usize> {
        np_py_combat::python_power_aggregate::public_seat_count_compare_from_rows(
            rows,
            row_type,
            &plan.0,
            controller,
            active_seats,
            cmp_mode,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plan, seats, frozen_map_type=None))]
    pub fn public_seat_counts<'py>(
        rows: &Bound<'py, PyAny>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        seats: &Bound<'py, PyTuple>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        np_py_combat::python_power_aggregate::public_seat_counts_from_rows(
            rows,
            row_type,
            &plan.0,
            seats,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, query, frozen_map_type=None))]
    pub fn object_query_positions<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        query: PyRef<'_, ObjectQueryPlan>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<Vec<usize>> {
        object_query_py::query_positions_from_rows(rows, row_type, &query.0, frozen_map_type)
    }

    #[pyfunction]
    #[pyo3(signature = (
        rows,
        row_type,
        plan,
        actor,
        active_seats,
        apnap_order,
        controller_relation,
        target_controller,
        exclude_source,
        source_ref,
        mana_value_filter,
        missing_color,
        random_survivor,
        reached_seats,
        frozen_map_type=None,
    ))]
    #[allow(clippy::too_many_arguments)]
    pub fn select_affected_positions<'py>(
        py: Python<'py>,
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        plan: PyRef<'_, ObjectQueryPlan>,
        actor: &str,
        active_seats: &Bound<'py, PyTuple>,
        apnap_order: &Bound<'py, PyTuple>,
        controller_relation: u8,
        target_controller: Option<&str>,
        exclude_source: bool,
        source_ref: Option<&str>,
        mana_value_filter: Option<(u8, u64)>,
        missing_color: bool,
        random_survivor: Option<&str>,
        reached_seats: Option<&Bound<'py, PyTuple>>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> PyResult<Option<Vec<usize>>> {
        affected_permanents_py::select_affected_positions_from_rows(
            py,
            rows,
            row_type,
            &plan.0,
            actor,
            active_seats,
            apnap_order,
            controller_relation,
            target_controller,
            exclude_source,
            source_ref,
            mana_value_filter,
            missing_color,
            random_survivor,
            reached_seats,
            frozen_map_type,
        )
    }

    #[pyfunction]
    #[pyo3(signature = (rows, row_type, plans, frozen_map_type=None))]
    pub fn object_query_count<'py>(
        rows: &Bound<'py, PyTuple>,
        row_type: &Bound<'py, PyType>,
        plans: &Bound<'py, PyTuple>,
        frozen_map_type: Option<&Bound<'py, PyType>>,
    ) -> Option<usize> {
        let mut refs = Vec::with_capacity(plans.len());
        for item in plans.iter() {
            refs.push(item.extract::<PyRef<'_, ObjectQueryPlan>>().ok()?);
        }
        let queries: Vec<&StaticQuery> = refs.iter().map(|plan| &plan.0).collect();
        object_query_py::query_count_from_rows(rows, row_type, &queries, frozen_map_type)
    }

    #[pyfunction]
    pub fn activation_end_combat_step_permitted(phase: &str, step: &str) -> bool {
        _np_rules_native::priority::activation_end_combat_step_permitted(phase, step)
    }

    #[pyfunction]
    pub fn validated_command_fields<'py>(
        value: &Bound<'py, PyDict>,
    ) -> Option<(
        String,
        String,
        String,
        String,
        String,
        String,
        i64,
        Bound<'py, PyDict>,
    )> {
        if value.len() != command::FIELD_COUNT {
            return None;
        }
        let field = |name: &str| -> Option<String> {
            let field = value.get_item(name).ok()??;
            field
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)
        };
        let version = field("protocol_version")?;
        let id = field("command_id")?;
        let game = field("game_id")?;
        let decision = field("decision_id")?;
        let action = field("action_id")?;
        let capability = field("capability")?;
        let revision = value.get_item("expected_view_revision").ok()??;
        let revision = revision.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let choices = value
            .get_item("choices")
            .ok()??
            .cast_into_exact::<PyDict>()
            .ok()?;
        if version != command::VERSION
            || revision < 0
            || !command::command_id_is_valid(&id)
            || !command::wire_string_is_valid(&game, command::GAME_ID)
            || !command::wire_string_is_valid(&decision, command::DECISION_ID)
            || !command::wire_string_is_valid(&action, command::ACTION_ID)
            || !command::wire_string_is_valid(&capability, command::CAPABILITY)
        {
            return None;
        }
        Some((
            version, game, id, decision, action, capability, revision, choices,
        ))
    }

    #[pyclass(frozen)]
    pub struct LockedEffects(LockedEffectIndex);

    #[pymethods]
    impl LockedEffects {
        #[new]
        fn new(effects: Vec<Vec<(String, String)>>) -> Self {
            Self(LockedEffectIndex::prepare(effects))
        }

        fn lookup(&self, object_id: &str, incarnation: &str) -> Vec<usize> {
            self.0.lookup(object_id, incarnation).to_vec()
        }

        #[pyo3(signature = (effects, object_id, incarnation, effect_type, duration_slots, copy_layer=None))]
        fn lookup_with_stock_duration_slots<'py>(
            &self,
            effects: &Bound<'py, PyTuple>,
            object_id: &Bound<'py, PyString>,
            incarnation: &Bound<'py, PyString>,
            effect_type: &Bound<'py, PyType>,
            duration_slots: &Bound<'py, PyTuple>,
            copy_layer: Option<&Bound<'py, PyAny>>,
        ) -> PyResult<Option<Bound<'py, PyTuple>>> {
            let (Ok(object_id), Ok(incarnation)) = (object_id.to_str(), incarnation.to_str())
            else {
                return Ok(None);
            };
            let positions = self.0.lookup(object_id, incarnation);
            let py = effects.py();
            if positions.is_empty() {
                return Ok(Some(PyTuple::empty(py)));
            }
            if !effect_type.is_exact_instance_of::<PyType>() || duration_slots.len() != 2 {
                return Ok(None);
            }
            let bases = effect_type.bases();
            if bases.len() != 1 || !bases.get_item(0)?.is(&py.get_type::<PyAny>()) {
                return Ok(None);
            }
            let namespace = effect_type.getattr(pyo3::intern!(py, "__dict__"))?;
            let source_slot = duration_slots.get_item(0)?;
            let attachment_slot = duration_slots.get_item(1)?;
            if namespace.contains(pyo3::intern!(py, "__getattribute__"))?
                || namespace.contains(pyo3::intern!(py, "__getattr__"))?
                || !namespace
                    .get_item(pyo3::intern!(py, "duration_source"))
                    .is_ok_and(|member| member.is(&source_slot))
                || !namespace
                    .get_item(pyo3::intern!(py, "attachment_duration"))
                    .is_ok_and(|member| member.is(&attachment_slot))
            {
                return Ok(None);
            }
            let mut selected = Vec::with_capacity(positions.len());
            for &position in positions {
                let effect = effects.get_item(position)?;
                if !effect.get_type().is(effect_type)
                    || !effect
                        .getattr(pyo3::intern!(py, "duration_source"))?
                        .is_none()
                    || !effect
                        .getattr(pyo3::intern!(py, "attachment_duration"))?
                        .is_none()
                {
                    return Ok(None);
                }
                selected.push(effect);
            }
            if let Some(copy_layer) = copy_layer {
                // Run comparisons only after all duration slots are proven inert.
                let mut copies = Vec::new();
                for effect in selected {
                    if effect.getattr(pyo3::intern!(py, "layer"))?.eq(copy_layer)? {
                        copies.push(effect);
                    }
                }
                selected = copies;
            }
            PyTuple::new(py, selected).map(Some)
        }
    }

}
