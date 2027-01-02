//! Independent native admission for fixed destruction and regeneration shapes.

use std::collections::BTreeSet;

use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet};

use np_python_bridge::python_recursion::RecursiveCall;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, string, truth, tuple, values,
};

const OWNER: &str = "quorune.rules.qualified_destruction";
const TARGET: &str = "quorune.rules.permanent_predicate_capability_shapes";
const AFFECTED: &str = "quorune.affected_permanents";
const ATTACH: &str = "quorune.attachment_references";
const RESULT: &str = "quorune.rules.destruction_result_model";
const SOURCE: &str = "source_incarnation_exclusion_version";
const FIXED: &str = "permanent.destroy.fixed_set";
const OWNED: &str = "permanent.destroy.owned_target";
const PROHIBIT: &str = "permanent.destroy.regeneration_prohibition";
const REVALIDATE: &str = "target.revalidate_resolution";
const REGEN: &str = "permanent.regeneration.fixed_effect";
const SELF_REGEN: &str = "permanent.regeneration.self_activation";
const TARGETS: &str = "cr-115-targets";
const NO_REGEN: &str = "regeneration-prohibition";

fn caps<'py>(py: Python<'py>, rows: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &rows
            .iter()
            .map(|value| string(py, value))
            .collect::<Vec<_>>(),
    )
}
fn normalized<'py>(values: &Value<'py>) -> PyResult<BTreeSet<String>> {
    let py = values.py();
    values
        .try_iter()?
        .map(|row| {
            call(py, "builtins", "str", (row?,), None)?
                .call_method0("casefold")?
                .extract()
        })
        .collect()
}
fn one(mechanics: &BTreeSet<String>, expected: &[&str]) -> bool {
    mechanics.len() == expected.len() && expected.iter().all(|item| mechanics.contains(*item))
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "quorune.replacement.immutable",
        "thaw_value",
        (value,),
        None,
    )
}
fn count_field(value: &Value<'_>) -> PyResult<bool> {
    Ok(get(value, "count")?
        .get_type()
        .is(&value.py().get_type::<PyInt>()))
}
fn malformed(py: Python<'_>, err: &PyErr) -> bool {
    err.is_instance_of::<PyTypeError>(py) || err.is_instance_of::<PyValueError>(py)
}
fn owned_schema(schema: &Value<'_>) -> PyResult<bool> {
    Ok(map(schema)?
        && get(schema, "owner_relation")?.eq("you")?
        && count_field(schema)?
        && thaw(schema)?.eq(call(
            schema.py(),
            "quorune.targets",
            "owned_permanent_target_schema",
            (),
            None,
        )?)?)
}
fn closed_target(schema: &Value<'_>) -> PyResult<bool> {
    truth(&call(
        schema.py(),
        TARGET,
        "direct_permanent_target_schema_is_closed",
        (schema,),
        None,
    )?)
}
fn classified_target<'py>(schema: &Value<'py>, first: &[&str]) -> PyResult<Value<'py>> {
    let py = schema.py();
    let mut result = values(&caps(py, first)?)?;
    result.extend(values(&call(
        py,
        TARGET,
        "direct_target_predicate_capabilities",
        (schema,),
        None,
    )?)?);
    result.push(string(py, REVALIDATE));
    tuple(py, &result)
}
fn is_kind(value: &Value<'_>, family: &str) -> PyResult<bool> {
    truth(&call(value.py(), OWNER, family, (value,), None)?)
}
fn missing(py: Python<'_>, err: &PyErr, key: bool) -> bool {
    malformed(py, err) || (key && err.is_instance_of::<PyKeyError>(py))
}
fn decode<'py>(module: &str, class: &str, method: &str, raw: &Value<'py>) -> PyResult<Value<'py>> {
    attr(raw.py(), module, class)?.call_method1(method, (raw,))
}

