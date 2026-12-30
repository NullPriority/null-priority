//! Lower closed event subscriptions and triggered ability headers directly into
//! `crate::game::artifacts::*` and `crate::game::events::*`.
//!
//! Consolidates the four Python trigger modules (`triggers.py`,
//! `combat_trigger_extensions.py`, `entry_trigger_extensions.py`, and
//! `tap_subscriptions.py`) into one table-driven Rust module with strict JSON
//! typing (never conflating `1`/`0` with `true`/`false`) and fail-closed errors
//! for malformed or unported envelopes.

use serde_json::{Map, Value, json};
use std::collections::BTreeSet;

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;
use super::predicates::{
    lower_object_predicate_ext, parse_card_type, parse_color, parse_keyword,
};
use super::quantities::lower_public_query;
use crate::game::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use crate::game::artifacts::object_predicate::{
    ControllerRelation, ManaValueFilter, ObjectPredicate, PowerBound,
};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::trigger::{
    AttachmentChangeKind, LifeDirection, PlayerRelation, SoulbondRole, TriggerEvent,
};
use crate::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
use crate::game::events::{
    AttachmentTargetKind, AttackSubject, BlockSubject, Cardinality, DamageRecipientKind,
    InterveningCondition, SelfCombatDamageRecipient, SourceRoster, StepPlayer, SubjectRelation,
    Subscription, TapManaScope, Timing, UsageLimit, ZoneTiming,
};
use crate::game::scheduler::Step;
use crate::game::state::Zone;

// ---------------------------------------------------------------------------
// Constants mirrored from Python trigger / soulbond / triggered-mana specs
// ---------------------------------------------------------------------------

const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";
const COVERAGE_BATCH: &str = "one_or_more_event_batch";
const COVERAGE_INTERVENING: &str = "intervening_condition";
const COVERAGE_MULTI_EVENT: &str = "fixed_multi_event_subscription";
const COVERAGE_ENTRANT_ABSENCE: &str = "fixed-entrant-name-absence";
const COVERAGE_PUBLIC_STATE_INTERVENING: &str = "fixed_public_state_intervening_condition";

const SOULBOND_COVERAGE: &str = "identity_pinned_soulbond_pairing";
const SOULBOND_CHOICE_OPERATION: &str = "offer_soulbond_pair";
const SOULBOND_SELF_CONDITION: &str = "soulbond_self_entry_available";
const SOULBOND_OTHER_CONDITION: &str = "soulbond_other_entry_available";

const FIXED_TRIGGERED_MANA_EVENT: &str = "mana.tap.production";
const FIXED_TRIGGERED_MANA_FIELD: &str = "fixed_triggered_mana";
const SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY: &str = "mana.triggered.source_chosen_color";
const CHOSEN_COLOR_MANA_KIND: &str = "source_chosen_color_mana";

const QUERY_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
];

const PUBLIC_FACT_CONDITION_KEYS: &[&str] = &[
    "kind",
    "amount",
    "counter_name",
    "predicate",
    "quantity",
    "schema_version",
    "fact",
    "fact_parameter",
];

const SOURCE_COUNTER_CONDITION_KEYS: &[&str] = &["kind", "amount", "counter_name", "schema_version"];

const ZONE_EVENTS: &[(&str, ZoneTiming, Option<SubjectRelation>, Option<CardType>)] = &[
    ("permanent.enter", ZoneTiming::Enter, None, None),
    (
        "creature.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Creature),
    ),
    (
        "artifact.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Artifact),
    ),
    (
        "enchantment.enter",
        ZoneTiming::Enter,
        None,
        Some(CardType::Enchantment),
    ),
    ("creature.dies", ZoneTiming::Dies, None, None),
    (
        "creature.dies.self",
        ZoneTiming::Dies,
        Some(SubjectRelation::Source),
        None,
    ),
    ("permanent.leave", ZoneTiming::Leave, None, None),
    (
        "permanent.leave.self",
        ZoneTiming::Leave,
        Some(SubjectRelation::Source),
        None,
    ),
];

const STEP_NAMES: &[(&str, Step)] = &[
    ("untap", Step::Untap),
    ("upkeep", Step::Upkeep),
    ("draw", Step::Draw),
    ("precombat_main", Step::PrecombatMain),
    ("beginning_combat", Step::BeginningCombat),
    ("declare_attackers", Step::DeclareAttackers),
    ("declare_blockers", Step::DeclareBlockers),
    ("combat_damage", Step::CombatDamage),
    ("end_combat", Step::EndCombat),
    ("postcombat_main", Step::PostcombatMain),
    ("end_step", Step::End),
    ("cleanup", Step::Cleanup),
];

const PHASE_STEP_NAMES: &[(&str, Step)] = &[
    ("precombat_main", Step::PrecombatMain),
    ("postcombat_main", Step::PostcombatMain),
];

const UNSUPPORTED_UPKEEP_GAME_WIN_KINDS: &[&str] = &[
    "controller_life_at_least",
    "controller_life_at_most",
    "controller_hand_count_at_least",
    "controller_hand_count_at_most",
    "distinct_demon_count_at_least",
    "controller_treasure_count_at_least",
    "empty_hand_and_no_other_permanents",
    "upkeep_treasure_threshold",
];

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/// Lower a trusted trigger (or tap/mana-rider subscription) envelope into an
/// `AbilityKind`, returning `Ok(None)` when the ability does not match any
/// recognized trigger shape and `Err(_)` for fail-closed malformed envelopes.
pub fn lower_trigger(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let schema_version = ctx.schema_version;

    // Explicit fail-closed diagnostics for trigger events without a dedicated
    // Timing / TriggerEvent variant in the native runtime.
    if ability.event == "permanent.graveyard.self" {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger requires a verified compiler condition contract",
        ));
    }
    if let Some(chapter_raw) = ability.event.strip_prefix("saga.chapter.") {
        let valid_chapter = chapter_raw.parse::<u32>().is_ok_and(|n| n > 0);
        if !valid_chapter {
            return Err(LoweringError::native(format!(
                "malformed Saga chapter event {:?}",
                ability.event
            )));
        }
        return Err(LoweringError::native(format!(
            "Saga chapter trigger {:?} requires a dedicated TriggerEvent/Timing::SagaChapter variant (CR 714.2b)",
            ability.event
        )));
    }
    if matches!(ability.event.as_str(), "permanent.exiled" | "permanent.exiled.self") {
        return Err(LoweringError::native(format!(
            "{} trigger requires a ZoneTiming::Exiled destination variant on Timing::Zone",
            ability.event
        )));
    }
    if matches!(ability.event.as_str(), "card.cycled" | "card.cycled.self") {
        return Err(LoweringError::native(format!(
            "{} trigger requires a dedicated cycling trigger event (separate from Timing::Discard to avoid double-triggering)",
            ability.event
        )));
    }
    if ability.event == "card.discarded.self" {
        return Err(LoweringError::native(
            "card.discarded.self requires a self-discard trigger variant or object filter",
        ));
    }
    if ability.event == "card.discarded.batch" {
        return Err(LoweringError::native(
            "card.discarded.batch requires OneOrMore discard batch support on Timing::Discard",
        ));
    }
    if ability.event == "spell.cast.self" || is_self_spell_cast_envelope(ability) {
        return lower_self_spell_cast(schema_version, ability).map(Some);
    }

    // tap_subscriptions.py (V4+): committed tap/untap, V6 mana.tap.production,
    // and V6 fail-closed untap-self-on-spell-cast hook.
    if let Some(kind) = lower_tap_subscription(schema_version, ability) {
        return Ok(Some(kind));
    }
    if let Some(kind) = lower_mana_tap_production(schema_version, ability)? {
        return Ok(Some(kind));
    }
    check_untap_on_spell_cast(schema_version, ability)?;

    // triggers.py shell check (do not require current_ability_fragment_required
    // globally; specialized paths such as tap/mana/soulbond/entry extensions
    // enforce their own exact coverage tags).
    let extended = schema_version >= 3;
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield", "graveyard"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }

    // V6 entry / soulbond / widened event subscriptions.
    if schema_version >= 6 {
        if let Some(kind) = lower_soulbond_timing(ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_entry_trigger_extension(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_v6_event_subscription(schema_version, ability)? {
            return Ok(Some(kind));
        }
    }

    // V5+ combat extensions and V5 fixed timing envelopes.
    if schema_version >= 5 {
        if let Some(kind) = lower_combat_trigger_extension(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_v5_timing(ability)? {
            return Ok(Some(kind));
        }
    }

    // V3+ zone, step, draw, life-change, and generic damage subscriptions.
    if extended {
        if let Some(kind) = lower_zone_subscription(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_step_or_draw_subscription(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_legacy_life_or_damage(ability)? {
            return Ok(Some(kind));
        }
    }

    // Legacy / base triggered event shapes.
    lower_legacy_trigger(schema_version, extended, allow_modal, ability)
}

/// Return `Some(false)` for `SoulbondOwnEntry`, `Some(true)` for
/// `SoulbondOtherEntry`, or `None` when `kind` is not a Soulbond entry trigger.
pub fn soulbond_role(kind: &AbilityKind) -> Option<bool> {
    let AbilityKind::Triggered { event } = kind else {
        return None;
    };
    event.soulbond_role().map(|role| match role {
        SoulbondRole::OwnEntry => false,
        SoulbondRole::OtherEntry => true,
    })
}

// ---------------------------------------------------------------------------
// Strict JSON typing helpers (never conflate bool / int / float)
// ---------------------------------------------------------------------------

fn json_exact_eq(actual: &Value, expected: &Value) -> bool {
    match (actual, expected) {
        (Value::Null, Value::Null) => true,
        (Value::Bool(a), Value::Bool(b)) => a == b,
        (Value::Number(a), Value::Number(b)) => {
            if let (Some(ai), Some(bi)) = (a.as_i64(), b.as_i64()) {
                ai == bi
            } else if let (Some(au), Some(bu)) = (a.as_u64(), b.as_u64()) {
                au == bu
            } else if let (Some(af), Some(bf)) = (a.as_f64(), b.as_f64()) {
                a.is_f64() && b.is_f64() && af == bf
            } else {
                false
            }
        }
        (Value::String(a), Value::String(b)) => a == b,
        (Value::Array(a), Value::Array(b)) => {
            a.len() == b.len() && a.iter().zip(b).all(|(l, r)| json_exact_eq(l, r))
        }
        (Value::Object(a), Value::Object(b)) => {
            a.len() == b.len()
                && b.iter()
                    .all(|(k, v)| a.get(k).is_some_and(|av| json_exact_eq(av, v)))
        }
        _ => false,
    }
}

fn all_exact(clauses: &[&Value], expected: &[Value]) -> bool {
    if clauses.len() != expected.len() {
        return false;
    }
    let mut used = vec![false; clauses.len()];
    for target in expected {
        let matched = clauses
            .iter()
            .enumerate()
            .position(|(idx, clause)| !used[idx] && json_exact_eq(clause, target));
        match matched {
            Some(idx) => used[idx] = true,
            None => return false,
        }
    }
    true
}

fn exact_i32_value(value: &Value) -> Option<i32> {
    let raw = value.as_i64()?;
    i32::try_from(raw).ok()
}

fn exact_nonneg_i32_value(value: &Value) -> Option<i32> {
    let raw = exact_i32_value(value)?;
    (raw >= 0).then_some(raw)
}

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn non_null_opt(value: &Option<Value>) -> Option<&Value> {
    value.as_ref().filter(|v| !v.is_null())
}

fn condition_opt(ability: &AbilityIR) -> Option<&Value> {
    non_null_opt(&ability.event_condition)
}

fn controller_clause() -> Value {
    json!({"field": "controller", "op": "eq", "value": "$source.controller"})
}

fn source_object_clause() -> Value {
    json!({"field": "card", "op": "eq", "value": "$source.ref"})
}

fn is_atom<'a>(node: &'a Value, field: &str, operator: &str) -> Option<&'a Value> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) {
        return None;
    }
    if map.get("field")?.as_str()? == field && map.get("op")?.as_str()? == operator {
        map.get("value")
    } else {
        None
    }
}

fn flatten_conjuncts<'a>(node: &'a Value, depth: u8, out: &mut Vec<&'a Value>) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    if map.len() == 1
        && let Some(all_val) = map.get("all")
    {
        if depth == 0 {
            return false;
        }
        let Some(children) = all_val.as_array() else {
            return false;
        };
        if children.is_empty() {
            return false;
        }
        for child in children {
            if !flatten_conjuncts(child, depth - 1, out) {
                return false;
            }
        }
        return true;
    }
    out.push(node);
    true
}

