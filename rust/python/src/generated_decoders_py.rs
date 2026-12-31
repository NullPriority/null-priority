//! Python bindings for `_np_rules_native::generated_decoders`.

#[rustfmt::skip]
pub mod python {
    use _np_rules_native::generated_decoders::*;
    use pyo3::prelude::*;
    use pyo3::types::{PyBool, PyDict, PyInt, PyString};

    fn exact_mapping_dict<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            return Some(dict.clone());
        }
        let py = value.py();
        let frozen_mod = py.import(pyo3::intern!(py, "quorune.replacement.immutable")).ok()?;
        let frozen_cls = frozen_mod.getattr(pyo3::intern!(py, "FrozenMap")).ok()?;
        if value.get_type().as_any().is(&frozen_cls) {
            let lookup = value.getattr(pyo3::intern!(py, "_lookup")).ok()?;
            return lookup.cast_exact::<PyDict>().ok().cloned();
        }
        None
    }

    fn optional<T>(value: &Bound<'_, PyAny>, read: impl FnOnce(&Bound<'_, PyAny>) -> Option<T>) -> Option<Option<T>> {
        if value.is_none() { Some(None) } else { read(value).map(Some) }
    }

    #[pyfunction]
    pub fn decode_crew_toughness_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_saddle_mounts = object.get_item("saddle_mounts").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_crew_toughness_spec_model::CrewToughnessSpec {
            r#saddle_mounts: (&raw_saddle_mounts).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("saddle_mounts", raw_saddle_mounts).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_toxic_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_value = object.get_item("value").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_toxic_spec_model::ToxicSpec {
            r#value: (&raw_value).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("value", raw_value).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_all_colors_characteristic_definition_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_all_colors_characteristic_definition_spec_model::AllColorsCharacteristicDefinitionSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_as_unblocked_assignment_permission<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_as_unblocked_assignment_permission_model::AsUnblockedAssignmentPermission {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_all_nonbasic_land_types_definition_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_all_nonbasic_land_types_definition_spec_model::AllNonbasicLandTypesDefinitionSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_complete_card_program_admission<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let raw_oracle_ir_status = object.get_item("oracle_ir_status").ok()??;
        let raw_material_residual_count = object.get_item("material_residual_count").ok()??;
        let model = decode_complete_card_program_admission_model::CompleteCardProgramAdmission {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#oracle_ir_status: (&raw_oracle_ir_status).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#material_residual_count: (&raw_material_residual_count).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("oracle_ir_status", raw_oracle_ir_status).ok()?;
        fields.set_item("material_residual_count", raw_material_residual_count).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_spell_mana_floor_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_minimum_mana = object.get_item("minimum_mana").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_fixed_spell_mana_floor_spec_model::FixedSpellManaFloorSpec {
            r#minimum_mana: (&raw_minimum_mana).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("minimum_mana", raw_minimum_mana).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_mana_surcharge_flash_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_generic = object.get_item("generic").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_mana_surcharge_flash_spec_model::ManaSurchargeFlashSpec {
            r#generic: (&raw_generic).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("generic", raw_generic).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_all_creature_types_characteristic_definition_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_all_creature_types_characteristic_definition_spec_model::AllCreatureTypesCharacteristicDefinitionSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_colorless_characteristic_definition_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_colorless_characteristic_definition_spec_model::ColorlessCharacteristicDefinitionSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_conditional_keyword_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_keyword = object.get_item("keyword").ok()??;
        let raw_opponent_life_at_most = object.get_item("opponent_life_at_most").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_conditional_keyword_spec_model::ConditionalKeywordSpec {
            r#keyword: (&raw_keyword).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#opponent_life_at_most: (&raw_opponent_life_at_most).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("keyword", raw_keyword).ok()?;
        fields.set_item("opponent_life_at_most", raw_opponent_life_at_most).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_conditional_copy_exception<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_condition = object.get_item("condition").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_conditional_copy_exception_model::ConditionalCopyException {
            r#condition: (&raw_condition).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("condition", raw_condition).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_conditional_recipient_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_role = object.get_item("role").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_conditional_recipient_spec_model::ConditionalRecipientSpec {
            r#role: (&raw_role).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("role", raw_role).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_copiable_static_instance_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_semantic_key = object.get_item("semantic_key").ok()??;
        let raw_creation_timestamp = object.get_item("creation_timestamp").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_copiable_static_instance_spec_model::CopiableStaticInstanceSpec {
            r#semantic_key: (&raw_semantic_key).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#creation_timestamp: (&raw_creation_timestamp).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("semantic_key", raw_semantic_key).ok()?;
        fields.set_item("creation_timestamp", raw_creation_timestamp).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_counter_placement_cost_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_counter_name = object.get_item("counter_name").ok()??;
        let raw_recipient_scope = object.get_item("recipient_scope").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_counter_placement_cost_spec_model::CounterPlacementCostSpec {
            r#counter_name: (&raw_counter_name).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#recipient_scope: (&raw_recipient_scope).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("counter_name", raw_counter_name).ok()?;
        fields.set_item("recipient_scope", raw_recipient_scope).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_graveyard_library_cost_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_unit_size = object.get_item("unit_size").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_graveyard_library_cost_spec_model::GraveyardLibraryCostSpec {
            r#unit_size: (&raw_unit_size).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("unit_size", raw_unit_size).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_attached_goad_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_source_subtype = object.get_item("source_subtype").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_attached_goad_spec_model::AttachedGoadSpec {
            r#source_subtype: (&raw_source_subtype).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("source_subtype", raw_source_subtype).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_declare_attack_cast_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_require_attacked = object.get_item("require_attacked").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_declare_attack_cast_spec_model::DeclareAttackCastSpec {
            r#require_attacked: (&raw_require_attacked).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("require_attacked", raw_require_attacked).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_defender_attack_permission<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_defender_attack_permission_model::DefenderAttackPermission {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_enchanted_player_attack_requirement_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_enchanted_player_attack_requirement_spec_model::EnchantedPlayerAttackRequirementSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_enlist_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_enlist_spec_model::EnlistSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_entry_copy_predicate<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_kind = object.get_item("kind").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_entry_copy_predicate_model::EntryCopyPredicate {
            r#kind: (&raw_kind).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("kind", raw_kind).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_exert_attack_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_result_semantic_key = object.get_item("result_semantic_key").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_exert_attack_spec_model::ExertAttackSpec {
            r#result_semantic_key: (&raw_result_semantic_key).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("result_semantic_key", raw_result_semantic_key).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_mana_value_limit_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_maximum = object.get_item("maximum").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_mana_value_limit_spec_model::ManaValueLimitSpec {
            r#maximum: (&raw_maximum).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("maximum", raw_maximum).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_hand_size_adjustment_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_player_scope = object.get_item("player_scope").ok()??;
        let raw_amount = object.get_item("amount").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_fixed_hand_size_adjustment_spec_model::FixedHandSizeAdjustmentSpec {
            r#player_scope: (&raw_player_scope).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#amount: (&raw_amount).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("player_scope", raw_player_scope).ok()?;
        fields.set_item("amount", raw_amount).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_optional_target_result_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_index = object.get_item("index").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_optional_target_result_spec_model::OptionalTargetResultSpec {
            r#index: (&raw_index).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("index", raw_index).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_poison_counter_threshold_life_loss<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_minimum_counters = object.get_item("minimum_counters").ok()??;
        let raw_life_loss = object.get_item("life_loss").ok()??;
        let model = decode_poison_counter_threshold_life_loss_model::PoisonCounterThresholdLifeLoss {
            r#minimum_counters: (&raw_minimum_counters).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#life_loss: (&raw_life_loss).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("minimum_counters", raw_minimum_counters).ok()?;
        fields.set_item("life_loss", raw_life_loss).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_power_up_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_power_up_spec_model::PowerUpSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_target_player_creature_overwrite_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_form = object.get_item("form").ok()??;
        let model = decode_target_player_creature_overwrite_spec_model::TargetPlayerCreatureOverwriteSpec {
            r#form: (&raw_form).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("form", raw_form).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_ripple_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_count = object.get_item("count").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_ripple_spec_model::RippleSpec {
            r#count: (&raw_count).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("count", raw_count).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_cast_suspended_exile<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_logical_object_id = object.get_item("logical_object_id").ok()??;
        let raw_grants_suspend = object.get_item("grants_suspend").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_cast_suspended_exile_model::CastSuspendedExile {
            r#logical_object_id: (&raw_logical_object_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#grants_suspend: (&raw_grants_suspend).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("logical_object_id", raw_logical_object_id).ok()?;
        fields.set_item("grants_suspend", raw_grants_suspend).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_classic_flash_cast_mark<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_used_intrinsic_permission = object.get_item("used_intrinsic_permission").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_classic_flash_cast_mark_model::ClassicFlashCastMark {
            r#used_intrinsic_permission: (&raw_used_intrinsic_permission).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("used_intrinsic_permission", raw_used_intrinsic_permission).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_paid_die_adjustment<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_source = object.get_item("source").ok()??;
        let raw_index = object.get_item("index").ok()??;
        let raw_delta = object.get_item("delta").ok()??;
        let model = decode_paid_die_adjustment_model::PaidDieAdjustment {
            r#source: (&raw_source).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#index: (&raw_index).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#delta: (&raw_delta).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("source", raw_source).ok()?;
        fields.set_item("index", raw_index).ok()?;
        fields.set_item("delta", raw_delta).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_self_graveyard_discard_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_discard_count = object.get_item("discard_count").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_self_graveyard_discard_spec_model::SelfGraveyardDiscardSpec {
            r#discard_count: (&raw_discard_count).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("discard_count", raw_discard_count).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_paid_creature_stat_snapshot<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 4 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_logical_object_id = object.get_item("logical_object_id").ok()??;
        let raw_power = object.get_item("power").ok()??;
        let raw_toughness = object.get_item("toughness").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_paid_creature_stat_snapshot_model::PaidCreatureStatSnapshot {
            r#logical_object_id: (&raw_logical_object_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#power: (&raw_power).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#toughness: (&raw_toughness).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("logical_object_id", raw_logical_object_id).ok()?;
        fields.set_item("power", raw_power).ok()?;
        fields.set_item("toughness", raw_toughness).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_paid_sacrifice_mana_value_snapshot<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_logical_object_id = object.get_item("logical_object_id").ok()??;
        let raw_mana_value = object.get_item("mana_value").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_paid_sacrifice_mana_value_snapshot_model::PaidSacrificeManaValueSnapshot {
            r#logical_object_id: (&raw_logical_object_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#mana_value: (&raw_mana_value).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("logical_object_id", raw_logical_object_id).ok()?;
        fields.set_item("mana_value", raw_mana_value).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_upkeep_hand_departure<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_seat = object.get_item("seat").ok()??;
        let raw_count = object.get_item("count").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_upkeep_hand_departure_model::UpkeepHandDeparture {
            r#seat: (&raw_seat).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#count: (&raw_count).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("seat", raw_seat).ok()?;
        fields.set_item("count", raw_count).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_stack_spell_copy_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_controlled_only = object.get_item("controlled_only").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_fixed_stack_spell_copy_spec_model::FixedStackSpellCopySpec {
            r#controlled_only: (&raw_controlled_only).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("controlled_only", raw_controlled_only).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_priority_grant_plan<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_seat = object.get_item("seat").ok()??;
        let raw_priority_epoch = object.get_item("priority_epoch").ok()??;
        let raw_cleanup_frame = object.get_item("cleanup_frame").ok()??;
        let model = decode_priority_grant_plan_model::PriorityGrantPlan {
            r#seat: (&raw_seat).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?,
            r#priority_epoch: (&raw_priority_epoch).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
            r#cleanup_frame: (&raw_cleanup_frame).cast_exact::<PyBool>().ok()?.extract::<bool>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("seat", raw_seat).ok()?;
        fields.set_item("priority_epoch", raw_priority_epoch).ok()?;
        fields.set_item("cleanup_frame", raw_cleanup_frame).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_umbra_armor_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let model = decode_umbra_armor_spec_model::UmbraArmorSpec {
            r#schema_version: (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?,
        };
        model.validate().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_partner_with_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_partner_name = object.get_item("partner_name").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        (&raw_partner_name).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("partner_name", raw_partner_name).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_temporary_all_blocker_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_schema_version = object.get_item("schema_version").ok()??;
        let raw_kind = object.get_item("kind").ok()??;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        (&raw_kind).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        let fields = PyDict::new(value.py());
        fields.set_item("schema_version", raw_schema_version).ok()?;
        fields.set_item("kind", raw_kind).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_damage_allocation_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_total = object.get_item("total").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        (&raw_total).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("total", raw_total).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_counter_absence_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_counter_name = object.get_item("counter_name").ok()??;
        optional(&raw_counter_name, |item| (item).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned))?;
        let fields = PyDict::new(value.py());
        fields.set_item("counter_name", raw_counter_name).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_resolution_subtype_setting_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 1 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_subtype = object.get_item("subtype").ok()??;
        (&raw_subtype).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        let fields = PyDict::new(value.py());
        fields.set_item("subtype", raw_subtype).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_connive_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_count = object.get_item("count").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        (&raw_count).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("count", raw_count).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_counter_maximum_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_counter_name = object.get_item("counter_name").ok()??;
        let raw_maximum = object.get_item("maximum").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        (&raw_counter_name).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_maximum).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("counter_name", raw_counter_name).ok()?;
        fields.set_item("maximum", raw_maximum).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_allocated_damage_recipient<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 3 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_ref = object.get_item("ref").ok()??;
        let raw_logical_object_id = object.get_item("logical_object_id").ok()??;
        let raw_amount = object.get_item("amount").ok()??;
        (&raw_ref).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        optional(&raw_logical_object_id, |item| (item).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned))?;
        (&raw_amount).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("ref", raw_ref).ok()?;
        fields.set_item("logical_object_id", raw_logical_object_id).ok()?;
        fields.set_item("amount", raw_amount).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_conniving_object<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 4 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_object_id = object.get_item("object_id").ok()??;
        let raw_logical_object_id = object.get_item("logical_object_id").ok()??;
        let raw_ref = object.get_item("ref").ok()??;
        let raw_controller = object.get_item("controller").ok()??;
        (&raw_object_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_logical_object_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_ref).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_controller).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        let fields = PyDict::new(value.py());
        fields.set_item("object_id", raw_object_id).ok()?;
        fields.set_item("logical_object_id", raw_logical_object_id).ok()?;
        fields.set_item("ref", raw_ref).ok()?;
        fields.set_item("controller", raw_controller).ok()?;
        Some(fields)
    }
    #[pyfunction]
    pub fn decode_fixed_conspire_spec<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyDict>> {
        let object = exact_mapping_dict(value)?;
        if object.len() != 2 || !object.iter().all(|(key, _)| key.is_exact_instance_of::<PyString>()) {
            return None;
        }
        let raw_instance_id = object.get_item("instance_id").ok()??;
        let raw_schema_version = object.get_item("schema_version").ok()??;
        (&raw_instance_id).cast_exact::<PyString>().ok()?.to_str().ok().map(str::to_owned)?;
        (&raw_schema_version).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
        let fields = PyDict::new(value.py());
        fields.set_item("instance_id", raw_instance_id).ok()?;
        fields.set_item("schema_version", raw_schema_version).ok()?;
        Some(fields)
    }
    pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {
        module.add_function(wrap_pyfunction!(decode_crew_toughness_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_toxic_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_all_colors_characteristic_definition_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_as_unblocked_assignment_permission, module)?)?;
        module.add_function(wrap_pyfunction!(decode_all_nonbasic_land_types_definition_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_complete_card_program_admission, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_spell_mana_floor_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_mana_surcharge_flash_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_all_creature_types_characteristic_definition_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_colorless_characteristic_definition_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_conditional_keyword_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_conditional_copy_exception, module)?)?;
        module.add_function(wrap_pyfunction!(decode_conditional_recipient_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_copiable_static_instance_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_counter_placement_cost_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_graveyard_library_cost_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_attached_goad_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_declare_attack_cast_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_defender_attack_permission, module)?)?;
        module.add_function(wrap_pyfunction!(decode_enchanted_player_attack_requirement_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_enlist_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_entry_copy_predicate, module)?)?;
        module.add_function(wrap_pyfunction!(decode_exert_attack_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_mana_value_limit_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_hand_size_adjustment_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_optional_target_result_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_poison_counter_threshold_life_loss, module)?)?;
        module.add_function(wrap_pyfunction!(decode_power_up_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_target_player_creature_overwrite_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_ripple_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_cast_suspended_exile, module)?)?;
        module.add_function(wrap_pyfunction!(decode_classic_flash_cast_mark, module)?)?;
        module.add_function(wrap_pyfunction!(decode_paid_die_adjustment, module)?)?;
        module.add_function(wrap_pyfunction!(decode_self_graveyard_discard_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_paid_creature_stat_snapshot, module)?)?;
        module.add_function(wrap_pyfunction!(decode_paid_sacrifice_mana_value_snapshot, module)?)?;
        module.add_function(wrap_pyfunction!(decode_upkeep_hand_departure, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_stack_spell_copy_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_priority_grant_plan, module)?)?;
        module.add_function(wrap_pyfunction!(decode_umbra_armor_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_partner_with_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_temporary_all_blocker_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_damage_allocation_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_counter_absence_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_resolution_subtype_setting_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_connive_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_counter_maximum_spec, module)?)?;
        module.add_function(wrap_pyfunction!(decode_allocated_damage_recipient, module)?)?;
        module.add_function(wrap_pyfunction!(decode_conniving_object, module)?)?;
        module.add_function(wrap_pyfunction!(decode_fixed_conspire_spec, module)?)?;
        Ok(())
    }
}

pub use python::install;
