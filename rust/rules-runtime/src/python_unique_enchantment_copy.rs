//! Current same-name targeting and the authenticated aftercare of an actual Aura copy.

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySet};

const FIELD: &str = "committed_aura_copy_untap_scry";
const TARGET_FIELD: &str = "unique_controlled_rules_name";
const CAPABILITY: &str = "token.creation.unique_enchantment_copy_aura_followup";
const MECHANIC: &str = "unique-enchantment-copy-aura-followup";
const OWNER: &str = "quorune.rules.unique_enchantment_copy";
const COMPILER: &str = "quorune.fixed_token_production";
const TEMPLATE: &str = "unique-controlled-enchantment-copy-aura-followup-v1";

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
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

fn base_schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let result = call(
        py,
        "quorune.compiler.direct_target",
        "permanent_target_schema",
        (),
        Some(&fields!(py,"types_any"=>("enchantment",))),
    )?;
    result.set_item("controller_relation", "you")?;
    Ok(result)
}
fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
    let result = base_schema(py)?;
    result.set_item(TARGET_FIELD, true)?;
    Ok(result)
}
fn effect(py: Python<'_>, count: i64) -> PyResult<Value<'_>> {
    if !(1..=4).contains(&count) {
        return Err(invalid("Aura copy aftercare needs a fixed scry amount"));
    }
    let owner = "quorune.token_copy_recipes";
    let exception = call(
        py,
        owner,
        "TokenCopyExceptionSpec",
        (),
        Some(&fields!(py,"remove_legendary"=>true)),
    )?;
    let recipe = call(
        py,
        owner,
        "TokenCopyRecipeSpec",
        ("target",),
        Some(&fields!(py,"exception"=>exception)),
    )?;
    let rules = fields!(py,"schema_version"=>1,"count"=>count);
    let result = fields!(py,"op"=>"create_token","controller"=>"$controller","quantity"=>1,"copy_spec"=>recipe.call_method0("to_dict")?);
    result.set_item(FIELD, rules)?;
    Ok(result.into_any())
}
fn marks(raw: &Value<'_>) -> PyResult<bool> {
    Ok(map(raw)? && raw.contains(FIELD)?)
}
fn move_rules(raw: &Value<'_>) -> PyResult<i64> {
    let payload = get(raw, FIELD)?;
    let count = get(&payload, "count")?;
    if !map(&payload)?
        || !exact_fields(&payload, &["schema_version", "count"])?
        || !exact_int(&get(&payload, "schema_version")?, 1)?
        || !count
            .get_type()
            .is(&count.py().get_type::<pyo3::types::PyInt>())
    {
        return Err(invalid(
            "The copied Aura follow-up lost its version-one result",
        ));
    }
    let number = count.extract::<i64>()?;
    if !(1..=4).contains(&number) {
        return Err(invalid("Aura copy aftercare needs a fixed scry amount"));
    }
    Ok(number)
}

fn node<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1 || !mechanics.contains(MECHANIC)? || !thaw(target)?.eq(schema(py)?)? {
        return tuple(py, &[]);
    }
    let raw = effects.get_item(0)?;
    let Ok(amount) = move_rules(&raw) else {
        return tuple(py, &[]);
    };
    if !thaw(&raw)?.eq(effect(py, amount)?)? || !exact_int(&get(&raw, "quantity")?, 1)? {
        return tuple(py, &[]);
    }
    let base = dict_copy(&raw)?;
    base.del_item(FIELD)?;
    let normal =
        fields!(py,"effects"=>(base,),"target_schema"=>base_schema(py)?,"mechanic_ids"=>mechanics);
    let module = "quorune.rules.token_creation_capability_shapes";
    let mut caps = values(&call(
        py,
        module,
        "fixed_token_creation_node_capabilities",
        (),
        Some(&normal),
    )?)?;
    if caps.is_empty() {
        return tuple(py, &[]);
    }
    caps.extend(
        [
            CAPABILITY,
            "permanent.untap.effect",
            "library.scry.fixed_controller",
        ]
        .into_iter()
        .map(|cap| string(py, cap)),
    );
    tuple(py, &caps)
}

