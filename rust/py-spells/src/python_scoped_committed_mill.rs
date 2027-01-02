//! Distinct play grants and owned return choices after a committed fixed Mill.

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, dict_copy, exact_fields, exact_int, fields, get, map, sequence, string,
    truth, tuple, values,
};
use pyo3::exceptions::{PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString};

const OWNER: &str = "quorune.rules.scoped_committed_mill";
const MARK: &str = "owned_land_after_mill_choice";
const PLAY_ANNOTATION: &str = "milled_incarnation_turn_play";
const PLAY: &str = "play_committed_public_milled_cards_this_turn";
const LAND: &str = "optional_owned_land_after_mill";
const REQUIRED_LAND: &str = "required_owned_land_after_mill";
const CREATURE: &str = "required_owned_creature_after_mill";
const CREATURE_CAP: &str = "zone.mill.required_creature_from_current_owned_graveyard";
const PLAY_CAP: &str = "zone.mill.play_committed_public_cards_this_turn";
const LAND_CAP: &str = "zone.mill.optional_land_from_current_owned_graveyard";
const REQUIRED_LAND_CAP: &str = "zone.mill.required_land_from_current_owned_graveyard";
const MECHANIC: &str = "scoped-committed-controller-mill";
const RESULT: &str = "quorune.rules.committed_quantity_followups";
const IMM: &str = "quorune.replacement.immutable";
const CHOICE: &str = "quorune.semantic_choices.model";
const ARTIFACT_CREATURE_OR_VEHICLE: &str = "artifact creature or vehicle";
const ATTACK_MILL_HAND_BODY: &str = concat!(
    "mill three cards. you may put an artifact creature card or vehicle card ",
    "from among the cards milled this way into your hand."
);

#[derive(Clone, Copy, PartialEq, Eq)]
enum Scope {
    Play,
    Land,
    RequiredLand,
    Creature,
}
impl Scope {
    fn value(self) -> &'static str {
        match self {
            Self::Play => PLAY,
            Self::Land => LAND,
            Self::RequiredLand => REQUIRED_LAND,
            Self::Creature => CREATURE,
        }
    }
    fn template(self) -> &'static str {
        match self {
            Self::Play => "entry-mill-committed-card-play-v1",
            Self::Land => "attack-mill-optional-owned-tapped-land-v1",
            Self::RequiredLand => "entry-attack-mill-required-owned-tapped-land-v1",
            Self::Creature => "activated-mill-required-tapped-creature-v1",
        }
    }
}
fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn none(py: Python<'_>) -> Value<'_> {
    py.None().into_bound(py)
}
fn integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}
fn proper_text(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && truth(value)?)
}
fn frozen<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMM, "FrozenMap", (value,), None)
}
fn thaw<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    call(value.py(), IMM, "thaw_value", (value,), None)
}
fn shaped_error(py: Python<'_>, module: &str, name: &str, message: &str) -> PyErr {
    match call(py, module, name, (message,), None) {
        Ok(instance) => PyErr::from_value(instance),
        Err(failure) => failure,
    }
}
fn semantic(py: Python<'_>, message: &str) -> PyErr {
    shaped_error(py, CHOICE, "SemanticChoiceError", message)
}
fn cap_tuple<'py>(py: Python<'py>, names: &[&str]) -> PyResult<Value<'py>> {
    tuple(py, &names.iter().map(|n| string(py, n)).collect::<Vec<_>>())
}

