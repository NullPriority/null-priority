//! Fixed resolution-cost preparation and completion with the established host intents.

use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySet, PyTuple};

use crate::python_affected_sacrifice_alternative::AffectedSacrificeAlternative as Affected;
use crate::python_fixed_effect_payment_spec::{
    decode, frozen, integer, none, rule, spec, text, thaw,
};
use crate::python_fixed_payment_shapes::decline_branch_is_closed;
use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const OWNER: &str = "quorune.semantic_choices.fixed_effect_payment";
const FIXED: &str = "quorune.fixed_effect_payment";
const MODEL: &str = "quorune.semantic_choices.model";
const INTENTS: &str = "quorune.semantic_runtime.intents";
const OPPONENT: &str = "quorune.rules.opponent_event_mana_payment";
const ENTRY: &str = "quorune.rules.entry_player_counter_payment";
const ALT: &str = "quorune.rules.source_entry_discard_exile";
const CAST: &str = "quorune.cast_source_sacrifice_payment";
const HYBRID: &str = "quorune.semantic_choices.hybrid_payment";
const RETURN: &str = "return_owner_hand";
const WRAPPER: &str = "offer_optional_mana_payment";

fn error(py: Python<'_>, message: &str) -> PyErr {
    match call(py, MODEL, "SemanticChoiceError", (message,), None) {
        Ok(instance) => PyErr::from_value(instance),
        Err(failure) => failure,
    }
}

fn choice_failure(py: Python<'_>, source: PyErr) -> PyErr {
    let label = match source.value(py).str() {
        Ok(label) => label.to_string_lossy().into_owned(),
        Err(exc) => return exc,
    };
    let problem = error(py, &label);
    problem.set_cause(py, Some(source));
    problem
}

fn scoped<'py>(py: Python<'py>, decoded: PyResult<Value<'py>>) -> PyResult<Value<'py>> {
    decoded.map_err(|failure| {
        if failure.is_instance_of::<PyValueError>(py)
            || failure.is_instance_of::<PyTypeError>(py)
            || failure.is_instance_of::<PyKeyError>(py)
        {
            choice_failure(py, failure)
        } else {
            failure
        }
    })
}

fn model<'py>(py: Python<'py>, name: &str, options: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    call(py, MODEL, name, (), Some(options))
}

fn replace<'py>(shape: &Value<'py>, opts: &Bound<'py, PyDict>) -> PyResult<Value<'py>> {
    call(shape.py(), "dataclasses", "replace", (shape,), Some(opts))
}

fn controlled(kind: &str) -> bool {
    matches!(kind, "sacrifice" | "tap" | "blight" | RETURN)
}
fn object_payment(kind: &str) -> bool {
    controlled(kind) || matches!(kind, "discard" | "exile" | "source_sacrifice")
}

fn hybrid_kind(kind: &Value<'_>) -> PyResult<bool> {
    kind.eq(attr(
        kind.py(),
        "quorune.rules.hybrid_resolution_payment",
        "HYBRID_RESOLUTION_PAYMENT_KIND",
    )?)
}

fn marks(module: &str, name: &str, effect: &Value<'_>) -> PyResult<bool> {
    truth(&call(effect.py(), module, name, (effect,), None)?)
}

fn kind(spec: &Value<'_>) -> PyResult<String> {
    spec.getattr("kind")?.extract()
}

fn object_count(spec: &Value<'_>) -> PyResult<usize> {
    if spec.getattr("kind")?.eq("blight")? {
        Ok(1)
    } else {
        spec.getattr("amount")?.extract()
    }
}

fn object_zones<'py>(spec: &Value<'py>) -> PyResult<Value<'py>> {
    if spec.getattr("kind")?.eq("source_sacrifice")? {
        tuple(spec.py(), &[string(spec.py(), "battlefield")])
    } else {
        spec.getattr("predicate")?.getattr("zones")
    }
}

fn object_matches(
    row: &Value<'_>,
    spec: &Value<'_>,
    actor: &Value<'_>,
    query: &Value<'_>,
) -> PyResult<bool> {
    let py = row.py();
    let kind = kind(spec)?;
    if !truth(&call(
        py,
        "quorune.object_query",
        "object_matches_query",
        (row, spec.getattr("predicate")?),
        None,
    )?)? || kind == "sacrifice" && truth(&row.getattr("sacrifice_prohibited")?)?
    {
        return Ok(false);
    }
    if kind == "blight" {
        return truth(&call(
            py,
            "quorune.semantic_choices.blight",
            "blight_creature_can_receive",
            (row, actor, spec.getattr("amount")?, query),
            None,
        )?);
    }
    Ok(true)
}

fn current_object<'py>(
    query: &Value<'py>,
    reference: &Value<'py>,
    zones: &Value<'py>,
) -> PyResult<Value<'py>> {
    query.call_method(
        "object",
        (reference,),
        Some(&fields!(query.py(),"zones"=>zones)),
    )
}

fn source_sacrifice<'py>(
    spec: &Value<'py>,
    actor: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = spec.py();
    let source = spec.getattr("source_ref")?;
    if source.is_none() {
        return Ok(none(py));
    }
    let row = current_object(query, &source, &object_zones(spec)?)?;
    if row.is_none()
        || truth(&row.getattr("phased_out")?)?
        || truth(&row.getattr("sacrifice_prohibited")?)?
        || !row.getattr("controller")?.eq(actor)?
    {
        return Ok(none(py));
    }
    Ok(row)
}