fn compiled<'py>(
    text: &Value<'py>,
    name: &Value<'py>,
    source_is_permanent: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = text.py();
    if !source_is_permanent.is(&PyBool::new(py, true)) {
        return Ok(none(py));
    }
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let pattern = concat!(
        r"Choose target enchantment you control that doesn['’]t have the same name as another permanent you control[.] ",
        r"Create a token that['’]s a copy of it, except it(?: isn['’]t|['’]s not) legendary[.] If the token is an Aura, untap ",
        r"(?P<source>[^.]+?), then scry (?P<count>[1-4])[.](?: Activate only as a sorcery[.])?"
    );
    let matched = regex.call_method1("fullmatch", (pattern, text, regex.getattr("I")?))?;
    if matched.is_none() {
        return Ok(none(py));
    }
    let source = call(
        py,
        "quorune.rules.source_references",
        "SourceReferenceSpec",
        (name,),
        None,
    )?;
    if !truth(&source.call_method1("matches", (matched.get_item("source")?,))?)? {
        return Ok(none(py));
    }
    let amount = matched
        .get_item("count")?
        .extract::<String>()?
        .parse::<i64>()
        .map_err(|_| invalid("Invalid fixed scry amount"))?;
    let mechanics = tuple(
        py,
        &[
            string(py, MECHANIC),
            string(py, "cr-115-targets"),
            string(py, "cr-111-tokens"),
            string(py, "fixed-token-copy"),
            string(py, "cr-707-copying-objects"),
            attr(
                py,
                "quorune.fixed_token_production",
                "FIXED_TOKEN_PRODUCTION_MECHANIC_ID",
            )?,
        ],
    )?;
    call(
        py,
        COMPILER,
        "FixedTokenCreationTemplate",
        (),
        Some(&fields!(py,"template_id"=>TEMPLATE,
        "effect"=>effect(py,amount)?,"target_schema"=>schema(py)?,"mechanics"=>mechanics)),
    )
}

fn active_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let caps = program.getattr("capability_dependencies")?;
    let target = program.getattr("target_schema")?;
    let mut matched = false;
    let owner = "quorune.rules.effect_shape_walkers";
    for leaf in call(
        py,
        owner,
        "nested_effects",
        ((&effects, program.getattr("handlers")?),),
        None,
    )?
    .try_iter()?
    {
        matched |= marks(&leaf?)?;
    }
    if !matched
        && !caps.contains(CAPABILITY)?
        && !(map(&target)? && target.contains(TARGET_FIELD)?)
    {
        return tuple(py, &[]);
    }
    let required = node(&effects, &target, &program.getattr("coverage")?)?;
    let cost = program.getattr("cost_schema")?;
    if !truth(&required)?
        || !program.getattr("event")?.eq("activate")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("event_condition")?.is_none()
        || !map(&cost)?
        || !get(&cost, "text")?.eq("{2}, {T}")?
        || !get(&cost, "tap_source")?.is(&PyBool::new(py, true))
        || !exact_int(&get(&get(&cost, "mana")?, "GENERIC")?, 2)?
    {
        return Err(invalid(
            "Unique enchantment copying requires the original paid sorcery activation",
        ));
    }
    let handlers = program.getattr("handlers")?;
    let act = "quorune.semantic_runtime.activated_abilities";
    let installed = call(
        py,
        act,
        "activated_abilities_from_descriptors",
        (handlers,),
        None,
    )?;
    if installed.len()? != 1 {
        return Err(invalid(
            "Unique enchantment copying needs one original activation descriptor",
        ));
    }
    let ability = installed.get_item(0)?;
    if !ability.getattr("sorcery_speed")?.is(&PyBool::new(py, true))
        || !ability.getattr("zones")?.eq(("battlefield",))?
        || !ability
            .getattr("builtin_semantic_key")?
            .eq(program.getattr("key")?)?
    {
        return Err(invalid(
            "Unique enchantment copying requires its original sorcery timing",
        ));
    }
    Ok(required)
}

fn unique_names(host: &Value<'_>, card: &Value<'_>, seat: &Value<'_>) -> PyResult<bool> {
    let py = host.py();
    if card.is_none()
        || !card.getattr("controller")?.eq(seat)?
        || !card.getattr("zone")?.eq("battlefield")?
        || truth(&card.getattr("phased_out")?)?
    {
        return Ok(false);
    }
    let id = card.getattr("object_id")?;
    let facts = host.call_method1("_public_object_query_result", (card,))?;
    let names = PySet::empty(py)?;
    for name in facts.getattr("public_rules_names")?.try_iter()? {
        names.add(name?.call_method0("casefold")?)?;
    }
    if names.is_empty() {
        return Ok(true);
    }
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    let player = state.getattr("players")?.get_item(seat)?;
    for other in player
        .getattr("zones")?
        .get_item("battlefield")?
        .try_iter()?
    {
        let other = other?;
        if other.eq(&id)? {
            continue;
        }
        let model = cards.get_item(other)?;
        if !model.getattr("controller")?.eq(seat)? || truth(&model.getattr("phased_out")?)? {
            continue;
        }
        for name in host
            .call_method1("_public_object_query_result", (&model,))?
            .getattr("public_rules_names")?
            .try_iter()?
        {
            if names.contains(name?.call_method0("casefold")?)? {
                return Ok(false);
            }
        }
    }
    Ok(true)
}

