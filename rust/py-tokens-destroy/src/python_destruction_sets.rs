//! Snapshot exact affected permanents and drive the existing destruction transaction.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFrozenSet, PyList, PySet, PyString, PyTuple};

use np_python_bridge::python_scalar_bridge::{Value, attr, call, fields, truth, tuple, values};

const SETS: &str = "quorune.destruction_sets";
const DESTROY: &str = "quorune.destruction";
const AFFECTED: &str = "quorune.affected_permanents";
const QUALIFIED: &str = "quorune.rules.qualified_destruction";
const PUBLIC_ATTACHMENT: &str = "quorune.attachment_destruction_model";
const IDENTITY: &str = "quorune.continuous_effect_model";
const ARTIFACT: &str = "quorune.rules.artifact_destruction_life";
const FOLLOWUP: &str = "quorune.rules.destruction_result_model";

fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, SETS, "DestructionSetError").and_then(|class| class.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn converted(err: PyErr, py: Python<'_>, module: &str, class: &str) -> PyErr {
    let Ok(expected) = attr(py, module, class) else {
        return err;
    };
    if !err.matches(py, expected).unwrap_or(false) {
        return err;
    }
    let displayed = err.to_string();
    let source = err.value(py).str();
    let result = error(
        py,
        source
            .as_ref()
            .ok()
            .and_then(|text| text.to_str().ok())
            .unwrap_or(&displayed),
    );
    result.set_cause(py, Some(err));
    result
}

fn nonempty(value: &Value<'_>, field: &str) -> PyResult<()> {
    let py = value.py();
    if value.get_type().is(&py.get_type::<PyString>()) && value.len()? != 0 {
        return Ok(());
    }
    Err(error(py, &format!("{field} must be a nonempty string")))
}

fn exclusions_are_closed(spec: &Value<'_>, items: &Value<'_>) -> PyResult<()> {
    let py = spec.py();
    let invalid = || {
        PyValueError::new_err(
            "Destruction exemptions require distinct committed token incarnations",
        )
    };
    if !items.is_instance_of::<PyTuple>() {
        return Err(invalid());
    }
    let model = attr(py, IDENTITY, "ContinuousObjectIdentity")?;
    let ids = PySet::empty(py)?;
    for item in items.try_iter()? {
        let item = item?;
        if !item.is_instance(&model)? {
            return Err(invalid());
        }
        ids.add(item.getattr("object_id")?)?;
    }
    if ids.len() != items.len()? {
        return Err(invalid());
    }
    if truth(items)? {
        let predicate = call(
            py,
            "quorune.object_predicate",
            "ObjectQuerySpec",
            (),
            Some(&fields!(py, "zones" => ("battlefield",), "types_all" => ("creature",))),
        )?;
        if !spec.eq(call(
            py,
            AFFECTED,
            "AffectedPermanentSetSpec",
            (predicate,),
            None,
        )?)? {
            return Err(PyValueError::new_err(
                "Created-token exemptions require the complete current creature set",
            ));
        }
    }
    Ok(())
}

fn current_pairs<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    tuple(
        owner.py(),
        &[
            owner.getattr("object_id")?,
            owner.getattr("logical_object_id")?,
        ],
    )
}

fn permanent_fields<'py>(owner: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    Ok(
        fields!(owner.py(), "object_id" => owner.getattr("object_id")?, "logical_object_id" => owner.getattr("logical_object_id")?,
        "ref" => owner.getattr("ref")?, "controller" => owner.getattr("controller")?),
    )
}

