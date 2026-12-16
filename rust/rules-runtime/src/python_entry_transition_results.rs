//! Current-entry identity, retained observations, and publishing existing typed intents.

use crate::python_scalar_bridge::{Value, attr, call, fields, get, map, truth, tuple, values};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

const OWNER: &str = "quorune.entry_results";
const DESIGN: &str = "quorune.entry_designations";
const REVEAL: &str = "quorune.effect_runtime.hand_inspection";
const EXILE: &str = "quorune.linked_ability_exile_state";

fn error(kind: &Value<'_>, message: &str) -> PyErr {
    match kind.call1((message,)) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}
fn wrap(kind: &Value<'_>, failure: PyErr) -> PyErr {
    let py = kind.py();
    let message = match failure.value(py).str() {
        Ok(text) => text.to_string_lossy().into_owned(),
        Err(error) => return error,
    };
    let error = error(kind, &message);
    error.set_cause(py, Some(failure));
    error
}
fn val_error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn prepared_payload<'py>(pending: &Value<'py>) -> PyResult<Value<'py>> {
    pending.getattr("event")?.getattr("payload")
}

fn designate<'py>(host: &Value<'py>, card: &Value<'py>, specified: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let kinds = attr(py, DESIGN, "EntryDesignationKind")?;
    let constructor = attr(
        py,
        "quorune.semantic_runtime.intents",
        "SetCardDesignationIntent",
    )?;
    let write = |name: Value<'py>, value: Value<'py>| -> PyResult<()> {
        let kwargs = fields!(py,"object_ref"=>card.getattr("ref")?,"actor"=>card.getattr("controller")?,"value"=>value,
            "designation"=>name,"reason"=>"intrinsic battlefield-entry choice");
        host.call_method1(
            "set_card_designation_intent",
            (constructor.call((), Some(&kwargs))?,),
        )?;
        Ok(())
    };
    for (field, variant) in [
        ("color", "COLOR"),
        ("number", "NUMBER_ONE_TO_TEN"),
        ("creature_type", "CREATURE_TYPE"),
        ("basic_land_type", "BASIC_LAND_TYPE"),
        ("faction", "FACTION"),
        ("jeskai_temur_faction", "JESKAI_TEMUR_FACTION"),
        ("temur_sultai_faction", "TEMUR_SULTAI_FACTION"),
    ] {
        let observed = get(specified, field)?;
        if !observed.is_none() {
            let kind = kinds.getattr(variant)?;
            let sealed = call(py, DESIGN, "validate_designation", (&kind, observed), None)?;
            write(kind.getattr("annotation")?, sealed)?;
        }
    }
    let name = get(specified, "card_name")?;
    if !name.is_none() {
        write(
            pyo3::types::PyString::new(py, "chosen_name").into_any(),
            call(py, DESIGN, "validate_bound_entry_card_name", (name,), None)?,
        )?;
    }
    Ok(())
}

