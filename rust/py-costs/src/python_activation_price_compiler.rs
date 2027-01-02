//! Static ordinary and Room-only generic cost grammar, plus selector authority.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, fields, get, optional, string, truth, tuple,
};

const RULES: &str = "quorune.activation_cost_modifiers";
const REGEX: &str = "quorune.compiler.regex_working_set";
const QUERY: &str = "quorune.object_predicate";
const ATTACHMENT: &str = "quorune.rules.attachment_actions";
const ACTIVATION: &str = "quorune.semantic_runtime.activated_abilities";
pub(super) const ROOM_SCOPE: &str = "room_unlock";

fn full<'py>(py: Python<'py>, pattern: &str, text: &str) -> Optional<'py> {
    Ok(optional(call(
        py,
        REGEX,
        "fullmatch",
        (pattern, text, attr(py, REGEX, "I")?),
        None,
    )?))
}

fn battlefield_subject<'py>(py: Python<'py>, text: &str) -> PyResult<Value<'py>> {
    call(
        py,
        "quorune.compiler.public_state_queries",
        "fixed_battlefield_query_subject",
        (text,),
        None,
    )
}

fn query<'py>(py: Python<'py>, kwargs: Option<&Bound<'py, PyDict>>) -> PyResult<Value<'py>> {
    call(py, QUERY, "ObjectQuerySpec", (), kwargs)
}

fn modifier_subject<'py>(py: Python<'py>, head: &str) -> Optional<'py> {
    let lowered: String = string(py, head).call_method0("casefold")?.extract()?;
    let relation = string(py, "any");
    let controller = string(py, "source_controller");
    let shape =
        |relation: Value<'py>, controller: Value<'py>, scope: &str, predicate: Value<'py>| {
            tuple(py, &[relation, controller, string(py, scope), predicate])
        };
    if lowered == "equip abilities you activate of other equipment" {
        return Ok(Some(shape(
            attr(py, RULES, "OTHER_EQUIPMENT_ACTIVATION_SUBJECT")?,
            controller,
            "equip",
            attr(py, RULES, "OTHER_EQUIPMENT_ACTIVATION_PREDICATE")?,
        )?));
    }
    for scope in ["equip", "cycling", "ninjutsu"] {
        if lowered == format!("{scope} abilities you activate") {
            return Ok(Some(shape(relation, controller, scope, query(py, None)?)?));
        }
    }
    if lowered == "activated abilities" {
        return Ok(Some(shape(
            relation.clone(),
            relation,
            "all",
            query(py, None)?,
        )?));
    }
    if lowered == "abilities you activate that aren't mana abilities" {
        return Ok(Some(shape(
            relation,
            controller,
            "nonmana",
            query(py, None)?,
        )?));
    }
    if let Some(matched) = full(
        py,
        r"enchanted (?P<kind>artifact|creature|land|enchantment|permanent)'s activated abilities",
        &lowered,
    )? {
        let kind: String = matched.get_item("kind")?.extract()?;
        let fields = fields!(py, "zones" => ("battlefield",));
        if kind != "permanent" {
            fields.set_item("types_all", (kind,))?;
        }
        return Ok(Some(shape(
            string(py, "enchanted_object"),
            relation,
            "all",
            query(py, Some(&fields))?,
        )?));
    }
    let Some(subject) = head
        .get("activated abilities of ".len()..)
        .filter(|_| lowered.starts_with("activated abilities of "))
    else {
        return Ok(None);
    };
    // Both word orders describe the same controller-relative artifact query.
    let subject = if subject.eq_ignore_ascii_case("artifact tokens you control") {
        "token artifacts you control"
    } else {
        subject
    };
    let mut parsed = battlefield_subject(py, subject)?;
    if parsed.is_none() {
        if let Some(matched) = full(py, r"(white|blue|black|red|green) (.+)", subject)? {
            let body: String = matched.get_item(2)?.extract()?;
            let base = battlefield_subject(py, &body)?;
            if !base.is_none() {
                let query = base.get_item(1)?;
                if !truth(&query.getattr("colors_all")?)? && !truth(&query.getattr("colors_any")?)?
                {
                    let word: String = matched.get_item(1)?.call_method0("casefold")?.extract()?;
                    let color = match word.as_str() {
                        "white" => "W",
                        "blue" => "U",
                        "black" => "B",
                        "red" => "R",
                        _ => "G",
                    };
                    let amended = call(
                        py,
                        "dataclasses",
                        "replace",
                        (query,),
                        Some(&fields!(py, "colors_all" => (color,))),
                    )?;
                    parsed = tuple(py, &[base.get_item(0)?, amended, base.get_item(2)?])?;
                }
            }
        }
    }
    if parsed.is_none()
        && string(py, subject)
            .call_method0("casefold")?
            .eq("foods you control")?
    {
        let predicate = query(
            py,
            Some(&fields!(py, "zones" => ("battlefield",), "subtypes_all" => ("food",))),
        )?;
        parsed = tuple(
            py,
            &[
                controller,
                predicate,
                false.into_pyobject(py)?.to_owned().into_any(),
            ],
        )?;
    }
    if parsed.is_none() || truth(&parsed.get_item(2)?)? {
        return Ok(None);
    }
    let player: String = parsed.get_item(0)?.extract()?;
    if !matches!(
        player.as_str(),
        "any" | "source_controller" | "source_opponents"
    ) {
        return Ok(None);
    }
    Ok(Some(shape(
        string(py, "query"),
        string(py, &player),
        "all",
        parsed.get_item(1)?,
    )?))
}