fn conjuncts(condition: Option<&Value>) -> Vec<&Value> {
    let Some(node) = condition else {
        return Vec::new();
    };
    let mut out = Vec::new();
    if flatten_conjuncts(node, 8, &mut out) {
        out
    } else {
        Vec::new()
    }
}

fn controller_conjuncts(condition: Option<&Value>) -> Option<Vec<&Value>> {
    let clauses = conjuncts(condition);
    let target = controller_clause();
    let count = clauses
        .iter()
        .filter(|clause| json_exact_eq(clause, &target))
        .count();
    if count != 1 {
        return None;
    }
    Some(
        clauses
            .into_iter()
            .filter(|clause| !json_exact_eq(clause, &target))
            .collect(),
    )
}

#[allow(clippy::too_many_arguments)]
fn eligible_shell(
    ability: &AbilityIR,
    zones: &[&str],
    allow_effects: bool,
    allow_targets: bool,
    allow_limit: bool,
    allow_batch: bool,
    allow_intervening: bool,
    require_fragment: bool,
) -> bool {
    zones.contains(&ability.active_zone.as_str())
        && ability.handlers.is_empty()
        && non_null_opt(&ability.cost_schema).is_none()
        && ability.destination.is_none()
        && if allow_effects {
            !ability.effects.is_empty()
        } else {
            ability.effects.is_empty()
        }
        && (allow_targets || non_null_opt(&ability.target_schema).is_none())
        && (allow_limit || non_null_opt(&ability.trigger_limit).is_none())
        && (allow_batch || !ability.has_coverage(COVERAGE_BATCH))
        && (allow_intervening || !ability.has_coverage(COVERAGE_INTERVENING))
        && (!require_fragment || ability.has_coverage(COVERAGE_FRAGMENT))
}

fn has_modal_body(ability: &AbilityIR, schema_version: u16) -> bool {
    schema_version >= 6
        && ability.effects.is_empty()
        && non_null_opt(&ability.target_schema)
            .and_then(Value::as_object)
            .is_some_and(|map| map.contains_key("modes"))
}

fn is_self_spell_cast_envelope(ability: &AbilityIR) -> bool {
    if ability.event != "spell.cast" {
        return false;
    }
    let src = source_object_clause();
    conjuncts(condition_opt(ability))
        .into_iter()
        .any(|clause| json_exact_eq(clause, &src))
}

fn battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    }
}

fn source_roster(zone: &str) -> Option<SourceRoster> {
    match zone {
        "battlefield" => Some(SourceRoster::Battlefield),
        "graveyard" => Some(SourceRoster::Graveyard),
        _ => None,
    }
}

fn build_subscription(
    source: SourceRoster,
    timing: Timing,
    aggregate: bool,
    limit: Option<UsageLimit>,
    intervening: Option<InterveningCondition>,
) -> LoweringResult<AbilityKind> {
    let subscription = Subscription {
        source,
        timing,
        cardinality: if aggregate {
            Cardinality::OneOrMore
        } else {
            Cardinality::EachMember
        },
        limit,
        intervening,
    };
    subscription
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    })
}

fn fixed_public_condition<'a>(node: &'a Value, keys: &[&str]) -> Option<&'a Map<String, Value>> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || map.get("op")?.as_str()? != "truthy"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let raw = map.get("condition")?.as_object()?;
    if !has_exact_keys(raw, keys)
        || !raw.get("counter_name")?.is_null()
        || exact_i32_value(raw.get("schema_version")?).is_none()
    {
        return None;
    }
    Some(raw)
}

fn parse_live_limit(raw: Option<&Value>) -> Option<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Some(None);
    };
    if json_exact_eq(raw, &json!({"kind": "once_per_turn", "schema_version": 1})) {
        Some(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else {
        None
    }
}

fn parse_normalized_counter_name(raw: &str) -> Option<String> {
    let normalized = raw.trim().to_ascii_lowercase();
    if normalized.is_empty()
        || normalized.len() > 64
        || normalized != raw
        || !normalized.bytes().all(|byte| {
            byte.is_ascii_lowercase()
                || byte.is_ascii_digit()
                || matches!(byte, b'+' | b'-' | b'/' | b' ')
        })
    {
        return None;
    }
    Some(normalized)
}

fn fixed_source_counter_condition(node: &Value) -> Option<&Map<String, Value>> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value", "condition"])
        || map.get("field")?.as_str()? != "fixed_public_state_condition"
        || map.get("op")?.as_str()? != "truthy"
        || map.get("value")?.as_bool() != Some(true)
    {
        return None;
    }
    let raw = map.get("condition")?.as_object()?;
    if !has_exact_keys(raw, SOURCE_COUNTER_CONDITION_KEYS)
        || exact_i32_value(raw.get("schema_version")?) != Some(1)
    {
        return None;
    }
    Some(raw)
}

fn parse_source_counter_intervening(raw: &Map<String, Value>) -> Option<InterveningCondition> {
    let counter_str = raw.get("counter_name")?.as_str()?;
    let counter = parse_normalized_counter_name(counter_str)?;
    match raw.get("kind")?.as_str()? {
        "source_counter_at_least" => {
            let minimum = exact_nonneg_i32_value(raw.get("amount")?)?;
            if minimum <= 0 {
                return None;
            }
            Some(InterveningCondition::SourceCounterAtLeast {
                counter,
                minimum: minimum as u32,
            })
        }
        "source_counter_absent" => {
            let amount = raw.get("amount")?;
            if amount.is_null() || exact_i32_value(amount) == Some(0) {
                Some(InterveningCondition::SourceCounterAbsent { counter })
            } else {
                None
            }
        }
        _ => None,
    }
}

fn lower_self_spell_cast(schema_version: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "self spell.cast trigger (TriggerEvent::SelfSpellCast) requires schema-v6",
        ));
    }
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield", "stack"],
        !allow_modal,
        true,
        false,
        false,
        false,
        false,
    ) {
        return Err(LoweringError::native(
            "self spell.cast trigger carries unsupported zone, limit, batch, or intervening modifiers",
        ));
    }
    let cond = condition_opt(ability);
    let valid_cond = match cond {
        None => true,
        Some(c) => {
            json_exact_eq(c, &source_object_clause())
                || all_exact(
                    &conjuncts(Some(c)),
                    &[controller_clause(), source_object_clause()],
                )
        }
    };
    if !valid_cond {
        return Err(LoweringError::native(
            "self spell.cast trigger requires no condition or exact card == $source.ref (optionally with controller == $source.controller)",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::SelfSpellCast,
    })
}

fn lower_creature_power_exists(
    raw: &Map<String, Value>,
    schema_version: u16,
    strict: bool,
) -> LoweringResult<Option<InterveningCondition>> {
    if raw.get("kind").and_then(Value::as_str) != Some("controller_creature_numeric_exists")
        || exact_i32_value(&raw["schema_version"]) != Some(5)
        || !raw["quantity"].is_null()
        || !raw["amount"].is_null()
    {
        return Ok(None);
    }
    let predicate = lower_object_predicate_ext(
        &raw["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::ContextController),
        None,
        schema_version,
        false,
        false,
        false,
    )?;
    if strict {
        if predicate.types_all != [CardType::Creature]
            || !predicate.types_any.is_empty()
            || !predicate.subtypes_any.is_empty()
            || !predicate.colors_all.is_empty()
            || predicate.legendary.is_some()
            || predicate.exclude_source
            || !matches!(predicate.power, Some(PowerBound::AtLeast(_)))
        {
            return Ok(None);
        }
    } else if !predicate.types_all.contains(&CardType::Creature) || predicate.power.is_none() {
        return Ok(None);
    }
    Ok(Some(InterveningCondition::BattlefieldCountAtLeast {
        minimum: 1,
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate,
            reduction: QueryReduction::Count,
        },
    }))
}

// ---------------------------------------------------------------------------
// Homogeneous union, predicate accumulator, and strict atom helpers
// ---------------------------------------------------------------------------

enum UnionMatch {
    Types(Vec<CardType>),
    Subtypes(Vec<String>),
}

fn push_unique<T: PartialEq>(target: &mut Vec<T>, item: T) -> bool {
    if target.contains(&item) {
        false
    } else {
        target.push(item);
        true
    }
}

fn is_truthy_atom(node: &Value, field: &str, expected: bool) -> bool {
    let Some(map) = node.as_object() else {
        return false;
    };
    let (Some(f), Some(op)) = (
        map.get("field").and_then(Value::as_str),
        map.get("op").and_then(Value::as_str),
    ) else {
        return false;
    };
    if f != field {
        return false;
    }
    match (map.len(), op) {
        (2, "truthy") => expected,
        (2, "falsy") => !expected,
        (3, "truthy") => expected && map.get("value").and_then(Value::as_bool) == Some(true),
        (3, "falsy") => !expected && map.get("value").and_then(Value::as_bool) == Some(true),
        (3, "eq") => map.get("value").and_then(Value::as_bool) == Some(expected),
        _ => false,
    }
}

fn parse_bool_flag(node: &Value, field: &str) -> Option<bool> {
    if is_truthy_atom(node, field, true) {
        Some(true)
    } else if is_truthy_atom(node, field, false) {
        Some(false)
    } else {
        None
    }
}

fn parse_controller_relation(node: &Value, field: &str) -> Option<ControllerRelation> {
    if let Some(val) = is_atom(node, field, "eq")
        && val.as_str() == Some("$source.controller")
    {
        return Some(ControllerRelation::ContextController);
    }
    if let Some(val) = is_atom(node, field, "ne")
        && val.as_str() == Some("$source.controller")
    {
        return Some(ControllerRelation::Opponent);
    }
    None
}

fn parse_player_relation(node: &Value, field: &str) -> Option<PlayerRelation> {
    if let Some(val) = is_atom(node, field, "eq")
        && val.as_str() == Some("$source.controller")
    {
        return Some(PlayerRelation::Controller);
    }
    if let Some(val) = is_atom(node, field, "ne")
        && val.as_str() == Some("$source.controller")
    {
        return Some(PlayerRelation::Opponent);
    }
    None
}

fn parse_mana_value_filter(node: &Value, field: &str) -> Option<ManaValueFilter> {
    let map = node.as_object()?;
    if !has_exact_keys(map, &["field", "op", "value"]) || map.get("field")?.as_str()? != field {
        return None;
    }
    let op = map.get("op")?.as_str()?;
    let raw = exact_nonneg_i32_value(map.get("value")?)? as u32;
    match op {
        "eq" => Some(ManaValueFilter::Equal(raw)),
        "lte" => Some(ManaValueFilter::AtMost(raw)),
        "gte" => Some(ManaValueFilter::AtLeast(raw)),
        _ => None,
    }
}

fn parse_single_color(node: &Value, field: &str) -> Option<ManaColor> {
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    parse_color(arr[0].as_str()?).ok()
}

fn parse_colorless(node: &Value, field: &str, schema_version: u16) -> Option<bool> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if map.get("field")?.as_str()? != field || map.get("op")?.as_str()? != "falsy" {
        return None;
    }
    match map.len() {
        2 => Some(true),
        3 => (map.get("value")?.as_bool() == Some(true)).then_some(true),
        _ => None,
    }
}

fn parse_min_color_count(node: &Value, field: &str, schema_version: u16) -> Option<u8> {
    if schema_version < 6 {
        return None;
    }
    let count = exact_nonneg_i32_value(is_atom(node, field, "count_gte")?)?;
    (1..=5).contains(&count).then_some(count as u8)
}

fn parse_single_keyword(node: &Value, field: &str, schema_version: u16) -> Option<Keyword> {
    if schema_version < 5 {
        return None;
    }
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    let keyword = parse_keyword(arr[0].as_str()?).ok()?;
    if keyword.requires_v6() && schema_version < 6 {
        return None;
    }
    Some(keyword)
}

