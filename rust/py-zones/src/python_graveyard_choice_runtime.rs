//! Snapshot and resume the existing public graveyard choice families.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple};

use crate::python_graveyard_return_rules::{
    RETURN_VERSION_FIELD, RULES, make_public_return_choice, public_return_single,
};
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const MODEL: &str = "quorune.semantic_choices.model";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const ZONE: &str = "quorune.public_zone_moves";
const INTENTS: &str = "quorune.semantic_runtime.intents";
const MOVE_INTENT: &str = "quorune.semantic_runtime.zone_move_intent";
const PAIR: &str = "graveyard_return_pair";
const SNAPSHOT: &str = "_each_graveyard_rows";
const GRAVEYARD: (&str,) = ("graveyard",);

fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODEL, "SemanticChoiceError").and_then(|exception| exception.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn wrap(error_value: PyErr, py: Python<'_>) -> PyErr {
    if !error_value.is_instance_of::<PyValueError>(py)
        && !error_value.is_instance_of::<PyTypeError>(py)
    {
        return error_value;
    }
    let formatted = error_value.to_string();
    let message = error_value.value(py).str();
    let message = message
        .as_ref()
        .ok()
        .and_then(|value| value.to_str().ok())
        .unwrap_or(&formatted);
    let result = error(py, message);
    result.set_cause(py, Some(error_value));
    result
}

fn freeze<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}

fn prepared<'py>(effect: &Value<'py>, request: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        effect.py(),
        MODEL,
        "SemanticChoicePreparation",
        (request, freeze(effect)?),
        None,
    )
}

fn automatic<'py>(
    effect: &Value<'py>,
    reason: &str,
    prep_intents: &[Value<'py>],
    prepend: &[Value<'py>],
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let auto = call(
        py,
        MODEL,
        "AutoContinue",
        (reason,),
        Some(&fields!(py, "prepend_effects" => tuple(py, prepend)?)),
    )?;
    let kwargs =
        fields!(py, "auto_continue" => auto, "preparation_intents" => tuple(py, prep_intents)?);
    call(
        py,
        MODEL,
        "SemanticChoicePreparation",
        (py.None(), freeze(effect)?),
        Some(&kwargs),
    )
}

fn complete<'py>(
    py: Python<'py>,
    intents: &[Value<'py>],
    prepend: &[Value<'py>],
    repeat: Option<Value<'py>>,
) -> PyResult<Value<'py>> {
    let kwargs = fields!(py, "intents" => tuple(py, intents)?, "prepend_effects" => tuple(py, prepend)?,
        "repeat_effect" => repeat.unwrap_or_else(|| py.None().into_bound(py)));
    call(py, MODEL, "SemanticChoiceCompletion", (), Some(&kwargs))
}

fn object_choice<'py>(
    legal: &Value<'py>,
    field: &str,
    minimum: usize,
    maximum: usize,
    optional: bool,
    owner: &str,
    extras: Option<Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = legal.py();
    let kwargs = fields!(py, "minimum" => minimum, "maximum" => maximum, "optional" => optional, "owner_relation" => owner);
    if let Some(value) = extras {
        kwargs.set_item("schema_extras", value)?;
    }
    call(
        py,
        MODEL,
        "ObjectChoice",
        (field, legal, GRAVEYARD),
        Some(&kwargs),
    )
}

fn request<'py>(choice: &Value<'py>, prompt: &str, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = choice.py();
    let kwargs =
        fields!(py, "prompt" => prompt, "choice" => choice, "public_context" => freeze(context)?);
    call(py, MODEL, "SemanticChoiceRequest", (), Some(&kwargs))
}

fn strict_text(value: &Value<'_>, nullable_empty: bool) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>())
        && (nullable_empty || value.len()? != 0))
}

fn attr_bool(value: &Value<'_>, field: &str) -> PyResult<bool> {
    truth(&value.getattr(field)?)
}
fn active_seats<'py>(query: &Value<'py>) -> PyResult<Value<'py>> {
    query.getattr("active_seats")
}

fn subset_fields(value: &Value<'_>, allowed: &[&str]) -> PyResult<bool> {
    for field in value.try_iter()? {
        let field = field?;
        let Ok(name) = field.extract::<String>() else {
            return Ok(false);
        };
        if !allowed.contains(&name.as_str()) {
            return Ok(false);
        }
    }
    Ok(true)
}

fn public_move_object<'py>(row: &Value<'py>) -> PyResult<Value<'py>> {
    attr(row.py(), ZONE, "PublicZoneMoveObject")?.call_method1("from_row", (row,))
}

fn public_move_decoder<'py>(obj: &Value<'py>) -> PyResult<Value<'py>> {
    attr(obj.py(), ZONE, "PublicZoneMoveObject")?
        .call_method1("from_dict", (obj,))
        .map_err(|err| wrap(err, obj.py()))
}

fn graveyard_row<'py>(query: &Value<'py>, id: &Value<'py>) -> PyResult<Value<'py>> {
    query.call_method(
        "object",
        (id,),
        Some(&fields!(query.py(), "zones" => GRAVEYARD)),
    )
}

fn graveyard_rows<'py>(query: &Value<'py>) -> PyResult<Value<'py>> {
    query.call_method(
        "objects",
        (),
        Some(&fields!(query.py(), "zones" => GRAVEYARD)),
    )
}

fn row_ref<'py>(row: &Value<'py>) -> PyResult<Value<'py>> {
    row.getattr("ref")
}

fn candidate_refs<'py>(query: &Value<'py>) -> PyResult<Value<'py>> {
    query.call_method0("choice_candidate_refs")
}

fn sorted_rows<'py>(rows: Vec<Value<'py>>) -> PyResult<Vec<Value<'py>>> {
    let sortable = rows
        .into_iter()
        .map(|row| {
            Ok((
                row.getattr("owner")?.extract::<String>()?,
                row.getattr("ref")?.extract::<String>()?,
                row,
            ))
        })
        .collect::<PyResult<Vec<_>>>()?;
    let mut sortable = sortable;
    sortable.sort_by(
        |(first_owner, first_ref, _), (second_owner, second_ref, _)| {
            first_owner
                .cmp(second_owner)
                .then_with(|| first_ref.cmp(second_ref))
        },
    );
    Ok(sortable.into_iter().map(|(_, _, row)| row).collect())
}

fn each_public_return_rows<'py>(query: &Value<'py>, single: bool) -> PyResult<Vec<Value<'py>>> {
    let py = query.py();
    let refs = PySet::new(py, values(&candidate_refs(query)?)?)?;
    let owners = active_seats(query)?;
    let shape = attr(py, RULES, "EACH_GRAVEYARD_RETURN_QUERY")?;
    let matches = attr(py, "quorune.object_query", "object_matches_query")?;
    let mut rows = Vec::new();
    for row in graveyard_rows(query)?.try_iter()? {
        let row = row?;
        if !refs.contains(row_ref(&row)?)?
            || !owners.contains(row.getattr("owner")?)?
            || !truth(&matches.call1((&row, &shape))?)?
        {
            continue;
        }
        if single
            && (!attr_bool(&row, "physical_card")?
                || attr_bool(&row, "face_down")?
                || !row.getattr("types")?.contains("creature")?)
        {
            continue;
        }
        rows.push(row);
    }
    sorted_rows(rows)?.iter().map(public_move_object).collect()
}