fn old_copy<'py>(card: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        card.py(),
        "quorune.rules.linked_entry_opponent",
        "entry_opponent_copy_form",
        (card,),
        None,
    )
}
fn retain(card: &Value<'_>) -> PyResult<()> {
    call(card.py(), OWNER, "retain_linked_copy_forms", (card,), None)?;
    Ok(())
}
fn bind_opponent<'py>(host: &Value<'py>, pending: &Value<'py>, card: &Value<'py>) -> PyResult<()> {
    let py = card.py();
    let raw = prepared_payload(pending)?
        .call_method1("get", (attr(py, DESIGN, "ENTRY_OPPONENT_FIELD")?,))?;
    if raw.is_none() {
        return Ok(());
    }
    if !card.getattr("zone")?.eq("battlefield")? {
        return Err(val_error(
            "An entry opponent choice requires its completed battlefield entry",
        ));
    }
    let choice = attr(py, DESIGN, "EntryOpponentChoice")?.call_method1("from_dict", (raw,))?;
    if truth(&choice.getattr("changes_entry_controller")?)? {
        return Ok(());
    }
    let provider = if host.is_none() {
        py.None().into_bound(py)
    } else {
        host.getattr("semantics")?
            .call_method1("get", (choice.getattr("entry_program_key")?,))?
    };
    let seat = choice.getattr("seat")?;
    if truth(&choice.getattr("any_player")?)? {
        if host.is_none()
            || !host.getattr("active_seats")?.contains(&seat)?
            || provider.is_none()
            || !get(&provider.getattr("provenance")?, "template_id")?.eq(attr(
                py,
                DESIGN,
                "LINKED_ENTRY_PLAYER_TEMPLATE",
            )?)?
            || !truth(&host.call_method1("semantic_program_is_current_trusted", (&provider,))?)?
        {
            return Err(val_error(
                "The selected player requires its original admitted entry component",
            ));
        }
    } else {
        if !provider.is_none()
            && get(&provider.getattr("provenance")?, "template_id")?.eq(attr(
                py,
                DESIGN,
                "COUNTED_ENTRY_OPPONENT_TEMPLATE",
            )?)?
        {
            return Ok(());
        }
        if seat.eq(card.getattr("controller")?)? {
            return Err(val_error("The initial entry choice requires an opponent"));
        }
    }
    retain(card)?;
    let bound = call(
        py,
        DESIGN,
        "BoundEntryOpponentChoice",
        (
            choice,
            card.getattr("logical_object_id")?,
            card.getattr("active_face")?,
            old_copy(card)?,
        ),
        None,
    )?
    .call_method0("to_dict")?;
    card.getattr("annotations")?
        .set_item(attr(py, DESIGN, "LINKED_ENTRY_OPPONENT_FIELD")?, bound)
}
fn bind_color<'py>(host: &Value<'py>, prepared: &Value<'py>, card: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let owner = "quorune.rules.chosen_color_target_shapes";
    let color = get(&prepared_payload(prepared)?, "entry_chosen_color")?;
    if host.is_none() || color.is_none() || !card.getattr("zone")?.eq("battlefield")? {
        return Ok(());
    }
    let keys = call(py, owner, "linked_color_entry_programs", (host, card), None)?;
    if truth(&keys)? {
        retain(card)?;
        let value = call(
            py,
            owner,
            "linked_color_entry_binding",
            (card, color, keys),
            None,
        )?;
        card.getattr("annotations")?
            .set_item(attr(py, owner, "LINKED_ENTRY_COLOR_FIELD")?, value)?;
    }
    Ok(())
}
fn bind_type<'py>(host: &Value<'py>, prepared: &Value<'py>, card: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    let owner = "quorune.linked_card_type";
    let raw =
        prepared_payload(prepared)?.call_method1("get", (attr(py, owner, "ENTRY_FIELD")?,))?;
    if raw.is_none() {
        return Ok(());
    }
    if host.is_none() || !card.getattr("zone")?.eq("battlefield")? {
        return Err(val_error(
            "The linked card type requires its completed battlefield entry",
        ));
    }
    let choice = attr(py, owner, "LinkedCardTypeChoice")?.call_method1("from_dict", (raw,))?;
    let card_oracle = call(
        py,
        "quorune.entry_copy",
        "copiable_oracle_id",
        (card,),
        None,
    )?;
    let record = host
        .getattr("card_db")?
        .call_method1("by_oracle_id", (card_oracle,))?;
    let sem = host
        .getattr("semantics")?
        .call_method1("programs_for_oracle", (record.getattr("oracle_id")?,))?;
    let pair = choice.getattr("templates")?;
    let entry_template = pair.get_item(0)?;
    let consumer_template = pair.get_item(1)?;
    let component = choice.getattr("component_id")?;
    let mut valid = false;
    let mut consumers = Vec::new();
    for program in sem.try_iter()? {
        let program = program?;
        if !truth(&call(
            py,
            "quorune.card_program_faces",
            "program_matches_face",
            (&record, &program, card),
            None,
        )?)? || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        {
            continue;
        }
        let template = get(&program.getattr("provenance")?, "template_id")?;
        let key = program.getattr("key")?;
        if template.eq(&entry_template)? && component.eq(format!("{}:0", key.str()?))? {
            valid = true;
        }
        if template.eq(&consumer_template)? {
            consumers.push(key);
        }
    }
    if !valid || consumers.len() != 1 {
        return Ok(());
    }
    retain(card)?;
    let result = fields!(py,"choice"=>choice.call_method0("to_dict")?,"logical_object_id"=>card.getattr("logical_object_id")?,
        "face"=>card.getattr("active_face")?,"copy_form"=>old_copy(card)?,"consumer"=>&consumers[0]);
    card.getattr("annotations")?
        .set_item(attr(py, owner, "ANNOTATION")?, result)
}

