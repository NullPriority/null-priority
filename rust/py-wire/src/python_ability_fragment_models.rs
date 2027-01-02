//! Portable descriptor validation for registered type-owned ability fragments.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PySet, PyString, PyTuple};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, fields, get, map, string, truth, tuple, values,
};

const MODEL: &str = "quorune.ability_fragments";
const GRANTS: &str = "quorune.granted_activation_model";
const EVAL: &str = "quorune.continuous_effect_model";

fn error(py: Python<'_>, message: &str) -> PyErr {
    match attr(py, MODEL, "AbilityFragmentError").and_then(|class| class.call1((message,))) {
        Ok(value) => PyErr::from_value(value),
        Err(error) => error,
    }
}

fn enum_token<'py>(
    owner: &Value<'py>,
    enum_class: &str,
    raw: &Value<'py>,
    descriptive: &str,
) -> PyResult<Value<'py>> {
    let py = owner.py();
    attr(py, MODEL, enum_class)?.call1((raw,)).map_err(|cause| {
        if !cause.is_instance_of::<PyValueError>(py) {
            return cause;
        }
        let wrapped = error(py, &format!("Unsupported {descriptive} kind"));
        wrapped.set_cause(py, Some(cause));
        wrapped
    })
}

fn is_int(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn is_exact_text(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyString>())
}

fn read_attribute_collection<'py>(
    owner: &Value<'py>,
    keys: &[&str],
) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(owner.py());
    for key in keys {
        result.set_item(key, owner.getattr(*key)?)?;
    }
    Ok(result)
}

fn valid_versions(value: &Value<'_>, min: i64, max: i64) -> PyResult<bool> {
    Ok(is_int(value) && value.ge(min)? && value.le(max)?)
}

fn source_version(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.eq(4)? || value.eq(5)?)
}

fn names(category: &str) -> (&'static str, &'static str) {
    match category {
        "combat" => ("combat keyword-trigger", "CombatKeywordTriggerKind"),
        "damage" => ("damage keyword-trigger", "DamageKeywordTriggerKind"),
        _ => ("spell-cast keyword-trigger", "SpellCastKeywordTriggerKind"),
    }
}

fn trigger_validate(value: &Value<'_>, category: &str) -> PyResult<()> {
    let py = value.py();
    let (phrase, domain) = names(category);
    if !valid_versions(&value.getattr("schema_version")?, 1, 1)? {
        return Err(error(
            py,
            &format!("Unsupported {phrase} fragment schema version"),
        ));
    }
    let kind = value.getattr("kind")?;
    let cls = attr(py, MODEL, domain)?;
    if !kind.is_instance(&cls)? {
        return Err(error(py, &format!("Unsupported {phrase} kind")));
    }
    let amount = value.getattr("amount")?;
    if category != "spell" && (!is_int(&amount) || !amount.gt(0)?) {
        let label = if category == "combat" {
            "Combat"
        } else {
            "Damage"
        };
        return Err(error(
            py,
            &format!("{label} keyword-trigger amounts must be positive integers"),
        ));
    }
    if category != "damage"
        && !(category == "combat"
            && (kind.eq(cls.getattr("BUSHIDO")?)? || kind.eq(cls.getattr("RAMPAGE")?)?))
        && (!is_int(&amount) || !amount.eq(1)?)
    {
        return Err(error(
            py,
            &format!(
                "Each {} instance has amount 1",
                kind.getattr("value")?.str()?
            ),
        ));
    }
    Ok(())
}

fn trigger_from_dict<'py>(
    class: &Value<'py>,
    value: &Value<'py>,
    category: &str,
) -> PyResult<Value<'py>> {
    let py = value.py();
    let (kind, domain) = names(category);
    let label = match category {
        "combat" => "Combat",
        "damage" => "Damage",
        _ => "Spell-cast",
    };
    if !map(value)? || !exact_fields(value, &["schema_version", "kind", "amount"])? {
        return Err(error(
            py,
            &format!("{label} keyword-trigger fragments have a closed schema"),
        ));
    }
    let token = get(value, "kind")?;
    if !token.is_instance_of::<PyString>() {
        return Err(error(
            py,
            &format!("{label} keyword-trigger kind must be a string"),
        ));
    }
    let kwargs = fields!(py, "schema_version" => get(value, "schema_version")?, "kind" => enum_token(class, domain, &token, kind)?,
                         "amount" => get(value, "amount")?);
    class.call((), Some(&kwargs))
}