fn single<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let _guard = RecursiveCall::enter(py, c" while validating direct destruction")?;
    if owned_schema(schema)? {
        if effects.len()? != 1 {
            return caps(py, &[]);
        }
        let effect = effects.get_item(0)?;
        for field in effect.try_iter()? {
            let field: String = field?.extract()?;
            if !["op", "card", "regeneration_prohibited"].contains(&field.as_str()) {
                return caps(py, &[]);
            }
        }
        let ordinary = call(
            py,
            "quorune.compiler.direct_target",
            "DirectPermanentTargetSpec",
            (),
            None,
        )?
        .call_method0("to_target_schema")?;
        let result = single(effects, &ordinary, mechanics)?;
        if !truth(&result)? {
            return Ok(result);
        }
        let mut result = values(&result)?;
        result.push(string(py, OWNED));
        return tuple(py, &result);
    }
    let aura = match call(
        py,
        "quorune.rules.aura_attachment_targets",
        "aura_attachment_destruction_dependencies",
        (effects, schema),
        None,
    ) {
        Ok(caps) => caps,
        Err(error) if error.is_instance_of::<PyValueError>(py) => return caps(py, &[]),
        Err(error) => return Err(error),
    };
    let plain = mechanics.contains("destroy");
    let target = mechanics.contains(TARGETS);
    let prohibition = mechanics.contains(NO_REGEN);
    if truth(&aura)? {
        return if plain && target && !prohibition {
            Ok(aura)
        } else {
            caps(py, &[])
        };
    }
    if effects.len()? != 1 || !plain {
        return caps(py, &[]);
    }
    let effect = effects.get_item(0)?;
    let card = get(&effect, "card")?;
    let operation = get(&effect, "op")?;
    let prohibited = get(&effect, "regeneration_prohibited")?.is(&PyBool::new(py, true));
    let mut expected = vec!["op", "card"];
    if prohibited {
        expected.push("regeneration_prohibited");
    }
    if schema.is_none() && !target && operation.eq("destroy")? {
        if map(&card)? {
            if !exact_fields(&effect, &expected)? || prohibition != prohibited {
                return caps(py, &[]);
            }
            return match decode(ATTACH, "AttachmentReferenceSpec", "from_dict", &card) {
                Ok(_) => {
                    let mut result = vec![
                        "permanent.destroy.effect",
                        "attachment.reference.current_or_lki",
                    ];
                    if prohibited {
                        result.push(PROHIBIT);
                    }
                    caps(py, &result)
                }
                Err(err) if malformed(py, &err) => caps(py, &[]),
                Err(err) => Err(err),
            };
        }
        if card.eq("$event.permanent_object")?
            && exact_fields(&effect, &expected)?
            && prohibition == prohibited
        {
            let mut result = vec![
                "permanent.destroy.effect",
                "resolution.event_object.fixed_result",
            ];
            if prohibited {
                result.push(PROHIBIT);
            }
            return caps(py, &result);
        }
    }
    if !target {
        return caps(py, &[]);
    }
    let life = "quorune.rules.destroyed_creature_toughness_life";
    if truth(&call(
        py,
        life,
        "uses_destroyed_creature_toughness_life",
        (&effect,),
        None,
    )?)? {
        if prohibition {
            return caps(py, &[]);
        }
        return match call(
            py,
            life,
            "destroyed_creature_toughness_dependencies",
            (&effect, schema),
            None,
        ) {
            Ok(result) => Ok(result),
            Err(err) if malformed(py, &err) => caps(py, &[]),
            Err(err) => Err(err),
        };
    }
    if !closed_target(schema)? {
        return caps(py, &[]);
    }
    for (owner, discriminator, resolver, key) in [
        (
            "destroyed_creature_copy",
            "uses_destroyed_creature_copy",
            "destroyed_creature_copy_dependencies",
            false,
        ),
        (
            "nonbasic_land_source_untap",
            "uses_nonbasic_land_source_untap",
            "nonbasic_land_source_untap_dependencies",
            true,
        ),
        (
            "target_controller_library_reveal",
            "uses_target_controller_library_reveal",
            "target_controller_library_dependencies",
            false,
        ),
        (
            "artifact_destruction_treasure",
            "uses_artifact_destruction_treasure",
            "artifact_destruction_treasure_dependencies",
            false,
        ),
    ] {
        let owner = format!("quorune.rules.{owner}");
        if truth(&call(py, &owner, discriminator, (&effect,), None)?)? {
            return match call(py, &owner, resolver, (&effect, schema), None) {
                Ok(result) => Ok(result),
                Err(err) if missing(py, &err, key) => caps(py, &[]),
                Err(err) => Err(err),
            };
        }
    }
    if !exact_fields(&effect, &expected)?
        || !operation.eq("destroy")?
        || !card.eq("$target.0")?
        || prohibition != prohibited
    {
        return caps(py, &[]);
    }
    let first = if prohibited {
        vec!["permanent.destroy.effect", PROHIBIT]
    } else {
        vec!["permanent.destroy.effect"]
    };
    classified_target(schema, &first)
}

