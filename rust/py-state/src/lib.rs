//! State, continuous-layers, priority, read-copy, and snapshot PyO3 bindings (`np-py-state`).

use pyo3::prelude::*;

mod continuous_layers_py;
mod control_layer;
mod layer_order_py;
mod priority_py;
mod python_compiled_activation;
mod python_current_base_power_counters;
mod python_current_face_keywords;
mod python_effect_shape;
mod python_effective_card_cache;
mod python_effective_card_cache_py;
mod python_entry_characteristic_plans;
mod python_entry_copy_identity;
mod python_entry_transition_results;
mod python_projection_delta;
mod python_read_copy;
mod python_semantic_snapshot;
mod python_victory_scope;
mod python_zone_transition_model;
mod state_based_py;

/// Register all `np-py-state` classes, functions, and constants on `_np_rules_native`.
pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        python_compiled_activation::prepared_activation_faces,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::lookup_cached_characteristic_scalar,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::project_cached_characteristic_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::project_owned_characteristic_fields,
        module
    )?)?;
    state_based_py::register(module)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::prepare_priority_pass,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::commit_priority_pass,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::priority_cast_candidate_objects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::is_unmodified_plain_land_cast_skip,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::assemble_priority_action_catalog,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::clone_priority_catalog_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::offer_uses_concealed_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        priority_py::python::filter_concealed_offers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::uncached_battlefield_catalog_ids,
        module
    )?)?;
    module.add_class::<python_zone_transition_model::ZoneTransitionModel>()?;
    module.add_class::<python_entry_characteristic_plans::EntryCharacteristicPlans>()?;
    module.add_class::<python_entry_copy_identity::EntryCopyIdentity>()?;
    module.add_class::<python_entry_transition_results::EntryTransitionResults>()?;
    module.add_class::<python_current_base_power_counters::CurrentBasePowerCounters>()?;
    module.add_class::<python_victory_scope::VictoryScope>()?;
    python_current_face_keywords::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_checkpoint_card_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_checkpoint_card_batch,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::borrow_turn_history_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::copy_player_checkpoint_fields,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::transaction::copy_transaction_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::materialize_catalog_record,
        module
    )?)?;
    module.add_class::<python_read_copy::PreparedCatalogRecord>()?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::prepare_catalog_record,
        module
    )?)?;
    module.add_class::<python_semantic_snapshot::SemanticSnapshotProof>()?;
    module.add_function(wrap_pyfunction!(
        python_semantic_snapshot::prepare_semantic_snapshot_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_activation::collect_compiled_activated_abilities,
        module
    )?)?;
    module.add_class::<python_effect_shape::DecodedEffectShape>()?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::read_decoded_effect_shape,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::contains_effect_shape,
        module
    )?)?;
    module.add(
        "PROJECTION_PACKET_ABI",
        python_projection_delta::PROJECTION_PACKET_ABI,
    )?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::begin_projection_packet,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::collect_activity_cards,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::finalize_projection_packet,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::diff_projection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::merge_projected_card_display,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::patch_projection,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_projection_delta::projected_oracle_prefixes,
        module
    )?)?;
    module.add_class::<python_compiled_activation::CompiledActivationModels>()?;
    continuous_layers_py::register(module)?;
    layer_order_py::register(module)?;
    module.add_function(wrap_pyfunction!(
        control_layer::evaluate_controller_map,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_read,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::copy_characteristic_mapping_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::same_ordered_objects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::read_characteristic_in_frame,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::read_active_characteristic_frame,
        module
    )?)?;
    module.add(
        "EFFECTIVE_CARD_CACHE_ABI",
        python_effective_card_cache_py::EFFECTIVE_CARD_CACHE_ABI,
    )?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_lookup,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_store,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_invalidate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effective_card_cache_py::effective_card_cache_stats,
        module
    )?)?;
    Ok(())
}
