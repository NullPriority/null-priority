//! Closed direct counter vocabulary shared by compilation, binding and target selection.

use pyo3::exceptions::{PyNameError, PyOverflowError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySlice, PyString, PyTuple};

const INSTANT_SORCERY_OR_TRIGGERED: &str = "instant_sorcery_or_triggered_ability";
const INSTANT_SORCERY_OR_ABILITY: &str = "instant_sorcery_or_activated_triggered_ability";
const SPELL_FROM_OUTSIDE_HAND: &str = "spell_from_outside_hand";
const SPELL_FROM_GRAVEYARD: &str = "spell_from_graveyard";
const OTHER_ABILITY: &str = "activated or triggered ability you don't control";
const STACK_CONTROLLER_OR_CREATURE: &str = "stack_targets_controller_or_controlled_creature_v1";
const STACK_CREATURE: &str = "stack_targets_creature_v1";
const STACK_CONTROLLED_PERMANENT: &str = "stack_targets_controlled_permanent_v1";
const STACK_CONTROLLED_POWER_SEVEN: &str = "stack_targets_controlled_power_seven_creature_v1";
const DESTINATION: &str =
    r"(Counter target [^.\n]+\.) If (?:that|the) spell is countered this way, ([^.\n]+)\.";
const NUMERIC: &str =
    r" with mana value (?P<value>[0-9]+)(?P<comparison> or less| or greater)?\.?$";

#[pyfunction]
fn native_counter_controller_life_text(normalized: &str) -> bool {
    normalized
        == "counter target artifact or enchantment spell. its controller gains life equal to its mana value."
}

#[pyfunction]
fn native_counter_controller_life<'py>(
    amount: &Bound<'py, PyAny>,
    recipient: &Bound<'py, PyAny>,
    active_seats: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = amount.py();
    if !amount.is_exact_instance_of::<PyInt>()
        || amount.lt(0)?
        || !recipient.is_exact_instance_of::<PyString>()
        || !active_seats.contains(recipient)?
    {
        return Err(PyValueError::new_err(
            "Mana-value life gain requires the original spell controller and current stack value",
        ));
    }
    if amount.eq(0)? {
        return Ok(PyTuple::empty(py));
    }
    let gain = PyDict::new(py);
    gain.set_item("op", "life")?;
    gain.set_item("player", recipient)?;
    gain.set_item("delta", amount)?;
    PyTuple::new(py, [gain])
}

#[pyfunction]
fn native_counter_mana_value_proliferate_text(normalized: &str) -> bool {
    normalized == "counter target spell. if that spell's mana value was 3 or less, proliferate."
}

#[pyfunction]
fn native_counter_mana_value_proliferate(
    py: Python<'_>,
    mana_value: usize,
) -> PyResult<Bound<'_, PyTuple>> {
    if mana_value > 3 {
        return Ok(PyTuple::empty(py));
    }
    let effect = PyDict::new(py);
    effect.set_item("op", "proliferate")?;
    let version_field = py
        .import("quorune.counter_placement_event_model")?
        .getattr("PROLIFERATE_ORDER_VERSION_FIELD")?;
    effect.set_item(version_field, 1)?;
    PyTuple::new(py, [effect])
}