fn regeneration<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1 {
        return caps(py, &[]);
    }
    let effect = effects.get_item(0)?;
    let effective = mechanics
        .iter()
        .filter(|name| {
            !name.starts_with("trigger-")
                && !name.starts_with("cr-603-")
                && name.as_str() != "fixed-typed-event-effect-trigger"
        })
        .cloned()
        .collect();
    let module = "quorune.regeneration";
    if truth(&call(
        py,
        module,
        "is_controlled_creature_regeneration",
        (&effect,),
        None,
    )?)? {
        if !schema.is_none() || !one(&effective, &["regenerate"]) {
            return caps(py, &[]);
        }
        return match call(
            py,
            module,
            "controlled_creature_regeneration_dependencies",
            (&effect,),
            None,
        ) {
            Ok(result) => Ok(result),
            Err(err) if malformed(py, &err) => caps(py, &[]),
            Err(err) => Err(err),
        };
    }
    if !exact_fields(&effect, &["op", "card"])? || !get(&effect, "op")?.eq("regenerate")? {
        return caps(py, &[]);
    }
    let reference = get(&effect, "card")?;
    if schema.is_none() && one(&effective, &["regenerate"]) {
        if reference.eq(attr(
            py,
            "quorune.compiler.fixed_source_effect_sequences",
            "SOURCE_ZONE_OBJECT",
        )?)? {
            return caps(py, &[SELF_REGEN]);
        }
        if !map(&reference)? {
            return caps(py, &[]);
        }
        return match decode(ATTACH, "AttachmentReferenceSpec", "from_dict", &reference) {
            Ok(_) => caps(
                py,
                &[REGEN, SELF_REGEN, "attachment.reference.current_or_lki"],
            ),
            Err(err)
                if err.is_instance_of::<PyTypeError>(py)
                    || err.matches(py, attr(py, ATTACH, "AttachmentReferenceError")?)? =>
            {
                caps(py, &[])
            }
            Err(err) => Err(err),
        };
    }
    if !one(&effective, &["regenerate", TARGETS])
        || !reference.eq("$target.0")?
        || !closed_target(schema)?
    {
        return caps(py, &[]);
    }
    classified_target(schema, &[REGEN, SELF_REGEN])
}

fn optional_attr<'py>(
    value: &Value<'py>,
    name: &str,
    fallback: &Value<'py>,
) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "builtins",
        "getattr",
        (value, name, fallback),
        None,
    )
}
fn marked_kicked(value: &Value<'_>) -> PyResult<bool> {
    value.contains(attr(
        value.py(),
        AFFECTED,
        "KICKED_ENTRY_DESTRUCTION_FIELD",
    )?)
}
fn attached_checks<'py>(
    spec: &Value<'py>,
    schema: &Value<'py>,
    follows: bool,
    prohibit: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = schema.py();
    const MODULE: &str = "quorune.attachment_destruction_model";
    if follows || !prohibit.is_none() || !mechanics.contains("attached-destruction-set") {
        return caps(py, &[]);
    }
    let targeted = truth(&spec.getattr("targeted")?)?;
    let expected = if targeted {
        let scope = spec.getattr("scope")?;
        let scopes = attr(py, MODULE, "AttachedDestructionScope")?;
        let expected = fields!(py, "zones" => PyList::new(py, ["battlefield"])?,
            "categories" => PyList::new(py, ["permanent"])?, "count" => 1);
        if scope.is(scopes.getattr("FLYING_CREATURE_AND_EQUIPMENT")?) {
            expected.set_item("types_all", PyList::new(py, ["creature"])?)?;
            expected.set_item("keywords_all", PyList::new(py, ["flying"])?)?;
        } else {
            let land = scope.is(scopes.getattr("AURAS_ON_LAND")?);
            let kind = if land { "land" } else { "creature" };
            expected.set_item("types_any", PyList::new(py, [kind])?)?;
        }
        expected.into_any()
    } else {
        py.None().into_bound(py)
    };
    if !schema.eq(expected)?
        || (targeted && !count_field(schema)?)
        || mechanics.contains(TARGETS) != targeted
        || (targeted && !spec.getattr("target_ref")?.eq("$target.0")?)
    {
        return caps(py, &[]);
    }
    let mut result = vec![
        string(py, FIXED),
        attr(py, MODULE, "ATTACHED_DESTRUCTION_CAPABILITY")?,
    ];
    if targeted {
        result.push(string(py, REVALIDATE));
    }
    tuple(py, &result)
}