fn validated_each_effect<'py>(effect: &Value<'py>, actor: &Value<'py>) -> PyResult<Option<bool>> {
    let single = public_return_single(effect)?;
    if !effect.eq(make_public_return_choice(actor, single)?)?
        || !exact_int(
            &get(effect, RETURN_VERSION_FIELD)?,
            if single { 2 } else { 1 },
        )?
    {
        return Ok(None);
    }
    Ok(Some(single))
}

fn prepare_each<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let actor = context.getattr("actor")?;
    let version = validated_each_effect(effect, &actor)?;
    if !actor.eq(context.getattr("stack_controller")?)? || version.is_none() {
        return Err(error(
            py,
            "Each graveyard choice requires the spell's resolving controller",
        ));
    }
    let single = version.unwrap_or(false);
    let query = context.getattr("query")?;
    let rows = each_public_return_rows(&query, single)?;
    if rows.is_empty() {
        return automatic(
            effect,
            "No eligible cards in the current graveyards",
            &[],
            &[],
        );
    }
    let groups = PyDict::new(py);
    let mut objects = Vec::new();
    let mut legal = Vec::new();
    let mut snapshot = Vec::new();
    for row in rows {
        let id = row_ref(&row)?;
        let owner = row.getattr("owner")?;
        let name = graveyard_row(&query, &id)?.getattr("printed_name")?;
        if !single {
            if !groups.contains(&owner)? {
                groups.set_item(&owner, PyList::empty(py))?;
            }
            groups
                .as_any()
                .get_item(&owner)?
                .call_method1("append", (&id,))?;
        }
        objects.push(fields!(py, "id" => &id, "owner" => owner, "name" => name));
        legal.push(id);
        snapshot.push(row.call_method0("to_dict")?);
    }
    let (prompt, count) = if single {
        ("Choose one creature card from any graveyard.", 1)
    } else {
        (
            "Choose one creature or planeswalker card from each graveyard with an eligible card.",
            groups.len(),
        )
    };
    let choice = object_choice(
        &tuple(py, &legal)?,
        "cards",
        count,
        count,
        false,
        "any",
        None,
    )?;
    let public = fields!(py, "stack" => context.getattr("stack_ref")?, "operation" => "choose_option", "objects" => PyList::new(py, objects)?);
    if !single {
        public.set_item("graveyard_groups", groups)?;
    }
    let continuation = dict_copy(effect)?;
    continuation.set_item(SNAPSHOT, PyList::new(py, snapshot)?)?;
    prepared(
        continuation.as_any(),
        &request(&choice, prompt, public.as_any())?,
    )
}

fn complete_each<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = response.py();
    let effect = dict_copy(&continuation.getattr("effect")?)?;
    let actor = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    let snapshot = effect.call_method1("pop", (SNAPSHOT, py.None()))?;
    let version = validated_each_effect(effect.as_any(), &actor)?;
    if version.is_none() || !active_seats(query)?.contains(&actor)? || !sequence(&snapshot) {
        return Err(error(
            py,
            "Each graveyard choice lost its resolving controller",
        ));
    }
    let single = version.unwrap_or(false);
    let rows = each_public_return_rows(query, single)?;
    let retained = snapshot
        .try_iter()?
        .map(|row| public_move_decoder(&row?))
        .collect::<PyResult<Vec<_>>>()?;
    if !tuple(py, &rows)?.eq(tuple(py, &retained)?)? {
        return Err(error(py, "The public graveyard candidates changed"));
    }
    let refs = get(response, "cards")?;
    let by_ref = PyDict::new(py);
    let owners = PySet::empty(py)?;
    for row in rows {
        owners.add(row.getattr("owner")?)?;
        by_ref.set_item(row_ref(&row)?, row)?;
    }
    if !subset_fields(
        response,
        &["cards", "action_id", "action", "choice_schema", "label"],
    )? || !sequence(&refs)
    {
        return Err(error(
            py,
            if single {
                "Choose an offered graveyard card"
            } else {
                "Choose one offered card per graveyard"
            },
        ));
    }
    let mut selected = Vec::new();
    let selected_owners = PySet::empty(py)?;
    for id in refs.try_iter()? {
        let id = id?;
        if !strict_text(&id, false)? || !by_ref.contains(&id)? {
            return Err(error(
                py,
                if single {
                    "Choose an offered graveyard card"
                } else {
                    "Choose one offered card per graveyard"
                },
            ));
        }
        let row = by_ref.as_any().get_item(id)?;
        selected_owners.add(row.getattr("owner")?)?;
        selected.push(row);
    }
    if single {
        if selected.len() != 1 {
            return Err(error(py, "Choose exactly one eligible creature card"));
        }
        let owner = attr(py, ZONE, "PublicBattlefieldController")?.getattr("ACTOR")?;
        let kwargs = fields!(py, "actor" => actor, "object_refs" => (row_ref(&selected[0])?,),
            "expected_zones" => GRAVEYARD, "destination" => "battlefield", "reason" => "Return the selected graveyard creature",
            "battlefield_controller" => owner);
        let intent = call(
            py,
            MOVE_INTENT,
            "MultiownerFrontFaceGraveyardReturnIntent",
            (),
            Some(&kwargs),
        )?;
        return complete(py, &[intent], &[], None);
    }
    if selected.len() != owners.len() || !selected_owners.eq(owners)? {
        return Err(error(py, "Choose exactly one eligible card per graveyard"));
    }
    let args = fields!(py, "stack_ref" => continuation.getattr("stack_ref")?);
    let movement = call(
        py,
        RULES,
        "each_graveyard_return_move",
        (tuple(py, &sorted_rows(selected)?)?,),
        Some(&args),
    )?;
    complete(py, &[], &[freeze(&movement)?], None)
}

fn paired_return_state<'py>(
    effect: &Value<'py>,
    controller: &Value<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = effect.py();
    let marker = get(effect, PAIR)?;
    if !exact_fields(effect, &["op", "player", PAIR])?
        || !get(effect, "op")?.eq("choose_option")?
        || !map(&marker)?
        || !exact_int(&get(&marker, "schema_version")?, 1)?
        || !strict_text(controller, false)?
    {
        return Err(error(
            py,
            "Paired graveyard return requires its exact controller and instruction",
        ));
    }
    if exact_fields(&marker, &["schema_version"])? && get(effect, "player")?.eq(controller)? {
        return Ok(
            fields!(py, "step" => "initial", "controller" => controller, "opponent" => py.None(),
            "opponent_card" => py.None(), "own_card" => py.None()),
        );
    }
    if !exact_fields(
        &marker,
        &[
            "schema_version",
            "step",
            "controller",
            "opponent",
            "opponent_card",
            "own_card",
        ],
    )? || !get(&marker, "controller")?.eq(controller)?
    {
        return Err(error(
            py,
            "The paired graveyard return continuation changed",
        ));
    }
    let step: String = get(&marker, "step")?.extract().unwrap_or_default();
    let opponent = get(&marker, "opponent")?;
    if !matches!(step.as_str(), "own_card" | "confirm")
        || !strict_text(&opponent, false)?
        || opponent.eq(controller)?
        || !get(effect, "player")?.eq(if step == "own_card" {
            &opponent
        } else {
            controller
        })?
        || (step == "own_card" && !get(&marker, "own_card")?.is_none())
    {
        return Err(error(py, "The paired graveyard chooser changed"));
    }
    let state = fields!(py, "step" => &step, "controller" => controller, "opponent" => &opponent);
    for (field, owner) in [("opponent_card", &opponent), ("own_card", controller)] {
        let source = get(&marker, field)?;
        let card = if source.is_none() {
            source
        } else {
            public_move_decoder(&source)?
        };
        if !card.is_none() && !card.getattr("owner")?.eq(owner)? {
            return Err(error(py, "The original graveyard owner changed"));
        }
        state.set_item(field, card)?;
    }
    Ok(state)
}

