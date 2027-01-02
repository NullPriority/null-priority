//! Closed damage trigger binding over the existing committed event vocabulary.

use np_python_bridge::python_scalar_bridge::{get, map, sequence};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PyString, PyTuple};
use std::collections::HashSet;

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
    capabilities: Option<Bound<'py, PyTuple>>,
) -> Binding<'py> {
    let binding = py
        .import("quorune.compiler.fixed_public_event_trigger_bindings")?
        .getattr("_spec")?;
    let kwargs = PyDict::new(py);
    kwargs.set_item("condition", condition)?;
    if let Some(capabilities) = capabilities {
        kwargs.set_item("capabilities", capabilities)?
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
        if let Some(matched) = self.exact(
            text,
            r"Whenever a creature deals combat damage to you, (?P<body>sacrifice a Food token[.])",
        )? {
            let fields = vec![
                string_condition(self.py, "target_kind", "eq", "player")?,
                string_condition(self.py, "target", "eq", "$source.controller")?,
                {
                    let types = PyList::new(self.py, ["creature"])?;
                    condition(self.py, "source_types", "contains_any", types.into_any())?
                },
                condition(
                    self.py,
                    "combat",
                    "truthy",
                    PyBool::new(self.py, true).to_owned().into_any(),
                )?,
            ];
            return ordinary_binding(
                self.py,
                "controller_combat_damaged_by_creature_sacrifice_food_token",
                matched.get_item("body")?,
                PUBLIC_DAMAGE_TEMPLATE,
                all_conditions(self.py, fields)?,
            );
        }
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
        // The recipient sees a single total even when several dealers hit at once.
        let received = self.py.import("quorune.received_damage_model")?;
        let binding = self
            .py
            .import("quorune.compiler.public_event_binding_spec")?;
        Ok(Some(binding.call_method1(
            "FixedPublicEventBindingSpec",
            (
                received.getattr("RECEIVED_DAMAGE_EVENT")?,
                owner.getattr("RECIPIENT_DAMAGE_COUNTER_VARIANT")?,
                matched.get_item("body")?,
                owner.getattr("RECIPIENT_DAMAGE_COUNTER_BINDING_TEMPLATE")?,
                received.getattr("RECEIVED_DAMAGE_MECHANIC")?,
                owner.call_method0("damage_to_controller_condition")?,
            ),
        )?))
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

    fn filtered_destroy(&self, text: &str, card_name: Option<&str>) -> Binding<'py> {
        let Some((head, body)) = text.rsplit_once(", ") else {
            return Ok(None);
        };
        let enchanted = body.eq_ignore_ascii_case("destroy the other creature.");
        if !enchanted && !body.eq_ignore_ascii_case("destroy that creature.") {
            return Ok(None);
        }
        let rules = self
            .py
            .import("quorune.rules.damage_permanent_recipients")?;
        let recipient = self.py.import("quorune.damage_recipient_model")?;
        let mut caps = vec![recipient.getattr("DAMAGE_PERMANENT_CAPABILITY")?];
        let predicate = if enchanted {
            if !head.eq_ignore_ascii_case("Whenever enchanted creature deals damage to a creature")
            {
                return Ok(None);
            }
            caps.push(PyString::new(self.py, "attachment.reference.current_or_lki").into_any());
            rules.call_method0("enchanted_damage_condition")?
        } else {
            let Some(found) = self.exact(
                head,
                concat!(
                    r"Whenever (?P<subject>.+?) deals damage to an? ",
                    r"(?P<first>[a-z]+)(?: or (?P<second>[a-z]+))?"
                ),
            )?
            else {
                return Ok(None);
            };
            let subject = found.get_item("subject")?;
            if fold(&subject)? != "this creature"
                && !reference_matches(self.py, &subject, card_name)?
            {
                return Ok(None);
            }
            let canonical = self
                .py
                .import("quorune.creature_subtypes")?
                .getattr("canonical_creature_subtype")?;
            let mut subtypes = Vec::new();
            for field in ["first", "second"] {
                let token = found.get_item(field)?;
                if token.is_none() {
                    continue;
                }
                let Some(subtype) = canonical.call1((token,))?.extract::<Option<String>>()? else {
                    return Ok(None);
                };
                if subtypes.contains(&subtype) {
                    return Ok(None);
                }
                subtypes.push(subtype);
            }
            rules.call_method1(
                "damage_to_subtype_condition",
                (PyTuple::new(self.py, subtypes)?,),
            )?
        };
        damage_binding(
            self.py,
            recipient.getattr("DAMAGE_PERMANENT_VARIANT")?,
            PyString::new(self.py, body).into_any(),
            PyString::new(self.py, PUBLIC_DAMAGE_TEMPLATE).into_any(),
            predicate,
            Some(PyTuple::new(self.py, caps)?),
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
            Some(PyTuple::new(
                self.py,
                [owner.getattr("DAMAGE_PERMANENT_CAPABILITY")?],
            )?),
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
    fn artifact_treasure_result(text: &str) -> bool {
        matches!(
            text.trim()
                .strip_suffix('.')
                .unwrap_or(text.trim())
                .to_ascii_lowercase()
                .as_str(),
            "you create a treasure token for each artifact that player controls"
                | "create a treasure token for each artifact they control"
        )
    }

    #[staticmethod]
    fn vehicle_artifact_treasure_body(text: &str) -> Option<&str> {
        const PREFIX: &str = "whenever this vehicle deals combat damage to a player, ";
        if !text.to_ascii_lowercase().starts_with(PREFIX) {
            return None;
        }
        let body = text.get(PREFIX.len()..)?;
        Self::artifact_treasure_result(body).then_some(body)
    }

    #[staticmethod]
    fn damaged_creature_counter(text: &str) -> Option<&'static str> {
        match text.trim().to_ascii_lowercase().as_str() {
            "put a -1/-1 counter on that creature." => Some("-1/-1"),
            "put a +1/+1 counter on that creature." => Some("+1/+1"),
            _ => None,
        }
    }

    #[staticmethod]
    fn extended_combat_recipient(text: &str) -> Option<(&'static str, &str)> {
        let normalized = text.to_ascii_lowercase();
        let rest = normalized.strip_prefix("whenever this ")?;
        let (kind, rest) = rest.split_once(" deals combat damage to a player or ")?;
        let (recipient, body) = rest.split_once(", ")?;
        if body.is_empty() || !(kind == "creature" || (kind == "vehicle" && body == "draw a card."))
        {
            return None;
        }
        let recipient = match recipient {
            "planeswalker" => "planeswalker",
            "battle" => "battle",
            _ => return None,
        };
        Some((recipient, text.get(text.len() - body.len()..)?))
    }

    #[staticmethod]
    fn discard_draw_order(variant: &str, body: &str) -> Option<bool> {
        match (variant, body.to_ascii_lowercase().as_str()) {
            ("source_damage_opponent", "you draw a card and that opponent discards a card.") => {
                Some(false)
            }
            ("source_combat_damage_player", "that player discards a card and you draw a card.") => {
                Some(true)
            }
            _ => None,
        }
    }

    #[staticmethod]
    #[pyo3(signature = (event, condition))]
    fn player_recipient(
        event: Option<&str>,
        condition: &Value<'_>,
    ) -> PyResult<Option<&'static str>> {
        if !matches!(event, Some("damage.dealt" | "damage.dealt.self")) {
            return Ok(None);
        }
        let expected = string_condition(condition.py(), "target_kind", "eq", "player")?;
        let mut pending = vec![condition.clone()];
        let mut expanded = HashSet::new();
        while let Some(condition) = pending.pop() {
            if !map(&condition)? {
                continue;
            }
            if condition.eq(&expected)? {
                return Ok(Some("$context.target"));
            }
            // A conjunct proves the recipient. A disjunct alone cannot.
            let children = get(&condition, "all")?;
            if sequence(&children) && expanded.insert(condition.as_ptr()) {
                for child in children.try_iter()? {
                    pending.push(child?);
                }
            }
        }
        Ok(None)
    }

    #[staticmethod]
    fn counterpart_next_untap_result(body: &str) -> Option<&'static str> {
        const SUFFIX: &str = " doesn't untap during its controller's next untap step.";
        let normalized = body.replace('’', "'").to_ascii_lowercase();
        match normalized.strip_suffix(SUFFIX)? {
            "that creature" => Some("prohibit"),
            "tap that creature and it"
            | "tap that creature. that creature"
            | "tap that creature. it" => Some("tap_and_prohibit"),
            _ => None,
        }
    }

    #[staticmethod]
    fn is_source_combat_damage_other_opponents_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Whenever this creature deals combat damage to an opponent, ",
            "it deals that much damage to each other opponent."
        ))
    }

    #[staticmethod]
    fn own_door_excess_life_amount(text: &str) -> Option<u32> {
        let lower = text.to_ascii_lowercase();
        let amount = lower
            .strip_prefix("this enchantment deals ")?
            .strip_suffix(concat!(
                " damage to target creature an opponent controls. ",
                "you gain life equal to the excess damage dealt this way."
            ))?;
        if amount.starts_with('0') || !amount.bytes().all(|byte| byte.is_ascii_digit()) {
            return None;
        }
        amount.parse().ok()
    }

    #[staticmethod]
    fn fixed_permanent_excess_treasure_source(text: &str) -> Option<String> {
        let suffix = concat!(
            " deals 5 damage to any target. If excess damage was dealt to a permanent this way, ",
            "create that many tapped Treasure tokens."
        );
        let start = text.len().checked_sub(suffix.len())?;
        if start == 0 || !text.get(start..)?.eq_ignore_ascii_case(suffix) {
            return None;
        }
        Some(text.get(..start)?.to_owned())
    }

    #[staticmethod]
    fn is_controlled_deathtouch_combat_poison_text(text: &str) -> bool {
        let material = text.replace(" .", ".");
        material.eq_ignore_ascii_case(concat!(
            "Whenever a creature you control with deathtouch deals combat damage to a player, ",
            "that player gets two poison counters."
        ))
    }

    #[staticmethod]
    fn native_controlled_combat_monarch_spell_text(token: &str, delayed: &str) -> bool {
        token.eq_ignore_ascii_case(
            "Create X 2/2 red Human Knight creature tokens with trample and haste.",
        ) && delayed.eq_ignore_ascii_case(concat!(
            "Whenever one or more creatures you control deal combat damage to one or more players ",
            "this turn, you become the monarch."
        ))
    }

    #[staticmethod]
    fn optional_creature_recipient(text: &str) -> bool {
        text.eq_ignore_ascii_case("up to one target creature")
    }

    #[staticmethod]
    fn is_controlled_zombie_combat_opponents_draw_discard_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Whenever one or more Zombies you control deal combat damage to one or more of your opponents, ",
            "you may draw cards equal to the number of opponents dealt damage this way. ",
            "If you do, discard that many cards."
        ))
    }

    #[staticmethod]
    fn optional_hand_redraw_damage_source(text: &str) -> Option<&str> {
        const PREFIX: &str = "Each player may discard their hand and draw five cards. Then ";
        const SUFFIX: &str = " deals 5 damage to each opponent who discarded their hand this way.";
        let normalized = text.to_ascii_lowercase();
        if !normalized.starts_with(&PREFIX.to_ascii_lowercase())
            || !normalized.ends_with(&SUFFIX.to_ascii_lowercase())
        {
            return None;
        }
        let subject = text.get(PREFIX.len()..text.len() - SUFFIX.len())?;
        (!subject.is_empty() && subject.trim() == subject).then_some(subject)
    }

    #[staticmethod]
    fn optional_creature_or_planeswalker_recipient(text: &str) -> bool {
        text.eq_ignore_ascii_case("up to one target creature or planeswalker")
    }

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
        if let Some(binding) = grammar.filtered_destroy(text, card_name)? {
            return Ok(Some(binding));
        }
        grammar.creature(text, card_name)
    }
}
