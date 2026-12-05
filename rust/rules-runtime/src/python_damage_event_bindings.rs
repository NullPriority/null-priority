//! Closed damage trigger binding over the existing committed event vocabulary.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

type Value<'py> = Bound<'py, PyAny>;
type Binding<'py> = PyResult<Option<Value<'py>>>;

const DAMAGE_MECHANIC: &str = "trigger-event-normalized-damage";
const PUBLIC_DAMAGE_TEMPLATE: &str = "fixed-counter-public-damage-trigger-v1";

fn fold(value: &Value<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}

fn damage_binding<'py>(
    py: Python<'py>,
    variant: Value<'py>,
    body: Value<'py>,
    template: Value<'py>,
    condition: Value<'py>,
    capabilities: Option<Value<'py>>,
) -> Binding<'py> {
    let binding = py
        .import("quorune.compiler.fixed_public_event_trigger_bindings")?
        .getattr("_spec")?;
    let kwargs = PyDict::new(py);
    kwargs.set_item("condition", condition)?;
    if let Some(capability) = capabilities {
        kwargs.set_item("capabilities", PyTuple::new(py, [capability])?)?
    }
    Ok(Some(binding.call(
        ("damage.dealt", variant, body, template, DAMAGE_MECHANIC),
        Some(&kwargs),
    )?))
}

fn ordinary_binding<'py>(
    py: Python<'py>,
    variant: &str,
    body: Value<'py>,
    template: &str,
    condition: Value<'py>,
) -> Binding<'py> {
    damage_binding(
        py,
        PyString::new(py, variant).into_any(),
        body,
        PyString::new(py, template).into_any(),
        condition,
        None,
    )
}

fn rule_condition<'py>(py: Python<'py>, module: &str, method: &str) -> PyResult<Value<'py>> {
    py.import(module)?.call_method0(method)
}

fn condition<'py>(
    py: Python<'py>,
    field: &str,
    operation: &str,
    value: Value<'py>,
) -> PyResult<Value<'py>> {
    let row = PyDict::new(py);
    row.set_item("field", field)?;
    row.set_item("op", operation)?;
    row.set_item("value", value)?;
    Ok(row.into_any())
}

fn string_condition<'py>(
    py: Python<'py>,
    field: &str,
    operation: &str,
    value: &str,
) -> PyResult<Value<'py>> {
    condition(py, field, operation, PyString::new(py, value).into_any())
}

fn all_conditions<'py>(py: Python<'py>, conditions: Vec<Value<'py>>) -> PyResult<Value<'py>> {
    py.import("quorune.compiler.fixed_public_event_trigger_bindings")?
        .getattr("_all_conditions")?
        .call1(PyTuple::new(py, conditions)?)
}

struct Grammar<'py> {
    py: Python<'py>,
    regex: Bound<'py, PyModule>,
    ignore_case: Value<'py>,
}

impl<'py> Grammar<'py> {
    fn new(py: Python<'py>) -> PyResult<Self> {
        let regex = py.import("quorune.compiler.regex_working_set")?;
        let ignore_case = regex.getattr("I")?;
        Ok(Self {
            py,
            regex,
            ignore_case,
        })
    }