fn parse_legendary_supertype(node: &Value, field: &str) -> Option<bool> {
    let arr = is_atom(node, field, "contains_any")?.as_array()?;
    if arr.len() != 1 {
        return None;
    }
    (arr[0].as_str()? == "legendary").then_some(true)
}

fn parse_union_card_type(term: &str, schema_version: u16) -> Option<CardType> {
    let card_type = parse_card_type(term).ok()?;
    if matches!(card_type, CardType::Planeswalker | CardType::Battle) && schema_version < 6 {
        return None;
    }
    Some(card_type)
}

fn parse_types_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<CardType>> {
    if schema_version < 4 {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let inner = map.get("not")?;
    if is_atom(inner, field, "contains_any").is_none() {
        return None;
    }
    match lower_union(inner, &[field], schema_version)? {
        UnionMatch::Types(types_none) => Some(types_none),
        UnionMatch::Subtypes(_) => None,
    }
}

fn lower_union(node: &Value, allowed_fields: &[&str], schema_version: u16) -> Option<UnionMatch> {
    let members: Vec<&Value> = if let Some(map) = node.as_object()
        && map.len() == 1
        && let Some(Value::Array(list)) = map.get("any")
    {
        if list.is_empty() {
            return None;
        }
        list.iter().collect()
    } else {
        vec![node]
    };

    let mut selected: Option<&str> = None;
    let mut terms_set: BTreeSet<String> = BTreeSet::new();
    for member in members {
        let field = member.get("field")?.as_str()?;
        let &allowed_field = allowed_fields.iter().find(|&&allowed| allowed == field)?;
        let value = is_atom(member, allowed_field, "contains_any")?;
        let arr = value.as_array()?;
        if arr.is_empty() {
            return None;
        }
        let is_subtype_field = allowed_field.ends_with("subtypes");
        for item in arr {
            let term = item.as_str()?;
            if term.is_empty() || term != term.trim() || term != term.to_lowercase() {
                return None;
            }
            if !is_subtype_field && parse_union_card_type(term, schema_version).is_none() {
                return None;
            }
            terms_set.insert(term.to_string());
        }
        match selected {
            None => selected = Some(allowed_field),
            Some(prev) if prev == allowed_field => {}
            Some(_) => return None,
        }
    }

    let field = selected?;
    if field.ends_with("subtypes") {
        Some(UnionMatch::Subtypes(terms_set.into_iter().collect()))
    } else {
        let types = terms_set
            .into_iter()
            .map(|term| parse_union_card_type(&term, schema_version))
            .collect::<Option<Vec<_>>>()?;
        Some(UnionMatch::Types(types))
    }
}

struct PredicateFields<'a> {
    controller_fields: &'a [&'a str],
    types: &'a str,
    subtypes: &'a str,
    colors: &'a str,
    keywords: &'a str,
    supertypes: &'a str,
    power: &'a str,
    token: &'a str,
    mana_value: Option<&'a str>,
    card_subject: bool,
    from_battlefield_noop: bool,
    zone_mode: Option<ZoneTiming>,
}

struct PredicateAccumulator {
    predicate: ObjectPredicate,
    subject: Option<SubjectRelation>,
    token: Option<bool>,
    mana_value_at_most: Option<u32>,
    seen_controller: bool,
    seen_types_any: bool,
    seen_subtypes: bool,
    seen_power: bool,
    seen_token: bool,
    seen_mana_value: bool,
    seen_legendary: bool,
    seen_from: bool,
}

impl PredicateAccumulator {
    fn new(zones: Vec<Zone>, initial_subject: Option<SubjectRelation>) -> Self {
        Self {
            predicate: ObjectPredicate {
                zones,
                ..ObjectPredicate::default()
            },
            subject: initial_subject,
            token: None,
            mana_value_at_most: None,
            seen_controller: false,
            seen_types_any: false,
            seen_subtypes: false,
            seen_power: false,
            seen_token: false,
            seen_mana_value: false,
            seen_legendary: false,
            seen_from: false,
        }
    }

    fn apply_clause(
        &mut self,
        clause: &Value,
        fields: &PredicateFields<'_>,
        schema_version: u16,
    ) -> bool {
        if let Some(rel) = fields
            .controller_fields
            .iter()
            .find_map(|f| parse_controller_relation(clause, f))
        {
            if self.seen_controller {
                return false;
            }
            self.predicate.controller = rel;
            self.seen_controller = true;
            return true;
        }
        if fields.card_subject {
            if json_exact_eq(clause, &source_object_clause()) {
                if self.subject.is_some() {
                    return false;
                }
                self.subject = Some(SubjectRelation::Source);
                return true;
            }
            if let Some(val) = is_atom(clause, "card", "ne")
                && val.as_str() == Some("$source.ref")
            {
                if self.subject.is_some() {
                    return false;
                }
                self.subject = Some(SubjectRelation::Other);
                self.predicate.exclude_source = fields.zone_mode.is_none();
                return true;
            }
        }
        if fields.from_battlefield_noop
            && let Some(val) = is_atom(clause, "from", "eq")
            && val.as_str() == Some("battlefield")
        {
            if self.seen_from {
                return false;
            }
            self.seen_from = true;
            return true;
        }
        if let Some(flag) = parse_bool_flag(clause, fields.token) {
            if self.seen_token {
                return false;
            }
            if fields.zone_mode.is_some() {
                self.token = Some(flag);
            } else {
                if schema_version < 5 {
                    return false;
                }
                self.predicate.token = Some(flag);
            }
            self.seen_token = true;
            return true;
        }
        if fields.zone_mode.is_some()
            && let Some(val) = is_atom(clause, fields.token, "in")
            && let Some(arr) = val.as_array()
            && arr.len() == 2
            && let (Some(a), Some(b)) = (arr[0].as_bool(), arr[1].as_bool())
            && a != b
        {
            if self.seen_token {
                return false;
            }
            // Canonical boolean union `[true, false]` / `[false, true]` imposes no constraint.
            self.seen_token = true;
            return true;
        }
        if let Some(val) = is_atom(clause, fields.power, "gte")
            && let Some(bound) = exact_i32_value(val)
        {
            if self.seen_power {
                return false;
            }
            self.predicate.power = Some(PowerBound::AtLeast(bound));
            self.seen_power = true;
            return true;
        }
        if let Some(val) = is_atom(clause, fields.power, "lte")
            && let Some(bound) = exact_i32_value(val)
        {
            if self.seen_power {
                return false;
            }
            self.predicate.power = Some(PowerBound::AtMost(bound));
            self.seen_power = true;
            return true;
        }
        if let Some(mv_field) = fields.mana_value
            && let Some(filter) = parse_mana_value_filter(clause, mv_field)
        {
            if self.seen_mana_value {
                return false;
            }
            match fields.zone_mode {
                Some(ZoneTiming::Enter) => match filter {
                    ManaValueFilter::AtMost(max) => self.mana_value_at_most = Some(max),
                    _ => return false,
                },
                Some(ZoneTiming::Dies | ZoneTiming::Leave) => return false,
                None => {
                    if schema_version < 4 {
                        return false;
                    }
                    self.predicate.mana_value = Some(filter);
                }
            }
            self.seen_mana_value = true;
            return true;
        }
        if let Some(color) = parse_single_color(clause, fields.colors) {
            if self.predicate.colorless == Some(true) {
                return false;
            }
            return push_unique(&mut self.predicate.colors_all, color);
        }
        if let Some(flag) = parse_colorless(clause, fields.colors, schema_version) {
            if self.predicate.colorless.is_some()
                || !self.predicate.colors_all.is_empty()
                || self.predicate.minimum_color_count.is_some()
            {
                return false;
            }
            self.predicate.colorless = Some(flag);
            return true;
        }
        if let Some(min_colors) = parse_min_color_count(clause, fields.colors, schema_version) {
            if self.predicate.minimum_color_count.is_some()
                || self.predicate.colorless == Some(true)
            {
                return false;
            }
            self.predicate.minimum_color_count = Some(min_colors);
            return true;
        }
        if let Some(keyword) = parse_single_keyword(clause, fields.keywords, schema_version) {
            return push_unique(&mut self.predicate.keywords_all, keyword);
        }
        if let Some(legendary) = parse_legendary_supertype(clause, fields.supertypes) {
            if self.seen_legendary {
                return false;
            }
            self.predicate.legendary = Some(legendary);
            self.seen_legendary = true;
            return true;
        }
        if let Some(types_none) = parse_types_none(clause, fields.types, schema_version) {
            for t in types_none {
                if self.predicate.types_all.contains(&t)
                    || !push_unique(&mut self.predicate.types_none, t)
                {
                    return false;
                }
            }
            return true;
        }
        let Some(matched) = lower_union(clause, &[fields.types, fields.subtypes], schema_version)
        else {
            return false;
        };
        match matched {
            UnionMatch::Types(types) => {
                if types.len() == 1 {
                    let card_type = types[0];
                    if self.predicate.types_none.contains(&card_type) {
                        return false;
                    }
                    // Preserve idempotency when e.g. `creature.enter` also carries `types: ["creature"]`.
                    let _ = push_unique(&mut self.predicate.types_all, card_type);
                    true
                } else {
                    if self.seen_types_any {
                        return false;
                    }
                    self.predicate.types_any = types;
                    self.seen_types_any = true;
                    true
                }
            }
            UnionMatch::Subtypes(subtypes) => {
                if self.seen_subtypes {
                    return false;
                }
                self.predicate.subtypes_any = subtypes;
                self.seen_subtypes = true;
                true
            }
        }
    }
}