fn identity<'py>(
    prepared: &Value<'py>,
    card: &Value<'py>,
    error_type: &Value<'py>,
    preserve: bool,
    host: &Value<'py>,
) -> PyResult<()> {
    let py = card.py();
    call(
        py,
        OWNER,
        "commit_prepared_copy_values",
        (prepared, card),
        Some(&fields!(py,"error_type"=>error_type,"preserve_physical_face"=>preserve)),
    )?;
    if !host.is_none() && card.getattr("zone")?.eq("battlefield")? {
        call(
            py,
            "quorune.day_night",
            "commit_initial_day_entry",
            (host, prepared),
            Some(&fields!(py,"reason"=>"It becomes day as this permanent enters")),
        )?;
        call(
            py,
            "quorune.effect_runtime.linked_loyalty_emblem",
            "commit_linked_loyalty_entry_emblem",
            (host, prepared, card),
            None,
        )
        .map_err(|failure| {
            if failure.is_instance_of::<PyValueError>(py) {
                wrap(error_type, failure)
            } else {
                failure
            }
        })?;
    }
    if prepared_payload(prepared)?.contains(attr(
        py,
        "quorune.rules.linked_graveyard_entry",
        "LINKED_GRAVEYARD_RESULTS_FIELD",
    )?)? {
        if host.is_none() {
            return Err(error(
                error_type,
                "Linked graveyard entry requires its zone owner",
            ));
        }
        call(
            py,
            EXILE,
            "commit_linked_graveyard_entry",
            (host, prepared, card),
            None,
        )?;
    }
    (|| -> PyResult<()> {
        bind_opponent(host, prepared, card)?;
        bind_color(host, prepared, card)?;
        bind_type(host, prepared, card)?;
        call(
            py,
            "quorune.tribute_entry_results",
            "commit_tribute_entry_outcomes",
            (prepared, card),
            None,
        )?;
        if !host.is_none() {
            call(
                py,
                "quorune.zone_devour",
                "commit_devour_entry_receipt",
                (host, prepared, card),
                None,
            )?;
        }
        Ok(())
    })()
    .map_err(|failure| {
        if failure.is_instance_of::<PyValueError>(py) || failure.is_instance_of::<PyTypeError>(py) {
            wrap(error_type, failure)
        } else {
            failure
        }
    })
}

fn complete<'py>(
    host: &Value<'py>,
    prepared: &Value<'py>,
    card: &Value<'py>,
    reason: &Value<'py>,
    log: &Value<'py>,
    error_type: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let payload = prepared_payload(prepared)?;
    let reveals = call(
        py,
        "quorune.rules.amplify",
        "amplify_hand_reveals",
        (&payload,),
        None,
    )?;
    let rows = values(&reveals)?;
    for row in &rows {
        call(py, REVEAL, "validate_entry_hand_reveal", (host, row), None)?;
    }
    let primary = payload.call_method1(
        "get",
        (attr(py, "quorune.entry_reveal", "ENTRY_REVEAL_FIELD")?,),
    )?;
    let opts = fields!(py,"source_ref"=>card.getattr("ref")?);
    for value in std::iter::once(primary).chain(rows) {
        call(
            py,
            REVEAL,
            "commit_entry_hand_reveal",
            (host, value),
            Some(&opts),
        )?;
    }
    let mode = call(
        py,
        "quorune.token_copy_value_model",
        "token_copy_value_mode",
        (host,),
        None,
    )?;
    identity(prepared, card, error_type, mode.eq(1)?, host)?;
    let event = prepared.getattr("event")?;
    (|| -> PyResult<()> {
        let owner = "quorune.rules.entry_subtype_grants";
        let grant = call(py, owner, "entry_subtype_grants", (&event,), None)?;
        call(
            py,
            owner,
            "commit_entry_subtype_grants",
            (host, card, grant),
            None,
        )?;
        call(
            py,
            "quorune.rules.entry_enchantment_setting",
            "commit_resolution_entry_enchantment",
            (host, card, &event),
            None,
        )?;
        if payload.contains("resolution_entry_artifact")? {
            call(
                py,
                "quorune.rules.artifact_entry",
                "commit_entry",
                (host, card, &event),
                None,
            )?;
        }
        if payload.contains("resolution_borg_assimilation")? {
            call(
                py,
                "quorune.rules.borg_entry_setting",
                "commit_entry",
                (host, card, &event),
                None,
            )?;
        }
        Ok(())
    })()
    .map_err(|failure| {
        if failure.is_instance_of::<PyValueError>(py) || failure.is_instance_of::<PyTypeError>(py) {
            wrap(error_type, failure)
        } else {
            failure
        }
    })?;
    let counters = call(
        py,
        "quorune.counter_placement",
        "commit_counter_events_from_resolution",
        (host, prepared),
        Some(
            &fields!(py,"reason"=>reason,"log"=>log,"error_type"=>error_type,"dispatch_events"=>false),
        ),
    )?;
    let key = attr(py, "quorune.preparation_model", "PREPARE_ENTRY_FIELD")?;
    if card.getattr("zone")?.eq("battlefield")? && payload.contains(&key)? {
        let spell = attr(py, "quorune.preparation_model", "PrepareSpellSpec")?
            .call_method1("from_dict", (payload.get_item(key)?,))?;
        call(
            py,
            "quorune.preparation",
            "become_prepared",
            (host, card),
            Some(&fields!(py,"spell"=>spell)),
        )?;
    }
    let owner = "quorune.entry_keyword_grants";
    let kind = attr(py, owner, "EntryKeywordGrantError")?;
    call(
        py,
        owner,
        "commit_entry_keyword_grants",
        (host, card, prepared.getattr("keyword_grants")?),
        None,
    )
    .map_err(|failure| match failure.matches(py, &kind) {
        Ok(true) => wrap(error_type, failure),
        _ => failure,
    })?;
    Ok(counters)
}