    fn exact(&self, text: &str, pattern: &str) -> Binding<'py> {
        let matched = self
            .regex
            .call_method1("fullmatch", (pattern, text, &self.ignore_case))?;
        Ok((!matched.is_none()).then_some(matched))
    }

    fn dealer_response(&self, text: &str) -> Binding<'py> {
        let Some(matched) = self.exact(text, r"Whenever a (?P<kind>creature|permanent|Human) deals (?P<combat>combat )?damage to you, (?P<body>.+)")? else {
            return Ok(None);
        };
        let kind = fold(&matched.get_item("kind")?)?;
        let combat = matched.get_item("combat")?.is_truthy()?;
        let body = matched.get_item("body")?;
        let normalized = body.call_method1("replace", ("’", "'"))?;
        let variant = match (kind.as_str(), combat, fold(&normalized)?.as_str()) {
            ("creature", false, "destroy it.") => "damage_creature_destroy",
            ("human", false, "destroy it.") => "damage_human_destroy",
            ("permanent", false, "return it to its owner's hand.") => "damage_permanent_return",
            (
                "creature",
                true,
                "destroy that creature. create a 1/1 white and black spirit creature token with flying.",
            ) => "combat_damage_creature_destroy_token",
            _ => return Ok(None),
        };
        let condition = self
            .py
            .import("quorune.rules.occurrence_object_results")?
            .call_method1("damage_dealer_result_condition", (variant,))?;
        ordinary_binding(
            self.py,
            variant,
            body,
            "fixed-counter-public-damage-dealer-response-v1",
            condition,
        )
    }

    fn opposed_result(&self, text: &str, sacrifice: bool) -> Binding<'py> {
        let (pattern, template) = if sacrifice {
            (
                r"Whenever a source an opponent controls deals damage to you, (?P<body>that player sacrifices a permanent of their choice\.)",
                "fixed-opponent-damage-source-sacrifice-v1",
            )
        } else {
            (
                r"Whenever a source an opponent controls deals damage to you, (?P<body>you may put that many \+1/\+1 counters on this creature\.)",
                "fixed-counter-opponent-damage-source-counters-v1",
            )
        };
        let Some(matched) = self.exact(text, pattern)? else {
            return Ok(None);
        };
        let condition = rule_condition(
            self.py,
            "quorune.rules.optional_counter_capability_shapes",
            "opponent_damage_to_controller_condition",
        )?;
        let variant = if sacrifice {
            self.py
                .import("quorune.rules.opponent_damage_source_sacrifice")?
                .getattr("OPPONENT_DAMAGE_SOURCE_SACRIFICE_VARIANT")?
        } else {
            PyString::new(self.py, "opponent_damage_optional_source_counters").into_any()
        };
        damage_binding(
            self.py,
            variant,
            matched.get_item("body")?,
            PyString::new(self.py, template).into_any(),
            condition,
            None,
        )
    }

    fn recipient_counters(&self, text: &str) -> Binding<'py> {
        let Some(matched) = self.exact(
            text,
            r"Whenever you(?:['’]re| are) dealt damage, (?P<body>you may (?P<effect>.+))",
        )?
        else {
            return Ok(None);
        };
        if counter_kind(&matched.get_item("effect")?)?.is_none() {
            return Ok(None);
        }
        let owner = self
            .py
            .import("quorune.rules.optional_counter_capability_shapes")?;
        damage_binding(
            self.py,
            owner.getattr("RECIPIENT_DAMAGE_COUNTER_VARIANT")?,
            matched.get_item("body")?,
            owner.getattr("RECIPIENT_DAMAGE_COUNTER_BINDING_TEMPLATE")?,
            owner.call_method0("damage_to_controller_condition")?,
            None,
        )
    }

    fn counted_sacrifice(&self, text: &str, card_name: Option<&str>) -> Binding<'py> {
        let Some(matched) = self.exact(text, concat!(r"Whenever a source deals damage to (?P<recipient>.+?), ",
            r"(?P<body>that source['’]s controller sacrifices that many permanents of their choice\.)"))? else { return Ok(None) };
        if !source_subject(self.py, &matched.get_item("recipient")?, card_name)? {
            return Ok(None);
        }
        let owner = self
            .py
            .import("quorune.rules.opponent_damage_source_sacrifice")?;
        damage_binding(
            self.py,
            owner.getattr("COUNTED_DAMAGE_SOURCE_SACRIFICE_VARIANT")?,
            matched.get_item("body")?,
            owner.getattr("COUNTED_DAMAGE_SOURCE_SACRIFICE_TEMPLATE")?,
            owner.call_method0("counted_damage_source_sacrifice_condition")?,
            None,
        )
    }

    fn controlled_source_threshold(&self, text: &str) -> Binding<'py> {
        let Some(matched) = self.exact(text, concat!(r"Whenever a source you control deals (?P<minimum>[1-9][0-9]{0,2}) or more damage to a player, ",
            r"(?P<body>draw a card\.)"))? else { return Ok(None) };
        let minimum = self
            .py
            .import("builtins")?
            .getattr("int")?
            .call1((matched.get_item("minimum")?,))?;
        let conditions = vec![
            string_condition(self.py, "source_controller", "eq", "$source.controller")?,
            string_condition(self.py, "target_kind", "eq", "player")?,
            condition(self.py, "amount", "gte", minimum)?,
        ];
        ordinary_binding(
            self.py,
            "controlled_source_player_damage_threshold",
            matched.get_item("body")?,
            PUBLIC_DAMAGE_TEMPLATE,
            all_conditions(self.py, conditions)?,
        )
    }

    fn control(&self, text: &str) -> Binding<'py> {
        let Some(matched) = self.exact(
            text,
            concat!(
                r"Whenever a creature deals combat damage to you, ",
                r"(?P<body>that creature[\'’]s controller gains control of this land\.?)"
            ),
        )?
        else {
            return Ok(None);
        };
        let owner = self.py.import("quorune.rules.recipient_control_shapes")?;
        damage_binding(
            self.py,
            owner.getattr("DAMAGE_DEALER_CONTROL_VARIANT")?,
            matched.get_item("body")?,
            PyString::new(self.py, PUBLIC_DAMAGE_TEMPLATE).into_any(),
            owner.call_method0("damage_dealer_control_condition")?,
            None,
        )
    }

    fn creature(&self, text: &str, card_name: Option<&str>) -> Binding<'py> {
        let Some(matched) = self.exact(text, r"(?:When|Whenever) (?P<subject>.+?) deals (?P<combat>combat )?damage to a creature, (?P<body>.+)")? else {
            return Ok(None);
        };
        let original = matched.get_item("subject")?;
        let words: Vec<String> = original
            .call_method0("casefold")?
            .call_method0("split")?
            .extract()?;
        let subject = words.join(" ");
        let source_type = self
            .py
            .import("quorune.rules.source_references")?
            .call_method1("source_self_permanent_type", (&subject,))?;
        let mut source =
            if !source_type.is_none() || reference_matches(self.py, &original, card_name)? {
                all_conditions(
                    self.py,
                    vec![
                        string_condition(self.py, "source", "eq", "$source.ref")?,
                        string_condition(
                            self.py,
                            "source_logical_object_id",
                            "eq",
                            "$source.logical_object_id",
                        )?,
                    ],
                )?
            } else {
                let kwargs = PyDict::new(self.py);
                kwargs.set_item("card_name", card_name)?;
                let value = self
                    .py
                    .import("quorune.compiler.fixed_public_event_trigger_bindings")?
                    .getattr("_damage_subject_condition")?
                    .call((&subject,), Some(&kwargs))?;
                if value.is_none() {
                    return Ok(None);
                }
                value
            };
        if matches!(
            subject.as_str(),
            "a creature you control" | "an artifact creature you control"
        ) {
            source = all_conditions(
                self.py,
                vec![
                    source,
                    condition(
                        self.py,
                        "source_types",
                        "contains_any",
                        PyList::new(self.py, ["creature"])?.into_any(),
                    )?,
                ],
            )?;
        }
        let mut conditions = vec![
            source,
            string_condition(self.py, "target_kind", "eq", "permanent")?,
            condition(
                self.py,
                "target_types",
                "contains_any",
                PyList::new(self.py, ["creature"])?.into_any(),
            )?,
        ];
        if matched.get_item("combat")?.is_truthy()? {
            let row = PyDict::new(self.py);
            row.set_item("field", "combat")?;
            row.set_item("op", "truthy")?;
            row.set_item("value", true)?;
            conditions.push(row.into_any());
        }
        let owner = self.py.import("quorune.damage_recipient_model")?;
        damage_binding(
            self.py,
            owner.getattr("DAMAGE_PERMANENT_VARIANT")?,
            matched.get_item("body")?,
            PyString::new(self.py, PUBLIC_DAMAGE_TEMPLATE).into_any(),
            all_conditions(self.py, conditions)?,
            Some(owner.getattr("DAMAGE_PERMANENT_CAPABILITY")?),
        )
    }
}