fn mass<'py>(
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &BTreeSet<String>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if effects.len()? != 1
        || !mechanics.contains("destroy")
        || !mechanics.contains("destroy-fixed-set")
    {
        return caps(py, &[]);
    }
    let effect = effects.get_item(0)?;
    if marked_kicked(&effect)? {
        if !schema.is_none() || !mechanics.contains("fixed-kicked-entry-trigger") {
            return caps(py, &[]);
        }
        return match decode(
            AFFECTED,
            "KickedEntryDestructionSpec",
            "from_effect",
            &effect,
        ) {
            Ok(_) => attr(py, AFFECTED, "KICKED_ENTRY_DESTRUCTION_CAPABILITIES"),
            Err(err) if malformed(py, &err) => caps(py, &[]),
            Err(err) => Err(err),
        };
    }
    let set = get(&effect, "set")?;
    if is_kind(&set, "is_same_name_anchored_destruction_set")? {
        let mechanics = tuple(
            py,
            &mechanics
                .iter()
                .map(|term| string(py, term))
                .collect::<Vec<_>>(),
        )?;
        return call(
            py,
            OWNER,
            "same_name_anchored_destruction_node_capabilities",
            (effects, schema, mechanics),
            None,
        );
    }
    if is_kind(&set, "is_combat_damaged_controller_destruction_set")? {
        return caps(py, &[]);
    }
    if is_kind(&set, "is_relative_power_destruction_set")? {
        if !mechanics.contains(TARGETS) {
            return caps(py, &[]);
        }
        let spec = match call(
            py,
            OWNER,
            "relative_power_destruction_instruction",
            (&effect,),
            None,
        ) {
            Ok(spec) => spec,
            Err(err) if malformed(py, &err) => return caps(py, &[]),
            Err(err) => return Err(err),
        };
        let current = thaw(schema)?;
        if !current.eq(spec.call_method0("target_schema")?)? || !count_field(&current)? {
            return caps(py, &[]);
        }
        return attr(py, OWNER, "TARGET_RELATIVE_POWER_DESTRUCTION_DEPENDENCIES");
    }
    if effect.contains(SOURCE)? {
        if !schema.is_none() || mechanics.contains(TARGETS) {
            return caps(py, &[]);
        }
        return match call(
            py,
            OWNER,
            "source_incarnation_excluding_destruction",
            (&effect,),
            None,
        ) {
            Ok(_) => caps(py, &[FIXED]),
            Err(err) if malformed(py, &err) => caps(py, &[]),
            Err(err) => Err(err),
        };
    }
    if effect.contains(attr(py, RESULT, "CREATURE_TYPE_DESTRUCTION_FIELD")?)? {
        if !schema.is_none() || mechanics.contains(TARGETS) || mechanics.contains(NO_REGEN) {
            return caps(py, &[]);
        }
        return match decode(
            RESULT,
            "ChosenCreatureTypeDestruction",
            "from_effect",
            &effect,
        ) {
            Ok(_) => attr(py, RESULT, "CREATURE_TYPE_DESTRUCTION_DEPENDENCIES"),
            Err(err) if malformed(py, &err) => caps(py, &[]),
            Err(err) => Err(err),
        };
    }
    let follow = effect.contains("followup")?;
    let after: String = attr(py, RESULT, "DESTRUCTION_RESULT_MECHANIC")?.extract()?;
    if follow != mechanics.contains(&after) {
        return caps(py, &[]);
    }
    let after = if follow {
        match decode(
            RESULT,
            "DestructionFollowup",
            "from_destruction_effect",
            &effect,
        ) {
            Ok(spec) => values(&spec.getattr("capability_dependencies")?)?,
            Err(err) if malformed(py, &err) => return caps(py, &[]),
            Err(err) => return Err(err),
        }
    } else {
        Vec::new()
    };
    let raw = get(&effect, "regeneration_prohibited")?;
    let prohibit = raw.is(&PyBool::new(py, true));
    let mut expected = vec!["op", "source", "set"];
    if follow {
        expected.push("followup");
    }
    if prohibit {
        expected.push("regeneration_prohibited");
    }
    if !exact_fields(&effect, &expected)?
        || !get(&effect, "op")?.eq("destroy_all")?
        || !get(&effect, "source")?.eq("$source")?
        || prohibit != mechanics.contains(NO_REGEN)
    {
        return caps(py, &[]);
    }
    let spec = match decode(AFFECTED, "AffectedPermanentSetSpec", "from_dict", &set) {
        Ok(spec) => spec,
        Err(err)
            if err.is_instance_of::<PyKeyError>(py)
                || err.is_instance_of::<PyTypeError>(py)
                || err.matches(py, attr(py, AFFECTED, "AffectedPermanentSetError")?)? =>
        {
            return caps(py, &[]);
        }
        Err(err) => return Err(err),
    };
    if spec.is_instance(&attr(
        py,
        "quorune.attachment_destruction_model",
        "AttachmentDestructionSetSpec",
    )?)? {
        return attached_checks(&spec, schema, follow, &raw, mechanics);
    }
    let missing_color = !spec.getattr("missing_color_version")?.is_none();
    let missing_color_mechanic = mechanics.contains(crate::color_deficiency_destruction_py::MECHANIC);
    if missing_color || missing_color_mechanic {
        if !missing_color
            || !missing_color_mechanic
            || !schema.is_none()
            || follow
            || !raw.is_none()
        {
            return caps(py, &[]);
        }
        return caps(
            py,
            &[FIXED, crate::color_deficiency_destruction_py::CAPABILITY],
        );
    }
    let targeted =
        spec.getattr("controller_relation")?
            .is(attr(py, AFFECTED, "PermanentControllerRelation")?.getattr("TARGET_PLAYER")?);
    if targeted {
        let valid = |relation: &str| -> PyResult<bool> {
            let expected = fields!(py, "zones" => PyList::new(py, ["player"])?, "categories" => PyList::new(py, ["player"])?,
                "count" => 1, "player_relation" => relation);
            dict_copy(schema)?.eq(expected)
        };
        if !mechanics.contains(TARGETS)
            || schema.is_none()
            || (!valid("any")? && !valid("opponent")?)
            || !spec.getattr("target_controller")?.eq("$target.0")?
        {
            return caps(py, &[]);
        }
    } else if !schema.is_none() || mechanics.contains(TARGETS) {
        return caps(py, &[]);
    }
    let mut required = vec![string(py, FIXED)];
    required.extend(values(&call(
        py,
        OWNER,
        "qualified_destruction_capabilities",
        (spec.getattr("query")?,),
        None,
    )?)?);
    let filter = spec.getattr("mana_value_filter")?;
    if !filter.is_none() {
        required.extend(values(&filter.getattr("capability_dependencies")?)?);
    }
    if prohibit {
        required.push(string(py, PROHIBIT));
    }
    required.extend(after);
    if targeted {
        required.push(string(py, REVALIDATE));
    }
    tuple(py, &required)
}

