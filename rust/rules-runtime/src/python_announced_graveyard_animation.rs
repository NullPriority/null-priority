//! Announced graveyard type/mana/count bounds and authenticated animated entry.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet};

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};

const MARK: &str = "announced_graveyard_animation";
const OP: &str = "reanimate_targets";
const VERSION: i64 = 67;
const LIMIT: &str = "announced_mana_value_limit";
const CAPABILITY: &str = "zone.reanimate.announced_prospective_animation";
const MECHANIC: &str = "announced-graveyard-set-animated-entry";
const OWNER: &str = "quorune.rules.announced_graveyard_animation";
const MODEL: &str = "quorune.continuous_effect_state";

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn native_error(py: Python<'_>, module: &str, name: &str, msg: &str) -> PyErr {
    match call(py, module, name, (msg,), None) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn exact_integer(raw: &Value<'_>) -> bool {
    raw.get_type().is(&raw.py().get_type::<PyInt>())
}

fn thaw<'py>(raw: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        raw.py(),
        "quorune.replacement.immutable",
        "thaw_value",
        (raw,),
        None,
    )
}

fn matches(raw: &Value<'_>, expected: &Value<'_>) -> PyResult<bool> {
    thaw(raw)?.eq(expected)
}

fn cap_tuple(py: Python<'_>) -> PyResult<Value<'_>> {
    let names = [
        CAPABILITY,
        "target.mana_value.announced_cast_x",
        "target.cardinality.mana_announced_x",
        "target.cardinality.any_number",
        "zone.reanimate.fixed_target_set",
        "zone.reanimate.fixed_target",
        "resolution.effect.fixed_homogeneous_target_set",
        "target.revalidate_resolution",
        "zone.change.destination_replacement",
        "quantity_expression.declared_effect_amount",
    ];
    tuple(
        py,
        &names
            .into_iter()
            .map(|name| string(py, name))
            .collect::<Vec<_>>(),
    )
}

fn base_target(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let artifact = fields!(py,"types_all"=>PyList::new(py,["artifact"])?,"subtypes_any"=>PyList::empty(py),"supertypes_any"=>PyList::empty(py));
    let enchantment = fields!(py,"types_all"=>PyList::new(py,["enchantment"])?,"subtypes_none"=>PyList::new(py,["aura"])?,"subtypes_any"=>PyList::empty(py),"supertypes_any"=>PyList::empty(py));
    Ok(
        fields!(py,"zones"=>PyList::new(py,["graveyard"])?,"categories"=>PyList::new(py,["card"])?,
        "owner_relation"=>"you","characteristic_forms_any"=>PyList::new(py,[artifact,enchantment])?),
    )
}

fn target(py: Python<'_>) -> PyResult<Value<'_>> {
    let schema = base_target(py)?;
    let scope = fields!(py,"schema_version"=>7,"parameter"=>"x","comparison"=>"at_most","scope"=>"own_graveyard_artifact_or_nonaura_enchantment_up_to_x");
    schema.set_item(LIMIT, scope)?;
    Ok(schema.into_any())
}

fn marked_schema(schema: &Value<'_>) -> PyResult<bool> {
    if !map(schema)? {
        return Ok(false);
    }
    let declared = get(schema, LIMIT)?;
    Ok(map(&declared)?
        && get(&declared, "scope")?.eq("own_graveyard_artifact_or_nonaura_enchantment_up_to_x")?)
}

fn bind<'py>(schema: &Value<'py>, x: &Value<'py>) -> PyResult<Value<'py>> {
    let py = schema.py();
    if !matches(schema, &target(py)?)? || !exact_integer(x) || x.lt(0)? {
        return Err(invalid(
            "Animated reanimation needs its original optional X target set and a nonnegative announced value",
        ));
    }
    let bound = base_target(py)?;
    bound.set_item("up_to", x)?;
    bound.set_item("mana_value_max", x)?;
    Ok(bound.into_any())
}

fn cast_amount(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        "quorune.query_effect_amount_model",
        "CastXAmountSpec",
        (),
        None,
    )?
    .call_method0("to_dict")
}

fn choice_amount(py: Python<'_>) -> PyResult<Value<'_>> {
    call(
        py,
        "quorune.target_cardinality",
        "selected_target_count_descriptor",
        (),
        None,
    )
}

fn valid_value_pair(power: i64, toughness: i64) -> bool {
    (0..=9).contains(&power) && (1..=9).contains(&toughness)
}

fn emitted(py: Python<'_>, threshold: i64, power: i64, toughness: i64) -> PyResult<Value<'_>> {
    if !(1..=20).contains(&threshold) || !valid_value_pair(power, toughness) {
        return Err(invalid(
            "Animated reanimation requires a fixed represented threshold and base characteristics",
        ));
    }
    let rule = fields!(py,"schema_version"=>1,"threshold"=>threshold,"power"=>power,"toughness"=>toughness,
        "announced_x"=>cast_amount(py)?);
    let effect = fields!(py,"op"=>OP,"cards"=>"$targets","maximum_targets"=>choice_amount(py)?,
        "announced_target_count"=>true,"schema_version"=>VERSION,"battlefield_controller"=>"actor","battlefield_tapped"=>false);
    effect.set_item(MARK, rule)?;
    Ok(effect.into_any())
}

fn marks(effect: &Value<'_>) -> PyResult<bool> {
    Ok(map(effect)?
        && (effect.contains(MARK)?
            || (get(effect, "op")?.eq(OP)? && get(effect, "schema_version")?.eq(VERSION)?)))
}

fn read_shape<'py>(shape: &Value<'py>) -> PyResult<(i64, i64, i64, Value<'py>)> {
    let deny = || {
        invalid("Animated reanimation requires a closed version-one X and base-stat instruction")
    };
    if !map(shape)?
        || !exact_fields(
            shape,
            &[
                "schema_version",
                "threshold",
                "power",
                "toughness",
                "announced_x",
            ],
        )?
        || !exact_int(&get(shape, "schema_version")?, 1)?
    {
        return Err(deny());
    }
    let read = |key: &str| -> PyResult<i64> {
        let input = shape.get_item(key)?;
        if !exact_integer(&input) {
            return Err(deny());
        }
        input.extract()
    };
    let threshold = read("threshold")?;
    let power = read("power")?;
    let toughness = read("toughness")?;
    if !(1..=20).contains(&threshold) || !valid_value_pair(power, toughness) {
        return Err(deny());
    }
    Ok((threshold, power, toughness, shape.get_item("announced_x")?))
}

fn typed_effect(py: Python<'_>, effect: &Value<'_>) -> PyResult<(i64, i64, i64)> {
    let (minimum, power, toughness, x) = read_shape(&get(effect, MARK)?)?;
    if !matches(&x, &cast_amount(py)?)?
        || !exact_int(&get(effect, "schema_version")?, VERSION)?
        || !get(effect, "battlefield_tapped")?.is(&PyBool::new(py, false))
        || !get(effect, "announced_target_count")?.is(&PyBool::new(py, true))
        || !matches(effect, &emitted(py, minimum, power, toughness)?)?
    {
        return Err(invalid(
            "Animated reanimation requires the original spell and its revalidated simultaneous target set",
        ));
    }
    Ok((minimum, power, toughness))
}

fn node<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1 || !marked_schema(schema)? || !mechanics.contains(MECHANIC)? {
        return tuple(py, &[]);
    }
    if !matches(schema, &target(py)?)? {
        return Err(invalid(
            "The X-and-mana target set changed its printed selection domain",
        ));
    }
    typed_effect(py, &effects.get_item(0)?)?;
    cap_tuple(py)
}

fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let handler = "quorune.semantic_runtime.fixed_target_set_handlers";
    let args = fields!(py,"operation"=>OP,"replacements"=>true,
        "additional_fields"=>("schema_version","battlefield_controller","battlefield_tapped",MARK));
    let fixed = call(
        py,
        handler,
        "_fixed_target_fields",
        (effect, context),
        Some(&args),
    )?;
    let (threshold, power, toughness, x) = read_shape(&get(effect, MARK)?)?;
    let source = context.getattr("source")?;
    if source.is_none()
        || !exact_integer(&x)
        || x.lt(0)?
        || !exact_int(&get(effect, "schema_version")?, VERSION)?
        || !get(effect, "announced_target_count")?.is(&PyBool::new(py, true))
        || !get(effect, "battlefield_tapped")?.is(&PyBool::new(py, false))
        || !get(effect, "battlefield_controller")?.eq("actor")?
        || call(py, "builtins", "len", (fixed.get_item(0)?,), None)?.gt(&x)?
    {
        return Err(invalid(
            "Animated reanimation lost its paid X and committed target context",
        ));
    }
    let source = call(
        py,
        MODEL,
        "ResolutionEffectSource",
        (),
        Some(&dict_copy(&source.call_method0("to_dict")?)?),
    )?;
    let actor = context.getattr("actor")?;
    let card_refs = fixed.get_item(0)?;
    context
        .getattr("query")?
        .call_method1("require_known_seat", (&actor,))?;
    let control = attr(
        py,
        "quorune.public_zone_moves",
        "PublicBattlefieldController",
    )?
    .getattr("ACTOR")?;
    let intent = call(
        py,
        OWNER,
        "AnnouncedGraveyardAnimationIntent",
        (),
        Some(&fields!(py,
        "actor"=>actor,"object_refs"=>&card_refs,"expected_zones"=>("graveyard",),"destination"=>"battlefield",
        "reason"=>fixed.get_item(2)?,"owned_only"=>true,"battlefield_tapped"=>false,
        "battlefield_controller"=>control,"replacement_selections"=>fixed.get_item(3)?,
        "source"=>source,"announced_x"=>x,"threshold"=>threshold,"power"=>power,"toughness"=>toughness)),
    )?;
    call(
        py,
        handler,
        "_target_set_plan",
        (OP, "generic.reanimate-target-set.v1", card_refs, intent),
        None,
    )
}