fn freeze_children<'py>(effects: &Value<'py>) -> PyResult<Value<'py>> {
    let mut set = Vec::new();
    for effect in effects.try_iter()? {
        set.push(frozen(&effect?)?);
    }
    tuple(effects.py(), &set)
}

fn validated<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    query: &Value<'py>,
    continued: bool,
) -> PyResult<(Value<'py>, Value<'py>)> {
    let py = effect.py();
    let mut fields = vec!["op", "schema_version", "player", "payment", "effects"];
    let discard = marks(ALT, "uses_entry_discard_exile", effect)?;
    let tag = if discard {
        attr(py, ALT, "FIELD")?.extract::<String>()?
    } else {
        String::new()
    };
    if discard {
        fields.push(&tag);
    }
    let wrapper_version = get(effect, "schema_version")?;
    let cast = wrapper_version.eq(6)?;
    if cast {
        fields.push("source_stack");
    }
    let decline = effect.contains("declined_effects")?;
    if decline {
        fields.push("declined_effects");
    }
    let payment = get(effect, "payment")?;
    let mut keys = fields.clone();
    if continued {
        keys.extend(["_choice_actor", "_legal_objects", "_stack_label"]);
        if map(&payment)? && hybrid_kind(&get(&payment, "kind")?)? {
            keys.push("_legal_mana_options");
        }
    }
    let has_cost = effect.contains("cost")?;
    if has_cost {
        keys.push("cost");
    }
    if !exact_fields(effect, &keys)?
        || !get(effect, "op")?.eq(WRAPPER)?
        || !(exact_int(&wrapper_version, 2)? || exact_int(&wrapper_version, 6)?)
    {
        return Err(error(py, "Fixed effect payment fields are malformed"));
    }
    let original = PyDict::new(py);
    for field in fields {
        original.set_item(field, effect.get_item(field)?)?;
    }
    if cast {
        scoped(
            py,
            call(
                py,
                CAST,
                "cast_source_sacrifice_spec",
                (&original,),
                Some(&fields!(py,"actor"=>actor)),
            ),
        )?;
    }
    if !effect.get_item("player")?.eq(actor)? || !query.getattr("active_seats")?.contains(actor)? {
        return Err(error(py, "Fixed payment controller changed"));
    }
    let spec = scoped(py, decode(&effect.get_item("payment")?, true))?;
    let cost_kind = kind(&spec)?;
    if has_cost != (cost_kind == "mana")
        || (cost_kind == "mana"
            && !dict_copy(&effect.get_item("cost")?)?
                .as_any()
                .eq(dict_copy(&spec.getattr("requirements")?)?)?)
    {
        return Err(error(py, "Fixed payment mana identity changed"));
    }
    if (matches!(cost_kind.as_str(), "discard" | "exile" | "mana_discard")
        && !spec.getattr("predicate")?.getattr("owner")?.eq(actor)?)
        || (controlled(&cost_kind)
            && !spec
                .getattr("predicate")?
                .getattr("controller")?
                .eq(actor)?)
    {
        return Err(error(py, "Fixed payment object relation changed"));
    }
    let mut effects = effect.get_item("effects")?;
    let version = spec.getattr("schema_version")?;
    let reanim = "quorune.rules.mandatory_sacrifice_reanimation";
    let result_owner =
        if attr(py, reanim, "MANDATORY_REANIMATION_PAYMENT_VERSIONS")?.contains(&version)? {
            Some((reanim, "mandatory_sacrifice_reanimation_parts"))
        } else if version.eq(16)? {
            Some((FIXED, "mandatory_artifact_sacrifice_result_parts"))
        } else {
            None
        };
    if let Some((module, decoder)) = result_owner {
        let result = scoped(
            py,
            call(
                py,
                module,
                decoder,
                (&original,),
                Some(&fields!(py,"resolved"=>true)),
            ),
        )?
        .get_item(1)?;
        let nested = if version.eq(16)? && result.get_item("card")?.is_none() {
            tuple(py, &[])?
        } else {
            tuple(py, &[frozen(&result)?])?
        };
        return Ok((spec, nested));
    }
    if version.eq(14)? {
        let amount = spec.getattr("amount")?;
        let expected = PyList::empty(py);
        if truth(&amount)? {
            expected.append(
                fields!(py,"op"=>"draw","player"=>actor,"count"=>&amount,"private"=>true),
            )?;
        }
        if cast || decline || !thaw(&effects)?.eq(expected)? {
            return Err(error(
                py,
                "The equipped-death payment must keep its exact private draw",
            ));
        }
        if !truth(&amount)? {
            return Ok((spec, tuple(py, &[])?));
        }
    }
    if discard {
        scoped(
            py,
            call(
                py,
                ALT,
                "validate_entry_discard_exile_resolved",
                (effect, &spec, actor),
                None,
            ),
        )?;
        return Ok((
            spec,
            freeze_children(&effect.get_item("declined_effects")?)?,
        ));
    }
    if decline {
        let alternatives = effect.get_item("declined_effects")?;
        if !cast
            && !decline_branch_is_closed(&spec.getattr("kind")?, &effects, &alternatives, actor)?
        {
            return Err(error(py, "The declined payment result is malformed"));
        }
        effects = alternatives;
    }
    if !sequence(&effects) || !(1..=4).contains(&effects.len()?) {
        return Err(error(py, "Fixed payment needs closed typed consequences"));
    }
    let mut result = Vec::new();
    for child in effects.try_iter()? {
        let child = child?;
        if !map(&child)?
            || get(&child, "op")?.eq(WRAPPER)?
            || get(&child, "op")?.eq("offer_optional_effect")?
        {
            return Err(error(py, "Fixed payments cannot nest"));
        }
        if cost_kind == RETURN
            && get(&child, "op")?.eq("grant_declaration_restriction_until_end_of_turn")?
            && child.contains("card")?
            && child.get_item("card")?.is_none()
        {
            continue;
        }
        call(
            py,
            OWNER,
            "_represented_effect",
            (&child,),
            Some(&fields!(py,"actor"=>actor,"query"=>query,"allow_event_player_results"=>true)),
        )?;
        result.push(frozen(&child)?);
    }
    Ok((spec, tuple(py, &result)?))
}

