pub mod battlefield;
pub mod canonical_wire;
pub mod capability_closure;
pub mod chosen_name_land_grant;
pub mod command;
pub mod commander_entry_counter_riders;
pub mod continuous_layers;
pub mod convoke;
#[rustfmt::skip]
pub mod generated_decoders;
pub mod committed_damage_riders;
pub mod experience_quantities;
pub mod experience_wards;
#[allow(unused_parens)]
pub mod generated_rules;
#[allow(unused_imports, dead_code)]
pub mod generated_wire;
pub mod layer_order;
pub mod linked_emblem_play;
pub mod locked_effects;
pub mod mana_search;
pub mod named_counter_activation_x;
pub mod object_query;
pub mod observer_interest;
pub mod ordered_mana;
pub mod paired_kicker;
pub mod priority;
pub mod projection_delta;
pub mod stat_operations;
pub mod state_based;
pub mod target_matching;
pub mod triggered_mana_variants;

#[cfg(feature = "python")]
mod python_compiled_activation;
#[cfg(feature = "python")]
mod python_oracle_selection;
#[cfg(feature = "python")]
mod python_read_copy;
#[cfg(feature = "python")]
mod python_recursion;

#[cfg(feature = "python")]
mod python_ability_fragments;
#[cfg(feature = "python")]
mod python_compiled_fragment_selection;
#[cfg(feature = "python")]
mod python_declaration_wire;
#[cfg(feature = "python")]
mod python_effect_shape;
#[cfg(feature = "python")]
mod python_frozen_value;
#[cfg(feature = "python")]
mod python_static_presence;

#[cfg(feature = "python")]
mod python_canonical_wire;

#[cfg(feature = "python")]
mod python_cost_choice_wire;
#[cfg(feature = "python")]
mod python_semantic_snapshot;

#[cfg(feature = "python")]
mod python_projection_delta;

#[cfg(feature = "python")]
mod python_power_aggregate;

#[cfg(feature = "python")]
mod python_mana_pricing;

#[cfg(feature = "python")]
mod python_unit_mana;

#[cfg(feature = "python")]
mod python_committed_tap;
#[cfg(feature = "python")]
mod python_discard_shortfall;

#[cfg(feature = "python")]
mod generated_intent_dispatch;

#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::types::PyTuple;

