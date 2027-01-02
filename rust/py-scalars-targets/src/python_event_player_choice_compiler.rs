//! Event-player choice template selection through existing typed effect constructors.

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList};

use np_python_bridge::python_scalar_bridge::{Value, attr, call, dict_copy, get, string, truth, tuple};

const OWNER: &str = "quorune.compiler.event_player_choice_templates";
const MOVEMENT: &str = "quorune.compiler.affected_player_sacrifice_templates";
const PAID: &str = "quorune.spell_caster_sacrifice_payment";
const DAMAGE: &str = "quorune.rules.opponent_damage_source_sacrifice";

fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}

fn regex<'py>(body: &Value<'py>, pattern: &str) -> PyResult<Value<'py>> {
    let regex = body.py().import("quorune.compiler.regex_working_set")?;
    regex.call_method1(
        "fullmatch",
        (pattern, body.call_method0("strip")?, regex.getattr("I")?),
    )
}

fn event<'py>(binding: &Value<'py>) -> PyResult<Value<'py>> {
    binding.getattr("event")?.getattr("value")
}

fn shape<'py>(name: &str, effect: &Value<'py>, mechanics: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    tuple(
        py,
        &[
            string(py, name),
            tuple(py, &[effect.clone()])?,
            none(py),
            mechanics.clone(),
        ],
    )
}

fn conditional<'py>(result: &Value<'py>, source_result: bool) -> PyResult<Value<'py>> {
    tuple(
        result.py(),
        &[
            result.clone(),
            PyBool::new(result.py(), source_result).as_any().clone(),
        ],
    )
}

fn standalone(binding: &Value<'_>, body: &Value<'_>, expected: &str) -> PyResult<bool> {
    Ok(event(binding)?.eq(expected)?
        && binding.getattr("active_zone")?.eq("battlefield")?
        && binding.getattr("body")?.eq(body)?)
}

fn sacrifice_clause<'py>(body: &Value<'py>) -> PyResult<Value<'py>> {
    regex(
        body,
        r"(?P<subject>that player|they|defending player|that creature['’]s controller|its controller) sacrifices? (?P<body>.+)",
    )
}

fn sacrifice_wrapper<'py>(matched: &Value<'py>, player: &Value<'py>) -> PyResult<Value<'py>> {
    let py = player.py();
    if player.is_none() || player.eq("$controller")? {
        return Ok(none(py));
    }
    let text = format!(
        "Target player sacrifices {}",
        matched.get_item("body")?.str()?.to_string_lossy()
    );
    let template = call(
        py,
        MOVEMENT,
        "fixed_affected_player_sacrifice_effect_template",
        (text,),
        None,
    )?;
    if template.is_none() {
        return Ok(none(py));
    }
    let copied = dict_copy(&template.getattr("effects")?.get_item(0)?)?;
    let copied = call(py, "copy", "deepcopy", (copied,), None)?;
    if !get(&copied, "players")?.eq(PyList::new(py, ["$target.0"])?)?
        || !copied
            .call_method1("pop", ("target", py.None()))?
            .eq("$target.0")?
    {
        return Ok(none(py));
    }
    copied.set_item("players", PyList::new(py, [player])?)?;
    let mut mechanics = Vec::new();
    let printed = template.getattr("mechanics")?;
    for existing in printed.try_iter()?.chain(std::iter::once(Ok(attr(
        py,
        OWNER,
        "EVENT_PLAYER_CHOICE_MECHANIC",
    )?))) {
        let existing = existing?;
        if existing.eq("cr-115-targets")?
            || mechanics
                .iter()
                .any(|item: &Value<'py>| item.eq(&existing).unwrap_or(false))
        {
            continue;
        }
        mechanics.push(existing);
    }
    shape(
        "fixed-event-player-sacrifice-v1",
        &copied,
        &tuple(py, &mechanics)?,
    )
}

fn entry_counter<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    let mode = binding.getattr("variant")?;
    if !mode.eq("putting_player_forest")? && !mode.eq("putting_player_swamp")? {
        return Ok(none(py));
    }
    let pattern = r"This enchantment deals 3 damage to that player unless (?:the player puts|they put) a -1/-1 counter on a creature they control[.]";
    if regex(body, pattern)?.is_none() {
        return conditional(
            &tuple(py, &[none(py), tuple(py, &[])?, none(py), tuple(py, &[])?])?,
            false,
        );
    }
    let owner = "quorune.rules.entry_player_counter_payment";
    let result = call(py, owner, "entry_player_counter_payment_effect", (), None)?;
    let mechanics = tuple(
        py,
        &[
            attr(
                py,
                "quorune.fixed_effect_payment",
                "FIXED_EFFECT_PAYMENT_MECHANIC",
            )?,
            attr(py, owner, "ENTRY_PLAYER_COUNTER_PAYMENT_MECHANIC")?,
        ],
    )?;
    conditional(
        &shape(
            "entry-player-counter-payment-or-damage-v1",
            &result,
            &mechanics,
        )?,
        true,
    )
}

