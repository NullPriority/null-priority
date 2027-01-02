//! Quote and settle a single paid Room unlock through existing host owners.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PyString, PyTuple};

use crate::python_activation_price_compiler::ROOM_SCOPE;
use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
    values,
};

const ROOM: &str = "quorune.rules.room_unlock";
const DOORS: &str = "quorune.shared_type_doors";
const ACTIONS: &str = "quorune.rules.action_proposals";
const FORMS: &str = "quorune.card_program_faces";
const PRICES: &str = "quorune.activation_cost_modifiers";
const CURRENT: &str = "quorune.semantic_runtime.current_ability_components";

fn game_error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, "quorune.errors", "GameRuleError").and_then(|class| class.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn kind<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, DOORS, name)
}

fn current_doors<'py>(card: &Value<'py>) -> PyResult<Value<'py>> {
    call(card.py(), FORMS, "current_shared_type_doors", (card,), None)
}

fn unlock_discount<'py>(
    host: &Value<'py>,
    actor: &Value<'py>,
    remaining: Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !remaining.gt(0)? {
        return Ok(remaining);
    }
    let sources = call(
        py,
        CURRENT,
        "battlefield_program_sources",
        (host, attr(py, PRICES, "ACTIVATION_GENERIC_COST_EVENT")?),
        Some(&fields!(py, "active_controllers_only" => true)),
    )?;
    let valid = attr(py, CURRENT, "program_is_current_on_source")?;
    let handler = attr(py, PRICES, "ACTIVATION_GENERIC_COST_HANDLER")?;
    let model = attr(py, PRICES, "FixedActivationCostModifierSpec")?;
    let mut remaining = remaining;
    for row in sources.try_iter()? {
        let row = row?;
        let source = row.get_item(0)?;
        if !source.getattr("controller")?.eq(actor)? || truth(&source.getattr("face_down")?)? {
            continue;
        }
        let record = row.get_item(1)?;
        for candidate in row.get_item(2)?.try_iter()? {
            let program = candidate?;
            if !truth(&valid.call1((host, &source, &record, &program))?)? {
                continue;
            }
            for descriptor in program.getattr("handlers")?.try_iter()? {
                let descriptor = descriptor?;
                if !get(&descriptor, "handler_id")?.eq(&handler)?
                    || !exact_int(&get(&descriptor, "schema_version")?, 1)?
                {
                    continue;
                }
                let modifier = get(&descriptor, "modifier")?;
                if !map(&modifier)? || !get(&modifier, "ability_scope")?.eq(ROOM_SCOPE)? {
                    continue;
                }
                let spec = model.call_method1("from_dict", (modifier,))?;
                remaining = call(
                    py,
                    "operator",
                    "add",
                    (remaining, spec.getattr("generic_adjustment")?),
                    None,
                )?;
                if remaining.le(0)? {
                    return Ok(0i32.into_pyobject(py)?.into_any());
                }
            }
        }
    }
    Ok(remaining)
}

fn displayed_cost<'py>(
    printed: &Value<'py>,
    base: &Value<'py>,
    reduced: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = printed.py();
    if reduced.eq(base)? {
        return Ok(printed.clone());
    }
    let mut result = String::new();
    if reduced.gt(0)? {
        result.push_str(&format!("{{{}}}", reduced.str()?));
    }
    for symbol in call(py, "quorune.util", "parse_mana_symbols", (printed,), None)?.try_iter()? {
        let symbol = symbol?;
        if !truth(&symbol.call_method0("isdigit")?)? {
            result.push_str(&format!("{{{}}}", symbol.str()?));
        }
    }
    if result.is_empty() {
        result = "{0}".into();
    }
    Ok(string(py, &result))
}