fn lower_attack_predicate(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
    let version_idx = clauses
        .iter()
        .position(|node| is_atom(node, "attacker_characteristics_version", "eq").is_some())?;
    let version = is_atom(clauses[version_idx], "attacker_characteristics_version", "eq")?;
    if exact_i32_value(version) != Some(1) {
        return None;
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "attacker_characteristics_types",
        subtypes: "attacker_characteristics_subtypes",
        colors: "attacker_characteristics_colors",
        keywords: "attacker_characteristics_keywords",
        supertypes: "attacker_characteristics_supertypes",
        power: "attacker_characteristics_power",
        token: "attacker_characteristics_token",
        mana_value: None,
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for (idx, node) in clauses.iter().enumerate() {
        if idx == version_idx {
            continue;
        }
        // Reject self-source inside qualified attack predicate; SelfAttacked owns that path.
        if json_exact_eq(node, &source_object_clause()) {
            return None;
        }
        if !acc.apply_clause(node, &fields, schema_version) {
            return None;
        }
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

// ---------------------------------------------------------------------------
// tap_subscriptions.py (consolidated)
// ---------------------------------------------------------------------------

fn lower_tap_subscription(schema_version: u16, ability: &AbilityIR) -> Option<AbilityKind> {
    if schema_version < 4 {
        return None;
    }
    let becomes_tapped = match ability.event.as_str() {
        "permanent.tap" => true,
        "permanent.untap" => false,
        _ => return None,
    };
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        true,
        true,
    ) {
        return None;
    }
    let condition = condition_opt(ability)?;
    if !json_exact_eq(condition, &source_object_clause()) {
        return None;
    }
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Tap {
            subject: SubjectRelation::Source,
            predicate: battlefield_predicate(),
            becomes_tapped,
            mana_scope: TapManaScope::AnyTap,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    subscription.validate().ok()?;
    Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    })
}

fn lower_mana_tap_production(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6 || ability.event != FIXED_TRIGGERED_MANA_EVENT {
        return Ok(None);
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        false,
        false,
        false,
        true,
        true,
        true,
    ) || ability.requires_arbiter
        || ability.trust_level != "trusted"
    {
        return Err(LoweringError::native(
            "mana.tap.production requires one trusted battlefield ability fragment",
        ));
    }
    let Some(cond_map) = condition_opt(ability).and_then(Value::as_object) else {
        return Err(LoweringError::native(
            "mana.tap.production lacks its exact fixed_triggered_mana envelope",
        ));
    };
    if !has_exact_keys(cond_map, &[FIXED_TRIGGERED_MANA_FIELD]) {
        return Err(LoweringError::native(
            "mana.tap.production lacks its exact fixed_triggered_mana envelope",
        ));
    }
    let spec = cond_map[FIXED_TRIGGERED_MANA_FIELD]
        .as_object()
        .ok_or_else(|| {
            LoweringError::native("invalid mana.tap.production descriptor: expected object")
        })?;
    if !has_exact_keys(
        spec,
        &[
            "schema_version",
            "scope",
            "subject",
            "output",
            "produced_color",
            "basic_only",
        ],
    ) {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    if exact_i32_value(&spec["schema_version"]) != Some(3)
        || !ability.has_capability(SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY)
        || spec["scope"].as_str() != Some("attached")
        || spec["subject"].as_str() != Some("forest")
        || spec["basic_only"].as_bool() != Some(false)
        || !spec["produced_color"].is_null()
    {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    let output = spec["output"].as_object().ok_or_else(|| {
        LoweringError::native("invalid mana.tap.production descriptor: output must be an object")
    })?;
    if !has_exact_keys(
        output,
        &[
            "kind",
            "schema_version",
            "amount",
            "fixed_alternative",
            "restriction",
        ],
    ) || output["kind"].as_str() != Some(CHOSEN_COLOR_MANA_KIND)
        || exact_i32_value(&output["schema_version"]) != Some(1)
        || exact_i32_value(&output["amount"]) != Some(1)
        || !output["fixed_alternative"].is_null()
        || !output["restriction"].is_null()
    {
        return Err(LoweringError::native(
            "mana.tap.production falls outside the closed enchanted-Forest chosen-color rider",
        ));
    }
    let rider = ImmediateManaRider::AttachedChosenColor {
        subject: ManaRiderSubject::Forest,
        amount: 1,
        include_colorless: false,
        snow_amount: 0,
        basic_only: false,
    };
    rider
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(Some(AbilityKind::ImmediateManaRider { rider }))
}

fn check_untap_on_spell_cast(schema_version: u16, ability: &AbilityIR) -> LoweringResult<()> {
    if schema_version < 6 || ability.event != "spell.cast" {
        return Ok(());
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        false,
        false,
        true,
        true,
        false,
    ) || ability.effects.len() != 1
    {
        return Ok(());
    }
    let effect = &ability.effects[0];
    let untap_zone_obj = json!({"op": "untap", "card": "$source.zone_object"});
    let untap_source = json!({"op": "untap", "card": "$source"});
    if json_exact_eq(effect, &untap_zone_obj) || json_exact_eq(effect, &untap_source) {
        return Err(LoweringError::native(
            "untap-on-instant-or-sorcery trigger requires V6 spell-cast untap wire lowering",
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Soulbond & entry_trigger_extensions.py (consolidated)
// ---------------------------------------------------------------------------

fn lower_soulbond_timing(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield"
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || !ability.has_coverage(SOULBOND_COVERAGE)
        || !ability.has_coverage(COVERAGE_INTERVENING)
        || ability.effects.len() != 1
    {
        return Ok(None);
    }
    let (other, expected_condition) = match ability.event.as_str() {
        "permanent.enter.self" => (
            false,
            json!({"all": [{"field": SOULBOND_SELF_CONDITION, "op": "truthy"}]}),
        ),
        "permanent.enter" => (
            true,
            json!({"all": [
                {"field": SOULBOND_OTHER_CONDITION, "op": "truthy"},
                {"field": "card", "op": "ne", "value": "$source.ref"},
                controller_clause(),
                {"field": "types", "op": "contains_any", "value": ["creature"]},
            ]}),
        ),
        _ => return Ok(None),
    };
    let expected_effect = json!({
        "op": SOULBOND_CHOICE_OPERATION,
        "player": "$controller",
        "source_ref": "$source",
        "source_identity": "$context.source_logical_object_id",
        "mode": if other { "other_entry" } else { "source_entry" },
        "entered_ref": if other { Value::String("$context.card".to_string()) } else { Value::Null },
        "entered_identity": if other { Value::String("$context.card_object_identity".to_string()) } else { Value::Null },
    });
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if !json_exact_eq(condition, &expected_condition)
        || !json_exact_eq(&ability.effects[0], &expected_effect)
    {
        return Ok(None);
    }
    let timing = Timing::Zone {
        transition: ZoneTiming::Enter,
        subject: if other {
            SubjectRelation::Other
        } else {
            SubjectRelation::Source
        },
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            controller: if other {
                ControllerRelation::ContextController
            } else {
                ControllerRelation::Any
            },
            ..ObjectPredicate::default()
        },
        token: None,
        mana_value_at_most: None,
        equipped: None,
    };
    let intervening = if other {
        InterveningCondition::SoulbondOtherEntry
    } else {
        InterveningCondition::SoulbondOwnEntry
    };
    build_subscription(
        SourceRoster::Battlefield,
        timing,
        false,
        None,
        Some(intervening),
    )
    .map(Some)
}

fn lower_state_qualified_dies(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "creature.dies" {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    let expected = [
        json!({"field": "types", "op": "contains_any", "value": ["creature"]}),
        controller_clause(),
        json!({"field": "permanent_state_version", "op": "eq", "value": 1}),
        json!({"field": "permanent_state_equipped", "op": "eq", "value": true}),
    ];
    if !all_exact(&clauses, &expected) {
        return Ok(None);
    }
    let timing = Timing::Zone {
        transition: ZoneTiming::Dies,
        subject: SubjectRelation::Any,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        token: None,
        mana_value_at_most: None,
        equipped: Some(true),
    };
    build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some)
}

fn lower_entry_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        false,
        false,
        false,
        true,
        false,
    ) {
        return Ok(None);
    }
    if !ability.has_coverage(COVERAGE_INTERVENING) {
        return lower_state_qualified_dies(ability);
    }
    if ability.has_coverage(COVERAGE_ENTRANT_ABSENCE) {
        let expected = [
            controller_clause(),
            json!({"field": "token", "op": "eq", "value": false}),
            json!({"field": "entrant_name_absence", "op": "eq", "value": true}),
        ];
        if ability.event != "creature.enter"
            || !all_exact(&conjuncts(condition_opt(ability)), &expected)
        {
            return Err(LoweringError::native(
                "entrant-name condition requires the exact nontoken creature entry",
            ));
        }
        let timing = Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            token: Some(false),
            mana_value_at_most: None,
            equipped: None,
        };
        return build_subscription(
            SourceRoster::Battlefield,
            timing,
            false,
            None,
            Some(InterveningCondition::EntrantNameAbsent),
        )
        .map(Some);
    }
    if ability.event == "permanent.enter.self"
        && ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
        && let Some(condition) = condition_opt(ability)
    {
        let guard = if let Some(raw) = fixed_source_counter_condition(condition) {
            parse_source_counter_intervening(raw)
        } else if let Some(raw) = fixed_public_condition(condition, QUERY_CONDITION_KEYS) {
            lower_creature_power_exists(raw, schema_version, true)?
        } else {
            None
        };
        if let Some(guard) = guard {
            let timing = Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            };
            return build_subscription(
                SourceRoster::Battlefield,
                timing,
                false,
                None,
                Some(guard),
            )
            .map(Some);
        }
    }
    Ok(None)
}

// ---------------------------------------------------------------------------
// V6 widened event subscriptions (spell cast, attack, discard, life, counter, attachment)
// ---------------------------------------------------------------------------

fn lower_spell_cast_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let clauses = conjuncts(condition_opt(ability));
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let other_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| json_exact_eq(c, &other_card).then_some(i))
        .collect();
    if other_indices.len() > 1 {
        return Ok(None);
    }
    // Leave ordinary v4-v6 spell.cast (no limit, no card != $source.ref) to TriggerEvent::SpellCast.
    if raw_limit.is_none() && other_indices.is_empty() {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    let subject = if other_indices.is_empty() {
        SubjectRelation::Any
    } else {
        SubjectRelation::Other
    };
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Stack], None);
    for (i, clause) in clauses.into_iter().enumerate() {
        if other_indices.contains(&i) {
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SpellCast {
            subject,
            predicate: acc.predicate,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_v6_attack_subscription(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "creature.attacks"
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }

    let intervening_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, c)| {
            (c.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition"))
                .then_some(i)
        })
        .collect();
    if intervening_indices.len() > 1 {
        return Ok(None);
    }
    let intervening = if let Some(&idx) = intervening_indices.first() {
        let Some(raw) = fixed_source_counter_condition(clauses[idx]) else {
            return Ok(None);
        };
        let Some(guard) = parse_source_counter_intervening(raw) else {
            return Err(LoweringError::native(
                "unsupported source_counter intervening condition on creature.attacks",
            ));
        };
        Some(guard)
    } else {
        None
    };

    let rest: Vec<&Value> = clauses
        .into_iter()
        .enumerate()
        .filter_map(|(i, c)| (!intervening_indices.contains(&i)).then_some(c))
        .collect();
    let src_clause = source_object_clause();
    let ctrl_clause = controller_clause();
    let has_src = rest.iter().any(|c| json_exact_eq(c, &src_clause));
    let count_indices: Vec<usize> = rest
        .iter()
        .enumerate()
        .filter_map(|(i, c)| is_atom(c, "attacker_count", "gte").is_some().then_some(i))
        .collect();

    if !count_indices.is_empty() {
        if !has_src {
            return Err(LoweringError::native(
                "controlled attack batch with minimum attacker_count has no AttackSubject variant",
            ));
        }
        if count_indices.len() != 1 || rest.len() != 2 {
            return Err(LoweringError::native(
                "self attack trigger with attacker_count requires exact [card == $source.ref, attacker_count >= N]",
            ));
        }
        let val = is_atom(rest[count_indices[0]], "attacker_count", "gte").expect("checked Some");
        let Some(minimum) = exact_nonneg_i32_value(val).filter(|&n| n > 0) else {
            return Err(LoweringError::native(
                "self attack trigger attacker_count must be a positive integer",
            ));
        };
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers {
                    minimum: minimum as u32,
                },
            },
            false,
            None,
            intervening,
        )
        .map(Some);
    }

    if intervening.is_some() {
        if rest.len() == 1 && has_src {
            return build_subscription(
                SourceRoster::Battlefield,
                Timing::Attack {
                    subject: AttackSubject::Source,
                },
                false,
                None,
                intervening,
            )
            .map(Some);
        }
        return Ok(None);
    }

    if rest.len() == 1 && json_exact_eq(rest[0], &ctrl_clause) {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    let alone_ok = rest.len() == 2
        && rest.iter().any(|c| json_exact_eq(c, &ctrl_clause))
        && rest.iter().any(|c| is_truthy_atom(c, "attacking_alone", true));
    if alone_ok {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::ControlledAlone,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    Ok(None)
}

fn lower_discard_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "card.discarded" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);

    // Simple Timing::Discard path (supports optional OncePerTurnLiveIncarnation limit).
    let mut simple_player: Option<PlayerRelation> = None;
    let mut is_simple = true;
    for clause in &clauses {
        if simple_player.is_none()
            && let Some(rel) = parse_player_relation(clause, "previous_controller")
                .or_else(|| parse_player_relation(clause, "player"))
        {
            simple_player = Some(rel);
        } else {
            is_simple = false;
            break;
        }
    }
    if is_simple {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Discard {
                player: simple_player.unwrap_or(PlayerRelation::Any),
            },
            false,
            limit,
            None,
        )
        .map(Some);
    }

    // Filtered card.discarded path -> TriggerEvent::CardDiscarded { player, predicate }.
    if raw_limit.is_some() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["previous_controller", "player"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Hand, Zone::Graveyard], None);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if acc.subject == Some(SubjectRelation::Source) || acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let player = match acc.predicate.controller {
        ControllerRelation::Any => PlayerRelation::Any,
        ControllerRelation::ContextController => PlayerRelation::Controller,
        ControllerRelation::Opponent => PlayerRelation::Opponent,
    };
    // Avoid duplicating controller check on predicate when already carried by `player`.
    acc.predicate.controller = ControllerRelation::Any;
    let event = TriggerEvent::CardDiscarded {
        player,
        predicate: Some(acc.predicate),
    };
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(AbilityKind::Triggered { event }))
}

