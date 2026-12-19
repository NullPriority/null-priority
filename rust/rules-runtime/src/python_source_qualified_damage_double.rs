//! Closed static quantity modifier predicates drawn from one committed damage source.

use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, string, truth, tuple,
    values,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PySet, PyString};

const HANDLER: &str = "replacement.damage.source_qualified_double.v1";
const CAP: &str = "damage.replacement.source_qualified_double";
const QUANTITY: &str = "damage.replacement.static_quantity";

#[derive(Clone, Copy)]
enum Scope {
    Entered,
    Chosen,
    WithCounters,
    WithPlusOneCounters,
    RedInstantOrSorcerySpell,
    SelfCombatToPlayer,
}
impl Scope {
    fn name(self) -> &'static str {
        match self {
            Self::Entered => "creature_entered_this_turn",
            Self::Chosen => "source_chosen_creature_type",
            Self::WithCounters => "creature_with_counters",
            Self::WithPlusOneCounters => "creature_with_plus_one_counters",
            Self::RedInstantOrSorcerySpell => "red_instant_or_sorcery_spell",
            Self::SelfCombatToPlayer => "self_combat_damage_to_player",
        }
    }
    fn template(self) -> &'static str {
        match self {
            Self::Entered => "static-double-creature-source-entered-this-turn-v1",
            Self::Chosen => "static-double-chosen-source-subtype-v1",
            Self::WithCounters => "static-double-creature-source-with-counters-v1",
            Self::WithPlusOneCounters => "static-double-creature-source-with-plus-one-counters-v1",
            Self::RedInstantOrSorcerySpell => "static-double-red-instant-or-sorcery-spell-v1",
            Self::SelfCombatToPlayer => "static-double-self-combat-damage-to-player-v1",
        }
    }
    fn counter_type(self) -> Option<&'static str> {
        match self {
            Self::WithPlusOneCounters => Some("+1/+1"),
            _ => None,
        }
    }
}
fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn exact_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}

