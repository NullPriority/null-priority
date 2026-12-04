// Generated from cd1c489ea1b7b6b032e15f246e6c5b7655e0c1ed quorune/semantic_runtime/executor.py:_execute_single_intent by batch_object_functions.py.

#![allow(
    dead_code,
    non_snake_case,
    unused_imports,
    unused_mut,
    unused_variables,
    unused_parens
)]
use pyo3::basic::CompareOp;
use pyo3::exceptions::{PyNameError, PyTypeError, PyUnboundLocalError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyAny, PyBool, PyDict, PyList, PySet, PyString, PyTuple};
use std::ffi::CStr;

fn boolean(py: Python<'_>, value: bool) -> Bound<'_, PyAny> {
    PyBool::new(py, value).to_owned().into_any()
}
fn lookup<'py>(
    globals: &Bound<'py, PyDict>,
    builtins: &Bound<'py, PyDict>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    if let Some(value) = globals.get_item(name)? {
        return Ok(value);
    }
    builtins
        .get_item(name)?
        .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
}
fn from_import<'py>(
    globals: &Bound<'py, PyDict>,
    statement: &CStr,
    locals: &[(&str, &Bound<'py, PyAny>)],
    code: &PyOnceLock<Py<PyAny>>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = globals.py();
    let scope = PyDict::new(py);
    for (name, value) in locals {
        scope.set_item(name, *value)?;
    }
    // Compile the one generated import statement once. Execution still uses
    // the caller's globals, locals, relative imports, and import-hook policy.
    let code = code.get_or_try_init(py, || {
        // Both NUL-terminated strings remain alive across the compiler call.
        // CPython returns an owned code object or sets an exception.
        unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                pyo3::ffi::Py_CompileString(
                    statement.as_ptr(),
                    c"<generated rules import>".as_ptr(),
                    pyo3::ffi::Py_file_input,
                ),
            )
        }
        .map(Bound::unbind)
    })?;
    // The compiled code and both scope mappings are alive throughout eval.
    // Its return is an owned Python reference and is discarded.
    unsafe {
        Bound::from_owned_ptr_or_err(
            py,
            pyo3::ffi::PyEval_EvalCode(code.as_ptr(), globals.as_ptr(), scope.as_ptr()),
        )
    }?;
    Ok(scope)
}
fn lookup_local<'py>(scope: &Bound<'py, PyDict>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    scope
        .get_item(name)?
        .ok_or_else(|| PyUnboundLocalError::new_err(name.to_owned()))
}
fn format_object<'py>(
    value: Bound<'py, PyAny>,
    specification: Bound<'py, PyAny>,
    conversion: i32,
) -> PyResult<Bound<'py, PyAny>> {
    let py = value.py();
    let converted = match conversion {
        -1 => value,
        115 => value.str()?.into_any(),
        114 => value.repr()?.into_any(),
        // CPython returns an owned reference or sets the current exception.
        97 => unsafe {
            Bound::from_owned_ptr_or_err(py, pyo3::ffi::PyObject_ASCII(value.as_ptr()))?
        },
        _ => return Err(PyTypeError::new_err("unknown f-string conversion")),
    };
    // The parser supplies a string format specification. Both borrowed
    // arguments remain alive, and CPython transfers ownership of the result.
    unsafe {
        Bound::from_owned_ptr_or_err(
            py,
            pyo3::ffi::PyObject_Format(converted.as_ptr(), specification.as_ptr()),
        )
    }
}

