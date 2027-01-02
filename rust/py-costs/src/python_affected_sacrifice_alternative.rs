//! Optional sacrifices whose payer is independent of the resolving source controller.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyList, PyString};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, string, truth, tuple,
};

const MARK: &str = "affected_player_sacrifice_alternative";
const CAP: &str = "effect.choice.affected_player_sacrifice_alternative";
const MECHANIC: &str = "affected-player-sacrifice-alternative";
const OPTIONAL: &str = "offer_optional_mana_payment";
const LIVE_UPKEEP: &str = "$context.player";
const LIVE_TARGET: &str = "$target.0";
const CONTROLLER: &str = "$controller";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const PAYMENT: &str = "quorune.fixed_effect_payment";

#[derive(Clone, Copy, PartialEq, Eq)]
enum Role {
    Upkeep,
    Target,
}

impl Role {
    fn num(self) -> i64 {
        match self {
            Self::Upkeep => 1,
            Self::Target => 2,
        }
    }
    fn payer(self) -> &'static str {
        match self {
            Self::Upkeep => LIVE_UPKEEP,
            Self::Target => LIVE_TARGET,
        }
    }
    fn target(self, py: Python<'_>) -> PyResult<Value<'_>> {
        Ok(match self {
            Self::Upkeep => py.None().into_bound(py),
            Self::Target => fields!(py, "zones" => PyList::new(py, ["player"])?,
                "categories" => PyList::new(py, ["player"])?, "player_relation" => "opponent", "count" => 1).into_any(),
        })
    }
    fn schedule(self, py: Python<'_>) -> PyResult<Value<'_>> {
        let (step, relation) = match self {
            Self::Upkeep => ("upkeep", "ne"),
            Self::Target => ("end_step", "eq"),
        };
        let step_term = fields!(py, "field" => "step", "op" => "eq", "value" => step);
        let player_term =
            fields!(py, "field" => "player", "op" => relation, "value" => "$source.controller");
        let ordered = match self {
            Self::Upkeep => [step_term, player_term],
            Self::Target => [player_term, step_term],
        };
        Ok(fields!(py, "all" => PyList::new(py, ordered)?).into_any())
    }
    fn spec<'py>(self, py: Python<'py>, payer: &Value<'py>) -> PyResult<Value<'py>> {
        let predicate = fields!(py, "zones" => ("battlefield",), "controller" => payer);
        match self {
            Self::Upkeep => predicate.set_item("types_all", ("creature",))?,
            Self::Target => {
                predicate.set_item("excluded_types", ("land",))?;
                predicate.set_item("token", false)?;
            }
        }
        let predicate = call(
            py,
            "quorune.object_predicate",
            "ObjectQuerySpec",
            (),
            Some(&predicate),
        )?;
        let cost = fields!(py, "amount" => self.num(), "predicate" => predicate,
            "schema_version" => if self == Self::Target { 12 } else { 2 });
        call(
            py,
            PAYMENT,
            "FixedEffectPaymentSpec",
            ("sacrifice",),
            Some(&cost),
        )
    }
    fn result<'py>(
        self,
        payer: &Value<'py>,
        beneficiary: &Value<'py>,
        units: i64,
    ) -> PyResult<Value<'py>> {
        let py = payer.py();
        Ok(match self {
            Self::Upkeep => fields!(py, "op" => "damage", "source" => "$source", "target" => payer, "amount" => units),
            Self::Target => fields!(py, "op" => "draw", "player" => beneficiary, "count" => units, "private" => true),
        }.into_any())
    }
    fn effect(self, py: Python<'_>, units: i64) -> PyResult<Value<'_>> {
        let payer = string(py, self.payer());
        let spec = self.spec(py, &payer)?.call_method0("to_dict")?;
        let child = self.result(&payer, &string(py, CONTROLLER), units)?;
        let effect = fields!(py, "op" => OPTIONAL, "schema_version" => 2, "player" => payer,
            "payment" => spec, "effects" => PyList::empty(py),
            "declined_effects" => PyList::new(py, [child])?);
        effect.set_item(MARK, self.num())?;
        Ok(effect.into_any())
    }
}