fn paid_offer<'py>(
    host: &Value<'py>,
    seat: &Value<'py>,
    card: &Value<'py>,
    face: &Value<'py>,
) -> Optional<'py> {
    let py = host.py();
    let printed = get(face, "mana_cost")?;
    if !truth(&printed)? {
        return Ok(None);
    }
    let plan = call(py, "quorune.util", "mana_cost_to_vector", (&printed,), None)?;
    if truth(&plan.get_item(1)?)? {
        return Ok(None);
    }
    let requirements = plan.get_item(0)?;
    let base = requirements.get_item("GENERIC")?;
    let reduced = unlock_discount(host, seat, base.clone())?;
    requirements.set_item("GENERIC", &reduced)?;
    let kwargs = fields!(py, "spend_context" => attr(py, ROOM, "ROOM_UNLOCK_MANA_SPEND_CONTEXT")?);
    if !truth(&host.call_method("_cost_is_affordable", (seat, &requirements), Some(&kwargs))?)? {
        return Ok(None);
    }
    let cost = displayed_cost(&printed, &base, &reduced)?;
    let name = face.get_item("name")?;
    let reference = card.getattr("ref")?;
    let action = attr(py, ROOM, "ROOM_UNLOCK_ACTION")?;
    let payload = fields!(py, "kind" => &action, "card" => &reference, "door" => &name, "room_incarnation" => card.getattr("logical_object_id")?,
        "cost" => &cost, "requirements" => requirements, "auto_pay" => true);
    let action_id = format!("unlock-room:{}:{}", reference.str()?, name.str()?);
    let label = format!("Unlock {} for {}", name.str()?, cost.str()?);
    let kwargs = fields!(py, "action_id" => action_id, "action" => action, "seat" => seat, "label" => label,
        "expiry_revision" => host.getattr("state")?.getattr("revision")?, "payload" => call(py, ACTIONS, "freeze_json", (payload,), None)?);
    Ok(Some(call(py, ACTIONS, "ActionOffer", (), Some(&kwargs))?))
}

fn build_offers<'py>(
    host: &Value<'py>,
    seat: &Value<'py>,
    card: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let mut doors = current_doors(card)?;
    let state = host.getattr("state")?;
    if !truth(&call(
        py,
        DOORS,
        "shared_type_doors_enabled",
        (&state,),
        None,
    )?)? || doors.is_none()
        || !card.getattr("zone")?.eq("battlefield")?
        || !card.getattr("controller")?.eq(seat)?
        || !state.getattr("priority_player")?.eq(seat)?
        || truth(&card.getattr("face_down")?)?
        || truth(&card.getattr("phased_out")?)?
    {
        return tuple(py, &[]);
    }
    if let Err(error) = host.call_method1("_sorcery_timing", (seat,)) {
        if error.matches(py, attr(py, "quorune.errors", "GameRuleError")?)? {
            return tuple(py, &[]);
        }
        return Err(error);
    }
    let overrides = get(&card.getattr("annotations")?, "copy_overrides")?;
    let faces = if !overrides.is_none() {
        call(
            py,
            "quorune.rules.room_copy_values",
            "room_copy_unlock_costs",
            (overrides,),
            None,
        )?
    } else {
        let faces = call(
            py,
            DOORS,
            "printed_shared_type_faces",
            (host.call_method1("card_record", (card,))?,),
            None,
        )?;
        if !truth(&faces)? {
            return tuple(py, &[]);
        }
        let names = faces
            .try_iter()?
            .map(|face| face?.get_item("name"))
            .collect::<PyResult<Vec<_>>>()?;
        doors = doors.call_method1("rebind", (tuple(py, &names)?,))?;
        faces
    };
    let locked = doors.getattr("locked")?;
    let mut result = Vec::new();
    for face in faces.try_iter()? {
        let face = face?;
        if !locked.contains(face.get_item("name")?)? {
            continue;
        }
        if let Some(offer) = paid_offer(host, seat, card, &face)? {
            result.push(offer);
        }
    }
    tuple(py, &result)
}

fn validate_offer(host: &Value<'_>, offer: &Value<'_>, response: &Value<'_>) -> PyResult<()> {
    let py = host.py();
    let supplied = get(response, "proposal_fingerprint")?;
    if supplied.is_none() {
        return Ok(());
    }
    let expires = get(response, "expiry_revision")?;
    let revision = host.getattr("state")?.getattr("revision")?;
    if !expires.get_type().is(&py.get_type::<PyInt>())
        || (!revision.eq(&expires)?
            && !revision.eq(call(py, "operator", "add", (&expires, 1), None)?)?)
        || !supplied.eq(call(
            py,
            "dataclasses",
            "replace",
            (offer,),
            Some(&fields!(py, "expiry_revision" => expires)),
        )?
        .getattr("fingerprint")?)?
    {
        return Err(game_error(py, "The advertised Room unlock is stale"));
    }
    Ok(())
}

