//! Full-consumption copy lowering with versioned recipe ownership.

use std::collections::BTreeSet;

use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict};

use np_python_bridge::python_scalar_bridge::{
    Optional, Value, attr, call, dict_copy, fields, get, optional, string, truth, tuple, values,
};

const SELF: &str = "quorune.compiler.token_copy_templates";
const MODEL: &str = "quorune.token_copy_recipes";
const REGEX: &str = "quorune.compiler.regex_working_set";
const FIXED: &str = "quorune.fixed_token_production";
const CORE: &[&str] = &[
    "fixed-token-production",
    "fixed-token-copy",
    "cr-111-tokens",
    "cr-707-copying-objects",
];
const NAMED_SUBJECT: &str = "target noncreature artifact you control";

fn terms<'py>(py: Python<'py>, words: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &words
            .iter()
            .map(|word| string(py, word))
            .collect::<Vec<_>>(),
    )
}
fn normalize(py: Python<'_>, text: &str) -> PyResult<String> {
    string(py, " ")
        .call_method1("join", (string(py, text).call_method0("split")?,))?
        .extract()
}
fn folded(value: &Value<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}
fn strip(value: &Value<'_>) -> PyResult<String> {
    value.call_method0("strip")?.extract()
}
fn rule<'py>(
    py: Python<'py>,
    method: &str,
    pattern: &str,
    text: &str,
    ignore: bool,
) -> Optional<'py> {
    let value = if ignore {
        call(
            py,
            REGEX,
            method,
            (pattern, text, attr(py, REGEX, "I")?),
            None,
        )?
    } else {
        call(py, REGEX, method, (pattern, text), None)?
    };
    Ok(optional(value))
}
fn full<'py>(py: Python<'py>, pattern: &str, text: &str) -> Optional<'py> {
    rule(py, "fullmatch", pattern, text, true)
}
fn copy_exception<'py>(
    py: Python<'py>,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Value<'py>> {
    call(py, MODEL, "TokenCopyExceptionSpec", (), kwargs)
}
fn split_at_boundary(value: &mut String, offset: &Value<'_>, before: bool) -> PyResult<()> {
    let bound = offset.extract::<usize>()?;
    if before {
        *value = value.chars().take(bound).collect();
    } else {
        *value = value
            .chars()
            .skip(bound)
            .collect::<String>()
            .trim()
            .to_owned();
    }
    Ok(())
}
fn color_symbol(word: &str) -> &str {
    match word {
        "white" => "W",
        "blue" => "U",
        "black" => "B",
        "red" => "R",
        "green" => "G",
        _ => "",
    }
}
fn subtype<'py>(py: Python<'py>, name: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        py,
        "quorune.creature_subtypes",
        "canonical_creature_subtype",
        (name,),
        None,
    )
}
fn words<'py>(py: Python<'py>, text: &str, distinct: bool) -> Optional<'py> {
    let mut result = Vec::new();
    let mut existing = BTreeSet::new();
    for word in string(py, text).call_method0("split")?.try_iter()? {
        let normalized = subtype(py, &word?)?;
        if normalized.is_none() || (distinct && !existing.insert(normalized.extract::<String>()?)) {
            return Ok(None);
        }
        result.push(normalized);
    }
    Ok(Some(tuple(py, &result)?))
}
fn int_from<'py>(matched: &Value<'py>, group: &str) -> PyResult<Value<'py>> {
    call(
        matched.py(),
        "builtins",
        "int",
        (matched.get_item(group)?,),
        None,
    )
}