fn read_scope(value: &Value<'_>) -> PyResult<Scope> {
    if value.eq(PLAY)? {
        Ok(Scope::Play)
    } else if value.eq(LAND)? {
        Ok(Scope::Land)
    } else if value.eq(REQUIRED_LAND)? {
        Ok(Scope::RequiredLand)
    } else if value.eq(CREATURE)? {
        Ok(Scope::Creature)
    } else {
        Err(invalid(
            "Committed controller Mill has an unknown result owner",
        ))
    }
}
fn marks(effect: &Value<'_>) -> PyResult<bool> {
    if !map(effect)? || !get(effect, "op")?.eq("mill")? {
        return Ok(false);
    }
    let result = get(effect, "followup")?;
    if !map(&result)? {
        return Ok(false);
    }
    let kind = get(&result, "kind")?;
    Ok(kind.eq(PLAY)? || kind.eq(LAND)? || kind.eq(REQUIRED_LAND)? || kind.eq(CREATURE)?)
}
fn instruction(py: Python<'_>, scope: Scope, count: i64) -> PyResult<Value<'_>> {
    if !(1..=10).contains(&count)
        || scope == Scope::Play && count != 1
        || scope == Scope::RequiredLand && count != 3
        || scope == Scope::Creature && count != 4
    {
        return Err(invalid(
            "Committed controller Mill lost its fixed result price",
        ));
    }
    let result = fields!(py,"kind"=>scope.value(),"schema_version"=>1);
    Ok(
        fields!(py,"op"=>"mill","player"=>"$controller","count"=>count,"followup"=>result)
            .into_any(),
    )
}
fn parse(effect: &Value<'_>, actor: &Value<'_>) -> PyResult<(Scope, i64)> {
    let failure =
        || invalid("The scoped Mill must keep its actor, fixed amount, and complete result");
    if !marks(effect)? {
        return Err(failure());
    }
    let py = effect.py();
    let count = get(effect, "count")?;
    if !integer(&count) {
        return Err(failure());
    }
    let units = count.extract::<i64>()?;
    let result = get(effect, "followup")?;
    let scope = read_scope(&get(&result, "kind")?)?;
    let actual = dict_copy(&thaw(effect)?)?;
    let expected = instruction(py, scope, units)?;
    if !actor.is_none() {
        if !proper_text(actor)? || !get(effect, "player")?.eq(actor)? {
            return Err(failure());
        }
        for field in ["_replacement_selections", "reason"] {
            if actual.contains(field)? {
                actual.del_item(field)?;
            }
        }
        expected.set_item("player", actor)?;
    }
    if !exact_int(&get(&result, "schema_version")?, 1)? || !actual.as_any().eq(expected)? {
        return Err(failure());
    }
    Ok((scope, units))
}

fn caps(py: Python<'_>, scope: Scope) -> PyResult<Value<'_>> {
    if scope == Scope::Play {
        cap_tuple(
            py,
            &[
                PLAY_CAP,
                "zone.mill.fixed",
                "zone.mill.committed_public_cards",
                "zone.impulse_access.fixed",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            ],
        )
    } else if scope == Scope::Creature {
        cap_tuple(
            py,
            &[
                CREATURE_CAP,
                "zone.mill.fixed",
                "zone.reanimate.fixed_target",
                "zone.change.destination_replacement",
                "activation.source_zone_change.fixed",
            ],
        )
    } else if scope == Scope::Land {
        cap_tuple(
            py,
            &[
                LAND_CAP,
                "zone.mill.fixed",
                "zone.reanimate.fixed_target",
                "zone.change.destination_replacement",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            ],
        )
    } else {
        cap_tuple(
            py,
            &[
                REQUIRED_LAND_CAP,
                "zone.mill.fixed",
                "zone.reanimate.fixed_target",
                "zone.change.destination_replacement",
                "trigger.event.normalized_zone_change",
                "trigger.event.normalized_public_action",
                "trigger.subscription.fixed_multi_event",
                "trigger.placement.apnap",
            ],
        )
    }
}
fn source_condition(event: &Value<'_>, condition: &Value<'_>, scope: Scope) -> PyResult<bool> {
    let py = event.py();
    let same = fields!(py,"field"=>"card","op"=>"eq","value"=>"$source.ref");
    if scope == Scope::RequiredLand {
        let subscriptions = PyList::new(
            py,
            [
                fields!(py,"event"=>"permanent.enter","condition"=>&same),
                fields!(py,"event"=>"creature.attacks","condition"=>&same),
            ],
        )?;
        return Ok(event.eq("permanent.enter")?
            && map(condition)?
            && thaw(condition)?.eq(fields!(py,"event_subscriptions"=>subscriptions))?);
    }
    let same_incarnation =
        fields!(py,"field"=>"card_object_identity","op"=>"eq","value"=>"$source.logical_object_id");
    let matches = map(condition)?
        && (thaw(condition)?.eq(&same)? || thaw(condition)?.eq(&same_incarnation)?);
    Ok(if scope == Scope::Play {
        (event.eq("permanent.enter.self")? && (condition.is_none() || matches))
            || (event.eq("permanent.enter")? && matches)
    } else {
        event.eq("creature.attacks")? && matches
    })
}
fn compiled<'py>(binding: &Value<'py>, line: &Value<'py>) -> PyResult<Value<'py>> {
    let py = line.py();
    if !binding.getattr("active_zone")?.eq("battlefield")? || !binding.getattr("body")?.eq(line)? {
        return Ok(none(py));
    }
    let text = string(py, " ").call_method1("join", (line.call_method0("split")?,))?;
    let event = binding.getattr("event")?.getattr("value")?;
    let condition = binding.getattr("event_condition")?;
    let regex = py.import("quorune.compiler.regex_working_set")?;
    let match_full = |pattern: &str| -> PyResult<Value<'py>> {
        regex.call_method1("fullmatch", (pattern, &text, regex.getattr("I")?))
    };
    let (scope, count) = if source_condition(&event, &condition, Scope::Play)?
        && !match_full(r"Mill (?:a|one) card[.] You may play that card this turn[.]?")?.is_none()
    {
        (Scope::Play, 1)
    } else if source_condition(&event, &condition, Scope::RequiredLand)?
        && !match_full(r"Mill three cards, then return a land card from your graveyard to the battlefield tapped[.]")?.is_none()
    {
        (Scope::RequiredLand, 3)
    } else if source_condition(&event, &condition, Scope::Land)? {
        let found = match_full(concat!(
            r"Mill (?P<count>one|two|three|four|five|six|seven|eight|nine|ten|[1-9]) cards?[.] ",
            r"Then you may return a land card from your graveyard to the battlefield tapped[.]?"
        ))?;
        if found.is_none() {
            return Ok(none(py));
        }
        let raw = found.get_item("count")?;
        let amount = call(
            py,
            "quorune.compiler.fixed_numbers",
            "fixed_number",
            (raw,),
            None,
        )?;
        (Scope::Land, amount.extract::<i64>()?)
    } else {
        return Ok(none(py));
    };
    let shape = tuple(
        py,
        &[
            string(py, scope.template()),
            tuple(py, &[instruction(py, scope, count)?])?,
            none(py),
            cap_tuple(py, &["mill", MECHANIC])?,
        ],
    )?;
    tuple(py, &[shape, PyBool::new(py, true).as_any().clone()])
}
fn read_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let capabilities = program.getattr("capability_dependencies")?;
    let mut count = 0;
    for effect in call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&effects, program.getattr("handlers")?),),
        None,
    )?
    .try_iter()?
    {
        if marks(&effect?)? {
            count += 1;
        }
    }
    if count == 0
        && !capabilities.contains(PLAY_CAP)?
        && !capabilities.contains(LAND_CAP)?
        && !capabilities.contains(REQUIRED_LAND_CAP)?
        && !capabilities.contains(CREATURE_CAP)?
    {
        return tuple(py, &[]);
    }
    if count != 1
        || effects.len()? != 1
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !program.getattr("target_schema")?.is_none()
    {
        return Err(invalid(
            "The scoped Mill needs one original untargeted source body",
        ));
    }
    let (scope, _) = parse(&effects.get_item(0)?, &none(py))?;
    let event = program.getattr("event")?;
    let condition = program.getattr("event_condition")?;
    let cost = program.getattr("cost_schema")?;
    let handlers = program.getattr("handlers")?;
    if matches!(scope, Scope::Play | Scope::Creature) && event.eq("activate")? {
        if !condition.is_none()
            || scope == Scope::Creature && !ScopedCommittedMill::creature_price(&cost)?
            || scope == Scope::Play
                && !truth(&call(
                    py,
                    "quorune.rules.owner_library_position_shapes",
                    "has_exact_tap_price",
                    (&cost,),
                    None,
                )?)?
            || handlers.len()? != 1
            || !get(&handlers.get_item(0)?, "handler_id")?.eq("activation.catalog.pinned.v1")?
        {
            return Err(invalid(
                "Playing the actual milled cards requires their one ordinary original tap activation",
            ));
        }
        let abilities = call(
            py,
            "quorune.semantic_runtime.activated_abilities",
            "activated_abilities_from_descriptors",
            (handlers,),
            None,
        )?;
        if abilities.len()? != 1
            || !abilities
                .get_item(0)?
                .getattr("builtin_semantic_key")?
                .eq(program.getattr("key")?)?
        {
            return Err(invalid(
                "The tap Mill lost its exact announced activation source",
            ));
        }
        let required = caps(py, scope)?;
        let mut deps = values(&required)?;
        deps.push(string(py, "activation.tap_untap_cost.haste"));
        return tuple(py, &deps);
    }
    if scope == Scope::Creature
        || !cost.is_none()
        || truth(&handlers)?
        || !source_condition(&event, &condition, scope)?
        || scope == Scope::RequiredLand && !program.getattr("trigger_limit")?.is_none()
    {
        return Err(invalid("The scoped Mill lost its original source event"));
    }
    caps(py, scope)
}
fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let (scope, count) = parse(effect, &context.getattr("actor")?)?;
    let source = context.getattr("source")?;
    if source.is_none() || source.getattr("object_id")?.is_none() {
        return Err(invalid(
            "The scoped Mill lost its original resolving source",
        ));
    }
    call(
        py,
        OWNER,
        "ScopedCommittedMillFollowup",
        (scope.value(), count, source.getattr("stack_ref")?),
        None,
    )
}