fn publish(
    host: &Value<'_>,
    event: &Value<'_>,
    context: &Value<'_>,
    batch: &Value<'_>,
) -> PyResult<()> {
    let py = host.py();
    let actor = context.get_item("actor")?;
    let mut door = get(context, "door")?;
    if !truth(&door)? {
        door = context.get_item("card")?;
    }
    let message = format!("{} unlocked {}.", actor.str()?, door.str()?);
    let kwargs =
        fields!(py, "changed_objects" => PyList::new(py, [context.get_item("card_object_id")?])?);
    host.call_method("_log", (actor, event, message, context), Some(&kwargs))?;
    host.call_method(
        "_dispatch_semantic_event",
        (event, context),
        Some(&fields!(py, "trigger_batch" => batch)),
    )?;
    Ok(())
}

fn collect(
    host: &Value<'_>,
    card: &Value<'_>,
    prior: &Value<'_>,
    current: &Value<'_>,
    actor: &Value<'_>,
    batch: &Value<'_>,
) -> PyResult<()> {
    let py = host.py();
    let before = prior.getattr("locked")?;
    let after = current.getattr("unlocked")?;
    let common = fields!(py, "actor" => actor, "controller" => card.getattr("controller")?, "card" => card.getattr("ref")?,
        "card_object_id" => card.getattr("object_id")?, "logical_object_id" => card.getattr("logical_object_id")?);
    let mut unlocked = false;
    for door in after.try_iter()? {
        let door = door?;
        if before.contains(&door)? {
            unlocked = true;
            let context = common.copy()?;
            context.set_item("door", door)?;
            call(
                py,
                ROOM,
                "_publish_unlock",
                (host, kind(py, "DOOR_UNLOCKED_EVENT")?, context, batch),
                None,
            )?;
        }
    }
    if unlocked && !truth(&current.getattr("locked")?)? {
        call(
            py,
            ROOM,
            "_publish_unlock",
            (host, kind(py, "FULLY_UNLOCKED_EVENT")?, common, batch),
            None,
        )?;
    }
    Ok(())
}

#[pyclass]
pub(crate) struct RoomUnlock;