fn owned_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let schema = program.getattr("target_schema")?;
    let effects = program.getattr("effects")?;
    let prov = optional_attr(program, "provenance", PyDict::new(py).as_any())?;
    let template: String =
        call(py, "builtins", "str", (get(&prov, "template_id")?,), None)?.extract()?;
    let owned = owned_schema(&schema)?;
    if !template.contains("destroy-target-permanent-you-own-") {
        if !owned {
            return caps(py, &[]);
        }
        let mut has_destroy = false;
        for effect in effects.try_iter()? {
            if get(&effect?, "op")?.eq("destroy")? {
                has_destroy = true;
                break;
            }
        }
        if !has_destroy {
            return caps(py, &[]);
        }
    }
    if !owned {
        return Err(PyValueError::new_err(
            "Owned destruction must retain the ability controller's ownership restriction",
        ));
    }
    let prohibit = effects.len()? == 1
        && get(&effects.get_item(0)?, "regeneration_prohibited")?.is(&PyBool::new(py, true));
    if (template.contains("destroy-target-permanent-you-own-regeneration-prohibited-v1")
        && !prohibit)
        || (template.contains("destroy-target-permanent-you-own-v2") && prohibit)
    {
        return Err(PyValueError::new_err(
            "Owned destruction must retain its printed regeneration instruction",
        ));
    }
    let mut mechanics: BTreeSet<_> = ["destroy".to_owned(), TARGETS.to_owned()]
        .into_iter()
        .collect();
    if prohibit {
        mechanics.insert(NO_REGEN.to_owned());
    }
    let required = single(&effects, &schema, &mechanics)?;
    if !required.contains(OWNED)? {
        return Err(PyValueError::new_err(
            "Owned destruction requires one closed destruction instruction",
        ));
    }
    let handlers = optional_attr(program, "handlers", &tuple(py, &[])?)?;
    if truth(&handlers)?
        && (!program.getattr("event")?.eq("activate")?
            || handlers.len()? != 1
            || !get(&handlers.get_item(0)?, "handler_id")?.eq(attr(
                py,
                "quorune.semantic_runtime.activated_abilities",
                "ACTIVATED_ABILITY_CATALOG_HANDLER_ID",
            )?)?)
    {
        return Err(PyValueError::new_err(
            "Owned destruction accepts only ordinary activation catalog metadata",
        ));
    }
    Ok(required)
}