fn frame<'py>(
    host: &Value<'py>,
    followup: &Value<'py>,
    player: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let fail = || {
        shaped_error(
            py,
            "quorune.errors",
            "GameRuleError",
            "Committed Mill lost its original trusted resolving trigger",
        )
    };
    let stack = host.getattr("state")?.getattr("stack")?;
    let item = stack.get_item(-1).map_err(|_| fail())?;
    let ctx = item.getattr("context")?;
    let kind = item.getattr("kind")?;
    if !item.getattr("ref")?.eq(followup.getattr("stack_ref")?)?
        || !item.getattr("controller")?.eq(player)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || truth(&item.getattr("targets")?)?
    {
        return Err(fail());
    }
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    if program.is_none()
        || !truth(&read_program(&program)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
    {
        return Err(fail());
    }
    let event = program.getattr("event")?;
    let valid_kind = if event.eq("activate")? {
        kind.eq("activated_ability")? || kind.eq("activated_ability_copy")?
    } else {
        kind.eq("triggered_ability")? || kind.eq("triggered_ability_copy")?
    };
    if !valid_kind {
        return Err(fail());
    }
    let (scope, count) = parse(&program.getattr("effects")?.get_item(0)?, &none(py))?;
    if !followup.getattr("scope")?.eq(scope.value())? || !followup.getattr("count")?.eq(count)? {
        return Err(fail());
    }
    if scope == Scope::RequiredLand {
        let observed = get(&ctx, "event")?;
        if !observed.eq("permanent.enter")? && !observed.eq("creature.attacks")? {
            return Err(fail());
        }
    }
    Ok(item)
}

