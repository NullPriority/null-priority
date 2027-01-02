//! Python bindings for `_np_rules_native::generated_wire`.

#[allow(unused_imports, dead_code)]
pub mod python {
    use _np_rules_native::generated_wire::*;
    use pyo3::IntoPyObjectExt;
    use pyo3::prelude::*;
    use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyString, PyTuple};

    fn sequence<T>(
        value: &Bound<'_, PyAny>,
        read: impl Fn(&Bound<'_, PyAny>) -> Option<T>,
    ) -> Option<Vec<T>> {
        if let Ok(values) = value.cast_exact::<PyTuple>() {
            return values.iter().map(|item| read(&item)).collect();
        }
        value
            .cast_exact::<PyList>()
            .ok()?
            .iter()
            .map(|item| read(&item))
            .collect()
    }

    fn to_python(value: WireValue, py: Python<'_>) -> PyResult<Py<PyAny>> {
        match value {
            WireValue::Null => Ok(py.None()),
            WireValue::Boolean(value) => value.into_py_any(py),
            WireValue::Integer(value) => value.into_py_any(py),
            WireValue::WideInteger(value) => Ok(py.get_type::<PyInt>().call1((value,))?.unbind()),
            WireValue::Float(value) => value.into_py_any(py),
            WireValue::Text(value) => value.into_py_any(py),
            WireValue::Array(values) => {
                let values = values
                    .into_iter()
                    .map(|value| to_python(value, py))
                    .collect::<PyResult<Vec<_>>>()?;
                values.into_py_any(py)
            }
            WireValue::Object(rows) => {
                let object = PyDict::new(py);
                for (key, value) in rows {
                    object.set_item(key, to_python(value, py)?)?;
                }
                Ok(object.into_any().unbind())
            }
        }
    }

    fn optional<T>(
        value: &Bound<'_, PyAny>,
        read: impl FnOnce(&Bound<'_, PyAny>) -> Option<T>,
    ) -> Option<Option<T>> {
        if value.is_none() {
            Some(None)
        } else {
            read(value).map(Some)
        }
    }

    #[pyfunction]
    pub fn wire_command_receipt(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = CommandReceipt {
            r#ok: (&value.getattr("ok").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
            r#code: (&value.getattr("code").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#summary: (&value.getattr("summary").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#game_id: (&value.getattr("game_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#command_id: (&value.getattr("command_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#decision_id: optional(&value.getattr("decision_id").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#state_revision: (&value.getattr("state_revision").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#state_changed: (&value.getattr("state_changed").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
            r#event_ids: sequence(&value.getattr("event_ids").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
            r#replayed: (&value.getattr("replayed").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_additional_beginning_phases(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AdditionalBeginningPhases {
            r#pending: (&value.getattr("pending").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#active: (&value.getattr("active").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
            r#draws_completed: (&value.getattr("draws_completed").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_end_step_instance(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = EndStepInstance {
            r#turn_sequence: (&value.getattr("turn_sequence").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#ordinal: (&value.getattr("ordinal").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#insertion_id: (&value.getattr("insertion_id").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_additional_end_steps(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AdditionalEndSteps {
            r#turn_sequence: (&value.getattr("turn_sequence").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#entered: sequence(&value.getattr("entered").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
            r#pending: sequence(&value.getattr("pending").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_attachment_source_return_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AttachmentSourceReturnSpec {
            r#graveyard_scope: (&value.getattr("graveyard_scope").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#timing: (&value.getattr("timing").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#transformed: (&value.getattr("transformed").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_attachment_departure_source(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AttachmentDepartureSource {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#reference: (&value.getattr("reference").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#battlefield_counter: (&value.getattr("battlefield_counter").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#owner: (&value.getattr("owner").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_attack_object_identity(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AttackObjectIdentity {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#reference: (&value.getattr("reference").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_physical_commander_damage_identity(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = PhysicalCommanderDamageIdentity {
            r#designation_id: (&value.getattr("designation_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#oracle_id: (&value.getattr("oracle_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_continuous_object_identity(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = ContinuousObjectIdentity {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_legend_candidate_snapshot(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = LegendCandidateSnapshot {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#ref: (&value.getattr("ref").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_crew_toughness_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = CrewToughnessSpec {
            r#saddle_mounts: (&value.getattr("saddle_mounts").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_toxic_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = ToxicSpec {
            r#value: (&value.getattr("value").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_partner_with_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = PartnerWithSpec {
            r#partner_name: (&value.getattr("partner_name").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_protection_source_predicate_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = ProtectionSourcePredicateSpec {
            r#types_all: sequence(&value.getattr("types_all").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#subtypes_all: sequence(&value.getattr("subtypes_all").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#excluded_subtypes: sequence(&value.getattr("excluded_subtypes").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#supertypes_all: sequence(&value.getattr("supertypes_all").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#color_count: optional(&value.getattr("color_count").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#minimum_mana_value: optional(&value.getattr("minimum_mana_value").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
            r#maximum_mana_value: optional(&value.getattr("maximum_mana_value").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_target_activation_reduction(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = TargetActivationReduction {
            r#target_metric: (&value.getattr("target_metric").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#generic: (&value.getattr("generic").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#maximum_power: optional(&value.getattr("maximum_power").ok()?, |item| {
                (item).cast_exact::<PyInt>().ok()?.extract::<i64>().ok()
            })?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_all_colors_characteristic_definition_spec(
        value: &Bound<'_, PyAny>,
    ) -> Option<Py<PyAny>> {
        let model = AllColorsCharacteristicDefinitionSpec {
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_turn_land_mana_trigger_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = TurnLandManaTriggerSpec {
            r#land_subtype: (&value.getattr("land_subtype").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#symbol: (&value.getattr("symbol").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_damage_allocation_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = DamageAllocationSpec {
            r#total: (&value.getattr("total").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_allocated_damage_recipient(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AllocatedDamageRecipient {
            r#ref: (&value.getattr("ref").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: optional(&value.getattr("logical_object_id").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#amount: (&value.getattr("amount").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_artifact_hand_mana_step(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = ArtifactHandManaStep {
            r#ability_id: (&value.getattr("ability_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#cards: sequence(&value.getattr("cards").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_as_unblocked_assignment_permission(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AsUnblockedAssignmentPermission {
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_attachment_object_identity(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = AttachmentObjectIdentity {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#reference: (&value.getattr("reference").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_fixed_bargain_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = FixedBargainSpec {
            r#instance_id: (&value.getattr("instance_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_all_nonbasic_land_types_definition_spec(
        value: &Bound<'_, PyAny>,
    ) -> Option<Py<PyAny>> {
        let model = AllNonbasicLandTypesDefinitionSpec {
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_basic_type_setting_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = BasicTypeSettingSpec {
            r#scope: (&value.getattr("scope").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#basic_types: sequence(&value.getattr("basic_types").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_block_as_though_permission(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = BlockAsThoughPermission {
            r#scope: (&value.getattr("scope").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#assumption: (&value.getattr("assumption").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_block_object_identity(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = BlockObjectIdentity {
            r#object_id: (&value.getattr("object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#logical_object_id: (&value.getattr("logical_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#reference: (&value.getattr("reference").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_block_transition_assignment(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = BlockTransitionAssignment {
            r#attacker_object_id: (&value.getattr("attacker_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#blocker_object_id: (&value.getattr("blocker_object_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_complete_card_program_admission(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = CompleteCardProgramAdmission {
            r#oracle_ir_status: (&value.getattr("oracle_ir_status").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#material_residual_count: (&value.getattr("material_residual_count").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_card_program_face(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = CardProgramFace {
            r#face_id: (&value.getattr("face_id").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#name: optional(&value.getattr("name").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#type_line: optional(&value.getattr("type_line").ok()?, |item| {
                (item)
                    .cast_exact::<PyString>()
                    .ok()?
                    .to_str()
                    .ok()
                    .map(str::to_owned)
            })?,
            r#oracle_text_hash: (&value.getattr("oracle_text_hash").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_continuous_effect_collection_metrics(
        value: &Bound<'_, PyAny>,
    ) -> Option<Py<PyAny>> {
        let model = ContinuousEffectCollectionMetrics {
            r#collection_calls: (&value.getattr("collection_calls").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#battlefield_objects_inspected: (&value
                .getattr("battlefield_objects_inspected")
                .ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#card_program_lookups: (&value.getattr("card_program_lookups").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#descriptors_inspected: (&value.getattr("descriptors_inspected").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#effects_produced: (&value.getattr("effects_produced").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_fixed_spell_mana_floor_spec(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = FixedSpellManaFloorSpec {
            r#minimum_mana: (&value.getattr("minimum_mana").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
            r#schema_version: (&value.getattr("schema_version").ok()?)
                .cast_exact::<PyInt>()
                .ok()?
                .extract::<i64>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_omen_resolution(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = OmenResolution {
            r#face: (&value.getattr("face").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }
    #[pyfunction]
    pub fn wire_main_phase_cast_fact(value: &Bound<'_, PyAny>) -> Option<Py<PyAny>> {
        let model = MainPhaseCastFact {
            r#caster: (&value.getattr("caster").ok()?)
                .cast_exact::<PyString>()
                .ok()?
                .to_str()
                .ok()
                .map(str::to_owned)?,
            r#own_main_phase: (&value.getattr("own_main_phase").ok()?)
                .cast_exact::<PyBool>()
                .ok()?
                .extract::<bool>()
                .ok()?,
        };
        to_python(model.to_wire(), value.py()).ok()
    }

    pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {
        module.add_function(wrap_pyfunction!(wire_command_receipt, module)?)?;
        module.add_function(wrap_pyfunction!(wire_additional_beginning_phases, module)?)?;
        module.add_function(wrap_pyfunction!(wire_end_step_instance, module)?)?;
        module.add_function(wrap_pyfunction!(wire_additional_end_steps, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_attachment_source_return_spec,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_attachment_departure_source, module)?)?;
        module.add_function(wrap_pyfunction!(wire_attack_object_identity, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_physical_commander_damage_identity,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_continuous_object_identity, module)?)?;
        module.add_function(wrap_pyfunction!(wire_legend_candidate_snapshot, module)?)?;
        module.add_function(wrap_pyfunction!(wire_crew_toughness_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_toxic_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_partner_with_spec, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_protection_source_predicate_spec,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_target_activation_reduction, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_all_colors_characteristic_definition_spec,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_turn_land_mana_trigger_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_damage_allocation_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_allocated_damage_recipient, module)?)?;
        module.add_function(wrap_pyfunction!(wire_artifact_hand_mana_step, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_as_unblocked_assignment_permission,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_attachment_object_identity, module)?)?;
        module.add_function(wrap_pyfunction!(wire_fixed_bargain_spec, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_all_nonbasic_land_types_definition_spec,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_basic_type_setting_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_block_as_though_permission, module)?)?;
        module.add_function(wrap_pyfunction!(wire_block_object_identity, module)?)?;
        module.add_function(wrap_pyfunction!(wire_block_transition_assignment, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_complete_card_program_admission,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_card_program_face, module)?)?;
        module.add_function(wrap_pyfunction!(
            wire_continuous_effect_collection_metrics,
            module
        )?)?;
        module.add_function(wrap_pyfunction!(wire_fixed_spell_mana_floor_spec, module)?)?;
        module.add_function(wrap_pyfunction!(wire_omen_resolution, module)?)?;
        module.add_function(wrap_pyfunction!(wire_main_phase_cast_fact, module)?)?;
        Ok(())
    }
}

pub use python::install;
