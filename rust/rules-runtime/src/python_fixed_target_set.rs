//! Validation and intent lowering shared by homogeneous target-set handlers.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySet, PyString};

use crate::python_announced_graveyard_animation::AnnouncedGraveyardAnimation as Animated;
use crate::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};

const INTENTS: &str = "quorune.semantic_runtime.intents";
const OWNER: &str = "quorune.semantic_runtime.fixed_target_set_handlers";
const ZONES: &str = "quorune.semantic_runtime.zone_move_intent";
const CONTEXT: &str = "quorune.semantic_runtime.context";
const FIXED: &[&str] = &[
    "op",
    "cards",
    "maximum_targets",
    "reason",
    "_replacement_selections",
    "announced_target_count",
];

fn error(py: Python<'_>, message: &str) -> PyErr {
    match call(py, CONTEXT, "SemanticNodeError", (message,), None) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}
fn adapted(py: Python<'_>, failure: PyErr) -> PyErr {
    let message = match failure.value(py).str() {
        Ok(message) => message.to_string_lossy().into_owned(),
        Err(reason) => return reason,
    };
    let wrapped = error(py, &message);
    wrapped.set_cause(py, Some(failure));
    wrapped
}
fn boolean(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyBool>())
}
fn integer(value: &Value<'_>) -> bool {
    value
        .get_type()
        .is(&value.py().get_type::<pyo3::types::PyInt>())
}
fn text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn marks(effect: &Value<'_>, module: &str, name: &str) -> PyResult<bool> {
    effect.contains(attr(effect.py(), module, name)?)
}
fn as_list<'py>(py: Python<'py>, fields: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &fields
            .iter()
            .map(|field| string(py, field))
            .collect::<Vec<_>>(),
    )
}

fn selected_fields<'py>(
    effect: &Value<'py>,
    context: &Value<'py>,
    operation: &Value<'py>,
    allow_replacements: bool,
    extra: &Value<'py>,
    variable_maximum: bool,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let accepted = PySet::new(py, values(extra)?)?;
    let op = operation.extract::<String>()?;
    let target_roles = effect.contains("target_roles")?;
    if target_roles {
        if !effect.get_item("target_roles")?.is(&PyBool::new(py, true))
            || effect.contains("announced_target_count")?
            || !matches!(
                op.as_str(),
                "destroy_targets"
                    | "exile_permanent_targets"
                    | "return_permanent_targets_to_owner_hand"
            )
        {
            return Err(error(
                py,
                "Target roles require an owned simultaneous operation",
            ));
        }
        accepted.add("target_roles")?;
    }
    let optional = "quorune.rules.compound_target_sets";
    let marker = attr(py, optional, "OPTIONAL_DESTROY_ROLES_VERSION_FIELD")?;
    if effect.contains(&marker)? {
        if op != "destroy_targets"
            || !truth(&call(
                py,
                optional,
                "optional_destroy_roles_payload_is_closed",
                (effect,),
                None,
            )?)?
        {
            return Err(error(
                py,
                "Optional destruction lost its exact two-role payload",
            ));
        }
        accepted.add(marker)?;
    }
    if op == "destroy_targets" && effect.contains("regeneration_prohibited")? {
        if !effect
            .get_item("regeneration_prohibited")?
            .is(&PyBool::new(py, true))
        {
            return Err(error(py, "Regeneration prohibition must be true"));
        }
        accepted.add("regeneration_prohibited")?;
    }
    let mut unknown = Vec::new();
    for field in effect.try_iter()? {
        let key = field?;
        let name: String = key.extract()?;
        if !FIXED.contains(&name.as_str()) && !accepted.contains(key)? {
            unknown.push(name);
        }
    }
    if !unknown.is_empty() {
        unknown.sort();
        return Err(error(
            py,
            &format!(
                "Fixed target-set effect has unknown fields: {}",
                unknown.join(", ")
            ),
        ));
    }
    if !get(effect, "op")?.eq(operation)? {
        return Err(error(py, "Fixed target-set operation is unsupported"));
    }
    let cards = get(effect, "cards")?;
    let maximum = get(effect, "maximum_targets")?;
    let announced = effect.contains("announced_target_count")?;
    let variable = get(effect, "announced_target_count")?.is(&PyBool::new(py, true));
    if announced && !variable {
        return Err(error(py, "Announced target-count selector must be true"));
    }
    let malformed = || {
        error(
            py,
            "Fixed target-set effects require at most their unique target bound",
        )
    };
    if !sequence(&cards) || !integer(&maximum) {
        return Err(malformed());
    }
    let refs = values(&cards)?;
    for reference in &refs {
        if !text(reference)? {
            return Err(malformed());
        }
    }
    if (!target_roles && PySet::new(py, &refs)?.len() != refs.len())
        || if variable || variable_maximum {
            maximum.lt(0)?
        } else {
            maximum.lt(1)? || maximum.gt(6)?
        }
        || call(py, "builtins", "len", (&cards,), None)?.gt(&maximum)?
    {
        return Err(malformed());
    }
    let cards = if target_roles {
        if maximum.lt(2)? || maximum.gt(4)? {
            return Err(error(py, "Target role bound is unsupported"));
        }
        let unique = attr(py, "builtins", "dict")?.call_method1("fromkeys", (&cards,))?;
        tuple(py, &values(&unique)?)?
    } else {
        tuple(py, &refs)?
    };
    let reason = get(effect, "reason")?;
    if !reason.is_none() && !text(&reason)? {
        return Err(error(
            py,
            "Fixed target-set reason must be a nonempty string",
        ));
    }
    let reason = if truth(&reason)? {
        reason
    } else {
        context.getattr("default_reason")?
    };
    let selections = effect.call_method1("get", ("_replacement_selections", tuple(py, &[])?))?;
    if !sequence(&selections) {
        return Err(error(
            py,
            "Fixed target-set replacement selections must be an array",
        ));
    }
    if !allow_replacements && truth(&selections)? {
        return Err(error(
            py,
            "Tap-state target sets do not accept replacement selections",
        ));
    }
    tuple(
        py,
        &[cards, maximum, reason, tuple(py, &values(&selections)?)?],
    )
}