fn activation_validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let scope = value.getattr("scope")?;
    if !is_exact_text(&scope) || (!scope.eq("all")? && !scope.eq("nonmana")?) {
        return Err(error(
            py,
            "Activation prohibitions require all or nonmana scope",
        ));
    }
    let version = value.getattr("schema_version")?;
    if !valid_versions(&version, 1, 2)?
        || !value
            .getattr("relation")?
            .eq(if version.eq(1)? { "self" } else { "attached" })?
    {
        return Err(error(
            py,
            "Activation-prohibition schema version is unsupported",
        ));
    }
    Ok(())
}

fn static_validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    let event = value.getattr("event")?;
    if !valid_versions(&version, 1, 3)? {
        return Err(error(
            py,
            "Unsupported static-component fragment schema version",
        ));
    }
    if (version.eq(1)? && !event.is_none())
        || (version.eq(2)? && !event.eq(attr(py, MODEL, "GRANTED_STATIC_COST_EVENT")?)?)
        || (version.eq(3)? && !event.eq(attr(py, MODEL, "GRANTED_STATIC_CHARACTERISTIC_EVENT")?)?)
    {
        return Err(error(
            py,
            "Granted static component requires its closed cost event",
        ));
    }
    let ts = value.getattr("grant_timestamp")?;
    if !ts.is_none() && (!version.eq(3)? || !is_int(&ts) || ts.lt(0)?) {
        return Err(error(
            py,
            "Only version3 characteristic grants carry a nonnegative grant timestamp",
        ));
    }
    let key = value.getattr("semantic_key")?;
    if !is_exact_text(&key) || key.len()? == 0 || !key.eq(key.call_method0("strip")?)? {
        return Err(error(
            py,
            "Static-component semantic keys must be nonempty canonical strings",
        ));
    }
    Ok(())
}

fn granted_trigger_validate(value: &Value<'_>) -> PyResult<()> {
    let py = value.py();
    let version = value.getattr("schema_version")?;
    if !valid_versions(&version, 1, 5)? {
        return Err(error(
            py,
            "Unsupported granted triggered-ability schema version",
        ));
    }
    let cipher = value.getattr("cipher_card_ref")?;
    let event = value.getattr("event")?;
    if version.eq(2)? {
        if !is_exact_text(&cipher)
            || cipher.len()? == 0
            || !value.getattr("semantic_key")?.eq("builtin:cipher")?
            || !event.eq("damage.dealt.self")?
        {
            return Err(error(
                py,
                "Version-two granted triggers require their Cipher identity",
            ));
        }
    } else if !cipher.is_none() {
        return Err(error(py, "Cipher identity requires its own grant version"));
    }
    let payment = value.getattr("granting_attachment_payment")?;
    if version.eq(3)? {
        if !event.eq("creature.attacks")?
            || !payment.is_instance(&attr(py, GRANTS, "GrantingAttachmentPayment")?)?
            || !payment
                .getattr("kind")?
                .is(&attr(py, GRANTS, "GrantingAttachmentPaymentKind")?.getattr("SACRIFICE")?)
        {
            return Err(error(
                py,
                "A granting Equipment sacrifice requires its attack trigger",
            ));
        }
    } else if !payment.is_none() {
        return Err(error(
            py,
            "Granting Equipment payment requires its own grant version",
        ));
    }
    if version.eq(4)? && !event.eq("permanent.tap")? && !event.eq("permanent.untap")? {
        return Err(error(
            py,
            "An individually limited grant requires a tap-state trigger",
        ));
    }
    if version.eq(5)? && !event.eq("creature.attacks")? {
        return Err(error(
            py,
            "An attachment-count grant requires its source attack trigger",
        ));
    }
    let source = value.getattr("granting_source")?;
    if !source.is_none()
        && (!source_version(&version)?
            || !source.is_instance(&attr(py, EVAL, "ContinuousObjectIdentity")?)?)
    {
        return Err(error(
            py,
            "A provider-scoped grant requires its bound identity and fragment version",
        ));
    }
    let setter = attr(py, "builtins", "object")?.getattr("__setattr__")?;
    for key in ["ability_id", "semantic_key", "event", "label"] {
        let field = value.getattr(key)?;
        if !field.is_instance_of::<PyString>() {
            return Err(error(py, &format!("{key} must be a nonempty string")));
        }
        let canonical = field.call_method0("strip")?;
        if !truth(&canonical)? {
            return Err(error(py, &format!("{key} must be a nonempty string")));
        }
        setter.call1((value, key, canonical))?;
    }
    Ok(())
}