fn paired_return_stage<'py>(state: &Bound<'py, PyDict>, step: &str) -> PyResult<Value<'py>> {
    let py = state.py();
    let marker = fields!(py, "schema_version" => 1, "step" => step, "controller" => get(state.as_any(), "controller")?,
        "opponent" => get(state.as_any(), "opponent")?);
    for field in ["opponent_card", "own_card"] {
        let card = get(state.as_any(), field)?;
        marker.set_item(
            field,
            if card.is_none() {
                card
            } else {
                card.call_method0("to_dict")?
            },
        )?;
    }
    let chooser = get(
        state.as_any(),
        if step == "own_card" {
            "opponent"
        } else {
            "controller"
        },
    )?;
    let instruction = fields!(py, "op" => "choose_option", "player" => chooser);
    instruction.set_item(PAIR, marker)?;
    freeze(instruction.as_any())
}

fn public_creature_cards<'py>(
    query: &Value<'py>,
    owners: &Value<'py>,
) -> PyResult<Vec<Value<'py>>> {
    let refs = PySet::new(query.py(), values(&candidate_refs(query)?)?)?;
    let mut rows = Vec::new();
    for row in graveyard_rows(query)?.try_iter()? {
        let row = row?;
        if refs.contains(row_ref(&row)?)?
            && owners.contains(row.getattr("owner")?)?
            && row.getattr("types")?.contains("creature")?
            && !attr_bool(&row, "token")?
        {
            rows.push(row);
        }
    }
    sorted_rows(rows)
}

fn current_pair_card(query: &Value<'_>, identity: &Value<'_>) -> PyResult<bool> {
    if identity.is_none()
        || !active_seats(query)?.contains(identity.getattr("owner")?)?
        || !candidate_refs(query)?.contains(row_ref(identity)?)?
    {
        return Ok(false);
    }
    let row = graveyard_row(query, &row_ref(identity)?)?;
    Ok(truth(&identity.call_method1("matches_row", (&row,))?)?
        && row.getattr("types")?.contains("creature")?
        && !attr_bool(&row, "token")?)
}

fn paired_options<'py>(rows: &[Value<'py>]) -> PyResult<Vec<(Value<'py>, Value<'py>, Value<'py>)>> {
    rows.iter()
        .map(|row| {
            Ok((
                row_ref(row)?,
                row.getattr("printed_name")?,
                public_move_object(row)?,
            ))
        })
        .collect()
}

fn paired_request<'py>(
    effect: &Value<'py>,
    context: &Value<'py>,
    prompt: &str,
    mode: &str,
    options: Vec<(Value<'py>, Value<'py>, Value<'py>)>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let choices = PyDict::new(py);
    let mut labels = Vec::new();
    let mut keys = Vec::new();
    for (id, label, card) in options {
        choices.set_item(
            &id,
            if card.is_none() {
                card
            } else {
                card.call_method0("to_dict")?
            },
        )?;
        labels.push(fields!(py, "id" => &id, "label" => label));
        keys.push(id);
    }
    let choice = call(
        py,
        MODEL,
        "ScalarChoice",
        (),
        Some(&fields!(py, "field_name" => "choice", "legal_values" => tuple(py, &keys)?)),
    )?;
    let public = fields!(py, "stack" => context.getattr("stack_ref")?, "operation" => "choose_option", "options" => PyList::new(py, labels)?);
    let continuation = dict_copy(effect)?;
    continuation.set_item("_choice_actor", context.getattr("actor")?)?;
    continuation.set_item("_pair_prompt", mode)?;
    continuation.set_item("_pair_options", choices)?;
    prepared(
        continuation.as_any(),
        &request(&choice, prompt, public.as_any())?,
    )
}

fn opposing_seats<'py>(seats: &Value<'py>, controller: &Value<'py>) -> PyResult<Value<'py>> {
    let mut opponents = Vec::new();
    for seat in seats.try_iter()? {
        let seat = seat?;
        if !seat.eq(controller)? {
            opponents.push(seat);
        }
    }
    tuple(seats.py(), &opponents)
}

fn prepare_paired<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let controller = context.getattr("stack_controller")?;
    let state = paired_return_state(effect, &controller)?;
    let query = context.getattr("query")?;
    let seats = active_seats(&query)?;
    let actor = context.getattr("actor")?;
    if !actor.eq(get(effect, "player")?)? || !seats.contains(get(state.as_any(), "controller")?)? {
        return Err(error(
            py,
            "Paired graveyard return requires its current chooser",
        ));
    }
    let step: String = get(state.as_any(), "step")?.extract()?;
    match step.as_str() {
        "initial" => {
            let opponents = opposing_seats(&seats, &controller)?;
            let rows = public_creature_cards(&query, &opponents)?;
            if !rows.is_empty() {
                return paired_request(
                    effect,
                    context,
                    "Choose a creature card in an opponent's graveyard.",
                    "opponent_card",
                    paired_options(&rows)?,
                );
            }
            if truth(&opponents)? {
                let options = values(&opponents)?
                    .into_iter()
                    .map(|seat| (seat.clone(), seat, py.None().into_bound(py)))
                    .collect();
                return paired_request(
                    effect,
                    context,
                    "Choose the opponent who will choose your creature card.",
                    "opponent",
                    options,
                );
            }
        }
        "own_card" => {
            if seats.contains(actor)? {
                let rows = public_creature_cards(&query, &tuple(py, &[controller])?)?;
                if !rows.is_empty() {
                    return paired_request(
                        effect,
                        context,
                        "Choose a creature card in the resolving controller's graveyard.",
                        "own_card",
                        paired_options(&rows)?,
                    );
                }
            }
            return automatic(
                effect,
                "The second selection has no eligible card",
                &[],
                &[paired_return_stage(&state, "confirm")?],
            );
        }
        _ => {
            if current_pair_card(&query, &get(state.as_any(), "own_card")?)?
                || current_pair_card(&query, &get(state.as_any(), "opponent_card")?)?
            {
                let options = [
                    ("return", "Return the chosen cards"),
                    ("decline", "Leave them in their graveyards"),
                ]
                .into_iter()
                .map(|(id, label)| (string(py, id), string(py, label), py.None().into_bound(py)))
                .collect();
                return paired_request(
                    effect,
                    context,
                    "Return the chosen creature cards under their owners' control?",
                    "confirm",
                    options,
                );
            }
        }
    }
    automatic(
        effect,
        "No chosen creature card remains to return",
        &[],
        &[],
    )
}

