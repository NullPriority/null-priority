//! Closed copy recipe codecs and instruction binding on the existing host models.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList};

use crate::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};
use crate::python_token_copy_exceptions::{MODEL, boolean, error, flag, integer, set, word_array};

const ABILITIES: &str = "quorune.ability_fragments";
const GRAVEYARD: &str = "graveyard_target";
const ATTACHMENT: &str = "quorune.attachment_references";
const NORMAL_FIELDS: &[&str] = &[
    "schema_version",
    "origin",
    "exception",
    "cleanup",
    "temporary_keywords",
    "keyword_duration",
];
const OPTIONAL_CAPABILITY: &str = "token.copy.optional_controlled_set";

fn allowed(value: &Value<'_>, input: &[&str]) -> PyResult<bool> {
    for term in input {
        if value.eq(*term)? {
            return Ok(true);
        }
    }
    Ok(false)
}
fn same_fields(value: &Value<'_>, other: &Value<'_>) -> PyResult<bool> {
    let cls = attr(value.py(), "quorune.replacement.immutable", "FrozenMap")?;
    cls.call1((value,))?.eq(cls.call1((other,))?)
}
fn to_list<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    Ok(PyList::new(value.py(), values(value)?)?.into_any())
}
fn default_exception<'py>(
    py: Python<'py>,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    call(py, MODEL, "TokenCopyExceptionSpec", (), kwargs)
}
fn relation_scope(version: i64) -> bool {
    matches!(version, 3 | 7 | 10)
}
fn safe_version(owner: &Value<'_>) -> PyResult<i64> {
    owner.getattr("schema_version")?.extract()
}
fn maybe<'py>(value: &Value<'py>, key: &str, prop: &str) -> PyResult<Value<'py>> {
    let raw = get(value, key)?;
    if raw.is_none() {
        return Ok(raw);
    }
    attr(value.py(), prop, "GrantedTriggeredAbilitySpec")?.call_method1("from_dict", (raw,))
}