fn granted_trigger_to_dict<'py>(owner: &Value<'py>) -> PyResult<Value<'py>> {
    let py = owner.py();
    let fields = read_attribute_collection(
        owner,
        &[
            "schema_version",
            "ability_id",
            "semantic_key",
            "event",
            "label",
        ],
    )?;
    if owner.getattr("schema_version")?.eq(2)? {
        fields.set_item("cipher_card_ref", owner.getattr("cipher_card_ref")?)?;
    }
    let payment_field: String = attr(py, GRANTS, "GRANTING_ATTACHMENT_PAYMENT_FIELD")?.extract()?;
    for (field, attribute) in [
        (&*payment_field, "granting_attachment_payment"),
        ("granting_source", "granting_source"),
    ] {
        let value = owner.getattr(attribute)?;
        if !value.is_none() {
            fields.set_item(field, value.call_method0("to_dict")?)?;
        }
    }
    Ok(fields.into_any())
}

fn granted_trigger_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let message = "Granted triggered-ability fragments have a closed schema";
    if !map(value)? {
        return Err(error(py, message));
    }
    let version = get(value, "schema_version")?;
    let payment: String = attr(py, GRANTS, "GRANTING_ATTACHMENT_PAYMENT_FIELD")?.extract()?;
    let mut expected = vec![
        "schema_version",
        "ability_id",
        "semantic_key",
        "event",
        "label",
    ];
    if version.eq(2)? {
        expected.push("cipher_card_ref");
    }
    if version.eq(3)? {
        expected.push(&payment);
    }
    if source_version(&version)? && value.contains("granting_source")? {
        expected.push("granting_source");
    }
    if !exact_fields(value, &expected)? {
        return Err(error(py, message));
    }
    let kwargs = dict_copy(value)?;
    if kwargs.contains(&payment)? {
        kwargs.set_item(
            &payment,
            attr(py, GRANTS, "GrantingAttachmentPayment")?
                .call_method1("from_dict", (get(value, &payment)?,))?,
        )?;
    }
    if kwargs.contains("granting_source")? {
        kwargs.set_item(
            "granting_source",
            attr(py, EVAL, "ContinuousObjectIdentity")?
                .call_method1("from_dict", (get(value, "granting_source")?,))?,
        )?;
    }
    class.call((), Some(&kwargs))
}

#[pyclass]
pub(crate) struct AbilityFragmentModels;

#[pymethods]
impl AbilityFragmentModels {
    #[staticmethod]
    fn is_exiled_artifact_angel_match_protection(text: &str) -> bool {
        text.replace('’', "'").eq_ignore_ascii_case(concat!(
            "{W}{W}{W}, {T}, Exile The Book of Exalted Deeds: Put an enlightened counter on target Angel. ",
            "It gains \"You can't lose the game and your opponents can't win the game.\" Activate only as a sorcery."
        ))
    }