fn authorize<'py>(host: &Value<'py>, item: &Value<'py>, resolved: &Value<'py>) -> PyResult<i64> {
    let py = host.py();
    let failure = || {
        invalid(
            "Copied Aura aftercare requires its original activation and actual committed tokens",
        )
    };
    let ctx = item.getattr("context")?;
    let actor = item.getattr("controller")?;
    let kind = item.getattr("kind")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !truth(&active_program(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || !get(&ctx, "targets_revalidated")?.is(&PyBool::new(py, true))
        || (!kind.eq("activated_ability")? && !kind.eq("activated_ability_copy")?)
        || !get(resolved, "controller")?.eq(&actor)?
    {
        return Err(failure());
    }
    let amount = move_rules(resolved)?;
    let expected = program.getattr("effects")?.get_item(0)?;
    if !thaw(&get(resolved, "copy_spec")?)?.eq(thaw(&get(&expected, "copy_spec")?)?)?
        || move_rules(&expected)? != amount
        || !exact_int(&get(resolved, "quantity")?, 1)?
    {
        return Err(failure());
    }
    Ok(amount)
}

fn followup<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    resolved: &Value<'py>,
    created: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let amount = authorize(host, item, resolved)?;
    let actor = item.getattr("controller")?;
    let ctx = item.getattr("context")?;
    let failure = || {
        invalid(
            "Copied Aura aftercare requires its original activation and actual committed tokens",
        )
    };
    if !sequence(created) {
        return Err(failure());
    }
    let state = host.getattr("state")?;
    let cards = state.getattr("cards")?;
    let ids = PySet::empty(py)?;
    for reference in created.try_iter()? {
        ids.add(reference?)?;
    }
    if ids.len() != created.len()? {
        return Err(failure());
    }
    let mut saw = false;
    for token in cards.call_method0("values")?.try_iter()? {
        let token = token?;
        if !ids.contains(token.getattr("ref")?)? {
            continue;
        }
        if !token.getattr("zone")?.eq("battlefield")? || !truth(&token.getattr("is_token")?)? {
            continue;
        }
        let data = host.call_method1("_effective_card_data", (&token,))?;
        let types = host.call_method1("_type_parts", (get(&data, "type_line")?,))?;
        if types.get_item(0)?.contains("enchantment")? && types.get_item(1)?.contains("aura")? {
            saw = true;
        }
    }
    if !saw {
        return tuple(py, &[]);
    }
    let mut next = Vec::new();
    let physical = item.getattr("source_object_id")?;
    let source = cards.call_method1("get", (physical,))?;
    if !source.is_none()
        && source.getattr("zone")?.eq("battlefield")?
        && !truth(&source.getattr("phased_out")?)?
        && source
            .getattr("logical_object_id")?
            .eq(get(&ctx, "source_logical_object_id")?)?
    {
        next.push(fields!(py,"op"=>"untap","card"=>source.getattr("ref")?).into_any());
    }
    next.push(fields!(py,"op"=>"scry","player"=>actor,"count"=>amount).into_any());
    tuple(py, &next)
}

#[pyclass(module = "_quorune_rules_native")]
pub struct UniqueEnchantmentCopy;
#[pymethods]
impl UniqueEnchantmentCopy {
    #[staticmethod]
    fn compile<'py>(
        text: &Value<'py>,
        source_name: &Value<'py>,
        permanent: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        compiled(text, source_name, permanent)
    }
    #[staticmethod]
    fn marks(effect: &Value<'_>) -> PyResult<bool> {
        marks(effect)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        node(effects, target, mechanics)
    }
    #[staticmethod]
    fn dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        active_program(program)
    }
    #[staticmethod]
    fn unique(host: &Value<'_>, card: &Value<'_>, seat: &Value<'_>) -> PyResult<bool> {
        unique_names(host, card, seat)
    }
    #[staticmethod]
    fn authorize<'py>(host: &Value<'py>, item: &Value<'py>, effect: &Value<'py>) -> PyResult<()> {
        authorize(host, item, effect)?;
        Ok(())
    }
    #[staticmethod]
    fn followup<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
        created: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        followup(host, item, effect, created)
    }
}