fn validate_recipe(owner: &Value<'_>) -> PyResult<()> {
    let py = owner.py();
    let version = owner.getattr("schema_version")?;
    if !integer(&version) || version.lt(1)? || version.gt(10)? {
        return Err(error(py, "Copy recipe version is unsupported"));
    }
    let version: i64 = version.extract()?;
    let creation = owner.getattr("creation_origin")?;
    let origin = owner.getattr("origin")?;
    let exception = owner.getattr("exception")?;
    let attachment = owner.getattr("attachment_kind")?;
    let temporary = owner.getattr("temporary_keywords")?;
    let cleanup = owner.getattr("cleanup")?;
    let duration = owner.getattr("keyword_duration")?;
    let standard = || default_exception(py, None);
    if (!creation.is_none() && (version != 2 || !creation.eq("embalm")?))
        || (version == 2 && creation.is_none())
    {
        return Err(error(py, "Versioned copy creation origin is closed"));
    }
    let attached = origin.eq("source_attachment")?;
    if relation_scope(version) != attached {
        return Err(error(
            py,
            "Source attachment requires an explicit attachment recipe",
        ));
    }
    if version == 7 {
        let exact = default_exception(py, Some(&fields!(py,"remove_legendary"=>true)))?;
        if !attachment.eq("equipped")?
            || !cleanup.eq("none")?
            || !exception.eq(exact)?
            || !tuple(py, &values(&temporary)?)?.eq(("Haste",))?
            || !duration.eq("zone_object")?
        {
            return Err(error(
                py,
                "Equipped copy requires its exact nonlegendary recipe and separate haste",
            ));
        }
    } else if attached {
        if !attachment.eq("enchanted")?
            || !cleanup.eq("none")?
            || truth(&temporary)?
            || !duration.eq("zone_object")?
            || (version == 10 && !exception.eq(standard()?)?)
        {
            return Err(error(
                py,
                "Enchanted copy recipe has one closed intrinsic lifecycle",
            ));
        }
    } else if !attachment.is_none() {
        return Err(error(
            py,
            "Historical copy recipes cannot carry an attachment relation",
        ));
    }
    if !allowed(
        &origin,
        &[
            "source",
            "target",
            "event_object",
            "source_attachment",
            "event_spell",
            "cast_target",
            GRAVEYARD,
        ],
    )? || !exception.is_instance(&attr(py, MODEL, "TokenCopyExceptionSpec")?)?
    {
        return Err(error(
            py,
            "Copy reference origin or exception is unsupported",
        ));
    }
    let exception_version = safe_version(&exception)?;
    if matches!(exception_version, 4 | 5 | 6 | 8 | 9) {
        return Err(error(py, "These copy values require the entry copy owner"));
    }
    if exception_version == 7 {
        return Err(error(
            py,
            "Signed copy values require a committed copy outcome",
        ));
    }
    if exception_version == 10 {
        let shared = version == 1
            && !truth(&temporary)?
            && duration.eq("zone_object")?
            && exception.getattr("add_subtypes")?.len()? == 1
            && exception.getattr("add_colors")?.len()? == 1
            && !exception.getattr("power")?.is_none()
            && exception.getattr("creature_subtypes")?.is_none()
            && !flag(&exception, "add_ability_fragments")?;
        let targeted = origin.eq("target")?
            && cleanup.eq("sacrifice_next_end_step")?
            && exception.getattr("add_card_types")?.eq(("creature",))?
            && exception.getattr("add_keywords")?.eq(("Flying", "Haste"))?
            && !flag(&exception, "remove_legendary")?;
        let departed = origin.eq("event_object")?
            && cleanup.eq("none")?
            && !flag(&exception, "add_card_types")?
            && !flag(&exception, "add_keywords")?
            && flag(&exception, "remove_legendary")?;
        if !shared || (!targeted && !departed) {
            return Err(error(
                py,
                "Additive color copying requires its exact targeted or sealed departure recipe",
            ));
        }
    }
    let cast = if origin.eq("event_spell")? {
        Some(4)
    } else if origin.eq("cast_target")? {
        Some(5)
    } else {
        None
    };
    if cast.is_some() || matches!(version, 4 | 5) {
        if Some(version) != cast {
            return Err(error(
                py,
                "Cast copy references require their own recipe version",
            ));
        }
        let exact = default_exception(py, Some(&fields!(py,"remove_legendary"=>true)))?;
        if !exception.eq(exact)?
            || !cleanup.eq("none")?
            || truth(&temporary)?
            || !duration.eq("zone_object")?
        {
            return Err(error(
                py,
                "Cast copy represents direct nonlegendary token creation",
            ));
        }
    }
    if !allowed(
        &cleanup,
        &["none", "sacrifice_next_end_step", "exile_next_end_step"],
    )? {
        return Err(error(
            py,
            "Copy cleanup is outside the represented lifecycle",
        ));
    }
    if !allowed(&duration, &["zone_object", "until_end_of_turn"])? {
        return Err(error(py, "Copy keyword duration is unsupported"));
    }
    let temporary = word_array(
        &temporary,
        &attr(
            py,
            "quorune.keyword_abilities",
            "FIXED_CHARACTERISTIC_KEYWORDS",
        )?,
        "temporary_keywords",
    )?;
    set(owner, "temporary_keywords", &temporary)?;
    let grave = origin.eq(GRAVEYARD)?;
    if (version == 6) != grave {
        return Err(error(
            py,
            "Graveyard copy references require their own recipe version",
        ));
    }
    if grave {
        let exact = default_exception(py, Some(&fields!(py,"add_card_types"=>("artifact",))))?;
        if !exception.eq(exact)?
            || !cleanup.eq("sacrifice_next_end_step")?
            || !temporary.eq(("Haste",))?
            || !duration.eq("zone_object")?
        {
            return Err(error(
                py,
                "Graveyard token copy requires artifact, granted haste and next-end sacrifice",
            ));
        }
    }
    let grant = owner.getattr("post_entry_grant")?;
    if version == 8 {
        let valid = || -> PyResult<bool> {
            if !origin.eq("target")?
                || !exception.eq(standard()?)?
                || !cleanup.eq("sacrifice_next_end_step")?
                || !temporary.eq(("Haste",))?
                || !duration.eq("zone_object")?
                || !grant.is_instance(&attr(py, ABILITIES, "GrantedTriggeredAbilitySpec")?)?
                || !grant.getattr("schema_version")?.eq(1)?
                || !grant.getattr("event")?.eq("permanent.graveyard.self")?
            {
                return Ok(false);
            }
            let id = grant.getattr("ability_id")?;
            Ok(id.contains(":token:")?
                && truth(
                    &grant
                        .getattr("semantic_key")?
                        .call_method1("endswith", (format!(":{}", id.str()?),))?,
                )?)
        };
        if !valid()? {
            return Err(error(
                py,
                "Post-entry copy grants require the closed target and death-trigger lifecycle",
            ));
        }
    } else if !grant.is_none() {
        return Err(error(
            py,
            "Post-entry grant data requires its own recipe version",
        ));
    }
    if version == 9 {
        let subtype = exception.getattr("add_subtypes")?;
        let name = exception.getattr("name")?;
        let types = exception.getattr("add_card_types")?;
        let power = exception.getattr("power")?;
        let expected = fields!(py,"schema_version"=>3,"name"=>&name,"power"=>&power,"toughness"=>exception.getattr("toughness")?,
            "add_card_types"=>&types,"add_subtypes"=>&subtype);
        if !origin.eq("target")?
            || !cleanup.eq("sacrifice_next_end_step")?
            || !temporary.eq(("Haste",))?
            || !duration.eq("until_end_of_turn")?
            || !truth(&name)?
            || power.is_none()
            || !types.eq(("artifact", "creature"))?
            || subtype.len()? != 1
            || !attr(py, "quorune.creature_subtypes", "CREATURE_SUBTYPES")?
                .contains(subtype.get_item(0)?)?
            || !exception.eq(default_exception(py, Some(&expected))?)?
        {
            return Err(error(
                py,
                "Named additive copy requires its fixed copy values and source-bound lifecycle",
            ));
        }
    }
    Ok(())
}