#[cfg(feature = "python")]
#[pymodule]
fn _quorune_rules_native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("STATE_BASED_ABI", 1)?;
    module.add("LOCKED_EFFECTS_ABI", 1)?;
    module.add("SCOPED_LAYER_CACHE_ABI", 3)?;
    module.add("CONVOKE_SEARCH_ABI", 3)?;
    module.add(
        "CONVOKE_MANA_KEYS",
        PyTuple::new(module.py(), convoke::MANA_KEYS)?,
    )?;
    module.add(
        "CONVOKE_PAYMENT_SYMBOLS",
        PyTuple::new(module.py(), convoke::PAYMENT_SYMBOLS)?,
    )?;
    module.add_function(wrap_pyfunction!(python::convoke_remainders, module)?)?;
    module.add_class::<convoke::ConvokeSearch>()?;
    module.add_function(wrap_pyfunction!(python::convoke_search, module)?)?;
    module.add("MANA_SEARCH_ABI", 3)?;
    module.add(
        "MANA_SEARCH_COLORS",
        PyTuple::new(module.py(), mana_search::COLORS)?,
    )?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::select_unit_mana_sources,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::unrestricted_snow_payment,
        module
    )?)?;
    module.add("MANA_FUNDING_BUNDLES_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        commander_entry_counter_riders::python::commander_entry_counter_riders,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        named_counter_activation_x::python::named_counter_activation_x,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        chosen_name_land_grant::python::chosen_name_lands,
        module
    )?)?;
    module.add_class::<python_unit_mana::ExactManaPayments>()?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::exact_mana_payments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::exact_mana_payments_from_demand,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::ordered_fixed_mana_from_fields,
        module
    )?)?;
    module.add("ORDINARY_MANA_PAYMENT_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::pay_ordinary_mana,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_mana_pricing::reduce_ordinary_mana_dict,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_mana_pricing::stock_ordinary_activation_prices,
        module
    )?)?;
    module.add("UNIT_MANA_QUOTE_ABI", 1)?;
    module.add_class::<python_unit_mana::PreparedUnitManaQuote>()?;
    module.add_class::<python_unit_mana::PreparedFixedManaQuote>()?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::prepare_fixed_mana_quote,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_unit_mana::prepare_unit_mana_quote,
        module
    )?)?;
    module.add("TRIGGERED_MANA_CHOICE_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        triggered_mana_variants::triggered_mana_choices,
        module
    )?)?;
    module.add("TARGET_ASSIGNMENT_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        target_matching::python::target_assignment_feasible,
        module
    )?)?;
    module.add("LINKED_TARGET_PAIR_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        target_matching::python::same_controller_target_pair,
        module
    )?)?;
    module.add("COMMAND_WIRE_ABI", 1)?;
    module.add("GENERATED_RULES_ABI", 2)?;
    module.add("GENERATED_WIRE_ABI", 1)?;
    module.add("GENERATED_DECODERS_ABI", 1)?;
    module.add("CHARACTERISTIC_READ_COPY_ABI", 2)?;
    module.add("SELECTIVE_CHARACTERISTIC_ABI", 2)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::lookup_cached_characteristic_scalar,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::project_cached_characteristic_fields,
        module
    )?)?;
    module.add("ORACLE_PROGRAM_SELECTION_ABI", 2)?;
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
    module.add("TRANSACTION_SNAPSHOT_ABI", 1)?;
    module.add("EMPTY_TRANSACTION_CARD_FIELDS_ABI", 1)?;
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
    module.add("CATALOG_READ_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::materialize_catalog_record,
        module
    )?)?;
    module.add_class::<python_read_copy::PreparedCatalogRecord>()?;
    module.add_function(wrap_pyfunction!(
        python_read_copy::prepare_catalog_record,
        module
    )?)?;
    module.add("THAW_FROZEN_VALUE_ABI", 2)?;
    module.add("FREEZE_RULES_VALUE_ABI", 1)?;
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
    module.add("ABILITY_FRAGMENT_ORDER_ABI", 3)?;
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
    module.add("CANONICAL_WIRE_ABI", 1)?;
    module.add("CANONICAL_BYTES_ABI", 1)?;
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
        python_semantic_snapshot::prepare_semantic_snapshot_rows,
        module
    )?)?;
    module.add("CANONICAL_SEALED_ABI", 1)?;
    module.add("ACTIVATION_DESCRIPTOR_ABI", 1)?;
    module.add_function(wrap_pyfunction!(
        python_compiled_activation::collect_compiled_activated_abilities,
        module
    )?)?;
    module.add("RULES_DESCRIPTOR_CACHE_ABI", 1)?;
    module.add_class::<python_effect_shape::DecodedEffectShape>()?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::read_decoded_effect_shape,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_effect_shape::contains_effect_shape,
        module
    )?)?;
    module.add("STATIC_COMPONENT_PRESENCE_ABI", 2)?;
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
        python_cost_choice_wire::wire_activation_cost_choice,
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
    module.add("OBJECT_QUERY_ABI", 7)?;
    module.add("OBSERVER_INTEREST_ABI", 1)?;
    module.add("PROJECTION_DELTA_ABI", 1)?;
    module.add("CAPABILITY_CLOSURE_ABI", 1)?;
    module.add_class::<capability_closure::CapabilityGraph>()?;
    module.add_class::<capability_closure::CapabilitySourceManifest>()?;
    generated_intent_dispatch::install(module)?;
    module.add("PUBLIC_POWER_TOTALS_ABI", 2)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::public_power_totals,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::greatest_power_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_power_aggregate::numeric_creature_positions,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python::count_characteristic_matches,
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
    module.add_class::<python::ObjectTable>()?;
    module.add_class::<python::ObjectQueryPlan>()?;
    module.add_class::<python::ProgramInterest>()?;
    module.add_function(wrap_pyfunction!(
        python_canonical_wire::canonical_json,
        module
    )?)?;
    module.add("CONTINUOUS_LAYERS_SCHEMA", continuous_layers::LAYER_SCHEMA)?;
    module.add(
        "CONTINUOUS_LAYER_OPERATIONS",
        continuous_layers::LAYER_OPERATIONS.to_vec(),
    )?;
    module.add_class::<python::LockedEffects>()?;
    module.add_class::<python_compiled_activation::CompiledActivationModels>()?;
    module.add_class::<continuous_layers::Vocabulary>()?;
    module.add_class::<continuous_layers::LayerProgram>()?;
    module.add_function(wrap_pyfunction!(layer_order::order_layer_effects, module)?)?;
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
    module.add_function(wrap_pyfunction!(python::evaluate_state_based, module)?)?;
    module.add_function(wrap_pyfunction!(python::select_mana_sources, module)?)?;
    module.add("ORDERED_FIXED_MANA_ABI", 1)?;
    module.add_function(wrap_pyfunction!(python::ordered_fixed_mana, module)?)?;
    module.add_function(wrap_pyfunction!(python::validated_command_fields, module)?)?;
    module.add_function(wrap_pyfunction!(
        python::activation_end_combat_step_permitted,
        module
    )?)?;
    generated_rules::python::install(module)?;
    generated_wire::python::install(module)?;
    generated_decoders::python::install(module)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers::evaluate_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers::evaluate_cached_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers::evaluate_scoped_layers,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        continuous_layers::evaluate_layer_fragments,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_committed_tap::committed_tap_transition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        committed_damage_riders::python::committed_allocated_damage_recipients,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        linked_emblem_play::python::linked_emblem_play_authorized,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        paired_kicker::python::paired_kicker_extra_costs,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_quantities::python::experience_stat_delta,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_quantities::python::experience_spell_qualifies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        python_discard_shortfall::discard_shortfall_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        experience_wards::python::experience_ward_generic_price,
        module
    )?)?;
    Ok(())
}

