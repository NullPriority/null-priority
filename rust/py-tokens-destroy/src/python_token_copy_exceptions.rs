//! Copiable exception descriptors and canonical before-entry characteristic values.

use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, sequence, string, truth, tuple,
    values,
};

pub(super) const MODEL: &str = "quorune.token_copy_recipes";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const SUBTYPES: &str = "quorune.creature_subtypes";
const ABILITIES: &str = "quorune.ability_fragments";
const KEYS: &str = "quorune.keyword_abilities";
const LAYERS: &str = "quorune.characteristic_evaluation";
const COLORS: &str = "WUBRG";
const COLOR_ADDITION_VERSION: i64 = 10;
const LEGENDARY_COPY_VERSION: i64 = 11;
const EXCEPTION_FIELDS: &[&str] = &[
    "schema_version",
    "remove_legendary",
    "add_card_types",
    "add_subtypes",
    "creature_subtypes",
    "colors",
    "power",
    "toughness",
    "add_keywords",
    "add_ability_fragments",
];

pub(super) fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODEL, "TokenCopyRecipeError").and_then(|class| class.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(err) => err,
    }
}

pub(super) fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
pub(super) fn boolean(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyBool>())
}
pub(super) fn flag(owner: &Value<'_>, name: &str) -> PyResult<bool> {
    truth(&owner.getattr(name)?)
}
pub(super) fn set(owner: &Value<'_>, field: &str, value: &Value<'_>) -> PyResult<()> {
    attr(owner.py(), "builtins", "object")?.call_method1("__setattr__", (owner, field, value))?;
    Ok(())
}
fn exact_word(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyString>())
}
fn name<'py>(value: &Value<'py>) -> PyResult<bool> {
    Ok(exact_word(value) && truth(value)?)
}
fn permitted(version: &Value<'_>, allowed: &[i64]) -> PyResult<bool> {
    for candidate in allowed {
        if version.eq(*candidate)? {
            return Ok(true);
        }
    }
    Ok(false)
}
fn is_empty(owner: &Value<'_>, fields: &[&str]) -> PyResult<bool> {
    for field in fields {
        if flag(owner, field)? {
            return Ok(false);
        }
    }
    Ok(true)
}
fn all_none(owner: &Value<'_>, fields: &[&str]) -> PyResult<bool> {
    for field in fields {
        if !owner.getattr(*field)?.is_none() {
            return Ok(false);
        }
    }
    Ok(true)
}

pub(super) fn word_array<'py>(
    value: &Value<'py>,
    allowed: &Value<'py>,
    label: &str,
) -> PyResult<Value<'py>> {
    let py = value.py();
    if !sequence(value) {
        return Err(error(py, &format!("{label} must be an array")));
    }
    let unique = PySet::empty(py)?;
    let mut result = Vec::new();
    for item in value.try_iter()? {
        let item = item?;
        if !exact_word(&item) || !allowed.contains(&item)? || unique.contains(&item)? {
            return Err(error(
                py,
                &format!("{label} has an unsupported or duplicate value"),
            ));
        }
        unique.add(&item)?;
        result.push(item);
    }
    tuple(py, &result)
}
fn union<'py>(first: &Value<'py>, extra: &[&str]) -> PyResult<Value<'py>> {
    let py = first.py();
    let joined = PySet::new(py, values(first)?)?;
    for word in extra {
        joined.add(*word)?;
    }
    Ok(joined.into_any())
}
fn canonical_color<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let mut ordered = Vec::new();
    for code in COLORS.chars() {
        let color = code.to_string();
        if value.contains(color.as_str())? {
            ordered.push(string(py, &color));
        }
    }
    tuple(py, &ordered)
}
fn writable_choice<'py>(
    owner: &Value<'py>,
    field: &str,
    allowed: &Value<'py>,
    label: &str,
) -> PyResult<Value<'py>> {
    let normalized = word_array(&owner.getattr(field)?, allowed, label)?;
    set(owner, field, &normalized)?;
    Ok(normalized)
}
fn canonical_fragment_data<'py>(fragment: &Value<'py>) -> PyResult<Value<'py>> {
    let py = fragment.py();
    let value = call(py, ABILITIES, "ability_fragment_to_dict", (fragment,), None)?;
    call(py, IMMUTABLE, "FrozenMap", (value,), None)
}