#[pyclass]
pub(crate) struct DestructionShapes;

#[pymethods]
impl DestructionShapes {
    #[staticmethod]
    fn dealt_permanent_death_exile_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(
            "If a permanent dealt damage this way would die this turn, exile it instead.",
        )
    }

    #[staticmethod]
    fn gift_card_destruction_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Destroy target artifact or enchantment. ",
            "If the gift was promised, instead destroy two target artifacts and/or enchantments."
        ))
    }

    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        schema: &Value<'py>,
        mechanics: &Value<'py>,
        family: &str,
    ) -> PyResult<Value<'py>> {
        let mechanics = normalized(mechanics)?;
        match family {
            "target" => single(effects, schema, &mechanics),
            "regenerate" => regeneration(effects, schema, &mechanics),
            _ => mass(effects, schema, &mechanics),
        }
    }
    #[staticmethod]
    fn owned_target_destruction_runtime_dependencies<'py>(
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        owned_program(program)
    }
    #[staticmethod]
    fn regeneration_covered_mechanics<'py>(supplied: &Value<'py>) -> PyResult<Value<'py>> {
        let py = supplied.py();
        let result = PySet::empty(py)?;
        for (name, options) in [
            ("regenerate", &[REGEN, SELF_REGEN][..]),
            (
                "attached-destruction-set",
                &["permanent.destroy.attached_set"][..],
            ),
            (NO_REGEN, &[PROHIBIT][..]),
        ] {
            for cap in options {
                if supplied.contains(*cap)? {
                    result.add(name)?;
                    break;
                }
            }
        }
        Ok(result.into_any())
    }
    #[staticmethod]
    fn kicked_entry_destruction_runtime_dependencies<'py>(
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = program.py();
        let effects = program.getattr("effects")?;
        let handlers = optional_attr(program, "handlers", &tuple(py, &[])?)?;
        let mut outer = values(&effects)?;
        outer.extend(values(&handlers)?);
        let entries = call(
            py,
            "quorune.rules.effect_shape_walkers",
            "nested_effects",
            (tuple(py, &outer)?,),
            None,
        )?;
        let mut marked = false;
        for effect in entries.try_iter()? {
            if marked_kicked(&effect?)? {
                marked = true;
                break;
            }
        }
        if !marked {
            return caps(py, &[]);
        }
        if !program.getattr("event")?.eq("permanent.enter.self")?
            || !program.getattr("active_zone")?.eq("battlefield")?
            || !program.getattr("event_condition")?.is_none()
            || !program.getattr("target_schema")?.is_none()
            || effects.len()? != 1
            || truth(&handlers)?
        {
            return Err(PyValueError::new_err(
                "Kicked entry destruction requires one complete unconditional self-entry trigger",
            ));
        }
        decode(
            AFFECTED,
            "KickedEntryDestructionSpec",
            "from_effect",
            &effects.get_item(0)?,
        )?;
        attr(py, AFFECTED, "KICKED_ENTRY_DESTRUCTION_CAPABILITIES")
    }
}