#[cfg(feature = "python")]
mod python {
    use crate::battlefield::{self, Plan, Row};
    use crate::command;
    use crate::convoke;
    use crate::locked_effects::LockedEffectIndex;
    use crate::mana_search::{self, Choice, Demand, Pool, Source};
    use crate::object_query::{self, ObjectFacts, StaticQuery};
    use crate::observer_interest::ObserverInterest;
    use crate::ordered_mana::{self, FundingMode, OrderedStep};
    use crate::state_based::{ObjectSnapshot, PermanentSnapshot, evaluate};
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

    #[pyclass(frozen)]
    pub struct ObjectTable(Vec<ObjectFacts>);

    #[pyclass(frozen)]
    pub struct ObjectQueryPlan(StaticQuery);

    #[pymethods]
    impl ObjectQueryPlan {
        #[new]
        fn new(query: StaticQuery) -> Self {
            Self(query)
        }
    }

    #[pymethods]
    impl ObjectTable {
        #[new]
        fn new(rows: Vec<ObjectFacts>) -> Self {
            Self(rows)
        }

        fn select(&self, query: PyRef<'_, ObjectQueryPlan>) -> Vec<usize> {
            object_query::select(&self.0, &query.0)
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
    pub fn convoke_remainders(
        base: convoke::Mana,
        colors: Vec<u8>,
    ) -> Option<convoke::Assignments> {
        convoke::remainders(base, &colors)
    }

    #[pyfunction]
    pub fn convoke_search(base: convoke::Mana, colors: Vec<u8>) -> Option<convoke::ConvokeSearch> {
        convoke::ConvokeSearch::prepare(base, colors)
    }

    #[pyfunction]
    pub fn activation_end_combat_step_permitted(phase: &str, step: &str) -> bool {
        crate::priority::activation_end_combat_step_permitted(phase, step)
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

    type ObjectRow = (String, String, bool, bool, bool, bool);
    type Batch = (
        Vec<String>,
        Vec<String>,
        Vec<String>,
        Vec<(String, i64)>,
        Vec<(String, String, i64)>,
        Vec<String>,
        Vec<String>,
        Vec<usize>,
        Vec<String>,
    );

    #[pyfunction]
    pub fn select_mana_sources(
        py: Python<'_>,
        groups: Vec<Source>,
        initial: Pool,
        snow: Pool,
        demand: Demand,
        prefer_lower_life: bool,
    ) -> Option<(bool, Vec<Choice>, usize)> {
        let search =
            || mana_search::select_mana_sources(&groups, initial, snow, &demand, prefer_lower_life);
        // Large searches use only owned native facts. Other games can make
        // progress while this actor waits for its ordered plan.
        if groups.len() >= 12 {
            py.detach(search)
        } else {
            search()
        }
    }

    #[pyfunction]
    pub fn ordered_fixed_mana(
        py: Python<'_>,
        groups: Vec<Vec<FundingMode>>,
        initial: Pool,
        fixed: Pool,
        generic: i64,
        reserve: Pool,
    ) -> Option<(bool, Vec<OrderedStep>, Pool)> {
        py.detach(|| ordered_mana::ordered_unrestricted(&groups, initial, fixed, generic, reserve))
    }

    #[pyfunction]
    pub fn evaluate_state_based(
        permanents: Vec<PermanentSnapshot>,
        objects: Vec<ObjectRow>,
    ) -> Option<Batch> {
        let objects = objects.into_iter().map(
            |(id, zone, is_token, is_spell_copy, is_card_copy, retained_prepare_spell)| {
                ObjectSnapshot {
                    id,
                    zone,
                    is_token,
                    is_spell_copy,
                    is_card_copy,
                    retained_prepare_spell,
                }
            },
        );
        let batch = evaluate(&permanents, objects)?;
        Some((
            batch.put_in_graveyard,
            batch.destroy,
            batch.detach,
            batch.counter_pairs,
            batch.counter_maximums,
            batch.cease,
            batch.world_rule,
            batch.saga_indexes,
            batch.deathtouch_checks,
        ))
    }
}