#[derive(Clone, Copy)]
enum Categories {
    Spell,
    Ability,
    Both,
}
#[derive(Clone, Copy)]
enum Filter {
    Any,
    Types(&'static [&'static str]),
    Subtypes(&'static [&'static str]),
    TypeOrSubtype(&'static str, &'static str),
    ColoredTypes(&'static str, &'static [&'static str]),
    ExcludeType(&'static str),
    NotFaerie,
    Colors(&'static [&'static str]),
    Predicate(&'static str),
    Colorless,
    Multicolored,
}
#[derive(Clone, Copy)]
struct Domain {
    text: &'static str,
    categories: Categories,
    filter: Filter,
}
use Categories::{Ability, Both, Spell};
use Filter::{Any, Colorless, Colors, ExcludeType, Multicolored, NotFaerie, Predicate, Types};

const DOMAINS: &[Domain] = &[
    Domain {
        text: "spell",
        categories: Spell,
        filter: Any,
    },
    Domain {
        text: "spell that wasn't cast from its owner's hand",
        categories: Spell,
        filter: Predicate(SPELL_FROM_OUTSIDE_HAND),
    },
    Domain {
        text: "spell cast from a graveyard",
        categories: Spell,
        filter: Predicate(SPELL_FROM_GRAVEYARD),
    },
    Domain {
        text: "noncreature spell",
        categories: Spell,
        filter: ExcludeType("creature"),
    },
    Domain {
        text: "nonartifact spell",
        categories: Spell,
        filter: ExcludeType("artifact"),
    },
    Domain {
        text: "non-faerie spell",
        categories: Spell,
        filter: NotFaerie,
    },
    Domain {
        text: "creature spell with power or toughness 2 or less",
        categories: Spell,
        filter: Predicate("creature_spell_power_or_toughness_le_2"),
    },
    Domain {
        text: "creature spell",
        categories: Spell,
        filter: Types(&["creature"]),
    },
    Domain {
        text: "creature or aura spell",
        categories: Spell,
        filter: Filter::TypeOrSubtype("creature", "aura"),
    },
    Domain {
        text: "red instant or sorcery spell",
        categories: Spell,
        filter: Filter::ColoredTypes("R", &["instant", "sorcery"]),
    },
    Domain {
        text: "creature or planeswalker spell",
        categories: Spell,
        filter: Types(&["creature", "planeswalker"]),
    },
    Domain {
        text: "creature or sorcery spell",
        categories: Spell,
        filter: Types(&["creature", "sorcery"]),
    },
    Domain {
        text: "spirit or arcane spell",
        categories: Spell,
        filter: Filter::Subtypes(&["spirit", "arcane"]),
    },
    Domain {
        text: "instant or sorcery spell",
        categories: Spell,
        filter: Types(&["instant", "sorcery"]),
    },
    Domain {
        text: "sorcery spell",
        categories: Spell,
        filter: Types(&["sorcery"]),
    },
    Domain {
        text: "instant spell",
        categories: Spell,
        filter: Types(&["instant"]),
    },
    Domain {
        text: "artifact or enchantment spell",
        categories: Spell,
        filter: Types(&["artifact", "enchantment"]),
    },
    Domain {
        text: "artifact spell",
        categories: Spell,
        filter: Types(&["artifact"]),
    },
    Domain {
        text: "enchantment spell",
        categories: Spell,
        filter: Types(&["enchantment"]),
    },
    Domain {
        text: "creature or enchantment spell",
        categories: Spell,
        filter: Types(&["creature", "enchantment"]),
    },
    Domain {
        text: "artifact or creature spell",
        categories: Spell,
        filter: Types(&["artifact", "creature"]),
    },
    Domain {
        text: "artifact, creature, or planeswalker spell",
        categories: Spell,
        filter: Types(&["artifact", "creature", "planeswalker"]),
    },
    Domain {
        text: "enchantment, instant, or sorcery spell",
        categories: Spell,
        filter: Types(&["enchantment", "instant", "sorcery"]),
    },
    Domain {
        text: "blue spell",
        categories: Spell,
        filter: Colors(&["U"]),
    },
    Domain {
        text: "white spell",
        categories: Spell,
        filter: Colors(&["W"]),
    },
    Domain {
        text: "black spell",
        categories: Spell,
        filter: Colors(&["B"]),
    },
    Domain {
        text: "red spell",
        categories: Spell,
        filter: Colors(&["R"]),
    },
    Domain {
        text: "green spell",
        categories: Spell,
        filter: Colors(&["G"]),
    },
    Domain {
        text: "white or black spell",
        categories: Spell,
        filter: Colors(&["W", "B"]),
    },
    Domain {
        text: "red or green spell",
        categories: Spell,
        filter: Colors(&["R", "G"]),
    },
    Domain {
        text: "nonblue spell",
        categories: Spell,
        filter: Predicate("nonblue_spell"),
    },
    Domain {
        text: "colorless spell",
        categories: Spell,
        filter: Colorless,
    },
    Domain {
        text: "multicolored spell",
        categories: Spell,
        filter: Multicolored,
    },
    Domain {
        text: "activated ability",
        categories: Ability,
        filter: Predicate("activated_ability"),
    },
    Domain {
        text: "triggered ability",
        categories: Ability,
        filter: Predicate("triggered_ability"),
    },
    Domain {
        text: "activated or triggered ability",
        categories: Ability,
        filter: Any,
    },
    Domain {
        text: "spell, activated ability, or triggered ability",
        categories: Both,
        filter: Any,
    },
    Domain {
        text: "triggered ability or colorless spell",
        categories: Both,
        filter: Predicate("triggered_ability_or_colorless_spell"),
    },
    Domain {
        text: "activated ability, triggered ability, or noncreature spell",
        categories: Both,
        filter: Predicate("ability_or_noncreature_spell"),
    },
    Domain {
        text: "activated ability, triggered ability, or legendary spell",
        categories: Both,
        filter: Predicate("ability_or_legendary_spell"),
    },
    Domain {
        text: "blue instant spell",
        categories: Spell,
        filter: Predicate("blue_instant_spell"),
    },
    Domain {
        text: "activated ability from an artifact source",
        categories: Ability,
        filter: Predicate("activated_artifact_source"),
    },
    Domain {
        text: "activated or triggered ability from a noncreature source",
        categories: Ability,
        filter: Predicate("noncreature_ability_source"),
    },
    Domain {
        text: "instant spell, sorcery spell, or triggered ability",
        categories: Both,
        filter: Predicate(INSTANT_SORCERY_OR_TRIGGERED),
    },
    Domain {
        text: "instant spell, sorcery spell, activated ability, or triggered ability",
        categories: Both,
        filter: Predicate(INSTANT_SORCERY_OR_ABILITY),
    },
];

type Object<'py> = Bound<'py, PyAny>;
type Namespace<'py> = Bound<'py, PyDict>;
struct Host<'a, 'py>(&'a Namespace<'py>);
impl<'py> Host<'_, 'py> {
    fn py(&self) -> Python<'py> {
        self.0.py()
    }
    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.0
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }
    fn regex(
        &self,
        method: &str,
        pattern: &str,
        text: &Object<'py>,
    ) -> PyResult<Option<Object<'py>>> {
        let matched = self.get(method)?.call1((pattern, text, 2))?;
        Ok((!matched.is_none()).then_some(matched))
    }
}
fn bad(reason: &str) -> PyErr {
    PyValueError::new_err(reason.to_owned())
}
fn option<'py>(item: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    item.call_method1("get", (key,))
}
fn folded(item: &Object<'_>) -> PyResult<String> {
    item.call_method0("casefold")?.extract()
}
fn exact_int(item: &Object<'_>) -> bool {
    item.is_exact_instance_of::<PyInt>()
}
fn strict_bool(item: &Object<'_>) -> bool {
    item.is_exact_instance_of::<PyBool>()
}