fn exception_validate<'py>(value: &Value<'py>) -> PyResult<()> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    let remove_legendary = value.getattr("remove_legendary")?;
    let remove_cost = value.getattr("remove_mana_cost")?;
    let retain = value.getattr("retain_source_stats")?;
    let raw_name = value.getattr("name")?;
    if !integer(&version)
        || !permitted(
            &version,
            &[
                1,
                2,
                3,
                4,
                5,
                6,
                7,
                8,
                9,
                COLOR_ADDITION_VERSION,
                LEGENDARY_COPY_VERSION,
            ],
        )?
        || !boolean(&remove_legendary)
        || !boolean(&remove_cost)
        || (truth(&remove_cost)? && !permitted(&version, &[2, 3])?)
    {
        return Err(error(
            py,
            "Copy exception version or legendary flag is malformed",
        ));
    }
    let version: i64 = version.extract()?;
    if !boolean(&retain) || (!raw_name.is_none() && !name(&raw_name)?) {
        return Err(error(py, "Copy retained name/stats fields are malformed"));
    }
    let card_types = value.getattr("card_types")?;
    if !card_types.is_none() {
        let allowed = ("artifact", "creature").into_pyobject(py)?.into_any();
        let types = word_array(&card_types, &allowed, "replacement copy types")?;
        set(value, "card_types", &types)?;
        if !types.eq(("artifact",))? {
            return Err(error(
                py,
                "Replacement copy types currently retain only artifact",
            ));
        }
    }
    if version != 3 && (!card_types.is_none() || truth(&retain)?) {
        return Err(error(
            py,
            "Extended copy types and stats require version three",
        ));
    }
    if !raw_name.is_none() && !matches!(version, 3 | 8 | 9) {
        return Err(error(
            py,
            "Named copy values require a named copy exception",
        ));
    }
    let power = value.getattr("power")?;
    let toughness = value.getattr("toughness")?;
    let has_stats = !power.is_none();
    if truth(&retain)? && has_stats {
        return Err(error(py, "Retained and fixed copy stats conflict"));
    }
    if power.is_none() != toughness.is_none()
        || (has_stats
            && (!integer(&power)
                || !integer(&toughness)
                || (version != 7 && (power.lt(0)? || toughness.lt(0)?))))
    {
        return Err(error(
            py,
            "Copy base stats require their closed integer pair",
        ));
    }
    if version == 7
        && (!has_stats
            || !is_empty(
                value,
                &[
                    "remove_legendary",
                    "add_card_types",
                    "add_subtypes",
                    "add_keywords",
                    "add_ability_fragments",
                    "add_supertypes",
                ],
            )?
            || !all_none(value, &["creature_subtypes", "colors"])?)
    {
        return Err(error(
            py,
            "Signed copy stats require only a fixed base power and toughness pair",
        ));
    }
    let creature = attr(py, SUBTYPES, "CREATURE_SUBTYPES")?;
    let mut extra = vec!["food", "equipment", "vehicle"];
    if version == 3 {
        extra.push("cave");
    }
    let subtypes = union(&creature, &extra)?;
    let add_type = ("artifact", "creature", "enchantment")
        .into_pyobject(py)?
        .into_any();
    writable_choice(value, "add_card_types", &add_type, "add_card_types")?;
    writable_choice(value, "add_subtypes", &subtypes, "add_subtypes")?;
    let keywords = attr(py, KEYS, "FIXED_CHARACTERISTIC_KEYWORDS")?;
    let add_words = union(
        &keywords,
        if version == 5 {
            &["Vanishing"]
        } else if version == 6 {
            &["Partner"]
        } else {
            &[]
        },
    )?;
    writable_choice(value, "add_keywords", &add_words, "add_keywords")?;
    let replacement_types = value.getattr("creature_subtypes")?;
    if !replacement_types.is_none() {
        let normalized = word_array(&replacement_types, &creature, "creature_subtypes")?;
        if !truth(&normalized)? {
            return Err(error(
                py,
                "A creature subtype replacement must be canonical and nonempty",
            ));
        }
        for subtype in normalized.try_iter()? {
            let subtype = subtype?;
            if !call(
                py,
                SUBTYPES,
                "canonical_creature_subtype",
                (&subtype,),
                None,
            )?
            .eq(&subtype)?
            {
                return Err(error(
                    py,
                    "A creature subtype replacement must be canonical and nonempty",
                ));
            }
        }
        set(value, "creature_subtypes", &normalized)?;
    }
    let color_replacement = value.getattr("colors")?;
    let color_add = value.getattr("add_colors")?;
    let color_names = tuple(
        py,
        &COLORS
            .chars()
            .map(|color| string(py, &color.to_string()))
            .collect::<Vec<_>>(),
    )?;
    if !color_replacement.is_none() {
        let normalized = word_array(&color_replacement, &color_names, "colors")?;
        if !normalized.eq(canonical_color(&normalized)?)? {
            return Err(error(py, "Copy colors must use canonical order"));
        }
        set(value, "colors", &normalized)?;
    }
    let normalized = word_array(&color_add, &color_names, "add_colors")?;
    if (version == COLOR_ADDITION_VERSION) != truth(&normalized)?
        || (version == COLOR_ADDITION_VERSION
            && (!color_replacement.is_none() || !normalized.eq(canonical_color(&normalized)?)?))
    {
        return Err(error(
            py,
            "Added copiable colors require the separate canonical additive exception",
        ));
    }
    set(value, "add_colors", &normalized)?;
    let supertype_scope = ("legendary", "snow").into_pyobject(py)?.into_any();
    let supertypes = word_array(
        &value.getattr("add_supertypes")?,
        &supertype_scope,
        "add_supertypes",
    )?;
    let expected = if version == 4 {
        supertypes.eq(("legendary", "snow"))?
    } else if matches!(version, 8 | 9 | LEGENDARY_COPY_VERSION) {
        supertypes.eq(("legendary",))?
    } else {
        !truth(&supertypes)?
    };
    if !expected || (truth(&supertypes)? && truth(&remove_legendary)?) {
        return Err(error(
            py,
            "Added copy supertypes require their exact exception version",
        ));
    }
    set(value, "add_supertypes", &supertypes)?;
    let raw_fragments = value.getattr("add_ability_fragments")?;
    if !sequence(&raw_fragments) || raw_fragments.len()? > if version == 5 { 3 } else { 2 } {
        return Err(error(py, "Copy grants require a bounded fragment array"));
    }
    let fragments = call(
        py,
        ABILITIES,
        "canonical_ability_fragments",
        (raw_fragments,),
        None,
    )?;
    if version == 4 {
        let changeling = call(
            py,
            "quorune.characteristic_fragments",
            "AllCreatureTypesCharacteristicDefinitionSpec",
            (),
            None,
        )?;
        if !is_empty(value, &["add_card_types", "add_subtypes", "add_keywords"])?
            || !all_none(value, &["creature_subtypes", "colors", "power"])?
            || !(!truth(&fragments)? || fragments.eq((changeling,))?)
        {
            return Err(error(
                py,
                "Legendary snow copy values only add their supertypes and changeling",
            ));
        }
    }
    if version == 6 {
        let legend = call(py, MODEL, "retained_legend_rule_fragment", (), None)?;
        if !is_empty(
            value,
            &["remove_legendary", "add_card_types", "add_subtypes"],
        )? || !all_none(value, &["creature_subtypes", "colors", "power"])?
            || !value.getattr("add_keywords")?.eq(("Partner",))?
            || !fragments.eq((legend,))?
        {
            return Err(error(
                py,
                "The retained ability exception requires exactly Partner and the controller's legend-rule exemption",
            ));
        }
    }
    if matches!(version, 8 | 9)
        && (!truth(&raw_name)?
            || !is_empty(value, &["add_card_types", "add_subtypes", "add_keywords"])?
            || !all_none(value, &["creature_subtypes", "colors", "power"])?)
    {
        return Err(error(
            py,
            "Named legendary copy requires the exact name and added supertype",
        ));
    }
    if version == LEGENDARY_COPY_VERSION
        && (!raw_name.is_none()
            || truth(&remove_legendary)?
            || truth(&remove_cost)?
            || truth(&retain)?
            || !card_types.is_none()
            || truth(&fragments)?
            || !is_empty(
                value,
                &[
                    "add_card_types",
                    "add_subtypes",
                    "add_keywords",
                    "add_colors",
                ],
            )?
            || !all_none(
                value,
                &["creature_subtypes", "colors", "power", "toughness"],
            )?)
    {
        return Err(error(
            py,
            "Legendary copy exception only adds the legendary supertype",
        ));
    }
    check_granted_copy(version, value, &fragments)?;
    let mut frozen = Vec::new();
    for fragment in fragments.try_iter()? {
        frozen.push(canonical_fragment_data(&fragment?)?);
    }
    set(value, "add_ability_fragments", &tuple(py, &frozen)?)
}