fn descriptor(py: Python<'_>, scope: Scope) -> PyResult<Value<'_>> {
    Ok(fields!(py,"handler_id"=>HANDLER,"schema_version"=>1,"event"=>"damage",
        "condition"=>fields!(py,"scope"=>scope.name()),"modification"=>fields!(py,"multiplier"=>2,"additional"=>0)).into_any())
}
fn read(raw: &Value<'_>) -> PyResult<Scope> {
    let err =
        || invalid("Source-qualified double damage requires the closed descriptor and multiplier");
    if !map(raw)?
        || !exact_fields(
            raw,
            &[
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "modification",
            ],
        )?
        || !get(raw, "handler_id")?.eq(HANDLER)?
        || !exact_int(&get(raw, "schema_version")?, 1)?
        || !get(raw, "event")?.eq("damage")?
    {
        return Err(err());
    }
    let scope = get(raw, "condition")?;
    let modification = get(raw, "modification")?;
    if !map(&scope)?
        || !exact_fields(&scope, &["scope"])?
        || !map(&modification)?
        || !exact_fields(&modification, &["multiplier", "additional"])?
        || !exact_int(&get(&modification, "multiplier")?, 2)?
        || !exact_int(&get(&modification, "additional")?, 0)?
    {
        return Err(err());
    }
    let scope = get(&scope, "scope")?;
    if scope.eq(Scope::Entered.name())? {
        Ok(Scope::Entered)
    } else if scope.eq(Scope::Chosen.name())? {
        Ok(Scope::Chosen)
    } else if scope.eq(Scope::WithCounters.name())? {
        Ok(Scope::WithCounters)
    } else if scope.eq(Scope::WithPlusOneCounters.name())? {
        Ok(Scope::WithPlusOneCounters)
    } else if scope.eq(Scope::RedInstantOrSorcerySpell.name())? {
        Ok(Scope::RedInstantOrSorcerySpell)
    } else if scope.eq(Scope::SelfCombatToPlayer.name())? {
        Ok(Scope::SelfCombatToPlayer)
    } else {
        Err(err())
    }
}
fn compiler<'py>(material: &Value<'py>) -> PyResult<Value<'py>> {
    let py = material.py();
    let text = string(py, " ").call_method1("join", (material.call_method0("split")?,))?;
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let formats = [
        (
            Scope::Entered,
            concat!(
                r"If a creature you control that entered(?: the battlefield)? this turn would deal damage, ",
                r"it deals (?:twice that much|double that) damage instead[.]?"
            ),
        ),
        (
            Scope::Chosen,
            r"Double all damage that sources you control of the chosen type would deal[.]?",
        ),
        (
            Scope::WithCounters,
            r"Double all damage that creatures you control with counters on them would deal[.]?",
        ),
        (
            Scope::WithPlusOneCounters,
            concat!(
                r"If a creature you control with a \+1/\+1 counter on it would deal damage",
                r"(?: to a permanent or player)?, it deals (?:twice that much|double that) damage instead[.]?"
            ),
        ),
        (
            Scope::RedInstantOrSorcerySpell,
            concat!(
                r"If a red instant or sorcery spell you control would deal damage",
                r"(?: to a permanent or player)?, it deals (?:twice that much|double that) damage instead[.]?"
            ),
        ),
        (
            Scope::SelfCombatToPlayer,
            concat!(
                r"If this creature would deal combat damage to a player, ",
                r"it deals (?:twice that much|double that) damage to that player instead[.]?"
            ),
        ),
    ];
    for (scope, pattern) in formats {
        if !regex
            .call_method1("fullmatch", (pattern, &text, regex.getattr("I")?))?
            .is_none()
        {
            return tuple(
                py,
                &[
                    string(py, scope.template()),
                    descriptor(py, scope)?,
                    tuple(py, &[string(py, CAP), string(py, QUANTITY)])?,
                ],
            );
        }
    }
    Ok(py.None().into_bound(py))
}
fn entry_ids<'py>(state: &Value<'py>) -> PyResult<Value<'py>> {
    let py = state.py();
    let history = state.getattr("turn_history")?;
    if history.is_none()
        || !history
            .getattr("turn_sequence")?
            .eq(state.getattr("turn_sequence")?)?
    {
        return tuple(py, &[]);
    }
    let seen = PySet::empty(py)?;
    let mut answer = Vec::new();
    for row in history.getattr("events")?.try_iter()? {
        let row = row?;
        if !row.getattr("kind")?.eq("permanent_entered")? {
            continue;
        }
        let id = row.getattr("object_incarnation")?;
        if !exact_text(&id)? {
            return Err(invalid(
                "A committed permanent entry has no exact object incarnation",
            ));
        }
        let pieces = id.call_method1("rpartition", ("@",))?;
        if !truth(&pieces.get_item(0)?)?
            || !truth(&pieces.get_item(1)?)?
            || !truth(&pieces.get_item(2)?.call_method0("isdigit")?)?
        {
            return Err(invalid(
                "A committed permanent entry has malformed identity components",
            ));
        }
        if !seen.contains(&id)? {
            seen.add(&id)?;
            answer.push(id);
        }
    }
    tuple(py, &answer)
}
fn counter_ids<'py>(
    state: &Value<'py>,
    controller: &Value<'py>,
    counter_type: Option<&str>,
) -> PyResult<Value<'py>> {
    let py = state.py();
    let seen = PySet::empty(py)?;
    let mut answer = Vec::new();
    for card in state.getattr("cards")?.call_method0("values")?.try_iter()? {
        let card = card?;
        if !card.getattr("zone")?.eq("battlefield")?
            || truth(&card.getattr("phased_out")?)?
            || !card.getattr("controller")?.eq(controller)?
        {
            continue;
        }
        let counters = card.getattr("counters")?;
        if !map(&counters)? {
            continue;
        }
        let has_counter = if let Some(expected) = counter_type {
            let count = counters.call_method1("get", (expected, 0))?;
            count.get_type().is(&py.get_type::<PyInt>()) && count.extract::<i64>()? > 0
        } else {
            let mut found = false;
            for entry in counters.call_method0("values")?.try_iter()? {
                let count = entry?;
                if count.get_type().is(&py.get_type::<PyInt>()) && count.extract::<i64>()? > 0 {
                    found = true;
                    break;
                }
            }
            found
        };
        if !has_counter {
            continue;
        }
        let id = card.getattr("logical_object_id")?;
        if !exact_text(&id)? {
            return Err(invalid(
                "A permanent with counters has no exact logical object identity",
            ));
        }
        if !seen.contains(&id)? {
            seen.add(&id)?;
            answer.push(id);
        }
    }
    tuple(py, &answer)
}
fn chosen<'py>(source: &Value<'py>) -> PyResult<Value<'py>> {
    let py = source.py();
    let chosen = get(&source.getattr("annotations")?, "chosen_creature_type")?;
    if chosen.is_none() {
        return Ok(chosen);
    }
    if !exact_text(&chosen)? {
        return Err(invalid(
            "A source-qualified replacement has a malformed chosen creature subtype",
        ));
    }
    let normalized = call(
        py,
        "quorune.creature_subtypes",
        "canonical_creature_subtype",
        (&chosen,),
        None,
    )?;
    if normalized.is_none() {
        return Err(invalid(
            "The replacement source has an unrepresented chosen creature subtype",
        ));
    }
    Ok(normalized)
}
fn lower<'py>(raw: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = raw.py();
    let scope = read(raw)?;
    let source = context.getattr("source_ref")?;
    let actor = context.getattr("source_controller")?;
    let component = context.getattr("component_id")?;
    let labels = "quorune.replacement_effects";
    let filter = fields!(py,"amount"=>fields!(py,"not_in"=>PyList::new(py,[0])?),"source_controller"=>fields!(py,"eq"=>actor));
    match scope {
        Scope::Entered => {
            let entered = context.getattr("qualified_damage_entry_ids")?;
            if !truth(&entered)? {
                return tuple(py, &[]);
            }
            filter.set_item(
                "source_logical_object_id",
                fields!(py,"in"=>PyList::new(py,values(&entered)?)?),
            )?;
            filter.set_item(
                "source_characteristics",
                fields!(py,"contains_all"=>PyList::new(py,["creature"])?),
            )?;
        }
        Scope::Chosen => {
            let subtype = context.getattr("qualified_damage_chosen_subtype")?;
            if subtype.is_none() {
                return tuple(py, &[]);
            }
            filter.set_item(
                "source_subtypes",
                fields!(py,"contains_any"=>PyList::new(py,[subtype])?),
            )?;
        }
        Scope::WithCounters | Scope::WithPlusOneCounters => {
            let ids = context.getattr("qualified_damage_counter_ids")?;
            if !truth(&ids)? {
                return tuple(py, &[]);
            }
            filter.set_item(
                "source_logical_object_id",
                fields!(py,"in"=>PyList::new(py,values(&ids)?)?),
            )?;
            filter.set_item(
                "source_characteristics",
                fields!(py,"contains_all"=>PyList::new(py,["creature"])?),
            )?;
        }
        Scope::RedInstantOrSorcerySpell => {
            filter.set_item("source_zone", fields!(py, "eq" => "stack"))?;
            filter.set_item(
                "source_colors",
                fields!(py, "contains_any" => PyList::new(py, ["R"])?),
            )?;
            filter.set_item(
                "source_types",
                fields!(py, "contains_any" => PyList::new(py, ["instant", "sorcery"])?),
            )?;
        }
        Scope::SelfCombatToPlayer => {
            filter.set_item("source", fields!(py, "eq" => &source))?;
            filter.set_item("combat", fields!(py, "eq" => true))?;
            filter.set_item("target_kind", fields!(py, "eq" => "player"))?;
        }
    }
    let id = format!("{HANDLER}:{}:{}", source.str()?, component.str()?);
    let origin = attr(py, labels, "ReplacementClass")?.getattr("OTHER")?;
    let operations = call(
        py,
        "quorune.replacement.operations",
        "amount_modifier_operations",
        (2, 0),
        None,
    )?;
    let label = format!("{}: double qualified source damage", source.str()?);
    let result = call(
        py,
        labels,
        "ReplacementEffect",
        (),
        Some(&fields!(py,"effect_id"=>id,"source_id"=>source,
        "event_kind"=>"damage","replacement_class"=>origin,"conditions"=>filter,"operations"=>operations,"label"=>label)),
    )?;
    tuple(py, &[result])
}