fn plan<'py>(
    operation: &Value<'py>,
    handler: &Value<'py>,
    cards: &Value<'py>,
    intent: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = operation.py();
    let actual = truth(cards)?;
    let intents = if actual {
        tuple(py, &[intent.clone()])?
    } else {
        tuple(py, &[])?
    };
    call(
        py,
        INTENTS,
        "IntentPlan",
        (),
        Some(&fields!(py,"operation"=>operation,"handler_id"=>handler,
        "intents"=>intents,"result_shape"=>if actual{"single"}else{"by_player"})),
    )
}

fn destruction<'py>(
    handle: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let op = handle.getattr("operation")?;
    let base = selected_fields(
        effect,
        context,
        &op,
        true,
        &as_list(py, &["followup"])?,
        false,
    )?;
    let mut followup = none(py);
    if effect.contains("followup")? {
        let raw = effect.get_item("followup")?;
        followup = call(
            py,
            "quorune.rules.controlled_destruction_source_counters",
            "decode_announced_destruction_followup",
            (raw,),
            Some(&fields!(py,"resolved"=>true)),
        )
        .map_err(|failure| adapted(py, failure))?;
        let variable = get(effect, "announced_target_count")?.is(&PyBool::new(py, true));
        let grave = followup.is_instance(&attr(
            py,
            "quorune.rules.announced_destruction_controller_tokens",
            "AnnouncedDestructionControllerTokens",
        )?)? && truth(&followup.getattr("requires_graveyard")?)?;
        let valid = if grave {
            !variable && base.get_item(1)?.eq(3)?
        } else {
            variable
        };
        if !valid
            || effect.contains("target_roles")?
            || effect.contains("regeneration_prohibited")?
        {
            return Err(error(
                py,
                "Controller tokens require their original ordinary destruction target bound",
            ));
        }
    }
    let cards = base.get_item(0)?;
    let intent = call(
        py,
        INTENTS,
        "DestroyPermanentTargetsIntent",
        (),
        Some(&fields!(py,"actor"=>context.getattr("actor")?,
        "object_refs"=>&cards,"reason"=>base.get_item(2)?,"replacement_selections"=>base.get_item(3)?,
        "regeneration_prohibited"=>effect.call_method1("get",("regeneration_prohibited",false))?,"followup"=>followup)),
    )?;
    plan(&op, &handle.getattr("handler_id")?, &cards, &intent)
}