fn amplify<'py>(
    host: &Value<'py>,
    batch: &Value<'py>,
    effects: &Value<'py>,
    selection: &Value<'py>,
    error_type: &Value<'py>,
) -> PyResult<()> {
    let py = host.py();
    for event in batch.getattr("events")?.try_iter()? {
        let rows = call(
            py,
            "quorune.rules.amplify",
            "amplify_hand_reveals",
            (event?.getattr("payload")?,),
            None,
        )?;
        for row in rows.try_iter()? {
            call(py, REVEAL, "validate_entry_hand_reveal", (host, row?), None)?;
        }
    }
    if !map(selection)? || !truth(&get(selection, "objects")?)? {
        return Ok(());
    }
    let effect_id = selection.get_item("effect_id")?;
    for effect in effects.try_iter()? {
        let effect = effect?;
        if !effect.getattr("effect_id")?.eq(&effect_id)? {
            continue;
        }
        let class = attr(py, "quorune.replacement.amplify", "AmplifyEntryOperation")?;
        for op in effect.getattr("operations")?.try_iter()? {
            let op = op?;
            if !op.is_instance(&class)? {
                continue;
            }
            let captured = PyDict::new(py);
            for row in op.getattr("candidates")?.try_iter()? {
                let row = row?;
                captured.set_item(row.getattr("ref")?, row)?;
            }
            for item in selection.get_item("objects")?.try_iter()? {
                let item = item?;
                let Some(row) = captured.get_item(item)? else {
                    return Err(error(
                        error_type,
                        "Amplify selected an uncaptured hand card",
                    ));
                };
                let card = call(
                    py,
                    REVEAL,
                    "validate_entry_hand_reveal",
                    (host, row.call_method0("reveal")?),
                    None,
                )?;
                let types = call(
                    py,
                    "quorune.semantic_runtime.amplify",
                    "hand_creature_types",
                    (host, card),
                    None,
                )?;
                if !types.eq(row.getattr("creature_types")?)? {
                    return Err(error(
                        error_type,
                        "Amplify selected card's creature types changed during the choice",
                    ));
                }
            }
        }
        break;
    }
    Ok(())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct EntryTransitionResults;
#[pymethods]
impl EntryTransitionResults {
    #[staticmethod]
    fn designate<'py>(host: &Value<'py>, card: &Value<'py>, options: &Value<'py>) -> PyResult<()> {
        designate(host, card, options)
    }
    #[staticmethod]
    fn identity<'py>(
        prepared: &Value<'py>,
        card: &Value<'py>,
        error_type: &Value<'py>,
        preserve: bool,
        host: &Value<'py>,
    ) -> PyResult<()> {
        identity(prepared, card, error_type, preserve, host)
    }
    #[staticmethod]
    fn commit<'py>(
        host: &Value<'py>,
        pending: &Value<'py>,
        card: &Value<'py>,
        reason: &Value<'py>,
        log: &Value<'py>,
        error_type: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete(host, pending, card, reason, log, error_type)
    }
    #[staticmethod]
    fn amplify<'py>(
        host: &Value<'py>,
        batch: &Value<'py>,
        effects: &Value<'py>,
        selection: &Value<'py>,
        error_type: &Value<'py>,
    ) -> PyResult<()> {
        amplify(host, batch, effects, selection, error_type)
    }
}