fn counter_row<'py>(spec: &Value<'py>, query: &Value<'py>) -> PyResult<Value<'py>> {
    let py = spec.py();
    let source = spec.getattr("source_ref")?;
    if source.is_none() {
        return Ok(none(py));
    }
    let row = current_object(query, &source, &tuple(py, &[string(py, "battlefield")])?)?;
    if row.is_none() || truth(&row.getattr("phased_out")?)? {
        return Ok(none(py));
    }
    let available = row
        .getattr("counters")?
        .call_method1("get", (spec.getattr("counter_name")?, 0))?;
    if !integer(&available) || available.lt(spec.getattr("amount")?)? {
        return Ok(none(py));
    }
    Ok(row)
}

fn counter_intent<'py>(
    spec: &Value<'py>,
    row: &Value<'py>,
    actor: &Value<'py>,
    label: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = spec.py();
    let reference = row.getattr("ref")?;
    call(
        py,
        INTENTS,
        "RemoveCountersIntent",
        (),
        Some(&fields!(py,"actor"=>actor,"object_ref"=>&reference,
        "counter_name"=>spec.getattr("counter_name")?,"amount"=>spec.getattr("amount")?,"reason"=>label,"source_ref"=>reference)),
    )
}

fn auto<'py>(effect: &Value<'py>, reason: &str, prepend: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let continuing = call(py, MODEL, "AutoContinue", (reason, prepend), None)?;
    model(
        py,
        "SemanticChoicePreparation",
        &fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>continuing),
    )
}

fn completion<'py>(
    py: Python<'py>,
    intents: &Value<'py>,
    effects: &Value<'py>,
) -> PyResult<Value<'py>> {
    model(
        py,
        "SemanticChoiceCompletion",
        &fields!(py,"intents"=>intents,"prepend_effects"=>effects),
    )
}

fn mandatory_counter<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let parts = scoped(
        py,
        call(
            py,
            FIXED,
            "mandatory_source_counter_followup_parts",
            (effect,),
            Some(&fields!(py,"resolved"=>true)),
        ),
    )?;
    let price = parts.get_item(0)?;
    let child = parts.get_item(1)?;
    let actor = context.getattr("actor")?;
    if !get(effect, "player")?.eq(&actor)? {
        return Err(error(py, "Mandatory counter payment controller changed"));
    }
    let row = counter_row(&price, &context.getattr("query")?)?;
    if row.is_none()
        || !context
            .getattr("query")?
            .getattr("active_seats")?
            .contains(&actor)?
    {
        return auto(
            effect,
            "The original source cannot pay the required counter",
            &tuple(py, &[])?,
        );
    }
    let intents = tuple(
        py,
        &[counter_intent(
            &price,
            &row,
            &actor,
            &context.getattr("stack_label")?,
        )?],
    )?;
    let prepend = tuple(py, &[frozen(&child)?])?;
    let auto = call(
        py,
        MODEL,
        "AutoContinue",
        ("The source pays one required counter", &prepend),
        None,
    )?;
    model(
        py,
        "SemanticChoicePreparation",
        &fields!(py,"request"=>py.None(),"continuation_effect"=>frozen(effect)?,
        "auto_continue"=>auto,"preparation_intents"=>intents),
    )
}

fn request<'py>(
    effect: &Value<'py>,
    stored: &Value<'py>,
    choice: &Value<'py>,
    prompt: &str,
    public: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let request = model(
        py,
        "SemanticChoiceRequest",
        &fields!(py,"prompt"=>prompt,"choice"=>choice,"public_context"=>frozen(public)?),
    )?;
    model(
        py,
        "SemanticChoicePreparation",
        &fields!(py,"request"=>request,"continuation_effect"=>frozen(stored)?),
    )
}

fn scalar_choice<'py>(py: Python<'py>, payable: bool) -> PyResult<Value<'py>> {
    let values = if payable {
        tuple(
            py,
            &[
                PyBool::new(py, true).as_any().clone(),
                PyBool::new(py, false).as_any().clone(),
            ],
        )?
    } else {
        tuple(py, &[PyBool::new(py, false).as_any().clone()])?
    };
    model(
        py,
        "ScalarChoice",
        &fields!(py,"field_name"=>"pay","legal_values"=>values),
    )
}