fn invalid(msg: &str) -> PyErr {
    PyValueError::new_err(msg.to_owned())
}

fn raise_as(kind: PyResult<Value<'_>>, msg: &str) -> PyErr {
    match kind.and_then(|kind| kind.call1((msg,))) {
        Ok(instance) => PyErr::from_value(instance),
        Err(error) => error,
    }
}

fn choice_error(error: PyErr, py: Python<'_>) -> PyErr {
    let text = match error.value(py).str() {
        Ok(s) => s.to_string_lossy().into_owned(),
        Err(reason) => return reason,
    };
    let wrapped = raise_as(
        attr(py, "quorune.semantic_choices.model", "SemanticChoiceError"),
        &text,
    );
    wrapped.set_cause(py, Some(error));
    wrapped
}

fn frozen<'py>(raw: &Value<'py>) -> PyResult<Value<'py>> {
    call(raw.py(), IMMUTABLE, "FrozenMap", (raw,), None)
}

fn same(left: &Value<'_>, right: &Value<'_>) -> PyResult<bool> {
    if left.is_none() || right.is_none() {
        return Ok(left.is_none() && right.is_none());
    }
    frozen(left)?.eq(frozen(right)?)
}

fn actor(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>())
        && truth(value)?
        && !truth(&value.call_method1("startswith", ("$",))?)?)
}

fn role(effect: &Value<'_>) -> PyResult<Role> {
    let version = get(effect, MARK)?;
    if exact_int(&version, 1)? {
        return Ok(Role::Upkeep);
    }
    if exact_int(&version, 2)? {
        return Ok(Role::Target);
    }
    Err(invalid(
        "Sacrifice alternative requires the exact affected-player scope",
    ))
}

fn read_result<'py>(effect: &Value<'py>, role: Role) -> PyResult<(Value<'py>, i64)> {
    let declined = get(effect, "declined_effects")?;
    if !np_python_bridge::python_scalar_bridge::sequence(&declined) || declined.len()? != 1 {
        return Err(invalid(
            "The sacrifice alternative needs one exact declined consequence",
        ));
    }
    let child = declined.get_item(0)?;
    let units = get(
        &child,
        if role == Role::Upkeep {
            "amount"
        } else {
            "count"
        },
    )?;
    if !units
        .get_type()
        .is(&units.py().get_type::<pyo3::types::PyInt>())
    {
        return Err(invalid(
            "The sacrifice alternative consequence uses a fixed positive amount",
        ));
    }
    let units = units.extract::<i64>()?;
    if !(1..=9).contains(&units) {
        return Err(invalid(
            "The sacrifice alternative consequence uses one fixed amount from 1 to 9",
        ));
    }
    Ok((child, units))
}

fn capabilities<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let which = role(effect)?;
    let (_, units) = read_result(effect, which)?;
    if !exact_int(&get(effect, "schema_version")?, 2)? || !same(effect, &which.effect(py, units)?)?
    {
        return Err(invalid(
            "Affected sacrifice requires its complete optional cost and exact declined result",
        ));
    }
    let mut caps = vec![string(py, CAP)];
    caps.extend(
        which
            .spec(py, &string(py, which.payer()))?
            .getattr("capabilities")?
            .try_iter()?
            .collect::<PyResult<Vec<_>>>()?,
    );
    match which {
        Role::Upkeep => caps.extend(
            [
                "trigger.event.scheduled_player_result",
                "damage.amount.positive",
                "damage.result.player_life",
            ]
            .into_iter()
            .map(|s| string(py, s)),
        ),
        Role::Target => caps.extend(
            ["target.revalidate_resolution", "zone.draw.library_to_hand"]
                .into_iter()
                .map(|s| string(py, s)),
        ),
    }
    tuple(py, &caps)
}