#[pyfunction]
fn native_stack_subject_counter_predicate(text: &str) -> Option<&'static str> {
    let normalized = text.trim().to_lowercase();
    let clause = normalized.strip_prefix("counter target ")?;
    let (kind, subject) = clause.split_once(" that targets ")?;
    let subject = subject.strip_suffix('.').unwrap_or(subject);
    match (kind, subject) {
        ("spell or ability", "you or a creature you control") => Some(STACK_CONTROLLER_OR_CREATURE),
        ("spell or ability", "a creature") => Some(STACK_CREATURE),
        ("spell or ability", "a permanent you control") => Some(STACK_CONTROLLED_PERMANENT),
        ("instant or aura spell", "a permanent you control") => {
            Some("instant_or_aura_targets_controlled_permanent_v1")
        }
        ("spell", "a player") => Some("spell_targets_player_v1"),
        ("spell", "you") => Some("spell_targets_controller_v1"),
        ("spell", "a creature") => Some("spell_targets_creature_v1"),
        ("spell", "an enchantment") => Some("spell_targets_enchantment_v1"),
        ("spell", "a permanent you control") => Some("spell_targets_controlled_permanent_v1"),
        ("spell", "you or a permanent you control") => {
            Some("spell_targets_controller_or_controlled_permanent_v1")
        }
        ("spell", "a creature you control") => Some("spell_targets_controlled_creature_v1"),
        ("spell", "an artifact or creature you control") => {
            Some("spell_targets_controlled_artifact_or_creature_v1")
        }
        ("spell", "this creature") => Some("spell_targets_current_ability_source_v1"),
        _ => None,
    }
}

#[pyfunction]
fn native_printed_x_counter_payment_text(body: &str, cost: &str) -> bool {
    cost == "{3}" && body.eq_ignore_ascii_case("counter target spell with {X} in its mana cost")
}

#[pyfunction]
fn native_printed_x_spell_target(kind: &str, mana_cost: &str) -> bool {
    matches!(kind, "spell" | "spell_copy") && mana_cost.contains("{X}")
}

#[pyfunction]
fn native_stack_power_reduction_predicate(subject: &str) -> Option<&'static str> {
    (subject == "spell or ability that targets a creature you control with power 7 or greater")
        .then_some(STACK_CONTROLLED_POWER_SEVEN)
}

#[pyfunction]
fn native_stack_subject_includes_abilities(predicate: &str) -> bool {
    matches!(
        predicate,
        STACK_CONTROLLER_OR_CREATURE
            | STACK_CREATURE
            | STACK_CONTROLLED_PERMANENT
            | STACK_CONTROLLED_POWER_SEVEN
    )
}