#[pymethods]
impl RoomUnlock {
    #[staticmethod]
    fn build_room_unlock_offers<'py>(
        host: &Value<'py>,
        seat: &Value<'py>,
        card: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        build_offers(host, seat, card)
    }
    #[staticmethod]
    fn collect_room_unlock_events(
        host: &Value<'_>,
        card: &Value<'_>,
        prior: &Value<'_>,
        current: &Value<'_>,
        actor: &Value<'_>,
        batch: &Value<'_>,
    ) -> PyResult<()> {
        collect(host, card, prior, current, actor, batch)
    }
    #[staticmethod]
    fn publish_unlock(
        host: &Value<'_>,
        event: &Value<'_>,
        context: &Value<'_>,
        batch: &Value<'_>,
    ) -> PyResult<()> {
        publish(host, event, context, batch)
    }
    #[staticmethod]
    fn room_runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        room_runtime_dependencies(program)
    }
    #[staticmethod]
    fn commit_room_unlock<'py>(
        host: &Value<'py>,
        seat: &Value<'py>,
        response: &Value<'py>,
    ) -> PyResult<()> {
        let py = host.py();
        host.call_method1("_check_priority", (seat,))?;
        let reference = get(response, "card")?;
        let door = get(response, "door")?;
        for value in [&reference, &door] {
            if !value.get_type().is(&py.get_type::<PyString>()) || value.len()? == 0 {
                return Err(game_error(
                    py,
                    "A Room unlock requires a permanent and a door",
                ));
            }
        }
        let zones = pyo3::types::PySet::new(py, ["battlefield"])?;
        let card = host.call_method(
            "_resolve_object",
            (seat, reference),
            Some(&fields!(py, "zones" => zones)),
        )?;
        let source_identity = get(response, "room_incarnation")?;
        let mut matched = None;
        for offer in build_offers(host, seat, &card)?.try_iter()? {
            let offer = offer?;
            let payload = offer.call_method0("to_dict")?;
            if payload.get_item("door")?.eq(&door)? {
                matched = Some((offer, payload));
                break;
            }
        }
        let Some((offer, quote)) = matched else {
            return Err(game_error(
                py,
                "The selected Room door cannot currently be unlocked",
            ));
        };
        if !source_identity.eq(card.getattr("logical_object_id")?)? {
            return Err(game_error(
                py,
                "The selected Room door cannot currently be unlocked",
            ));
        }
        validate_offer(host, &offer, response)?;
        let prior = current_doors(&card)?;
        let prepared = prior.call_method1("unlock", (&door,))?;
        let state = host.getattr("state")?;
        let player = state.getattr("players")?.get_item(seat)?;
        call(
            py,
            "quorune.mana_undo",
            "clear_mana_undo_stack",
            (player.getattr("stats")?,),
            None,
        )?;
        let payment = host.call_method(
            "_pay_for_cost",
            (seat, quote.get_item("requirements")?, response),
            Some(
                &fields!(py, "spend_context" => attr(py, ROOM, "ROOM_UNLOCK_MANA_SPEND_CONTEXT")?),
            ),
        )?;
        let current = host
            .getattr("state")?
            .getattr("cards")?
            .call_method1("get", (card.getattr("object_id")?,))?;
        if current.is_none()
            || !current.getattr("zone")?.eq("battlefield")?
            || !current.getattr("controller")?.eq(seat)?
            || !current.getattr("logical_object_id")?.eq(source_identity)?
            || !current_doors(&current)?.eq(&prior)?
            || truth(&current.getattr("face_down")?)?
            || truth(&current.getattr("phased_out")?)?
        {
            return Err(game_error(
                py,
                "The Room changed while its unlock cost was being paid",
            ));
        }
        current.setattr("shared_type_doors", &prepared)?;
        let spent = PyDict::new(py);
        for pair in payment
            .getattr("spent")?
            .call_method0("items")?
            .try_iter()?
        {
            let pair = pair?;
            let value = pair.get_item(1)?;
            if truth(&value)? {
                spent.set_item(pair.get_item(0)?, value)?;
            }
        }
        let payload =
            fields!(py, "card" => current.getattr("ref")?, "door" => &door, "payment" => spent);
        let kwargs = fields!(py, "changed_objects" => PyList::new(py, [current.getattr("object_id")?])?, "changed_players" => PyList::new(py, [seat])?);
        host.call_method(
            "_log",
            (
                seat,
                "room.unlock_payment",
                format!("{} paid to unlock {}.", seat.str()?, door.str()?),
                payload,
            ),
            Some(&kwargs),
        )?;
        let batch = PyList::empty(py).into_any();
        collect(host, &current, &prior, &prepared, seat, &batch)?;
        call(
            py,
            "quorune.trigger_processing",
            "enqueue_trigger_batch",
            (host, batch),
            None,
        )?;
        host.getattr("turn_priority")?
            .call_method1("complete_special_action", (seat,))?;
        Ok(())
    }
}