fn fixed_exception<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let stripped = strip(&string(py, text))?;
    let mut text = stripped.trim_end_matches('.').to_owned();
    let mut keywords = Vec::new();
    if let Some(keyword) = rule(
        py,
        "search",
        r" and (?:it has|the token has) (?P<keywords>flying(?: and haste)?|haste)$",
        &text,
        true,
    )? {
        let raw = folded(&keyword.get_item("keywords")?)?;
        for word in raw.split(" and ") {
            keywords.push(string(py, word).call_method0("title")?);
        }
        split_at_boundary(&mut text, &keyword.call_method0("start")?, true)?;
    }
    if text.is_empty() {
        return Ok(Some(copy_exception(py, None)?));
    }
    if keywords.is_empty()
        && matches!(
            folded(&string(py, &text))?.as_str(),
            "it's legendary" | "it is legendary" | "the token is legendary"
        )
    {
        let fields = fields!(
            py,
            "schema_version" => attr(py, MODEL, "LEGENDARY_COPY_EXCEPTION_VERSION")?,
            "add_supertypes" => ("legendary",)
        );
        return Ok(Some(copy_exception(py, Some(&fields))?));
    }
    let remove = rule(
        py,
        "match",
        r"^(?:it's not|it isn't|they aren't|they're not|the token isn't|the token is not|the tokens aren't) legendary(?: and )?",
        &text,
        true,
    )?;
    let fields =
        fields!(py,"remove_legendary"=>remove.is_some(),"add_keywords"=>tuple(py,&keywords)?);
    if let Some(remove) = remove {
        split_at_boundary(&mut text, &remove.call_method0("end")?, false)?;
        if text.is_empty() {
            return Ok(Some(copy_exception(py, Some(&fields))?));
        }
    }
    text = call(
        py,
        REGEX,
        "sub",
        (r"^(?:it's|it is|the token is) ", "", text),
        Some(&fields!(py,"flags"=>attr(py,REGEX,"I")?)),
    )?
    .extract()?;
    if let Some(additive) = full(
        py,
        concat!(
            r"(?:an? )?(?P<power>[0-9]+)/(?P<toughness>[0-9]+) ",
            r"(?P<color>white|blue|black|red|green) (?P<subtype>[a-z'-]+) creature in addition to its other colors and types"
        ),
        &text,
    )? {
        let model = subtype(py, &additive.get_item("subtype")?)?;
        if model.is_none() {
            return Ok(None);
        }
        fields.set_item(
            "schema_version",
            attr(py, MODEL, "ADDITIVE_COLOR_COPY_EXCEPTION_VERSION")?,
        )?;
        fields.set_item("power", int_from(&additive, "power")?)?;
        fields.set_item("toughness", int_from(&additive, "toughness")?)?;
        fields.set_item(
            "add_colors",
            (color_symbol(&folded(&additive.get_item("color")?)?),),
        )?;
        fields.set_item("add_card_types", ("creature",))?;
        fields.set_item("add_subtypes", (model,))?;
        return Ok(Some(copy_exception(py, Some(&fields))?));
    }
    if let Some(addition) = full(
        py,
        r"(?:an? )?(?P<description>.+?) in addition to (?:its|their) other (?P<creature_only>creature )?types",
        &text,
    )? {
        let description = folded(&addition.get_item("description")?)?;
        let creature_only = truth(&addition.get_item("creature_only")?)?;
        if matches!(description.as_str(), "artifact" | "enchantment") {
            if creature_only {
                return Ok(None);
            }
            fields.set_item("add_card_types", (description,))?;
            return Ok(Some(copy_exception(py, Some(&fields))?));
        }
        if let Some(typed) = full(
            py,
            r"(?:(?P<subtypes>[a-z'-]+(?: [a-z'-]+)*) )?(?P<cardtype>artifact|enchantment) creature",
            &description,
        )? {
            if creature_only {
                return Ok(None);
            }
            let raw: Option<String> = typed.get_item("subtypes")?.extract()?;
            let Some(terms) = words(py, raw.as_deref().unwrap_or(""), true)? else {
                return Ok(None);
            };
            fields.set_item("add_card_types", (typed.get_item("cardtype")?, "creature"))?;
            fields.set_item("add_subtypes", terms)?;
            return Ok(Some(copy_exception(py, Some(&fields))?));
        }
        if let Some(base) = full(
            py,
            concat!(
                r"(?P<power>\d+)/(?P<toughness>\d+) (?:(?P<color>white|blue|black|red|green) )?",
                r"(?P<subtype>[a-z'-]+)(?: (?P<cardtype>artifact|enchantment))?(?: creature)?"
            ),
            &description,
        )? {
            let card = base.get_item("cardtype")?;
            if creature_only && truth(&card)? {
                return Ok(None);
            }
            let model = subtype(py, &base.get_item("subtype")?)?;
            if model.is_none() {
                return Ok(None);
            }
            let mut types = Vec::new();
            if truth(&card)? {
                types.push(card);
            }
            types.push(string(py, "creature"));
            fields.set_item("add_card_types", tuple(py, &types)?)?;
            fields.set_item("add_subtypes", (model,))?;
            fields.set_item("power", int_from(&base, "power")?)?;
            fields.set_item("toughness", int_from(&base, "toughness")?)?;
            let hue: Option<String> = base.get_item("color")?.extract()?;
            if let Some(color) = hue {
                fields.set_item("colors", (color_symbol(&color),))?;
            }
            return Ok(Some(copy_exception(py, Some(&fields))?));
        }
        let Some(terms) = words(py, &description, false)? else {
            return Ok(None);
        };
        if !truth(&terms)? {
            return Ok(None);
        }
        fields.set_item("add_subtypes", terms)?;
        return Ok(Some(copy_exception(py, Some(&fields))?));
    }
    if let Some(haste) = full(
        py,
        r"(?:it has|the token has) (?P<keywords>flying|haste)(?: and (?:it isn't|it's not) legendary)?",
        &text,
    )? {
        let removes =
            truth(&get(fields.as_any(), "remove_legendary")?)? || text.contains("legendary");
        fields.set_item("remove_legendary", removes)?;
        fields.set_item(
            "add_keywords",
            (haste.get_item("keywords")?.call_method0("title")?,),
        )?;
        return Ok(Some(copy_exception(py, Some(&fields))?));
    }
    let Some(base) = full(
        py,
        concat!(
            r"(?:a )?(?P<power>\d+)/(?P<toughness>\d+)(?: (?P<color>white|blue|black|red|green|colorless))?",
            r"(?: (?P<subtype>[A-Za-z][A-Za-z'-]*))?"
        ),
        &text,
    )?
    else {
        return Ok(None);
    };
    let raw = base.get_item("subtype")?;
    if truth(&raw)? {
        let model = subtype(py, &raw)?;
        if model.is_none() {
            return Ok(None);
        }
        fields.set_item("creature_subtypes", (model,))?;
    }
    fields.set_item("power", int_from(&base, "power")?)?;
    fields.set_item("toughness", int_from(&base, "toughness")?)?;
    let hue = base.get_item("color")?;
    if truth(&hue)? {
        let hue = folded(&hue)?;
        let color = color_symbol(&hue);
        if color.is_empty() {
            fields.set_item("colors", tuple(py, &[])?)?;
        } else {
            fields.set_item("colors", (color,))?;
        }
    }
    Ok(Some(copy_exception(py, Some(&fields))?))
}