#[pyfunction]
#[pyo3(signature = (predicate, host, subject, current_creature_power, controller=None, source_incarnation=None))]
fn native_stack_subject_matches<'py>(
    predicate: &str,
    host: &Object<'py>,
    subject: &Object<'py>,
    current_creature_power: &Object<'py>,
    controller: Option<&str>,
    source_incarnation: Option<&str>,
) -> PyResult<bool> {
    if let Ok(player) = subject.cast::<PyString>() {
        return Ok(predicate == "spell_targets_player_v1"
            || (matches!(
                predicate,
                "spell_targets_controller_v1"
                    | "spell_targets_controller_or_controlled_permanent_v1"
                    | STACK_CONTROLLER_OR_CREATURE
            ) && Some(player.to_str()?) == controller));
    }
    if predicate == "spell_targets_current_ability_source_v1" {
        let current: Option<String> = subject.getattr("logical_object_id")?.extract()?;
        return Ok(current.as_deref() == source_incarnation);
    }
    let controlled = matches!(
        predicate,
        "spell_targets_controlled_permanent_v1"
            | "spell_targets_controller_or_controlled_permanent_v1"
            | "instant_or_aura_targets_controlled_permanent_v1"
            | "spell_targets_controlled_creature_v1"
            | "spell_targets_controlled_artifact_or_creature_v1"
            | STACK_CONTROLLER_OR_CREATURE
            | STACK_CONTROLLED_PERMANENT
            | STACK_CONTROLLED_POWER_SEVEN
    );
    if controlled {
        let current: Option<String> = subject.getattr("controller")?.extract()?;
        if current.as_deref() != controller {
            return Ok(false);
        }
    }
    if predicate == STACK_CONTROLLED_POWER_SEVEN {
        let power = current_creature_power.call1((host, subject))?;
        return if power.is_none() {
            Ok(false)
        } else {
            power.ge(7)
        };
    }
    let required: &[&str] = match predicate {
        "spell_targets_controlled_permanent_v1"
        | "spell_targets_controller_or_controlled_permanent_v1"
        | "instant_or_aura_targets_controlled_permanent_v1"
        | STACK_CONTROLLED_PERMANENT => return Ok(true),
        "spell_targets_creature_v1"
        | "spell_targets_controlled_creature_v1"
        | STACK_CREATURE
        | STACK_CONTROLLER_OR_CREATURE => &["creature"],
        "spell_targets_enchantment_v1" => &["enchantment"],
        "spell_targets_controlled_artifact_or_creature_v1" => &["artifact", "creature"],
        _ => return Ok(false),
    };
    let effective = host.call_method1("_effective_card_data", (subject,))?;
    let type_line = effective.call_method1("get", ("type_line",))?;
    let type_line = if type_line.is_truthy()? {
        type_line.str()?.to_str()?.to_owned()
    } else {
        String::new()
    };
    let types = host
        .call_method1("_type_parts", (type_line,))?
        .get_item(0)?;
    for kind in required {
        if types.contains(*kind)? {
            return Ok(true);
        }
    }
    Ok(false)
}
macro_rules! wire { ($py:expr,$($key:literal=>$value:expr),* $(,)?)=>{{let out=PyDict::new($py);$(out.set_item($key,$value)?;)*out}}; }

fn domain_schema<'py>(py: Python<'py>, domain: Domain) -> PyResult<Namespace<'py>> {
    let categories: &[&str] = match domain.categories {
        Spell => &["spell"],
        Ability => &["ability"],
        Both => &["spell", "ability"],
    };
    let schema = wire!(py,"zones"=>PyList::new(py,["stack"])? ,"categories"=>PyList::new(py,categories)? ,"source_exclusion"=>true,"count"=>1);
    match domain.filter {
        Any => {}
        Types(types) => schema.set_item("types_any", PyList::new(py, types)?)?,
        Filter::Subtypes(subtypes) => {
            schema.set_item("subtypes_any", PyList::new(py, subtypes)?)?
        }
        Filter::TypeOrSubtype(kind, subtype) => {
            let primary = wire!(py, "types_all"=>PyList::new(py,[kind])?, "subtypes_any"=>PyList::empty(py), "supertypes_any"=>PyList::empty(py));
            let alternate = wire!(py, "types_all"=>PyList::empty(py), "subtypes_any"=>PyList::new(py,[subtype])?, "supertypes_any"=>PyList::empty(py));
            schema.set_item(
                "characteristic_forms_any",
                PyList::new(py, [primary, alternate])?,
            )?;
        }
        Filter::ColoredTypes(color, types) => {
            schema.set_item("colors_any", PyList::new(py, [color])?)?;
            schema.set_item("types_any", PyList::new(py, types)?)?;
        }
        ExcludeType(kind) => schema.set_item("types_none", PyList::new(py, [kind])?)?,
        NotFaerie => schema.set_item("subtypes_none", PyList::new(py, ["faerie"])?)?,
        Colors(colors) => schema.set_item("colors_any", PyList::new(py, colors)?)?,
        Predicate(predicate) => schema.set_item("predicate", predicate)?,
        Colorless => schema.set_item("colorless", true)?,
        Multicolored => schema.set_item("color_count_min", 2)?,
    }
    Ok(schema)
}

#[pyfunction]
fn native_counter_stack_schemas(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
    let result = DOMAINS
        .iter()
        .map(|domain| domain_schema(py, *domain))
        .collect::<PyResult<Vec<_>>>()?;
    PyTuple::new(py, result)
}