fn available_objects<'py>(
    price: &Value<'py>,
    actor: &Value<'py>,
    query: &Value<'py>,
    object_filter: &Value<'py>,
) -> PyResult<Vec<Value<'py>>> {
    let py = price.py();
    let kind = kind(price)?;
    if kind == "source_sacrifice" {
        let source = source_sacrifice(price, actor, query)?;
        return Ok(if source.is_none() {
            Vec::new()
        } else {
            vec![source]
        });
    }
    let kwargs = fields!(py,"zones"=>object_zones(price)?,
        "owner"=>if matches!(kind.as_str(),"discard"|"exile"){actor.clone()}else{none(py)},
        "controller"=>if controlled(&kind){actor.clone()}else{none(py)});
    let candidates = query.call_method("objects", (), Some(&kwargs))?;
    let mut legal = Vec::new();
    for row in candidates.try_iter()? {
        let row = row?;
        if object_matches(&row, price, actor, query)?
            && (object_filter.is_none() || truth(&object_filter.call1((&row,))?)?)
        {
            let key = (
                row.getattr("ref")?.extract::<String>()?,
                row.getattr("logical_object_id")?.extract::<String>()?,
            );
            legal.push((key, row));
        }
    }
    legal.sort_by(|left, right| left.0.cmp(&right.0));
    Ok(legal.into_iter().map(|(_, row)| row).collect())
}

fn payable_resource(
    price: &Value<'_>,
    actor: &Value<'_>,
    query: &Value<'_>,
    kind: &str,
) -> PyResult<bool> {
    let py = price.py();
    let amount = price.getattr("amount")?;
    match kind {
        "resolved_fractional_life" => truth(&call(
            py,
            "quorune.rules.fractional_life_payment",
            "resolved_fractional_payment_is_payable",
            (
                price,
                query.call_method1("player_life_for_payment", (actor,))?,
            ),
            None,
        )?),
        "mana_life" => Ok(payable_resource(price, actor, query, "mana")?
            && payable_resource(price, actor, query, "life")?),
        "life" => Ok(amount.eq(0)?
            || query
                .call_method1("player_life_for_payment", (actor,))?
                .ge(amount)?),
        "energy" => query
            .call_method1("player_counter", (actor, "energy"))?
            .ge(amount),
        _ => truth(&query.call_method1(
            "cost_is_affordable",
            (actor, price.getattr("requirements")?),
        )?),
    }
}

fn prepare_cost<'py>(
    price: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
    object_filter: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = price.py();
    let who = context.getattr("actor")?;
    let query = context.getattr("query")?;
    let kind = kind(price)?;
    if hybrid_kind(&price.getattr("kind")?)? {
        return call(
            py,
            HYBRID,
            "prepare_hybrid_payment",
            (price, effect, context),
            None,
        );
    }
    if kind == "mana_discard" {
        let discard = spec(
            py,
            "discard",
            &fields!(py,"predicate"=>price.getattr("predicate")?),
        )?;
        let prepared = prepare_cost(&discard, effect, context, &none(py))?;
        let request = prepared.getattr("request")?;
        let public = request.getattr("public_context")?;
        let payable =
            payable_resource(price, &who, &query, "mana")? && truth(&public.get_item("payable")?)?;
        let mut choice = request.getattr("choice")?;
        if !payable {
            choice = replace(
                &choice,
                &fields!(py,"maximum"=>0,"legal_refs"=>tuple(py,&[])?),
            )?;
        }
        let display = dict_copy(&public)?;
        display.set_item("payment_kind", "mana_discard")?;
        display.set_item("payable", payable)?;
        display.set_item("cost", dict_copy(&price.getattr("requirements")?)?)?;
        let changed = replace(
            &request,
            &fields!(py,"prompt"=>"Pay the fixed mana and discard one card, or decline.",
            "choice"=>choice,"public_context"=>frozen(display.as_any())?),
        )?;
        return replace(&prepared, &fields!(py,"request"=>changed));
    }
    let mut legal = Vec::new();
    let mandatory = truth(&price.getattr("mandatory")?)?;
    let payable;
    let choice = if object_payment(&kind) {
        let required = object_count(price)?;
        legal = available_objects(price, &who, &query, object_filter)?;
        payable = legal.len() >= required;
        if !payable && (mandatory || kind == RETURN) {
            let reason = match kind.as_str() {
                "discard" => "Mandatory discard is unavailable".to_owned(),
                "sacrifice" => format!(
                    "No eligible {} to sacrifice",
                    price
                        .getattr("mandatory_sacrifice_type")?
                        .str()?
                        .to_string_lossy()
                ),
                _ => "No eligible permanent to return".to_owned(),
            };
            return auto(effect, &reason, &tuple(py, &[])?);
        }
        let refs = legal
            .iter()
            .map(|row| row.getattr("ref"))
            .collect::<PyResult<Vec<_>>>()?;
        let options = fields!(py,"field_name"=>"cards","legal_refs"=>tuple(py,&refs)?,"zones"=>object_zones(price)?,
            "minimum"=>if mandatory{required}else{0},"maximum"=>if payable{required}else{0},"optional"=>!mandatory,
            "visibility"=>if kind=="discard"{"actor_private"}else{"public"},
            "owner_relation"=>if matches!(kind.as_str(),"discard"|"exile"){"actor"}else{"any"},
            "controller_relation"=>if controlled(&kind)||kind=="source_sacrifice"{"actor"}else{"any"});
        if required > 1 {
            if payable {
                options.set_item("allowed_cardinalities", (0, required))?;
            } else {
                options.set_item("allowed_cardinalities", (0,))?;
            }
        }
        model(py, "ObjectChoice", &options)?
    } else if kind == "remove_source_counter" {
        let found = counter_row(price, &query)?;
        payable = !found.is_none();
        if payable {
            legal.push(found);
        }
        scalar_choice(py, payable)?
    } else {
        payable = payable_resource(price, &who, &query, &kind)?;
        scalar_choice(py, payable)?
    };
    let stored = dict_copy(effect)?;
    stored.set_item("_choice_actor", who)?;
    stored.set_item("_stack_label", context.getattr("stack_label")?)?;
    let objects = PyList::empty(py);
    for row in &legal {
        objects.append(fields!(py,"ref"=>row.getattr("ref")?,"logical_object_id"=>row.getattr("logical_object_id")?))?;
    }
    stored.set_item("_legal_objects", objects)?;
    let public = fields!(py,"stack"=>context.getattr("stack_ref")?,"operation"=>effect.get_item("op")?,"payment_kind"=>&kind,"payable"=>payable);
    let mut prompt = if mandatory {
        let paid = price.getattr("mandatory_sacrifice_type")?;
        if paid.eq("artifact")? {
            "Choose an artifact to sacrifice."
        } else if paid.eq("creature")? {
            "Choose a creature to sacrifice."
        } else {
            "Choose a card to discard."
        }
    } else {
        "Pay the optional fixed cost or decline."
    }
    .to_owned();
    if kind == "discard" {
        let names = PyList::empty(py);
        for row in &legal {
            names.append(
                fields!(py,"id"=>row.getattr("ref")?,"name"=>row.getattr("printed_name")?),
            )?;
        }
        public.set_item("objects", names)?;
    }
    if kind == "mana_life" {
        public.set_item("life_payment", price.getattr("amount")?)?;
        public.set_item("cost", dict_copy(&price.getattr("requirements")?)?)?;
        prompt = "Pay {1} and 1 life, or decline.".to_owned();
    }
    if price.getattr("schema_version")?.eq(14)? {
        let amount = price.getattr("amount")?;
        public.set_item("life_payment", &amount)?;
        prompt = format!(
            "Pay {} life to draw {} card(s), or decline.",
            amount.str()?,
            amount.str()?
        );
    }
    request(effect, stored.as_any(), &choice, &prompt, public.as_any())
}