fn from_cost<'py>(
    py: Python<'py>,
    amount: Value<'py>,
    subject: &Value<'py>,
    minimum: u8,
    room: bool,
) -> Optional<'py> {
    let kwargs = fields!(py, "subject_relation" => subject.get_item(0)?, "controller_relation" => subject.get_item(1)?,
        "ability_scope" => subject.get_item(2)?, "predicate" => subject.get_item(3)?, "minimum_mana" => minimum);
    let modifier = match call(
        py,
        RULES,
        "FixedActivationCostModifierSpec",
        (amount,),
        Some(&kwargs),
    ) {
        Ok(value) => value,
        Err(err) if err.is_instance_of::<PyValueError>(py) => return Ok(None),
        Err(err) => return Err(err),
    };
    let descriptor = fields!(py, "handler_id" => attr(py, RULES, "ACTIVATION_GENERIC_COST_HANDLER")?, "schema_version" => 1,
        "event" => attr(py, RULES, "ACTIVATION_GENERIC_COST_EVENT")?, "modifier" => modifier.call_method0("to_dict")?);
    Ok(Some(tuple(
        py,
        &[
            string(
                py,
                if room {
                    "fixed-controller-room-unlock-reduction-v1"
                } else {
                    "fixed-public-activation-cost-modifier-v1"
                },
            ),
            descriptor.into_any(),
            attr(py, RULES, "ACTIVATION_GENERIC_COST_CAPABILITY")?,
        ],
    )?))
}

fn reduce_amount<'py>(py: Python<'py>, raw: &Value<'py>) -> PyResult<Value<'py>> {
    let amount = call(py, "builtins", "int", (raw,), None)?;
    amount.call_method0("__neg__")
}

fn static_modifier<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let mut material: String = string(py, text)
        .call_method0("strip")?
        .extract::<String>()?
        .replace('’', "'");
    if let Some(room) = full(
        py,
        r"Unlock costs you pay cost \{(?P<amount>[1-9][0-9]*)\} less\.",
        &material,
    )? {
        let scope = tuple(
            py,
            &[
                string(py, "any"),
                string(py, "source_controller"),
                string(py, ROOM_SCOPE),
                query(py, None)?,
            ],
        )?;
        return from_cost(
            py,
            reduce_amount(py, &room.get_item("amount")?)?,
            &scope,
            0,
            true,
        );
    }
    if let Some(legacy) = full(
        py,
        r"Equip costs you pay cost (?P<amount>\{[1-9][0-9]*\}) less\.",
        &material,
    )? {
        material = format!(
            "Equip abilities you activate cost {} less to activate.",
            legacy.get_item("amount")?.str()?
        );
    }
    let Some(matched) = full(
        py,
        concat!(
            r"(?P<head>.+?) costs? \{(?P<amount>[1-9][0-9]*)\} ",
            r"(?P<direction>more|less) to activate(?P<nonmana> unless they're mana abilities)?\.?",
            r"(?P<minimum> This effect can't reduce the (?:amount of )?mana in ",
            r"(?:that|this) (?:ability's activation )?cost to less than one mana\.)?"
        ),
        &material,
    )?
    else {
        return Ok(None);
    };
    let heading: String = matched.get_item("head")?.extract()?;
    let Some(mut subject) = modifier_subject(py, &heading)? else {
        return Ok(None);
    };
    if truth(&matched.get_item("nonmana")?)? {
        if subject.get_item(2)?.eq("ninjutsu")? {
            return Ok(None);
        }
        subject = tuple(
            py,
            &[
                subject.get_item(0)?,
                subject.get_item(1)?,
                string(py, "nonmana"),
                subject.get_item(3)?,
            ],
        )?;
    }
    let raw = matched.get_item("amount")?;
    let amount = if matched
        .get_item("direction")?
        .call_method0("casefold")?
        .eq("more")?
    {
        call(py, "builtins", "int", (raw,), None)?
    } else {
        reduce_amount(py, &raw)?
    };
    from_cost(
        py,
        amount,
        &subject,
        u8::from(truth(&matched.get_item("minimum")?)?),
        false,
    )
}