fn compiled<'py>(
    binding: &Value<'py>,
    body: &Value<'py>,
    card_name: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = binding.py();
    let none = || py.None().into_bound(py);
    if !binding
        .getattr("event")?
        .getattr("value")?
        .eq("step.begin")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || !binding.getattr("body")?.eq(body)?
    {
        return Ok(none());
    }
    let schedule = binding.getattr("event_condition")?;
    let role = if same(&schedule, &Role::Upkeep.schedule(py)?)? {
        Role::Upkeep
    } else if same(&schedule, &Role::Target.schedule(py)?)? {
        Role::Target
    } else {
        return Ok(none());
    };
    let pattern = match role {
        Role::Upkeep => {
            r"(?P<source>[^.]+?) deals (?P<units>[1-9]) damage to that player unless (?:they sacrifice|he or she sacrifices) a creature(?: of their choice)?[.]?"
        }
        Role::Target => {
            r"Target opponent may sacrifice two nonland,? nontoken permanents(?: of their choice)?[.] If they don['’]t, you draw (?P<units>one|two|three|a) cards?[.]?"
        }
    };
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let found = regex.call_method1(
        "fullmatch",
        (pattern, body.call_method0("strip")?, regex.getattr("I")?),
    )?;
    if found.is_none() {
        return Ok(none());
    }
    let value = found.get_item("units")?;
    let units = if role == Role::Upkeep {
        if !actor(card_name)? {
            return Ok(none());
        }
        let reference = call(
            py,
            "quorune.rules.source_references",
            "SourceReferenceSpec",
            (card_name,),
            None,
        )?;
        let printed = found.get_item("source")?;
        if !truth(&reference.call_method1("matches", (&printed,))?)?
            && !truth(&call(
                py,
                "quorune.rules.source_references",
                "source_self_permanent_type",
                (&printed,),
                None,
            )?)?
        {
            return Ok(none());
        }
        value
            .extract::<String>()?
            .parse::<i64>()
            .map_err(|_| invalid("invalid fixed damage amount"))?
    } else {
        match value.extract::<String>()?.to_lowercase().as_str() {
            "two" => 2,
            "three" => 3,
            _ => 1,
        }
    };
    let template = match role {
        Role::Upkeep => "opposing-upkeep-creature-sacrifice-or-damage-v1",
        Role::Target => "controller-end-step-opponent-sacrifice-or-draw-v1",
    };
    let raw = role.effect(py, units)?;
    let mechanism = tuple(
        py,
        &[
            attr(py, PAYMENT, "FIXED_EFFECT_PAYMENT_MECHANIC")?,
            string(py, MECHANIC),
        ],
    )?;
    let shape = tuple(
        py,
        &[
            string(py, template),
            tuple(py, &[raw])?,
            role.target(py)?,
            mechanism,
        ],
    )?;
    tuple(
        py,
        &[
            shape,
            PyBool::new(py, role == Role::Upkeep).as_any().clone(),
        ],
    )
}

fn program<'py>(program: &Value<'py>, effect: &Value<'py>) -> PyResult<Value<'py>> {
    let which = role(effect)?;
    let shape = which.target(effect.py())?;
    let end = which.schedule(effect.py())?;
    if !program.getattr("event")?.eq("step.begin")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || program.getattr("effects")?.len()? != 1
        || !same(&program.getattr("effects")?.get_item(0)?, effect)?
        || truth(&program.getattr("handlers")?)?
        || !same(&program.getattr("target_schema")?, &shape)?
        || !same(&program.getattr("event_condition")?, &end)?
    {
        return Err(invalid(
            "Affected sacrifice needs its exact opposing upkeep or targeted controller-end-step binding",
        ));
    }
    capabilities(effect)
}