fn lower_life_subscription(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }

    if ability.event == "life.first_gain" {
        if raw_limit.is_some() {
            return Ok(None);
        }
        let mut recipient: Option<PlayerRelation> = None;
        for clause in clauses {
            if recipient.is_none()
                && let Some(rel) = parse_player_relation(clause, "player")
            {
                recipient = Some(rel);
            } else {
                return Ok(None);
            }
        }
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Life {
                recipient: recipient.unwrap_or(PlayerRelation::Controller),
                direction: LifeDirection::Gain,
            },
            false,
            Some(UsageLimit::OncePerTurnLiveIncarnation),
            None,
        )
        .map(Some);
    }

    let fixed_dir = match ability.event.as_str() {
        "life.gained" => Some(LifeDirection::Gain),
        "life.lost" => Some(LifeDirection::Loss),
        "life.change" => None,
        _ => return Ok(None),
    };

    let mut recipient: Option<PlayerRelation> = None;
    let mut direction = fixed_dir;
    let mut minimum: Option<u32> = None;
    for clause in clauses {
        if recipient.is_none()
            && let Some(rel) = parse_player_relation(clause, "player")
        {
            recipient = Some(rel);
        } else if direction.is_none()
            && let Some(val) = is_atom(clause, "direction", "eq")
        {
            direction = match val.as_str() {
                Some("gain") => Some(LifeDirection::Gain),
                Some("loss") => Some(LifeDirection::Loss),
                _ => return Ok(None),
            };
        } else if minimum.is_none()
            && let Some(val) = is_atom(clause, "amount", "gte")
            && let Some(raw) = exact_nonneg_i32_value(val).filter(|&n| n > 0)
        {
            minimum = Some(raw as u32);
        } else {
            return Ok(None);
        }
    }
    let Some(direction) = direction else {
        return Ok(None);
    };
    let recipient = recipient.unwrap_or(PlayerRelation::Any);
    if let Some(min) = minimum {
        if raw_limit.is_some() {
            return Ok(None);
        }
        let event = match direction {
            LifeDirection::Gain => TriggerEvent::LifeGained {
                recipient,
                minimum: Some(min),
            },
            LifeDirection::Loss => TriggerEvent::LifeLost {
                recipient,
                minimum: Some(min),
            },
        };
        return Ok(Some(AbilityKind::Triggered { event }));
    }
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Life {
            recipient,
            direction,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_counter_placed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !matches!(ability.event.as_str(), "counter.placed" | "counter.added")
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    let mut counter: Option<String> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "counter_name", "eq")
            .or_else(|| is_atom(clause, "counter", "eq"))
        {
            if counter.is_some() {
                return Ok(None);
            }
            let Some(name) = val.as_str().and_then(parse_normalized_counter_name) else {
                return Err(LoweringError::native(
                    "counter_placed trigger counter name must be normalized lowercase ASCII",
                ));
            };
            counter = Some(name);
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::Other {
        acc.predicate.exclude_source = false;
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::CounterPlaced {
            subject,
            predicate: acc.predicate,
            counter,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_attachment_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let change = match ability.event.as_str() {
        "attachment.changed" => AttachmentChangeKind::Any,
        "attachment.attach" => AttachmentChangeKind::Attached,
        "attachment.unattach" | "attachment.unattached" => AttachmentChangeKind::Unattached,
        _ => return Ok(None),
    };
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    let mut target_kind: Option<AttachmentTargetKind> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "target_kind", "eq") {
            if target_kind.is_some() {
                return Ok(None);
            }
            target_kind = match val.as_str() {
                Some("permanent") => Some(AttachmentTargetKind::Permanent),
                Some("player") => Some(AttachmentTargetKind::Player),
                _ => return Ok(None),
            };
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if change == AttachmentChangeKind::Any {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        if subject == SubjectRelation::Other {
            acc.predicate.exclude_source = false;
        }
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::AttachmentChanged {
                subject,
                predicate: acc.predicate,
                target_kind: target_kind.unwrap_or(AttachmentTargetKind::Any),
            },
            false,
            limit,
            None,
        )
        .map(Some);
    }
    if raw_limit.is_some() || target_kind.is_some() || subject == SubjectRelation::Source {
        return Err(LoweringError::native(format!(
            "{} trigger with source subject, target_kind, or trigger_limit requires AttachmentChangeKind on Timing::AttachmentChanged",
            ability.event
        )));
    }
    let predicate = (acc.predicate != battlefield_predicate()).then_some(acc.predicate);
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::AttachmentChanged { change, predicate },
    }))
}

fn lower_v6_event_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        return lower_v6_attack_subscription(ability);
    }
    match ability.event.as_str() {
        "spell.cast" => lower_spell_cast_subscription(schema_version, ability),
        "creature.attacks" => lower_v6_attack_subscription(ability),
        "card.discarded" => lower_discard_subscription(schema_version, ability),
        "life.gained" | "life.lost" | "life.change" | "life.first_gain" => {
            lower_life_subscription(ability)
        }
        "counter.placed" | "counter.added" => {
            lower_counter_placed_subscription(schema_version, ability)
        }
        "attachment.changed" | "attachment.attach" | "attachment.unattach"
        | "attachment.unattached" => lower_attachment_subscription(schema_version, ability),
        _ => Ok(None),
    }
}

fn lower_legacy_life_or_damage(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        false,
        false,
    ) {
        return Ok(None);
    }
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    match ability.event.as_str() {
        "life.change" => {
            let mut recipient: Option<PlayerRelation> = None;
            let mut direction: Option<LifeDirection> = None;
            for clause in clauses {
                if recipient.is_none()
                    && let Some(rel) = parse_player_relation(clause, "player")
                {
                    recipient = Some(rel);
                } else if direction.is_none()
                    && let Some(val) = is_atom(clause, "direction", "eq")
                {
                    direction = match val.as_str() {
                        Some("gain") => Some(LifeDirection::Gain),
                        Some("loss") => Some(LifeDirection::Loss),
                        _ => return Ok(None),
                    };
                } else {
                    return Ok(None);
                }
            }
            let Some(direction) = direction else {
                return Ok(None);
            };
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::LifeChanged {
                    recipient: recipient.unwrap_or(PlayerRelation::Any),
                    direction,
                },
            }))
        }
        "damage.dealt" => {
            let mut saw_player = false;
            let mut recipient: Option<PlayerRelation> = None;
            let mut combat: Option<bool> = None;
            for clause in clauses {
                if !saw_player
                    && json_exact_eq(
                        clause,
                        &json!({"field": "target_kind", "op": "eq", "value": "player"}),
                    )
                {
                    saw_player = true;
                } else if recipient.is_none()
                    && let Some(rel) = parse_player_relation(clause, "target")
                {
                    recipient = Some(rel);
                } else if combat.is_none()
                    && let Some(flag) = parse_bool_flag(clause, "combat")
                {
                    combat = Some(flag);
                } else {
                    return Ok(None);
                }
            }
            if !saw_player {
                return Ok(None);
            }
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::DamageDealt {
                    recipient: recipient.unwrap_or(PlayerRelation::Any),
                    combat,
                },
            }))
        }
        _ => Ok(None),
    }
}

// ---------------------------------------------------------------------------
// combat_trigger_extensions.py (consolidated)
// ---------------------------------------------------------------------------

fn classify_self_block(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let condition = condition_opt(ability)?;
    if !json_exact_eq(condition, &source_object_clause()) {
        return None;
    }
    Some(Timing::Block {
        subject: BlockSubject::Source,
    })
}

fn classify_damage_recipient(rest: &[&Value]) -> Option<(DamageRecipientKind, bool)> {
    let target_player = json!({"field": "target_kind", "op": "eq", "value": "player"});
    let target_opponent = json!({"field": "target", "op": "ne", "value": "$source.controller"});
    let target_permanent = json!({"field": "target_kind", "op": "eq", "value": "permanent"});
    let target_types_creature =
        json!({"field": "target_types", "op": "contains_any", "value": ["creature"]});
    let target_types_pw =
        json!({"field": "target_types", "op": "contains_any", "value": ["planeswalker"]});
    let target_types_battle =
        json!({"field": "target_types", "op": "contains_any", "value": ["battle"]});
    let target_creature = json!({"all": [target_permanent.clone(), target_types_creature.clone()]});
    let target_pw = json!({"all": [target_permanent.clone(), target_types_pw.clone()]});
    let target_battle = json!({"all": [target_permanent.clone(), target_types_battle.clone()]});
    let target_player_or_pw = json!({"any": [target_player.clone(), target_pw.clone()]});
    let target_player_or_pw_or_battle_flat =
        json!({"any": [target_player.clone(), target_pw.clone(), target_battle.clone()]});
    let target_player_or_pw_or_battle_grouped = json!({"any": [
        target_player.clone(),
        {"all": [
            target_permanent.clone(),
            {"field": "target_types", "op": "contains_any", "value": ["planeswalker", "battle"]},
        ]},
    ]});

    if rest.is_empty() {
        return Some((DamageRecipientKind::Any, false));
    }
    if rest.len() == 1 {
        let term = rest[0];
        if json_exact_eq(term, &target_player) {
            return Some((DamageRecipientKind::Player, false));
        }
        if json_exact_eq(term, &target_creature) {
            return Some((DamageRecipientKind::Creature, false));
        }
        if json_exact_eq(term, &target_pw) {
            return Some((DamageRecipientKind::Planeswalker, false));
        }
        if json_exact_eq(term, &target_battle) {
            return Some((DamageRecipientKind::Battle, false));
        }
        if json_exact_eq(term, &target_player_or_pw) {
            return Some((DamageRecipientKind::PlayerOrPlaneswalker, false));
        }
        if json_exact_eq(term, &target_player_or_pw_or_battle_flat)
            || json_exact_eq(term, &target_player_or_pw_or_battle_grouped)
        {
            return Some((DamageRecipientKind::PlayerOrPlaneswalkerOrBattle, false));
        }
        return None;
    }
    if all_exact(rest, &[target_player, target_opponent]) {
        return Some((DamageRecipientKind::Player, true));
    }
    if all_exact(rest, &[target_permanent.clone(), target_types_creature]) {
        return Some((DamageRecipientKind::Creature, false));
    }
    if all_exact(rest, &[target_permanent.clone(), target_types_pw]) {
        return Some((DamageRecipientKind::Planeswalker, false));
    }
    if all_exact(rest, &[target_permanent, target_types_battle]) {
        return Some((DamageRecipientKind::Battle, false));
    }
    None
}

fn classify_self_damage_timing(ability: &AbilityIR, has_limit: bool) -> Option<Timing> {
    let is_self_event = ability.event == "damage.dealt.self";
    if (!is_self_event && ability.event != "damage.dealt")
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return None;
    }
    let condition = condition_opt(ability);
    let terms = conjuncts(condition);
    if condition.is_some() && terms.is_empty() {
        return None;
    }

    let combat_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| parse_bool_flag(term, "combat").map(|_| i))
        .collect();
    if combat_indices.len() > 1 {
        return None;
    }
    let combat = combat_indices
        .first()
        .and_then(|&i| parse_bool_flag(terms[i], "combat"));

    let self_ref = json!({"field": "source", "op": "eq", "value": "$source.ref"});
    let self_incarnation =
        json!({"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"});
    let self_card = source_object_clause();
    let mut saw_ref = false;
    let mut saw_incarnation = false;
    let mut saw_card = false;
    let mut source_indices = Vec::new();
    for (i, term) in terms.iter().enumerate() {
        if combat_indices.contains(&i) {
            continue;
        }
        if json_exact_eq(term, &self_ref) {
            if saw_ref {
                return None;
            }
            saw_ref = true;
            source_indices.push(i);
        } else if json_exact_eq(term, &self_incarnation) {
            if saw_incarnation {
                return None;
            }
            saw_incarnation = true;
            source_indices.push(i);
        } else if json_exact_eq(term, &self_card) {
            if saw_card {
                return None;
            }
            saw_card = true;
            source_indices.push(i);
        }
    }
    if is_self_event {
        if source_indices.len() > 2 {
            return None;
        }
    } else if source_indices.is_empty() || (saw_card && (saw_ref || saw_incarnation)) {
        return None;
    }

    let rest: Vec<&Value> = terms
        .into_iter()
        .enumerate()
        .filter_map(|(i, term)| {
            (!combat_indices.contains(&i) && !source_indices.contains(&i)).then_some(term)
        })
        .collect();

    let (recipient, opponents_only) = classify_damage_recipient(&rest)?;
    if combat == Some(true) && !has_limit {
        match (recipient, opponents_only) {
            (DamageRecipientKind::Player, opp) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::Player,
                    opponents_only: opp,
                });
            }
            (DamageRecipientKind::PlayerOrPlaneswalker, false) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalker,
                    opponents_only: false,
                });
            }
            (DamageRecipientKind::PlayerOrPlaneswalkerOrBattle, false) => {
                return Some(Timing::SelfCombatDamage {
                    recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle,
                    opponents_only: false,
                });
            }
            _ => {}
        }
    }
    Some(Timing::SelfDamageDealt {
        recipient,
        combat,
        opponents_only,
    })
}

