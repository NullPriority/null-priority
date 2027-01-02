//! Existing exact linked death-copy and returned-exile obligations.

use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySet, PyString};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const OWNER: &str = "quorune.rules.linked_death_token_copy";
const DIED: &str = "creature.dies";
const LEAVE: &str = "permanent.leave.self";
const CREATE: &str = "exile_death_then_create_linked_copy";
const RETURN: &str = "return_linked_death_copy_card";
const LINK: &str = "death_copy_token_exile_link";
const CONTEXT: &str = "death_copy_exile_return_receipts";
const VERSION: i64 = 2;
const IMMUTABLE: &str = "quorune.replacement.immutable";
const RECIPES: &str = "quorune.token_copy_recipes";
const EXILE_MODEL: &str = "quorune.linked_exile_return_model";
const BATTLEFIELD: &str = "quorune.rules.death_battlefield_return";

fn error(py: Python<'_>, module: &str, class: &str, message: &str) -> PyErr {
    match attr(py, module, class).and_then(|kind| kind.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(err) => err,
    }
}
fn assertion(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn engine_error(py: Python<'_>, message: &str) -> PyErr {
    error(py, "quorune.errors", "GameRuleError", message)
}
fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}
fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMMUTABLE, "FrozenMap", (value,), None)
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let frozen_value = call(py, IMMUTABLE, "freeze_value", (value,), None)?;
    call(py, IMMUTABLE, "thaw_value", (frozen_value,), None)
}
fn eq(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    frozen(left)?.eq(frozen(right)?)
}
fn has_sole_effect(effects: &Value<'_>, effect: &Value<'_>) -> PyResult<bool> {
    if !sequence(effects) || effects.len()? != 1 {
        return Ok(false);
    }
    eq(&effects.get_item(0)?, effect)
}
fn known<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, OWNER, name)
}
fn committed_key(py: Python<'_>) -> PyResult<String> {
    known(py, "COMMITTED_DEATH_COPY_FIELD")?.extract()
}
fn arrival_key(py: Python<'_>) -> PyResult<String> {
    attr(py, BATTLEFIELD, "DEATH_BATTLEFIELD_ARRIVALS")?.extract()
}
fn live<'py>(host: &Value<'py>) -> PyResult<Value<'py>> {
    host.getattr("active_seats")
}
fn cards<'py>(host: &Value<'py>) -> PyResult<Value<'py>> {
    host.getattr("state")?.getattr("cards")
}
fn currently(item: &Value<'_>) -> PyResult<bool> {
    Ok(get(&item.getattr("context")?, "currently_resolving")?.is(&PyBool::new(item.py(), true)))
}
fn build_return<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    Ok(fields!(py,"op"=>RETURN,"schema_version"=>1).into_any())
}
fn conditions<'py>(py: Python<'py>, is_self: bool) -> PyResult<Value<'py>> {
    let mut terms = Vec::new();
    if is_self {
        terms.push(fields!(py,"field"=>"card_object_identity","op"=>"eq","value"=>"$source.logical_object_id"));
    } else {
        terms.extend([
            fields!(py,"field"=>"controller","op"=>"eq","value"=>"$source.controller"),
            fields!(py,"field"=>"card","op"=>"ne","value"=>"$source.ref"),
        ]);
    }
    terms.push(fields!(py,"field"=>"token","op"=>"eq","value"=>false));
    Ok(fields!(py,"all"=>PyList::new(py,terms)?).into_any())
}
fn own_effect<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    let exception = call(
        py,
        RECIPES,
        "TokenCopyExceptionSpec",
        (),
        Some(&fields!(py,"add_card_types"=>("artifact",))),
    )?;
    let tag = call(
        py,
        RECIPES,
        "TokenCopyRecipeSpec",
        ("event_object",),
        Some(&fields!(py,"exception"=>exception)),
    )?;
    Ok(fields!(py,"op"=>"create_token","controller"=>"$controller","quantity"=>1,"copy_spec"=>tag.call_method0("to_dict")?).into_any())
}
fn read_own_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    if !program
        .getattr("capability_dependencies")?
        .contains(known(py, "SOURCE_DEATH_COPY_CAPABILITY")?)?
        && !get(&program.getattr("provenance")?, "template_id")?
            .eq(known(py, "SOURCE_DEATH_COPY_TEMPLATE")?)?
    {
        return tuple(py, &[]);
    }
    let effects = program.getattr("effects")?;
    if !program
        .getattr("event")?
        .eq(known(py, "SOURCE_DEATH_COPY_EVENT")?)?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("target_schema")?.is_none()
        || truth(&program.getattr("handlers")?)?
        || effects.len()? != 1
        || !exact_int(&get(&effects.get_item(0)?, "quantity")?, 1)?
        || !eq(&effects.get_item(0)?, &own_effect(py)?)?
        || !eq(&program.getattr("event_condition")?, &conditions(py, true)?)?
    {
        return Err(assertion(
            "Source death copy requires the original nontoken creature and one artifact copy",
        ));
    }
    known(py, "SOURCE_DEATH_COPY_DEPENDENCIES")
}
fn read_own_reference<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let ctx = item.getattr("context")?;
    let facts = ctx.call_method1("get", ("event_context", &ctx))?;
    let err = |message| error(py, RECIPES, "TokenCopyRecipeError", message);
    if !map(&facts)? {
        return Err(err("Source death copy requires a sealed death occurrence"));
    }
    let identity = get(&facts, "card_object_identity")?;
    let snapshot = get(&facts, "copiable_snapshot")?;
    let reference = get(&facts, "card")?;
    let source = item.getattr("source_object_id")?;
    if !get(&facts, "token")?.is(&PyBool::new(py, false))
        || !get(&ctx, "event")?.eq(DIED)?
        || !get(&facts, "from")?.eq("battlefield")?
        || !get(&facts, "to")?.eq("graveyard")?
        || !identity.get_type().is(&py.get_type::<PyString>())
        || !identity
            .call_method1("rpartition", ("@",))?
            .get_item(0)?
            .eq(&source)?
        || !identity.eq(get(&ctx, "source_logical_object_id")?)?
        || !exact_text(&reference)?
        || !map(&snapshot)?
        || !exact_fields(
            &snapshot,
            &[
                "oracle_id",
                "printed_name",
                "annotations",
                "characteristics",
            ],
        )?
        || !map(&get(&snapshot, "characteristics")?)?
        || !map(&get(&snapshot, "annotations")?)?
        || !get(&get(&snapshot, "annotations")?, "copied_from")?.eq(&source)?
    {
        return Err(err(
            "Source death copy lost its sealed nontoken battlefield incarnation",
        ));
    }
    Ok(fields!(py,"object_id"=>source,"logical_object_id"=>identity,"ref"=>reference,"zone"=>"battlefield","snapshot"=>thaw(&snapshot)?).into_any())
}
fn stat_child(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(
        fields!(py,"op"=>CREATE,"schema_version"=>2,"power"=>1,"toughness"=>1,
               "additional_subtype"=>"nightmare")
        .into_any(),
    )
}