fn template<'py>(
    id: &Value<'py>,
    effect: &Value<'py>,
    target: Option<Value<'py>>,
    mechanics: &[Value<'py>],
) -> PyResult<Value<'py>> {
    let py = id.py();
    let fields = fields!(py,"template_id"=>id,"effect"=>effect,"mechanics"=>tuple(py,mechanics)?);
    if let Some(target) = target {
        fields.set_item("target_schema", target)?;
    }
    call(py, FIXED, "FixedTokenCreationTemplate", (), Some(&fields))
}
fn base_mechanics<'py>(py: Python<'py>) -> PyResult<Vec<Value<'py>>> {
    let mut rules = values(&terms(py, CORE)?)?;
    rules[0] = attr(py, FIXED, "FIXED_TOKEN_PRODUCTION_MECHANIC_ID")?;
    Ok(rules)
}

fn batch_recipe<'py>(
    py: Python<'py>,
    variant: &str,
    version: u8,
    named: bool,
) -> PyResult<Value<'py>> {
    let kind = attr(py, MODEL, "TokenCopyBatchKind")?.getattr(variant)?;
    let spec = call(
        py,
        MODEL,
        "TokenCopyBatchSpec",
        (kind,),
        Some(&fields!(py,"schema_version"=>version)),
    )?;
    let mut mechanics = vec![attr(py, MODEL, "TOKEN_COPY_BATCH_MECHANIC")?];
    mechanics.extend(base_mechanics(py)?);
    if matches!(
        variant,
        "BOUNDED_OPPOSING_COPIES" | "OPPOSING_PERMANENT_PAIR"
    ) {
        mechanics.push(string(py, "cr-115-targets"));
    } else if variant == "ANNOUNCED_PERMANENT_MULTICOPIES" {
        mechanics.extend([
            string(py, "cr-115-targets"),
            string(py, "mana-announced-target-set"),
        ]);
    } else if truth(&spec.getattr("uses_announced_models")?)? {
        mechanics.extend([
            string(py, "cr-115-targets"),
            attr(
                py,
                "quorune.compiler.any_number_target_sets",
                "ANY_NUMBER_TARGET_MECHANIC",
            )?,
        ]);
        if variant == "ANNOUNCED_OPPONENT_CREATURES" {
            mechanics.push(attr(
                py,
                "quorune.compiler.per_player_target_sets",
                "PER_PLAYER_TARGET_MECHANIC",
            )?);
        }
    } else if truth(&spec.getattr("targets_player")?)? {
        mechanics.push(string(py, "cr-115-targets"));
    }
    let id = if named {
        attr(py, MODEL, "CHOSEN_ENTRY_TOKEN_COPY_TEMPLATE")?
    } else {
        string(py, "create-current-battlefield-copy-batch-v1")
    };
    template(
        &id,
        &spec.call_method0("to_effect")?,
        Some(spec.getattr("target_schema")?),
        &mechanics,
    )
}
fn batch<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    let text = folded(&string(py, text))?;
    let (variant, version) = match text.as_str() {
        "for each creature target player controls, create a token that's a copy of that creature." => {
            ("TARGET_PLAYER_CREATURES", 1)
        }
        "for each token you control, create a token that's a copy of that permanent." => {
            ("CONTROLLER_TOKENS", 1)
        }
        "for each creature token you control, create a token that's a copy of that creature."
        | "for each creature token you control, create a token that copies that creature." => {
            ("CONTROLLER_CREATURE_TOKENS", 6)
        }
        "for each token you control that entered this turn, create a token that's a copy of it." => {
            ("CONTROLLER_ENTERED_TOKENS", 5)
        }
        "for each nontoken creature you control, create a token that's a copy of that creature, except it isn't legendary." => {
            ("CONTROLLER_NONTOKEN_CREATURES", 1)
        }
        "choose each artifact creature you control. for each creature chosen this way, create a token that's a copy of it." => {
            ("CONTROLLER_ARTIFACT_CREATURES", 1)
        }
        "for each opponent, you create a token that's a copy of up to one target creature that player controls." => {
            ("ANNOUNCED_OPPONENT_CREATURES", 2)
        }
        "choose any number of target creatures you control. for each of them, create a token that's a copy of that creature, except it has haste. exile those tokens at the beginning of the next end step." => {
            ("ANNOUNCED_HASTY_COPIES", 3)
        }
        "choose up to two target creatures you don't control. for each of those creatures, create a token that's a copy of that creature. those tokens gain haste. exile them at the beginning of the next end step." => {
            ("BOUNDED_OPPOSING_COPIES", 9)
        }
        "create two tokens that are copies of target permanent an opponent controls. they gain haste. at the beginning of the next end step, sacrifice them." => {
            ("OPPOSING_PERMANENT_PAIR", 10)
        }
        "for each of x target permanents, create x tokens that are copies of it."
        | "for each of x target permanents, create x tokens that are copies of that permanent." => {
            (
                "ANNOUNCED_PERMANENT_MULTICOPIES",
                crate::python_token_copy_batches::ANNOUNCED_PERMANENT_MULTICOPY_VERSION,
            )
        }
        _ => return Ok(None),
    };
    Ok(Some(batch_recipe(py, variant, version, false)?))
}