fn complete_paired<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = response.py();
    let effect = continuation.getattr("effect")?;
    let controller = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    let primary = dict_copy(&effect)?;
    for key in ["_choice_actor", "_pair_prompt", "_pair_options"] {
        primary.call_method1("pop", (key, py.None()))?;
    }
    let state = paired_return_state(primary.as_any(), &controller)?;
    let actor = get(&effect, "_choice_actor")?;
    let mode: String = get(&effect, "_pair_prompt")?.extract().unwrap_or_default();
    let options = get(&effect, "_pair_options")?;
    let selected = get(response, "choice")?;
    let step: String = get(state.as_any(), "step")?.extract()?;
    let allowed = match step.as_str() {
        "initial" => matches!(mode.as_str(), "opponent" | "opponent_card"),
        "own_card" => mode == "own_card",
        _ => mode == "confirm",
    };
    let active = active_seats(query)?;
    if !actor.eq(get(&effect, "player")?)?
        || !active.contains(&actor)?
        || !allowed
        || !map(&options)?
        || !strict_text(&selected, true)?
        || !options.contains(&selected)?
    {
        return Err(error(py, "Choose a currently authorized public option"));
    }
    let stack = continuation.getattr("stack_ref")?;
    let message = format!("{} chose {}.", actor.str()?, selected.str()?);
    let details = fields!(py, "stack" => stack, "choice" => &selected);
    let record = call(
        py,
        INTENTS,
        "RecordChoiceIntent",
        (),
        Some(&fields!(py,
        "actor" => actor, "event_code" => "semantic.option.chosen", "message" => message, "details" => freeze(details.as_any())?)),
    )?;
    let offered = options.get_item(&selected)?;
    match mode.as_str() {
        "opponent" => {
            let opponents = opposing_seats(&active, &controller)?;
            if !opponents.contains(&selected)?
                || !offered.is_none()
                || !public_creature_cards(query, &opponents)?.is_empty()
            {
                return Err(error(
                    py,
                    "An eligible opponent creature card must be chosen when there is one",
                ));
            }
            state.set_item("opponent", selected)?;
            complete(
                py,
                &[record],
                &[],
                Some(paired_return_stage(&state, "own_card")?),
            )
        }
        "opponent_card" | "own_card" => {
            let card = public_move_decoder(&offered)?;
            let owner = card.getattr("owner")?;
            if !row_ref(&card)?.eq(selected)?
                || (owner.eq(controller)? != (mode == "own_card"))
                || !current_pair_card(query, &card)?
            {
                return Err(error(
                    py,
                    "The chosen creature card is no longer eligible for its original role",
                ));
            }
            state.set_item(&mode, card)?;
            if mode == "opponent_card" {
                state.set_item("opponent", owner)?;
            }
            let next = if mode == "opponent_card" {
                "own_card"
            } else {
                "confirm"
            };
            complete(py, &[record], &[], Some(paired_return_stage(&state, next)?))
        }
        _ => {
            let returning = selected.eq("return")?;
            if (!returning && !selected.eq("decline")?) || !offered.is_none() {
                return Err(error(
                    py,
                    "Choose whether to return the original creature cards",
                ));
            }
            let mut cards = Vec::new();
            for field in ["opponent_card", "own_card"] {
                let card = get(state.as_any(), field)?;
                if current_pair_card(query, &card)? {
                    cards.push(card);
                }
            }
            let effects = if returning && !cards.is_empty() {
                vec![freeze(&call(
                    py,
                    RULES,
                    "paired_graveyard_return_move",
                    (tuple(py, &cards)?,),
                    None,
                )?)?]
            } else {
                Vec::new()
            };
            complete(py, &[record], &effects, None)
        }
    }
}

fn is_current_owned(row: &Value<'_>, owner: &Value<'_>, selection: &Value<'_>) -> PyResult<bool> {
    Ok(!row.is_none()
        && row.getattr("owner")?.eq(owner)?
        && !attr_bool(row, "token")?
        && truth(&selection.call_method1("matches", (row,))?)?)
}

fn eligible_owned<'py>(
    query: &Value<'py>,
    owner: &Value<'py>,
    selection: &Value<'py>,
) -> PyResult<Vec<Value<'py>>> {
    let py = query.py();
    let refs = candidate_refs(query)?;
    let mut rows = Vec::new();
    if PySet::new(py, values(&refs)?)?.len() != refs.len()? {
        return Err(error(
            py,
            "Graveyard return candidates do not match their owned public query",
        ));
    }
    for id in refs.try_iter()? {
        let row = graveyard_row(query, &id?)?;
        if !is_current_owned(&row, owner, selection)? || !attr_bool(&row, "logical_object_id")? {
            return Err(error(
                py,
                "Graveyard return candidates do not match their owned public query",
            ));
        }
        if (attr_bool(selection, "different_name_permanents")?
            || attr_bool(selection, "combined_mana_value_return")?)
            && !attr_bool(&row, "physical_card")?
        {
            return Err(error(
                py,
                "The return choices must be current physical cards",
            ));
        }
        rows.push(row);
    }
    if !attr_bool(selection, "greatest_power")? || rows.is_empty() {
        return Ok(rows);
    }
    let powers = rows
        .iter()
        .map(|row| {
            let power = row.getattr("effective_power")?;
            if power.is_none() {
                Ok(0i32.into_pyobject(py)?.into_any())
            } else {
                Ok(power)
            }
        })
        .collect::<PyResult<Vec<_>>>()?;
    let maximum = call(
        py,
        "quorune.public_characteristic_aggregates",
        "reduce_public_characteristic_values",
        (tuple(py, &powers)?, "maximum"),
        None,
    )?;
    let mut elected = Vec::new();
    for (row, power) in rows.into_iter().zip(powers) {
        if power.eq(&maximum)? {
            elected.push(row);
        }
    }
    Ok(elected)
}

fn return_identity<'py>(row: &Value<'py>) -> PyResult<Value<'py>> {
    let py = row.py();
    let id = row_ref(row)?;
    let physical = row.getattr("object_id")?;
    let logical = row.getattr("logical_object_id")?;
    for value in [&id, &physical, &logical] {
        if !strict_text(value, false)? {
            return Err(error(py, "The selected graveyard identity is incomplete"));
        }
    }
    let logical: String = logical.extract()?;
    let prefix = format!("{}@", physical.extract::<String>()?);
    let Some(version) = logical.strip_prefix(&prefix) else {
        return Err(error(py, "The selected graveyard incarnation is malformed"));
    };
    if version.is_empty()
        || (version.starts_with('0') && version.len() > 1)
        || !version.bytes().all(|byte| byte.is_ascii_digit())
    {
        return Err(error(py, "The selected graveyard incarnation is malformed"));
    }
    let counter = call(py, "builtins", "int", (version,), None)?;
    freeze(
        fields!(py, "ref" => id, "object_id" => physical, "zone_change_counter" => counter)
            .as_any(),
    )
}

fn return_to_hand<'py>(
    row: &Value<'py>,
    actor: &Value<'py>,
    reason: &Value<'py>,
) -> PyResult<Value<'py>> {
    let kwargs = fields!(row.py(), "actor" => actor, "object_ref" => row_ref(row)?, "reason" => reason,
        "target_snapshot" => return_identity(row)?);
    call(
        row.py(),
        INTENTS,
        "ReturnGraveyardCardToOwnerHandIntent",
        (),
        Some(&kwargs),
    )
}