fn classify_damage_dealt_to_self(ability: &AbilityIR) -> Option<Timing> {
    if ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let is_received = ability.event == "damage.received";
    let is_combat_received = ability.event == "combat.damage.received";
    let is_generic = ability.event == "damage.dealt";
    if !is_received && !is_combat_received && !is_generic {
        return None;
    }
    let condition = condition_opt(ability);
    let terms = conjuncts(condition);
    if condition.is_some() && terms.is_empty() {
        return None;
    }
    let target_self = json!({"field": "target", "op": "eq", "value": "$source.ref"});
    let mut saw_target = false;
    let mut combat: Option<bool> = is_combat_received.then_some(true);
    for term in terms {
        if !saw_target && json_exact_eq(term, &target_self) {
            saw_target = true;
        } else if let Some(flag) = parse_bool_flag(term, "combat") {
            if is_combat_received && !flag {
                return None;
            }
            if !is_combat_received && combat.is_some() {
                return None;
            }
            combat = Some(flag);
        } else {
            return None;
        }
    }
    if is_generic && !saw_target {
        return None;
    }
    Some(Timing::DamageDealtToSelf { combat })
}

fn classify_controlled_combat_damage_to_player(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "damage.dealt" || !ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let terms = conjuncts(condition_opt(ability));
    if terms.len() != 5 && terms.len() != 6 {
        return None;
    }
    let expected = [
        json!({"field": "source_controller", "op": "eq", "value": "$source.controller"}),
        json!({"field": "source_zone", "op": "eq", "value": "battlefield"}),
        json!({"field": "target_kind", "op": "eq", "value": "player"}),
        json!({"field": "combat", "op": "truthy", "value": true}),
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]}),
    ];
    if terms.len() == 5 {
        return all_exact(&terms, &expected).then_some(Timing::ControlledCombatDamageToPlayer {
            excluded_subtype: None,
        });
    }

    let negated_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| {
            term.as_object()
                .is_some_and(|map| map.len() == 1 && map.contains_key("not"))
                .then_some(i)
        })
        .collect();
    if negated_indices.len() != 1 {
        return None;
    }
    let neg_idx = negated_indices[0];
    let rest: Vec<&Value> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| (i != neg_idx).then_some(*term))
        .collect();
    if !all_exact(&rest, &expected) {
        return None;
    }
    let inner = terms[neg_idx].get("not")?;
    let values = is_atom(inner, "source_subtypes", "contains_any")?.as_array()?;
    if values.len() != 1 {
        return None;
    }
    let subtype = values[0].as_str()?;
    if !(1..=64).contains(&subtype.len())
        || !subtype
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
    {
        return None;
    }
    Some(Timing::ControlledCombatDamageToPlayer {
        excluded_subtype: Some(subtype.to_string()),
    })
}

fn lower_combat_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        true,
        true,
        false,
        false,
    ) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let has_limit = raw_limit.is_some();
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_self_block(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if schema_version < 6 {
        return Ok(None);
    }
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    let equipped_blocked = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    if !has_limit
        && !has_targets
        && ability.event == "creature.becomes_blocked_by"
        && !aggregate
        && condition_opt(ability).is_some_and(|c| json_exact_eq(c, &equipped_blocked))
    {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::EquippedBlockedByCreature,
            false,
            None,
            None,
        )
        .map(Some);
    }
    if let Some(timing) = classify_self_damage_timing(ability, has_limit) {
        let limit = match timing {
            Timing::SelfCombatDamage { .. } => {
                if has_limit {
                    return Ok(None);
                }
                None
            }
            _ => match parse_live_limit(raw_limit) {
                Some(limit) => limit,
                None => return Ok(None),
            },
        };
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, None).map(Some);
    }
    if let Some(timing) = classify_damage_dealt_to_self(ability) {
        let Some(limit) = parse_live_limit(raw_limit) else {
            return Ok(None);
        };
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, None).map(Some);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_controlled_combat_damage_to_player(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, true, None, None).map(Some);
    }
    Ok(None)
}

// ---------------------------------------------------------------------------
// V5 multi-event and fixed timing envelopes
// ---------------------------------------------------------------------------

fn multi_event_timing(event: &str, condition: &Value) -> Option<(u8, Timing)> {
    let source_obj = source_object_clause();
    let owned_cmd_enter = json!({"field": "owned_commander_entered", "op": "truthy", "value": true});
    let owned_cmd_attack =
        json!({"field": "owned_commander_declared_attack", "op": "truthy", "value": true});
    match event {
        "permanent.enter" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    0,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else if json_exact_eq(condition, &owned_cmd_enter) {
                Some((
                    0,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::OwnedCommander,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                None
            }
        }
        "creature.dies" if json_exact_eq(condition, &source_obj) => Some((
            1,
            Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
        )),
        "permanent.leave" if json_exact_eq(condition, &source_obj) => Some((
            1,
            Timing::Zone {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Source,
                predicate: battlefield_predicate(),
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
        )),
        "creature.attacks" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                ))
            } else if json_exact_eq(condition, &owned_cmd_attack) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::OwnedCommander,
                    },
                ))
            } else {
                None
            }
        }
        "creature.blocks" if json_exact_eq(condition, &source_obj) => Some((
            3,
            Timing::Block {
                subject: BlockSubject::Source,
            },
        )),
        _ => None,
    }
}

fn lower_v5_multi_event(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    let Some(map) = condition_opt(ability).and_then(Value::as_object) else {
        return Ok(None);
    };
    if !has_exact_keys(map, &["event_subscriptions"]) {
        return Ok(None);
    }
    let Some(entries) = map.get("event_subscriptions").and_then(Value::as_array) else {
        return Ok(None);
    };
    if entries.len() < 2
        || !ability.has_coverage(COVERAGE_MULTI_EVENT)
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    let mut subscriptions = Vec::with_capacity(entries.len());
    let mut stages = BTreeSet::new();
    for entry in entries {
        let Some(entry_map) = entry.as_object() else {
            return Ok(None);
        };
        if !has_exact_keys(entry_map, &["event", "condition"]) {
            return Ok(None);
        }
        let Some(event) = entry_map["event"].as_str() else {
            return Ok(None);
        };
        let Some((stage, timing)) = multi_event_timing(event, &entry_map["condition"]) else {
            return Ok(None);
        };
        if !stages.insert(stage) {
            return Ok(None);
        }
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        subscription
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        subscriptions.push(subscription);
    }
    let trigger = TriggerEvent::Subscriptions(subscriptions);
    if !trigger.is_closed() {
        return Err(LoweringError::native(
            "multi-event subscription failed closed validation",
        ));
    }
    Ok(Some(AbilityKind::Triggered { event: trigger }))
}

fn lower_v5_timing(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield" || non_null_opt(&ability.trigger_limit).is_some() {
        return Ok(None);
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if !has_targets
        && let Some(multi) = lower_v5_multi_event(ability)?
    {
        return Ok(Some(multi));
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    match ability.event.as_str() {
        "permanent.enter.self" => {
            let kicked = json!({"field": "cast_option", "op": "eq", "value": "kicked"});
            if json_exact_eq(condition, &kicked) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::KickedEntry,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
            if has_targets {
                return Ok(None);
            }
            let expected_land_fact = json!({
                "amount": 1,
                "counter_name": null,
                "fact": "opponent_has_greater_metric",
                "fact_parameter": "land_count",
                "kind": "public_fact_at_least",
                "predicate": null,
                "quantity": null,
                "schema_version": 4,
            });
            if let Some(raw) = fixed_public_condition(condition, PUBLIC_FACT_CONDITION_KEYS)
                && json_exact_eq(&Value::Object(raw.clone()), &expected_land_fact)
            {
                let timing = Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: battlefield_predicate(),
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                };
                return build_subscription(
                    SourceRoster::Battlefield,
                    timing,
                    false,
                    None,
                    Some(InterveningCondition::OpponentHasMoreLands),
                )
                .map(Some);
            }
        }
        _ if has_targets => return Ok(None),
        "creature.attacks" => {
            let equipped_attack = json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card",
            });
            if json_exact_eq(condition, &equipped_attack) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::Attack {
                        subject: AttackSubject::EquippedCreature,
                    },
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        "damage.dealt" => {
            let expected = [
                json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"}),
                json!({"field": "target_kind", "op": "eq", "value": "player"}),
                json!({"field": "combat", "op": "truthy", "value": true}),
            ];
            if all_exact(&conjuncts(Some(condition)), &expected) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::EquippedCombatDamageToPlayer,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        "step.begin" => {
            let echo = json!({"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "source_echo_control_condition", "op": "truthy"},
            ]});
            if json_exact_eq(condition, &echo) {
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::Echo,
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        _ => {}
    }
    Ok(None)
}

// ---------------------------------------------------------------------------
// V3+ zone, step, and draw subscriptions
// ---------------------------------------------------------------------------

fn parse_zone_limit(transition: ZoneTiming, raw: Option<&Value>) -> Option<Option<UsageLimit>> {
    let Some(raw) = raw else {
        return Some(None);
    };
    let map = raw.as_object()?;
    let version = map.get("schema_version").and_then(exact_i32_value)?;
    if transition == ZoneTiming::Enter
        && version == 1
        && json_exact_eq(raw, &json!({"kind": "once_per_turn", "schema_version": 1}))
    {
        Some(Some(UsageLimit::OncePerTurnLiveIncarnation))
    } else if matches!(transition, ZoneTiming::Dies | ZoneTiming::Leave)
        && version == 2
        && json_exact_eq(
            raw,
            &json!({
                "kind": "once_per_turn",
                "schema_version": 2,
                "source_scope": "event_incarnation",
            }),
        )
    {
        Some(Some(UsageLimit::OncePerTurnEventIncarnation))
    } else {
        None
    }
}

fn lower_zone_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield" || ability.has_coverage(COVERAGE_INTERVENING) {
        return Ok(None);
    }
    let Some(&(_, transition, fixed_subject, required_type)) = ZONE_EVENTS
        .iter()
        .find(|&&(event, _, _, _)| event == ability.event)
    else {
        return Ok(None);
    };
    let condition = condition_opt(ability);
    if fixed_subject.is_some() && condition.is_some() {
        return Ok(None);
    }
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }

    let is_departure = matches!(transition, ZoneTiming::Dies | ZoneTiming::Leave);
    let fields = PredicateFields {
        controller_fields: if is_departure {
            &["controller", "previous_controller"]
        } else {
            &["controller"]
        },
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: is_departure,
        zone_mode: Some(transition),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], fixed_subject);
    if let Some(card_type) = required_type {
        acc.predicate.types_all.push(card_type);
    }
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    let Some(limit) = parse_zone_limit(transition, non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };

    let timing = Timing::Zone {
        transition,
        subject: acc.subject.unwrap_or(SubjectRelation::Any),
        predicate: acc.predicate,
        token: acc.token,
        mana_value_at_most: acc.mana_value_at_most,
        equipped: None,
    };
    build_subscription(
        SourceRoster::Battlefield,
        timing,
        ability.has_coverage(COVERAGE_BATCH),
        limit,
        None,
    )
    .map(Some)
}