fn check_granted_copy(version: i64, value: &Value<'_>, fragments: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    if version == 9 && truth(fragments)? {
        return Err(error(
            py,
            "A named legendary occurrence copy cannot add other abilities",
        ));
    }
    if version == 8 {
        let granted = attr(
            py,
            "quorune.granted_activation_model",
            "GrantedActivatedAbilitySpec",
        )?;
        if fragments.len()? != 1 || !fragments.get_item(0)?.is_instance(&granted)? {
            return Err(error(
                py,
                "Named legendary copy requires its one paid return ability",
            ));
        }
        let ability = fragments.get_item(0)?;
        let mana = PyDict::new(py);
        for pair in ability.getattr("mana")?.try_iter()? {
            let pair = pair?;
            let count = pair.get_item(1)?;
            if truth(&count)? {
                mana.set_item(pair.get_item(0)?, count)?;
            }
        }
        if !ability.getattr("schema_version")?.eq(1)?
            || !ability.getattr("cost_text")?.eq("{2}{U}{U}")?
            || !mana.eq(fields!(py,"GENERIC"=>2,"U"=>2))?
            || !is_empty(&ability, &["tap_source", "sorcery_speed", "mana_ability"])?
        {
            return Err(error(
                py,
                "The copy return requires its ordinary paid activation",
            ));
        }
    }
    let entry_type = attr(
        py,
        "quorune.fixed_keyword_entry_counters",
        "FixedKeywordEntryCounterSpec",
    )?;
    let trigger_type = attr(py, ABILITIES, "GrantedTriggeredAbilitySpec")?;
    let mut entries = Vec::new();
    let mut triggers = Vec::new();
    for fragment in fragments.try_iter()? {
        let fragment = fragment?;
        if fragment.is_instance(&entry_type)? {
            entries.push(fragment.clone());
        }
        if fragment.is_instance(&trigger_type)? {
            triggers.push(fragment);
        }
    }
    if version == 5 {
        let expected = entry_type.call1(("vanishing", 3))?;
        let events = PySet::empty(py)?;
        let keys = PySet::empty(py)?;
        let mut versions = true;
        for trigger in &triggers {
            events.add(trigger.getattr("event")?)?;
            keys.add(trigger.getattr("semantic_key")?)?;
            versions &= trigger.getattr("schema_version")?.eq(1)?;
        }
        if !is_empty(
            value,
            &["remove_legendary", "add_card_types", "add_subtypes"],
        )? || !all_none(value, &["creature_subtypes", "colors", "power"])?
            || !value.getattr("add_keywords")?.eq(("Vanishing",))?
            || !tuple(py, &entries)?.eq((expected,))?
            || triggers.len() != 2
            || !events.eq(PySet::new(py, ["step.begin", "counter.removed"])?)?
            || !versions
            || keys.len() != 2
        {
            return Err(error(
                py,
                "The Vanishing copy exception requires its fixed entry and two distinct triggers",
            ));
        }
    } else if !entries.is_empty() {
        return Err(error(
            py,
            "Copied keyword entry counters require version five",
        ));
    }
    Ok(())
}