fn is_stat_child(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && exact_int(&get(effect, "schema_version")?, 2)?
        && exact_int(&get(effect, "power")?, 1)?
        && exact_int(&get(effect, "toughness")?, 1)?
        && effect.eq(stat_child(effect.py())?)?)
}

fn stat_offer<'py>(py: Python<'py>, player: &Value<'py>) -> PyResult<Value<'py>> {
    let effects = PyList::new(py, [stat_child(py)?])?;
    Ok(fields!(py,"op"=>"offer_optional_effect","player"=>player,"effects"=>effects).into_any())
}

fn original_instruction<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let original = program.getattr("effects")?.get_item(0)?;
    if get(&original, "op")?.eq("offer_optional_effect")? {
        return get(&original, "effects")?.get_item(0);
    }
    Ok(original)
}

fn trusted_scope<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let metadata = program.getattr("handlers")?;
    let nested = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&effects, &metadata),),
        None,
    )?;
    let mut filters = Vec::new();
    for effect in nested.try_iter()? {
        let effect = effect?;
        let op = get(&effect, "op")?;
        if op.eq(CREATE)? || op.eq(RETURN)? {
            filters.push(effect);
        }
    }
    if filters.is_empty() {
        return tuple(py, &[]);
    }
    if filters.len() == 1 && is_stat_child(&filters[0])? {
        let expected = stat_offer(py, &string(py, "$controller"))?;
        if !has_sole_effect(&effects, &expected)?
            || truth(&metadata)?
            || !program.getattr("target_schema")?.is_none()
            || !program.getattr("cost_schema")?.is_none()
            || !program.getattr("event")?.eq(DIED)?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !thaw(&program.getattr("event_condition")?)?.eq(conditions(py, false)?)?
            || (program.hasattr("trigger_limit")? && !program.getattr("trigger_limit")?.is_none())
        {
            return Err(assertion(
                "Optional death copying requires one controlled other nontoken death and its original choice",
            ));
        }
        return known(py, "OPTIONAL_COPY_DEPENDENCIES");
    }
    if filters.len() != 1
        || !has_sole_effect(&effects, &filters[0])?
        || truth(&metadata)?
        || !program.getattr("target_schema")?.is_none()
    {
        return Err(assertion(
            "Linked death token copy instructions require their complete standalone bodies",
        ));
    }
    let effect = &filters[0];
    let event = program.getattr("event")?;
    let zone = program.getattr("active_zone")?;
    let otherwise = program.getattr("event_condition")?;
    let cost = program.getattr("cost_schema")?;
    if get(effect, "op")?.eq(RETURN)? {
        if !effect.eq(build_return(py)?)?
            || !exact_int(&get(effect, "schema_version")?, 1)?
            || !event.eq(LEAVE)?
            || !zone.eq("battlefield")?
            || !otherwise.is_none()
            || !cost.is_none()
            || !get(&program.getattr("provenance")?, "granted_only")?.is(&PyBool::new(py, true))
        {
            return Err(assertion(
                "A linked death-token return is solely its granted leave ability",
            ));
        }
        return known(py, "DEPENDENCIES");
    }
    let marked = grant(effect)?;
    let key = marked.getattr("semantic_key")?;
    let id = marked.getattr("ability_id")?;
    let oracle = program.getattr("oracle_id")?;
    if !event.eq(DIED)?
        || !zone.eq("battlefield")?
        || !thaw(&otherwise)?.eq(conditions(py, false)?)?
        || !cost.is_none()
        || !key.eq(format!("{}:{}", oracle.str()?, id.str()?))?
        || !truth(&id.call_method1("startswith", ("trigger:",))?)?
    {
        return Err(assertion(
            "Linked death token copying requires the original other controlled nontoken death",
        ));
    }
    known(py, "DEPENDENCIES")
}
fn grant<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    if !map(effect)?
        || !exact_fields(effect, &["op", "schema_version", "return_ability"])?
        || !get(effect, "op")?.eq(CREATE)?
        || !exact_int(&get(effect, "schema_version")?, 1)?
    {
        return Err(assertion(
            "The death token copy requires its complete exile and return grant",
        ));
    }
    let spec = call(
        py,
        "quorune.ability_fragments",
        "ability_fragment_from_dict",
        (get(effect, "return_ability")?,),
        None,
    )?;
    if !spec.is_instance(&attr(
        py,
        "quorune.ability_fragments",
        "GrantedTriggeredAbilitySpec",
    )?)? || !spec.getattr("schema_version")?.eq(1)?
        || !spec.getattr("event")?.eq(LEAVE)?
        || !spec.getattr("label")?.eq(known(py, "RETURN_LABEL")?)?
    {
        return Err(assertion(
            "The death token copy requires its exact copiable leave trigger",
        ));
    }
    Ok(spec)
}
fn permitted_scope<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    match trusted_scope(program) {
        Err(err)
            if err.is_instance_of::<PyValueError>(py)
                || err.is_instance_of::<PyTypeError>(py)
                || err.is_instance_of::<PyKeyError>(py) =>
        {
            tuple(py, &[])
        }
        outcome => outcome,
    }
}