fn _legal_lookup<'py>(effect: &Value<'py>) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(effect.py());
    for selected in effect.get_item("_legal_objects")?.try_iter()? {
        let selected = selected?;
        result.set_item(
            selected.get_item("ref")?,
            selected.get_item("logical_object_id")?,
        )?;
    }
    Ok(result)
}

fn mana_intent<'py>(
    price: &Value<'py>,
    actor: &Value<'py>,
    label: &Value<'py>,
    compound: bool,
) -> PyResult<Value<'py>> {
    let py = price.py();
    let requirements = price.getattr("requirements")?;
    let details = fields!(py,"cost"=>dict_copy(&requirements)?);
    if compound {
        details.set_item("payment_kind", "mana_discard")?;
    }
    call(
        py,
        INTENTS,
        "PayManaCostIntent",
        (),
        Some(
            &fields!(py,"actor"=>actor,"player"=>actor,"requirements"=>requirements,
        "reason"=>label,"event_code"=>"effect.optional_mana.paid",
        "message"=>if compound{"Optional mana and discard cost paid."}else{"Optional fixed effect cost paid."},
        "details"=>frozen(details.as_any())?),
        ),
    )
}

fn object_intent<'py>(
    price: &Value<'py>,
    actor: &Value<'py>,
    selected: &Value<'py>,
    label: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = price.py();
    let name = kind(price)?;
    if name == RETURN {
        return call(
            py,
            "quorune.semantic_choices.controlled_return",
            "controlled_return_intent",
            (actor, selected, label),
            None,
        );
    }
    if name == "blight" {
        return call(
            py,
            "quorune.semantic_choices.blight",
            "blight_placement_intent",
            (
                actor,
                selected.get_item(0)?,
                price.getattr("amount")?,
                label,
            ),
            Some(&fields!(py,"effect_generated"=>false)),
        );
    }
    if name == "tap" {
        return call(
            py,
            INTENTS,
            "SetPermanentsTappedIntent",
            (),
            Some(
                &fields!(py,"actor"=>actor,"object_refs"=>selected,"tapped"=>true,"reason"=>label),
            ),
        );
    }
    let transition = match name.as_str() {
        "discard" => "DISCARD",
        "sacrifice" | "source_sacrifice" => "SACRIFICE",
        _ => "ORDINARY",
    };
    let transition =
        attr(py, "quorune.zone_trigger_events", "ZoneTransitionKind")?.getattr(transition)?;
    call(
        py,
        INTENTS,
        "MoveObjectsSimultaneouslyIntent",
        (),
        Some(&fields!(py,"actor"=>actor,"object_refs"=>selected,
        "expected_zones"=>object_zones(price)?,"destination"=>if name=="exile"{"exile"}else{"graveyard"},"reason"=>label,
        "transition_kind"=>transition,"owned_only"=>matches!(name.as_str(),"discard"|"exile"),
        "controlled_only"=>matches!(name.as_str(),"sacrifice"|"source_sacrifice"))),
    )
}