fn list_if<'py>(py: Python<'py>, obj: &Value<'py>) -> PyResult<Value<'py>> {
    if obj.is_none() {
        return Ok(obj.clone());
    }
    Ok(PyList::new(py, values(obj)?)?.into_any())
}
fn freeze<'py>(field: &Value<'py>) -> PyResult<Value<'py>> {
    call(field.py(), IMMUTABLE, "thaw_value", (field,), None)
}
fn deep<'py>(field: &Value<'py>) -> PyResult<Value<'py>> {
    call(field.py(), "copy", "deepcopy", (field,), None)
}

fn exception_wire<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    let py = owner.py();
    let version: i64 = owner.getattr("schema_version")?.extract()?;
    let base = fields!(py,"schema_version"=>version,"remove_legendary"=>owner.getattr("remove_legendary")?);
    for field in [
        "add_card_types",
        "add_subtypes",
        "creature_subtypes",
        "colors",
        "add_keywords",
    ] {
        base.set_item(field, list_if(py, &owner.getattr(field)?)?)?;
    }
    for field in ["power", "toughness"] {
        base.set_item(field, owner.getattr(field)?)?;
    }
    let data = owner
        .getattr("add_ability_fragments")?
        .try_iter()?
        .map(|part| freeze(&part?))
        .collect::<PyResult<Vec<_>>>()?;
    base.set_item("add_ability_fragments", PyList::new(py, data)?)?;
    if matches!(version, 2 | 3) {
        base.set_item("remove_mana_cost", owner.getattr("remove_mana_cost")?)?;
    }
    if version == 3 {
        base.set_item("name", owner.getattr("name")?)?;
        base.set_item("card_types", list_if(py, &owner.getattr("card_types")?)?)?;
        base.set_item("retain_source_stats", owner.getattr("retain_source_stats")?)?;
    }
    if matches!(version, 4 | 8 | 9 | LEGENDARY_COPY_VERSION) {
        base.set_item(
            "add_supertypes",
            list_if(py, &owner.getattr("add_supertypes")?)?,
        )?;
    }
    if matches!(version, 8 | 9) {
        base.set_item("name", owner.getattr("name")?)?;
    }
    if version == COLOR_ADDITION_VERSION {
        base.set_item("add_colors", list_if(py, &owner.getattr("add_colors")?)?)?;
    }
    Ok(base.into_any())
}
fn read_exception<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let message = "Copy exceptions have a closed complete schema";
    if !map(value)? {
        return Err(error(py, message));
    }
    let version = get(value, "schema_version")?;
    let mut required = EXCEPTION_FIELDS.to_vec();
    if permitted(&version, &[2, 3])? {
        required.push("remove_mana_cost");
    }
    if version.eq(3)? {
        required.extend(["name", "card_types", "retain_source_stats"]);
    }
    if permitted(&version, &[4, 8, 9, LEGENDARY_COPY_VERSION])? {
        required.push("add_supertypes");
    }
    if permitted(&version, &[8, 9])? {
        required.push("name");
    }
    if version.eq(COLOR_ADDITION_VERSION)? {
        required.push("add_colors");
    }
    if !exact_fields(value, &required)? {
        return Err(error(py, message));
    }
    let kwargs = dict_copy(value)?;
    class.call((), Some(&kwargs)).map_err(|cause| {
        if !cause.is_instance_of::<PyTypeError>(py) {
            return cause;
        }
        let wrapped = error(py, "Copy exception fields are malformed");
        wrapped.set_cause(py, Some(cause));
        wrapped
    })
}