fn occurrence<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
    if folded(&string(py, text))?
        != "that creature's controller creates a token that's a copy of that creature."
    {
        return Ok(None);
    }
    let mut kinds = vec![attr(
        py,
        "quorune.token_copy_recipient_model",
        "OCCURRENCE_COPY_RECIPIENT_MECHANIC",
    )?];
    kinds.extend(base_mechanics(py)?);
    let effect = call(
        py,
        "quorune.rules.token_copy_recipients",
        "occurrence_controller_copy_effect",
        (),
        None,
    )?;
    Ok(Some(template(
        &string(py, "create-occurrence-controller-copy-v1"),
        &effect,
        None,
        &kinds,
    )?))
}
fn target_player<'py>(py: Python<'py>, text: &str, source: &Value<'py>) -> Optional<'py> {
    let Some(parsed) = full(
        py,
        r"Target player creates (?P<body>a token that's a copy of target creature you control)\.",
        text,
    )?
    else {
        return Ok(None);
    };
    let base = call(
        py,
        SELF,
        "token_copy_recipe_template",
        (format!("Create {}.", parsed.get_item("body")?.str()?),),
        Some(&fields!(py,"source_name"=>source)),
    )?;
    if base.is_none() {
        return Ok(None);
    }
    let effect = dict_copy(&base.getattr("effect")?)?;
    let binding = "quorune.token_copy_recipient_model";
    effect.set_item("controller", "$target.0")?;
    effect.set_item(
        attr(py, binding, "COPY_RECIPIENT_FIELD")?,
        call(py, binding, "TokenCopyRecipientBinding", (), None)?.call_method0("to_dict")?,
    )?;
    let mut kinds = values(&base.getattr("mechanics")?)?;
    kinds.push(attr(py, binding, "COPY_RECIPIENT_MECHANIC")?);
    let target = call(
        py,
        "copy",
        "deepcopy",
        (attr(
            py,
            "quorune.rules.token_copy_recipients",
            "COPY_TARGET_SCHEMA",
        )?,),
        None,
    )?;
    Ok(Some(template(
        &string(py, "target-player-creature-copy-v1"),
        effect.as_any(),
        Some(target),
        &kinds,
    )?))
}