fn closed(program: &Value<'_>) -> PyResult<bool> {
    let required = permitted_scope(program)?;
    if !truth(&required)? {
        return Ok(false);
    }
    let registered = program.getattr("capability_dependencies")?;
    for cap in required.try_iter()? {
        if !registered.contains(cap?)? {
            return Ok(false);
        }
    }
    Ok(true)
}
fn resolving<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let kind = item.getattr("kind")?;
    if program.is_none()
        || (!kind.eq("triggered_ability")? && !kind.eq("triggered_ability_copy")?)
        || !currently(item)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !closed(&program)?
        || !eq(&original_instruction(&program)?, effect)?
    {
        return Err(engine_error(
            py,
            "Linked death token copies require their current trusted resolution",
        ));
    }
    Ok(program)
}
fn receipts<'py>(source: &Value<'py>) -> PyResult<Vec<(Value<'py>, Value<'py>)>> {
    let py = source.py();
    if !sequence(source) {
        return Err(assertion(
            "Death-copy linked destinations require a sealed list",
        ));
    }
    let mut result = Vec::new();
    let ids = PySet::empty(py)?;
    let model = attr(py, EXILE_MODEL, "ExiledObjectIdentity")?;
    for row in source.try_iter()? {
        let row = row?;
        if !map(&row)?
            || !exact_fields(&row, &["identity", "owner"])?
            || !exact_text(&get(&row, "owner")?)?
        {
            return Err(assertion("Death-copy linked destination is malformed"));
        }
        let identity = model.call_method1("from_dict", (get(&row, "identity")?,))?;
        ids.add(identity.getattr("object_id")?)?;
        result.push((identity, get(&row, "owner")?));
    }
    if ids.len() != result.len() {
        return Err(assertion(
            "Death-copy exile links may not repeat physical cards",
        ));
    }
    Ok(result)
}