fn continuation<'py>(py: Python<'py>, effects: &[Value<'py>]) -> PyResult<Value<'py>> {
    call(
        py,
        RESULT,
        "CommittedQuantityFollowup",
        (tuple(py, effects)?,),
        None,
    )
}
fn committed_play<'py>(
    host: &Value<'py>,
    result: &Value<'py>,
    item: &Value<'py>,
    player: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let turn = host.getattr("state")?.getattr("turn_sequence")?;
    let actual = call(
        py,
        "quorune.milling",
        "current_public_milled_cards",
        (host, result),
        None,
    )?;
    let source = item.getattr("ref")?;
    for card in actual.try_iter()? {
        let card = card?;
        if truth(&card.getattr("face_down")?)? || !truth(&card.getattr("is_card_object")?)? {
            continue;
        }
        let zone = card.getattr("zone")?;
        if !zone.eq("graveyard")? && !zone.eq("exile")? && !zone.eq("command")? {
            continue;
        }
        let annotations = card.getattr("annotations")?;
        let raw = annotations.call_method1("setdefault", (PLAY_ANNOTATION, PyDict::new(py)))?;
        raw.set_item(player,fields!(py,"schema_version"=>1,"player"=>player,"identity"=>card.getattr("logical_object_id")?,
            "zone"=>zone,"turn_sequence"=>&turn,"source"=>&source))?;
        let data = fields!(py,"object"=>card.getattr("ref")?,"player"=>player,"stack"=>&source);
        let args = fields!(py,"importance"=>2,"changed_objects"=>(card.getattr("object_id")?,),"changed_players"=>(player,));
        host.call_method(
            "_log",
            (
                player,
                "permission.play",
                "The milled card may be played this turn.",
                data,
            ),
            Some(&args),
        )?;
    }
    continuation(py, &[])
}
fn committed_land_choice<'py>(
    host: &Value<'py>,
    player: &Value<'py>,
    item: &Value<'py>,
    scope: Scope,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let state = host.getattr("state")?;
    let owner = state.getattr("players")?.get_item(player)?;
    let cards = state.getattr("cards")?;
    let mut options = Vec::new();
    for id in owner.getattr("zones")?.get_item("graveyard")?.try_iter()? {
        let id = id?;
        let card = cards.get_item(&id)?;
        if !card.getattr("owner")?.eq(player)?
            || !card.getattr("zone")?.eq("graveyard")?
            || truth(&card.getattr("face_down")?)?
            || !truth(&card.getattr("is_card_object")?)?
        {
            continue;
        }
        let traits = host.call_method1("_effective_card_data", (&card,))?;
        let type_line = get(&traits, "type_line")?;
        if !host
            .call_method1("_type_parts", (type_line,))?
            .get_item(0)?
            .contains(if scope == Scope::Creature {
                "creature"
            } else {
                "land"
            })?
        {
            continue;
        }
        let row = fields!(py,"object_id"=>id,"ref"=>card.getattr("ref")?,"logical_object_id"=>card.getattr("logical_object_id")?,
            "zone_change_counter"=>card.getattr("zone_change_counter")?,"zone"=>"graveyard");
        options.push(row.into_any());
    }
    if options.is_empty() {
        return continuation(py, &[]);
    }
    let version = match scope {
        Scope::Creature => 3,
        Scope::RequiredLand => 2,
        _ => 1,
    };
    let shape = fields!(py,"schema_version"=>version,"stack_ref"=>item.getattr("ref")?,"candidates"=>tuple(py,&options)?);
    let effect = fields!(py,"op"=>"choose_option","player"=>player);
    effect.set_item(MARK, shape)?;
    continuation(py, &[frozen(effect.as_any())?])
}

fn commit<'py>(
    host: &Value<'py>,
    followup: &Value<'py>,
    result: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    if !result.is_instance(&attr(py, "quorune.milling", "MillResult")?)?
        || !result
            .getattr("requested_count")?
            .eq(followup.getattr("count")?)?
    {
        return Err(shaped_error(
            py,
            "quorune.errors",
            "GameRuleError",
            "The scoped result requires the original committed controller Mill",
        ));
    }
    let player = result.getattr("player")?;
    let item = frame(host, followup, &player)?;
    let scope = read_scope(&followup.getattr("scope")?)?;
    if scope == Scope::Play {
        committed_play(host, result, &item, &player)
    } else {
        committed_land_choice(host, &player, &item, scope)
    }
}