fn snapshot<'py>(
    host: &Value<'py>,
    actor: &Value<'py>,
    spec: &Value<'py>,
    source: &Value<'py>,
    rows: &Value<'py>,
    excluded: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let read = || -> PyResult<Value<'py>> {
        let mut rows = if rows.is_none() {
            host.call_method1("affected_permanent_object_rows", (actor,))?
        } else {
            rows.clone()
        };
        if spec.is_instance(&attr(
            py,
            PUBLIC_ATTACHMENT,
            "AttachmentDestructionSetSpec",
        )?)? {
            rows = call(
                py,
                PUBLIC_ATTACHMENT,
                "current_attachment_destruction_rows",
                (host, rows),
                None,
            )?;
        } else if truth(&call(
            py,
            PUBLIC_ATTACHMENT,
            "uses_enchanted_permanent_state",
            (spec.getattr("query")?,),
            None,
        )?)? {
            rows = call(
                py,
                PUBLIC_ATTACHMENT,
                "current_enchanted_destruction_rows",
                (host, rows),
                None,
            )?;
        }
        let kwargs = fields!(py, "actor" => actor, "active_seats" => host.call_method0("affected_permanent_active_seats")?,
            "apnap_order" => host.call_method0("affected_permanent_apnap_order")?, "source_ref" => source);
        let mut selected = call(
            py,
            AFFECTED,
            "select_affected_permanents",
            (rows, spec),
            Some(&kwargs),
        )?;
        let actor_only = fields!(py, "actor" => actor);
        if spec.is_instance(&attr(py, QUALIFIED, "RelativePowerDestructionSetSpec")?)? {
            selected = call(
                py,
                QUALIFIED,
                "select_relative_power_destruction_rows",
                (selected, spec),
                Some(&actor_only),
            )?;
        } else if spec.is_instance(&attr(py, QUALIFIED, "SameNameAnchoredDestructionSetSpec")?)? {
            selected = call(
                py,
                QUALIFIED,
                "select_same_name_anchored_destruction_rows",
                (host, selected, spec),
                Some(&actor_only),
            )?;
        }
        exclusions_are_closed(spec, excluded)?;
        let mut rows = Vec::new();
        let identities = PySet::empty(py)?;
        for item in excluded.try_iter()? {
            identities.add(current_pairs(&item?)?)?;
        }
        for row in selected.try_iter()? {
            let row = row?;
            if truth(excluded)?
                && truth(&row.getattr("token")?)?
                && identities.contains(current_pairs(&row)?)?
            {
                continue;
            }
            rows.push(row);
        }
        tuple(py, &rows)
    };
    let live = read().map_err(|err| converted(err, py, AFFECTED, "AffectedPermanentSetError"))?;
    let class = attr(py, SETS, "DestructionSetPermanent")?;
    let items = live
        .try_iter()?
        .map(|row| class.call((), Some(&permanent_fields(&row?)?)))
        .collect::<PyResult<Vec<_>>>()?;
    call(
        py,
        SETS,
        "DestructionSetSnapshot",
        (),
        Some(&fields!(py, "spec" => spec, "permanents" => tuple(py, &items)?)),
    )
}

fn flag(value: &Value<'_>, field: &str) -> PyResult<bool> {
    truth(&value.getattr(field)?)
}

fn original_count(snapshot: &Value<'_>, entries: &Value<'_>) -> PyResult<usize> {
    let committed = PyFrozenSet::new(entries.py(), values(entries)?)?;
    let mut count = 0;
    for permanent in snapshot.getattr("permanents")?.try_iter()? {
        if committed.contains(permanent?.getattr("object_id")?)? {
            count += 1;
        }
    }
    Ok(count)
}

fn after<'py>(
    follow: &Value<'py>,
    result: &Value<'py>,
    snapshot: &Value<'py>,
    counted: &Value<'py>,
    actor: &Value<'py>,
    source: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = follow.py();
    let destroyed = result.getattr("destroyed_object_ids")?;
    if flag(follow, "uses_sized_token")? {
        return follow.call_method1(
            "from_committed_count",
            (original_count(snapshot, &destroyed)?,),
        );
    }
    if flag(follow, "uses_target_player_death_tokens")? {
        let count = original_count(snapshot, &result.getattr("died_object_ids")?)?;
        return call(
            py,
            "quorune.rules.target_player_destruction_death_tokens",
            "tokens_after_target_player_creature_deaths",
            (snapshot.getattr("spec")?, follow.getattr("effect")?, count),
            None,
        );
    }
    if flag(follow, "uses_destroyed_controllers")? {
        let live = PyFrozenSet::new(py, values(&destroyed)?)?;
        let mut controllers = Vec::new();
        for permanent in snapshot.getattr("permanents")?.try_iter()? {
            let permanent = permanent?;
            if live.contains(permanent.getattr("object_id")?)? {
                controllers.push(permanent.getattr("controller")?);
            }
        }
        let controllers = tuple(py, &controllers)?;
        if flag(follow, "uses_controller_life_loss")? {
            return follow.call_method(
                "life_loss_from_committed_controllers",
                (controllers,),
                Some(&fields!(py, "actor" => actor, "source_ref" => source)),
            );
        }
        return follow.call_method1("from_committed_controllers", (controllers,));
    }
    if flag(follow, "uses_mana_allocation")? {
        return follow.call_method(
            "mana_from_committed_count",
            (destroyed.len()?,),
            Some(&fields!(py, "actor" => actor, "source_ref" => source)),
        );
    }
    let mut count = 0;
    for id in destroyed.try_iter()? {
        if counted.contains(id?)? {
            count += 1;
        }
    }
    follow.call_method1("from_committed_count", (count,))
}

fn affected_ids<'py>(snapshot: &Value<'py>) -> PyResult<Vec<Value<'py>>> {
    snapshot
        .getattr("permanents")?
        .try_iter()?
        .map(|permanent| permanent?.getattr("object_id"))
        .collect()
}