fn parse_step_name(name: &str) -> Option<Step> {
    STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn parse_phase_step_name(name: &str) -> Option<Step> {
    PHASE_STEP_NAMES
        .iter()
        .find_map(|&(key, step)| (key == name).then_some(step))
}

fn step_relation_clauses(clauses: &[&Value]) -> Option<(StepPlayer, Step)> {
    if clauses.is_empty() || clauses.len() > 3 {
        return None;
    }
    let mut direct_step: Option<Step> = None;
    let mut saw_main = false;
    let mut phase_step: Option<Step> = None;
    let mut relation: Option<StepPlayer> = None;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "step", "eq")
            && let Some(step_name) = val.as_str()
        {
            if direct_step.is_some() || saw_main {
                return None;
            }
            if step_name == "main" {
                saw_main = true;
            } else {
                direct_step = Some(parse_step_name(step_name)?);
            }
        } else if let Some(val) = is_atom(clause, "phase", "eq")
            && let Some(phase_name) = val.as_str()
        {
            if phase_step.is_some() {
                return None;
            }
            phase_step = Some(parse_phase_step_name(phase_name)?);
        } else if relation.is_none() {
            if let Some(val) = is_atom(clause, "player", "eq") {
                match val.as_str() {
                    Some("$source.owner") => relation = Some(StepPlayer::Owner),
                    Some("$source.controller") => {
                        relation = Some(StepPlayer::Controller(PlayerRelation::Controller));
                    }
                    _ => return None,
                }
            } else if let Some(val) = is_atom(clause, "player", "ne")
                && val.as_str() == Some("$source.controller")
            {
                relation = Some(StepPlayer::Controller(PlayerRelation::Opponent));
            } else {
                return None;
            }
        } else {
            return None;
        }
    }
    let step = match (direct_step, saw_main, phase_step) {
        (Some(step), false, None) => step,
        (None, true, Some(step)) => step,
        _ => return None,
    };
    Some((
        relation.unwrap_or(StepPlayer::Controller(PlayerRelation::Any)),
        step,
    ))
}

fn step_relation(condition: Option<&Value>) -> Option<(StepPlayer, Step)> {
    let clauses = conjuncts(condition);
    step_relation_clauses(&clauses)
}

fn intervening_step(
    schema_version: u16,
    condition: Option<&Value>,
) -> LoweringResult<Option<((StepPlayer, Step), InterveningCondition)>> {
    let clauses = conjuncts(condition);
    if clauses.len() < 2 {
        return Ok(None);
    }
    let semantic_indices: Vec<usize> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, clause)| {
            (clause.get("field").and_then(Value::as_str) == Some("fixed_public_state_condition"))
                .then_some(i)
        })
        .collect();
    if semantic_indices.len() != 1 {
        return Ok(None);
    }
    let semantic_idx = semantic_indices[0];
    let step_clauses: Vec<&Value> = clauses
        .iter()
        .enumerate()
        .filter_map(|(i, clause)| (i != semantic_idx).then_some(*clause))
        .collect();
    if schema_version >= 6
        && let Some(raw_counter) = fixed_source_counter_condition(clauses[semantic_idx])
    {
        let Some(stage) = step_relation_clauses(&step_clauses) else {
            return Ok(None);
        };
        let guard = parse_source_counter_intervening(raw_counter).ok_or_else(|| {
            LoweringError::native(
                "unsupported source_counter intervening condition on step.begin",
            )
        })?;
        return Ok(Some((stage, guard)));
    }
    let Some(raw) = fixed_public_condition(clauses[semantic_idx], QUERY_CONDITION_KEYS) else {
        if let Some(raw_fact) =
            fixed_public_condition(clauses[semantic_idx], PUBLIC_FACT_CONDITION_KEYS)
            && let Some(kind) = raw_fact.get("kind").and_then(Value::as_str)
            && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind)
        {
            return Err(LoweringError::native(format!(
                "upkeep intervening condition `{kind}` requires a new events::InterveningCondition variant"
            )));
        }
        return Ok(None);
    };
    let Some(stage) = step_relation_clauses(&step_clauses) else {
        return Ok(None);
    };
    let kind = raw.get("kind").and_then(Value::as_str);
    if let Some(kind_name) = kind
        && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind_name)
    {
        return Err(LoweringError::native(format!(
            "upkeep intervening condition `{kind_name}` requires a new events::InterveningCondition variant"
        )));
    }
    if matches!(kind, Some("query_count_at_most" | "query_count_at_least"))
        && exact_i32_value(&raw["schema_version"]) == Some(2)
        && raw["predicate"].is_null()
        && let Some(bound) = exact_nonneg_i32_value(&raw["amount"])
    {
        let quantity = lower_public_query(&raw["quantity"], schema_version)?;
        if quantity.domain == QueryDomain::Battlefield {
            let guard = if kind == Some("query_count_at_most") {
                InterveningCondition::BattlefieldCountAtMost {
                    quantity,
                    maximum: bound,
                }
            } else {
                InterveningCondition::BattlefieldCountAtLeast {
                    quantity,
                    minimum: bound,
                }
            };
            return Ok(Some((stage, guard)));
        }
        return Ok(None);
    }
    let guard = lower_creature_power_exists(raw, schema_version, false)?;
    Ok(guard.map(|g| (stage, g)))
}

fn lower_step_or_draw_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(source) = source_roster(&ability.active_zone) else {
        return Ok(None);
    };
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let Some(limit) = parse_live_limit(raw_limit) else {
        return Ok(None);
    };
    if source == SourceRoster::Graveyard && limit.is_some() {
        return Ok(None);
    }
    let condition = condition_opt(ability);

    if ability.event == "step.begin" {
        let (stage, intervening) = match step_relation(condition) {
            Some(stage) => (stage, None),
            None => match intervening_step(schema_version, condition)? {
                Some((stage, guard)) => (stage, Some(guard)),
                None => return Ok(None),
            },
        };
        let (player, step) = stage;
        if source == SourceRoster::Graveyard
            && (!matches!(player, StepPlayer::Owner) || step != Step::Upkeep)
        {
            return Ok(None);
        }
        return build_subscription(
            source,
            Timing::Step { step, player },
            false,
            limit,
            intervening,
        )
        .map(Some);
    }

    if !matches!(ability.event.as_str(), "card.drawn" | "card.second_draw")
        || source != SourceRoster::Battlefield
    {
        return Ok(None);
    }
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let mut player: Option<PlayerRelation> = None;
    let mut ordinal: Option<u32> = (ability.event == "card.second_draw").then_some(2);
    let mut saw_ordinal = false;
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "player") {
            if player.is_some() {
                return Ok(None);
            }
            player = Some(rel);
        } else if let Some(val) = is_atom(clause, "draw_ordinal", "eq") {
            if saw_ordinal {
                return Ok(None);
            }
            let Some(raw) = exact_nonneg_i32_value(val).filter(|&n| n > 0) else {
                return Ok(None);
            };
            let parsed = raw as u32;
            if let Some(existing) = ordinal
                && existing != parsed
            {
                return Ok(None);
            }
            ordinal = Some(parsed);
            saw_ordinal = true;
        } else {
            return Ok(None);
        }
    }
    build_subscription(
        source,
        Timing::Draw {
            player: player.unwrap_or(PlayerRelation::Any),
            ordinal,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

// ---------------------------------------------------------------------------
// Base / legacy triggered event shapes
// ---------------------------------------------------------------------------

fn lower_spell_cast_predicate(
    schema_version: u16,
    condition: Option<&Value>,
) -> Option<ObjectPredicate> {
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return None;
    }
    let fields = PredicateFields {
        controller_fields: &["controller"],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Stack], None);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return None;
        }
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