fn plain_recipe<'py>(
    py: Python<'py>,
    text: &str,
    source: &Value<'py>,
    permanent: &Value<'py>,
    event: &Value<'py>,
    event_variant: &Value<'py>,
    attachment: &Value<'py>,
) -> Optional<'py> {
    let mut normalized = normalize(py, text)?;
    if let Some(result) = optional(call(
        py,
        "quorune.rules.unique_enchantment_copy",
        "unique_enchantment_copy_template",
        (&normalized, source, permanent),
        None,
    )?) {
        return Ok(Some(result));
    }
    if folded(&string(py, &normalized))?
        == "choose target artifact creature you control. for each creature chosen this way, create a token that's a copy of it."
    {
        normalized = "Create a token that's a copy of target artifact creature you control.".into();
    }
    let occurrence_variant = attr(
        py,
        "quorune.token_copy_recipient_model",
        "OTHER_NONTOKEN_CREATURE_ENTRY",
    )?;
    if event.eq("creature.enter")? && event_variant.eq(occurrence_variant)? {
        if let Some(result) = optional(call(
            py,
            SELF,
            "_occurrence_controller_copy_template",
            (&normalized,),
            None,
        )?) {
            return Ok(Some(result));
        }
    }
    if let Some(result) = optional(call(
        py,
        SELF,
        "_token_copy_batch_template",
        (&normalized,),
        None,
    )?) {
        return Ok(Some(result));
    }
    if let Some(result) = target_player(py, &normalized, source)? {
        return Ok(Some(result));
    }
    let full_fold = folded(&string(py, &normalized))?;
    let printed = full_fold.trim_end_matches('.');
    let none = py.None().into_bound(py);
    let mut kinds = base_mechanics(py)?;
    if printed
        == "populate. the token created this way gains haste. sacrifice it at the beginning of the next end step"
    {
        if !event.eq("step.begin")? {
            return Ok(None);
        }
        kinds.push(string(py, "haste"));
        return Ok(Some(template(
            &string(py, "populate-source-bound-haste-and-sacrifice-v1"),
            &call(py, FIXED, "source_bound_populate_effect", (), None)?,
            Some(none),
            &kinds,
        )?));
    }
    if printed == "populate. the token enters tapped and attacking" {
        if !event.eq("creature.attacks")? {
            return Ok(None);
        }
        kinds.push(string(py, "fixed-attacking-token-result"));
        return Ok(Some(template(
            &string(py, "populate-tapped-attacking-v1"),
            fields!(py,"op"=>"populate","attacking"=>true).as_any(),
            Some(none),
            &kinds,
        )?));
    }
    if printed == "populate" {
        return Ok(Some(template(
            &string(py, "populate-copiable-creature-token-v1"),
            fields!(py,"op"=>"populate").as_any(),
            Some(none),
            &kinds,
        )?));
    }
    let mut cleanup = "none".to_owned();
    let mut haste = false;
    let mut duration = "zone_object";
    if let Some(found) = rule(
        py,
        "search",
        r"\. (?P<move>Exile|Sacrifice) (?:it|them|that token|those tokens) at the beginning of the next end step\.?$",
        &normalized,
        true,
    )? {
        cleanup = format!("{}_next_end_step", folded(&found.get_item("move")?)?);
        split_at_boundary(&mut normalized, &found.call_method0("start")?, true)?;
        normalized = format!("{}.", normalized.trim_end_matches('.'));
    }
    if let Some(found) = rule(
        py,
        "search",
        r"\. (?:It|They|That token|Those tokens) gains? haste(?P<duration> until end of turn)?\.?$",
        &normalized,
        true,
    )? {
        haste = true;
        if truth(&found.get_item("duration")?)? {
            duration = "until_end_of_turn";
        }
        split_at_boundary(&mut normalized, &found.call_method0("start")?, true)?;
        normalized = format!("{}.", normalized.trim_end_matches('.'));
    }
    let Some(found) = full(
        py,
        concat!(
            r"^Create (?P<count>a|one|two|three|four|five|[1-5]) (?P<tapped>tapped )?tokens? ",
            r"that(?:'s| are) (?:a copy|copies) of (?P<body>.+?)\.?$"
        ),
        &normalized,
    )?
    else {
        return Ok(None);
    };
    let raw: String = found.get_item("body")?.extract()?;
    let body = raw.trim_end_matches('.');
    let pivot = call(
        py,
        REGEX,
        "split",
        (r", except ", body),
        Some(&fields!(py,"maxsplit"=>1,"flags"=>attr(py,REGEX,"I")?)),
    )?;
    let subject: String = pivot.get_item(0)?.extract()?;
    let exception_text = if pivot.len()? == 2 {
        pivot.get_item(1)?.extract()?
    } else {
        String::new()
    };
    let amount = call(py, SELF, "fixed_number", (found.get_item("count")?,), None)?;
    let taps = truth(&found.get_item("tapped")?)?;
    let base = folded(&string(py, &subject))?;
    let named = full(
        py,
        concat!(
            r"^its name is (?P<name>[A-Za-z][A-Za-z0-9'\u2019-]*(?: [A-Za-z0-9'\u2019-]+)*) and ",
            r"(?P<addition>it's a [0-9]+/[0-9]+ [A-Za-z'-]+ artifact creature in addition to its other types)$"
        ),
        &exception_text,
    )?;
    if named.is_some()
        && (base != NAMED_SUBJECT
            || !amount.eq(1)?
            || taps
            || cleanup != "sacrifice_next_end_step"
            || !haste
            || duration != "until_end_of_turn")
    {
        return Ok(None);
    }
    let exception_input = if let Some(named) = &named {
        named.get_item("addition")?
    } else {
        string(py, &exception_text)
    };
    let mut exception = call(py, SELF, "_fixed_exception", (exception_input,), None)?;
    if exception.is_none() {
        return Ok(None);
    }
    if let Some(named) = &named {
        exception = call(
            py,
            "dataclasses",
            "replace",
            (exception,),
            Some(&fields!(py,"schema_version"=>3,"name"=>named.get_item("name")?)),
        )?;
    }
    let additive = truth(&exception.getattr("add_colors")?)?;
    if additive
        && (base != "another target creature you control"
            || !amount.eq(1)?
            || taps
            || cleanup != "sacrifice_next_end_step"
            || haste
            || duration != "zone_object"
            || !exception.getattr("add_keywords")?.eq(("Flying", "Haste"))?)
    {
        return Ok(None);
    }
    let mut target = none;
    let origin = if base == "target creature card in your graveyard" {
        let plain = copy_exception(py, Some(&fields!(py,"add_card_types"=>("artifact",))))?;
        if !amount.eq(1)?
            || taps
            || !exception.eq(plain)?
            || cleanup != "sacrifice_next_end_step"
            || !haste
            || duration != "zone_object"
        {
            return Ok(None);
        }
        target = call(py, MODEL, "graveyard_target_token_copy_schema", (), None)?;
        "graveyard_target"
    } else if base.starts_with("target ") || base.starts_with("another target ") {
        let target_owner = "quorune.compiler.direct_target";
        let query = if base == "target non-saga token you control" {
            call(
                py,
                target_owner,
                "controlled_non_saga_token_target_spec",
                (),
                None,
            )?
        } else {
            call(
                py,
                target_owner,
                "direct_permanent_target_spec",
                (&subject,),
                None,
            )?
        };
        if query.is_none() {
            return Ok(None);
        }
        target = query.call_method0("to_target_schema")?;
        "target"
    } else if full(
        py,
        r"this (?:creature|artifact|permanent|Equipment)",
        &subject,
    )?
    .is_some()
        || truth(
            &call(
                py,
                "quorune.rules.source_references",
                "SourceReferenceSpec",
                (source,),
                None,
            )?
            .call_method1("matches", (&subject,))?,
        )?
    {
        if !permanent.is(&PyBool::new(py, true)) {
            return Ok(None);
        }
        "source"
    } else if base == "equipped creature" {
        let kind = attr(
            py,
            "quorune.attachment_references",
            "AttachmentReferenceKind",
        )?
        .getattr("EQUIPPED")?;
        let plain = copy_exception(py, Some(&fields!(py,"remove_legendary"=>true)))?;
        if !permanent.is(&PyBool::new(py, true))
            || !attachment.is(kind)
            || !amount.eq(1)?
            || taps
            || !exception.eq(plain)?
            || cleanup != "none"
            || !haste
            || duration != "zone_object"
        {
            return Ok(None);
        }
        "source_attachment"
    } else if base == "enchanted creature" {
        let kind = attr(
            py,
            "quorune.attachment_references",
            "AttachmentReferenceKind",
        )?
        .getattr("ENCHANTED")?;
        if !permanent.is(&PyBool::new(py, true))
            || !attachment.is(kind)
            || cleanup != "none"
            || haste
        {
            return Ok(None);
        }
        "source_attachment"
    } else if matches!(
        base.as_str(),
        "that creature" | "that artifact" | "that permanent" | "it"
    ) {
        let id: Option<String> = event.extract()?;
        if !matches!(
            id.as_deref(),
            Some(
                "permanent.enter"
                    | "artifact.enter"
                    | "creature.enter"
                    | "creature.dies"
                    | "permanent.graveyard"
                    | "permanent.leave"
            )
        ) {
            return Ok(None);
        }
        "event_object"
    } else {
        return Ok(None);
    };
    let maybe_keywords = if haste {
        terms(py, &["Haste"])?
    } else {
        tuple(py, &[])?
    };
    let args = fields!(py,"origin"=>origin,"exception"=>&exception,"cleanup"=>&cleanup,"temporary_keywords"=>&maybe_keywords,"keyword_duration"=>duration);
    if origin == "source_attachment" {
        let equipped = base == "equipped creature";
        let version = if equipped {
            attr(py, MODEL, "EQUIPPED_TOKEN_COPY_VERSION")?
        } else {
            3i32.into_pyobject(py)?.into_any()
        };
        args.set_item("schema_version", version)?;
        args.set_item(
            "attachment_kind",
            if equipped { "equipped" } else { "enchanted" },
        )?;
    } else if origin == "graveyard_target" {
        args.set_item(
            "schema_version",
            attr(py, MODEL, "GRAVEYARD_TARGET_TOKEN_COPY_VERSION")?,
        )?;
    } else if named.is_some() {
        args.set_item(
            "schema_version",
            attr(py, MODEL, "NAMED_ADDITIVE_COPY_VERSION")?,
        )?;
    }
    let recipe = call(py, MODEL, "TokenCopyRecipeSpec", (), Some(&args))?;
    let mut tags: BTreeSet<String> = kinds
        .iter()
        .map(|kind| kind.extract())
        .collect::<PyResult<_>>()?;
    if !target.is_none() {
        tags.insert("cr-115-targets".into());
    }
    if cleanup != "none" {
        tags.insert("cr-603-handling-triggered-abilities".into());
    }
    for keyword in values(&exception.getattr("add_keywords")?)?
        .into_iter()
        .chain(values(&maybe_keywords)?)
    {
        tags.insert(folded(&keyword)?);
    }
    let effect = fields!(py,"op"=>"create_token","controller"=>"$controller","quantity"=>amount,"copy_spec"=>recipe.call_method0("to_dict")?);
    if taps {
        effect.set_item("tapped", true)?;
    }
    let rules: Vec<_> = tags.iter().map(|tag| string(py, tag)).collect();
    Ok(Some(template(
        &string(py, "create-copiable-token-recipe-v1"),
        effect.as_any(),
        Some(target),
        &rules,
    )?))
}