fn legal_graveyard_target(
    host: &Value<'_>,
    card: &Value<'_>,
    actor: &Value<'_>,
    x: &Value<'_>,
) -> PyResult<bool> {
    if !card.getattr("zone")?.eq("graveyard")?
        || !card.getattr("owner")?.eq(actor)?
        || !truth(&card.getattr("is_card_object")?)?
    {
        return Ok(false);
    }
    let facts = host.call_method1("_effective_card_data", (card,))?;
    let types = host.call_method1("_type_parts", (get(&facts, "type_line")?,))?;
    let card_types = types.get_item(0)?;
    if !(card_types.contains("artifact")?
        || (card_types.contains("enchantment")? && !types.get_item(1)?.contains("aura")?))
    {
        return Ok(false);
    }
    let legal = host.call_method1("_target_snapshot", (card.getattr("ref")?,))?;
    let value = get(&legal, "mana_value")?;
    Ok(!value.is_none() && value.le(x)?)
}

fn prepare_entry<'py>(
    host: &Value<'py>,
    intent: &Value<'py>,
    cards: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let invalid = || {
        native_error(
            py,
            "quorune.errors",
            "GameRuleError",
            "Animated reanimation lost its original exact stack, target or paid X",
        )
    };
    let state = host.getattr("state")?;
    let stack = state.getattr("stack")?;
    let current = stack.get_item(-1).map_err(|_| invalid())?;
    let ctx = current.getattr("context")?;
    let source = intent.getattr("source")?;
    let actor = intent.getattr("actor")?;
    let references = intent.getattr("object_refs")?;
    let x = intent.getattr("announced_x")?;
    let threshold = intent.getattr("threshold")?;
    let power = intent.getattr("power")?;
    let toughness = intent.getattr("toughness")?;
    let kind = current.getattr("kind")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (current.getattr("semantic_key")?,))?;
    let stored_x = current.getattr("x_value")?;
    let pristine = if stored_x.is_none() {
        x.eq(0)?
    } else {
        stored_x.eq(&x)?
    };
    if !current.getattr("ref")?.eq(source.getattr("stack_ref")?)?
        || !current.getattr("controller")?.eq(&actor)?
        || !pristine
        || (!kind.eq("spell")? && !kind.eq("spell_copy")?)
        || program.is_none()
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&ctx, "targets_revalidated")?.is(&PyBool::new(py, true))
    {
        return Err(invalid());
    }
    let effects = program.getattr("effects")?;
    let shape = if effects.len()? == 1 {
        typed_effect(py, &effects.get_item(0)?)?
    } else {
        return Err(invalid());
    };
    if !threshold.eq(shape.0)?
        || !power.eq(shape.1)?
        || !toughness.eq(shape.2)?
        || !matches(&program.getattr("target_schema")?, &target(py)?)?
    {
        return Err(invalid());
    }
    let mut final_refs = Vec::new();
    for ref_value in current.getattr("targets")?.try_iter()? {
        let reference = ref_value?;
        if !reference.is_none() {
            final_refs.push(reference);
        }
    }
    if !references.eq(tuple(py, &final_refs)?)? || cards.len()? != final_refs.len() {
        return Err(invalid());
    }
    let selected = get(&ctx, "target_snapshots")?;
    let faces = PyDict::new(py);
    let additions = PyDict::new(py);
    let animate = x.ge(&threshold)?;
    let addition = if animate {
        let args = fields!(py,"source"=>&source,"colors"=>tuple(py,&[])?,"creature_subtypes"=>tuple(py,&[])?,"prospective"=>true,
            "creature_base_stats"=>(power,toughness));
        call(
            py,
            "quorune.entry_results",
            "EntryCharacteristicAddition",
            (),
            Some(&args),
        )?
    } else {
        py.None().into_bound(py)
    };
    for (card, reference) in cards.try_iter()?.zip(final_refs) {
        let card = card?;
        let card_ref = card.getattr("ref")?;
        let id = card.getattr("object_id")?;
        let snapshot = selected.call_method1("get", (&reference,))?;
        if !card_ref.eq(reference)?
            || !map(&snapshot)?
            || !get(&snapshot, "object_id")?.eq(&id)?
            || !get(&snapshot, "zone_change_counter")?.eq(card.getattr("zone_change_counter")?)?
            || !legal_graveyard_target(host, &card, &actor, &x)?
        {
            return Err(invalid());
        }
        let record = host.call_method1("card_record", (&card,))?;
        if record.is_none() {
            return Err(invalid());
        }
        if record.getattr("layout")?.eq("modal_dfc")? {
            let front = get(&record.getattr("faces")?.get_item(0)?, "name")?;
            if front.is_none() {
                return Err(invalid());
            }
            faces.set_item(&id, front)?;
        }
        if animate {
            additions.set_item(id, &addition)?;
        }
    }
    let kwargs = PyDict::new(py);
    if !faces.is_empty() {
        kwargs.set_item("entry_faces", faces)?;
    }
    if !additions.is_empty() {
        kwargs.set_item("entry_characteristic_additions", additions)?;
    }
    Ok(kwargs.into_any())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct AnnouncedGraveyardAnimation;
