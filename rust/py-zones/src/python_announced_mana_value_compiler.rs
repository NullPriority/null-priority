//! Existing announced mana-value templates, including an authenticated animated batch entry.

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, fields, get, string, truth, tuple, values,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;

const RULES: &str = "quorune.rules.announced_mana_value_target";
const ANIMATION: &str = "quorune.rules.announced_graveyard_animation";
const REANIM: &str = "quorune.compiler.reanimation_templates";
const PREFIX: &str = "announced-mana-value-target-v1+";
const ANIM_TEXT: &str = concat!(
    r"Return up to X target artifact and/or non[- ]Aura enchantment cards each with (?:mana value|converted mana cost) X or less ",
    r"from your graveyard to the battlefield[.] If X is (?P<minimum>[1-9][0-9]?) or more, those permanents are ",
    r"(?P<power>[0-9])/(?P<toughness>[1-9]) creatures in addition to their other types[.]?"
);
const BOUNCE_AND_DRAW: &str =
    r"Return target nonland permanent with mana value X to its owner['’]s hand[.] Draw a card[.]?";

const CREATURE_BOUNCE_AND_TOKENS: &str = concat!(
    r"Return target creature with mana value X to its owner['’]s hand[.] ",
    r"You create X (?P<recipe>[A-Za-z0-9 /-]+ creature tokens(?: with [A-Za-z, -]+)?)[.]?"
);

fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn normalize<'py>(text: &Value<'py>) -> PyResult<Value<'py>> {
    string(text.py(), " ").call_method1("join", (text.call_method0("split")?,))
}
fn match_full<'py>(text: &Value<'py>, pattern: &str) -> PyResult<Value<'py>> {
    let owner = text.py().import("quorune.compiler.regex_working_set")?;
    owner.call_method1("fullmatch", (pattern, text, owner.getattr("I")?))
}
fn call_rules<'py>(
    py: Python<'py>,
    name: &str,
    args: impl pyo3::call::PyCallArgs<'py>,
) -> PyResult<Value<'py>> {
    call(py, RULES, name, args, None)
}
fn compiled<'py>(
    name: &str,
    effects: &Value<'py>,
    schema: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    tuple(
        py,
        &[
            string(py, &format!("{PREFIX}{name}")),
            effects.clone(),
            schema.clone(),
            mechanics.clone(),
        ],
    )
}
fn with_template_scope<'py>(instance: &Value<'py>, method: &str) -> PyResult<Value<'py>> {
    let py = instance.py();
    let shape = instance.call_method0("compiled")?;
    let name = shape.get_item(0)?.extract::<String>()?;
    let schema = call_rules(py, method, (shape.get_item(2)?,))?;
    compiled(&name, &shape.get_item(1)?, &schema, &shape.get_item(3)?)
}

fn distinct<'py>(normalized: &Value<'py>) -> PyResult<Value<'py>> {
    let py = normalized.py();
    if match_full(normalized,r"Return from your graveyard to the battlefield any number of target creature cards that each have a different mana value X or less[.]?")?.is_none(){
        return Ok(none(py));
    }
    let mechanics = tuple(
        py,
        &[
            attr(py, REANIM, "FIXED_TARGET_REANIMATION_MECHANIC")?,
            attr(py, REANIM, "FIXED_TARGET_REANIMATION_SET_MECHANIC")?,
            attr(
                py,
                "quorune.compiler.fixed_homogeneous_target_sets",
                "FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC",
            )?,
            string(py, "cr-115-targets"),
        ],
    )?;
    compiled(
        "fixed-graveyard-reanimation-set-v1",
        &tuple(
            py,
            &[call_rules(py, "distinct_graveyard_reanimation_effect", ())?],
        )?,
        &call_rules(py, "distinct_own_graveyard_mana_value_schema", ())?,
        &mechanics,
    )
}