fn assign_defending<'py>(effect: &Value<'py>, query: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let owner = get(effect, "graveyard_owner")?;
    let defender = get(effect, "defender")?;
    let active = active_seats(query)?;
    let others = opposing_seats(&active, &owner)?;
    let eligible = if active.contains(&defender)? {
        vec![defender]
    } else if truth(&others)? {
        values(&others)?
    } else {
        vec![owner.clone()]
    };
    let branches = PyDict::new(py);
    let mut projected = Vec::new();
    for seat in &eligible {
        let branch = dict_copy(effect)?;
        branch.set_item("player", seat)?;
        branch.set_item("defender_chosen", true)?;
        branches.set_item(seat, PyList::new(py, [branch])?)?;
        projected.push(fields!(py, "id" => seat, "label" => seat));
    }
    let next = if eligible.len() == 1 {
        branches.as_any().get_item(&eligible[0])?.get_item(0)?
    } else {
        fields!(py, "op" => "choose_option", "player" => owner,
              "prompt" => "Choose which opponent will select the graveyard card.", "options" => PyList::new(py, projected)?,
              "then_by_choice" => branches).into_any()
    };
    automatic(
        effect,
        "Assign the required graveyard chooser",
        &[],
        &[freeze(&next)?],
    )
}

fn different_limits<'py>(py: Python<'py>, rows: &[Value<'py>]) -> PyResult<Value<'py>> {
    let pairs = rows
        .iter()
        .map(|row| {
            Ok((row_ref(row)?, row.getattr("public_rules_names")?)
                .into_pyobject(py)?
                .into_any())
        })
        .collect::<PyResult<Vec<_>>>()?;
    call(
        py,
        "quorune.rules.different_name_graveyard_return",
        "different_name_limits",
        (tuple(py, &pairs)?,),
        None,
    )
}

fn sorted_ref_rows<'py>(rows: Vec<Value<'py>>) -> PyResult<Vec<Value<'py>>> {
    let mut named = rows
        .into_iter()
        .map(|row| Ok((row_ref(&row)?.extract::<String>()?, row)))
        .collect::<PyResult<Vec<_>>>()?;
    named.sort_by(|(first, _), (second, _)| first.cmp(second));
    Ok(named.into_iter().map(|(_, row)| row).collect())
}

fn quoted_refs_and_identities<'py>(
    py: Python<'py>,
    rows: &[Value<'py>],
) -> PyResult<(Value<'py>, Bound<'py, PyDict>)> {
    let ids = PyDict::new(py);
    let mut refs = Vec::new();
    for row in rows {
        let id = row_ref(row)?;
        ids.set_item(&id, row.getattr("logical_object_id")?)?;
        refs.push(id);
    }
    Ok((tuple(py, &refs)?, ids))
}

struct OwnedChoiceLayout<'py> {
    field: &'static str,
    prompt: String,
    minimum: usize,
    maximum: usize,
    optional: bool,
    owner: &'static str,
    extras: Option<Value<'py>>,
}

fn choose_preparation<'py>(
    effect: &Value<'py>,
    context: &Value<'py>,
    rows: &[Value<'py>],
    operation: &Value<'py>,
    layout: OwnedChoiceLayout<'py>,
    rules_names: bool,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let (refs, identities) = quoted_refs_and_identities(py, rows)?;
    let mut objects = Vec::new();
    for row in rows {
        let name = if rules_names && truth(&row.getattr("public_rules_names")?)? {
            string(py, " // ").call_method1("join", (row.getattr("public_rules_names")?,))?
        } else {
            row.getattr("printed_name")?
        };
        objects.push(fields!(py, "id" => row_ref(row)?, "name" => name));
    }
    let choice = object_choice(
        &refs,
        layout.field,
        layout.minimum,
        layout.maximum,
        layout.optional,
        layout.owner,
        layout.extras,
    )?;
    let public = fields!(py, "stack" => context.getattr("stack_ref")?, "operation" => operation, "objects" => PyList::new(py, objects)?);
    let continuation = dict_copy(effect)?;
    continuation.set_item("_choice_actor", context.getattr("actor")?)?;
    continuation.set_item("_legal_refs", refs)?;
    continuation.set_item("_legal_logical_ids", identities)?;
    continuation.set_item("_stack_label", context.getattr("stack_label")?)?;
    prepared(
        continuation.as_any(),
        &request(&choice, &layout.prompt, public.as_any())?,
    )
}

fn selected_limit<'py>(value: &Value<'py>, eligible: usize) -> PyResult<usize> {
    if value.gt(eligible)? {
        Ok(eligible)
    } else {
        value.extract()
    }
}

fn valid_defender(
    effect: &Value<'_>,
    actor: &Value<'_>,
    owner: &Value<'_>,
    active: &Value<'_>,
) -> PyResult<bool> {
    truth(&call(
        actor.py(),
        RULES,
        "defending_nonland_chooser_is_current",
        (actor, owner, get(effect, "defender")?, active),
        None,
    )?)
}

fn own_choice<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    continued: bool,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let kwargs = fields!(py, "actor" => actor, "continuation" => continued);
    call(
        py,
        RULES,
        "validate_return_choice",
        (effect,),
        Some(&kwargs),
    )
    .map_err(|err| wrap(err, py))
}

const OPPONENT_HAND: &str = "opponent_hand_return";

fn valid_return_role(step: &str, same_player: bool) -> bool {
    matches!(
        (step, same_player),
        ("opponent", true) | ("card", false) | ("target_creature_card", _)
    )
}

#[test]
fn skull_kernel() {
    assert!(valid_return_role("opponent", true));
    assert!(valid_return_role("card", false));
    assert!(!valid_return_role("opponent", false));
    assert!(!valid_return_role("card", true));
    assert!(!valid_return_role("decline", false));
    assert!(valid_return_role("target_creature_card", true));
    assert!(valid_return_role("target_creature_card", false));
}

fn return_role<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    controller: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<String> {
    let step: String = get(effect, OPPONENT_HAND)?.extract()?;
    let active = active_seats(query)?;
    if !get(effect, "op")?.eq("choose_own_graveyard_return")?
        || !get(effect, "player")?.eq(actor)?
        || !active.contains(actor)?
        || !active.contains(controller)?
        || !valid_return_role(&step, actor.eq(controller)?)
    {
        return Err(error(effect.py(), "Invalid graveyard return chooser"));
    }
    Ok(step)
}

fn prepare_opponent_hand<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let actor = context.getattr("actor")?;
    let controller = context.getattr("stack_controller")?;
    let query = context.getattr("query")?;
    if !exact_fields(effect, &["op", "player", OPPONENT_HAND])? {
        return Err(error(py, "Malformed opponent return"));
    }
    let step = return_role(effect, &actor, &controller, &query)?;
    let (prompt, options) = if step == "opponent" {
        let seats = opposing_seats(&active_seats(&query)?, &controller)?;
        (
            "Choose an opponent.",
            values(&seats)?
                .into_iter()
                .map(|seat| (seat.clone(), seat, py.None().into_bound(py)))
                .collect(),
        )
    } else {
        let refs = candidate_refs(&query)?;
        let mut rows = Vec::new();
        for row in graveyard_rows(&query)?.try_iter()? {
            let row = row?;
            if row.getattr("owner")?.eq(&actor)?
                && !attr_bool(&row, "token")?
                && (step != "target_creature_card" || row.getattr("types")?.contains("creature")?)
                && refs.contains(row_ref(&row)?)?
            {
                rows.push(row);
            }
        }
        (
            if step == "target_creature_card" {
                "Return a creature card from your graveyard to your hand."
            } else {
                "Return a card from your graveyard to your hand."
            },
            paired_options(&sorted_rows(rows)?)?,
        )
    };
    if options.is_empty() {
        return automatic(effect, "No available choice", &[], &[]);
    }
    paired_request(effect, context, prompt, &step, options)
}