fn permission<'py>(
    state: &Value<'py>,
    seat: &Value<'py>,
    card: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = state.py();
    let annotations = card.getattr("annotations")?;
    let all = get(&annotations, PLAY_ANNOTATION)?;
    if !map(&all)? {
        return Ok(none(py));
    }
    let grant = all.call_method1("get", (seat,))?;
    let zone = card.getattr("zone")?;
    if !map(&grant)?
        || !exact_fields(
            &grant,
            &[
                "schema_version",
                "player",
                "identity",
                "zone",
                "turn_sequence",
                "source",
            ],
        )?
        || !exact_int(&get(&grant, "schema_version")?, 1)?
        || !get(&grant, "player")?.eq(seat)?
        || !get(&grant, "zone")?.eq(&zone)?
        || !get(&grant, "identity")?.eq(card.getattr("logical_object_id")?)?
        || !integer(&get(&grant, "turn_sequence")?)
        || !get(&grant, "turn_sequence")?.eq(state.getattr("turn_sequence")?)?
        || !proper_text(&get(&grant, "source")?)?
        || truth(&card.getattr("face_down")?)?
        || !truth(&card.getattr("is_card_object")?)?
        || (!zone.eq("exile")? && !zone.eq("graveyard")? && !zone.eq("command")?)
    {
        return Ok(none(py));
    }
    let players = state.getattr("players")?;
    if !players.contains(seat)? || !truth(&players.get_item(seat)?.getattr("in_game")?)? {
        return Ok(none(py));
    }
    Ok(fields!(py,"player"=>seat,"zone"=>zone,"without_mana_cost"=>false,
        "allow_land"=>true,"allow_spell"=>true,"duration"=>"end_of_turn","turn_sequence"=>get(&grant,"turn_sequence")?,
        "source"=>get(&grant,"source")?).into_any())
}

fn source_choice<'py>(effect: &Value<'py>, actor: &Value<'py>) -> PyResult<Value<'py>> {
    let py = effect.py();
    let data = get(effect, MARK)?;
    let err = || {
        invalid("Owned land after Mill has a malformed controller choice or retained identities")
    };
    if !map(effect)?
        || !exact_fields(effect, &["op", "player", MARK])?
        || !get(effect, "op")?.eq("choose_option")?
        || !get(effect, "player")?.eq(actor)?
        || !proper_text(actor)?
        || !map(&data)?
        || !exact_fields(&data, &["schema_version", "stack_ref", "candidates"])?
        || !(exact_int(&get(&data, "schema_version")?, 1)?
            || exact_int(&get(&data, "schema_version")?, 2)?
            || exact_int(&get(&data, "schema_version")?, 3)?)
        || !proper_text(&get(&data, "stack_ref")?)?
    {
        return Err(err());
    }
    let rows = data.get_item("candidates")?;
    if !sequence(&rows) || !truth(&rows)? {
        return Err(err());
    }
    let refs = PySet::empty(py)?;
    let ids = PySet::empty(py)?;
    let class = attr(
        py,
        "quorune.rules.milled_permanent_battlefield",
        "MilledPermanent",
    )?;
    let mut original = Vec::new();
    for raw in rows.try_iter()? {
        let row = class.call_method1("from_dict", (raw?,))?;
        if !row.getattr("zone")?.eq("graveyard")? {
            return Err(err());
        }
        refs.add(row.getattr("ref")?)?;
        ids.add(row.getattr("object_id")?)?;
        original.push(row);
    }
    if refs.len() != original.len() || ids.len() != original.len() {
        return Err(err());
    }
    tuple(py, &original)
}

fn auth_choice<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
    resuming: &Value<'py>,
) -> PyResult<()> {
    let py = host.py();
    let who = item.getattr("controller")?;
    let ctx = item.getattr("context")?;
    let original = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let err = || invalid("Land return lost its original committed Mill trigger");
    source_choice(effect, &who)?;
    let data = effect.get_item(MARK)?;
    if !get(&data, "stack_ref")?.eq(item.getattr("ref")?)?
        || !get(&ctx, "currently_resolving")?.is(&PyBool::new(py, true))
        || original.is_none()
        || !truth(&read_program(&original)?)?
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&original,))?)?
        || (!resuming.is_none() && !resuming.eq(&who)?)
        || if original.getattr("event")?.eq("activate")? {
            !item.getattr("kind")?.eq("activated_ability")?
                && !item.getattr("kind")?.eq("activated_ability_copy")?
        } else {
            !item.getattr("kind")?.eq("triggered_ability")?
                && !item.getattr("kind")?.eq("triggered_ability_copy")?
        }
    {
        return Err(err());
    }
    let (scope, _) = parse(&original.getattr("effects")?.get_item(0)?, &none(py))?;
    let version = match scope {
        Scope::Creature => 3,
        Scope::RequiredLand => 2,
        _ => 1,
    };
    if scope == Scope::Play || !exact_int(&get(&data, "schema_version")?, version)? {
        return Err(err());
    }
    Ok(())
}