fn unknown_fields(response: &Value<'_>, object: bool) -> PyResult<Vec<String>> {
    let mut unknown = Vec::new();
    for field in response.try_iter()? {
        let field: String = field?.extract()?;
        if !(matches!(
            field.as_str(),
            "pay"
                | "action"
                | "action_id"
                | "a"
                | "cap"
                | "reason"
                | "plan"
                | "next"
                | "choice_schema"
        ) || (object && field == "cards"))
        {
            unknown.push(field);
        }
    }
    unknown.sort();
    Ok(unknown)
}

fn complete_cost<'py>(
    price: &Value<'py>,
    effect: &Value<'py>,
    raw: &Value<'py>,
    query: &Value<'py>,
    object_filter: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = price.py();
    let actor = effect.get_item("_choice_actor")?;
    let label = effect.get_item("_stack_label")?;
    let empty = || tuple(py, &[]);
    if hybrid_kind(&price.getattr("kind")?)? {
        return call(
            py,
            HYBRID,
            "complete_hybrid_payment",
            (price, effect, raw, query),
            None,
        );
    }
    let name = kind(price)?;
    if name == "mana_discard" {
        let discard = spec(
            py,
            "discard",
            &fields!(py,"predicate"=>price.getattr("predicate")?),
        )?;
        let result = complete_cost(&discard, effect, raw, query, &none(py))?;
        let intents = result.getattr("intents")?;
        if !truth(&intents)? {
            return Ok(result);
        }
        if !payable_resource(price, &actor, query, "mana")? {
            return Err(error(
                py,
                "Combined mana/discard payment is no longer payable",
            ));
        }
        let mut combined = vec![mana_intent(price, &actor, &label, true)?];
        combined.extend(values(&intents)?);
        return completion(py, &tuple(py, &combined)?, &empty()?);
    }
    let is_object = object_payment(&name);
    let unknown = unknown_fields(raw, is_object)?;
    if !unknown.is_empty() {
        return Err(error(
            py,
            &format!(
                "Fixed {} payment response has unknown fields: {}",
                if is_object { "object" } else { "resource" },
                unknown.join(",")
            ),
        ));
    }
    let flag = raw.call_method1("get", ("pay", false))?;
    let is_bool = flag.get_type().is(&py.get_type::<PyBool>());
    let intent = if is_object {
        let selected = raw.call_method1("get", ("cards", empty()?))?;
        let invalid = || error(py, "Fixed object payment selection is malformed");
        if !sequence(&selected)
            || !(selected.len()? == 0 || selected.len()? == object_count(price)?)
        {
            return Err(invalid());
        }
        let refs = values(&selected)?;
        if refs
            .iter()
            .any(|row| !row.get_type().is(&py.get_type::<pyo3::types::PyString>()))
            || PySet::new(py, &refs)?.len() != refs.len()
        {
            return Err(invalid());
        }
        if raw.contains("pay")? && !is_bool {
            return Err(error(py, "Fixed payment flag must be boolean"));
        }
        if refs.is_empty() {
            if truth(&price.getattr("mandatory")?)? || truth(&flag)? {
                return Err(error(
                    py,
                    "Fixed payment requires its complete selected cost",
                ));
            }
            return completion(py, &empty()?, &empty()?);
        }
        if raw.contains("pay")? && !flag.is(&PyBool::new(py, true)) {
            return Err(error(py, "Selected payment conflicts with decline"));
        }
        let legal = _legal_lookup(effect)?;
        let zones = object_zones(price)?;
        for reference in refs {
            let row = if name == "source_sacrifice" {
                source_sacrifice(price, &actor, query)?
            } else {
                current_object(query, &reference, &zones)?
            };
            let Some(original) = legal.get_item(&reference)? else {
                return Err(error(py, "Fixed payment object is stale or ineligible"));
            };
            if row.is_none()
                || !row.getattr("logical_object_id")?.eq(original)?
                || (name == "source_sacrifice" && !row.getattr("ref")?.eq(&reference)?)
                || (name != "source_sacrifice" && !object_matches(&row, price, &actor, query)?)
                || (!object_filter.is_none() && !truth(&object_filter.call1((&row,))?)?)
            {
                return Err(error(py, "Fixed payment object is stale or ineligible"));
            }
        }
        object_intent(price, &actor, &tuple(py, &values(&selected)?)?, &label)?
    } else {
        if !is_bool {
            return Err(error(py, "Fixed resource payment choice must be boolean"));
        }
        if !truth(&flag)? {
            return completion(py, &empty()?, &empty()?);
        }
        if name == "remove_source_counter" {
            let row = counter_row(price, query)?;
            if row.is_none()
                || !_legal_lookup(effect)?
                    .as_any()
                    .call_method1("get", (row.getattr("ref")?,))?
                    .eq(row.getattr("logical_object_id")?)?
            {
                return Err(error(
                    py,
                    "Source counter payment is unavailable or changed incarnation",
                ));
            }
            counter_intent(price, &row, &actor, &label)?
        } else {
            if !payable_resource(price, &actor, query, &name)? {
                let label = match name.as_str() {
                    "resolved_fractional_life" => {
                        "Resolved fractional life payment is no longer payable"
                    }
                    "life" => "Fixed life payment is no longer payable",
                    "energy" => "Fixed energy payment is no longer payable",
                    _ => "Fixed mana payment is no longer payable",
                };
                return Err(error(py, label));
            }
            match name.as_str() {
                "mana_life" => {
                    let mana = mana_intent(price, &actor, &label, false)?;
                    let life = call(
                        py,
                        INTENTS,
                        "PayLifeIntent",
                        (),
                        Some(&fields!(py, "actor"=>&actor, "player"=>&actor,
                            "amount"=>price.getattr("amount")?, "reason"=>&label)),
                    )?;
                    return completion(py, &tuple(py, &[mana, life])?, &empty()?);
                }
                "life" | "resolved_fractional_life" => call(
                    py,
                    INTENTS,
                    "PayLifeIntent",
                    (),
                    Some(&fields!(py,
                    "actor"=>&actor,"player"=>&actor,"amount"=>price.getattr("amount")?,"reason"=>&label)),
                )?,
                "energy" => call(
                    py,
                    "quorune.semantic_runtime.energy_payment",
                    "PayEnergyIntent",
                    (),
                    Some(&fields!(py,
                    "actor"=>&actor,"player"=>&actor,"amount"=>price.getattr("amount")?,"reason"=>&label)),
                )?,
                _ => mana_intent(price, &actor, &label, false)?,
            }
        }
    };
    completion(py, &tuple(py, &[intent])?, &empty()?)
}