fn resolved<'py>(
    effect: &Value<'py>,
    payer: &Value<'py>,
    beneficiary: &Value<'py>,
    continuation: bool,
) -> PyResult<(Value<'py>, Value<'py>)> {
    let which = role(effect)?;
    let py = effect.py();
    let (child, units) = read_result(effect, which)?;
    let spec = which.spec(py, payer)?;
    let fields = [
        "op",
        "schema_version",
        "player",
        "payment",
        "effects",
        "declined_effects",
        MARK,
    ];
    let mut keys = fields.to_vec();
    if continuation {
        keys.extend(["_choice_actor", "_legal_objects", "_stack_label"]);
    }
    let (acting, units_value) = if which == Role::Upkeep {
        ("target", "amount")
    } else {
        ("player", "count")
    };
    let comparison = which.result(payer, beneficiary, units)?;
    if which == Role::Upkeep {
        let snap = get(&child, "source_snapshot")?;
        if !map(&snap)? {
            return Err(invalid(
                "Declined upkeep payment requires a sealed damage source",
            ));
        }
        let snapshot = call(py, IMMUTABLE, "thaw_value", (snap,), None)?;
        let snapshot = attr(py, "quorune.damage_source", "DamageSourceSnapshot")?
            .call_method1("from_dict", (snapshot,))?;
        comparison.set_item("source", snapshot.getattr("ref")?)?;
        comparison.set_item("source_snapshot", snapshot.call_method0("to_dict")?)?;
        if !snapshot.getattr("zone")?.eq("battlefield")? {
            return Err(invalid(
                "Declined upkeep payment requires its original battlefield source",
            ));
        }
    }
    if !exact_fields(effect, &keys)?
        || !actor(payer)?
        || !actor(beneficiary)?
        || (which == Role::Target && payer.eq(beneficiary)?)
        || !exact_int(&get(effect, "schema_version")?, 2)?
        || !get(effect, "op")?.eq(OPTIONAL)?
        || !get(effect, "player")?.eq(payer)?
        || !same(&get(effect, "payment")?, &spec.call_method0("to_dict")?)?
        || truth(&get(effect, "effects")?)?
        || !same(&child, &comparison)?
        || !exact_int(&get(&child, units_value)?, units)?
        || !get(&child, acting)?.eq(if which == Role::Upkeep {
            payer
        } else {
            beneficiary
        })?
        || continuation
            && (!get(effect, "_choice_actor")?.eq(payer)?
                || !np_python_bridge::python_scalar_bridge::sequence(&get(effect, "_legal_objects")?)
                || !actor(&get(effect, "_stack_label")?)?)
    {
        return Err(invalid(
            "The payment revalidation requires its original opponent and exact alternative",
        ));
    }
    Ok((spec, tuple(py, &[frozen(&child)?])?))
}

#[pyclass(module = "_np_rules_native")]
pub struct AffectedSacrificeAlternative;

#[pymethods]
impl AffectedSacrificeAlternative {
    #[staticmethod]
    fn fixed_food_token_qualifier(qualifier: &str) -> bool {
        qualifier.eq_ignore_ascii_case("Food token")
    }