#[pyfunction]
fn native_direct_counter_schema<'py>(
    spec: &Object<'py>,
    resolve_other: &Object<'py>,
) -> PyResult<Object<'py>> {
    let text: String = spec.getattr("target")?.getattr("value")?.extract()?;
    if text == OTHER_ABILITY {
        return resolve_other.call0();
    }
    let domain = DOMAINS
        .iter()
        .find(|domain| domain.text == text)
        .ok_or_else(|| bad("Counter target domain is unsupported"))?;
    let schema = domain_schema(spec.py(), *domain)?;
    let numeric = spec.getattr("mana_value_predicate")?;
    if !numeric.is_none() {
        schema.set_item(numeric.get_item(0)?, numeric.get_item(1)?)?;
    }
    Ok(schema.into_any())
}

#[pyfunction]
fn native_validate_direct_counter<'py>(
    spec: &Object<'py>,
    target_type: &Object<'py>,
    destination_fields: &Object<'py>,
) -> PyResult<()> {
    let target = spec.getattr("target")?;
    if !target.is_instance(target_type)? {
        return Err(bad("Counter target domain is unsupported"));
    }
    let value = target.getattr("value")?;
    let numeric = spec.getattr("mana_value_predicate")?;
    let destination = spec.getattr("counter_destination")?;
    let no_mana = spec.getattr("only_if_no_mana_spent")?;
    let exact_x = spec.getattr("only_if_mana_value_equals_x")?;
    let more_creatures = spec.getattr("only_if_controller_has_more_creatures")?;
    let controller_poisoned = spec.getattr("only_if_controller_is_poisoned")?;
    let greatest_mv = spec.getattr("only_if_mana_value_le_greatest_permanent")?;
    let shares_color = spec.getattr("only_if_shares_color_with_controlled_creature")?;
    let ordinary = value.eq("spell")? && numeric.is_none() && destination.is_none();
    let conditional_flags = [
        (
            &no_mana,
            "Zero mana spent is a resolution condition on the ordinary spell counter",
        ),
        (
            &exact_x,
            "Announced X equality is a resolution condition on an ordinary spell counter",
        ),
        (
            &more_creatures,
            "Creature-count comparison is a resolution condition on the ordinary spell counter",
        ),
        (
            &controller_poisoned,
            "Controller poisoned check is a resolution condition on the ordinary spell counter",
        ),
        (
            &greatest_mv,
            "Greatest permanent mana-value check is a resolution condition on the ordinary spell counter",
        ),
        (
            &shares_color,
            "Shared creature color check is a resolution condition on the ordinary spell counter",
        ),
    ];
    let mut active_count = 0usize;
    for (flag, message) in conditional_flags {
        if !strict_bool(flag) {
            return Err(bad(message));
        }
        if flag.is_truthy()? {
            if !ordinary || active_count > 0 {
                return Err(bad(message));
            }
            active_count += 1;
        }
    }
    if !destination.is_none() {
        destination_fields.call1((&destination,))?;
        if !spec
            .getattr("target_schema")?
            .get_item("categories")?
            .eq(PyList::new(spec.py(), ["spell"])?)?
        {
            return Err(bad("A countered-spell destination requires a spell target"));
        }
    }
    if !numeric.is_none() {
        if !numeric.is_exact_instance_of::<PyTuple>() || numeric.len()? != 2 {
            return Err(bad(
                "Fixed stack mana-value predicate must be an immutable field/value pair",
            ));
        }
        let field: String = numeric.get_item(0)?.extract()?;
        let amount = numeric.get_item(1)?;
        if !matches!(
            field.as_str(),
            "mana_value" | "mana_value_min" | "mana_value_max"
        ) || !exact_int(&amount)
            || amount.lt(0)?
            || value.contains("ability")?
        {
            return Err(bad(
                "Fixed stack mana value requires one spell target and nonnegative integer bound",
            ));
        }
    }
    Ok(())
}