fn stack_bound_program<'py>(
    host: &Value<'py>,
    source: &Value<'py>,
    ability: &Value<'py>,
) -> PyResult<Value<'py>> {
    let key = host.call_method1("_semantic_key_for_ability", (source, ability))?;
    let program = host.getattr("semantics")?.call_method1("get", (key,))?;
    if program.is_none()
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        Ok(host.py().None().into_bound(host.py()))
    } else {
        Ok(program)
    }
}

fn source_equip_matches<'py>(
    host: &Value<'py>,
    source: &Value<'py>,
    ability: &Value<'py>,
) -> PyResult<bool> {
    let py = host.py();
    let program = stack_bound_program(host, source, ability)?;
    if program.is_none() {
        return Ok(false);
    }
    let key = get(&program.getattr("provenance")?, "granted_only")?;
    let target = attr(py, "quorune.replacement.immutable", "thaw_value")?;
    let effects = pyo3::types::PyList::new(
        py,
        [
            fields!(py, "op" => "attach", "attachment_kind" => "equipment",
        "source" => "$source.zone_object", "target" => "$target.0"),
        ],
    )?;
    let handlers = program.getattr("handlers")?;
    if !key.is(&pyo3::types::PyBool::new(py, true))
        || !program.getattr("event")?.eq("activate")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || handlers.len()? != 1
        || !target.call1((program.getattr("effects")?,))?.eq(effects)?
    {
        return Ok(false);
    }
    let canonical = call(
        py,
        ACTIVATION,
        "activated_abilities_from_descriptors",
        (handlers,),
        None,
    )?;
    let casting = attr(
        py,
        "quorune.compiler.activated_costs",
        "activated_ability_cost",
    )?;
    for template in canonical.try_iter()? {
        let template = template?;
        if !template
            .getattr("builtin_semantic_key")?
            .eq("builtin:equip")?
        {
            continue;
        }
        let ability_target = ability.getattr("target_schema")?;
        let template_target = template.getattr("target_schema")?;
        if !target
            .call1((program.getattr("cost_schema")?,))?
            .eq(casting.call1((&template,))?)?
            || !target
                .call1((program.getattr("target_schema")?,))?
                .eq(target.call1((&template_target,))?)?
            || (!ability_target.is_none() && !ability_target.eq(template_target)?)
        {
            continue;
        }
        let kwargs = fields!(py, "ability_id" => ability.getattr("ability_id")?, "line_index" => ability.getattr("line_index")?,
            "oracle_line" => ability.getattr("oracle_line")?, "effect_text" => ability.getattr("effect_text")?,
            "builtin_semantic_key" => ability.getattr("builtin_semantic_key")?, "target_schema" => ability_target);
        if call(py, "dataclasses", "replace", (template,), Some(&kwargs))?.eq(ability)? {
            return Ok(true);
        }
    }
    Ok(false)
}

#[pyclass]
pub(crate) struct ActivationPriceCompiler;