fn sort<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), "builtins", "sorted", (value,), None)
}
fn merge_set(set: &Bound<'_, PySet>, entries: &Value<'_>) -> PyResult<()> {
    for entry in entries.try_iter()? {
        set.add(entry?)?;
    }
    Ok(())
}
fn remove_terms(set: &Bound<'_, PySet>, entries: &Value<'_>) -> PyResult<()> {
    for entry in entries.try_iter()? {
        set.discard(entry?)?;
    }
    Ok(())
}
fn title_parts(value: &Value<'_>) -> PyResult<Vec<String>> {
    value
        .try_iter()?
        .map(|item| item?.call_method0("title")?.extract())
        .collect()
}

fn apply_types<'py>(original: &Bound<'py, PyDict>, exception: &Value<'py>) -> PyResult<()> {
    let py = original.py();
    let line = get(original.as_any(), "type_line")?;
    let text = if truth(&line)? {
        call(py, "builtins", "str", (line,), None)?
    } else {
        string(py, "")
    };
    let parts = call(py, LAYERS, "type_parts", (text,), None)?;
    let mut types = PySet::new(py, values(&parts.get_item(0)?)?)?;
    let subtypes = PySet::new(py, values(&parts.get_item(1)?)?)?;
    let supertypes = PySet::new(py, values(&parts.get_item(2)?)?)?;
    let remove = flag(exception, "remove_legendary")?;
    if remove {
        supertypes.discard("legendary")?;
    }
    let replacements = exception.getattr("card_types")?;
    if !replacements.is_none() {
        types = PySet::new(py, values(&replacements)?)?;
        let artifacts = attr(py, "quorune.copy_value_types", "ARTIFACT_SUBTYPES")?;
        for term in values(subtypes.as_any())? {
            if !types.contains("artifact")? || !artifacts.contains(&term)? {
                subtypes.discard(term)?;
            }
        }
    }
    let addition = exception.getattr("add_card_types")?;
    let subtype_addition = exception.getattr("add_subtypes")?;
    merge_set(&types, &addition)?;
    let subtype_replacement = exception.getattr("creature_subtypes")?;
    if !subtype_replacement.is_none() {
        remove_terms(&subtypes, &attr(py, SUBTYPES, "CREATURE_SUBTYPES")?)?;
        merge_set(&subtypes, &subtype_replacement)?;
    }
    // The color-additive departure recipe adds creature subtypes without
    // promoting noncreature copiable values to a creature card type.
    let can_carry_creature_subtype = !exception
        .getattr("schema_version")?
        .eq(COLOR_ADDITION_VERSION)?
        || types.contains("creature")?
        || types.contains("kindred")?;
    for term in subtype_addition.try_iter()? {
        let term = term?;
        if can_carry_creature_subtype && (!term.eq("cave")? || types.contains("land")?) {
            subtypes.add(term)?;
        }
    }
    let additions = exception.getattr("add_supertypes")?;
    if truth(&additions)? {
        merge_set(&supertypes, &additions)?;
        let data = fields!(py,"card_types"=>types,"subtypes"=>sort(subtypes.as_any())?,"supertypes"=>supertypes);
        original.set_item(
            "type_line",
            call(py, LAYERS, "render_layered_type_line", (data,), None)?,
        )?;
    } else if !replacements.is_none()
        || remove
        || truth(&addition)?
        || truth(&subtype_addition)?
        || !subtype_replacement.is_none()
    {
        let mut lhs = title_parts(&sort(supertypes.as_any())?)?;
        for field in [
            "kindred",
            "artifact",
            "battle",
            "creature",
            "enchantment",
            "instant",
            "land",
            "planeswalker",
            "sorcery",
        ] {
            if types.contains(field)? {
                lhs.push(string(py, field).call_method0("title")?.extract()?);
            }
        }
        let rhs = title_parts(&sort(subtypes.as_any())?)?;
        let type_line = lhs.join(" ");
        original.set_item(
            "type_line",
            if rhs.is_empty() {
                type_line
            } else {
                format!("{type_line} — {}", rhs.join(" "))
            },
        )?;
    }
    Ok(())
}