#[pyfunction]
fn native_counter_template_id<'py>(
    spec: &Object<'py>,
    slug: &Object<'py>,
    suspend: &Object<'py>,
) -> PyResult<String> {
    for (field, label) in [
        (
            "only_if_no_mana_spent",
            "counter-target-spell-if-no-mana-spent-v1",
        ),
        (
            "only_if_mana_value_equals_x",
            "counter-target-spell-if-mana-value-equals-x-v1",
        ),
        (
            "only_if_controller_has_more_creatures",
            "counter-target-spell-if-controller-has-more-creatures-v1",
        ),
        (
            "only_if_controller_is_poisoned",
            "counter-target-spell-if-controller-is-poisoned-v1",
        ),
        (
            "only_if_mana_value_le_greatest_permanent",
            "counter-target-spell-if-mana-value-le-greatest-permanent-v1",
        ),
        (
            "only_if_shares_color_with_controlled_creature",
            "counter-target-spell-if-shares-color-with-controlled-creature-v1",
        ),
    ] {
        if spec.getattr(field)?.is_truthy()? {
            return Ok(label.to_owned());
        }
    }
    let target = spec.getattr("target")?.getattr("value")?;
    let mut name: String = slug.call1((target,))?.extract()?;
    let numeric = spec.getattr("mana_value_predicate")?;
    if !numeric.is_none() {
        let field: String = numeric.get_item(0)?.extract()?;
        name.push_str(&format!(
            "-{}-{}",
            field.replace('_', "-"),
            numeric.get_item(1)?.str()?.to_str()?
        ));
    }
    let destination = spec.getattr("counter_destination")?;
    if destination.eq(suspend)? {
        return Ok("counter-target-spell-exile-suspend-v1".to_owned());
    }
    Ok(format!(
        "counter-target-{name}{}",
        if destination.is_none() {
            "-v2"
        } else {
            "-destination-v1"
        }
    ))
}

#[pyfunction]
fn native_counter_effects<'py>(
    spec: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let host = Host(namespace);
    let py = host.py();
    let args = wire!(py,"reference_field"=>"stack");
    let base = host
        .get("direct_target_effect")?
        .call(("counter_stack_target",), Some(&args))?
        .get_item(0)?;
    let result = PyDict::new(py);
    result.call_method1("update", (base,))?;
    if spec.getattr("only_if_no_mana_spent")?.is_truthy()? {
        result.set_item(host.get("_no_mana_spent_counter_field")?.call0()?, 1)?;
    }
    if spec.getattr("only_if_mana_value_equals_x")?.is_truthy()? {
        result.set_item(
            host.get("_announced_x_counter_field")?.call0()?,
            host.get("CastXAmountSpec")?
                .call0()?
                .call_method0("to_dict")?,
        )?;
    }
    if spec
        .getattr("only_if_controller_has_more_creatures")?
        .is_truthy()?
    {
        result.set_item(host.get("_creature_count_counter_field")?.call0()?, 1)?;
    }
    if spec
        .getattr("only_if_controller_is_poisoned")?
        .is_truthy()?
    {
        result.set_item(host.get("_controller_poisoned_counter_field")?.call0()?, 1)?;
    }
    if spec
        .getattr("only_if_mana_value_le_greatest_permanent")?
        .is_truthy()?
    {
        result.set_item(
            host.get("_greatest_permanent_mv_counter_field")?.call0()?,
            1,
        )?;
    }
    if spec
        .getattr("only_if_shares_color_with_controlled_creature")?
        .is_truthy()?
    {
        result.set_item(
            host.get("_shared_creature_color_counter_field")?.call0()?,
            1,
        )?;
    }
    let destination = spec.getattr("counter_destination")?;
    if !destination.is_none() {
        result.set_item(host.get("COUNTER_DESTINATION_FIELD")?, destination)?;
    }
    PyTuple::new(py, [result])
}

fn destination_clause<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
) -> PyResult<(Object<'py>, Option<&'static str>)> {
    let normalized = text.call_method0("strip")?;
    let Some(matched) = host.regex("_regex_fullmatch", DESTINATION, &normalized)? else {
        return Ok((normalized, None));
    };
    let text = folded(&matched.get_item(2)?)?.replace('’', "'");
    let destination = match text.as_str() {
        "exile it instead of putting it into its owner's graveyard" => "exile",
        "put it into its owner's hand instead of into that player's graveyard" => "owner_hand",
        "put it on top of its owner's library instead of into that player's graveyard" => {
            "library_top"
        }
        "put it on the bottom of its owner's library instead of into that player's graveyard" => {
            "library_bottom"
        }
        _ => return Ok((normalized, None)),
    };
    Ok((matched.get_item(1)?, Some(destination)))
}

fn construct<'py>(
    host: &Host<'_, 'py>,
    label: &str,
    args: &Namespace<'py>,
) -> PyResult<Object<'py>> {
    let target = host.get("CounterTarget")?.call1((label,))?;
    host.get("TargetedCounterEffectTemplate")?
        .call((target,), Some(args))
}