fn movement<'py>(
    handle: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let op = handle.getattr("operation")?;
    let id = handle.getattr("handler_id")?;
    if op.eq("exile_public_graveyard_targets")? {
        if marks(effect, "quorune.rules.linked_graveyard_mana", "PAIR_FIELD")?
            || marks(
                effect,
                "quorune.rules.linked_graveyard_mana",
                "SOURCE_FIELD",
            )?
        {
            return call(
                py,
                "quorune.semantic_runtime.linked_exile_graveyard",
                "lower_linked_graveyard_mana_exile",
                (handle, effect, context),
                None,
            );
        }
        if marks(
            effect,
            "quorune.linked_exile_activation_model",
            "LINKED_ACTIVATION_BINDING",
        )? || marks(
            effect,
            "quorune.linked_exile_activation_model",
            "LINKED_ACTIVATION_PAIR",
        )? {
            return call(
                py,
                "quorune.semantic_runtime.linked_exile_graveyard",
                "lower_linked_graveyard_exile",
                (handle, effect, context),
                None,
            );
        }
        if effect.contains("followup")? {
            return call(
                py,
                "quorune.semantic_runtime.targeted_graveyard_outcome_handlers",
                "lower_targeted_graveyard_outcome",
                (effect, context),
                Some(&fields!(py,"handler_id"=>id)),
            );
        }
    }
    let exile = op.eq("exile_permanent_targets")?;
    let draw = attr(
        py,
        "quorune.rules.opponent_exile_draw_results",
        "OPPONENT_EXILE_DRAW_FIELD",
    )?;
    let search = attr(
        py,
        "quorune.rules.affected_library_search_batch",
        "EXILE_LAND_SEARCH_FIELD",
    )?;
    let tokens = exile && effect.contains("followup")?;
    let draws = exile && effect.contains(&draw)?;
    let searches = exile && effect.contains(&search)?;
    let extra = if tokens {
        as_list(py, &["followup"])?
    } else if draws {
        tuple(py, &[draw.clone()])?
    } else if searches {
        tuple(py, &[search.clone()])?
    } else {
        tuple(py, &[])?
    };
    let parts = selected_fields(effect, context, &op, true, &extra, false)?;
    let cards = parts.get_item(0)?;
    let actor = context.getattr("actor")?;
    let opts = fields!(py,"actor"=>&actor,"object_refs"=>&cards,"expected_zones"=>(handle.getattr("expected_zone")?,),
        "destination"=>handle.getattr("destination")?,"reason"=>parts.get_item(2)?,"owned_only"=>handle.getattr("owned_only")?,
        "replacement_selections"=>parts.get_item(3)?);
    let side = "quorune.semantic_runtime.targeted_exile_token_intent";
    let class = if tokens {
        let ty = attr(
            py,
            "quorune.rules.targeted_exile_token_results",
            "TargetedExileTokenFollowup",
        )?;
        let followup = ty
            .call_method(
                "from_dict",
                (effect.get_item("followup")?,),
                Some(&fields!(py,"actor"=>actor)),
            )
            .map_err(|failure| adapted(py, failure))?;
        opts.set_item("followup", followup)?;
        attr(py, side, "TargetedExileTokensIntent")?
    } else if draws {
        if !exact_int(&effect.get_item(draw)?, 1)?
            || !get(effect, "announced_target_count")?.is(&PyBool::new(py, true))
        {
            return Err(error(
                py,
                "Opponent exile draws require the closed announced instruction",
            ));
        }
        attr(py, side, "OpponentExileDrawIntent")?
    } else if searches {
        if !exact_int(&effect.get_item(search)?, 1)? || !parts.get_item(1)?.eq(1)? {
            return Err(error(
                py,
                "Compensation requires its original single creature target",
            ));
        }
        attr(py, side, "ExileControllerLandSearchIntent")?
    } else {
        attr(py, INTENTS, "MoveObjectsSimultaneouslyIntent")?
    };
    plan(&op, &id, &cards, &class.call((), Some(&opts))?)
}