fn recipe_attachment<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    let py = owner.py();
    if !relation_scope(safe_version(owner)?) {
        return Err(error(
            py,
            "Only an attachment copy recipe carries an attachment reference",
        ));
    }
    let relation = if owner.getattr("attachment_kind")?.eq("equipped")? {
        "EQUIPPED"
    } else {
        "ENCHANTED"
    };
    let kind = attr(py, ATTACHMENT, "AttachmentReferenceKind")?.getattr(relation)?;
    call(
        py,
        ATTACHMENT,
        "AttachmentReferenceSpec",
        (kind, owner.getattr("attachment_type")?),
        Some(&fields!(py,"schema_version"=>2)),
    )?
    .call_method0("to_dict")
}

fn recipe_to_dict<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    let py = owner.py();
    let version = safe_version(owner)?;
    let value = fields!(py,"schema_version"=>version,"origin"=>owner.getattr("origin")?,
        "exception"=>owner.getattr("exception")?.call_method0("to_dict")?,"cleanup"=>owner.getattr("cleanup")?,
        "temporary_keywords"=>to_list(&owner.getattr("temporary_keywords")?)?,"keyword_duration"=>owner.getattr("keyword_duration")?);
    if version == 2 {
        value.set_item("creation_origin", owner.getattr("creation_origin")?)?;
    }
    if relation_scope(version) {
        value.set_item("attachment_kind", owner.getattr("attachment_kind")?)?;
        value.set_item("attachment_reference", recipe_attachment(owner)?)?;
    }
    let grant = owner.getattr("post_entry_grant")?;
    if !grant.is_none() {
        value.set_item("post_entry_grant", grant.call_method0("to_dict")?)?;
    }
    Ok(value.into_any())
}

fn recipe_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let message = "Copy recipes have a closed complete schema";
    if !map(value)? {
        return Err(error(py, message));
    }
    let version = get(value, "schema_version")?;
    let is_attachment = integer(&version) && version.extract::<i64>().is_ok_and(relation_scope);
    let mut needed = NORMAL_FIELDS.to_vec();
    if version.eq(2)? {
        needed.push("creation_origin");
    }
    if is_attachment {
        needed.extend(["attachment_kind", "attachment_reference"]);
    }
    if version.eq(8)? {
        needed.push("post_entry_grant");
    }
    if !exact_fields(value, &needed)? {
        return Err(error(py, message));
    }
    let kwargs = fields!(py,"schema_version"=>version,"origin"=>get(value,"origin")?,"exception"=>attr(py,MODEL,"TokenCopyExceptionSpec")?
        .call_method1("from_dict",(get(value,"exception")?,))?,"cleanup"=>get(value,"cleanup")?,"temporary_keywords"=>get(value,"temporary_keywords")?,
        "keyword_duration"=>get(value,"keyword_duration")?,"creation_origin"=>get(value,"creation_origin")?,"attachment_kind"=>get(value,"attachment_kind")?,
        "post_entry_grant"=>maybe(value,"post_entry_grant",ABILITIES)?);
    let recipe = class.call((), Some(&kwargs))?;
    if is_attachment {
        let read = attr(py, ATTACHMENT, "AttachmentReferenceSpec")?
            .call_method1("from_dict", (get(value, "attachment_reference")?,))?;
        if !read
            .call_method0("to_dict")?
            .eq(recipe_attachment(&recipe)?)?
        {
            return Err(error(
                py,
                "Attached recipe requires its exact version-two attachment reference",
            ));
        }
    }
    Ok(recipe)
}