    #[staticmethod]
    fn compile_result<'py>(
        binding: &Value<'py>,
        body: &Value<'py>,
        card_name: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        compiled(binding, body, card_name)
    }

    #[staticmethod]
    pub(crate) fn marks(effect: &Value<'_>) -> PyResult<bool> {
        Ok(map(effect)? && effect.contains(MARK)?)
    }

    #[staticmethod]
    pub(crate) fn required<'py>(effect: &Value<'py>) -> PyResult<Value<'py>> {
        capabilities(effect)
    }

    #[staticmethod]
    pub(crate) fn node_required<'py>(
        effect: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = effect.py();
        if !mechanics.contains(MECHANIC)? || !same(target, &role(effect)?.target(py)?)? {
            return tuple(py, &[]);
        }
        capabilities(effect)
    }

    #[staticmethod]
    pub(crate) fn program_required<'py>(
        owner: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        program(owner, effect)
    }

    #[staticmethod]
    fn validate_nonland_nontoken_pair<'py>(
        spec: &Value<'py>,
        predicate: &Value<'py>,
    ) -> PyResult<bool> {
        let py = spec.py();
        if !spec.getattr("kind")?.eq("sacrifice")? || !exact_int(&spec.getattr("amount")?, 2)? {
            return Ok(false);
        }
        let controller = predicate.getattr("controller")?;
        if !controller.get_type().is(&py.get_type::<PyString>()) || !truth(&controller)? {
            return Ok(false);
        }
        let candidate = fields!(py, "zones" => ("battlefield",), "controller" => controller,
            "excluded_types" => ("land",), "token" => false);
        let expected = call(
            py,
            "quorune.object_predicate",
            "ObjectQuerySpec",
            (),
            Some(&candidate),
        )?;
        predicate.eq(expected)
    }

    #[staticmethod]
    fn validate_repeated(spec: &Value<'_>) -> PyResult<()> {
        let py = spec.py();
        let amount = spec.getattr("amount")?;
        if !exact_int(&spec.getattr("schema_version")?, 12)?
            || !amount.get_type().is(&py.get_type::<pyo3::types::PyInt>())
            || !amount.gt(0)?
        {
            return Err(invalid(
                "Repeated object price requires version twelve and a positive amount",
            ));
        }
        let predicate = spec.getattr("predicate")?;
        let model = attr(py, "quorune.object_predicate", "ObjectQuerySpec")?;
        if !spec.getattr("requirements")?.is_none()
            || !spec.getattr("counter_name")?.is_none()
            || !spec.getattr("source_ref")?.is_none()
            || !spec.getattr("hybrid_symbols")?.eq(tuple(py, &[])?)?
            || !predicate.is_instance(&model)?
        {
            return Err(invalid(
                "Repeated object price carries another cost or lacks its predicate",
            ));
        }
        if Self::validate_nonland_nontoken_pair(spec, &predicate)? {
            return Ok(());
        }
        let kind = spec.getattr("kind")?;
        let owner = predicate.getattr("owner")?;
        let controller = predicate.getattr("controller")?;
        let original_types = predicate.getattr("types_all")?;
        let valid_word = |value: &Value<'_>| -> PyResult<bool> {
            Ok(value.get_type().is(&py.get_type::<PyString>()) && truth(value)?)
        };
        let args = if kind.eq("discard")? && valid_word(&owner)? {
            fields!(py, "zones" => ("hand",), "owner" => owner)
        } else if kind.eq("sacrifice")? && valid_word(&controller)? {
            let args = fields!(py, "zones" => ("battlefield",), "controller" => controller);
            if original_types.len()? == 1
                && (
                    "artifact",
                    "battle",
                    "creature",
                    "enchantment",
                    "land",
                    "planeswalker",
                )
                    .into_pyobject(py)?
                    .contains(original_types.get_item(0)?)?
            {
                args.set_item("types_all", original_types)?;
            } else if amount.eq(2)? && !truth(&original_types)? {
            } else if amount.eq(3)? {
                args.set_item("excluded_types", ("land",))?;
            } else {
                return Err(invalid(
                    "Repeated object cost is outside its closed hand/permanent family",
                ));
            }
            args
        } else {
            return Err(invalid(
                "Repeated object cost is outside its closed hand/permanent family",
            ));
        };
        if !predicate.eq(model.call((), Some(&args))?)? {
            return Err(invalid(
                "Repeated object price changed its selection domain",
            ));
        }
        Ok(())
    }

    #[staticmethod]
    pub(crate) fn bind<'py>(
        item: &Value<'py>,
        effect: &Value<'py>,
        resume: &Value<'py>,
    ) -> PyResult<()> {
        let kind = item.getattr("kind")?;
        if !kind.eq("triggered_ability")? && !kind.eq("triggered_ability_copy")? {
            return Err(invalid(
                "Only the recorded triggered choice may bind this sacrifice payer",
            ));
        }
        let py = item.py();
        let which = role(effect)?;
        let context = item.getattr("context")?;
        let facts = context.call_method1("get", ("event_context", &context))?;
        let source_actor = item.getattr("controller")?;
        let targets = item.getattr("targets")?;
        let payer = if which == Role::Upkeep {
            if truth(&targets)? || !get(&facts, "step")?.eq("upkeep")? {
                return Err(invalid(
                    "Affected sacrifice lost the original opposing upkeep",
                ));
            }
            get(&facts, "player")?
        } else {
            if targets.len()? != 1
                || !get(&facts, "step")?.eq("end_step")?
                || !get(&context, "targets_revalidated")?.is(&PyBool::new(py, true))
            {
                return Err(invalid(
                    "Affected sacrifice lost its original legal target slot",
                ));
            }
            targets.get_item(0)?
        };
        if !get(&context, "event")?.eq("step.begin")?
            || !resume.is_none() && !resume.eq(&payer)?
            || (which == Role::Upkeep
                && kind.eq("triggered_ability")?
                && payer.eq(&source_actor)?)
        {
            return Err(invalid(
                "Only the original paying opponent may take this sacrifice decision",
            ));
        }
        let (_, declined) = resolved(effect, &payer, &source_actor, !resume.is_none())?;
        if which == Role::Upkeep {
            let snap = declined.get_item(0)?.get_item("source_snapshot")?;
            if !get(&snap, "logical_object_id")?.eq(get(&context, "source_logical_object_id")?)?
                || !get(&snap, "object_id")?.eq(item.getattr("source_object_id")?)?
            {
                return Err(invalid(
                    "Declined upkeep damage lost the source's recorded incarnation",
                ));
            }
        }
        let _ = py;
        Ok(())
    }

    #[staticmethod]
    pub(crate) fn prepare<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        let py = effect.py();
        let actor = context.getattr("actor")?;
        let resolved = resolved(effect, &actor, &context.getattr("stack_controller")?, false)
            .map_err(|failure| choice_error(failure, py))?;
        let prep = call(
            py,
            "quorune.semantic_choices.fixed_effect_payment",
            "prepare_fixed_payment_cost",
            (&resolved.0, effect, context),
            None,
        )?;
        if !truth(&get(
            &prep.getattr("request")?.getattr("public_context")?,
            "payable",
        )?)? {
            let continuation = frozen(effect)?;
            let auto = call(
                py,
                "quorune.semantic_choices.model",
                "AutoContinue",
                ("No complete eligible sacrifice can be paid", resolved.1),
                None,
            )?;
            let args = fields!(py, "request" => py.None(), "continuation_effect" => continuation, "auto_continue" => auto);
            return call(
                py,
                "quorune.semantic_choices.model",
                "SemanticChoicePreparation",
                (),
                Some(&args),
            );
        }
        Ok(prep)
    }

    #[staticmethod]
    pub(crate) fn complete<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = continuation.py();
        let effect = continuation.getattr("effect")?;
        let pay = resolved(
            &effect,
            &get(&effect, "_choice_actor")?,
            &continuation
                .getattr("semantic_frame")?
                .getattr("controller")?,
            true,
        )
        .map_err(|failure| choice_error(failure, py))?;
        let spent = call(
            py,
            "quorune.semantic_choices.fixed_effect_payment",
            "complete_fixed_payment_cost",
            (&pay.0, &effect, response, query),
            None,
        )?;
        if truth(&spent.getattr("intents")?)? {
            return Ok(spent);
        }
        let args = fields!(py, "prepend_effects" => pay.1);
        call(
            py,
            "quorune.semantic_choices.model",
            "SemanticChoiceCompletion",
            (),
            Some(&args),
        )
    }
}