fn exact_bounce<'py>(text: &Value<'py>) -> PyResult<Value<'py>> {
    let py = text.py();
    let (kind, followup, declare, amount_mechanic) =
        if !match_full(text, BOUNCE_AND_DRAW)?.is_none() {
            let draw = call(
                py,
                "quorune.compiler.draw_templates",
                "fixed_draw_effect_template",
                ("Draw a card.",),
                None,
            )?;
            ("NONLAND_PERMANENT", draw, "declare_cast_x_equality", None)
        } else {
            let matched = match_full(text, CREATURE_BOUNCE_AND_TOKENS)?;
            if matched.is_none() {
                return Ok(none(py));
            }
            let token = call(
                py,
                "quorune.compiler.token_templates",
                "fixed_token_creation_effect_template",
                (format!("Create 2 {}.", matched.get_item("recipe")?.str()?),),
                None,
            )?;
            if token.is_none() {
                return Ok(none(py));
            }
            let shape = token.call_method0("compiled")?;
            let ops = values(&shape.get_item(1)?)?;
            let [creation] = ops.as_slice() else {
                return Ok(none(py));
            };
            if !get(creation, "op")?.eq("create_token")?
                || !get(creation, "controller")?.eq("$controller")?
                || !get(creation, "quantity")?.eq(2)?
                || !shape.get_item(2)?.is_none()
            {
                return Ok(none(py));
            }
            let creation = dict_copy(creation)?;
            let quantity = call(
                py,
                "quorune.query_effect_amount_model",
                "CastXAmountSpec",
                (),
                None,
            )?
            .call_method0("to_dict")?;
            creation.set_item("quantity", quantity)?;
            let shape = tuple(
                py,
                &[
                    shape.get_item(0)?,
                    tuple(py, &[creation.into_any()])?,
                    shape.get_item(2)?,
                    shape.get_item(3)?,
                ],
            )?;
            let declared = attr(
                py,
                "quorune.compiler.declared_effect_amounts",
                "DECLARED_EFFECT_AMOUNT_MECHANIC",
            )?;
            (
                "CREATURE",
                shape,
                "declare_cast_x_creature_equality",
                Some(declared),
            )
        };
    let owner = "quorune.compiler.return_to_hand_templates";
    let target = attr(py, owner, "ReturnToHandTarget")?.getattr(kind)?;
    let bounce = call(
        py,
        owner,
        "TargetedReturnToHandEffectTemplate",
        (target,),
        None,
    )?
    .call_method0("compiled")?;
    let sequence = "quorune.compiler.fixed_effect_clause_sequences";
    let mut ops = values(&bounce.get_item(1)?)?;
    ops.extend(values(&followup.get_item(1)?)?);
    let mut covered = vec![attr(py, sequence, "FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC")?];
    covered.extend(values(&bounce.get_item(3)?)?);
    covered.extend(values(&followup.get_item(3)?)?);
    covered.extend(amount_mechanic);
    let joint = call(
        py,
        sequence,
        "FixedEffectClauseSequenceTemplate",
        (
            (bounce.get_item(0)?, followup.get_item(0)?),
            tuple(py, &ops)?,
            bounce.get_item(2)?,
            tuple(py, &covered)?,
        ),
        None,
    )?;
    with_template_scope(&joint, declare)
}

fn animation<'py>(normalized: &Value<'py>) -> PyResult<Value<'py>> {
    let py = normalized.py();
    let matched = match_full(normalized, ANIM_TEXT)?;
    if matched.is_none() {
        return Ok(none(py));
    }
    let number = |key: &str| -> PyResult<Value<'py>> {
        call(py, "builtins", "int", (matched.get_item(key)?,), None)
    };
    let effect = call(
        py,
        ANIMATION,
        "announced_graveyard_animation_result",
        (number("minimum")?, number("power")?, number("toughness")?),
        None,
    )?;
    let target = call(
        py,
        ANIMATION,
        "announced_graveyard_animation_target",
        (),
        None,
    )?;
    let mechanics = tuple(
        py,
        &[
            attr(py, ANIMATION, "MECHANIC")?,
            attr(py, REANIM, "FIXED_TARGET_REANIMATION_MECHANIC")?,
            attr(py, REANIM, "FIXED_TARGET_REANIMATION_SET_MECHANIC")?,
            attr(
                py,
                "quorune.compiler.fixed_homogeneous_target_sets",
                "FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC",
            )?,
            string(py, "cr-115-targets"),
        ],
    )?;
    compiled(
        "announced-controlled-animated-graveyard-return-v1",
        &tuple(py, &[effect])?,
        &target,
        &mechanics,
    )
}