#[pyfunction]
fn native_direct_counter_template<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    if folded(text)?.contains("gains suspend") {
        let stripped = host
            .get("_without_parenthetical_reminder")?
            .call1((text,))?;
        let material =
            PyString::new(py, " ").call_method1("join", (stripped.call_method0("split")?,))?;
        if folded(&material)?.replace('’', "'")
            == concat!(
                "counter target spell. if the spell is countered this way, exile it with three time counters on it ",
                "instead of putting it into its owner's graveyard. if it doesn't have suspend, it gains suspend."
            )
        {
            return Ok(Some(construct(
                &host,
                "spell",
                &wire!(py,"counter_destination"=>host.get("COUNTER_SUSPEND_DESTINATION")?),
            )?));
        }
    }
    let stripped = text.call_method0("strip")?;
    for (pattern, key) in [
        (
            r"Counter target spell if no mana was spent to cast it[.]?",
            "only_if_no_mana_spent",
        ),
        (
            r"Counter target spell if its mana value is X[.]?",
            "only_if_mana_value_equals_x",
        ),
        (
            r"Counter target spell if you control more creatures than that spell['’]s controller[.]?",
            "only_if_controller_has_more_creatures",
        ),
        (
            r"Counter target spell if its controller is poisoned[.]?",
            "only_if_controller_is_poisoned",
        ),
        (
            r"Counter target spell if its mana value is less than or equal to the greatest mana value among permanents you control[.]?",
            "only_if_mana_value_le_greatest_permanent",
        ),
        (
            r"Counter target spell if it shares a color with a creature you control[.]?",
            "only_if_shares_color_with_controlled_creature",
        ),
    ] {
        if host
            .regex("_regex_fullmatch", pattern, &stripped)?
            .is_some()
        {
            let args = PyDict::new(py);
            args.set_item(key, true)?;
            return Ok(Some(construct(&host, "spell", &args)?));
        }
    }
    let (mut body, destination) = destination_clause(&host, text)?;
    let mut numeric = None;
    if let Some(found) = host.regex("_regex_search", NUMERIC, &body)? {
        let comparison = found.get_item("comparison")?;
        let comparison = if comparison.is_none() {
            String::new()
        } else {
            folded(&comparison)?
        };
        let key = match comparison.as_str() {
            " or less" => "mana_value_max",
            " or greater" => "mana_value_min",
            _ => "mana_value",
        };
        let amount = py.get_type::<PyInt>().call1((found.get_item("value")?,))?;
        numeric = Some(PyTuple::new(
            py,
            [PyString::new(py, key).into_any(), amount],
        )?);
        let end = found
            .call_method0("start")?
            .extract::<isize>()
            .map_err(|_| PyOverflowError::new_err("Counter source span is too large"))?;
        body = body
            .get_item(PySlice::new(py, 0, end, 1))?
            .call_method1("__add__", (".",))?;
    }
    let pattern = format!(
        r"counter target (?P<target>{})\.?",
        DOMAINS
            .iter()
            .map(|value| value.text)
            .collect::<Vec<_>>()
            .join("|")
    );
    let Some(found) = host.regex("_regex_fullmatch", &pattern, &body)? else {
        return Ok(None);
    };
    let label = folded(&found.get_item("target")?)?;
    if (numeric.is_some() || destination.is_some()) && label.contains("ability") {
        return Ok(None);
    }
    Ok(Some(construct(
        &host,
        &label,
        &wire!(py,"mana_value_predicate"=>numeric,"counter_destination"=>destination),
    )?))
}

#[pyfunction]
fn native_other_ability_counter<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    if host
        .regex(
            "_regex_fullmatch",
            r"counter target activated or triggered ability you don['’]t control[.]?",
            &text.call_method0("strip")?,
        )?
        .is_none()
    {
        return Ok(None);
    }
    Ok(Some(construct(
        &host,
        OTHER_ABILITY,
        &PyDict::new(host.py()),
    )?))
}

fn spell_kind(item: &Object<'_>) -> PyResult<bool> {
    Ok(item.eq("spell")? || item.eq("spell_copy")?)
}

#[pyfunction]
fn native_mixed_stack_counter_matches<'py>(
    predicate: &str,
    row: &Object<'py>,
    types: &Object<'py>,
    supertypes: &Object<'py>,
    colors: &Object<'py>,
    stack_item_type: &Object<'py>,
    copy_predicate: &str,
) -> PyResult<Option<bool>> {
    if predicate != "activated_or_triggered_ability"
        && predicate != copy_predicate
        && !matches!(
            predicate,
            "triggered_ability_or_colorless_spell"
                | "ability_or_noncreature_spell"
                | "ability_or_legendary_spell"
                | "blue_instant_spell"
                | SPELL_FROM_OUTSIDE_HAND
                | SPELL_FROM_GRAVEYARD
                | INSTANT_SORCERY_OR_TRIGGERED
        )
    {
        return Ok(None);
    }
    let item = option(row, "stack_item")?;
    if !option(row, "zone")?.eq("stack")? || !item.is_instance(stack_item_type)? {
        return Ok(Some(false));
    }
    let kind = item.getattr("kind")?;
    if predicate == "activated_or_triggered_ability" {
        return Ok(Some(
            kind.eq("activated_ability")? || kind.eq("triggered_ability")?,
        ));
    }
    let category = option(row, "category")?;
    let spell = category.eq("spell")? && spell_kind(&kind)?;
    let triggered = category.eq("ability")? && kind.eq("triggered_ability")?;
    let ability = triggered || category.eq("ability")? && kind.eq("activated_ability")?;
    let accepted = match predicate {
        SPELL_FROM_OUTSIDE_HAND => {
            let origin = option(&item.getattr("context")?, "cast_origin")?;
            spell && (kind.eq("spell_copy")? || (!origin.is_none() && !origin.eq("hand")?))
        }
        // A stack copy was never cast, even when it inherits the original's context.
        SPELL_FROM_GRAVEYARD => {
            spell
                && kind.eq("spell")?
                && option(&item.getattr("context")?, "cast_origin")?.eq("graveyard")?
        }
        "triggered_ability_or_colorless_spell" => triggered || (spell && !colors.is_truthy()?),
        "ability_or_noncreature_spell" => ability || (spell && !types.contains("creature")?),
        "ability_or_legendary_spell" => ability || (spell && supertypes.contains("legendary")?),
        INSTANT_SORCERY_OR_TRIGGERED => {
            triggered || (spell && (types.contains("instant")? || types.contains("sorcery")?))
        }
        value if value == copy_predicate => {
            ability || (spell && (types.contains("instant")? || types.contains("sorcery")?))
        }
        _ => spell && colors.contains("U")? && types.contains("instant")?,
    };
    Ok(Some(accepted))
}