fn lower_legacy_trigger(
    schema_version: u16,
    extended: bool,
    allow_modal: bool,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield"
        || (non_null_opt(&ability.target_schema).is_some()
            && !allow_modal
            && !matches!(
                ability.event.as_str(),
                "permanent.enter.self" | "creature.attacks" | "spell.cast" | "land.enter"
            ))
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Ok(None);
    }

    let condition = condition_opt(ability);
    if ability.event == "permanent.enter.self"
        && (condition.is_none()
            || condition.is_some_and(|c| json_exact_eq(c, &source_object_clause())))
    {
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        }));
    }
    if ability.event == "creature.attacks"
        && condition.is_some_and(|c| json_exact_eq(c, &source_object_clause()))
    {
        return Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        }));
    }

    if ability.event == "creature.attacks"
        && conjuncts(condition)
            .iter()
            .any(|c| is_atom(c, "attacker_count", "gte").is_some())
    {
        return Err(LoweringError::native(
            "battalion attacker_count trigger requires a new events::Timing variant",
        ));
    }

    match ability.event.as_str() {
        "land.enter" => {
            let clauses = conjuncts(condition);
            if condition.is_some() && clauses.is_empty() {
                return Ok(None);
            }
            let fields = PredicateFields {
                controller_fields: &["controller"],
                types: "types",
                subtypes: "subtypes",
                colors: "colors",
                keywords: "keywords",
                supertypes: "supertypes",
                power: "power",
                token: "token",
                mana_value: None,
                card_subject: false,
                from_battlefield_noop: false,
                zone_mode: None,
            };
            let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
            acc.predicate.types_all.push(CardType::Land);
            for clause in clauses {
                if !acc.apply_clause(clause, &fields, schema_version) {
                    return Ok(None);
                }
            }
            if acc.predicate.validate().is_err() {
                return Ok(None);
            }
            Ok(Some(AbilityKind::Triggered {
                event: TriggerEvent::EnteredBattlefield {
                    predicate: acc.predicate,
                },
            }))
        }
        "spell.cast" => Ok(lower_spell_cast_predicate(schema_version, condition)
            .map(|predicate| AbilityKind::Triggered {
                event: TriggerEvent::SpellCast { predicate },
            })),
        "creature.attacks" => {
            let Some(clauses) = controller_conjuncts(condition) else {
                // Allow opponent / any controller with qualified attacker characteristics.
                let all_clauses = conjuncts(condition);
                return Ok(lower_attack_predicate(&all_clauses, schema_version).map(|predicate| {
                    AbilityKind::Triggered {
                        event: TriggerEvent::Attacked { predicate },
                    }
                }));
            };
            if extended && clauses.is_empty() {
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::Attacked {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                }));
            }
            let all_clauses = conjuncts(condition);
            Ok(lower_attack_predicate(&all_clauses, schema_version).map(|predicate| {
                AbilityKind::Triggered {
                    event: TriggerEvent::Attacked { predicate },
                }
            }))
        }
        _ => Ok(None),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};

    fn make_ability(
        event: &str,
        active_zone: &str,
        event_condition: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: "front:n1".to_string(),
            ability_id: "n1".to_string(),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            trust_level: "trusted".to_string(),
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            effects: vec![json!({"op": "draw", "player": "$controller", "count": 1, "private": true})],
            event_condition,
            ..AbilityIR::default()
        }
    }

    fn run_lower(schema_version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
        let record = CardRecord::default();
        let program = CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        lower_trigger(&ctx, ability)
    }

    #[test]
    fn spell_cast_covers_prowess_caster_relations_and_predicates() {
        let prowess = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = run_lower(4, &prowess).unwrap().expect("prowess lowers on v4");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        types_none: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(3, &prowess).unwrap().is_none());

        let opponent_compound = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                    {"field": "colors", "op": "contains_any", "value": ["U"]},
                    {"field": "mana_value", "op": "lte", "value": 3},
                ]
            })),
            &[],
        );
        let lowered = run_lower(6, &opponent_compound)
            .unwrap()
            .expect("opponent compound spell cast lowers");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::Opponent,
                        types_any: vec![CardType::Instant, CardType::Sorcery],
                        colors_all: vec![ManaColor::Blue],
                        mana_value: Some(ManaValueFilter::AtMost(3)),
                        ..ObjectPredicate::default()
                    },
                },
            }
        );

        let any_permanent_v6 = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "field": "types",
                "op": "contains_any",
                "value": ["artifact", "battle", "creature", "enchantment", "planeswalker"],
            })),
            &[],
        );
        assert!(run_lower(6, &any_permanent_v6).unwrap().is_some());
        assert!(run_lower(5, &any_permanent_v6).unwrap().is_none());

        let multi_color_any = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "colors", "op": "contains_any", "value": ["W", "U"]})),
            &[],
        );
        assert!(run_lower(6, &multi_color_any).unwrap().is_none());

        let colorless = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "colors", "op": "falsy", "value": true})),
            &[],
        );
        assert_eq!(
            run_lower(6, &colorless).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        colorless: Some(true),
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(5, &colorless).unwrap().is_none());

        let colorless_int = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "colors", "op": "falsy", "value": 1})),
            &[],
        );
        assert!(run_lower(6, &colorless_int).unwrap().is_none());

        let multicolored = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "colors", "op": "count_gte", "value": 2},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &multicolored).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        minimum_color_count: Some(2),
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(5, &multicolored).unwrap().is_none());

        let bad_min_colors = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "colors", "op": "count_gte", "value": 6})),
            &[],
        );
        assert!(run_lower(6, &bad_min_colors).unwrap().is_none());

        let self_cast_with_controller = make_ability(
            "spell.cast",
            "stack",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &self_cast_with_controller).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfSpellCast,
            }
        );
        assert!(run_lower(5, &self_cast_with_controller).is_err());

        let self_cast_extra_clause = make_ability(
            "spell.cast",
            "stack",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "kicked", "op": "truthy", "value": true},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &self_cast_extra_clause).is_err());

        let self_cast = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
            &[],
        );
        assert_eq!(
            run_lower(6, &self_cast).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfSpellCast,
            }
        );
        assert!(run_lower(5, &self_cast).is_err());
    }

    #[test]
    fn step_triggers_cover_main_phase_graveyard_echo_and_reject_unsupported_win() {
        let first_main = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "main"},
                    {"field": "phase", "op": "eq", "value": "precombat_main"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &first_main).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::PrecombatMain,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let later_main = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "main"},
                    {"field": "phase", "op": "eq", "value": "postcombat_main"},
                    {"field": "later_main_phase", "op": "ne", "value": true},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &later_main).unwrap().is_none());

        let gy_owner_upkeep = make_ability(
            "step.begin",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.owner"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &gy_owner_upkeep).unwrap().is_some());

        let gy_controller_upkeep = make_ability(
            "step.begin",
            "graveyard",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &gy_controller_upkeep).unwrap().is_none());

        let echo = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {"field": "source_echo_control_condition", "op": "truthy"},
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(5, &echo).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Echo,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let life_win = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "kind": "controller_life_at_least",
                            "amount": 40,
                            "counter_name": null,
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 2,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &life_win).is_err());
    }

    #[test]
    fn attack_and_multi_event_triggers_cover_supported_and_reject_battalion() {
        let self_attack = make_ability(
            "creature.attacks",
            "battlefield",
            Some(source_object_clause()),
            &[],
        );
        assert_eq!(
            run_lower(6, &self_attack).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            }
        );

        let qualified = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacker_characteristics_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "attacker_characteristics_subtypes", "op": "contains_any", "value": ["goblin"]},
                    {"field": "attacker_characteristics_power", "op": "gte", "value": 2},
                    {"field": "attacker_characteristics_token", "op": "eq", "value": true},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(5, &qualified).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Attacked {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        subtypes_any: vec!["goblin".to_string()],
                        power: Some(PowerBound::AtLeast(2)),
                        token: Some(true),
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                },
            }
        );

        let battalion = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "attacker_count", "op": "gte", "value": 3},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &battalion).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &battalion).is_err());

        let enter_or_leave = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "permanent.leave", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_MULTI_EVENT],
        );
        let lowered = run_lower(5, &enter_or_leave)
            .unwrap()
            .expect("enter or leave lowers");
        assert!(matches!(
            lowered,
            AbilityKind::Triggered { event: TriggerEvent::Subscriptions(ref subs) } if subs.len() == 2
        ));

        let dup_stage = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "creature.dies", "condition": source_object_clause()},
                    {"event": "permanent.leave", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(5, &dup_stage).unwrap().is_none());
    }

    #[test]
    fn zone_triggers_cover_enchantment_constellation_subtype_and_departure_filters() {
        let constellation = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                ]
            })),
            &[],
        );
        let lowered = run_lower(6, &constellation).unwrap().unwrap();
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Enchantment],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let ench_enter = make_ability("enchantment.enter", "battlefield", None, &[]);
        assert!(run_lower(3, &ench_enter).unwrap().is_some());

        let dies_prev_ctrl = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["elf"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "token", "op": "falsy", "value": true},
                    {"field": "from", "op": "eq", "value": "battlefield"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &dies_prev_ctrl).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["elf".to_string()],
                            ..ObjectPredicate::default()
                        },
                        token: Some(false),
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Destination filter (`to: "exile"`) cannot be dropped.
        let to_exile = make_ability(
            "permanent.leave",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "from", "op": "eq", "value": "battlefield"},
                    {"field": "to", "op": "eq", "value": "exile"},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &to_exile).unwrap().is_none());

        // Self-or-other disjunction cannot be represented in one Timing::Zone.
        let self_or_ench = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "types", "op": "contains_any", "value": ["enchantment"]},
                    ]},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &self_or_ench).unwrap().is_none());

        // Mismatched trigger limit version must fail closed.
        let mut bad_limit = make_ability("creature.dies", "battlefield", None, &[]);
        bad_limit.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert!(run_lower(6, &bad_limit).unwrap().is_none());
    }

    #[test]
    fn self_combat_damage_and_draw_and_strict_json_typing() {
        let mut targeted_self_dmg = make_ability(
            "damage.dealt.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                ]
            })),
            &[],
        );
        targeted_self_dmg.target_schema = Some(json!({"kind": "player"}));
        assert_eq!(
            run_lower(6, &targeted_self_dmg).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let opp_self_dmg = make_ability(
            "damage.dealt.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "target", "op": "ne", "value": "$source.controller"},
                    {"field": "combat", "op": "eq", "value": true},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &opp_self_dmg).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Non-combat self damage lowers to Timing::SelfDamageDealt on V6.
        let noncombat_self_dmg = make_ability(
            "damage.dealt.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &noncombat_self_dmg).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfDamageDealt {
                        recipient: DamageRecipientKind::Player,
                        combat: None,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Strict JSON typing: integer 1 must never match boolean true.
        let int_combat = make_ability(
            "damage.dealt.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "eq", "value": 1},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &int_combat).unwrap().is_none());

        let opp_draw = make_ability(
            "card.drawn",
            "battlefield",
            Some(json!({"field": "player", "op": "ne", "value": "$source.controller"})),
            &[],
        );
        assert_eq!(
            run_lower(3, &opp_draw).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Draw {
                        player: PlayerRelation::Opponent,
                        ordinal: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let any_second_draw = make_ability(
            "card.second_draw",
            "battlefield",
            Some(json!({"field": "draw_ordinal", "op": "eq", "value": 2})),
            &[],
        );
        assert_eq!(
            run_lower(3, &any_second_draw).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Draw {
                        player: PlayerRelation::Any,
                        ordinal: Some(2),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let bad_ordinal = make_ability(
            "card.second_draw",
            "battlefield",
            Some(json!({"field": "draw_ordinal", "op": "eq", "value": 3})),
            &[],
        );
        assert!(run_lower(3, &bad_ordinal).unwrap().is_none());

        let gy_self = make_ability("permanent.graveyard.self", "battlefield", None, &[]);
        assert!(run_lower(6, &gy_self).is_err());
    }

    #[test]
    fn tap_kicked_and_equipped_blocked_subscriptions() {
        let tap_self = make_ability(
            "permanent.tap",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(4, &tap_self).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        becomes_tapped: true,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let kicked = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "cast_option", "op": "eq", "value": "kicked"})),
            &[],
        );
        assert_eq!(
            run_lower(5, &kicked).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::KickedEntry,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let eq_blocked = make_ability(
            "creature.becomes_blocked_by",
            "battlefield",
            Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card",
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &eq_blocked).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::EquippedBlockedByCreature,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let mut kicked_targeted = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "cast_option", "op": "eq", "value": "kicked"})),
            &[COVERAGE_FRAGMENT],
        );
        kicked_targeted.target_schema = Some(json!({"kind": "any"}));
        assert_eq!(
            run_lower(5, &kicked_targeted).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::KickedEntry,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let mut echo_targeted = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {"field": "source_echo_control_condition", "op": "truthy"},
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        echo_targeted.target_schema = Some(json!({"kind": "any"}));
        assert!(run_lower(5, &echo_targeted).unwrap().is_none());
    }

    #[test]
    fn nested_all_flattening_and_self_damage_identity_pairs() {
        let nested_step_counter = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "step", "op": "eq", "value": "upkeep"},
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                    ]},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 20,
                            "counter_name": "growth",
                            "kind": "source_counter_at_least",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_PUBLIC_STATE_INTERVENING, COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(6, &nested_step_counter).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "growth".to_string(),
                        minimum: 20,
                    }),
                }),
            }
        );

        let nested_empty_all = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": []},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &nested_empty_all).unwrap().is_none());

        let nested_perm_enter = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["hero"]},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                    {"field": "token", "op": "eq", "value": false},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &nested_perm_enter).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["hero".to_string()],
                            ..ObjectPredicate::default()
                        },
                        token: Some(false),
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let self_enter_card_eq = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &self_enter_card_eq).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            }
        );

        let self_dmg_pair_creature = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "source", "op": "eq", "value": "$source.ref"},
                        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    ]},
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "combat", "op": "truthy", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &self_dmg_pair_creature).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfDamageDealt {
                        recipient: DamageRecipientKind::Creature,
                        combat: Some(true),
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let self_dmg_card_eq = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "combat", "op": "eq", "value": true},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &self_dmg_card_eq).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let dup_source_dmg = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &dup_source_dmg).unwrap().is_none());

        let player_or_battle = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"any": [
                        {"field": "target_kind", "op": "eq", "value": "player"},
                        {"all": [
                            {"field": "target_kind", "op": "eq", "value": "permanent"},
                            {"field": "target_types", "op": "contains_any", "value": ["battle"]},
                        ]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &player_or_battle).unwrap().is_none());
    }

    #[test]
    fn v6_widened_subscriptions_and_explicit_refusals() {
        let mut spell_limited = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                ]
            })),
            &[],
        );
        spell_limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert_eq!(
            run_lower(6, &spell_limited).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCast {
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            types_none: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                    cardinality: Cardinality::EachMember,
                    limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                    intervening: None,
                }),
            }
        );

        let controlled_alone = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "attacking_alone", "op": "truthy", "value": true},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &controlled_alone).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::ControlledAlone,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let dmg_to_self = make_ability(
            "combat.damage.received",
            "battlefield",
            Some(json!({"field": "target", "op": "eq", "value": "$source.ref"})),
            &[],
        );
        assert_eq!(
            run_lower(6, &dmg_to_self).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::DamageDealtToSelf { combat: Some(true) },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let discard_opp = make_ability(
            "card.discarded",
            "battlefield",
            Some(json!({"field": "previous_controller", "op": "ne", "value": "$source.controller"})),
            &[],
        );
        assert_eq!(
            run_lower(6, &discard_opp).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Discard {
                        player: PlayerRelation::Opponent,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let life_gain_min = make_ability(
            "life.gained",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "amount", "op": "gte", "value": 3},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &life_gain_min).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::LifeGained {
                    recipient: PlayerRelation::Controller,
                    minimum: Some(3),
                },
            }
        );

        let counter_self = make_ability(
            "counter.placed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "counter_name", "op": "eq", "value": "+1/+1"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &counter_self).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterPlaced {
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        counter: Some("+1/+1".to_string()),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let attached_event = make_ability(
            "attachment.attach",
            "battlefield",
            Some(json!({"field": "subtypes", "op": "contains_any", "value": ["equipment"]})),
            &[],
        );
        assert_eq!(
            run_lower(6, &attached_event).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::AttachmentChanged {
                    change: AttachmentChangeKind::Attached,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        subtypes_any: vec!["equipment".to_string()],
                        ..ObjectPredicate::default()
                    }),
                },
            }
        );

        let upkeep_counter_absent = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "upkeep"},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "kind": "source_counter_absent",
                            "amount": null,
                            "counter_name": "time",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(6, &upkeep_counter_absent).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAbsent {
                        counter: "time".to_string(),
                    }),
                }),
            }
        );

        assert!(run_lower(6, &make_ability("saga.chapter.1", "battlefield", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("card.cycled", "battlefield", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("card.discarded.self", "hand", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("card.discarded.batch", "battlefield", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("permanent.exiled", "battlefield", None, &[])).is_err());
    }
}