#[pyclass(module = "_quorune_rules_native")]
pub struct SourceQualifiedDamageDouble;
#[pymethods]
impl SourceQualifiedDamageDouble {
    #[staticmethod]
    fn attached_combat_match(material: &str) -> bool {
        material
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case(concat!(
                "if enchanted creature would deal combat damage to a permanent or player, ",
                "it deals double that damage instead."
            ))
    }

    #[staticmethod]
    fn attached_combat_predicate<'py>(py: Python<'py>, logical_id: &str) -> PyResult<Value<'py>> {
        if logical_id.is_empty() {
            return Err(PyValueError::new_err(
                "An enchanted combat source requires its incarnation",
            ));
        }
        let condition = fields!(py, "eq" => logical_id);
        Ok(fields!(py, "source_logical_object_id" => condition).into_any())
    }

    #[staticmethod]
    fn equipped_combat_match(material: &str) -> Option<&'static str> {
        let text = material
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_ascii_lowercase();
        match text.as_str() {
            "if equipped creature would deal combat damage, it deals double that damage instead." => {
                Some("dealt")
            }
            concat!(
                "if another creature would deal combat damage to equipped creature, ",
                "it deals double that damage to equipped creature instead."
            ) => Some("received"),
            _ => None,
        }
    }

    #[staticmethod]
    fn equipped_combat_received_predicate<'py>(
        py: Python<'py>,
        logical_id: &str,
    ) -> PyResult<Value<'py>> {
        if logical_id.is_empty() {
            return Err(PyValueError::new_err(
                "Equipped combat damage requires its exact recipient incarnation",
            ));
        }
        let other = PyList::new(py, [logical_id])?;
        let source = fields!(py, "not_in" => other);
        let recipient = fields!(py, "eq" => logical_id);
        Ok(fields!(py, "source_logical_object_id" => source, "target_logical_object_id" => recipient).into_any())
    }

    #[staticmethod]
    fn compile<'py>(material: &Value<'py>) -> PyResult<Value<'py>> {
        compiler(material)
    }
    #[staticmethod]
    fn validate<'py>(raw: &Value<'py>) -> PyResult<Value<'py>> {
        descriptor(raw.py(), read(raw)?)
    }
    #[staticmethod]
    fn entry_ids<'py>(state: &Value<'py>) -> PyResult<Value<'py>> {
        entry_ids(state)
    }
    #[staticmethod]
    #[pyo3(signature = (state, controller, counter_type=None))]
    fn counter_ids<'py>(
        state: &Value<'py>,
        controller: &Value<'py>,
        counter_type: Option<&str>,
    ) -> PyResult<Value<'py>> {
        counter_ids(state, controller, counter_type)
    }
    #[staticmethod]
    fn chosen<'py>(source: &Value<'py>) -> PyResult<Value<'py>> {
        chosen(source)
    }
    #[staticmethod]
    fn requires_entry(raw: &Value<'_>) -> PyResult<bool> {
        Ok(matches!(read(raw)?, Scope::Entered))
    }
    #[staticmethod]
    fn requires_counters(raw: &Value<'_>) -> PyResult<bool> {
        Ok(matches!(
            read(raw)?,
            Scope::WithCounters | Scope::WithPlusOneCounters
        ))
    }
    #[staticmethod]
    fn requires_chosen_subtype(raw: &Value<'_>) -> PyResult<bool> {
        Ok(matches!(read(raw)?, Scope::Chosen))
    }
    #[staticmethod]
    fn counter_type(raw: &Value<'_>) -> PyResult<Option<&'static str>> {
        Ok(read(raw)?.counter_type())
    }
    #[staticmethod]
    fn lower<'py>(raw: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        lower(raw, context)
    }
}