fn caster_choice<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
    let py = body.py();
    if !standalone(binding, body, "spell.cast")? {
        return Ok(none(py));
    }
    let when = binding.getattr("event_condition")?;
    let discard_owner = "quorune.rules.opponent_caster_discard_payment";
    if truth(&call(
        py,
        discard_owner,
        "opponent_cast_discard_condition",
        (&when,),
        None,
    )?)? {
        let found = regex(
            body,
            r"That player loses ([1-9][0-9]*) life unless they discard a card[.]",
        )?;
        if !found.is_none() {
            let amount = call(py, "builtins", "int", (found.get_item(1)?,), None)?;
            let effect = call(
                py,
                discard_owner,
                "caster_discard_payment_effect",
                (amount,),
                None,
            )?;
            return shape(
                "opponent-caster-discard-or-life-v1",
                &effect,
                &attr(py, discard_owner, "CASTER_DISCARD_PAYMENT_MECHANICS")?,
            );
        }
    }
    let subject = binding.getattr("spell_subject")?;
    if subject.eq(attr(py, OWNER, "_UNQUALIFIED_CAST")?)?
        && when.is_none()
        && !regex(
            body,
            r"That player returns a land they control to its owner['’]s hand[.]?",
        )?
        .is_none()
    {
        let effect = call(py, OWNER, "spell_caster_land_return_effect", (), None)?;
        let mechanics = tuple(
            py,
            &[
                attr(
                    py,
                    "quorune.compiler.fixed_entry_return_requirements",
                    "FIXED_ENTRY_RETURN_MECHANIC",
                )?,
                attr(py, OWNER, "SPELL_CASTER_LAND_RETURN_MECHANIC")?,
            ],
        )?;
        return shape("fixed-spell-caster-land-return-v1", &effect, &mechanics);
    }
    if !subject.is_none()
        && truth(&call(
            py,
            PAID,
            "spell_caster_sacrifice_cast_condition_is_closed",
            (when,),
            None,
        )?)?
        && !regex(
            body,
            r"That player sacrifices a permanent of their choice unless they pay \{1\}[.]?",
        )?
        .is_none()
    {
        let effect = call(py, PAID, "spell_caster_sacrifice_payment_effect", (), None)?;
        return shape(
            "fixed-spell-caster-sacrifice-payment-v14",
            &effect,
            &attr(py, PAID, "SPELL_CASTER_SACRIFICE_PAYMENT_MECHANICS")?,
        );
    }
    Ok(none(py))
}

#[pyclass(module = "_np_rules_native")]
pub struct EventPlayerChoiceCompiler;

#[pymethods]
impl EventPlayerChoiceCompiler {
    #[staticmethod]
    fn sacrifice_poison(body: &str) -> bool {
        body.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .eq_ignore_ascii_case("that player gets two poison counters.")
    }