fn complete_opponent_hand<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = response.py();
    let effect = continuation.getattr("effect")?;
    let actor = get(&effect, "_choice_actor")?;
    let controller = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    let step = return_role(&effect, &actor, &controller, query)?;
    let options = get(&effect, "_pair_options")?;
    let selected = get(response, "choice")?;
    if !exact_fields(
        &effect,
        &[
            "op",
            "player",
            OPPONENT_HAND,
            "_choice_actor",
            "_pair_options",
            "_pair_prompt",
        ],
    )? || !get(&effect, "_pair_prompt")?.eq(step.as_str())?
        || !strict_text(&selected, false)?
        || !map(&options)?
        || !options.contains(&selected)?
    {
        return Err(error(py, "Select an offered graveyard return option"));
    }
    let offered = options.get_item(&selected)?;
    if step == "opponent" {
        if !offered.is_none()
            || !opposing_seats(&active_seats(query)?, &controller)?.contains(&selected)?
        {
            return Err(error(py, "Choose an active opponent"));
        }
        let next = fields!(py, "op" => get(&effect, "op")?, "player" => &selected, "opponent_hand_return" => "card");
        let details =
            fields!(py, "stack" => continuation.getattr("stack_ref")?, "choice" => &selected);
        let record = call(
            py,
            INTENTS,
            "RecordChoiceIntent",
            (),
            Some(&fields!(py,
            "actor" => &actor, "event_code" => "semantic.option.chosen",
            "message" => format!("{} chose {}.", actor.str()?, selected.str()?),
            "details" => freeze(details.as_any())?)),
        )?;
        return complete(py, &[record], &[], Some(freeze(next.as_any())?));
    }
    let identity = public_move_decoder(&offered)?;
    let row = graveyard_row(query, &selected)?;
    if row.is_none()
        || !row_ref(&identity)?.eq(&selected)?
        || !candidate_refs(query)?.contains(&selected)?
        || !row.getattr("owner")?.eq(&actor)?
        || (step == "target_creature_card" && !row.getattr("types")?.contains("creature")?)
        || attr_bool(&row, "token")?
        || !truth(&identity.call_method1("matches_row", (&row,))?)?
    {
        return Err(error(py, "Chosen card left its graveyard"));
    }
    let label = PyString::new(py, "Opponent graveyard return").into_any();
    complete(py, &[return_to_hand(&row, &actor, &label)?], &[], None)
}

fn artifact_mana_value(row: &Value<'_>) -> PyResult<u8> {
    let py = row.py();
    let value = row.getattr("mana_value")?;
    if value.get_type().is(&py.get_type::<PyInt>())
        || value.get_type().is(&py.get_type::<PyFloat>())
    {
        let amount = value.extract::<f64>()?;
        if (0.0..=6.0).contains(&amount) && amount.fract() == 0.0 {
            return Ok(amount as u8);
        }
    }
    Err(error(
        py,
        "Invalid mana value for an artifact creature return",
    ))
}

fn artifact_return_layout<'py>(
    selection: &Value<'py>,
    rows: &[Value<'py>],
) -> PyResult<OwnedChoiceLayout<'py>> {
    let py = selection.py();
    let values = PyDict::new(py);
    for row in rows {
        values.set_item(row_ref(row)?, artifact_mana_value(row)?)?;
    }
    let maximum = selection.getattr("total_mana_value_max")?;
    let budget = fields!(py, "maximum" => &maximum, "values" => values);
    Ok(OwnedChoiceLayout {
        field: "cards",
        prompt: format!(
            "Choose any number of artifact creature cards with total mana value {} or less.",
            maximum.str()?
        ),
        minimum: 0,
        maximum: rows.len(),
        optional: true,
        owner: "actor",
        extras: Some(freeze(fields!(py, "mana_value_budget" => budget).as_any())?),
    })
}