fn room_runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let condition = program.getattr("event_condition")?;
    let event = program.getattr("event")?;
    let zone = program.getattr("active_zone")?;
    let handlers = program.getattr("handlers")?;
    let provider_shape = attr(py, PRICES, "ACTIVATION_GENERIC_COST_EVENT")?;
    for handler in handlers.try_iter()? {
        let handler = handler?;
        let modifier = get(&handler, "modifier")?;
        if !map(&modifier)? || !get(&modifier, "ability_scope")?.eq(ROOM_SCOPE)? {
            continue;
        }
        let exact = attr(
            py,
            "quorune.semantic_runtime.activation_costs",
            "FixedActivationCostModifierHandler",
        )?
        .call0()?;
        exact.call_method1("validate", (handler,))?;
        if !event.eq(&provider_shape)?
            || !zone.eq("battlefield")?
            || handlers.len()? != 1
            || !condition.is_none()
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("target_schema")?.is_none()
            || truth(&program.getattr("effects")?)?
        {
            return Err(PyValueError::new_err(
                "Room reduction requires one exact controller-only battlefield modifier",
            ));
        }
        return tuple(
            py,
            &[attr(py, PRICES, "ACTIVATION_GENERIC_COST_CAPABILITY")?],
        );
    }
    if map(&condition)? && condition.contains("card_form_rule")? {
        let descriptor = condition.get_item("card_form_rule")?;
        if map(&descriptor)? && get(&descriptor, "kind")?.eq(kind(py, "SHARED_TYPE_FORM")?)? {
            if !exact_fields(&descriptor, &["kind", "schema_version", "faces"])?
                || !exact_int(&get(&descriptor, "schema_version")?, 1)?
                || !np_python_bridge::python_scalar_bridge::sequence(&get(&descriptor, "faces")?)
            {
                return Err(PyValueError::new_err(
                    "Shared type line form fields are malformed",
                ));
            }
            let faces = get(&descriptor, "faces")?;
            let doors = call(
                py,
                DOORS,
                "SharedTypeDoors",
                (PyTuple::new(py, values(&faces)?)?,),
                None,
            )?;
            let provenance = program.getattr("provenance")?;
            if !get(&provenance, "face_id")?.eq(doors.getattr("faces")?.get_item(0)?)?
                || !get(&provenance, "source_kind")?.eq("type_line")?
                || !event.eq("intrinsic_ability")?
                || !zone.eq("all")?
                || truth(&program.getattr("effects")?)?
                || truth(&handlers)?
            {
                return Err(PyValueError::new_err(
                    "Shared type line form must be pinned to its first printed face",
                ));
            }
            return tuple(py, &[kind(py, "SHARED_TYPE_FORM_CAPABILITY")?]);
        }
    }
    let subscriptions = attr(
        py,
        "quorune.rules.event_subscriptions",
        "FixedEventSubscriptionSet",
    )?
    .call_method1("from_condition", (&condition,))?;
    let unlocked = kind(py, "DOOR_UNLOCKED_EVENT")?;
    let fully_unlocked = kind(py, "FULLY_UNLOCKED_EVENT")?;
    if event.eq(&unlocked)? {
        let face = get(&program.getattr("provenance")?, "face_id")?;
        let expected = fields!(py, "all" => PyList::new(py, [fields!(py, "field" => "card", "op" => "eq", "value" => "$source.ref"),
            fields!(py, "field" => "actor", "op" => "eq", "value" => "$source.controller"), fields!(py, "field" => "door", "op" => "eq", "value" => &face)])?);
        if !face.get_type().is(&py.get_type::<PyString>())
            || face.len()? == 0
            || !condition.eq(expected)?
            || !zone.eq("battlefield")?
        {
            return Err(PyValueError::new_err(
                "An own-door subscription requires its source, controller and printed face",
            ));
        }
        return tuple(py, &[kind(py, "ROOM_UNLOCK_EVENT_CAPABILITY")?]);
    }
    if !subscriptions.is_none() {
        let full = subscriptions.call_method1("subscription_for", (&fully_unlocked,))?;
        if !full.is_none() {
            let seat = if zone.eq("graveyard")? {
                "$source.owner"
            } else {
                "$source.controller"
            };
            let actor = fields!(py, "field" => "actor", "op" => "eq", "value" => seat);
            if !event.eq("permanent.enter")?
                || (!zone.eq("battlefield")? && !zone.eq("graveyard")?)
                || subscriptions.getattr("subscriptions")?.len()? != 2
                || subscriptions
                    .call_method1("subscription_for", ("permanent.enter",))?
                    .is_none()
                || !full
                    .call_method0("to_dict")?
                    .get_item("condition")?
                    .eq(actor)?
            {
                return Err(PyValueError::new_err(
                    "Full-unlock subscription requires independent entry and controller predicates",
                ));
            }
            return tuple(py, &[kind(py, "ROOM_UNLOCK_EVENT_CAPABILITY")?]);
        }
    }
    let event = event.call_method1("removesuffix", (".self",))?;
    if event.eq(unlocked)? || event.eq(fully_unlocked)? {
        return Err(PyValueError::new_err(
            "Room event requires its represented subscription",
        ));
    }
    tuple(py, &[])
}