fn request_with<'py>(
    prepared: &Value<'py>,
    prompt: Option<&str>,
    public: Option<&Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = prepared.py();
    let props = PyDict::new(py);
    if let Some(prompt) = prompt {
        props.set_item("prompt", prompt)?;
    }
    if let Some(public) = public {
        props.set_item("public_context", frozen(public)?)?;
    }
    let request = replace(&prepared.getattr("request")?, &props)?;
    replace(prepared, &fields!(py,"request"=>request))
}

fn resolved_choice<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    controller: &Value<'py>,
    continuation: bool,
    opponent: bool,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let options = fields!(py,"continuation"=>continuation);
    let resolved = if opponent {
        call(
            py,
            OPPONENT,
            "resolved_opponent_event_mana_payment",
            (effect, actor, controller),
            Some(&options),
        )
    } else {
        call(
            py,
            ENTRY,
            "resolved_entry_player_payment",
            (effect, actor),
            Some(&options),
        )
    };
    scoped(py, resolved)
}

fn prepare<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    if effect.contains(attr(
        py,
        "quorune.rules.mill_paid_hand_return",
        "MILL_HAND_PAYMENT_FIELD",
    )?)? {
        return call(
            py,
            "quorune.semantic_choices.mill_paid_hand_return",
            "prepare_mill_hand_payment",
            (effect, context),
            None,
        );
    }
    if Affected::marks(effect)? {
        return Affected::prepare(effect, context);
    }
    let who = context.getattr("actor")?;
    let query = context.getattr("query")?;
    let owner = context.getattr("stack_controller")?;
    let opponent = marks(OPPONENT, "uses_opponent_event_mana_payment", effect)?;
    if opponent || marks(ENTRY, "uses_entry_player_counter_payment", effect)? {
        let result = resolved_choice(effect, &who, &owner, false, opponent)?;
        let price = result.get_item(0)?;
        let fallback = result.get_item(1)?;
        if !query.getattr("active_seats")?.contains(&who)? {
            return if opponent {
                auto(effect, "The original payer left the game", &fallback)
            } else {
                auto(
                    effect,
                    "The land entry player left the game",
                    &tuple(py, &[])?,
                )
            };
        }
        let prepared = prepare_cost(&price, effect, context, &none(py))?;
        let request = prepared.getattr("request")?;
        if opponent {
            let public = dict_copy(&request.getattr("public_context")?)?;
            public.set_item("cost", dict_copy(&price.getattr("requirements")?)?)?;
            return request_with(&prepared, None, Some(public.as_any()));
        }
        if !request.is_none() {
            if !truth(&request.getattr("public_context")?.get_item("payable")?)? {
                return auto(
                    effect,
                    "No eligible creature can receive the counter",
                    &fallback,
                );
            }
            return request_with(
                &prepared,
                Some("Put a -1/-1 counter on a creature you control or take 3 damage."),
                None,
            );
        }
        return Ok(prepared);
    }
    if marks(
        "quorune.rules.scheduled_life_return",
        "is_scheduled_life_return",
        effect,
    )? {
        return call(
            py,
            "quorune.semantic_choices.scheduled_life_return",
            "prepare_scheduled_life_return",
            (effect, context),
            None,
        );
    }
    if marks(
        "quorune.rules.targeted_life_decline",
        "is_targeted_life_decline_effect",
        effect,
    )? {
        return call(
            py,
            "quorune.semantic_choices.targeted_life_decline",
            "prepare_targeted_life_decline",
            (effect, context),
            None,
        );
    }
    prepare_cost(
        &validated(effect, &who, &query, false)?.0,
        effect,
        context,
        &none(py),
    )
}