fn reanimate<'py>(
    handle: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    use crate::python_graveyard_attached_return::GraveyardAttachedReturn;
    if GraveyardAttachedReturn::marks(effect)? {
        return GraveyardAttachedReturn::lower(effect, context)
            .map_err(|failure| adapted(py, failure));
    }
    if Animated::marks(effect)? {
        return Animated::lower(effect, context).map_err(|failure| adapted(py, failure));
    }
    let op = handle.getattr("operation")?;
    let version = get(effect, "schema_version")?;
    let counter = exact_int(&version, 3)?;
    // Entry-bound and X-bound owned sets share front-face creature revalidation.
    let announced = version.eq(2)? || exact_int(&version, 5)?;
    let rolled = version.eq(attr(
        py,
        "quorune.rules.rolled_graveyard_reanimation",
        "RESULT_VERSION",
    )?)?;
    let variable = announced || rolled;
    let tapped = get(effect, "battlefield_tapped")?;
    if !integer(&version)
        || !(version.eq(1)? || counter || variable)
        || !boolean(&tapped)
        || variable != effect.contains("announced_target_count")?
        || (variable
            && (!get(effect, "announced_target_count")?.is(&PyBool::new(py, true))
                || !get(effect, "battlefield_controller")?.eq("actor")?
                || truth(&tapped)?))
    {
        return Err(error(
            py,
            "Reanimation target sets require their closed entry instruction",
        ));
    }
    let class = attr(
        py,
        "quorune.public_zone_moves",
        "PublicBattlefieldController",
    )?;
    let controller = class
        .call1((get(effect, "battlefield_controller")?,))
        .map_err(|_| error(py, "Reanimation entry controller is unsupported"))?;
    let extra = as_list(
        py,
        &[
            "schema_version",
            "battlefield_controller",
            "battlefield_tapped",
        ],
    )?;
    let fields = selected_fields(effect, context, &op, true, &extra, false)?;
    let cards = fields.get_item(0)?;
    let maximum = fields.get_item(1)?;
    if !variable && maximum.lt(2)? {
        return Err(error(py, "One-target reanimation retains its scalar owner"));
    }
    let actor = context.getattr("actor")?;
    context
        .getattr("query")?
        .call_method1("require_known_seat", (&actor,))?;
    let opts = fields!(py,"actor"=>actor,"object_refs"=>&cards,"expected_zones"=>("graveyard",),
        "destination"=>"battlefield","reason"=>fields.get_item(2)?,"replacement_selections"=>fields.get_item(3)?,
        "battlefield_controller"=>&controller,"battlefield_tapped"=>&tapped,"owned_only"=>announced||counter);
    let intent = if counter {
        let source = context.getattr("source")?;
        if !maximum.eq(2)?
            || !controller.is(&class.getattr("ACTOR")?)
            || truth(&tapped)?
            || source.is_none()
        {
            return Err(error(
                py,
                "Returned creature counters require their original owned reanimation",
            ));
        }
        let reference = source.getattr("card_ref")?;
        opts.set_item(
            "source_ref",
            if truth(&reference)? {
                reference
            } else {
                source.getattr("stack_ref")?
            },
        )?;
        attr(py, ZONES, "ReturnedCreatureCounterIntent")?
    } else if rolled {
        attr(py, ZONES, "MultiownerFrontFaceGraveyardReturnIntent")?
    } else if announced {
        attr(py, ZONES, "FrontFaceGraveyardCreatureReturnIntent")?
    } else {
        attr(py, INTENTS, "MoveObjectsSimultaneouslyIntent")?
    };
    plan(
        &op,
        &handle.getattr("handler_id")?,
        &cards,
        &intent.call((), Some(&opts))?,
    )
}