fn merge_rows<'py>(rows: &Value<'py>, mana_cost: &Value<'py>) -> PyResult<Value<'py>> {
    let py = rows.py();
    if rows.len()? != 2 {
        return Ok(rows.clone());
    }
    let first = rows.get_item(0)?;
    let second = rows.get_item(1)?;
    let joined = format!(
        "{} {}",
        first.get_item(1)?.str()?,
        second.get_item(1)?.str()?
    );
    let material = normalize(&string(py, &joined))?;
    if match_full(&material, BOUNCE_AND_DRAW)?.is_none()
        && match_full(&material, CREATURE_BOUNCE_AND_TOKENS)?.is_none()
        && match_full(&material, ANIM_TEXT)?.is_none()
    {
        return Ok(rows.clone());
    }
    let symbols = call(
        py,
        "quorune.util",
        "mana_cost_to_vector",
        (mana_cost,),
        None,
    )?
    .get_item(1)?;
    if !symbols.call_method1("count", ("X",))?.eq(1)? {
        return Ok(rows.clone());
    }
    let prior = first.get_item(2)?;
    let next = second.get_item(2)?;
    let span = call(
        py,
        "quorune.compiler.ir_model",
        "SourceSpan",
        (
            prior.getattr("start")?,
            next.getattr("end")?,
            prior.getattr("line")?,
        ),
        None,
    )?;
    let original = format!(
        "{}\n{}",
        first.get_item(0)?.str()?,
        second.get_item(0)?.str()?
    );
    tuple(py, &[tuple(py, &[string(py, &original), material, span])?])
}

fn cast<'py>(text: &Value<'py>, has_x: bool) -> PyResult<Value<'py>> {
    let py = text.py();
    if !has_x {
        return Ok(none(py));
    }
    let normalized = normalize(text)?;
    let exact = normalized.extract::<String>()?;
    let lowered = exact
        .strip_suffix('.')
        .unwrap_or(&exact)
        .to_ascii_lowercase();
    if lowered == "gain control of target creature with mana value x" {
        let instance = call(
            py,
            "quorune.compiler.fixed_control_templates",
            "fixed_control_effect_template",
            ("Gain control of target creature.",),
            Some(&fields!(py,"source_is_permanent"=>false)),
        )?;
        return if instance.is_none() {
            Ok(instance)
        } else {
            with_template_scope(&instance, "declare_cast_x_creature_equality")
        };
    }
    let ordinary = match lowered.as_str() {
        "counter target spell with mana value x" => Some((
            "quorune.compiler.counter_templates",
            "targeted_counter_effect_template",
            "Counter target spell.",
            "declare_cast_x_spell_equality",
        )),
        "destroy target creature with mana value x" => Some((
            "quorune.compiler.destruction_templates",
            "targeted_destruction_effect_template",
            "Destroy target creature.",
            "declare_cast_x_creature_equality",
        )),
        _ => None,
    };
    if let Some((owner, parser, body, scope)) = ordinary {
        let instance = call(py, owner, parser, (body,), None)?;
        return if instance.is_none() {
            Ok(instance)
        } else {
            with_template_scope(&instance, scope)
        };
    }
    for result in [
        exact_bounce(&normalized)?,
        distinct(&normalized)?,
        animation(&normalized)?,
    ] {
        if !result.is_none() {
            return Ok(result);
        }
    }
    if !match_full(&normalized,r"return target creature card with mana value X or less from your graveyard to the battlefield[.]?")?.is_none(){
        let rx=py.import("quorune.compiler.regex_working_set")?;
        let sample=rx.call_method("sub",("mana value X","mana value 1",normalized),Some(&fields!(py,"flags"=>rx.getattr("I")?)))?;
        let instance=call(py,REANIM,"fixed_target_reanimation_effect_template",(sample,),None)?;
        return if instance.is_none(){Ok(instance)}else{with_template_scope(&instance,"declare_own_graveyard_mana_value_limit")};
    }
    let trimmed = text.call_method0("strip")?;
    let found = match_full(
        &trimmed,
        r"(?P<result>(?:Exile|Gain control of) target [^.]+?) with mana value X or less[.]?",
    )?;
    if found.is_none() {
        return Ok(none(py));
    }
    let text = format!(
        "{} with mana value 0 or less.",
        found.get_item("result")?.str()?
    );
    let mut instance = call(
        py,
        "quorune.compiler.exile_templates",
        "targeted_exile_effect_template",
        (&text,),
        None,
    )?;
    if instance.is_none() {
        instance = call(
            py,
            "quorune.compiler.fixed_control_templates",
            "fixed_control_effect_template",
            (&text,),
            Some(&fields!(py,"source_is_permanent"=>false)),
        )?;
    }
    if instance.is_none() {
        Ok(instance)
    } else {
        with_template_scope(&instance, "declare_announced_mana_value_limit")
    }
}