fn complete<'py>(
    cont: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = cont.py();
    let effect = cont.getattr("effect")?;
    if effect.contains(attr(
        py,
        "quorune.rules.mill_paid_hand_return",
        "MILL_HAND_PAYMENT_FIELD",
    )?)? {
        return call(
            py,
            "quorune.semantic_choices.mill_paid_hand_return",
            "complete_mill_hand_payment",
            (cont, response, query),
            None,
        );
    }
    if Affected::marks(&effect)? {
        return Affected::complete(cont, response, query);
    }
    let actor = get(&effect, "_choice_actor")?;
    let opponent = marks(OPPONENT, "uses_opponent_event_mana_payment", &effect)?;
    if opponent || marks(ENTRY, "uses_entry_player_counter_payment", &effect)? {
        let controller = cont.getattr("semantic_frame")?.getattr("controller")?;
        let result = resolved_choice(&effect, &actor, &controller, true, opponent)?;
        let payment = complete_cost(&result.get_item(0)?, &effect, response, query, &none(py))?;
        if truth(&payment.getattr("intents")?)? {
            return Ok(payment);
        }
        return completion(py, &tuple(py, &[])?, &result.get_item(1)?);
    }
    if marks(
        "quorune.rules.scheduled_life_return",
        "is_scheduled_life_return",
        &effect,
    )? {
        return call(
            py,
            "quorune.semantic_choices.scheduled_life_return",
            "complete_scheduled_life_return",
            (cont, response, query),
            None,
        );
    }
    if marks(
        "quorune.rules.targeted_life_decline",
        "is_targeted_life_decline_effect",
        &effect,
    )? {
        return call(
            py,
            "quorune.semantic_choices.targeted_life_decline",
            "complete_targeted_life_decline",
            (cont, response, query),
            None,
        );
    }
    let (price, consequences) = validated(&effect, &actor, query, true)?;
    let intents = complete_cost(&price, &effect, response, query, &none(py))?.getattr("intents")?;
    let consequences = if truth(&intents)? != effect.contains("declined_effects")? {
        consequences
    } else {
        tuple(py, &[])?
    };
    completion(py, &intents, &consequences)
}

fn target_change_spec<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    source: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    scoped(
        py,
        call(
            py,
            "quorune.stack_target_change_model",
            "validate_stack_target_change_payment_effect",
            (effect,),
            Some(&fields!(py,"resolved"=>true)),
        ),
    )?;
    let change = query.call_method(
        "stack_object",
        (effect.get_item("stack")?,),
        Some(&fields!(py,"exclude_ref"=>source)),
    )?;
    if change.is_none()
        || change.getattr("targets")?.len()? != 1
        || !change.getattr("controller")?.eq(actor)?
        || !effect.get_item("player")?.eq(actor)?
        || !query.getattr("active_seats")?.contains(actor)?
    {
        return Err(error(
            py,
            "The targeted spell and its current paying controller are unavailable",
        ));
    }
    scoped(
        py,
        spec(
            py,
            "mana",
            &fields!(py,"requirements"=>effect.get_item("cost")?),
        ),
    )
}

fn prepare_target_change<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let spec = target_change_spec(
        effect,
        &context.getattr("actor")?,
        &context.getattr("stack_ref")?,
        &context.getattr("query")?,
    )?;
    let prepared = prepare_cost(&spec, effect, context, &none(py))?;
    let public = dict_copy(&prepared.getattr("request")?.getattr("public_context")?)?;
    public.set_item("cost", dict_copy(&spec.getattr("requirements")?)?)?;
    public.set_item("target_stack", effect.get_item("stack")?)?;
    request_with(
        &prepared,
        Some("Pay {2} to keep the spell's target."),
        Some(public.as_any()),
    )
}

fn complete_target_change<'py>(
    cont: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = cont.py();
    let effect = cont.getattr("effect")?;
    let local = ["_choice_actor", "_stack_label", "_legal_objects"];
    for field in local {
        if !effect.contains(field)? {
            return Err(error(
                py,
                "Spell target change requires its fixed mana continuation",
            ));
        }
    }
    if truth(&effect.get_item("_legal_objects")?)? {
        return Err(error(
            py,
            "Spell target change requires its fixed mana continuation",
        ));
    }
    let source = dict_copy(&thaw(&effect)?)?;
    for field in local {
        source.del_item(field)?;
    }
    let spec = target_change_spec(
        source.as_any(),
        &effect.get_item("_choice_actor")?,
        &cont.getattr("stack_ref")?,
        query,
    )?;
    let result = complete_cost(&spec, &effect, response, query, &none(py))?;
    if truth(&result.getattr("intents")?)? {
        return Ok(result);
    }
    completion(
        py,
        &tuple(py, &[])?,
        &freeze_children(&source.as_any().get_item("declined_effects")?)?,
    )
}

#[pyclass(module = "_quorune_rules_native")]
pub struct FixedPaymentChoice;
#[pymethods]
impl FixedPaymentChoice {
    #[staticmethod]
    fn shares_card_type(types: Vec<String>, candidate: &Value<'_>) -> PyResult<bool> {
        let current = candidate.getattr("types")?.extract::<Vec<String>>()?;
        Ok(types.iter().any(|kind| current.contains(kind)))
    }

    #[staticmethod]
    fn prepare<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        prepare(effect, context)
    }
    #[staticmethod]
    fn complete<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete(continuation, response, query)
    }
    #[staticmethod]
    fn prepare_cost<'py>(
        spec: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
        object_filter: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prepare_cost(spec, effect, context, object_filter)
    }
    #[staticmethod]
    fn complete_cost<'py>(
        spec: &Value<'py>,
        effect: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
        object_filter: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_cost(spec, effect, response, query, object_filter)
    }
    #[staticmethod]
    fn mandatory_counter<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        mandatory_counter(effect, context)
    }
    #[staticmethod]
    fn prepare_target_change<'py>(
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prepare_target_change(effect, context)
    }
    #[staticmethod]
    fn complete_target_change<'py>(
        cont: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_target_change(cont, response, query)
    }
}