fn prepare_owned<'py>(
    effect: &Value<'py>,
    context: &Value<'py>,
    operation: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let actor = context.getattr("actor")?;
    let controller = context.getattr("stack_controller")?;
    let query = context.getattr("query")?;
    if effect.contains(OPPONENT_HAND)? {
        return prepare_opponent_hand(effect, context);
    }
    let selection = own_choice(effect, &actor, false)?;
    let defending = attr_bool(&selection, "defending_nonland")?;
    let grouped = attr_bool(&selection, "returns_after_group_sacrifice")?;
    let required = attr_bool(&selection, "required")?;
    let battlefield = attr_bool(&selection, "returns_to_battlefield")?;
    let owner = if defending {
        get(effect, "graveyard_owner")?
    } else {
        actor.clone()
    };
    if defending {
        let active = active_seats(&query)?;
        if !owner.eq(&controller)? || !active.contains(&owner)? {
            return Err(error(
                py,
                "Defending return lost the resolving controller's graveyard",
            ));
        }
        if truth(&get(effect, "defender_chosen")?)?
            && !valid_defender(effect, &actor, &owner, &active)?
        {
            return Err(error(py, "The assigned defending chooser is unavailable"));
        }
    } else if (required || battlefield || grouped) && !actor.eq(controller)? {
        return Err(error(
            py,
            "Graveyard return requires the resolving controller",
        ));
    }
    if grouped && !attr_bool(&selection, "excluded_object_ids")? {
        return Err(error(
            py,
            "The permanent return requires an original committed sacrifice exclusion",
        ));
    }
    let mut rows = eligible_owned(&query, &owner, &selection)?;
    let alternate = selection.getattr("alternate_subtype")?;
    if rows.is_empty() {
        if !alternate.is_none() {
            let draw = call(
                py,
                INTENTS,
                "DrawCardsIntent",
                (&actor, 1, context.getattr("stack_label")?),
                Some(&fields!(py, "private" => true)),
            )?;
            return automatic(effect, "No eligible card to return", &[draw], &[]);
        }
        return automatic(effect, "No eligible card in your graveyard", &[], &[]);
    }
    if defending && !truth(&get(effect, "defender_chosen")?)? {
        return assign_defending(effect, &query);
    }
    let greatest = attr_bool(&selection, "greatest_power")?;
    if greatest && rows.len() == 1 {
        let intent = return_to_hand(&rows[0], &actor, &context.getattr("stack_label")?)?;
        return automatic(
            effect,
            "Return the sole greatest-power creature card",
            &[intent],
            &[],
        );
    }
    for row in &rows {
        return_identity(row)?;
    }
    let different = attr_bool(&selection, "different_name_permanents")?;
    let combined = attr_bool(&selection, "combined_mana_value_return")?;
    let committed = attr_bool(&selection, "committed_creature_return")?;
    let return_op = attr(py, RULES, "OPERATION")?;
    let layout = if different {
        let bounds = different_limits(py, &rows)?;
        OwnedChoiceLayout { field: "cards", prompt: "Choose any number of differently named permanent cards to return to the battlefield.".into(),
            minimum: 0, maximum: rows.len(), optional: true, owner: "actor",
            extras: Some(freeze(if truth(&bounds)? { fields!(py, "subset_maxima" => bounds) } else { PyDict::new(py) }.as_any())?) }
    } else if attr_bool(&selection, "artifact_creature_return")? {
        rows = sorted_ref_rows(rows)?;
        artifact_return_layout(&selection, &rows)?
    } else if combined {
        rows = sorted_ref_rows(rows)?;
        let max = selection.getattr("total_mana_value_max")?;
        let mut conflicts = Vec::new();
        for (index, first) in rows.iter().enumerate() {
            for second in &rows[index + 1..] {
                if call(
                    py,
                    "operator",
                    "add",
                    (first.getattr("mana_value")?, second.getattr("mana_value")?),
                    None,
                )?
                .gt(&max)?
                {
                    let pair = PyList::new(py, [row_ref(first)?, row_ref(second)?])?;
                    conflicts.push(fields!(py, "refs" => pair, "maximum" => 1).into_any());
                }
            }
        }
        let extras = if conflicts.is_empty() {
            PyDict::new(py)
        } else {
            fields!(py, "subset_maxima" => tuple(py, &conflicts)?)
        };
        OwnedChoiceLayout {
            field: "cards",
            prompt: format!(
                "Choose up to two creature cards with total mana value {} or less.",
                max.str()?
            ),
            minimum: 0,
            maximum: rows.len().min(2),
            optional: true,
            owner: "actor",
            extras: Some(freeze(extras.as_any())?),
        }
    } else if committed {
        let count = selected_limit(&selection.getattr("committed_count")?, rows.len())?;
        let extras = fields!(py, "minimum" => count, "maximum" => count);
        OwnedChoiceLayout {
            field: "cards",
            prompt: format!(
                "Choose {count} creature card{} to return to the battlefield.",
                if count == 1 { "" } else { "s" }
            ),
            minimum: count,
            maximum: count,
            optional: false,
            owner: "actor",
            extras: Some(freeze(extras.as_any())?),
        }
    } else {
        let prompt = if attr_bool(&selection, "returns_tapped_land")? {
            "You may return a land card from your graveyard to the battlefield tapped."
        } else if defending {
            "Choose a nonland card in the attacker's graveyard to return."
        } else if grouped {
            "You may return another permanent card from your graveyard to the battlefield."
        } else if battlefield && required {
            "Choose a creature card from your graveyard to return to the battlefield."
        } else if battlefield {
            "You may return a creature card from your graveyard to the battlefield."
        } else if greatest {
            "Choose a tied greatest-power creature card to return to your hand."
        } else if !alternate.is_none() {
            "Choose a qualifying card from your graveyard to return to your hand."
        } else if attr_bool(&selection, "mandatory_hand_return")? {
            "Choose a creature or planeswalker card to return to your hand."
        } else {
            "You may return a card from your graveyard to your hand."
        };
        OwnedChoiceLayout {
            field: "card",
            prompt: prompt.into(),
            minimum: usize::from(required),
            maximum: 1,
            optional: !required,
            owner: if defending { "any" } else { "actor" },
            extras: None,
        }
    };
    choose_preparation(
        effect,
        context,
        &rows,
        if different || combined || committed {
            &return_op
        } else {
            operation
        },
        layout,
        different,
    )
}

fn valid_selection_vector(
    field: &Value<'_>,
    available: &Value<'_>,
    maximum: usize,
    required: Option<usize>,
) -> PyResult<bool> {
    if !sequence(field)
        || field.len()? > maximum
        || required.is_some_and(|n| field.len().ok() != Some(n))
    {
        return Ok(false);
    }
    let selected = PySet::empty(field.py())?;
    for id in field.try_iter()? {
        let id = id?;
        if !strict_text(&id, false)? || !available.contains(&id)? || selected.contains(&id)? {
            return Ok(false);
        }
        selected.add(id)?;
    }
    Ok(true)
}

fn returned_creatures<'py>(
    actor: &Value<'py>,
    refs: &Value<'py>,
    selected: &Value<'py>,
    label: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = actor.py();
    let mut legal = Vec::new();
    for id in refs.try_iter()? {
        let id = id?;
        if selected.contains(&id)? {
            legal.push(id);
        }
    }
    let kwargs = fields!(py, "actor" => actor, "object_refs" => tuple(py, &legal)?, "expected_zones" => GRAVEYARD,
        "destination" => "battlefield", "reason" => label, "owned_only" => true,
        "battlefield_controller" => attr(py, ZONE, "PublicBattlefieldController")?.getattr("ACTOR")?);
    let intent = call(
        py,
        MOVE_INTENT,
        "FrontFaceGraveyardCreatureReturnIntent",
        (),
        Some(&kwargs),
    )?;
    complete(py, &[intent], &[], None)
}

fn chosen_object_move<'py>(
    py: Python<'py>,
    builder: &str,
    input: &Value<'py>,
) -> PyResult<Value<'py>> {
    let effect = call(py, RULES, builder, (input,), None)?;
    complete(py, &[], &[freeze(&effect)?], None)
}

fn bare_empty_list<'py>(value: &Value<'py>, key: &str) -> PyResult<Value<'py>> {
    value.call_method1("get", (key, PyTuple::empty(value.py())))
}