fn original_snapshot<'py>(item: &Value<'py>, effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let ctx = item.getattr("context")?;
    let observed = get(&ctx, "copiable_snapshot")?;
    let invalid = || {
        engine_error(
            py,
            "The death trigger lost its exact prior battlefield copy values",
        )
    };
    if !map(&observed)? {
        return Err(invalid());
    }
    let snapshot = thaw(&observed)?;
    let annotations = get(&snapshot, "annotations")?;
    let characteristic = get(&snapshot, "characteristics")?;
    if !exact_fields(
        &snapshot,
        &[
            "oracle_id",
            "printed_name",
            "annotations",
            "characteristics",
        ],
    )? || !annotations.is_instance_of::<PyDict>()
        || !characteristic.is_instance_of::<PyDict>()
    {
        return Err(invalid());
    }
    let raw = ctx.call_method1("get", ("card_object_identity", ""))?;
    let root = raw.call_method1("rpartition", ("@",))?.get_item(0)?;
    if !annotations
        .call_method1("get", ("copied_from", ""))?
        .eq(root)?
    {
        return Err(invalid());
    }
    let line = get(&characteristic, "type_line")?;
    let line = if truth(&line)? {
        call(py, "builtins", "str", (line,), None)?
    } else {
        string(py, "")
    };
    let types = call(
        py,
        "quorune.characteristic_evaluation",
        "type_parts",
        (line,),
        None,
    )?
    .get_item(0)?;
    let fixed = is_stat_child(effect)?;
    let subtypes = if types.contains("creature")? || types.contains("kindred")? {
        let subtype = if fixed {
            get(effect, "additional_subtype")?
        } else {
            string(py, "spirit")
        };
        tuple(py, &[subtype])?
    } else {
        tuple(py, &[])?
    };
    let options = fields!(py,"add_subtypes"=>subtypes);
    if fixed {
        options.set_item("power", get(effect, "power")?)?;
        options.set_item("toughness", get(effect, "toughness")?)?;
    } else {
        options.set_item("add_ability_fragments", (get(effect, "return_ability")?,))?;
    }
    let exception = call(py, RECIPES, "TokenCopyExceptionSpec", (), Some(&options))?;
    let values = call(
        py,
        RECIPES,
        "apply_copy_exception",
        (characteristic, exception),
        None,
    )?;
    snapshot.set_item("characteristics", &values)?;
    annotations.set_item("copy_overrides", values)?;
    snapshot.set_item("annotations", annotations)?;
    Ok(snapshot)
}
fn current_arrivals<'py>(host: &Value<'py>, item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = host.py();
    let facts = get(&item.getattr("context")?, &arrival_key(py)?)?;
    call(
        py,
        BATTLEFIELD,
        "decode_death_battlefield_arrivals",
        (facts,),
        None,
    )
}
fn move_batch<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
    changes: Vec<Value<'py>>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let transitions = call(
        py,
        "quorune.zone_transitions",
        "ZoneTransitionOwner",
        (host,),
        None,
    )?;
    let selections = if effect.contains("_replacement_selections")? {
        tuple(py, &values(&get(effect, "_replacement_selections")?)?)?
    } else {
        tuple(py, &[])?
    };
    let opts = fields!(py,"reason"=>item.getattr("label")?,"log"=>false,"replacement_selections"=>selections);
    transitions.call_method(
        "move_cards_simultaneously",
        (PyList::new(py, changes)?,),
        Some(&opts),
    )
}
fn without_replacements<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let expected = dict_copy(effect)?;
    expected.call_method1("pop", ("_replacement_selections", effect.py().None()))?;
    Ok(expected.into_any())
}
fn create_from_death<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let expected = without_replacements(effect)?;
    resolving(host, item, &expected)?;
    let active = live(host)?;
    let all = cards(host)?;
    let mut changes = Vec::new();
    let prior = PyDict::new(py);
    for row in current_arrivals(host, item)?.try_iter()? {
        let row = row?;
        let card = all.call_method1("get", (row.getattr("object_id")?,))?;
        if truth(&row.call_method1("matches", (&card,))?)?
            && active.contains(row.getattr("owner")?)?
        {
            let id = card.getattr("object_id")?;
            prior.set_item(&id, card.getattr("logical_object_id")?)?;
            changes.push(tuple(py, &[id, string(py, "exile")])?);
        }
    }
    if changes.is_empty() {
        return tuple(py, &[]);
    }
    let snapshot = original_snapshot(item, &expected)?;
    let model = attr(py, EXILE_MODEL, "ExiledObjectIdentity")?;
    let mut links = Vec::new();
    for card in move_batch(host, item, effect, changes)?.try_iter()? {
        let card = card?;
        let id = card.getattr("object_id")?;
        let incarnation = card.getattr("logical_object_id")?;
        if prior.contains(&id)?
            && card.getattr("zone")?.eq("exile")?
            && !incarnation.eq(prior.as_any().get_item(&id)?)?
            && truth(&card.getattr("is_card_object")?)?
        {
            let identity = model
                .call1((id, card.getattr("ref")?, incarnation))?
                .call_method0("to_dict")?;
            links.push(fields!(py,"identity"=>identity,"owner"=>card.getattr("owner")?));
        }
    }
    if links.is_empty() {
        return tuple(py, &[]);
    }
    let ctx = item.getattr("context")?;
    let output = fields!(py,"op"=>"create_token","controller"=>item.getattr("controller")?,"quantity"=>1,"copy_of"=>ctx.get_item("card")?);
    let note = fields!(py,"schema_version"=>VERSION,"stack_ref"=>item.getattr("ref")?,"snapshot"=>snapshot,"links"=>PyList::new(py,links)?);
    if is_stat_child(&expected)? {
        note.set_item("permanent_exile", true)?;
    }
    output.set_item(committed_key(py)?, note)?;
    tuple(py, &[output.into_any()])
}
fn token_creator<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    item: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let marker = committed_key(py)?;
    let receipt = effect.get_item(&marker)?;
    let keys = ["op", "controller", "quantity", "copy_of", &marker];
    for field in keys {
        if !effect.contains(field)? {
            return Err(engine_error(
                py,
                "A linked token creation lost its resolving death trigger",
            ));
        }
    }
    for field in effect.try_iter()? {
        let field: String = field?.extract()?;
        if !keys.contains(&field.as_str())
            && !["reason", "_replacement_selections", "_runtime_source"].contains(&field.as_str())
        {
            return Err(engine_error(
                py,
                "A linked token creation lost its resolving death trigger",
            ));
        }
    }
    let mut fields = vec!["schema_version", "stack_ref", "snapshot", "links"];
    let permanent = get(&receipt, "permanent_exile")?.is(&PyBool::new(py, true));
    if permanent {
        fields.push("permanent_exile");
    }
    if !exact_fields(&receipt, &fields)?
        || item.is_none()
        || !get(&receipt, "stack_ref")?.eq(item.getattr("ref")?)?
        || !get(effect, "op")?.eq("create_token")?
        || !get(effect, "controller")?.eq(item.getattr("controller")?)?
        || !exact_int(&get(effect, "quantity")?, 1)?
        || !get(effect, "copy_of")?.eq(get(&item.getattr("context")?, "card")?)?
    {
        return Err(engine_error(
            py,
            "A linked token creation lost its resolving death trigger",
        ));
    }
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none() || program.getattr("effects")?.len()? != 1 || !closed(&program)? {
        return Err(engine_error(
            py,
            "Linked copy creation requires its original committed exile",
        ));
    }
    let original = original_instruction(&program)?;
    if !get(&original, "op")?.eq(CREATE)? || permanent != is_stat_child(&original)? {
        return Err(engine_error(
            py,
            "Death copy changed its original exile duration",
        ));
    }
    resolving(host, item, &original)?;
    if !eq(
        &get(&receipt, "snapshot")?,
        &original_snapshot(item, &original)?,
    )? {
        return Err(engine_error(
            py,
            "A linked token creation changed its retained copy values",
        ));
    }
    let arrivals = PyDict::new(py);
    for row in current_arrivals(host, item)?.try_iter()? {
        let row = row?;
        arrivals.set_item(row.getattr("object_id")?, row)?;
    }
    let links = receipts(&get(&receipt, "links")?)?;
    if links.is_empty() {
        return Err(engine_error(
            py,
            "A linked token creation lost its committed exile identities",
        ));
    }
    for (id, owner) in links {
        let obj = id.getattr("object_id")?;
        if !arrivals.contains(&obj)? {
            return Err(engine_error(
                py,
                "A linked token creation lost its committed exile identities",
            ));
        }
        let old = arrivals.as_any().get_item(obj)?;
        let next = call(
            py,
            "operator",
            "add",
            (old.getattr("zone_change_counter")?, 1),
            None,
        )?;
        let identity = format!("{}@{}", old.getattr("object_id")?.str()?, next.str()?);
        if !id.getattr("ref")?.eq(old.getattr("reference")?)?
            || !owner.eq(old.getattr("owner")?)?
            || !id.getattr("logical_object_id")?.eq(identity)?
        {
            return Err(engine_error(
                py,
                "A linked token creation lost its committed exile identities",
            ));
        }
    }
    item.getattr("controller")
}
fn record<'py>(host: &Value<'py>, effect: &Value<'py>, created: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    if get(&effect.get_item(committed_key(py)?)?, "permanent_exile")?.is(&PyBool::new(py, true)) {
        return Ok(());
    }
    let refs = PyDict::new(py);
    let links = thaw(&get(&effect.get_item(committed_key(py)?)?, "links")?)?;
    for object in cards(host)?.call_method0("values")?.try_iter()? {
        let object = object?;
        let reference = object.getattr("ref")?;
        if created.contains(&reference)? {
            refs.set_item(reference, object)?;
        }
    }
    for reference in created.try_iter()? {
        let reference = reference?;
        if !refs.contains(&reference)? {
            return Err(engine_error(
                py,
                "The committed death copy must link each surviving created token",
            ));
        }
        let card = refs.as_any().get_item(reference)?;
        if !card.getattr("zone")?.eq("battlefield")? || !truth(&card.getattr("is_token")?)? {
            return Err(engine_error(
                py,
                "The committed death copy must link each surviving created token",
            ));
        }
        let info =
            fields!(py,"token_incarnation"=>card.getattr("logical_object_id")?,"cards"=>&links);
        card.getattr("annotations")?.set_item(LINK, info)?;
    }
    Ok(())
}
fn leave<'py>(
    source: &Value<'py>,
    program: &Value<'py>,
    event: &Value<'py>,
    occurrence: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = source.py();
    if !event.eq("permanent.leave")?
        || !has_sole_effect(&program.getattr("effects")?, &build_return(py)?)?
    {
        return Ok(PyDict::new(py).into_any());
    }
    let raw = get(&source.getattr("annotations")?, LINK)?;
    let result = PyDict::new(py);
    let mut entries = Vec::new();
    if !raw.is_none() {
        if !map(&raw)? || !exact_fields(&raw, &["token_incarnation", "cards"])? {
            return Err(assertion(
                "The committed death-copy token has malformed linked cards",
            ));
        }
        let original = source.getattr("logical_object_id")?;
        if get(&raw, "token_incarnation")?.eq(&original)?
            && get(occurrence, "card_object_identity")?.eq(original)?
        {
            for (id, owner) in receipts(&get(&raw, "cards")?)? {
                entries.push(fields!(py,"identity"=>id.call_method0("to_dict")?,"owner"=>owner));
            }
        }
    }
    result.set_item(CONTEXT, PyList::new(py, entries)?)?;
    Ok(result.into_any())
}
fn return_cards<'py>(host: &Value<'py>, item: &Value<'py>, effect: &Value<'py>) -> PyResult<()> {
    let py = host.py();
    resolving(host, item, &without_replacements(effect)?)?;
    let active = live(host)?;
    let all = cards(host)?;
    let mut moves = Vec::new();
    for (identity, owner) in receipts(&get(&item.getattr("context")?, CONTEXT)?)? {
        let object = all.call_method1("get", (identity.getattr("object_id")?,))?;
        if truth(&identity.call_method1("matches_exiled_card", (&object,))?)?
            && object.getattr("owner")?.eq(&owner)?
            && active.contains(owner)?
        {
            moves.push(tuple(
                py,
                &[object.getattr("object_id")?, string(py, "graveyard")],
            )?);
        }
    }
    if !moves.is_empty() {
        move_batch(host, item, effect, moves)?;
    }
    Ok(())
}

