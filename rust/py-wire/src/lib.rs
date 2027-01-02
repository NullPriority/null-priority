//! PyO3 bindings for wire serialization, canonicalization, protection, fragments, and prefiltering.

#![recursion_limit = "256"]

use pyo3::prelude::*;

mod c8_turn_results;
mod capability_closure_py;
mod generated_wire_py;
mod harness_py;
mod opponent_player_protection;
mod python_ability_fragment_models;
mod python_ability_fragments;
mod python_canonical_wire;
mod python_compiled_fragment_selection;
mod python_deck;
mod python_declaration_wire;
mod python_evidence;
mod python_frozen_value;
mod python_oracle_selection;
mod python_protection;
mod python_protection_fragments;
mod python_regex_prefilter;
mod python_relative_exile_protection;
mod python_resolution_choice_wires;
mod python_saved_deck_card;
mod python_static_presence;
mod python_temporary_interaction_compiler;
mod python_temporary_interaction_shapes;
mod python_temporary_interactions;

pub fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::clone_plain_json,
        module
    )?)?;
    opponent_player_protection::register(module)?;
    c8_turn_results::register(module)?;
    python_resolution_choice_wires::register(module)?;
    python_regex_prefilter::register(module)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::resolve_saved_deck_card,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::saved_deck_artwork_faces,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_saved_deck_card::project_saved_token_oracles,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::ordered_record_json_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::pack_plain_journal_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::index_static_effect_sources,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::select_eligible_static_effects,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::effects_remove_static_components,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::compiled_fragment_scopes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::prepare_oracle_program_bucket,
        module
    )?)?;
    module.add_class::<python_relative_exile_protection::RelativeExileProtection>()?;
    module.add_class::<python_protection::TypedProtection>()?;
    module.add_class::<python_protection_fragments::ProtectionFragments>()?;
    module.add_class::<python_ability_fragment_models::AbilityFragmentModels>()?;
    module.add_class::<python_temporary_interactions::TemporaryInteractions>()?;
    module.add_class::<python_temporary_interaction_shapes::TemporaryInteractionShapes>()?;
    module.add_class::<python_temporary_interaction_compiler::TemporaryInteractionCompiler>()?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_applicable_static_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::prepare_oracle_program_groups,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_oracle_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_oracle_selection::select_scoped_oracle_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::is_exact_rules_json,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::freeze_rules_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::initialize_frozen_map,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::convert_builtin_action_json,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_ability_fragment_dicts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::wire_declaration_predicate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::wire_declaration_restriction,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::is_source_controller_hand_size_attack_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_declaration_wire::declaration_stat_matches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::compiled_fragment_dicts_without_scope,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::encode_ability_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::decode_ability_fragment,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_ability_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_ability_fragments::canonical_static_component_parts,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_frozen_value::thaw_frozen_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_json_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_frozen_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_semantic_handler_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_semantic_program_map,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::split_static_component_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::read_battlefield_static_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::annotation_planes_absent,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::static_component_program_present,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_static_presence::plain_static_component_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::stock_static_catalog_is_empty,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::merge_compiled_fragment_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_fragment_selection::merge_current_static_oracle_programs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::rules_descriptor_cache_key,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::activation_descriptor_key,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::read_compiled_descriptor,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_sealed_bytes,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::pack_cached_sealed_journal_prefix,
        module
    )?)?;
    module.add_class::<capability_closure_py::CapabilityGraph>()?;
    module.add_class::<capability_closure_py::CapabilitySourceManifest>()?;
    module.add_function(wrap_pyfunction!(
        python_evidence::packed_evidence_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_deck::commander_inventory_legal,
        module
    )?)?;
    #[cfg(windows)]
    module.add_function(wrap_pyfunction!(
        python_deck::face_source_stamps_match,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_json,
        module
    )?)?;
    generated_wire_py::python::install(module)?;
    module.add_function(wrap_pyfunction!(
        harness_py::native_harness_price_kind,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        harness_py::native_infinity_end_step_blink_matches,
        module
    )?)?;
    Ok(())
}