    #[staticmethod]
    fn land_return<'py>(requirements: &Value<'py>) -> PyResult<Value<'py>> {
        let py = requirements.py();
        let result = dict_copy(&requirements.getattr("effects")?.get_item(0)?)?;
        result.set_item("players", PyList::new(py, ["$context.player"])?)?;
        Ok(result.into_any())
    }

    #[staticmethod]
    fn event_choice<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
        let py = body.py();
        let mode = binding.getattr("variant")?;
        if standalone(binding, body, "damage.dealt")?
            && mode.eq(attr(py, DAMAGE, "COUNTED_DAMAGE_SOURCE_SACRIFICE_VARIANT")?)?
            && binding.getattr("event_condition")?.eq(call(
                py,
                DAMAGE,
                "counted_damage_source_sacrifice_condition",
                (),
                None,
            )?)?
        {
            let effect = call(
                py,
                DAMAGE,
                "counted_damage_source_sacrifice_effect",
                (),
                None,
            )?;
            let name: String =
                attr(py, DAMAGE, "COUNTED_DAMAGE_SOURCE_SACRIFICE_TEMPLATE")?.extract()?;
            return conditional(
                &shape(
                    &name,
                    &effect,
                    &attr(py, DAMAGE, "COUNTED_DAMAGE_SOURCE_SACRIFICE_MECHANICS")?,
                )?,
                true,
            );
        }
        if mode.eq(attr(
            py,
            DAMAGE,
            "OPPONENT_DAMAGE_SOURCE_SACRIFICE_VARIANT",
        )?)? && binding.getattr("body")?.eq(body)?
        {
            let effect = call(
                py,
                DAMAGE,
                "opponent_damage_source_sacrifice_effect",
                (),
                None,
            )?;
            return conditional(
                &shape(
                    "fixed-opponent-damage-source-sacrifice-v1",
                    &effect,
                    &attr(py, DAMAGE, "OPPONENT_DAMAGE_SOURCE_SACRIFICE_MECHANICS")?,
                )?,
                false,
            );
        }
        let entry = entry_counter(binding, body)?;
        if !entry.is_none() {
            return Ok(entry);
        }
        let caster = caster_choice(binding, body)?;
        if !caster.is_none() {
            return conditional(&caster, false);
        }
        let found = sacrifice_clause(body)?;
        if found.is_none() {
            return Ok(none(py));
        }
        let subject = found.get_item("subject")?.call_method0("casefold")?;
        let player = call(
            py,
            "quorune.compiler.event_player_results",
            "_event_player",
            (binding, subject),
            None,
        )?;
        let result = sacrifice_wrapper(&found, &player)?;
        if result.is_none() {
            Ok(result)
        } else {
            conditional(&result, false)
        }
    }

    #[staticmethod]
    fn attacking_sacrifice_qualifier(text: &str) -> bool {
        text == "attacking creature of their choice"
    }

    #[staticmethod]
    fn attacking_or_blocking_sacrifice_qualifier(text: &str) -> bool {
        text == "attacking or blocking creature of their choice"
    }

    #[staticmethod]
    fn fixed_creature_sacrifice_limit(text: &str) -> Option<u8> {
        let amount = text
            .strip_prefix("creature of their choice with mana value ")?
            .strip_suffix(" or less")?;
        match amount.as_bytes() {
            [digit @ b'0'..=b'9'] => {
                let value = *digit - b'0';
                Self::valid_sacrifice_limit(value).then_some(value)
            }
            _ => None,
        }
    }

    #[staticmethod]
    fn valid_sacrifice_limit(value: u8) -> bool {
        (1..=5).contains(&value)
    }

    #[staticmethod]
    fn fixed_artifact_creature_land_sacrifice_qualifier(text: &str) -> bool {
        matches!(
            text,
            "creature, artifact, or land" | "artifact, creature, or land"
        )
    }

    #[staticmethod]
    fn scheduled_sacrifice_body<'py>(body: &Value<'py>) -> PyResult<Value<'py>> {
        let matched = sacrifice_clause(body)?;
        if matched.is_none() {
            return Ok(matched);
        }
        let subject = matched.get_item("subject")?.call_method0("casefold")?;
        if subject.eq("that player")? || subject.eq("they")? {
            return matched.get_item("body");
        }
        Ok(none(body.py()))
    }

    #[staticmethod]
    fn source_death<'py>(body: &Value<'py>, event_phrase: &Value<'py>) -> PyResult<Value<'py>> {
        let py = body.py();
        if !event_phrase.eq("dies")? {
            return Ok(none(py));
        }
        let found = sacrifice_clause(body)?;
        if found.is_none() {
            return Ok(none(py));
        }
        let subject = found.get_item("subject")?.call_method0("casefold")?;
        let player = call(
            py,
            "quorune.compiler.event_player_results",
            "_occurrence_player",
            ("creature.dies", py.None(), "source_dies", subject),
            None,
        )?;
        sacrifice_wrapper(&found, &player)
    }

    #[staticmethod]
    fn defender_exile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
        let py = body.py();
        let expected = PyDict::new(py);
        expected.set_item("field", "card")?;
        expected.set_item("op", "eq")?;
        expected.set_item("value", "$source.ref")?;
        if !standalone(binding, body, "creature.attacks")?
            || !binding.getattr("variant")?.eq("source_attacks")?
            || !binding.getattr("event_condition")?.eq(expected)?
            || regex(
                body,
                r"Defending player exiles two permanents they control[.]?",
            )?
            .is_none()
        {
            return Ok(none(py));
        }
        let effect = call(
            py,
            "quorune.rules.event_player_choice_shapes",
            "attacked_defender_exile_effect",
            (),
            None,
        )?;
        shape(
            "fixed-attacked-defender-battlefield-exile-v1",
            &effect,
            &tuple(py, &[])?,
        )
    }
}