#[pymethods]
impl AnnouncedGraveyardAnimation {
    #[staticmethod]
    fn validate_intent(value: &Value<'_>) -> PyResult<()> {
        let py = value.py();
        let x = value.getattr("announced_x")?;
        let threshold = value.getattr("threshold")?;
        let power = value.getattr("power")?;
        let toughness = value.getattr("toughness")?;
        let source = value.getattr("source")?;
        let controller = attr(
            py,
            "quorune.public_zone_moves",
            "PublicBattlefieldController",
        )?
        .getattr("ACTOR")?;
        if !source.is_instance(&attr(py, MODEL, "ResolutionEffectSource")?)?
            || ![&x, &threshold, &power, &toughness]
                .into_iter()
                .all(exact_integer)
            || x.lt(0)?
            || !threshold.ge(1)?
            || !threshold.le(20)?
            || !valid_value_pair(power.extract::<i64>()?, toughness.extract::<i64>()?)
            || call(
                py,
                "builtins",
                "len",
                (value.getattr("object_refs")?,),
                None,
            )?
            .gt(&x)?
            || !value.getattr("expected_zones")?.eq(("graveyard",))?
            || !value.getattr("destination")?.eq("battlefield")?
            || !truth(&value.getattr("owned_only")?)?
            || truth(&value.getattr("controlled_only")?)?
            || truth(&value.getattr("battlefield_tapped")?)?
            || !value.getattr("battlefield_controller")?.is(&controller)
            || !value.getattr("transition_kind")?.is(&attr(
                py,
                "quorune.zone_trigger_events",
                "ZoneTransitionKind",
            )?
            .getattr("ORDINARY")?)
            || truth(&value.getattr("entry_life_payment_refs")?)?
        {
            return Err(invalid(
                "The announced creature entry needs the original owned graveyard set and resolving source",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    pub(crate) fn marks(effect: &Value<'_>) -> PyResult<bool> {
        marks(effect)
    }
    #[staticmethod]
    pub(crate) fn marked_schema(schema: &Value<'_>) -> PyResult<bool> {
        marked_schema(schema)
    }
    #[staticmethod]
    pub(crate) fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
        target(py)
    }
    #[staticmethod]
    pub(crate) fn bind<'py>(schema: &Value<'py>, x: &Value<'py>) -> PyResult<Value<'py>> {
        bind(schema, x)
    }
    #[staticmethod]
    fn effect(py: Python<'_>, threshold: i64, power: i64, toughness: i64) -> PyResult<Value<'_>> {
        emitted(py, threshold, power, toughness)
    }
    #[staticmethod]
    pub(crate) fn capabilities(py: Python<'_>) -> PyResult<Value<'_>> {
        cap_tuple(py)
    }
    #[staticmethod]
    pub(crate) fn node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        node(effects, schema, mechanics)
    }
    #[staticmethod]
    pub(crate) fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        lower(effect, context)
    }
    #[staticmethod]
    fn entry<'py>(
        host: &Value<'py>,
        intent: &Value<'py>,
        cards: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        prepare_entry(host, intent, cards)
    }
}
