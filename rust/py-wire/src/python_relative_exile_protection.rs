//! Exile one source-relative larger creature and use its last battlefield colors.
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PySet, PyString};

const CAP: &str = "zone.exile.greater_source_power_legendary_color_protection";
const MECHANIC: &str = "greater-source-power-exile-color-protection";
const FIELD: &str = "relative_exile_color_protection";
const RECEIPT: &str = "relative_exile_original_colors";
const TEMPLATE: &str = "source-entry-greater-power-exile-color-protection-v1";
fn fail(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn frozen<'py>(v: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        v.py(),
        "quorune.replacement.immutable",
        "FrozenMap",
        (v,),
        None,
    )
}
fn same(a: &Value<'_>, b: &Value<'_>) -> PyResult<bool> {
    if !map(a)? || !map(b)? {
        return Ok(false);
    }
    Ok(frozen(a)?.eq(frozen(b)?)?)
}
fn schema(py: Python<'_>) -> PyResult<Value<'_>> {
    Ok(fields!(py,"zones"=>vec!["battlefield"],"categories"=>vec!["permanent"],"types_any"=>vec!["creature"],
        "count"=>1,"controller_relation"=>"opponent","predicate"=>"power_greater_than_source").into_any())
}
fn effects(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(py,&[fields!(py,"op"=>"linked_exile_return","schema_version"=>1,
        "relative_exile_color_protection"=>"exile","card"=>"$target.0").into_any(),
        fields!(py,"op"=>"modify_all_matching_permanents_until_end_of_turn","schema_version"=>1,
        "relative_exile_color_protection"=>"protect").into_any()])
}
fn caps(py: Python<'_>) -> PyResult<Value<'_>> {
    tuple(
        py,
        &[
            string(py, CAP),
            string(py, "target.revalidate_resolution"),
            string(py, "zone.linked_exile_return.fixed"),
            string(py, "zone.change.destination_replacement"),
            string(py, "trigger.event.normalized_zone_change"),
            string(py, "trigger.placement.apnap"),
            string(
                py,
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            ),
            string(py, "protection.typed.debt"),
        ],
    )
}
fn source_entry(event: &Value<'_>, condition: &Value<'_>) -> PyResult<bool> {
    let py = event.py();
    let source = fields!(py,"field"=>"card","op"=>"eq","value"=>"$source.ref");
    let identity =
        fields!(py,"field"=>"card_object_identity","op"=>"eq","value"=>"$source.logical_object_id");
    let matches = !condition.is_none()
        && (same(condition, source.as_any())? || same(condition, identity.as_any())?);
    Ok(
        (event.eq("permanent.enter.self")? && (condition.is_none() || matches))
            || (event.eq("permanent.enter")? && matches),
    )
}
fn compiled<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let normalized = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method1("replace", ("’", "'"))?
        .call_method0("casefold")?;
    if !normalized.eq("exile target creature an opponent controls with greater power. legendary creatures you control gain protection from each of that creature's colors until end of turn.")?
        || !binding.getattr("body")?.eq(body)? || !binding.getattr("active_zone")?.eq("battlefield")?
        || !source_entry(&binding.getattr("event")?.getattr("value")?, &binding.getattr("event_condition")?)? {
        return Ok(py.None().into_bound(py));
    }
    let result = tuple(
        py,
        &[
            string(py, TEMPLATE),
            effects(py)?,
            schema(py)?,
            tuple(
                py,
                &[
                    string(py, MECHANIC),
                    string(py, "cr-115-targets"),
                    string(py, "protection"),
                ],
            )?,
        ],
    )?;
    tuple(py, &[result, PyBool::new(py, true).as_any().clone()])
}
fn compiled_entry<'py>(body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let normalized = string(py, " ")
        .call_method1("join", (body.call_method0("split")?,))?
        .call_method1("replace", ("’", "'"))?
        .call_method0("casefold")?;
    if !normalized.eq("exile target creature an opponent controls with greater power. legendary creatures you control gain protection from each of that creature's colors until end of turn.")? {
        return Ok(py.None().into_bound(py));
    }
    tuple(
        py,
        &[
            string(py, TEMPLATE),
            effects(py)?,
            schema(py)?,
            tuple(
                py,
                &[
                    string(py, MECHANIC),
                    string(py, "cr-115-targets"),
                    string(py, "protection"),
                ],
            )?,
            py.None().into_bound(py),
        ],
    )
}
fn node<'py>(
    effects_in: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects_in.py();
    if !mechanics.contains(MECHANIC)? || !same(target, &schema(py)?)? || effects_in.len()? != 2 {
        return tuple(py, &[]);
    }
    let expected = effects(py)?;
    for index in 0..2 {
        let actual = effects_in.get_item(index)?;
        if !exact_int(&get(&actual, "schema_version")?, 1)?
            || !same(&actual, &expected.get_item(index)?)?
        {
            return tuple(py, &[]);
        }
    }
    caps(py)
}
fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let found = program.getattr("effects")?;
    let mut marked = false;
    for row in found.try_iter()? {
        let row = row?;
        if map(&row)? && row.contains(FIELD)? {
            marked = true;
        }
    }
    if !marked && !program.getattr("capability_dependencies")?.contains(CAP)? {
        return tuple(py, &[]);
    }
    let owned = node(
        &found,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
    )?;
    if !truth(&owned)?
        || !source_entry(
            &program.getattr("event")?,
            &program.getattr("event_condition")?,
        )?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("handlers")?.len()? != 0
        || !program.getattr("trigger_limit")?.is_none()
        || !program
            .getattr("coverage")?
            .contains("current_ability_fragment_required")?
    {
        return Err(fail(
            "The exile and protection require their complete original source entry",
        ));
    }
    Ok(owned)
}
fn frame<'py>(host: &Value<'py>, actor: &Value<'py>, stack: &Value<'py>) -> PyResult<Value<'py>> {
    let item = host.getattr("state")?.getattr("stack")?.get_item(-1)?;
    let ctx = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if !item.getattr("ref")?.eq(stack)?
        || !item.getattr("controller")?.eq(actor)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(host.py(), true))
        || !(kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?)
        || program.is_none()
        || !truth(&runtime(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        return Err(fail("Exile protection lost its original resolving trigger"));
    }
    Ok(item)
}
fn validate_exile(effect: &Value<'_>) -> PyResult<()> {
    if !map(effect)?
        || !get(effect, "op")?.eq("linked_exile_return")?
        || !exact_int(&get(effect, "schema_version")?, 1)?
        || !get(effect, FIELD)?.eq("exile")?
        || !get(effect, "card")?
            .get_type()
            .is(&effect.py().get_type::<PyString>())
        || !truth(&get(effect, "card")?)?
        || get(effect, "card")?
            .call_method1("startswith", ("$",))?
            .is_truthy()?
    {
        return Err(fail("Exile protection needs its exact bound target"));
    }
    let material = dict_copy(effect)?;
    for field in ["_runtime_source", "_replacement_selections", "reason"] {
        if material.contains(field)? {
            material.del_item(field)?;
        }
    }
    if !exact_fields(material.as_any(), &["op", "schema_version", FIELD, "card"])? {
        return Err(fail("Exile protection has unknown bound fields"));
    }
    Ok(())
}
fn bind<'py>(host: &Value<'py>, item: &Value<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let py = raw.py();
    if !map(raw)? || !raw.contains(FIELD)? {
        return Ok(raw.clone());
    }
    let original = effects(py)?;
    let phase = get(raw, FIELD)?;
    if phase.eq("exile")? {
        if !same(raw, &original.get_item(0)?)? {
            return Err(fail("The original exile instruction changed"));
        }
        let target = call(
            py,
            "quorune.semantic_runtime.values",
            "resolve_semantic_value",
            (host, get(raw, "card")?, item),
            None,
        )?;
        if target.is_none() {
            return Ok(py.None().into_bound(py));
        }
        let result = py.import("builtins")?.getattr("dict")?.call1((raw,))?;
        result.set_item("card", target)?;
        return Ok(result);
    }
    if !phase.eq("protect")? || !same(raw, &original.get_item(1)?)? {
        return Err(fail("The original color protection instruction changed"));
    }
    frame(host, &item.getattr("controller")?, &item.getattr("ref")?)?;
    let receipt = read_receipt(item)?;
    let colors = get(&receipt, "colors")?;
    if !sequence(&colors) {
        return Err(fail("Exile colors are malformed"));
    }
    if !truth(&colors)? {
        return Ok(py.None().into_bound(py));
    }
    Ok(fields!(py,"op"=>"modify_all_matching_permanents_until_end_of_turn","schema_version"=>1,
        "relative_exile_color_protection"=>"bound_protect","colors"=>colors,"target_identity"=>get(&receipt,"target_identity")?,
        "stack"=>item.getattr("ref")?,"keywords"=>Vec::<String>::new()).into_any())
}
fn read_receipt<'py>(item: &Value<'py>) -> PyResult<Value<'py>> {
    let py = item.py();
    let ctx = item.getattr("context")?;
    let receipt = get(&ctx, RECEIPT)?;
    if !map(&receipt)?
        || !exact_fields(
            &receipt,
            &[
                "schema_version",
                "stack",
                "target_ref",
                "target_identity",
                "colors",
            ],
        )?
        || !exact_int(&get(&receipt, "schema_version")?, 1)?
        || !get(&receipt, "stack")?.eq(item.getattr("ref")?)?
        || !item
            .getattr("targets")?
            .contains(get(&receipt, "target_ref")?)?
    {
        return Err(fail("Exile color receipt is unavailable"));
    }
    for field in ["target_ref", "target_identity"] {
        let value = get(&receipt, field)?;
        if !value.get_type().is(&py.get_type::<PyString>()) || !truth(&value)? {
            return Err(fail("Exile color receipt lost its target identity"));
        }
    }
    let colors = get(&receipt, "colors")?;
    if !sequence(&colors) {
        return Err(fail("Exile colors are malformed"));
    }
    let mut prior = 0usize;
    for value in colors.try_iter()? {
        let value = value?;
        if !value.get_type().is(&py.get_type::<PyString>()) {
            return Err(fail("Exile colors are malformed"));
        }
        let color = value.extract::<String>()?;
        let index = ["W", "U", "B", "R", "G"]
            .iter()
            .position(|candidate| *candidate == color)
            .ok_or_else(|| fail("Exile colors are malformed"))?
            + 1;
        if index <= prior {
            return Err(fail("Exile colors must be unique and canonical"));
        }
        prior = index;
    }
    Ok(receipt)
}
fn apply_exile<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    actor: &Value<'py>,
    reason: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    validate_exile(effect)?;
    let runtime = get(effect, "_runtime_source")?;
    if !map(&runtime)? {
        return Err(fail("Exile protection needs its source frame"));
    }
    let item = frame(host, actor, &get(&runtime, "stack_ref")?)?;
    let ctx = item.getattr("context")?;
    let target_ref = get(effect, "card")?;
    let snapshot = get(
        &get(&ctx, "target_snapshots")?,
        &target_ref.extract::<String>()?,
    )?;
    if !get(&ctx, "targets_revalidated")?.is(&PyBool::new(py, true))
        || ctx.contains(RECEIPT)?
        || !item.getattr("targets")?.contains(&target_ref)?
        || !map(&snapshot)?
        || !truth(&call(
            py,
            "quorune.selection.target_query",
            "target_identity_matches_snapshot",
            (host, &target_ref, &snapshot),
            None,
        )?)?
    {
        return Err(fail("Exile protection lost its original legal target"));
    }
    let target = host.call_method(
        "_resolve_object",
        (actor, &target_ref),
        Some(&fields!(py,"zones"=>vec!["battlefield"])),
    )?;
    let identity = target.getattr("logical_object_id")?;
    let characteristics = host.call_method1("_effective_card_data", (&target,))?;
    let raw_colors = get(&characteristics, "colors")?;
    if !sequence(&raw_colors) {
        return Err(fail("Exile target colors are unavailable"));
    }
    let set = PySet::empty(py)?;
    for value in raw_colors.try_iter()? {
        let value = value?;
        if value.eq("C")? {
            continue;
        }
        if !value.get_type().is(&py.get_type::<PyString>())
            || !["W", "U", "B", "R", "G"].contains(&value.extract::<String>()?.as_str())
            || set.contains(&value)?
        {
            return Err(fail("Exile target colors are malformed"));
        }
        set.add(value)?;
    }
    let mut colors = Vec::new();
    for color in ["W", "U", "B", "R", "G"] {
        if set.contains(color)? {
            colors.push(string(py, color));
        }
    }
    let owner = attr(py, "quorune.zone_transitions", "ZoneTransitionOwner")?.call1((host,))?;
    let transitions = tuple(
        py,
        &[tuple(
            py,
            &[target.getattr("object_id")?, string(py, "exile")],
        )?],
    )?;
    let selections = get(effect, "_replacement_selections")?;
    let selections = if selections.is_none() {
        tuple(py, &[])?
    } else {
        selections
    };
    let moved = owner.call_method(
        "move_cards_simultaneously",
        (transitions,),
        Some(&fields!(py,"reason"=>reason,"replacement_selections"=>selections)),
    )?;
    let receipt = fields!(py,"schema_version"=>1,"stack"=>item.getattr("ref")?,"target_ref"=>target_ref,
        "target_identity"=>identity,"colors"=>tuple(py,&colors)?);
    ctx.set_item(RECEIPT, receipt)?;
    let mut refs = Vec::new();
    for value in moved.try_iter()? {
        let card = value?;
        if card.getattr("zone")?.eq("exile")? {
            refs.push(card.getattr("ref")?);
        }
    }
    tuple(py, &refs)
}
fn apply_protect<'py>(
    host: &Value<'py>,
    effect: &Value<'py>,
    actor: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !map(effect)?
        || !get(effect, "op")?.eq("modify_all_matching_permanents_until_end_of_turn")?
        || !exact_int(&get(effect, "schema_version")?, 1)?
        || !get(effect, FIELD)?.eq("bound_protect")?
    {
        return Err(fail("Color protection needs its original bound follow-up"));
    }
    let material = dict_copy(effect)?;
    for field in ["_runtime_source", "reason"] {
        if material.contains(field)? {
            material.del_item(field)?;
        }
    }
    if !exact_fields(
        material.as_any(),
        &[
            "op",
            "schema_version",
            FIELD,
            "colors",
            "target_identity",
            "stack",
            "keywords",
        ],
    )? || !sequence(&get(effect, "keywords")?)
        || truth(&get(effect, "keywords")?)?
    {
        return Err(fail("Color protection has unknown bound fields"));
    }
    let item = frame(host, actor, &get(effect, "stack")?)?;
    let receipt = read_receipt(&item)?;
    if host
        .getattr("state")?
        .getattr("continuous_effects")?
        .is_none()
    {
        return Err(fail(
            "Color protection requires the typed continuous-effect journal",
        ));
    }
    let runtime = get(effect, "_runtime_source")?;
    if !map(&runtime)?
        || !get(&runtime, "stack_ref")?.eq(item.getattr("ref")?)?
        || !tuple(py, &values(&get(effect, "colors")?)?)?
            .eq(tuple(py, &values(&get(&receipt, "colors")?)?)?)?
        || !get(effect, "target_identity")?.eq(get(&receipt, "target_identity")?)?
    {
        return Err(fail(
            "Color protection differs from the original exile receipt",
        ));
    }
    let query = call(
        py,
        "quorune.object_predicate",
        "ObjectQuerySpec",
        (),
        Some(&fields!(py,"zones"=>("battlefield",),
        "controller"=>actor,"types_all"=>("creature",),"supertypes_all"=>("legendary",))),
    )?;
    let affected = call(
        py,
        "quorune.continuous_effect_state",
        "matching_battlefield_objects",
        (host, query),
        None,
    )?;
    if !truth(&affected)? {
        return Ok(affected);
    }
    let color_kind =
        attr(py, "quorune.ability_fragments", "ProtectionQualityKind")?.getattr("COLOR")?;
    let spec_cls = attr(py, "quorune.ability_fragments", "ProtectionSpec")?;
    let mut fragments = Vec::new();
    for color in get(&receipt, "colors")?.try_iter()? {
        let spec = spec_cls.call1((&color_kind, color?))?;
        fragments.push(call(
            py,
            "quorune.ability_fragments",
            "ability_fragment_to_dict",
            (spec,),
            None,
        )?);
    }
    let kwargs = fields!(py,"actor"=>actor,"power_delta"=>0,"toughness_delta"=>0,"fragments"=>tuple(py,&fragments)?);
    call(
        py,
        "quorune.effect_runtime.zones_and_attachments",
        "_commit_temporary_stat_set",
        (host, effect, affected),
        Some(&kwargs),
    )
}
#[pyclass(frozen)]
pub struct RelativeExileProtection;
#[pymethods]
impl RelativeExileProtection {
    #[staticmethod]
    fn compile<'py>(
        binding: &Bound<'py, PyAny>,
        body: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        compiled(binding, body)
    }
    #[staticmethod]
    fn compile_entry<'py>(body: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        compiled_entry(body)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Bound<'py, PyAny>,
        target: &Bound<'py, PyAny>,
        mechanics: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        node(effects, target, mechanics)
    }
    #[staticmethod]
    fn runtime<'py>(program: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        runtime(program)
    }
    #[staticmethod]
    fn bind<'py>(
        host: &Bound<'py, PyAny>,
        item: &Bound<'py, PyAny>,
        raw: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        bind(host, item, raw)
    }
    #[staticmethod]
    fn validate_exile(effect: &Bound<'_, PyAny>) -> PyResult<()> {
        validate_exile(effect)
    }
    #[staticmethod]
    fn apply_exile<'py>(
        host: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
        reason: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        apply_exile(host, effect, actor, reason)
    }
    #[staticmethod]
    fn apply_protect<'py>(
        host: &Bound<'py, PyAny>,
        effect: &Bound<'py, PyAny>,
        actor: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        apply_protect(host, effect, actor)
    }
}