fn settle<'py>(
    host: &Value<'py>,
    actor: &Value<'py>,
    spec: &Value<'py>,
    reason: &Value<'py>,
    source: &Value<'py>,
    prohibit: &Value<'py>,
    selections: &Value<'py>,
    follow: &Value<'py>,
    ordered: &Value<'py>,
    excluded: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    nonempty(actor, "Destruction set actor")?;
    nonempty(reason, "Destruction set reason")?;
    if !prohibit.get_type().is(&py.get_type::<PyBool>()) {
        return Err(error(
            py,
            "Destruction-set regeneration prohibition must be boolean",
        ));
    }
    let mut rows = py.None().into_bound(py);
    let mut counted = PyFrozenSet::empty(py)?.into_any();
    let uses_artifact = !follow.is_none() && flag(follow, "uses_artifact_life")?;
    if !follow.is_none() {
        let version = call(
            py,
            "builtins",
            "getattr",
            (
                host.getattr("state")?,
                "effect_destruction_replacement_version",
                py.None(),
            ),
            None,
        )?;
        if !follow.is_instance(&attr(py, FOLLOWUP, "DestructionFollowup")?)? || !version.eq(1)? {
            return Err(error(
                py,
                "Destruction follow-up requires the current typed replacement transaction",
            ));
        }
        follow
            .call_method1("validate_destruction_set", (spec,))
            .map_err(|err| converted(err, py, "builtins", "ValueError"))?;
        if uses_artifact {
            rows = host.call_method1("affected_permanent_object_rows", (actor,))?;
        } else if !flag(follow, "uses_destroyed_controllers")?
            && !flag(follow, "uses_mana_allocation")?
            && !flag(follow, "uses_target_player_death_tokens")?
            && !flag(follow, "uses_sized_token")?
            && !flag(follow, "uses_ordered_return")?
        {
            rows = host.call_method1("affected_permanent_object_rows", (actor,))?;
            let price = fields!(py, "actor" => actor, "spec" => follow.getattr("scope")?, "object_rows" => &rows);
            let snap = call(py, SETS, "snapshot_destruction_set", (host,), Some(&price))?;
            counted = PyFrozenSet::new(py, affected_ids(&snap)?)?.into_any();
        }
    }
    if !ordered.is_none() {
        let protected = ordered.getattr("protected")?;
        let mut current = Vec::new();
        for row in host
            .call_method1("affected_permanent_object_rows", (actor,))?
            .try_iter()?
        {
            let row = row?;
            if !protected.contains(current_pairs(&row)?)? {
                current.push(row);
            }
        }
        rows = tuple(py, &current)?;
    }
    let shot = fields!(py, "actor" => actor, "spec" => spec, "source_ref" => source, "object_rows" => &rows, "excluded_created_tokens" => excluded);
    let snap = call(py, SETS, "snapshot_destruction_set", (host,), Some(&shot))?;
    let artifact = if uses_artifact {
        call(
            py,
            ARTIFACT,
            "capture_original_artifact_values",
            (&snap, &rows),
            None,
        )?
    } else {
        py.None().into_bound(py)
    };
    let cut = || -> PyResult<Value<'py>> {
        let mut requests = Vec::new();
        let request = attr(py, DESTROY, "DestructionRequest")?;
        for row in snap.getattr("permanents")?.try_iter()? {
            let row = row?;
            requests.push(request.call((), Some(&fields!(py, "object_id" => row.getattr("object_id")?, "logical_object_id" => row.getattr("logical_object_id")?)))?);
        }
        let cut = fields!(py, "cause" => attr(py, DESTROY, "DestructionCause")?.getattr("EFFECT")?,
            "actor" => actor, "reason" => reason, "regeneration_prohibited" => prohibit, "event_order" => tuple(py, &affected_ids(&snap)?)?,
            "replacement_selections" => selections);
        let plan = call(
            py,
            DESTROY,
            "prepare_destructions",
            (host, tuple(py, &requests)?),
            Some(&cut),
        )?;
        let record = !follow.is_none()
            && (flag(follow, "uses_target_player_death_tokens")?
                || flag(follow, "uses_ordered_return")?);
        call(
            py,
            DESTROY,
            "commit_destruction_plan",
            (host, plan),
            Some(
                &fields!(py, "record_graveyard_outcomes" => record, "ordered_arrivals" => ordered),
            ),
        )
    };
    let result = cut().map_err(|err| converted(err, py, DESTROY, "DestructionError"))?;
    let destroyed = result.getattr("destroyed_object_ids")?;
    let permanents = snap.getattr("permanents")?;
    let controllers = PySet::empty(py)?;
    for row in permanents.try_iter()? {
        controllers.add(row?.getattr("controller")?)?;
    }
    let players = tuple(
        py,
        &values(&call(py, "builtins", "sorted", (controllers,), None)?)?,
    )?;
    let details = fields!(py, "snapshot_fingerprint" => snap.getattr("fingerprint")?, "affected_count" => permanents.len()?,
        "destroyed_count" => destroyed.len()?, "shielded_count" => result.getattr("shielded_object_ids")?.len()?,
        "indestructible_count" => result.getattr("indestructible_object_ids")?.len()?, "reason" => reason);
    let message = format!(
        "Destroyed {} permanent(s) from a fixed set.",
        destroyed.len()?
    );
    host.call_method(
        "_log",
        (actor, "effect.permanent.destroy_set", message, details),
        Some(&fields!(py,
        "importance" => 2, "changed_objects" => destroyed, "changed_players" => players)),
    )?;
    if !artifact.is_none() {
        return call(
            py,
            ARTIFACT,
            "committed_affected_artifact_life",
            (host, artifact),
            Some(&fields!(py, "actor" => actor, "source_ref" => source)),
        );
    }
    if !follow.is_none() {
        if flag(follow, "uses_zombie_return")? {
            return call(
                py,
                "quorune.rules.committed_zombie",
                "committed_choice",
                (host, result),
                Some(&fields!(py, "actor" => actor, "source" => source)),
            );
        }
        if flag(follow, "uses_owned_return")? {
            return call(
                py,
                FOLLOWUP,
                "owned_creature_return_from_committed_batch",
                (host, result),
                Some(&fields!(py, "actor" => actor)),
            );
        }
        return after(follow, &result, &snap, &counted, actor, source);
    }
    Ok(result)
}