fn current_choices<'py>(
    effect: &Value<'py>,
    who: &Value<'py>,
    query: &Value<'py>,
    stack: &Value<'py>,
) -> PyResult<Vec<(Value<'py>, Value<'py>)>> {
    let py = who.py();
    if !query.getattr("active_seats")?.contains(who)?
        || !get(&get(effect, MARK)?, "stack_ref")?.eq(stack)?
    {
        return Err(semantic(
            py,
            "Optional land return requires its original resolving controller",
        ));
    }
    let candidates = source_choice(effect, who).map_err(|error| {
        let label = error
            .value(py)
            .str()
            .map(|s| s.to_string_lossy().into_owned())
            .unwrap_or_default();
        semantic(py, &label)
    })?;
    let mut result = Vec::new();
    for item in candidates.try_iter()? {
        let original = item?;
        let ref_name = original.getattr("ref")?;
        let row = query.call_method(
            "object",
            (&ref_name,),
            Some(&fields!(py,"zones"=>("graveyard",))),
        )?;
        if row.is_none()
            || !row
                .getattr("object_id")?
                .eq(original.getattr("object_id")?)?
            || !row
                .getattr("logical_object_id")?
                .eq(original.getattr("logical_object_id")?)?
            || !row.getattr("owner")?.eq(who)?
            || !truth(&row.getattr("known_to_actor")?)?
            || !truth(&row.getattr("physical_card")?)?
            || truth(&row.getattr("token")?)?
            || truth(&row.getattr("face_down")?)?
            || !row.getattr("types")?.contains(
                if exact_int(&get(&get(effect, MARK)?, "schema_version")?, 3)? {
                    "creature"
                } else {
                    "land"
                },
            )?
        {
            continue;
        }
        result.push((original, row));
    }
    Ok(result)
}

fn prep_choice<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
    let py = context.py();
    let actor = context.getattr("actor")?;
    let stack = context.getattr("stack_ref")?;
    if !actor.eq(context.getattr("stack_controller")?)? {
        return Err(semantic(
            py,
            "Graveyard selection belongs to the resolving ability controller",
        ));
    }
    let current = current_choices(effect, &actor, &context.getattr("query")?, &stack)?;
    if current.is_empty() {
        let auto = call(
            py,
            CHOICE,
            "AutoContinue",
            ("No eligible owned card remains in the graveyard",),
            None,
        )?;
        return call(
            py,
            CHOICE,
            "SemanticChoicePreparation",
            (),
            Some(&fields!(py,
            "request"=>py.None(),"continuation_effect"=>frozen(effect)?,"auto_continue"=>auto)),
        );
    }
    let objects = PyList::empty(py);
    let mut refs = Vec::new();
    for (_, row) in current {
        let ref_name = row.getattr("ref")?;
        objects.append(fields!(py,"id"=>&ref_name,"name"=>row.getattr("printed_name")?))?;
        refs.push(ref_name);
    }
    let required = !exact_int(&get(&get(effect, MARK)?, "schema_version")?, 1)?;
    let minimum = if required { 1 } else { 0 };
    let choice = call(
        py,
        CHOICE,
        "ObjectChoice",
        (),
        Some(
            &fields!(py,"field_name"=>"card","legal_refs"=>tuple(py,&refs)?,
        "zones"=>("graveyard",),"minimum"=>minimum,"maximum"=>1,"optional"=>!required,"owner_relation"=>"actor"),
        ),
    )?;
    let public=frozen(fields!(py,"stack"=>stack,"operation"=>"choose_option","objects"=>tuple(py,&values(objects.as_any())?)?).as_any())?;
    let prompt = if exact_int(&get(&get(effect, MARK)?, "schema_version")?, 3)? {
        "Choose a creature card from your graveyard to put onto the battlefield tapped."
    } else if required {
        "Choose a land card from your graveyard to put onto the battlefield tapped."
    } else {
        "Choose a land card from your graveyard to put onto the battlefield tapped, or decline."
    };
    let request = call(
        py,
        CHOICE,
        "SemanticChoiceRequest",
        (),
        Some(&fields!(py,
        "prompt"=>prompt,
        "choice"=>choice,"public_context"=>public)),
    )?;
    call(
        py,
        CHOICE,
        "SemanticChoicePreparation",
        (),
        Some(&fields!(py,"request"=>request,"continuation_effect"=>frozen(effect)?)),
    )
}

fn complete_choice<'py>(
    continuation: &Value<'py>,
    response: &Value<'py>,
    query: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = continuation.py();
    let actor = continuation
        .getattr("semantic_frame")?
        .getattr("controller")?;
    let effect = continuation.getattr("effect")?;
    let rows = current_choices(&effect, &actor, query, &continuation.getattr("stack_ref")?)?;
    let selected = get(response, "card")?;
    if selected.is_none() {
        if !exact_int(&get(&get(&effect, MARK)?, "schema_version")?, 1)? {
            return Err(semantic(py, "Choose one current eligible owned card"));
        }
        return call(py, CHOICE, "SemanticChoiceCompletion", (), None);
    }
    if !proper_text(&selected)?
        || !query
            .call_method0("choice_candidate_refs")?
            .contains(&selected)?
    {
        return Err(semantic(py, "Choose an eligible owned graveyard card"));
    }
    for (candidate, _) in rows {
        if candidate.getattr("ref")?.eq(&selected)? {
            let move_card = fields!(py,"op"=>"move_if_in_zone","card"=>selected,"from"=>"graveyard",
                "expected_zone_change_counter"=>candidate.getattr("zone_change_counter")?,"destination"=>"battlefield",
                "controller"=>actor,"tapped"=>true);
            return call(
                py,
                CHOICE,
                "SemanticChoiceCompletion",
                (),
                Some(&fields!(py,"prepend_effects"=>tuple(py,&[frozen(move_card.as_any())?])?)),
            );
        }
    }
    Err(semantic(
        py,
        "The chosen card has left its original graveyard incarnation",
    ))
}