fn reference_matches<'py>(
    py: Python<'py>,
    recipient: &Value<'py>,
    card_name: Option<&str>,
) -> PyResult<bool> {
    let Some(card_name) = card_name.filter(|name| !name.is_empty()) else {
        return Ok(false);
    };
    py.import("quorune.rules.source_references")?
        .getattr("SourceReferenceSpec")?
        .call1((card_name,))?
        .call_method1("matches", (recipient,))?
        .is_truthy()
}

fn source_subject<'py>(
    py: Python<'py>,
    recipient: &Value<'py>,
    card_name: Option<&str>,
) -> PyResult<bool> {
    Ok(!py
        .import("quorune.rules.source_references")?
        .call_method1("source_self_permanent_type", (recipient,))?
        .is_none()
        || reference_matches(py, recipient, card_name)?)
}

fn counter_kind(body: &Value<'_>) -> PyResult<Option<&'static str>> {
    Ok(match fold(body)?.as_str() {
        "put that many +1/+1 counters on this creature." => Some("+1/+1"),
        "put that many charge counters on this artifact." => Some("charge"),
        _ => None,
    })
}

#[pyclass]
pub(crate) struct DamageEventBindings;

#[pymethods]
impl DamageEventBindings {
    #[staticmethod]
    fn recipient_damage_source_counter_kind(body: &Value<'_>) -> PyResult<Option<&'static str>> {
        counter_kind(body)
    }

    #[staticmethod]
    #[pyo3(signature=(text, card_name=None))]
    fn damage_permanent_binding_spec<'py>(
        py: Python<'py>,
        text: &str,
        card_name: Option<&str>,
    ) -> Binding<'py> {
        let grammar = Grammar::new(py)?;
        if let Some(binding) = grammar.opposed_result(text, true)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.counted_sacrifice(text, card_name)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.opposed_result(text, false)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.recipient_counters(text)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.dealer_response(text)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.control(text)? {
            return Ok(Some(binding));
        }
        if let Some(binding) = grammar.controlled_source_threshold(text)? {
            return Ok(Some(binding));
        }
        grammar.creature(text, card_name)
    }
}