fn optional_effect<'py>(actor: &Value<'py>) -> PyResult<Value<'py>> {
    Ok(fields!(actor.py(),"op"=>"copy_all_tokens","schema_version"=>2,"player"=>actor).into_any())
}
fn optional_validate(effect: &Value<'_>, actor: &Value<'_>) -> PyResult<()> {
    let py = effect.py();
    if !integer(&get(effect, "schema_version")?)
        || !call(py, "builtins", "dict", (effect,), None)?.eq(optional_effect(actor)?)?
    {
        return Err(error(
            py,
            "Optional controlled-token copy requires its exact original controller",
        ));
    }
    Ok(())
}
fn optional_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let mut mark = false;
    for effect in effects.try_iter()? {
        let effect = effect?;
        if get(&effect, "op")?.eq("copy_all_tokens")? && effect.contains("schema_version")? {
            mark = true;
            break;
        }
    }
    if !mark {
        return tuple(py, &[]);
    }
    if effects.len()? != 2 {
        return Err(error(
            py,
            "Optional controlled-token copy requires the complete original combat trigger",
        ));
    }
    let first = effects.get_item(0)?;
    let condition = fields!(py,"all"=>PyList::new(py,[fields!(py,"field"=>"player","op"=>"eq","value"=>"$source.controller"),
          fields!(py,"field"=>"step","op"=>"eq","value"=>"beginning_combat")])?);
    if !get(&first, "op")?.eq("create_token")?
        || !exact_int(&get(&first, "quantity")?, 1)?
        || !get(&first, "controller")?.eq("$controller")?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || flag(program, "handlers")?
        || !program.getattr("destination")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || flag(program, "requires_arbiter")?
        || !program.getattr("event")?.eq("step.begin")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !call(
            py,
            "quorune.replacement.immutable",
            "thaw_value",
            (program.getattr("event_condition")?,),
            None,
        )?
        .eq(condition)?
    {
        return Err(error(
            py,
            "Optional controlled-token copy requires the complete original combat trigger",
        ));
    }
    optional_validate(&effects.get_item(1)?, &string(py, "$controller"))?;
    tuple(py, &[string(py, OPTIONAL_CAPABILITY)])
}

fn effect_visit<'py>(effect: &Value<'py>) -> PyResult<(bool, Value<'py>)> {
    let py = effect.py();
    let op = get(effect, "op")?;
    let visit = op.eq("create_token")? && effect.contains("copy_spec")?;
    let fields = if allowed(
        &op,
        &["offer_optional_effect", "offer_optional_mana_payment"],
    )? {
        &["effects", "then_effects"][..]
    } else if op.eq("apply_if_public_condition")?
        && integer(&get(effect, "schema_version")?)
        && get(effect, "schema_version")?.eq(attr(
            py,
            "quorune.resolution_conditions",
            "CONDITIONAL_COPY_REFERENCE_SCHEMA_VERSION",
        )?)?
    {
        &["effects", "otherwise_effects"][..]
    } else {
        &[]
    };
    let mut children = Vec::new();
    for field in fields {
        let values = get(effect, field)?;
        if sequence(&values) {
            children.push(values);
        }
    }
    Ok((visit, tuple(py, &children)?))
}

#[pyclass]
pub(crate) struct TokenCopyRecipes;

#[pymethods]
impl TokenCopyRecipes {
    #[staticmethod]
    fn validate(owner: &Value<'_>) -> PyResult<()> {
        validate_recipe(owner)
    }
    #[staticmethod]
    fn to_dict<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
        recipe_to_dict(owner)
    }
    #[staticmethod]
    fn from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        recipe_from_dict(class, value)
    }
    #[staticmethod]
    fn attachment_reference<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
        recipe_attachment(owner)
    }
    #[staticmethod]
    fn optional_effect<'py>(actor: &Value<'py>) -> PyResult<Value<'py>> {
        optional_effect(actor)
    }
    #[staticmethod]
    fn optional_validate(effect: &Value<'_>, actor: &Value<'_>) -> PyResult<()> {
        optional_validate(effect, actor)
    }
    #[staticmethod]
    fn optional_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        optional_dependencies(program)
    }
    #[staticmethod]
    fn effect_visit<'py>(effect: &Value<'py>) -> PyResult<(bool, Value<'py>)> {
        effect_visit(effect)
    }
    #[staticmethod]
    fn copy_recipes<'py>(effects: &Value<'py>) -> PyResult<Value<'py>> {
        let py = effects.py();
        let mut output = Vec::new();
        let cls = attr(py, MODEL, "TokenCopyRecipeSpec")?;
        for effect in call(py, MODEL, "executable_copy_effects", (effects,), None)?.try_iter()? {
            output.push(recipe_from_dict(&cls, &effect?.get_item("copy_spec")?)?);
        }
        tuple(py, &output)
    }
}