#[pyclass]
pub(crate) struct DestructionSetRuntime;

#[pymethods]
impl DestructionSetRuntime {
    #[staticmethod]
    fn validate_created_token_exclusions(spec: &Value<'_>, refs: &Value<'_>) -> PyResult<()> {
        exclusions_are_closed(spec, refs)
    }
    #[staticmethod]
    fn permanent_validate(row: &Value<'_>) -> PyResult<()> {
        for (key, description) in [
            ("object_id", "object ID"),
            ("logical_object_id", "logical object ID"),
            ("ref", "reference"),
            ("controller", "controller"),
        ] {
            nonempty(
                &row.getattr(key)?,
                &format!("Destruction set {description}"),
            )?;
        }
        Ok(())
    }
    #[staticmethod]
    fn permanent_fields<'py>(row: &Value<'py>) -> PyResult<Value<'py>> {
        Ok(permanent_fields(row)?.into_any())
    }
    #[staticmethod]
    fn snapshot_validate(value: &Value<'_>) -> PyResult<()> {
        let py = value.py();
        if !value
            .getattr("spec")?
            .is_instance(&attr(py, AFFECTED, "AffectedPermanentSetSpec")?)?
        {
            return Err(error(
                py,
                "Destruction snapshots require a typed affected set",
            ));
        }
        let rows = values(&value.getattr("permanents")?)?;
        let class = attr(py, SETS, "DestructionSetPermanent")?;
        let ids = PySet::empty(py)?;
        let incarnations = PySet::empty(py)?;
        for row in &rows {
            if !row.is_instance(&class)? {
                return Err(error(py, "Destruction snapshots require typed permanents"));
            }
            ids.add(row.getattr("object_id")?)?;
            incarnations.add(row.getattr("logical_object_id")?)?;
        }
        if ids.len() != rows.len() || incarnations.len() != rows.len() {
            return Err(error(
                py,
                "Destruction snapshots require unique permanent identities",
            ));
        }
        attr(py, "builtins", "object")?
            .call_method1("__setattr__", (value, "permanents", tuple(py, &rows)?))?;
        Ok(())
    }
    #[staticmethod]
    fn snapshot_fields<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        let py = value.py();
        let rows = value
            .getattr("permanents")?
            .try_iter()?
            .map(|row| row?.call_method0("to_dict"))
            .collect::<PyResult<Vec<_>>>()?;
        Ok(fields!(py, "spec" => value.getattr("spec")?.call_method0("to_dict")?, "permanents" => PyList::new(py, rows)?).into_any())
    }
    #[staticmethod]
    fn snapshot<'py>(
        host: &Value<'py>,
        actor: &Value<'py>,
        spec: &Value<'py>,
        source: &Value<'py>,
        rows: &Value<'py>,
        excluded: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        snapshot(host, actor, spec, source, rows, excluded)
    }
    #[staticmethod]
    fn settle<'py>(
        host: &Value<'py>,
        actor: &Value<'py>,
        spec: &Value<'py>,
        reason: &Value<'py>,
        source: &Value<'py>,
        prohibit: &Value<'py>,
        selections: &Value<'py>,
        follow: &Value<'py>,
        ordered: &Value<'py>,
        excluded: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        settle(
            host, actor, spec, reason, source, prohibit, selections, follow, ordered, excluded,
        )
    }
}