fn copied_other_legendary_death<'py>(
    node: &Value<'py>,
    line: &Value<'py>,
    material: &Value<'py>,
    span: &Value<'py>,
    registry: &Value<'py>,
    profile: &Value<'py>,
    residuals: &Value<'py>,
) -> Optional<'py> {
    let py = node.py();
    let raw: String = material.extract()?;
    let pattern = concat!(
        r"Whenever another legendary creature you control dies, create a token that['’]s a copy of that creature, ",
        r"except it(?:['’]s not| isn['’]t) legendary and it['’]s a (?P<power>[0-9]{1,2})/(?P<toughness>[0-9]{1,2}) ",
        r"(?P<color>white|blue|black|red|green) (?P<subtype>[a-z'-]+) in addition to its other colors and types[.]"
    );
    let Some(found) = full(py, pattern, &raw)? else {
        return Ok(None);
    };
    let subtype = subtype(py, &found.get_item("subtype")?)?;
    if subtype.is_none() {
        return Ok(None);
    }
    let owner = "quorune.rules.linked_death_token_copy";
    let hue = folded(&found.get_item("color")?)?;
    let effect = call(
        py,
        owner,
        "other_legendary_death_copy_effect",
        (
            color_symbol(&hue),
            subtype,
            int_from(&found, "power")?,
            int_from(&found, "toughness")?,
        ),
        None,
    )?;
    let gate = call(
        py,
        "quorune.compiler.dependency_gate",
        "explicit_capabilities_gate",
        (call(
            py,
            owner,
            "other_legendary_death_copy_scope",
            (),
            None,
        )?,),
        Some(&fields!(py,"capability_registry"=>registry,"capability_profile"=>profile)),
    )?;
    let blockers = gate.getattr("blockers")?;
    let ir = "quorune.compiler.ir_model";
    let ids = if truth(&blockers)? {
        let data = fields!(py,"kind"=>"dependency_contract","text"=>line,"span"=>span,"blockers"=>blockers,
             "reason"=>"Copying another controlled legendary death requires its sealed prior creature and copy values");
        tuple(
            py,
            &[call(py, ir, "append_residual", (residuals,), Some(&data))?],
        )?
    } else {
        tuple(py, &[])?
    };
    let exact = !truth(&ids)?;
    let closure = gate.getattr("closure")?;
    let trace = truth(&closure)?;
    let cap = if trace {
        closure.getattr("reachable")?
    } else {
        tuple(py, &[])?
    };
    let name = if trace {
        closure.getattr("profile")?
    } else {
        py.None().into_bound(py)
    };
    let hash = if trace {
        closure.getattr("fingerprint")?
    } else {
        py.None().into_bound(py)
    };
    let kwargs = fields!(py,"node_id"=>node,"kind"=>"triggered_ability","text"=>line,"span"=>span,"active_zone"=>"battlefield",
        "event"=>"creature.dies","event_condition"=>call(py,owner,"other_legendary_death_copy_condition",(),None)?,
        "effects"=>(effect,),"lowerable"=>true,"exact"=>exact,
        "template_id"=>attr(py,owner,"OTHER_LEGENDARY_DEATH_COPY_TEMPLATE")?,"residual_ids"=>ids,"mechanics"=>tuple(py,&base_mechanics(py)?)?,
        "runtime_coverage"=>(attr(py,"quorune.ability_fragments","CURRENT_ABILITY_FRAGMENT_COVERAGE")?,),"capability_dependencies"=>gate.getattr("capabilities")?,
        "capability_closure"=>cap,"capability_profile"=>name,"capability_fingerprint"=>hash);
    Ok(Some(call(py, ir, "OracleNode", (), Some(&kwargs))?))
}