#[pyclass(module = "_np_rules_native")]
pub struct ScopedCommittedMill;
#[pymethods]
impl ScopedCommittedMill {
    #[staticmethod]
    fn creature_price(cost: &Value<'_>) -> PyResult<bool> {
        let py = cost.py();
        if cost.is_none()
            || !get(cost, "tap_source")?.is(&PyBool::new(py, true))
            || !get(cost, "sacrifice_source")?.is(&PyBool::new(py, true))
            || !get(cost, "text")?.eq("{3}{U}{B}{B}, {T}, Sacrifice this land")?
        {
            return Ok(false);
        }
        let mana = get(cost, "mana")?;
        for (key, n) in [
            ("GENERIC", 3),
            ("U", 1),
            ("B", 2),
            ("W", 0),
            ("R", 0),
            ("G", 0),
            ("C", 0),
        ] {
            if !exact_int(&get(&mana, key)?, n)? {
                return Ok(false);
            }
        }
        Ok(true)
    }

    #[staticmethod]
    fn creature_body(text: &str) -> bool {
        text.strip_suffix(" (To mill a card, put the top card of your library into your graveyard.)")
            .unwrap_or(text).eq_ignore_ascii_case("Mill four cards, then return a creature card from your graveyard to the battlefield tapped.")
    }

    /// A selector applies only to actual public arrivals from this Mill.
    /// Whole-graveyard, split-quantity and linked outcomes stay with their owners.
    #[staticmethod]
    fn filtered_hand(text: &str) -> Option<(u8, u8, u8, String)> {
        if text == ATTACK_MILL_HAND_BODY {
            return Some((3, 0, 1, ARTIFACT_CREATURE_OR_VEHICLE.to_owned()));
        }
        let rest = text.strip_prefix("mill ")?;
        let (word, rest) = rest.split_once(' ')?;
        let (count, noun) = match word {
            "a" | "one" => (1, "card"),
            "two" => (2, "cards"),
            "three" => (3, "cards"),
            "four" => (4, "cards"),
            "five" => (5, "cards"),
            _ => return None,
        };
        let rest = rest.strip_prefix(noun)?;
        let rest = [", then ", ". then ", ". "]
            .iter()
            .find_map(|prefix| rest.strip_prefix(prefix))?;
        let (optional, rest) = rest
            .strip_prefix("you may ")
            .map_or((false, rest), |s| (true, s));
        let rest = if let Some(body) = rest.strip_prefix("put ") {
            body.strip_suffix(" into your hand.")?
        } else {
            rest.strip_prefix("return ")?
                .strip_suffix(" to your hand.")?
        };
        let rest = [
            " from among them",
            " from among the milled cards",
            " from among those cards",
            " from among the cards milled this way",
            " milled this way",
        ]
        .iter()
        .find_map(|suffix| rest.strip_suffix(suffix))?;
        let (min, max, filter) = if let Some(body) = rest.strip_prefix("up to two ") {
            (0, 2, body.strip_suffix(" cards")?)
        } else {
            let body = rest
                .strip_prefix("a ")
                .or_else(|| rest.strip_prefix("an "))?;
            (u8::from(!optional), 1, body.strip_suffix(" card")?)
        };
        // The two-noun selector is licensed only by the complete sentence above.
        if filter == ARTIFACT_CREATURE_OR_VEHICLE {
            return None;
        }
        if !Self::valid_hand_filter(count, min, max, filter) {
            return None;
        }
        Some((count, min, max, filter.to_owned()))
    }

    #[staticmethod]
    fn valid_hand_filter(count: u8, minimum: u8, maximum: u8, selector: &str) -> bool {
        matches!(
            (count, minimum, maximum, selector),
            (2 | 4 | 5, 0, 1, "permanent")
                | (
                    4,
                    0,
                    1,
                    "artifact, creature, or land" | "creature" | "hero or enchantment"
                )
                | (3, 0, 1, "artifact or land")
                | (3, 0, 1, ARTIFACT_CREATURE_OR_VEHICLE)
                | (4, 0, 2, "land" | "permanent")
                | (5, 0, 2, "artifact")
                | (1, 0, 1, "instant or sorcery")
                | (
                    4,
                    1,
                    1,
                    "instant or sorcery" | "instant, sorcery, or faerie"
                )
        )
    }