    #[staticmethod]
    fn is_controlled_creature_and_aura_dual_recipient_modifier(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "This creature and enchanted creature each get +1/+1 for each creature you control ",
            "and +1/+1 for each Aura you control."
        ))
    }

    #[staticmethod]
    fn is_graveyard_creature_dual_recipient_modifier(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "This creature and enchanted creature each get +X/+X, ",
            "where X is the number of creature cards in all graveyards."
        ))
    }

    #[staticmethod]
    fn other_nontoken_creature_fabricate_grant(text: &str) -> Option<u32> {
        let normalized = text.trim().to_ascii_lowercase();
        let count = normalized
            .strip_prefix("other nontoken creatures you control have fabricate ")?
            .strip_suffix('.')?;
        if count.starts_with('0') || !count.bytes().all(|digit| digit.is_ascii_digit()) {
            return None;
        }
        count.parse().ok()
    }

    #[staticmethod]
    fn is_controlled_creature_myriad_grant(text: &str) -> bool {
        text.eq_ignore_ascii_case("Creatures you control have myriad.")
    }

    #[staticmethod]
    fn validate(value: &Value<'_>, family: &str) -> PyResult<()> {
        match family {
            "activation" => activation_validate(value),
            "static" => static_validate(value),
            "granted" => granted_trigger_validate(value),
            _ => trigger_validate(value, family),
        }
    }
    #[staticmethod]
    fn to_dict<'py>(value: &Value<'py>, family: &str) -> PyResult<Value<'py>> {
        let result = match family {
            "activation" => {
                let fields = read_attribute_collection(value, &["schema_version", "scope"])?;
                if value.getattr("schema_version")?.eq(2)? {
                    fields.set_item("relation", value.getattr("relation")?)?;
                }
                fields
            }
            "static" => {
                let fields = read_attribute_collection(value, &["schema_version", "semantic_key"])?;
                let version = value.getattr("schema_version")?;
                if version.eq(2)? || version.eq(3)? {
                    fields.set_item("event", value.getattr("event")?)?;
                }
                if version.eq(3)? {
                    fields.set_item("grant_timestamp", value.getattr("grant_timestamp")?)?;
                }
                fields
            }
            "granted" => return granted_trigger_to_dict(value),
            _ => {
                let fields = read_attribute_collection(value, &["schema_version", "amount"])?;
                fields.set_item("kind", value.getattr("kind")?.getattr("value")?)?;
                fields
            }
        };
        Ok(result.into_any())
    }
    #[staticmethod]
    fn from_dict<'py>(
        class: &Value<'py>,
        value: &Value<'py>,
        family: &str,
    ) -> PyResult<Value<'py>> {
        let py = value.py();
        match family {
            "activation" => {
                let message = "Activation-prohibition fragments have a closed schema";
                if !map(value)? {
                    return Err(error(py, message));
                }
                let expected: &[&str] = if get(value, "schema_version")?.eq(2)? {
                    &["schema_version", "scope", "relation"]
                } else {
                    &["schema_version", "scope"]
                };
                if !exact_fields(value, expected)? {
                    return Err(error(py, message));
                }
            }
            "static" => {
                let message = "Static-component fragments have a closed schema";
                if !map(value)? {
                    return Err(error(py, message));
                }
                let version = get(value, "schema_version")?;
                let mut expected = vec!["schema_version", "semantic_key"];
                if version.eq(2)? || version.eq(3)? {
                    expected.push("event");
                }
                if version.eq(3)? {
                    expected.push("grant_timestamp");
                }
                if !exact_fields(value, &expected)? {
                    return Err(error(py, message));
                }
            }
            "granted" => return granted_trigger_from_dict(class, value),
            _ => return trigger_from_dict(class, value, family),
        }
        class.call((), Some(&dict_copy(value)?))
    }
    #[staticmethod]
    fn capability_id<'py>(value: &Value<'py>, family: &str) -> PyResult<Value<'py>> {
        let py = value.py();
        let version = value.getattr("schema_version")?;
        if family == "activation" {
            return Ok(if version.eq(2)? {
                string(py, "activation.restriction.attached_static_rule")
            } else {
                py.None().into_bound(py)
            });
        }
        if version.eq(2)? {
            attr(py, MODEL, "GRANTED_STATIC_COST_CAPABILITY")
        } else if version.eq(3)? {
            attr(py, MODEL, "GRANTED_STATIC_CHARACTERISTIC_CAPABILITY")
        } else {
            Ok(py.None().into_bound(py))
        }
    }
    #[staticmethod]
    fn filter_by_type<'py>(fragments: &Value<'py>, class: &Value<'py>) -> PyResult<Value<'py>> {
        let py = fragments.py();
        let mut effective = Vec::new();
        for fragment in fragments.try_iter()? {
            let fragment = fragment?;
            if fragment.is_instance(class)? {
                effective.push(fragment);
            }
        }
        tuple(py, &effective)
    }
    /// Select an event from the canonical detached grant sequence. A custom
    /// type or descriptor sends the caller through its live adapter instead.
    #[staticmethod]
    fn grants_for_event<'py>(
        grants: &Bound<'py, PyTuple>,
        class: &Value<'py>,
        event: &Bound<'py, PyString>,
    ) -> PyResult<Option<Bound<'py, PyTuple>>> {
        let event = event.to_str()?;
        let mut matching = Vec::new();
        for grant in grants.iter() {
            if !grant.get_type().is(class) {
                return Ok(None);
            }
            let name = grant.getattr(pyo3::intern!(grant.py(), "event"))?;
            let Ok(name) = name.cast_exact::<PyString>() else {
                return Ok(None);
            };
            let Ok(name) = name.to_str() else {
                return Ok(None);
            };
            if name.strip_suffix(".self").unwrap_or(name) == event {
                matching.push(grant);
            }
        }
        PyTuple::new(grants.py(), matching).map(Some)
    }

    #[staticmethod]
    fn static_keyword_scope_keywords<'py>(fragments: &Value<'py>) -> PyResult<Value<'py>> {
        let py = fragments.py();
        let fragments = call(py, MODEL, "canonical_ability_fragments", (fragments,), None)?;
        let class = attr(py, MODEL, "StaticComponentScopeSpec")?;
        let unique = PySet::empty(py)?;
        for fragment in fragments.try_iter()? {
            let fragment = fragment?;
            if fragment.is_instance(&class)? {
                for word in fragment.getattr("keywords")?.try_iter()? {
                    unique.add(word?)?;
                }
            }
        }
        let kwargs = fields!(py, "key" => py.get_type::<PyString>().getattr("casefold")?);
        let result = call(py, "builtins", "sorted", (unique,), Some(&kwargs))?;
        Ok(PyTuple::new(py, values(&result)?)?.into_any())
    }
}