fn adjusted_colors<'py>(original: &Bound<'py, PyDict>, exception: &Value<'py>) -> PyResult<bool> {
    let py = original.py();
    let replacements = exception.getattr("colors")?;
    let add = exception.getattr("add_colors")?;
    if replacements.is_none() && !truth(&add)? {
        return Ok(false);
    }
    let output = if replacements.is_none() {
        let prior = original.call_method1("get", ("colors", tuple(py, &[])?))?;
        let merged = PySet::new(py, values(&prior)?)?;
        merge_set(&merged, &add)?;
        canonical_color(merged.as_any())?
    } else {
        replacements
    };
    original.set_item("colors", list_if(py, &output)?)?;
    original.call_method1("pop", ("color_indicator", py.None()))?;
    Ok(true)
}

// CR 707.9d applies to the model's definitions only. An additive type
// exception doesn't replace any type, and a +N/+N modifier isn't a CDA.
struct CopyDefinitionMask {
    stats: bool,
    colors: bool,
    creature_types: bool,
    land_types: bool,
}

impl CopyDefinitionMask {
    fn suppresses(&self, kind: &Value<'_>) -> PyResult<bool> {
        Ok((self.stats && kind.eq("query_power_toughness_definition")?)
            || (self.colors
                && (kind.eq("colorless_characteristic_definition")?
                    || kind.eq("all_colors_characteristic_definition")?))
            || (self.creature_types
                && (kind.eq("all_creature_types_characteristic_definition")?
                    || kind.eq("fixed_creature_subtypes_definition")?))
            || (self.land_types && kind.eq("all_nonbasic_land_types_definition")?))
    }

    fn suppresses_keyword(&self, word: &str) -> bool {
        (self.colors && word == "devoid") || (self.creature_types && word == "changeling")
    }
}