#[pyfunction]
fn dispatch_semantic_intent<'py>(
    arguments: &Bound<'py, PyTuple>,
    globals: &Bound<'py, PyDict>,
    builtins: &Bound<'py, PyDict>,
    route: usize,
) -> PyResult<Bound<'py, PyAny>> {
    let py = arguments.py();
    if arguments.len() != 2 {
        return Err(PyTypeError::new_err("expected bound arguments"));
    }
    let mut py_sink = arguments.get_item(0)?;
    let mut py_intent = arguments.get_item(1)?;
    match route {
        0 => {
            return Ok(
                (lookup(globals, builtins, "execute_creation_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        1 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..rules.city_blessing import award_citys_blessing",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_award_citys_blessing = lookup_local(&imported, "award_citys_blessing")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([(py_intent.clone()).getattr("player")?, {
                    let target = py_award_citys_blessing.clone();
                    let args = PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([
                            py_sink.clone(),
                            (py_intent.clone()).getattr("player")?,
                        ]),
                    )?;
                    let keywords = PyDict::new(py);
                    keywords.set_item("reason", (py_intent.clone()).getattr("reason")?)?;
                    target.call(args, Some(&keywords))?
                }]),
            )?
            .into_any());
        }
        2 => {
            return Ok((lookup(globals, builtins, "execute_stack_intent")?).call1(
                PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?,
            )?);
        }
        3 => {
            return Ok(
                (lookup(globals, builtins, "_execute_player_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        4 => {
            return Ok(
                (lookup(globals, builtins, "_execute_tap_state_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        5 => {
            let mut py_result = {
                let target =
                    (lookup(globals, builtins, "tap_state")?).getattr("untap_all_creatures")?;
                let args = PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_sink.clone()]))?;
                let keywords = PyDict::new(py);
                keywords.set_item("actor", (py_intent.clone()).getattr("actor")?)?;
                keywords.set_item("reason", (py_intent.clone()).getattr("reason")?)?;
                target.call(args, Some(&keywords))?
            };
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    PyString::new(py, "creatures").into_any(),
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        6 => {
            return Ok(
                (lookup(globals, builtins, "_execute_permanent_object_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        7 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    (lookup(globals, builtins, "queue_paid_damage")?).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        8 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..permanent_transform import commit_source_flip",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_commit_source_flip = lookup_local(&imported, "commit_source_flip")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    (py_commit_source_flip.clone()).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        9 => {
            return Ok(
                (lookup(globals, builtins, "_execute_mana_or_designation_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        10 => {
            let mut py_result = ((py_sink.clone()).getattr("become_monstrous_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        11 => {
            let mut py_result = ((py_sink.clone()).getattr("become_renowned_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        12 => {
            return Ok(
                (lookup(globals, builtins, "_execute_recording_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        13 => {
            let mut py_result = ((py_sink.clone()).getattr("move_object_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        14 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_unearth_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        15 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_ninjutsu_entry")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        16 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_encore_tokens")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        17 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_self_zone_move")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        18 => {
            let mut py_result = ((py_sink.clone()).getattr("exploit_sacrifice_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        19 => {
            let mut py_result =
                ((py_sink.clone()).getattr("move_objects_simultaneously_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        20 => {
            return Ok(
                (lookup(globals, builtins, "_execute_resolving_cast_choice")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        21 => {
            return Ok(
                (lookup(globals, builtins, "_execute_library_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        22 => {
            let _ = ((py_sink.clone()).getattr("record_zone_move_intent")?).call1(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
            )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py.None().into_bound(py),
                ]),
            )?
            .into_any());
        }
        23 => {
            return Ok(
                (lookup(globals, builtins, "execute_life_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        24 => {
            return Ok(
                (lookup(globals, builtins, "_execute_counter_placement_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        25 => {
            let mut py_result =
                (lookup(globals, builtins, "execute_counter_removal")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        26 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    ((py_sink.clone()).getattr("remove_counter_batch_intent")?).call1(
                        PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                    )?,
                ]),
            )?
            .into_any());
        }
        27 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    ((py_sink.clone()).getattr("remove_loyalty_for_impulse_intent")?).call1(
                        PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                    )?,
                ]),
            )?
            .into_any());
        }
        28 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..rules.counter_movement import execute_counter_movement",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_execute_counter_movement =
                lookup_local(&imported, "execute_counter_movement")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    (py_execute_counter_movement.clone()).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        29 => {
            let mut py_result = ((py_sink.clone()).getattr("remove_all_counters_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        30 => {
            let _ = ((py_sink.clone()).getattr("player_outcome_intent")?).call1(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
            )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    PyString::new(py, "players").into_any(),
                    py.None().into_bound(py),
                ]),
            )?
            .into_any());
        }
        31 => {
            let mut py_result = ((py_sink.clone()).getattr("create_token_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        32 => {
            let mut py_result =
                ((py_sink.clone()).getattr("copy_controlled_tokens_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        33 => {
            let mut py_result = ((py_sink.clone()).getattr("add_subtype_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        34 => {
            let mut py_result =
                ((py_sink.clone()).getattr("grant_zone_object_keyword_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    {
                        let first = (py_intent.clone()).getattr("object_ref")?;
                        if first.is_truthy()? {
                            first
                        } else {
                            (py_intent.clone()).getattr("actor")?
                        }
                    },
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        35 => {
            let mut py_result = ((py_sink.clone()).getattr("proliferate_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        36 => {
            let mut py_result =
                ((py_sink.clone()).getattr("deal_fixed_damage_set_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        37 => {
            let mut py_result = ((py_sink.clone()).getattr("apply_domain_effect_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("operation")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        _ => {
            return Err(PyErr::from_value(
                (lookup(globals, builtins, "TypeError")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([PyString::new(py, "").call_method1(
                        "join",
                        (Vec::<Bound<'_, PyAny>>::from([
                            PyString::new(py, "Unsupported semantic intent ").into_any(),
                            format_object(
                                ((lookup(globals, builtins, "type")?).call1(PyTuple::new(
                                    py,
                                    Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
                                )?)?)
                                .getattr("__name__")?,
                                PyString::new(py, "").into_any(),
                                -1,
                            )?,
                        ]),),
                    )?]),
                )?)?,
            ));
        }
    }
}

pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add(
        "SEMANTIC_INTENT_SOURCE_SHA256",
        "185c7943d17a888df005c65ea8cb0f909441a6881b93c1bb410e027c714acd4d",
    )?;
    module.add("SEMANTIC_INTENT_ABI", 1)?;
    module.add(
        "SEMANTIC_INTENT_SELECTORS",
        vec![
            vec!["CREATION_INTENT_TYPES"],
            vec!["AscendIntent"],
            vec!["STACK_INTENT_TYPES"],
            vec!["PLAYER_INTENT_TYPES"],
            vec!["TAP_STATE_INTENT_TYPES"],
            vec!["UntapAllCreaturesIntent"],
            vec!["PERMANENT_OBJECT_INTENT_TYPES"],
            vec!["PaidDepartureDamageIntent"],
            vec!["FlipSourcePermanentIntent"],
            vec![
                "NameStickerPlacementIntent",
                "AddManaIntent",
                "SetCardDesignationIntent",
            ],
            vec!["BecomeMonstrousIntent"],
            vec!["BecomeRenownedIntent"],
            vec!["RECORDING_INTENT_TYPES"],
            vec!["ZoneMoveIntent"],
            vec!["UnearthIntent"],
            vec!["NinjutsuEntryIntent"],
            vec!["EncoreTokensIntent"],
            vec!["SelfZoneMoveIntent"],
            vec!["ExploitSacrificeIntent"],
            vec!["MoveObjectsSimultaneouslyIntent"],
            vec!["RESOLVING_CAST_CHOICE_INTENTS"],
            vec!["LIBRARY_INTENT_TYPES"],
            vec!["RecordZoneMoveIntent"],
            vec!["LIFE_INTENT_TYPES"],
            vec!["COUNTER_PLACEMENT_INTENT_TYPES"],
            vec!["RemoveCountersIntent"],
            vec!["RemoveCounterBatchIntent"],
            vec!["LoyaltyRemovalForImpulseIntent"],
            vec!["COUNTER_MOVEMENT_INTENT_TYPES"],
            vec![
                "RemoveAllCountersIntent",
                "AllPermanentCountersThenTokenExileIntent",
            ],
            vec!["EliminatePlayersIntent", "WinGameIntent"],
            vec!["CreateTokenIntent"],
            vec!["CopyControlledTokensIntent"],
            vec!["AddSubtypeIntent"],
            vec!["GrantZoneObjectKeywordIntent"],
            vec!["ProliferateIntent"],
            vec!["DealFixedDamageSetIntent"],
            vec!["DomainEffectIntent"],
        ],
    )?;
    module.add_function(wrap_pyfunction!(dispatch_semantic_intent, module)?)
}