fn copied_source_death<'py>(
    node: &Value<'py>,
    line: &Value<'py>,
    material: &Value<'py>,
    span: &Value<'py>,
    source: &Value<'py>,
    registry: &Value<'py>,
    profile: &Value<'py>,
    residuals: &Value<'py>,
) -> Optional<'py> {
    if let Some(new) =
        copied_other_legendary_death(node, line, material, span, registry, profile, residuals)?
    {
        return Ok(Some(new));
    }
    let py = node.py();
    let owner = "quorune.rules.linked_death_token_copy";
    let raw: String = material.extract()?;
    let Some(found) = full(
        py,
        concat!(
            r"when (?P<source>.+?) dies, if it['’]s not a token, create a token that['’]s a copy of it, ",
            r"except it['’]s an artifact in addition to its other types[.]"
        ),
        &raw,
    )?
    else {
        return Ok(None);
    };
    let matched = found.get_item("source")?;
    if folded(&matched)? != "this creature"
        && !truth(
            &call(
                py,
                "quorune.rules.source_references",
                "SourceReferenceSpec",
                (source,),
                None,
            )?
            .call_method1("matches", (matched,))?,
        )?
    {
        return Ok(None);
    }
    let gate = call(
        py,
        "quorune.compiler.dependency_gate",
        "explicit_capabilities_gate",
        (attr(py, owner, "SOURCE_DEATH_COPY_DEPENDENCIES")?,),
        Some(&fields!(py,"capability_registry"=>registry,"capability_profile"=>profile)),
    )?;
    let blockers = gate.getattr("blockers")?;
    let ir = "quorune.compiler.ir_model";
    let ids = if truth(&blockers)? {
        let reason = fields!(py,"kind"=>"dependency_contract","text"=>line,"span"=>span,"blockers"=>blockers,
            "reason"=>"Nontoken source death copying requires its sealed departure and token creation");
        tuple(
            py,
            &[call(
                py,
                ir,
                "append_residual",
                (residuals,),
                Some(&reason),
            )?],
        )?
    } else {
        tuple(py, &[])?
    };
    let exact = !truth(&ids)?;
    let closure = gate.getattr("closure")?;
    let trace = truth(&closure)?;
    let cap = if trace {
        closure.getattr("reachable")?
    } else {
        tuple(py, &[])?
    };
    let name = if trace {
        closure.getattr("profile")?
    } else {
        py.None().into_bound(py)
    };
    let hash = if trace {
        closure.getattr("fingerprint")?
    } else {
        py.None().into_bound(py)
    };
    let kwargs = fields!(py,"node_id"=>node,"kind"=>"triggered_ability","text"=>line,"span"=>span,"active_zone"=>"battlefield",
        "event"=>attr(py,owner,"SOURCE_DEATH_COPY_EVENT")?,"event_condition"=>call(py,owner,"source_death_copy_condition",(),None)?,
        "effects"=>(call(py,owner,"source_death_copy_effect",(),None)?,),"lowerable"=>true,"exact"=>exact,
        "template_id"=>attr(py,owner,"SOURCE_DEATH_COPY_TEMPLATE")?,"residual_ids"=>ids,"mechanics"=>tuple(py,&base_mechanics(py)?)?,
        "runtime_coverage"=>(attr(py,"quorune.ability_fragments","CURRENT_ABILITY_FRAGMENT_COVERAGE")?,),"capability_dependencies"=>gate.getattr("capabilities")?,
        "capability_closure"=>cap,"capability_profile"=>name,"capability_fingerprint"=>hash);
    Ok(Some(call(py, ir, "OracleNode", (), Some(&kwargs))?))
}