fn apply_exception<'py>(original: &Value<'py>, exception: &Value<'py>) -> PyResult<Value<'py>> {
    let py = original.py();
    let data = deep(dict_copy(original)?.as_any())?.cast_into::<PyDict>()?;
    if flag(exception, "retain_source_stats")? {
        return Err(error(
            py,
            "Entry source stats must be resolved before applying a copy exception",
        ));
    }
    let name = exception.getattr("name")?;
    if !name.is_none() {
        data.set_item("name", name)?;
    }
    if flag(exception, "remove_mana_cost")? {
        data.set_item("mana_cost", "")?;
        data.set_item("mana_value", 0)?;
    }
    apply_types(&data, exception)?;
    let power = exception.getattr("power")?;
    let stats = !power.is_none();
    if stats {
        data.set_item("power", power.str()?)?;
        data.set_item("toughness", exception.getattr("toughness")?.str()?)?;
    }
    // The sole admitted card-type replacement is artifact only. It
    // discards both creature and land subtypes, unlike a creature reset.
    let artifact_only = !exception.getattr("card_types")?.is_none();
    let mask = CopyDefinitionMask {
        stats,
        colors: adjusted_colors(&data, exception)?,
        creature_types: artifact_only || !exception.getattr("creature_subtypes")?.is_none(),
        land_types: artifact_only,
    };
    let fragments = data.call_method1("get", ("ability_fragments", tuple(py, &[])?))?;
    if !sequence(&fragments) {
        return Err(error(py, "Copied ability fragments are unavailable"));
    }
    let mut included = Vec::new();
    for fragment in fragments.try_iter()? {
        let fragment = fragment?;
        if !map(&fragment)? {
            return Err(error(py, "Copied ability fragments are unavailable"));
        }
        let kind = get(&fragment, "kind")?;
        if mask.suppresses(&kind)? {
            continue;
        }
        included.push(deep(dict_copy(&fragment)?.as_any())?);
    }
    for fragment in exception.getattr("add_ability_fragments")?.try_iter()? {
        included.push(freeze(&fragment?)?);
    }
    data.set_item("ability_fragments", PyList::new(py, included)?)?;
    let words = data.call_method1("get", ("keywords", tuple(py, &[])?))?;
    let added = exception.getattr("add_keywords")?;
    let mut accepted = Vec::new();
    let mut has_changeling = false;
    for keyword in words.try_iter()? {
        let keyword = keyword?;
        let normalized: String = call(py, "builtins", "str", (&keyword,), None)?
            .call_method0("casefold")?
            .extract()?;
        if mask.suppresses_keyword(&normalized) {
            continue;
        }
        has_changeling |= normalized == "changeling";
        accepted.push(keyword);
    }
    if exception.getattr("schema_version")?.eq(4)?
        && flag(exception, "add_ability_fragments")?
        && !has_changeling
    {
        accepted.push(string(py, "Changeling"));
    }
    accepted.extend(values(&added)?);
    let keys = py
        .get_type::<PyDict>()
        .call_method1("fromkeys", (tuple(py, &accepted)?,))?;
    data.set_item("keywords", PyList::new(py, values(&keys)?)?)?;
    for (module, field, exceptions, error_text) in [
        (
            "quorune.shared_type_doors",
            "SHARED_TYPE_COPY_FIELD",
            "SHARED_TYPE_COPY_EXCEPTIONS",
            "Shared type copy exceptions must be an array",
        ),
        (
            "quorune.defined_token_faces",
            "DEFINED_TOKEN_FACES_FIELD",
            "DEFINED_TOKEN_COPY_EXCEPTIONS_FIELD",
            "Defined token copy exceptions must be an array",
        ),
    ] {
        if !data.contains(attr(py, module, field)?)? {
            continue;
        }
        let out = attr(py, module, exceptions)?;
        let existing = data.call_method1("get", (&out, tuple(py, &[])?))?;
        if !sequence(&existing) {
            return Err(error(py, error_text));
        }
        let mut entries = values(&deep(&existing)?)?;
        entries.push(exception_wire(exception)?);
        data.set_item(out, PyList::new(py, entries)?)?;
    }
    Ok(data.into_any())
}

#[pyclass]
pub(crate) struct TokenCopyExceptions;

#[pymethods]
impl TokenCopyExceptions {
    #[staticmethod]
    fn validate(value: &Value<'_>) -> PyResult<()> {
        exception_validate(value)
    }
    #[staticmethod]
    fn to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
        exception_wire(value)
    }
    #[staticmethod]
    fn from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        read_exception(class, value)
    }
    #[staticmethod]
    fn apply_copy_exception<'py>(
        model: &Value<'py>,
        exception: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        apply_exception(model, exception)
    }
}
