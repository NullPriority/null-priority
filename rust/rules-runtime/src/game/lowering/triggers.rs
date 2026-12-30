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
use super::predicates::lower_object_predicate_ext;
use super::quantities::lower_public_query;
use crate::game::artifacts::mana_rider::{ImmediateManaRider, ManaRiderSubject};
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate, PowerBound};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::trigger::{PlayerRelation, SoulbondRole, TriggerEvent};
use crate::game::artifacts::{AbilityKind, CardType};
use crate::game::events::{
    AttackSubject, BlockSubject, Cardinality, InterveningCondition, SelfCombatDamageRecipient,
    SourceRoster, StepPlayer, SubjectRelation, Subscription, TapManaScope, Timing, UsageLimit,
    ZoneTiming,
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

const CARD_TYPE_UNION: &[(&str, CardType)] = &[
    ("land", CardType::Land),
    ("creature", CardType::Creature),
    ("artifact", CardType::Artifact),
    ("enchantment", CardType::Enchantment),
    ("instant", CardType::Instant),
    ("sorcery", CardType::Sorcery),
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

    // Explicit fail-closed diagnostics for unverified V6 trigger envelopes.
    if ability.event == "permanent.graveyard.self" {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger requires a verified compiler condition contract",
        ));
    }
    if ability.event == "spell.cast.self" || is_self_spell_cast_envelope(ability) {
        return Err(LoweringError::native(
            "self spell.cast trigger (TriggerEvent::SelfSpellCast) requires a verified compiler condition contract",
        ));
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

    // triggers.py shell check.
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
        true,
    ) {
        return Ok(None);
    }

    // V6 entry / soulbond extensions.
    if schema_version >= 6 {
        if let Some(kind) = lower_soulbond_timing(ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_entry_trigger_extension(schema_version, ability)? {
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

    // V3+ zone, step, and draw subscriptions.
    if extended {
        if let Some(kind) = lower_zone_subscription(ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_step_or_draw_subscription(schema_version, ability)? {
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

fn conjuncts(condition: Option<&Value>) -> Vec<&Value> {
    let Some(node) = condition else {
        return Vec::new();
    };
    let Some(map) = node.as_object() else {
        return Vec::new();
    };
    if map.len() == 1
        && let Some(Value::Array(children)) = map.get("all")
    {
        if !children.is_empty() && children.iter().all(Value::is_object) {
            return children.iter().collect();
        }
        return Vec::new();
    }
    vec![node]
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
// Homogeneous union & attack predicate helpers
// ---------------------------------------------------------------------------

enum UnionMatch {
    Types(Vec<CardType>),
    Subtypes(Vec<String>),
}

fn parse_union_card_type(term: &str) -> Option<CardType> {
    CARD_TYPE_UNION
        .iter()
        .find_map(|(name, card_type)| (*name == term).then_some(*card_type))
}

fn lower_union(node: &Value, allowed_fields: &[&str]) -> Option<UnionMatch> {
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
        let is_subtype_field = allowed_field == "subtypes";
        for item in arr {
            let term = item.as_str()?;
            if term.is_empty() || term != term.trim() || term != term.to_lowercase() {
                return None;
            }
            if !is_subtype_field && parse_union_card_type(term).is_none() {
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
    if field == "subtypes" {
        Some(UnionMatch::Subtypes(terms_set.into_iter().collect()))
    } else {
        let types = terms_set
            .into_iter()
            .map(|term| parse_union_card_type(&term))
            .collect::<Option<Vec<_>>>()?;
        Some(UnionMatch::Types(types))
    }
}

fn lower_attack_predicate(clauses: &[&Value]) -> Option<ObjectPredicate> {
    if clauses.len() != 3 {
        return None;
    }
    let version_idx = clauses
        .iter()
        .position(|node| is_atom(node, "attacker_characteristics_version", "eq").is_some())?;
    let power_idx = clauses
        .iter()
        .position(|node| is_atom(node, "attacker_characteristics_power", "lte").is_some())?;
    if version_idx == power_idx {
        return None;
    }
    let version = is_atom(clauses[version_idx], "attacker_characteristics_version", "eq")?;
    if exact_i32_value(version) != Some(1) {
        return None;
    }
    let power_val = is_atom(clauses[power_idx], "attacker_characteristics_power", "lte")?;
    let max_power = exact_i32_value(power_val)?;

    let rest: Vec<&Value> = clauses
        .iter()
        .enumerate()
        .filter_map(|(idx, node)| (idx != version_idx && idx != power_idx).then_some(*node))
        .collect();
    if rest.len() != 1 {
        return None;
    }
    let UnionMatch::Types(types_any) =
        lower_union(rest[0], &["attacker_characteristics_types"])?
    else {
        return None;
    };
    Some(ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_any,
        power: Some(PowerBound::AtMost(max_power)),
        ..ObjectPredicate::default()
    })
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
        && let Some(raw) = fixed_public_condition(condition, QUERY_CONDITION_KEYS)
        && let Some(guard) = lower_creature_power_exists(raw, schema_version, true)?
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
            Some(guard),
        )
        .map(Some);
    }
    Ok(None)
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

fn classify_self_combat_damage(ability: &AbilityIR) -> Option<Timing> {
    if ability.event != "damage.dealt" || ability.has_coverage(COVERAGE_BATCH) {
        return None;
    }
    let terms = conjuncts(condition_opt(ability));
    if terms.len() < 3 {
        return None;
    }
    let combat_truthy = json!({"field": "combat", "op": "truthy", "value": true});
    let combat_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| json_exact_eq(term, &combat_truthy).then_some(i))
        .collect();
    if combat_indices.len() != 1 {
        return None;
    }
    let combat_idx = combat_indices[0];

    let self_ref = json!({"field": "source", "op": "eq", "value": "$source.ref"});
    let self_incarnation =
        json!({"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"});
    let source_indices: Vec<usize> = terms
        .iter()
        .enumerate()
        .filter_map(|(i, term)| {
            (i != combat_idx
                && (json_exact_eq(term, &self_ref) || json_exact_eq(term, &self_incarnation)))
            .then_some(i)
        })
        .collect();
    if source_indices.len() != 1 {
        return None;
    }
    let source_idx = source_indices[0];

    let rest: Vec<&Value> = terms
        .into_iter()
        .enumerate()
        .filter_map(|(i, term)| (i != combat_idx && i != source_idx).then_some(term))
        .collect();

    let target_player = json!({"field": "target_kind", "op": "eq", "value": "player"});
    let target_opponent = json!({"field": "target", "op": "ne", "value": "$source.controller"});
    let target_player_or_pw = json!({
        "any": [
            target_player.clone(),
            {"all": [
                {"field": "target_kind", "op": "eq", "value": "permanent"},
                {"field": "target_types", "op": "contains_any", "value": ["planeswalker"]},
            ]},
        ]
    });

    if rest.len() == 1 && json_exact_eq(rest[0], &target_player) {
        return Some(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::Player,
            opponents_only: false,
        });
    }
    if all_exact(&rest, &[target_player, target_opponent]) {
        return Some(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::Player,
            opponents_only: true,
        });
    }
    if rest.len() == 1 && json_exact_eq(rest[0], &target_player_or_pw) {
        return Some(Timing::SelfCombatDamage {
            recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalker,
            opponents_only: false,
        });
    }
    None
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
        false,
        false,
        true,
        false,
        false,
    ) {
        return Ok(None);
    }
    if let Some(timing) = classify_self_block(ability) {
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
    if ability.event == "creature.becomes_blocked_by"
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
    if let Some(timing) = classify_self_combat_damage(ability) {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if let Some(timing) = classify_controlled_combat_damage_to_player(ability) {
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
    if ability.active_zone != "battlefield"
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
    {
        return Ok(None);
    }
    if let Some(multi) = lower_v5_multi_event(ability)? {
        return Ok(Some(multi));
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    match ability.event.as_str() {
        "permanent.enter.self" => {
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
        }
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

fn lower_zone_subscription(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield" {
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

    let mut subject = fixed_subject.unwrap_or(SubjectRelation::Any);
    let mut token: Option<bool> = None;
    let mut mana_value_at_most: Option<u32> = None;
    let mut predicate = battlefield_predicate();
    if let Some(card_type) = required_type {
        predicate.types_all.push(card_type);
    }
    let mut used_fields: BTreeSet<String> = BTreeSet::new();
    let controller = controller_clause();
    let source_obj = source_object_clause();

    for clause in clauses {
        let field_name = clause
            .get("field")
            .and_then(Value::as_str)
            .map(str::to_string);
        if let Some(ref name) = field_name
            && used_fields.contains(name)
        {
            return Ok(None);
        }

        if json_exact_eq(clause, &controller) {
            predicate.controller = ControllerRelation::ContextController;
        } else if let Some(val) = is_atom(clause, "controller", "ne")
            && val.as_str() == Some("$source.controller")
        {
            predicate.controller = ControllerRelation::Opponent;
        } else if json_exact_eq(clause, &source_obj) {
            subject = SubjectRelation::Source;
        } else if let Some(val) = is_atom(clause, "card", "ne")
            && val.as_str() == Some("$source.ref")
        {
            subject = SubjectRelation::Other;
        } else if let Some(val) = is_atom(clause, "token", "eq")
            && let Some(flag) = val.as_bool()
        {
            token = Some(flag);
        } else if let Some(val) = is_atom(clause, "token", "truthy")
            && val.as_bool() == Some(true)
        {
            token = Some(true);
        } else if let Some(val) = is_atom(clause, "token", "in")
            && let Some(arr) = val.as_array()
            && arr.len() == 2
            && let (Some(a), Some(b)) = (arr[0].as_bool(), arr[1].as_bool())
            && a != b
        {
            // Canonical boolean union `[true, false]` / `[false, true]` imposes no constraint.
        } else if let Some(val) = is_atom(clause, "power", "gte")
            && let Some(bound) = exact_i32_value(val)
        {
            predicate.power = Some(PowerBound::AtLeast(bound));
        } else if let Some(val) = is_atom(clause, "power", "lte")
            && let Some(bound) = exact_i32_value(val)
        {
            predicate.power = Some(PowerBound::AtMost(bound));
        } else if transition == ZoneTiming::Enter
            && let Some(val) = is_atom(clause, "mana_value", "lte")
            && let Some(bound) = exact_nonneg_i32_value(val)
        {
            mana_value_at_most = Some(bound as u32);
        } else {
            let Some(matched) = lower_union(clause, &["types", "subtypes"]) else {
                return Ok(None);
            };
            match matched {
                UnionMatch::Types(types_any) if predicate.types_any.is_empty() => {
                    predicate.types_any = types_any;
                }
                UnionMatch::Subtypes(subtypes_any) if predicate.subtypes_any.is_empty() => {
                    predicate.subtypes_any = subtypes_any;
                }
                _ => return Ok(None),
            }
        }

        if let Some(name) = field_name {
            used_fields.insert(name);
        }
    }

    let limit = match non_null_opt(&ability.trigger_limit) {
        None => None,
        Some(raw) => {
            let Some(map) = raw.as_object() else {
                return Ok(None);
            };
            let Some(version) = map.get("schema_version").and_then(exact_i32_value) else {
                return Ok(None);
            };
            if transition == ZoneTiming::Enter
                && version == 1
                && json_exact_eq(raw, &json!({"kind": "once_per_turn", "schema_version": 1}))
            {
                Some(UsageLimit::OncePerTurnLiveIncarnation)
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
                Some(UsageLimit::OncePerTurnEventIncarnation)
            } else {
                return Ok(None);
            }
        }
    };

    let timing = Timing::Zone {
        transition,
        subject,
        predicate,
        token,
        mana_value_at_most,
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

fn step_relation(condition: Option<&Value>) -> Option<(StepPlayer, Step)> {
    let clauses = conjuncts(condition);
    if clauses.len() != 1 && clauses.len() != 2 {
        return None;
    }
    let mut captured: Option<Step> = None;
    let mut relation = (clauses.len() == 1).then_some(StepPlayer::Controller(PlayerRelation::Any));
    for clause in clauses {
        if captured.is_none()
            && let Some(val) = is_atom(clause, "step", "eq")
            && let Some(step_name) = val.as_str()
            && let Some(step) = parse_step_name(step_name)
        {
            captured = Some(step);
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
    Some((relation?, captured?))
}

fn intervening_step(
    schema_version: u16,
    condition: Option<&Value>,
) -> LoweringResult<Option<((StepPlayer, Step), InterveningCondition)>> {
    let clauses = conjuncts(condition);
    if clauses.len() != 2 {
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
    let Some(&semantic_idx) = semantic_indices.first() else {
        return Ok(None);
    };
    let Some(raw) = fixed_public_condition(clauses[semantic_idx], QUERY_CONDITION_KEYS) else {
        return Ok(None);
    };
    let original = clauses[1 - semantic_idx];
    let Some(stage) = step_relation(Some(original)) else {
        return Ok(None);
    };
    if raw.get("kind").and_then(Value::as_str) == Some("query_count_at_most")
        && exact_i32_value(&raw["schema_version"]) == Some(2)
        && raw["predicate"].is_null()
        && let Some(maximum) = exact_nonneg_i32_value(&raw["amount"])
    {
        let quantity = lower_public_query(&raw["quantity"], schema_version)?;
        if quantity.domain == QueryDomain::Battlefield {
            return Ok(Some((
                stage,
                InterveningCondition::BattlefieldCountAtMost { quantity, maximum },
            )));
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
    if non_null_opt(&ability.trigger_limit).is_some() || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(source) = source_roster(&ability.active_zone) else {
        return Ok(None);
    };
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
            None,
            intervening,
        )
        .map(Some);
    }

    if !matches!(ability.event.as_str(), "card.drawn" | "card.second_draw")
        || source != SourceRoster::Battlefield
    {
        return Ok(None);
    }
    let player_clause = json!({"field": "player", "op": "eq", "value": "$source.controller"});
    let clauses = conjuncts(condition);
    if clauses
        .iter()
        .filter(|clause| json_exact_eq(clause, &player_clause))
        .count()
        != 1
    {
        return Ok(None);
    }
    let rest: Vec<&Value> = clauses
        .into_iter()
        .filter(|clause| !json_exact_eq(clause, &player_clause))
        .collect();
    let mut ordinal: Option<u32> = (ability.event == "card.second_draw").then_some(2);
    if !rest.is_empty() {
        if ordinal.is_some() || rest.len() != 1 {
            return Ok(None);
        }
        let Some(val) = is_atom(rest[0], "draw_ordinal", "eq") else {
            return Ok(None);
        };
        let Some(raw) = exact_nonneg_i32_value(val).filter(|&n| n > 0) else {
            return Ok(None);
        };
        ordinal = Some(raw as u32);
    }
    build_subscription(
        source,
        Timing::Draw {
            player: PlayerRelation::Controller,
            ordinal,
        },
        false,
        None,
        None,
    )
    .map(Some)
}

// ---------------------------------------------------------------------------
// Base / legacy triggered event shapes
// ---------------------------------------------------------------------------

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
                "permanent.enter.self" | "creature.attacks"
            ))
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }

    let condition = condition_opt(ability);
    if ability.event == "permanent.enter.self" && condition.is_none() {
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

    let Some(clauses) = controller_conjuncts(condition) else {
        return Ok(None);
    };

    match ability.event.as_str() {
        "land.enter" if clauses.is_empty() => Ok(Some(AbilityKind::Triggered {
            event: TriggerEvent::EnteredBattlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
            },
        })),
        "spell.cast" => {
            if clauses.is_empty() {
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            ..ObjectPredicate::default()
                        },
                    },
                }));
            }
            if clauses.len() != 1 {
                return Ok(None);
            }
            let clause = clauses[0];
            let mut predicate = ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                ..ObjectPredicate::default()
            };
            if let Some(matched) = lower_union(clause, &["types", "subtypes"]) {
                match matched {
                    UnionMatch::Types(types_any) => predicate.types_any = types_any,
                    UnionMatch::Subtypes(subtypes_any) => predicate.subtypes_any = subtypes_any,
                }
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast { predicate },
                }));
            }
            if schema_version >= 4
                && let Some(map) = clause.as_object()
                && map.len() == 1
                && let Some(inner) = map.get("not")
                && is_atom(inner, "types", "contains_any").is_some()
                && let Some(UnionMatch::Types(types_none)) = lower_union(inner, &["types"])
            {
                predicate.types_none = types_none;
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast { predicate },
                }));
            }
            Ok(None)
        }
        "creature.attacks" => {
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
            Ok(lower_attack_predicate(&clauses).map(|predicate| AbilityKind::Triggered {
                event: TriggerEvent::Attacked { predicate },
            }))
        }
        _ => Ok(None),
    }
}