    #[staticmethod]
    fn hand_card_matches(
        selector: &str,
        types: Vec<String>,
        subtypes: Vec<String>,
        changeling: bool,
    ) -> bool {
        let is = |kind: &str| types.iter().any(|s| s == kind);
        let has = |subtype: &str| changeling || subtypes.iter().any(|s| s == subtype);
        match selector {
            "permanent" => [
                "artifact",
                "battle",
                "creature",
                "enchantment",
                "land",
                "planeswalker",
            ]
            .into_iter()
            .any(is),
            "artifact, creature, or land" => is("artifact") || is("creature") || is("land"),
            "artifact or land" => is("artifact") || is("land"),
            // Vehicle is an artifact subtype. Changeling grants only creature types.
            ARTIFACT_CREATURE_OR_VEHICLE => {
                (is("artifact") && is("creature")) || subtypes.iter().any(|s| s == "vehicle")
            }
            "hero or enchantment" => has("hero") || is("enchantment"),
            "instant or sorcery" => is("instant") || is("sorcery"),
            "instant, sorcery, or faerie" => is("instant") || is("sorcery") || has("faerie"),
            "land" | "artifact" | "creature" => is(selector),
            _ => false,
        }
    }

    #[staticmethod]
    fn is_milled_land_tapped_return_text(text: &str) -> bool {
        text.eq_ignore_ascii_case(concat!(
            "Put target land card in a graveyard that was milled this turn ",
            "onto the battlefield tapped under your control."
        ))
    }

    #[staticmethod]
    fn is_optional_two_rad_text(text: &str) -> bool {
        text.eq_ignore_ascii_case("Get two rad counters.")
    }

    #[staticmethod]
    fn compile_entry<'py>(text: &Value<'py>) -> PyResult<Value<'py>> {
        let py = text.py();
        let normalized = string(py, " ").call_method1("join", (text.call_method0("split")?,))?;
        let regex = py.import("quorune.compiler.regex_working_set")?;
        let pattern = r"Mill (?:a|one) card[.] You may play that card this turn[.]?";
        if regex
            .call_method1("fullmatch", (pattern, normalized, regex.getattr("I")?))?
            .is_none()
        {
            return Ok(none(py));
        }
        let effect = tuple(py, &[instruction(py, Scope::Play, 1)?])?;
        tuple(
            py,
            &[
                string(py, Scope::Play.template()),
                effect,
                none(py),
                cap_tuple(py, &["mill", MECHANIC])?,
                none(py),
            ],
        )
    }
    #[staticmethod]
    fn marks(effect: &Value<'_>) -> PyResult<bool> {
        marks(effect)
    }
    #[staticmethod]
    fn compile<'py>(binding: &Value<'py>, body: &Value<'py>) -> PyResult<Value<'py>> {
        compiled(binding, body)
    }
    #[staticmethod]
    fn effect<'py>(scope: &Value<'py>, count: i64) -> PyResult<Value<'py>> {
        instruction(scope.py(), read_scope(scope)?, count)
    }
    #[staticmethod]
    fn node<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = effects.py();
        if effects.len()? != 1 || !target.is_none() || !mechanics.contains(MECHANIC)? {
            return tuple(py, &[]);
        }
        let effect = effects.get_item(0)?;
        match parse(&effect, &none(py)) {
            Ok((scope, _)) => caps(py, scope),
            Err(problem)
                if problem.is_instance_of::<PyValueError>(py)
                    || problem.is_instance_of::<PyTypeError>(py)
                    || problem.is_instance_of::<PyKeyError>(py) =>
            {
                tuple(py, &[])
            }
            Err(problem) => Err(problem),
        }
    }
    #[staticmethod]
    fn runtime<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        read_program(program)
    }
    #[staticmethod]
    fn lower<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        lower(effect, context)
    }
    #[staticmethod]
    fn commit<'py>(
        host: &Value<'py>,
        followup: &Value<'py>,
        result: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        commit(host, followup, result)
    }
    #[staticmethod]
    fn permission<'py>(
        state: &Value<'py>,
        seat: &Value<'py>,
        card: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        permission(state, seat, card)
    }
    #[staticmethod]
    fn choose<'py>(effect: &Value<'py>, actor: &Value<'py>) -> PyResult<Value<'py>> {
        let rows = source_choice(effect, actor)?;
        let mut refs = Vec::new();
        for row in rows.try_iter()? {
            refs.push(row?.getattr("ref")?);
        }
        tuple(effect.py(), &refs)
    }
    #[staticmethod]
    fn auth_choice<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
        resuming: &Value<'py>,
    ) -> PyResult<()> {
        auth_choice(host, item, effect, resuming)
    }
    #[staticmethod]
    fn prepare_choice<'py>(effect: &Value<'py>, context: &Value<'py>) -> PyResult<Value<'py>> {
        prep_choice(effect, context)
    }
    #[staticmethod]
    fn complete_choice<'py>(
        continuation: &Value<'py>,
        response: &Value<'py>,
        query: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        complete_choice(continuation, response, query)
    }
}