fn ordinary_ability(ability: &Value<'_>, sorcery: bool) -> PyResult<bool> {
    Ok(ability.getattr("zones")?.eq(("battlefield",))?
        && truth(&ability.getattr("sorcery_speed")?)? == sorcery
        && !truth(&ability.getattr("activation_conditions")?)?)
}
fn activation_cost<'py>(ability: &Value<'py>) -> PyResult<Value<'py>> {
    call(
        ability.py(),
        "quorune.compiler.activated_costs",
        "activated_ability_cost",
        (ability,),
        None,
    )
}

fn activated<'py>(ability: &Value<'py>, text: &Value<'py>) -> PyResult<Value<'py>> {
    let py = ability.py();
    let named = call(
        py,
        "quorune.compiler.named_counter_bounce",
        "named_counter_bounce_template",
        (ability, text),
        None,
    )?;
    if !named.is_none() {
        return compiled(
            &named.get_item(0)?.extract::<String>()?,
            &named.get_item(1)?,
            &named.get_item(2)?,
            &named.get_item(3)?,
        );
    }
    let trimmed = text.call_method0("strip")?;
    if ordinary_ability(ability, true)? {
        if !match_full(&trimmed,concat!(r"Return target Saga card with mana value X from your graveyard to the battlefield ",
            r"with a finality counter on it[.] It gains haste until end of turn[.](?: Activate only as a sorcery[.])?"))?.is_none()
            && truth(&call_rules(py,"exact_saga_return_x_activation_price",(activation_cost(ability)?,))?)?
        {
            let owner="quorune.rules.reanimation_followup";
            let after=attr(py,owner,"ReanimationFinalityHaste")?.call_method0("to_dict")?;
            let entry=fields!(py,"op"=>"reanimate","schema_version"=>attr(py,owner,"REANIMATION_FINALITY_HASTE_VERSION")?,
                "card"=>"$target.0","controller"=>"$controller","tapped"=>false,"followup"=>after);
            let deps=tuple(py,&[attr(py,REANIM,"FIXED_TARGET_REANIMATION_MECHANIC")?,
                attr(py,"quorune.reanimation_entry_counters","REANIMATION_ENTRY_COUNTER_MECHANIC")?, string(py,"cr-115-targets")])?;
            return compiled("fixed-saga-finality-haste-reanimation-v1",&tuple(py,&[entry.into_any()])?,
                &call_rules(py,"saga_activation_graveyard_schema",())?,&deps);
        }
        if !match_full(&trimmed,r"Return target artifact or enchantment card with mana value X or less from your graveyard to the battlefield[.]?")?.is_none()
            && truth(&call_rules(py,"exact_land_return_x_activation_price",(activation_cost(ability)?,))?)?
        {
            let instance=call(py,REANIM,"fixed_target_reanimation_effect_template",(
                "Return target artifact or enchantment card with mana value 1 or less from your graveyard to the battlefield.",),None)?;
            return if instance.is_none(){Ok(instance)}else{with_template_scope(&instance,"declare_activation_graveyard_mana_value_limit")};
        }
    }
    if truth(&ability.getattr("announced_energy_reanimation")?)? {
        let owner = "quorune.rules.announced_energy_reanimation";
        if !truth(&call(
            py,
            owner,
            "energy_reanimation_text_matches",
            (ability.getattr("cost_text")?, text),
            None,
        )?)? {
            return Ok(none(py));
        }
        let instance = call(
            py,
            REANIM,
            "fixed_target_reanimation_effect_template",
            ("Return target creature card from your graveyard to the battlefield.",),
            None,
        )?;
        if instance.is_none() {
            return Ok(instance);
        }
        let built = instance.call_method0("compiled")?;
        return compiled(
            &built.get_item(0)?.extract::<String>()?,
            &built.get_item(1)?,
            &call(
                py,
                owner,
                "declared_energy_reanimation_target_schema",
                (),
                None,
            )?,
            &built.get_item(3)?,
        );
    }
    let destroy_match = match_full(
        &trimmed,
        r"Destroy target (?P<domain>noncreature artifact|artifact or creature|nonblack creature) with mana value X[.]?",
    )?;
    if !ordinary_ability(ability, false)? || destroy_match.is_none() {
        return Ok(none(py));
    }
    let domain = destroy_match
        .get_item("domain")?
        .extract::<String>()?
        .to_ascii_lowercase();
    let (price, declarer) = match domain.as_str() {
        "nonblack creature" => (
            "exact_nonblack_creature_destruction_price",
            "declare_activation_nonblack_creature_mana_value_equality",
        ),
        "artifact or creature" => (
            "exact_artifact_destruction_price",
            "declare_activation_artifact_or_creature_mana_value_equality",
        ),
        "noncreature artifact" => (
            "exact_artifact_destruction_price",
            "declare_activation_mana_value_equality",
        ),
        _ => return Ok(none(py)),
    };
    if !truth(&call_rules(py, price, (activation_cost(ability)?,))?)? {
        return Ok(none(py));
    }
    let sample = format!("Destroy target {domain} with mana value 0.");
    let instance = call(
        py,
        "quorune.compiler.destruction_templates",
        "targeted_destruction_effect_template",
        (sample,),
        None,
    )?;
    if instance.is_none() {
        Ok(instance)
    } else {
        with_template_scope(&instance, declarer)
    }
}