#[pymethods]
impl ActivationPriceCompiler {
    #[staticmethod]
    fn equip_permission_text(line: &str) -> Option<&'static str> {
        let normalized = line
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .replace('’', "'")
            .to_lowercase();
        match normalized.strip_suffix('.').unwrap_or(&normalized) {
            "you may activate equip abilities any time you could cast an instant" => {
                Some("activate_equip_at_instant_any_turn")
            }
            "during your turn, you may activate equip abilities any time you could cast an instant"
            | "as long as it's your turn, you may activate equip abilities any time you could cast an instant" => {
                Some("activate_equip_at_instant")
            }
            "you may pay {0} rather than pay the equip cost of the first equip ability you activate during each of your turns" => {
                Some("first_equip_zero")
            }
            _ => None,
        }
    }

    /// CR 117.1b and 702.6a. Timing permissions leave the other Equip restrictions in force.
    #[staticmethod]
    fn equip_instant_timing<'py>(
        host: &Value<'py>,
        seat: &Value<'py>,
        source: &Value<'py>,
        ability: &Value<'py>,
    ) -> PyResult<bool> {
        if truth(&ability.getattr("reconfigure")?)?
            || !Self::activation_matches_cost_scope(host, source, ability, "equip")?
        {
            return Ok(false);
        }

        let permissions = host
            .py()
            .import("quorune.semantic_runtime.action_permissions")?;
        let kind = permissions.getattr("ActionPermissionKind")?;
        let check = permissions.getattr("controller_has_action_permission")?;
        let own_turn = seat.eq(host.getattr("state")?.getattr("active_player")?)?;
        Ok((own_turn
            && truth(&check.call1((host, seat, kind.getattr("ACTIVATE_EQUIP_AT_INSTANT")?))?)?)
            || truth(&check.call1((
                host,
                seat,
                kind.getattr("ACTIVATE_EQUIP_AT_INSTANT_ANY_TURN")?,
            ))?)?)
    }

    /// CR 119.4 and 702.29a. A fixed life price never offers a mana alternative.
    #[staticmethod]
    fn fixed_life_cycling_price(line: &str) -> Option<u8> {
        match line {
            "Cycling—Pay 2 life."
            | "Cycling—Pay 2 life. (Pay 2 life, Discard this card: Draw a card.)" => Some(2),
            _ => None,
        }
    }

    /// CR 702.29a. A fixed sacrifice-a-land cycling price never offers a mana alternative.
    #[staticmethod]
    fn fixed_sacrifice_cycling_price(line: &str) -> Option<&'static str> {
        match line {
            "Cycling—Sacrifice a land."
            | "Cycling—Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)" => {
                Some("Sacrifice a land")
            }
            _ => None,
        }
    }

    /// CR 107.4e and 702.29a. One colored hybrid symbol, with optional
    /// matching reminder. The ordinary activation owner expands its two arms.
    #[staticmethod]
    fn hybrid_cycling_price(line: &str) -> Option<String> {
        let body = line.strip_prefix("Cycling ")?;
        let price = body.split_once(' ').map_or(body, |(price, _)| price);
        let [b'{', first, b'/', second, b'}'] = price.as_bytes() else {
            return None;
        };
        if first == second || !b"WUBRG".contains(first) || !b"WUBRG".contains(second) {
            return None;
        }
        if body != price && body != format!("{price} ({price}, Discard this card: Draw a card.)") {
            return None;
        }
        Some(price.to_owned())
    }

    #[staticmethod]
    fn selected_any_counter_payer(clause: &str) -> Option<&'static str> {
        let normalized = clause
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_ascii_lowercase();
        let clause = normalized.strip_prefix("{t}, ").unwrap_or(&normalized);
        match clause {
            "remove a counter from a permanent you control" => Some("permanent"),
            "remove a counter from a nonland permanent you control" => Some("nonland permanent"),
            "remove a counter from a creature you control" => Some("creature"),
            "remove a counter from another creature you control" => Some("other creature"),
            "remove a +1/+1 counter or a charge counter from a permanent you control" => {
                Some("permanent:+1/+1|charge")
            }
            "remove a quest counter from a permanent you control" => Some("permanent:quest"),
            _ => None,
        }
    }

    #[staticmethod]
    fn distributed_plus_counter_payer(clause: &str) -> Option<&'static str> {
        let normalized = clause.to_ascii_lowercase();
        let payer = normalized
            .strip_prefix("remove two +1/+1 counters from among ")
            .or_else(|| normalized.strip_prefix("remove 2 +1/+1 counters from among "))?;
        match payer {
            "creatures you control" => Some("creature"),
            "artifacts you control" => Some("artifact"),
            _ => None,
        }
    }

    #[staticmethod]
    fn modifier_subject<'py>(py: Python<'py>, head: &str) -> Optional<'py> {
        modifier_subject(py, head)
    }
    #[staticmethod]
    fn static_activation_cost_modifier_handler<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        static_modifier(py, text)
    }
    #[staticmethod]
    fn activation_cost_modifier_handler<'py>(
        py: Python<'py>,
        text: &str,
        source: &str,
    ) -> Optional<'py> {
        let kwargs = fields!(py, "source_name" => source);
        for (module, parser) in [
            (
                "quorune.compiler.targeted_activation_costs",
                "targeted_activation_cost_template",
            ),
            (
                "quorune.compiler.public_quantity_activation_costs",
                "public_quantity_activation_cost_template",
            ),
        ] {
            if let Some(result) = optional(call(py, module, parser, (text,), Some(&kwargs))?) {
                return Ok(Some(result));
            }
        }
        static_modifier(py, text)
    }
    #[staticmethod]
    fn activation_matches_cost_scope<'py>(
        host: &Value<'py>,
        source: &Value<'py>,
        ability: &Value<'py>,
        scope: &str,
    ) -> PyResult<bool> {
        let py = host.py();
        match scope {
            "all" => return Ok(true),
            ROOM_SCOPE => return Ok(false),
            "nonmana" => return Ok(!truth(&ability.getattr("mana_ability")?)?),
            "equip" => {
                let wrapped = attr(
                    py,
                    "quorune.rules.activation.equip_permissions",
                    "ZeroEquipPrice",
                )?;
                let ability = if ability.is_instance(&wrapped)? {
                    ability.getattr("printed_equip")?
                } else {
                    ability.clone()
                };
                let key = ability.getattr("builtin_semantic_key")?;
                return if key.eq(attr(py, ATTACHMENT, "EQUIP_SEMANTIC_KEY")?)?
                    || key.eq(attr(py, ATTACHMENT, "PLANESWALKER_EQUIP_SEMANTIC_KEY")?)?
                {
                    Ok(true)
                } else {
                    source_equip_matches(host, source, &ability)
                };
            }
            "boast" => {
                call(
                    py,
                    "quorune.boast",
                    "validate_boast_ability",
                    (ability,),
                    None,
                )?;
                return truth(&ability.getattr("boast")?);
            }
            "cycling" | "ninjutsu" => (),
            _ => {
                return Err(PyValueError::new_err(
                    "Unsupported activation cost ability selector",
                ));
            }
        }
        let program = stack_bound_program(host, source, ability)?;
        if program.is_none() {
            return Ok(false);
        }
        if scope == "ninjutsu" {
            return truth(&call(
                py,
                "quorune.semantic_runtime.combat_entry_activations",
                "is_fixed_ninjutsu_activation",
                (program, ability),
                None,
            )?);
        }
        let specs = call(
            py,
            "quorune.semantic_runtime.cycling_abilities",
            "cycling_specs_from_descriptors",
            (program.getattr("handlers")?,),
            None,
        )?;
        let kwargs = fields!(py, "builtin_semantic_key" => program.getattr("key")?);
        for spec in specs.try_iter()? {
            if call(
                py,
                "dataclasses",
                "replace",
                (spec?.call_method0("to_activated_ability")?,),
                Some(&kwargs),
            )?
            .eq(ability)?
            {
                return Ok(true);
            }
        }
        Ok(false)
    }
}

#[cfg(test)]
mod tests {
    use super::ActivationPriceCompiler;

    #[test]
    fn fixed_sacrifice_cycling_price_matches_edge_of_autumn_only() {
        assert_eq!(
            ActivationPriceCompiler::fixed_sacrifice_cycling_price("Cycling—Sacrifice a land."),
            Some("Sacrifice a land")
        );
        assert_eq!(
            ActivationPriceCompiler::fixed_sacrifice_cycling_price(
                "Cycling—Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)"
            ),
            Some("Sacrifice a land")
        );
        for rejected in [
            "Cycling—Sacrifice a creature.",
            "Cycling—Sacrifice two lands.",
            "Cycling—Sacrifice a land",
            "Cycling—Sacrifice a land. (Discard this card: Draw a card.)",
            "Cycling {2}",
        ] {
            assert_eq!(
                ActivationPriceCompiler::fixed_sacrifice_cycling_price(rejected),
                None,
                "expected rejection for {rejected:?}"
            );
        }
    }
}