#[pyclass]
pub(crate) struct TokenCopyCompiler;

#[pymethods]
impl TokenCopyCompiler {
    #[staticmethod]
    fn is_noncast_illusion_entry_copy_text(text: &str) -> bool {
        text.replace('’', "'").eq_ignore_ascii_case(concat!(
            "Whenever another nontoken creature you control enters, if it wasn't cast, ",
            "create a token that's a copy of that creature, except it's a 0/1 white Illusion."
        ))
    }

    #[staticmethod]
    fn fixed_exception<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        fixed_exception(py, text)
    }
    #[staticmethod]
    fn batch<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        batch(py, text)
    }
    #[staticmethod]
    fn occurrence<'py>(py: Python<'py>, text: &str) -> Optional<'py> {
        occurrence(py, text)
    }
    #[staticmethod]
    fn target_player<'py>(py: Python<'py>, text: &str, source: &Value<'py>) -> Optional<'py> {
        target_player(py, text, source)
    }
    #[staticmethod]
    fn chosen_entry<'py>(binding: &Value<'py>, body: &str) -> Optional<'py> {
        let py = binding.py();
        if !binding
            .getattr("event")?
            .getattr("value")?
            .eq("step.begin")?
            || !binding.getattr("active_zone")?.eq("battlefield")?
            || !truth(&call(
                py,
                "quorune.controller_creature_keyword_absence",
                "is_controller_end_step_schedule",
                (binding.getattr("event_condition")?,),
                None,
            )?)?
            || normalize(py, &folded(&string(py, body))?)?
                != "for each token you control of the chosen type that entered this turn, create a token that's a copy of it."
        {
            return Ok(None);
        }
        Ok(Some(batch_recipe(
            py,
            "CONTROLLER_ENTERED_CHOSEN_TOKENS",
            4,
            true,
        )?))
    }
    #[staticmethod]
    fn token_copy_recipe_template<'py>(
        py: Python<'py>,
        text: &str,
        source: &Value<'py>,
        permanent: &Value<'py>,
        event: &Value<'py>,
        variant: &Value<'py>,
        attachment: &Value<'py>,
    ) -> Optional<'py> {
        plain_recipe(py, text, source, permanent, event, variant, attachment)
    }
    #[staticmethod]
    fn source_death_copy_node<'py>(
        node: &Value<'py>,
        line: &Value<'py>,
        material: &Value<'py>,
        span: &Value<'py>,
        source: &Value<'py>,
        registry: &Value<'py>,
        profile: &Value<'py>,
        residuals: &Value<'py>,
    ) -> Optional<'py> {
        copied_source_death(
            node, line, material, span, source, registry, profile, residuals,
        )
    }
}