fn tap<'py>(
    handle: &Value<'py>,
    effect: &Value<'py>,
    context: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let operation = handle.getattr("operation")?;
    let tapped = handle.getattr("tapped")?;
    let key = attr(py, "quorune.tap_state", "TAP_TARGET_SET_UNTAP_FIELD")?;
    let extra = if truth(&tapped)? {
        tuple(py, &[key.clone()])?
    } else {
        tuple(py, &[])?
    };
    let fields = selected_fields(effect, context, &operation, false, &extra, false)?;
    let cards = fields.get_item(0)?;
    let prevent = effect.contains(&key)?;
    if prevent && !effect.get_item(key)?.is(&PyBool::new(py, true)) {
        return Err(error(py, "The next-untap instruction must be true"));
    }
    let intent = call(
        py,
        INTENTS,
        "SetPermanentsTappedIntent",
        (),
        Some(&fields!(py,
        "object_refs"=>&cards,"actor"=>context.getattr("actor")?,"tapped"=>tapped,
        "reason"=>fields.get_item(2)?,"prohibit_next_untap"=>prevent)),
    )?;
    plan(&operation, &handle.getattr("handler_id")?, &cards, &intent)
}

fn revalidated<'py>(
    item: &Value<'py>,
    raw: &Value<'py>,
    effect: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    let op = get(effect, "op")?;
    if (!op.eq("tap_targets")? && !op.eq("untap_targets")?)
        || !get(&item.getattr("context")?, "targets_revalidated")?.is(&PyBool::new(py, true))
    {
        return Ok(effect.clone());
    }
    let cards = get(effect, "cards")?;
    let refs = get(raw, "cards")?;
    if !sequence(&cards)
        || !cards.contains(py.None())?
        || !sequence(&refs)
        || refs.len()? != cards.len()?
    {
        return Ok(effect.clone());
    }
    let mut stale = Vec::new();
    for (index, target) in item.getattr("targets")?.try_iter()?.enumerate() {
        if target?.is_none() {
            stale.push(format!("$target.{index}"));
        }
    }
    let retained = PyList::empty(py);
    for (reference, card) in values(&refs)?.into_iter().zip(values(&cards)?) {
        if card.is_none() {
            if !text(&reference)? || !stale.contains(&reference.extract::<String>()?) {
                return Ok(effect.clone());
            }
        } else {
            retained.append(card)?;
        }
    }
    let revised = dict_copy(effect)?;
    revised.set_item("cards", retained)?;
    Ok(revised.into_any())
}

#[pyclass(module = "_quorune_rules_native")]
pub struct FixedTargetSet;
#[pymethods]
impl FixedTargetSet {
    #[staticmethod]
    fn non_salamander_token_exile_text(material: &str) -> bool {
        material.replace('’', "'").eq_ignore_ascii_case(concat!(
            "Exile up to one target non-Salamander creature. ",
            "That creature's controller creates a 4/3 blue Salamander Warrior creature token.",
        ))
    }

    #[staticmethod]
    fn fields<'py>(
        effect: &Value<'py>,
        context: &Value<'py>,
        operation: &Value<'py>,
        replacements: bool,
        extra: &Value<'py>,
        variable: bool,
    ) -> PyResult<Value<'py>> {
        selected_fields(effect, context, operation, replacements, extra, variable)
    }
    #[staticmethod]
    fn plan<'py>(
        operation: &Value<'py>,
        handler: &Value<'py>,
        cards: &Value<'py>,
        intent: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        plan(operation, handler, cards, intent)
    }
    #[staticmethod]
    fn revalidated<'py>(
        item: &Value<'py>,
        raw: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        revalidated(item, raw, effect)
    }
    #[staticmethod]
    fn destroy<'py>(
        handle: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        destruction(handle, effect, context)
    }
    #[staticmethod]
    fn move_set<'py>(
        handle: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        movement(handle, effect, context)
    }
    #[staticmethod]
    fn reanimate<'py>(
        handle: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        reanimate(handle, effect, context)
    }
    #[staticmethod]
    fn tap<'py>(
        handle: &Value<'py>,
        effect: &Value<'py>,
        context: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        tap(handle, effect, context)
    }
}