fn is_closed(program: &Value<'_>, body_closed: &Value<'_>) -> PyResult<bool> {
    let py = program.py();
    let cap = call_rules(
        py,
        "announced_mana_value_capability",
        (program.getattr("target_schema")?,),
    )?;
    if !program.getattr("capability_dependencies")?.contains(cap)? {
        return Ok(false);
    }
    let provenance = program.getattr("provenance")?;
    let template = get(&provenance, "template_id")?;
    if !truth(&template)? {
        return Ok(false);
    }
    let original = template.str()?.to_string_lossy().into_owned();
    let Some(known) = original.strip_prefix(PREFIX) else {
        return Ok(false);
    };
    let projected = match call_rules(py, "project_announced_target_program", (program,)) {
        Err(error)
            if error.is_instance_of::<PyValueError>(py)
                || error.is_instance_of::<PyTypeError>(py) =>
        {
            return Ok(false);
        }
        other => other?,
    };
    let revised = dict_copy(&projected.getattr("provenance")?)?;
    let target_schema = program.getattr("target_schema")?;
    let animation = attr(py, ANIMATION, "AnnouncedGraveyardAnimation")?;
    if truth(&animation.call_method1("marked_schema", (&target_schema,))?)? {
        return Ok(known == "announced-controlled-animated-graveyard-return-v1"
            && program
                .getattr("capability_dependencies")?
                .contains("zone.reanimate.announced_prospective_animation")?);
    }
    revised.set_item("template_id", known)?;
    let body = call(
        py,
        "dataclasses",
        "replace",
        (&projected,),
        Some(&fields!(py,"provenance"=>revised)),
    )?;
    truth(&body_closed.call1((body,))?)
}

#[pyclass(module = "_np_rules_native")]
pub struct AnnouncedManaValueTargetCompiler;
#[pymethods]
impl AnnouncedManaValueTargetCompiler {
    #[staticmethod]
    fn cast<'py>(text: &Value<'py>, has_x: bool) -> PyResult<Value<'py>> {
        cast(text, has_x)
    }
    #[staticmethod]
    fn distinct<'py>(text: &Value<'py>) -> PyResult<Value<'py>> {
        distinct(&normalize(text)?)
    }
    #[staticmethod]
    fn merge_rows<'py>(rows: &Value<'py>, mana_cost: &Value<'py>) -> PyResult<Value<'py>> {
        merge_rows(rows, mana_cost)
    }
    #[staticmethod]
    fn activated<'py>(ability: &Value<'py>, text: &Value<'py>) -> PyResult<Value<'py>> {
        activated(ability, text)
    }
    #[staticmethod]
    fn is_closed(program: &Value<'_>, body_closed: &Value<'_>) -> PyResult<bool> {
        is_closed(program, body_closed)
    }
}