fn complete_owned<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = response.py();
    let effect = continuation.getattr("effect")?;
    let actor = get(&effect, "_choice_actor")?;
    if effect.contains(OPPONENT_HAND)? {
        return complete_opponent_hand(continuation, response, query);
    }
    let selection = own_choice(&effect, &actor, true)?;
    let refs = effect.get_item("_legal_refs")?;
    let identities = effect.get_item("_legal_logical_ids")?;
    let label = effect.get_item("_stack_label")?;
    if !strict_text(&actor, false)?
        || !sequence(&refs)
        || !map(&identities)?
        || refs.len()? != PySet::new(py, values(&refs)?)?.len()
        || refs.len()? != identities.len()?
        || !strict_text(&label, false)?
    {
        return Err(error(
            py,
            "Graveyard return continuation identities are malformed",
        ));
    }
    for id in refs.try_iter()? {
        let id = id?;
        if !strict_text(&id, false)?
            || !identities.contains(&id)?
            || !strict_text(&identities.get_item(&id)?, false)?
        {
            return Err(error(
                py,
                "Graveyard return continuation identities are malformed",
            ));
        }
    }
    if attr_bool(&selection, "different_name_permanents")? {
        let selected = bare_empty_list(response, "cards")?;
        if !sequence(&selected)
            || !valid_selection_vector(&selected, &selected, selected.len()?, None)?
        {
            return Err(error(
                py,
                "Choose an array of unique graveyard card references",
            ));
        }
        if selected.len()? == 0 {
            return complete(py, &[], &[], None);
        }
        let eligible = candidate_refs(query)?;
        let mut rows = Vec::new();
        for id in selected.try_iter()? {
            let id = id?;
            let row = graveyard_row(query, &id)?;
            if !eligible.contains(&id)?
                || row.is_none()
                || !row.getattr("owner")?.eq(&actor)?
                || !attr_bool(&row, "physical_card")?
                || !row
                    .getattr("logical_object_id")?
                    .eq(get(&identities, &id.extract::<String>()?)?)?
                || !truth(&selection.call_method1("matches", (&row,))?)?
            {
                return Err(error(
                    py,
                    "A chosen permanent card no longer matches its graveyard incarnation",
                ));
            }
            rows.push(row);
        }
        if truth(&different_limits(py, &rows)?)? {
            return Err(error(py, "Choose permanent cards with different names"));
        }
        let chosen = rows
            .iter()
            .map(public_move_object)
            .collect::<PyResult<Vec<_>>>()?;
        return chosen_object_move(
            py,
            "chosen_different_name_permanent_move",
            &tuple(py, &chosen)?,
        );
    }
    if attr_bool(&selection, "combined_mana_value_return")? {
        let artifacts = attr_bool(&selection, "artifact_creature_return")?;
        if artifacts
            && (!map(response)?
                || !subset_fields(response, &["action", "action_id", "choice_schema", "cards"])?)
        {
            return Err(error(
                py,
                "Use only the offered artifact creature card list",
            ));
        }
        let selected = bare_empty_list(response, "cards")?;
        let limit = if artifacts { refs.len()? } else { 2 };
        if !valid_selection_vector(&selected, &identities, limit, None)? {
            return Err(error(
                py,
                if artifacts {
                    "Choose distinct artifact creature cards from your graveyard"
                } else {
                    "Choose up to two distinct creature cards from your graveyard"
                },
            ));
        }
        if selected.len()? == 0 {
            return complete(py, &[], &[], None);
        }
        let current = PyDict::new(py);
        for row in eligible_owned(query, &actor, &selection)? {
            current.set_item(row_ref(&row)?, row)?;
        }
        let mut costs = Vec::new();
        for id in selected.try_iter()? {
            let id = id?;
            if !current.contains(&id)? {
                return Err(error(
                    py,
                    "A chosen creature card no longer matches its graveyard incarnation",
                ));
            }
            let row = current.as_any().get_item(&id)?;
            if !row
                .getattr("logical_object_id")?
                .eq(identities.get_item(&id)?)?
            {
                return Err(error(
                    py,
                    "A chosen creature card no longer matches its graveyard incarnation",
                ));
            }
            if artifacts {
                artifact_mana_value(&row)?;
            }
            costs.push(row.getattr("mana_value")?);
        }
        if call(py, "builtins", "sum", (tuple(py, &costs)?,), None)?
            .gt(selection.getattr("total_mana_value_max")?)?
        {
            return Err(error(
                py,
                "The chosen creature cards exceed the total mana-value maximum",
            ));
        }
        return returned_creatures(&actor, &refs, &selected, &label);
    }
    if attr_bool(&selection, "committed_creature_return")? {
        let current = eligible_owned(query, &actor, &selection)?;
        let (actual, actual_ids) = quoted_refs_and_identities(py, &current)?;
        let count = selected_limit(&selection.getattr("committed_count")?, current.len())?;
        let selected = get(response, "cards")?;
        if count == 0
            || !tuple(py, &values(&refs)?)?.eq(actual)?
            || !dict_copy(&identities)?.eq(actual_ids)?
            || !valid_selection_vector(&selected, &identities, count, Some(count))?
        {
            return Err(error(
                py,
                "Choose the required distinct current creature cards from your graveyard",
            ));
        }
        return returned_creatures(&actor, &refs, &selected, &label);
    }
    let selected = get(response, "card")?;
    let required = attr_bool(&selection, "required")?;
    if attr_bool(&selection, "greatest_power")? {
        let current = eligible_owned(query, &actor, &selection)?;
        let (actual, actual_ids) = quoted_refs_and_identities(py, &current)?;
        if current.len() < 2
            || !tuple(py, &values(&refs)?)?.eq(actual)?
            || !dict_copy(&identities)?.eq(actual_ids)?
        {
            return Err(error(py, "The greatest-power graveyard choices changed"));
        }
        if !strict_text(&selected, true)? || !refs.contains(&selected)? {
            return Err(error(
                py,
                "Choose one of the tied greatest-power creature cards",
            ));
        }
    } else if !required && (selected.is_none() || selected.eq("")?) {
        return complete(py, &[], &[], None);
    } else if !strict_text(&selected, true)?
        || !refs.contains(&selected)?
        || !candidate_refs(query)?.contains(&selected)?
    {
        let prompt = if required {
            "Choose one of the eligible graveyard cards"
        } else {
            "Choose one of the eligible graveyard cards or decline"
        };
        return Err(error(py, prompt));
    }
    let defending = attr_bool(&selection, "defending_nonland")?;
    let owner = if defending {
        get(&effect, "graveyard_owner")?
    } else {
        actor.clone()
    };
    if defending && !valid_defender(&effect, &actor, &owner, &active_seats(query)?)? {
        return Err(error(py, "The assigned defending chooser is unavailable"));
    }
    let row = graveyard_row(query, &selected)?;
    if !is_current_owned(&row, &owner, &selection)?
        || !row
            .getattr("logical_object_id")?
            .eq(identities.get_item(selected)?)?
    {
        return Err(error(
            py,
            "The selected graveyard incarnation is no longer eligible",
        ));
    }
    if attr_bool(&selection, "returns_to_battlefield")? {
        let card = public_move_object(&row)?;
        return if attr_bool(&selection, "returns_after_group_sacrifice")? {
            chosen_object_move(
                py,
                "chosen_different_name_permanent_move",
                &tuple(py, &[card])?,
            )
        } else if attr_bool(&selection, "returns_tapped_land")? {
            chosen_object_move(py, "chosen_tapped_land_move", &card)
        } else {
            chosen_object_move(py, "paired_graveyard_return_move", &tuple(py, &[card])?)
        };
    }
    if defending {
        let mana_value = row.getattr("mana_value")?;
        if (!mana_value.get_type().is(&py.get_type::<PyInt>())
            && !mana_value.get_type().is(&py.get_type::<PyFloat>()))
            || !mana_value.ge(0)?
            || !truth(
                &call(py, "builtins", "float", (&mana_value,), None)?.call_method0("is_integer")?,
            )?
        {
            return Err(error(
                py,
                "The selected graveyard card's mana value is unavailable",
            ));
        }
        let growth = if truth(&mana_value)? {
            let power = call(py, "builtins", "int", (mana_value,), None)?;
            vec![freeze(fields!(py, "op" => "modify_stats_until_end_of_turn", "card" => "$source.zone_object",
                "power" => power, "toughness" => 0).as_any())?]
        } else {
            Vec::new()
        };
        return complete(py, &[return_to_hand(&row, &owner, &label)?], &growth, None);
    }
    complete(py, &[return_to_hand(&row, &actor, &label)?], &[], None)
}

#[pyclass]
pub(crate) struct GraveyardChoiceRuntime;

#[pymethods]
impl GraveyardChoiceRuntime {
    #[staticmethod]
    fn prepare_owned<'py>(
        effect: &Value<'py>,
        context: &Value<'py>,
        operation: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prepare_owned(effect, context, operation)
    }
    #[staticmethod]
    fn complete_owned<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_owned(continuation, response, query)
    }
    #[staticmethod]
    fn prepare_paired<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        prepare_paired(effect, context)
    }
    #[staticmethod]
    fn complete_paired<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_paired(continuation, response, query)
    }
    #[staticmethod]
    fn prepare_each<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        prepare_each(effect, context)
    }
    #[staticmethod]
    fn complete_each<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_each(continuation, response, query)
    }
}