#[pyclass]
pub(crate) struct LinkedDeathCopy;

#[pymethods]
impl LinkedDeathCopy {
    #[staticmethod]
    fn optional_stat_copy(py: Python<'_>) -> PyResult<Value<'_>> {
        stat_offer(py, &string(py, "$controller"))
    }
    #[staticmethod]
    fn is_stat_copy(effect: &Value<'_>) -> PyResult<bool> {
        is_stat_child(effect)
    }
    #[staticmethod]
    fn unavailable_optional_copy<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<bool> {
        let py = host.py();
        let children = get(effect, "effects")?;
        if !sequence(&children) || children.len()? != 1 {
            return Ok(false);
        }
        let child = children.get_item(0)?;
        if !is_stat_child(&child)? {
            return Ok(false);
        }
        if !eq(effect, &stat_offer(py, &item.getattr("controller")?)?)? {
            return Err(engine_error(py, "Death copy choice changed its controller"));
        }
        resolving(host, item, &child)?;
        let all = cards(host)?;
        let active = live(host)?;
        for row in current_arrivals(host, item)?.try_iter()? {
            let row = row?;
            let card = all.call_method1("get", (row.getattr("object_id")?,))?;
            if truth(&row.call_method1("matches", (&card,))?)?
                && active.contains(row.getattr("owner")?)?
            {
                return Ok(false);
            }
        }
        Ok(true)
    }
    #[staticmethod]
    fn condition(py: Python<'_>, is_self: bool) -> PyResult<Value<'_>> {
        conditions(py, is_self)
    }
    #[staticmethod]
    fn controlled_subtype_cards<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        subtype: &str,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let context = item.getattr("context")?;
        let former = get(&context, "previous_controller")?;
        if !get(&context, "event")?.eq(DIED)?
            || !get(&context, "from")?.eq("battlefield")?
            || !get(&context, "to")?.eq("graveyard")?
            || !get(&context, "types")?.contains("creature")?
            || !get(&context, "subtypes")?.contains(subtype)?
            || !exact_text(&former)?
            || !get(&context, "controller")?.eq(&former)?
            || (item.getattr("kind")?.eq("triggered_ability")?
                && !former.eq(item.getattr("controller")?)?)
        {
            return Err(engine_error(
                py,
                "Linked exile lost its original controlled subtype death",
            ));
        }
        let arrivals = current_arrivals(host, item)?;
        Ok(
            crate::python_delayed_death_returns::current_death_arrival_cards(host, &arrivals)?
                .into_any(),
        )
    }
    #[staticmethod]
    fn permits_linked_creature<'py>(
        card: &Value<'py>,
        expected: &Value<'py>,
        types: &Value<'py>,
        source: &Value<'py>,
        pair: &str,
    ) -> PyResult<bool> {
        if card.is_none()
            || !card.getattr("zone")?.eq("exile")?
            || !card.getattr("logical_object_id")?.eq(expected)?
            || truth(&card.getattr("face_down")?)?
            || !truth(&card.getattr("is_card_object")?)?
            || !types.contains("creature")?
        {
            return Ok(false);
        }
        let py = card.py();
        truth(&call(
            py,
            "quorune.linked_ability_exile_state",
            "card_has_current_exile_link",
            (card,),
            Some(&fields!(py,"source_incarnation"=>source,"ability_pair"=>pair)),
        )?)
    }
    #[staticmethod]
    fn source_death_copy_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        own_effect(py)
    }
    #[staticmethod]
    fn source_death_copy_program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        read_own_program(program)
    }
    #[staticmethod]
    fn source_death_copy_reference<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
        read_own_reference(item)
    }
    #[staticmethod]
    fn linked_death_copy_effect<'py>(fragment: &Value<'py>) -> PyResult<Value<'py>> {
        Ok(
            fields!(fragment.py(),"op"=>CREATE,"schema_version"=>1,"return_ability"=>fragment)
                .into_any(),
        )
    }
    #[staticmethod]
    fn linked_death_return_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        build_return(py)
    }
    #[staticmethod]
    fn linked_death_token_copy_program_dependencies<'py>(
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        trusted_scope(program)
    }
    #[staticmethod]
    fn supports(program: &Value<'_>, op: &str) -> PyResult<bool> {
        Ok(matches!(op, CREATE | RETURN) && truth(&permitted_scope(program)?)?)
    }
    #[staticmethod]
    fn is_closed(program: &Value<'_>) -> PyResult<bool> {
        closed(program)
    }
    #[staticmethod]
    fn dispatch_facts<'py>(
        host: &Value<'py>,
        departure: &Value<'py>,
        destination: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let snapshot = departure.getattr("copy_snapshot")?;
        if departure.getattr("origin")?.eq("battlefield")?
            && destination.eq("graveyard")?
            && !snapshot.is_none()
            && truth(&call(
                py,
                OWNER,
                "retains_death_copy_snapshot",
                (host,),
                None,
            )?)?
        {
            return Ok(fields!(py,"origin_copy_snapshot"=>snapshot).into_any());
        }
        Ok(PyDict::new(py).into_any())
    }
    #[staticmethod]
    fn commit<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        create_from_death(host, item, effect)
    }
    #[staticmethod]
    fn is_commit(effect: &Value<'_>) -> PyResult<bool> {
        let receipt = get(effect, &committed_key(effect.py())?)?;
        Ok(map(&receipt)? && exact_int(&get(&receipt, "schema_version")?, VERSION)?)
    }
    #[staticmethod]
    fn token_creator<'py>(
        host: &Value<'py>,
        effect: &Value<'py>,
        item: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        token_creator(host, effect, item)
    }
    #[staticmethod]
    fn record<'py>(host: &Value<'py>, effect: &Value<'py>, created: &Value<'py>) -> PyResult<()> {
        record(host, effect, created)
    }
    #[staticmethod]
    fn leave_context<'py>(
        source: &Value<'py>,
        program: &Value<'py>,
        event: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        leave(source, program, event, context)
    }
    #[staticmethod]
    fn return_cards<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<()> {
        return_cards(host, item, effect)
    }
}