#[pyfunction]
fn native_protected_announced_x_damage_source(text: &str) -> Option<String> {
    let normalized = text
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace('’', "'");
    let suffix = concat!(
        " deals X damage to any target. If X is 5 or more, ",
        "this spell can't be countered and the damage can't be prevented."
    );
    let start = normalized.len().checked_sub(suffix.len())?;
    if start == 0 || !normalized.get(start..)?.eq_ignore_ascii_case(suffix) {
        return None;
    }
    Some(normalized.get(..start)?.to_owned())
}

#[pyfunction]
fn native_protected_announced_x_is_high(x: &Bound<'_, PyAny>) -> PyResult<bool> {
    Ok(x.is_exact_instance_of::<PyInt>() && x.ge(5i64)?)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_counter_controller_life_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_counter_controller_life, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_counter_mana_value_proliferate_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_counter_mana_value_proliferate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_protected_announced_x_damage_source,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_protected_announced_x_is_high,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_counter_destination_clause, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_stack_counter_schema_closed,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_counter_stack_schemas, module)?)?;
    module.add_function(wrap_pyfunction!(native_direct_counter_schema, module)?)?;
    module.add_function(wrap_pyfunction!(native_validate_direct_counter, module)?)?;
    module.add_function(wrap_pyfunction!(native_counter_template_id, module)?)?;
    module.add_function(wrap_pyfunction!(native_counter_effects, module)?)?;
    module.add_function(wrap_pyfunction!(native_direct_counter_template, module)?)?;
    module.add_function(wrap_pyfunction!(native_other_ability_counter, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_stack_subject_counter_predicate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_printed_x_counter_payment_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_printed_x_spell_target, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_stack_power_reduction_predicate,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_stack_subject_includes_abilities,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_stack_subject_matches, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_mixed_stack_counter_matches,
        module
    )?)?;
    Ok(())
}

#[pyfunction]
fn native_counter_destination_clause<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<(Object<'py>, Option<&'static str>)> {
    destination_clause(&Host(namespace), text)
}

#[pyfunction]
fn native_stack_counter_schema_closed<'py>(
    target: &Object<'py>,
    schemas: &Object<'py>,
) -> PyResult<bool> {
    let py = target.py();
    if !target.is_instance(&py.import("collections.abc")?.getattr("Mapping")?)? {
        return Ok(false);
    }
    let schema = PyDict::new(py);
    schema.call_method1("update", (target,))?;
    let Some(count) = schema.get_item("count")? else {
        return Ok(false);
    };
    let Some(source) = schema.get_item("source_exclusion")? else {
        return Ok(false);
    };
    if !exact_int(&count) || !count.eq(1)? || !strict_bool(&source) || !source.is_truthy()? {
        return Ok(false);
    }
    let mut numeric = None;
    for name in ["mana_value", "mana_value_min", "mana_value_max"] {
        if schema.contains(name)? {
            if numeric.replace(name).is_some() {
                return Ok(false);
            }
        }
    }
    if let Some(name) = numeric {
        let Some(categories) = schema.get_item("categories")? else {
            return Ok(false);
        };
        if !categories.eq(PyList::new(py, ["spell"])?)? {
            return Ok(false);
        }
        let value = schema.call_method1("pop", (name,))?;
        if !exact_int(&value) || value.lt(0)? {
            return Ok(false);
        }
    }
    if let Some(colors) = schema.get_item("color_count_min")?
        && !exact_int(&colors)
    {
        return Ok(false);
    }
    schemas.contains(schema)
}
