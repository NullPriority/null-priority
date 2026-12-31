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
    ControllerRelation, MAX_ANY_OF_BRANCHES, ManaValueFilter, ObjectPredicate, PowerBound,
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
const COVERAGE_GRANTED: &str = "granted_triggered_ability";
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
    ("permanent.graveyard", ZoneTiming::PutIntoGraveyard, None, None),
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
        return lower_permanent_graveyard_self(schema_version, ability).map(Some);
    }
    if let Some(chapter_raw) = ability.event.strip_prefix("saga.chapter.") {
        let type_line = ctx
            .face
            .map(|face| face.type_line.as_str())
            .filter(|line| !line.trim().is_empty())
            .unwrap_or(ctx.record.type_line.as_str());
        let (_, types, subtypes) = crate::game::lowering::input::parse_type_line(type_line);
        let is_saga = types.iter().any(|ty| ty == "enchantment")
            && subtypes.iter().any(|sub| sub == "saga");
        return super::saga::lower_saga_chapter(schema_version, chapter_raw, ability, is_saga)
            .map(Some);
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
        return lower_self_card_discarded(schema_version, ability).map(Some);
    }
    if ability.event == "card.discarded.batch" {
        return Err(LoweringError::native(
            "card.discarded.batch requires OneOrMore discard batch support on Timing::Discard",
        ));
    }
    if ability.event == "object.became_target" {
        return super::w8_trig_zone_target::lower_became_target_hook(schema_version, ability);
    }
    if ability.event == "object.enter_graveyard" {
        return super::w8_trig_zone_target::lower_enter_graveyard_hook(schema_version, ability);
    }
    if ability.event == "spell.cast.self" || is_self_spell_cast_envelope(ability) {
        return lower_self_spell_cast(schema_version, ability).map(Some);
    }
    if let Some(kind) = lower_keyword_spell_cast_trigger(schema_version, ability)? {
        return Ok(Some(kind));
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
        let type_line = ctx
            .face
            .map(|face| face.type_line.as_str())
            .filter(|line| !line.trim().is_empty())
            .unwrap_or(ctx.record.type_line.as_str());
        let (_, types, subtypes) = crate::game::lowering::input::parse_type_line(type_line);
        let is_equipment = types.iter().any(|ty| ty == "artifact")
            && subtypes.iter().any(|sub| sub == "equipment");
        if let Some(kind) = lower_v5_timing(schema_version, is_equipment, ability)? {
            return Ok(Some(kind));
        }
    }

    // V3+ zone, step, draw, life-change, and generic damage subscriptions.
    if extended {
        if let Some(kind) = lower_zone_subscription(schema_version, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_step_or_draw_subscription(ctx, ability)? {
            return Ok(Some(kind));
        }
        if let Some(kind) = lower_legacy_life_or_damage(ability)? {
            return Ok(Some(kind));
        }
    }

    // V6 filtered damage.dealt / damage.received fallback after exact legacy / V5 / V6 combat timings.
    if schema_version >= 6
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && eligible_shell(
            ability,
            &["battlefield"],
            !allow_modal,
            true,
            true,
            true,
            true,
            false,
        )
    {
        if ability.event == "damage.dealt"
            && let Ok(Some(filter)) =
                super::w9_damage_filter::lower_damage_dealt_filter(ctx, ability)
        {
            let event = TriggerEvent::DamageDealtFiltered { filter };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
        if ability.event == "damage.received"
            && !ability.has_coverage(COVERAGE_BATCH)
            && let Ok(Some(filter)) =
                super::w9_damage_filter::lower_damage_received_filter(ctx, ability)
        {
            let event = TriggerEvent::DamageDealtFiltered { filter };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
        if ability.event == "combat.damage.received"
            && !ability.has_coverage(COVERAGE_BATCH)
            && let Some(condition) = condition_opt(ability)
            && let Ok(mut filter) =
                super::w9_damage_filter::lower_damage_dealt_condition(condition)
            && filter.combat_only != Some(false)
        {
            filter.combat_only = Some(true);
            let event = TriggerEvent::DamageDealtFiltered { filter };
            if event.is_closed() {
                return Ok(Some(AbilityKind::Triggered { event }));
            }
        }
    }

    // V6 self-entry tapped/untapped fallback (e.g. Mystic Sanctuary cycle and modal lands).
    if schema_version >= 6
        && let Some(kind) = lower_self_enter_tapped_subscription(schema_version, ability)?
    {
        return Ok(Some(kind));
    }

    // V6 filtered creature.dies observer fallback after exact V3 / V5 / V6 matchers.
    if schema_version >= 6
        && ability.event == "creature.dies"
        && !ability.has_coverage(COVERAGE_BATCH)
        && !ability.has_coverage(COVERAGE_INTERVENING)
        && let Ok(Some(lowered)) = super::w9_dies_trigger::lower_dies_observer(ability)
    {
        let event = TriggerEvent::DiesObserverFiltered {
            source: lowered.source,
            filter: lowered.filter,
        };
        if event.is_closed() {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // Wave 8 Batch 2C/3 lossless fallbacks (schema v6+):
    // - `w8_trig_zone_target::lower_permanent_enter`: emit `Ready` events only so
    //   existing `is_none()` unit tests (`bad_leave_dest`, `bad_int_tapped`) stay green.
    //   Require `w8_permanent_enter_is_lossless` and `event.is_closed()` because
    //   `w8_trig_zone_target::lower_permanent_enter` can otherwise emit unclosed
    //   `TriggerEvent::Subscriptions`, conflate `controller == $source.owner` with
    //   `owner`, overwrite multiple `mana_value` bounds, or drop `types` on
    //   `creature.attacks` multi-event branches.
    // - `w8_trig_dies_combat::lower_w8_trig_dies_combat`: emit lossless `TriggerEvent`
    //   only; `classify_missing_trigger` stays unforced to preserve `is_none()` tests
    //   (`bad_dies_tapped`, `bad_leave_dest`).
    // - `w8_trig_enter_cast` returns typed `EnterSelfTriggerSpec` / `SpellCastTriggerSpec`
    //   pending new `Timing` / `TriggerEvent` variants, so it is intentionally not lowered
    //   to `AbilityKind` here.
    if schema_version >= 6 {
        if ability.event == "permanent.enter"
            && condition_opt(ability).is_some_and(|c| w8_permanent_enter_is_lossless(ability, c))
            && let Ok(Some(super::w8_trig_zone_target::PermanentEnterOutcome::Ready(event))) =
                super::w8_trig_zone_target::lower_permanent_enter(schema_version, ability)
            && event.is_closed()
        {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
        if let Some(event) =
            super::w8_trig_dies_combat::lower_w8_trig_dies_combat(schema_version, ability)?
        {
            return Ok(Some(AbilityKind::Triggered { event }));
        }
    }

    // Legacy / base triggered event shapes.
    if let Some(kind) = lower_legacy_trigger(schema_version, extended, allow_modal, ability)? {
        return Ok(Some(kind));
    }

    // V6 filtered spell.cast observer fallback after every existing spell.cast matcher.
    lower_spell_cast_observed(schema_version, ability)
}

fn w8_enter_clauses_lossless(condition: &Value) -> bool {
    let mut saw_mana_value = false;
    for clause in conjuncts(Some(condition)) {
        if is_atom(clause, "controller", "eq").and_then(Value::as_str) == Some("$source.owner") {
            return false;
        }
        if is_atom(clause, "mana_value", "gte").is_some()
            || is_atom(clause, "mana_value", "lte").is_some()
        {
            if saw_mana_value {
                return false;
            }
            saw_mana_value = true;
        }
    }
    true
}

fn w8_permanent_enter_is_lossless(ability: &AbilityIR, condition: &Value) -> bool {
    if let Some(map) = condition.as_object()
        && map.len() == 1
        && let Some(entries) = map.get("event_subscriptions").and_then(Value::as_array)
    {
        if !(ability.has_coverage(COVERAGE_MULTI_EVENT)
            || ability.has_coverage(COVERAGE_FRAGMENT))
        {
            return false;
        }
        return entries.iter().all(|entry| {
            let Some(entry_map) = entry.as_object() else {
                return true;
            };
            let Some(event) = entry_map.get("event").and_then(Value::as_str) else {
                return true;
            };
            let Some(branch_cond) = entry_map.get("condition").filter(|v| !v.is_null()) else {
                return true;
            };
            match event {
                "permanent.enter" => w8_enter_clauses_lossless(branch_cond),
                "creature.attacks" => conjuncts(Some(branch_cond)).into_iter().all(|clause| {
                    is_atom(clause, "types", "contains_any").is_none()
                        && is_atom(clause, "attacker_characteristics_types", "contains_any")
                            .is_none()
                }),
                _ => true,
            }
        });
    }
    w8_enter_clauses_lossless(condition)
}

/// V6-only fallback lowering for `spell.cast` observer triggers
/// (`TriggerEvent::SpellCastObserved`):
/// - Heroic: `controller == $source.controller` and `targets contains_any [$source.ref]`
/// - `caster_spell_number`: `caster_spell_number == N` (N >= 1) with optional
///   `controller eq/ne $source.controller` and optional `active_player ne $source.controller`
fn lower_spell_cast_observed(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "spell.cast"
        || ability.active_zone != "battlefield"
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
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

    let source_controller = Value::String("$source.controller".to_string());
    let source_targets = json!(["$source.ref"]);

    let mut caster: Option<PlayerRelation> = None;
    let mut targets_source = false;
    let mut spell_number: Option<u32> = None;
    let mut off_turn = false;

    for clause in clauses {
        if let Some(value) = is_atom(clause, "controller", "eq") {
            if caster.is_some() || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            caster = Some(PlayerRelation::Controller);
        } else if let Some(value) = is_atom(clause, "controller", "ne") {
            if caster.is_some() || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            caster = Some(PlayerRelation::Opponent);
        } else if let Some(value) = is_atom(clause, "targets", "contains_any") {
            if targets_source || !json_exact_eq(value, &source_targets) {
                return Ok(None);
            }
            targets_source = true;
        } else if let Some(value) = is_atom(clause, "caster_spell_number", "eq") {
            let Some(n) = value.as_u64().and_then(|raw| u32::try_from(raw).ok()) else {
                return Ok(None);
            };
            if spell_number.is_some() || n < 1 {
                return Ok(None);
            }
            spell_number = Some(n);
        } else if let Some(value) = is_atom(clause, "active_player", "ne") {
            if off_turn || !json_exact_eq(value, &source_controller) {
                return Ok(None);
            }
            off_turn = true;
        } else {
            return Ok(None);
        }
    }

    let is_heroic = targets_source
        && caster == Some(PlayerRelation::Controller)
        && spell_number.is_none()
        && !off_turn;
    let is_spell_number = !targets_source && spell_number.is_some_and(|n| n >= 1);
    let is_off_turn = !targets_source && off_turn;
    if !is_heroic && !is_spell_number && !is_off_turn {
        return Ok(None);
    }

    let event = TriggerEvent::SpellCastObserved {
        caster: caster.unwrap_or(PlayerRelation::Any),
        targets_source,
        spell_number,
        off_turn,
    };
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(AbilityKind::Triggered { event }))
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
        || !matches!(map.get("op")?.as_str()?, "truthy" | "eq")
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
    match raw.get("kind")?.as_str()? {
        "source_counter_at_least" | "source_counter_absent" => Some(raw),
        "source_counter_at_most" if exact_i32_value(raw.get("amount")?) == Some(0) => Some(raw),
        _ => None,
    }
}

fn fixed_source_counter_shape(node: &Value) -> Option<&Map<String, Value>> {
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
        "source_counter_at_most" => {
            if exact_i32_value(raw.get("amount")?) == Some(0) {
                Some(InterveningCondition::SourceCounterAbsent { counter })
            } else {
                None
            }
        }
        _ => None,
    }
}

fn exact_keyword_spell_cast_handler(
    ability: &AbilityIR,
    handler_id: &str,
    keyword_kind: &str,
) -> bool {
    ability.handlers.len() == 1
        && json_exact_eq(
            &ability.handlers[0],
            &json!({
                "event": "spell.cast",
                "handler_id": handler_id,
                "schema_version": 1,
                "fragment": {
                    "kind": "spell_cast_keyword_trigger",
                    "value": {
                        "amount": 1,
                        "kind": keyword_kind,
                        "schema_version": 1,
                    },
                },
            }),
        )
}

/// Lower the exact `ability.trigger.prowess.v1` battlefield envelope directly
/// to `TriggerEvent::Prowess` while keeping each printed instance separate so
/// multi-prowess permanents stack distinct triggers (CR 702.108b).
fn lower_keyword_spell_cast_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast"
        || ability.active_zone != "battlefield"
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let handler_id = ability.handlers[0].get("handler_id").and_then(Value::as_str);
    if handler_id != Some("ability.trigger.prowess.v1") {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "prowess keyword trigger (TriggerEvent::Prowess) requires schema-v6",
        ));
    }
    let expected_condition = [
        controller_clause(),
        json!({"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}),
    ];
    let expected_effect = json!({
        "card": "$source.zone_object",
        "op": "modify_stats_until_end_of_turn",
        "power": 1,
        "toughness": 1,
    });
    if !exact_keyword_spell_cast_handler(ability, "ability.trigger.prowess.v1", "prowess")
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.destination.is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
        || !all_exact(&conjuncts(condition_opt(ability)), &expected_condition)
        || ability.effects.len() != 1
        || !json_exact_eq(&ability.effects[0], &expected_effect)
    {
        return Err(LoweringError::native(
            "malformed prowess spell.cast trigger envelope",
        ));
    }
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::Prowess,
    }))
}

/// Validate exact v6 stack-zone `storm` / `cascade` keyword trigger envelopes
/// for `lowering/mod.rs` to emit `AbilityOutcome::keyword_only(face_id, vec![kw], vec![])`
/// without deduplicating repeated keyword instances (CR 702.40b / CR 702.85b).
pub fn lower_stack_keyword_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Keyword>> {
    if ability.event != "spell.cast"
        || ability.active_zone != "stack"
        || ability.handlers.len() != 1
    {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0].get("handler_id").and_then(Value::as_str) else {
        return Ok(None);
    };
    let (keyword_kind, keyword) = match handler_id {
        "ability.trigger.storm.v1" => ("storm", Keyword::Storm),
        "ability.trigger.cascade.v1" => ("cascade", Keyword::Cascade),
        _ => return Ok(None),
    };
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{keyword_kind} stack trigger envelope requires schema-v6"
        )));
    }
    if !exact_keyword_spell_cast_handler(ability, handler_id, keyword_kind)
        || !ability.effects.is_empty()
        || condition_opt(ability).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || ability.destination.is_some()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Err(LoweringError::native(format!(
            "malformed {keyword_kind} stack trigger envelope"
        )));
    }
    Ok(Some(keyword))
}

fn lower_permanent_graveyard_self(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger (ZoneTiming::PutIntoGraveyard) requires schema-v6",
        ));
    }
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        false,
        false,
    ) || !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED))
    {
        return Err(LoweringError::native(
            "permanent.graveyard.self trigger requires battlefield zone, fragment/granted coverage, effects, and no limit/batch/intervening flags",
        ));
    }
    let intervening = match condition_opt(ability) {
        None => None,
        Some(node) => {
            let Some(map) = node.as_object() else {
                return Err(LoweringError::native(
                    "permanent.graveyard.self condition must be a JSON object",
                ));
            };
            if !has_exact_keys(map, &["field", "op", "counter"])
                || map.get("field").and_then(Value::as_str)
                    != Some("death_return_departed_without_counter")
                || map.get("op").and_then(Value::as_str) != Some("truthy")
            {
                return Err(LoweringError::native(
                    "unsupported permanent.graveyard.self condition contract",
                ));
            }
            let Some(counter) = map
                .get("counter")
                .and_then(Value::as_str)
                .and_then(parse_normalized_counter_name)
            else {
                return Err(LoweringError::native(
                    "permanent.graveyard.self counter guard requires a normalized counter name",
                ));
            };
            Some(InterveningCondition::SourceCounterAbsent { counter })
        }
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::PutIntoGraveyard,
            subject: SubjectRelation::Source,
            predicate: battlefield_predicate(),
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        intervening,
    )
}

fn lower_self_card_discarded(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "card.discarded.self trigger (TriggerEvent::SelfCardDiscarded) requires schema-v6",
        ));
    }
    if ability.active_zone != "exile"
        || condition_opt(ability).is_some()
        || non_null_opt(&ability.trigger_limit).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.target_schema).is_some()
        || ability.destination.is_some()
        || ability.effects.is_empty()
        || ability.has_coverage(COVERAGE_BATCH)
        || ability.has_coverage(COVERAGE_INTERVENING)
    {
        return Err(LoweringError::native(
            "card.discarded.self requires exile active_zone, no condition/limit/cost/target, and non-empty effects",
        ));
    }
    let valid_handlers = match ability.handlers.as_slice() {
        [] => true,
        [handler] => {
            let Some(map) = handler.as_object() else {
                return Err(LoweringError::native(
                    "card.discarded.self handler must be a JSON object",
                ));
            };
            let ok_header = map.get("event").and_then(Value::as_str) == Some("card.discarded.self")
                && map.get("handler_id").and_then(Value::as_str)
                    == Some("casting.madness.fixed-mana-trigger.v1")
                && map.get("schema_version").and_then(exact_i32_value) == Some(1);
            let ok_madness = map
                .get("madness")
                .and_then(Value::as_object)
                .is_some_and(|madness| {
                    madness.get("kind").and_then(Value::as_str) == Some("madness")
                        && madness
                            .get("additional_costs")
                            .is_none_or(|v| v.is_null() || v.as_array().is_some_and(Vec::is_empty))
                });
            ok_header && ok_madness
        }
        _ => false,
    };
    if !valid_handlers {
        return Err(LoweringError::native(
            "card.discarded.self only accepts empty handlers or ordinary fixed-mana Madness handler",
        ));
    }
    Ok(AbilityKind::Triggered {
        event: TriggerEvent::SelfCardDiscarded,
    })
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
    if map.get("field")?.as_str()? != field {
        return None;
    }
    match map.get("op")?.as_str()? {
        "falsy" => match map.len() {
            2 => Some(true),
            3 => (map.get("value")?.as_bool() == Some(true)).then_some(true),
            _ => None,
        },
        "eq" if map.len() == 3 => map
            .get("value")?
            .as_array()
            .is_some_and(Vec::is_empty)
            .then_some(true),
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

fn parse_subtypes_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<String>> {
    if schema_version < 6 {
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
        UnionMatch::Subtypes(subtypes_none) => Some(subtypes_none),
        UnionMatch::Types(_) => None,
    }
}

fn parse_colors_none(node: &Value, field: &str, schema_version: u16) -> Option<Vec<ManaColor>> {
    if schema_version < 6 {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let inner = map.get("not")?;
    let arr = is_atom(inner, field, "contains_any")?.as_array()?;
    if arr.is_empty() {
        return None;
    }
    let mut colors = Vec::with_capacity(arr.len());
    for item in arr {
        let color = parse_color(item.as_str()?).ok()?;
        if color == ManaColor::Colorless {
            return None;
        }
        push_unique(&mut colors, color);
    }
    Some(colors)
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
    is_any_of_branch: bool,
    seen_controller: bool,
    seen_types_any: bool,
    seen_subtypes: bool,
    seen_power: bool,
    seen_token: bool,
    seen_mana_value: bool,
    seen_legendary: bool,
    seen_from: bool,
    seen_tapped: bool,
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
            is_any_of_branch: false,
            seen_controller: false,
            seen_types_any: false,
            seen_subtypes: false,
            seen_power: false,
            seen_token: false,
            seen_mana_value: false,
            seen_legendary: false,
            seen_from: false,
            seen_tapped: false,
        }
    }

    fn new_any_of_branch(zones: Vec<Zone>) -> Self {
        let mut acc = Self::new(zones, None);
        acc.is_any_of_branch = true;
        acc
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
                if self.is_any_of_branch {
                    if self.predicate.is_source || self.predicate.exclude_source {
                        return false;
                    }
                    self.predicate.is_source = true;
                    return true;
                }
                if self.subject.is_some() {
                    return false;
                }
                self.subject = Some(SubjectRelation::Source);
                return true;
            }
            if let Some(val) = is_atom(clause, "card", "ne")
                && val.as_str() == Some("$source.ref")
            {
                if self.is_any_of_branch {
                    if self.predicate.is_source || self.predicate.exclude_source {
                        return false;
                    }
                    self.predicate.exclude_source = true;
                    return true;
                }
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
        if schema_version >= 6
            && fields.zone_mode == Some(ZoneTiming::Enter)
            && let Some(flag) = parse_bool_flag(clause, "tapped")
        {
            if self.seen_tapped {
                return false;
            }
            self.predicate.tapped = Some(flag);
            self.seen_tapped = true;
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
                Some(ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard) => return false,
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
        if let Some(subtypes_none) = parse_subtypes_none(clause, fields.subtypes, schema_version) {
            for s in subtypes_none {
                if self.predicate.subtypes_all.contains(&s)
                    || !push_unique(&mut self.predicate.subtypes_none, s)
                {
                    return false;
                }
            }
            return true;
        }
        if let Some(colors_none) = parse_colors_none(clause, fields.colors, schema_version) {
            for c in colors_none {
                if self.predicate.colors_all.contains(&c)
                    || !push_unique(&mut self.predicate.colors_none, c)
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

fn lower_bare_attack_predicate(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
    if schema_version < 6 || clauses.is_empty() {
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
        mana_value: None,
        card_subject: false,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    acc.predicate.types_all.push(CardType::Creature);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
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
        false,
        true,
    ) {
        return None;
    }
    let condition = condition_opt(ability)?;
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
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
        card_subject: true,
        from_battlefield_noop: false,
        zone_mode: None,
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return None;
        }
    }
    if acc.predicate.validate().is_err() {
        return None;
    }
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Tap {
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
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

fn lower_evolve_trigger(ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "creature.enter"
        || !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED))
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    if !is_truthy_atom(condition, "evolve_entered_creature_is_larger", true) {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Other,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        Some(InterveningCondition::EvolveEntrantLarger),
    )
    .map(Some)
}

fn lower_entry_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if !eligible_shell(
        ability,
        &["battlefield"],
        true,
        true,
        false,
        false,
        true,
        false,
    ) {
        return Ok(None);
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if !ability.has_coverage(COVERAGE_INTERVENING) {
        if has_targets {
            return Ok(None);
        }
        if let Some(kind) = lower_evolve_trigger(ability)? {
            return Ok(Some(kind));
        }
        return lower_state_qualified_dies(ability);
    }
    if ability.has_coverage(COVERAGE_ENTRANT_ABSENCE) {
        if has_targets {
            return Ok(None);
        }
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
            if let Some(guard) = lower_creature_power_exists(raw, schema_version, true)? {
                Some(guard)
            } else {
                parse_battlefield_count_intervening(schema_version, raw)?
            }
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
    // Graft / other-entry with SourceCounterAtLeast intervening condition.
    if matches!(ability.event.as_str(), "permanent.enter" | "creature.enter")
        && let Some(condition) = condition_opt(ability)
    {
        let clauses = conjuncts(Some(condition));
        let counter_indices: Vec<usize> = clauses
            .iter()
            .enumerate()
            .filter_map(|(i, clause)| fixed_source_counter_condition(clause).map(|_| i))
            .collect();
        if counter_indices.len() == 1 {
            let idx = counter_indices[0];
            let raw = fixed_source_counter_condition(clauses[idx]).expect("checked Some");
            if let Some(guard @ InterveningCondition::SourceCounterAtLeast { .. }) =
                parse_source_counter_intervening(raw)
            {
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
                    zone_mode: Some(ZoneTiming::Enter),
                };
                let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
                if ability.event == "creature.enter" {
                    acc.predicate.types_all.push(CardType::Creature);
                }
                let mut ok = true;
                for (i, clause) in clauses.iter().enumerate() {
                    if i == idx {
                        continue;
                    }
                    if !acc.apply_clause(clause, &fields, schema_version) {
                        ok = false;
                        break;
                    }
                }
                if ok && acc.subject == Some(SubjectRelation::Other) {
                    let timing = Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        predicate: acc.predicate,
                        token: acc.token,
                        mana_value_at_most: acc.mana_value_at_most,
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
    let remaining: Vec<&Value> = clauses
        .into_iter()
        .enumerate()
        .filter_map(|(i, clause)| (!other_indices.contains(&i)).then_some(clause))
        .collect();
    let Some(predicate) = lower_spell_cast_clauses(&remaining, schema_version) else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SpellCast { subject, predicate },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_v6_attack_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    if ability.event != "creature.attacks" || non_null_opt(&ability.trigger_limit).is_some() {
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
        if let Some(raw) = fixed_source_counter_condition(clauses[idx]) {
            let Some(guard) = parse_source_counter_intervening(raw) else {
                return Err(LoweringError::native(
                    "unsupported source_counter intervening condition on creature.attacks",
                ));
            };
            Some(guard)
        } else if let Some(raw) = fixed_public_condition(clauses[idx], QUERY_CONDITION_KEYS) {
            let guard = match parse_battlefield_count_intervening(schema_version, raw) {
                Ok(Some(guard)) => guard,
                Ok(None) => match lower_creature_power_exists(raw, schema_version, false) {
                    Ok(Some(guard)) => guard,
                    Ok(None) | Err(_) => return Ok(None),
                },
                Err(_) => return Ok(None),
            };
            Some(guard)
        } else {
            return Ok(None);
        }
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
        if aggregate {
            return Ok(None);
        }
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
        if !aggregate && rest.len() == 1 && has_src {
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
            aggregate,
            None,
            None,
        )
        .map(Some);
    }
    let alone_ok = !aggregate
        && rest.len() == 2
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
    let most_life_ok = !aggregate
        && rest.len() == 2
        && has_src
        && rest
            .iter()
            .any(|c| is_truthy_atom(c, "source_currently_attacks_player_with_most_life", true));
    if most_life_ok {
        return build_subscription(
            SourceRoster::Battlefield,
            Timing::Attack {
                subject: AttackSubject::SourceAttackingMostLife,
            },
            false,
            None,
            None,
        )
        .map(Some);
    }
    if let Ok(Some(lowered)) =
        super::w8_trig_attacks::lower_w8_attack_trigger(schema_version, ability)
        && lowered.is_lossless_native()
    {
        return lowered.into_native_ability_kind().map(Some);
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

fn lower_self_enter_tapped_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if ability.event != "permanent.enter.self"
        || !eligible_shell(
            ability,
            &["battlefield"],
            !allow_modal,
            true,
            false,
            false,
            false,
            false,
        )
    {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(None);
    };
    let Some(tapped) = parse_bool_flag(condition, "tapped") else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(tapped),
                ..ObjectPredicate::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        false,
        None,
        None,
    )
    .map(Some)
}

fn lower_counter_removed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "counter.removed" || ability.has_coverage(COVERAGE_BATCH) {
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
    let mut seen_before_gt_zero = false;
    let mut seen_after_eq_zero = false;
    let mut seen_amount_pos = false;
    for clause in clauses {
        if let Some(val) = is_atom(clause, "counter_before", "gt")
            && exact_i32_value(val) == Some(0)
        {
            if seen_before_gt_zero {
                return Ok(None);
            }
            seen_before_gt_zero = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "counter_after", "eq")
            && exact_i32_value(val) == Some(0)
        {
            if seen_after_eq_zero {
                return Ok(None);
            }
            seen_after_eq_zero = true;
            continue;
        }
        if is_atom(clause, "amount", "gt").and_then(exact_i32_value) == Some(0)
            || is_atom(clause, "amount", "gte").and_then(exact_i32_value) == Some(1)
        {
            if seen_amount_pos {
                return Ok(None);
            }
            seen_amount_pos = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "counter_name", "eq")
            .or_else(|| is_atom(clause, "counter", "eq"))
        {
            if counter.is_some() {
                return Ok(None);
            }
            let Some(name) = val.as_str().and_then(parse_normalized_counter_name) else {
                return Err(LoweringError::native(
                    "counter_removed trigger counter name must be normalized lowercase ASCII",
                ));
            };
            counter = Some(name);
            continue;
        }
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    if seen_before_gt_zero != seen_after_eq_zero {
        return Ok(None);
    }
    let last_only = seen_before_gt_zero && seen_after_eq_zero;
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::Other {
        acc.predicate.exclude_source = false;
    }
    if acc.predicate.validate().is_err() {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::CounterRemoved {
            subject,
            predicate: acc.predicate,
            counter,
            last_only,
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
    if !matches!(
        ability.event.as_str(),
        "counter.placed" | "counter.added" | "counter.put"
    ) || ability.has_coverage(COVERAGE_BATCH)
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
    let mut seen_amount_gte_one = false;
    let amount_gte_one = json!({"field": "amount", "op": "gte", "value": 1});
    for clause in clauses {
        if ability.event == "counter.put" && json_exact_eq(clause, &amount_gte_one) {
            if seen_amount_gte_one {
                return Ok(None);
            }
            seen_amount_gte_one = true;
            continue;
        }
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

fn lower_spell_cast_or_copy_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "spell.cast_or_copy" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let mut subject = SubjectRelation::Any;
    let mut saw_subject = false;
    let mut copies_only = false;
    let mut saw_copied = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if json_exact_eq(clause, &other_card) {
            if saw_subject {
                return Ok(None);
            }
            subject = SubjectRelation::Other;
            saw_subject = true;
        } else if is_truthy_atom(clause, "copied_from_stack", true) {
            if saw_copied {
                return Ok(None);
            }
            copies_only = true;
            saw_copied = true;
        } else {
            remaining.push(clause);
        }
    }
    let Some(predicate) = lower_spell_cast_clauses(&remaining, schema_version) else {
        return Ok(None);
    };
    build_subscription(
        SourceRoster::Battlefield,
        Timing::SpellCastOrCopy {
            subject,
            predicate,
            copies_only,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_turned_face_up_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "permanent.turned_face_up" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let other_card = json!({"field": "card", "op": "ne", "value": "$source.ref"});
    let mut subject: Option<SubjectRelation> = None;
    let mut actor: Option<PlayerRelation> = None;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if json_exact_eq(clause, &source_object_clause()) {
            if subject.is_some() {
                return Ok(None);
            }
            subject = Some(SubjectRelation::Source);
        } else if json_exact_eq(clause, &other_card) {
            if subject.is_some() {
                return Ok(None);
            }
            subject = Some(SubjectRelation::Other);
        } else if let Some(rel) = parse_player_relation(clause, "turn_face_up_actor") {
            if actor.is_some() {
                return Ok(None);
            }
            actor = Some(rel);
        } else {
            remaining.push(clause);
        }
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
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in remaining {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::TurnedFaceUp {
            subject: subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            actor: actor.unwrap_or(PlayerRelation::Any),
        },
        cardinality: Cardinality::EachMember,
        limit,
        intervening: None,
    };
    super::face_down::validate_turned_face_up_trigger(schema_version, &subscription)?;
    Ok(Some(AbilityKind::Triggered {
        event: TriggerEvent::Subscription(subscription),
    }))
}

fn lower_sacrificed_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "permanent.sacrificed" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(limit) = parse_zone_limit(ZoneTiming::Leave, non_null_opt(&ability.trigger_limit))
    else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let own_turn_clause =
        json!({"field": "source_controller_is_active_player", "op": "eq", "value": true});
    let mut previous_controller: Option<PlayerRelation> = None;
    let mut during_own_turn = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "previous_controller") {
            if previous_controller.is_some() {
                return Ok(None);
            }
            previous_controller = Some(rel);
        } else if json_exact_eq(clause, &own_turn_clause) {
            if during_own_turn {
                return Ok(None);
            }
            during_own_turn = true;
        } else {
            remaining.push(clause);
        }
    }
    let fields = PredicateFields {
        controller_fields: &[],
        types: "types",
        subtypes: "subtypes",
        colors: "colors",
        keywords: "keywords",
        supertypes: "supertypes",
        power: "power",
        token: "token",
        mana_value: Some("mana_value"),
        card_subject: true,
        from_battlefield_noop: true,
        zone_mode: Some(ZoneTiming::Leave),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in remaining {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.subject.is_none()
            && acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_zone_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return Ok(None);
    }
    if !acc.predicate.any_of.is_empty() && acc.subject.is_some() {
        return Ok(None);
    }
    let subject = acc.subject.unwrap_or(SubjectRelation::Any);
    if subject == SubjectRelation::OwnedCommander {
        return Ok(None);
    }
    build_subscription(
        SourceRoster::Battlefield,
        Timing::Sacrificed {
            subject,
            predicate: acc.predicate,
            previous_controller: previous_controller.unwrap_or(PlayerRelation::Any),
            token: acc.token,
            during_own_turn,
        },
        false,
        limit,
        None,
    )
    .map(Some)
}

fn lower_leave_graveyard_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "card.leave_graveyard" {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let clauses = conjuncts(condition_opt(ability));
    if condition_opt(ability).is_some() && clauses.is_empty() {
        return Ok(None);
    }
    let own_turn_clause =
        json!({"field": "source_controller_is_active_player", "op": "eq", "value": true});
    let mut owner: Option<PlayerRelation> = None;
    let mut active_player_only = false;
    let mut remaining = Vec::with_capacity(clauses.len());
    for clause in clauses {
        if let Some(rel) = parse_player_relation(clause, "owner") {
            if owner.is_some() {
                return Ok(None);
            }
            owner = Some(rel);
        } else if json_exact_eq(clause, &own_turn_clause) {
            if active_player_only {
                return Ok(None);
            }
            active_player_only = true;
        } else {
            remaining.push(clause);
        }
    }
    let fields = PredicateFields {
        controller_fields: &[],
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
    let mut acc = PredicateAccumulator::new(vec![Zone::Graveyard], None);
    for clause in remaining {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return Ok(None);
        }
    }
    // Preserve exact batch semantics; Subscription::validate() governs whether
    // Cardinality::OneOrMore is accepted on Timing::LeaveGraveyard.
    let aggregate = ability.has_coverage(COVERAGE_BATCH);
    build_subscription(
        SourceRoster::Battlefield,
        Timing::LeaveGraveyard {
            owner: owner.unwrap_or(PlayerRelation::Any),
            predicate: acc.predicate,
            active_player_only,
        },
        aggregate,
        limit,
        None,
    )
    .map(Some)
}

fn lower_v6_event_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    if ability.has_coverage(COVERAGE_INTERVENING) {
        return lower_v6_attack_subscription(schema_version, ability);
    }
    match ability.event.as_str() {
        "spell.cast" => lower_spell_cast_subscription(schema_version, ability),
        "spell.cast_or_copy" => lower_spell_cast_or_copy_subscription(schema_version, ability),
        "creature.attacks" => lower_v6_attack_subscription(schema_version, ability),
        "card.discarded" => lower_discard_subscription(schema_version, ability),
        "life.gained" | "life.lost" | "life.change" | "life.first_gain" => {
            lower_life_subscription(ability)
        }
        "counter.placed" | "counter.added" | "counter.put" => {
            lower_counter_placed_subscription(schema_version, ability)
        }
        "counter.removed" => lower_counter_removed_subscription(schema_version, ability),
        "attachment.changed" | "attachment.attach" | "attachment.unattach"
        | "attachment.unattached" => lower_attachment_subscription(schema_version, ability),
        "permanent.turned_face_up" => lower_turned_face_up_subscription(schema_version, ability),
        "permanent.sacrificed" => lower_sacrificed_subscription(schema_version, ability),
        "card.leave_graveyard" => lower_leave_graveyard_subscription(schema_version, ability),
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

fn classify_self_damage_terms(
    is_self_event: bool,
    terms: &[&Value],
    has_limit: bool,
) -> Option<Timing> {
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
    let src_zone_bf = json!({"field": "source_zone", "op": "eq", "value": "battlefield"});
    let src_types_creature =
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]});
    let mut saw_ref = false;
    let mut saw_incarnation = false;
    let mut saw_card = false;
    let mut saw_source_zone = false;
    let mut saw_source_types = false;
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
        } else if combat == Some(true) && json_exact_eq(term, &src_zone_bf) {
            if saw_source_zone {
                return None;
            }
            saw_source_zone = true;
            source_indices.push(i);
        } else if combat == Some(true) && json_exact_eq(term, &src_types_creature) {
            if saw_source_types {
                return None;
            }
            saw_source_types = true;
            source_indices.push(i);
        }
    }
    let has_identity_anchor = saw_ref || saw_incarnation || saw_card;
    if is_self_event {
        if (saw_ref as usize + saw_incarnation as usize + saw_card as usize) > 2 {
            return None;
        }
    } else if !has_identity_anchor || (saw_card && (saw_ref || saw_incarnation)) {
        return None;
    }

    let rest: Vec<&Value> = terms
        .iter()
        .copied()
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
    classify_self_damage_terms(is_self_event, &terms, has_limit)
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
    let raw_terms = conjuncts(condition_opt(ability));
    if !(4..=7).contains(&raw_terms.len()) {
        return None;
    }
    let mut terms = Vec::with_capacity(raw_terms.len());
    let mut seen_amount_gte_one = false;
    for term in raw_terms {
        if is_atom(term, "amount", "gte").and_then(exact_i32_value) == Some(1) {
            if seen_amount_gte_one {
                return None;
            }
            seen_amount_gte_one = true;
            continue;
        }
        terms.push(term);
    }
    if !(4..=6).contains(&terms.len()) {
        return None;
    }
    let expected_full = [
        json!({"field": "source_controller", "op": "eq", "value": "$source.controller"}),
        json!({"field": "source_zone", "op": "eq", "value": "battlefield"}),
        json!({"field": "target_kind", "op": "eq", "value": "player"}),
        json!({"field": "combat", "op": "truthy", "value": true}),
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]}),
    ];
    let expected_no_zone = [
        json!({"field": "source_controller", "op": "eq", "value": "$source.controller"}),
        json!({"field": "target_kind", "op": "eq", "value": "player"}),
        json!({"field": "combat", "op": "truthy", "value": true}),
        json!({"field": "source_types", "op": "contains_any", "value": ["creature"]}),
    ];
    if all_exact(&terms, &expected_full) || all_exact(&terms, &expected_no_zone) {
        return Some(Timing::ControlledCombatDamageToPlayer {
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
    if !all_exact(&rest, &expected_full) && !all_exact(&rest, &expected_no_zone) {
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

fn classify_v6_block(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<Timing>> {
    if ability.event == "creature.becomes_blocked" {
        if ability.has_coverage(COVERAGE_BATCH) {
            return Ok(None);
        }
        return Ok(condition_opt(ability)
            .filter(|condition| json_exact_eq(condition, &source_object_clause()))
            .map(|_| Timing::Block {
                subject: BlockSubject::SourceBecomesBlocked,
            }));
    }
    if ability.event != "creature.blocks" || ability.has_coverage(COVERAGE_BATCH) {
        return Ok(None);
    }
    let Some(condition) = condition_opt(ability) else {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::Any,
        }));
    };
    if json_exact_eq(condition, &controller_clause()) {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::Controlled,
        }));
    }
    let attached_block = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
    if json_exact_eq(condition, &attached_block) {
        return Ok(Some(Timing::Block {
            subject: BlockSubject::AttachedCreature,
        }));
    }
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return Ok(None);
    }
    let src = source_object_clause();
    let src_count = clauses
        .iter()
        .filter(|clause| json_exact_eq(clause, &src))
        .count();
    if src_count != 1 || clauses.len() < 2 {
        return Ok(None);
    }
    let blocked_attacker_clause = json!({
        "field": "blocked_attacker",
        "op": "truthy",
        "value": true,
    });
    let mut saw_blocked_attacker = false;
    let mut attacker: Option<ObjectPredicate> = None;
    for clause in clauses {
        if json_exact_eq(clause, &src) {
            continue;
        }
        if json_exact_eq(clause, &blocked_attacker_clause) {
            if saw_blocked_attacker {
                return Ok(None);
            }
            saw_blocked_attacker = true;
            continue;
        }
        if let Some(val) = is_atom(clause, "blocked_attacker_keywords", "contains_any") {
            if attacker.is_some() {
                return Ok(None);
            }
            let Some(arr) = val.as_array() else {
                return Ok(None);
            };
            if arr.len() != 1 {
                return Ok(None);
            }
            let Some(kw_raw) = arr[0].as_str() else {
                return Ok(None);
            };
            let Ok(keyword) = parse_keyword(kw_raw) else {
                return Ok(None);
            };
            attacker = Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                keywords_all: vec![keyword],
                ..ObjectPredicate::default()
            });
            continue;
        }
        if let Some(map) = clause.as_object()
            && has_exact_keys(map, &["field", "op", "value", "query"])
            && map.get("field").and_then(Value::as_str) == Some("block_counterpart_matches")
            && map.get("op").and_then(Value::as_str) == Some("eq")
            && map.get("value").and_then(Value::as_bool) == Some(true)
        {
            if attacker.is_some() {
                return Ok(None);
            }
            let query = &map["query"];
            let predicate = lower_object_predicate_ext(
                query,
                Some(&[Zone::Battlefield]),
                None,
                None,
                schema_version,
                false,
                true,
                false,
            )?;
            attacker = Some(predicate);
            continue;
        }
        return Ok(None);
    }
    if !saw_blocked_attacker && attacker.is_none() {
        return Ok(None);
    }
    Ok(Some(Timing::BlockPair { attacker }))
}

fn classify_self_blocks_or_becomes_blocked_multi(ability: &AbilityIR) -> Option<Timing> {
    if !matches!(
        ability.event.as_str(),
        "creature.blocks" | "creature.becomes_blocked"
    ) || ability.has_coverage(COVERAGE_BATCH)
        || !(ability.has_coverage(COVERAGE_MULTI_EVENT)
            || ability.has_coverage(COVERAGE_FRAGMENT))
    {
        return None;
    }
    let map = condition_opt(ability)?.as_object()?;
    if !has_exact_keys(map, &["event_subscriptions"]) {
        return None;
    }
    let entries = map.get("event_subscriptions")?.as_array()?;
    if entries.len() != 2 {
        return None;
    }
    let src = source_object_clause();
    let mut saw_blocks = false;
    let mut saw_becomes_blocked = false;
    for entry in entries {
        let entry_map = entry.as_object()?;
        if !has_exact_keys(entry_map, &["event", "condition"])
            || !json_exact_eq(&entry_map["condition"], &src)
        {
            return None;
        }
        match entry_map["event"].as_str()? {
            "creature.blocks" if !saw_blocks => saw_blocks = true,
            "creature.becomes_blocked" if !saw_becomes_blocked => saw_becomes_blocked = true,
            _ => return None,
        }
    }
    (saw_blocks && saw_becomes_blocked).then_some(Timing::Block {
        subject: BlockSubject::SourceBlocksOrBecomesBlocked,
    })
}

fn lower_combat_trigger_extension(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    let raw_limit = non_null_opt(&ability.trigger_limit);
    let has_limit = raw_limit.is_some();
    let has_targets = non_null_opt(&ability.target_schema).is_some();
    if ability.has_coverage(COVERAGE_INTERVENING) {
        if schema_version < 6
            || !ability.has_coverage(COVERAGE_PUBLIC_STATE_INTERVENING)
            || ability.has_coverage(COVERAGE_BATCH)
            || !matches!(ability.event.as_str(), "damage.dealt.self" | "damage.dealt")
        {
            return Ok(None);
        }
        let clauses = conjuncts(condition_opt(ability));
        let semantic_indices: Vec<usize> = clauses
            .iter()
            .enumerate()
            .filter_map(|(i, clause)| {
                (clause.get("field").and_then(Value::as_str)
                    == Some("fixed_public_state_condition"))
                .then_some(i)
            })
            .collect();
        if semantic_indices.len() != 1 {
            return Ok(None);
        }
        let semantic_idx = semantic_indices[0];
        let Some(raw) = fixed_public_condition(clauses[semantic_idx], QUERY_CONDITION_KEYS) else {
            return Ok(None);
        };
        let Some(guard) = parse_battlefield_count_intervening(schema_version, raw)? else {
            return Ok(None);
        };
        let rest: Vec<&Value> = clauses
            .into_iter()
            .enumerate()
            .filter_map(|(i, clause)| (i != semantic_idx).then_some(clause))
            .collect();
        let Some(timing) =
            classify_self_damage_terms(ability.event == "damage.dealt.self", &rest, has_limit)
        else {
            return Ok(None);
        };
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
        return build_subscription(SourceRoster::Battlefield, timing, false, limit, Some(guard))
            .map(Some);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_self_block(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if schema_version < 6 {
        return Ok(None);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_self_blocks_or_becomes_blocked_multi(ability)
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
    }
    if !has_limit
        && !has_targets
        && let Some(timing) = classify_v6_block(schema_version, ability)?
    {
        return build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some);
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

fn lower_multi_event_zone_timing(
    schema_version: u16,
    event: &str,
    condition: &Value,
) -> Option<(u8, Timing)> {
    if schema_version < 6 {
        return None;
    }
    let (stage, transition) = match event {
        "permanent.enter" => (0u8, ZoneTiming::Enter),
        "creature.dies" => (1u8, ZoneTiming::Dies),
        "permanent.leave" => (1u8, ZoneTiming::Leave),
        "permanent.graveyard" => (1u8, ZoneTiming::PutIntoGraveyard),
        _ => return None,
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return None;
    }
    let is_departure = matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    );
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
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], None);
    for clause in clauses {
        if !acc.apply_clause(clause, &fields, schema_version) {
            return None;
        }
    }
    acc.predicate.validate().ok()?;
    Some((
        stage,
        Timing::Zone {
            transition,
            subject: acc.subject.unwrap_or(SubjectRelation::Any),
            predicate: acc.predicate,
            token: acc.token,
            mana_value_at_most: acc.mana_value_at_most,
            equipped: None,
        },
    ))
}

fn multi_event_timing(schema_version: u16, event: &str, condition: &Value) -> Option<(u8, Timing)> {
    let source_obj = source_object_clause();
    let owned_cmd_enter = json!({"field": "owned_commander_entered", "op": "truthy", "value": true});
    let owned_cmd_attack =
        json!({"field": "owned_commander_declared_attack", "op": "truthy", "value": true});
    let attached_card = json!({
        "field": "source_attachment_target_ref",
        "op": "eq",
        "value": "$context.card",
    });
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
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "creature.dies" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "permanent.leave" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
        "permanent.graveyard" if schema_version >= 6 => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    1,
                    Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                ))
            } else {
                lower_multi_event_zone_timing(schema_version, event, condition)
            }
        }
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
            } else if schema_version >= 6 && json_exact_eq(condition, &attached_card) {
                Some((
                    2,
                    Timing::Attack {
                        subject: AttackSubject::AttachedCreature,
                    },
                ))
            } else {
                None
            }
        }
        "creature.blocks" => {
            if json_exact_eq(condition, &source_obj) {
                Some((
                    3,
                    Timing::Block {
                        subject: BlockSubject::Source,
                    },
                ))
            } else if schema_version >= 6 && json_exact_eq(condition, &attached_card) {
                Some((
                    3,
                    Timing::Block {
                        subject: BlockSubject::AttachedCreature,
                    },
                ))
            } else {
                None
            }
        }
        _ => None,
    }
}

fn lower_v5_multi_event(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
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
        || !(ability.has_coverage(COVERAGE_MULTI_EVENT)
            || ability.has_coverage(COVERAGE_FRAGMENT))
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
        let Some((stage, timing)) =
            multi_event_timing(schema_version, event, &entry_map["condition"])
        else {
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

fn lower_v5_timing(
    schema_version: u16,
    is_equipment: bool,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.active_zone != "battlefield" || non_null_opt(&ability.trigger_limit).is_some() {
        return Ok(None);
    }
    if let Some(multi) = lower_v5_multi_event(schema_version, ability)? {
        return Ok(Some(multi));
    }
    let has_targets = non_null_opt(&ability.target_schema).is_some();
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
        "creature.attacks" => {
            let equipped_attack = json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card",
            });
            if json_exact_eq(condition, &equipped_attack) {
                let subject = if is_equipment {
                    AttackSubject::EquippedCreature
                } else if schema_version >= 6 {
                    AttackSubject::AttachedCreature
                } else {
                    return Ok(None);
                };
                return build_subscription(
                    SourceRoster::Battlefield,
                    Timing::Attack { subject },
                    false,
                    None,
                    None,
                )
                .map(Some);
            }
        }
        "damage.dealt" => {
            if !is_equipment {
                return Ok(None);
            }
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
        _ if has_targets => return Ok(None),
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
    } else if matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    )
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
    if transition == ZoneTiming::PutIntoGraveyard && schema_version < 6 {
        return Ok(None);
    }
    let condition = condition_opt(ability);
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return Ok(None);
    }

    let is_departure = matches!(
        transition,
        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
    );
    let self_identity_clause =
        json!({"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"});
    let mut seen_self_ref = false;
    let mut seen_self_identity = false;
    let mut filtered_clauses = Vec::with_capacity(clauses.len());
    if fixed_subject.is_some() && fixed_subject != Some(SubjectRelation::Source) && condition.is_some() {
        return Ok(None);
    }
    for clause in clauses {
        if fixed_subject == Some(SubjectRelation::Source) {
            if json_exact_eq(clause, &source_object_clause()) {
                if seen_self_ref {
                    return Ok(None);
                }
                seen_self_ref = true;
                continue;
            }
            if is_departure && json_exact_eq(clause, &self_identity_clause) {
                if seen_self_identity {
                    return Ok(None);
                }
                seen_self_identity = true;
                continue;
            }
        }
        filtered_clauses.push(clause);
    }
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
        card_subject: fixed_subject.is_none(),
        from_battlefield_noop: is_departure,
        zone_mode: Some(transition),
    };
    let mut acc = PredicateAccumulator::new(vec![Zone::Battlefield], fixed_subject);
    if let Some(card_type) = required_type {
        acc.predicate.types_all.push(card_type);
    }
    for clause in filtered_clauses {
        if is_departure
            && fixed_subject.is_none()
            && json_exact_eq(clause, &self_identity_clause)
        {
            if seen_self_identity {
                return Ok(None);
            }
            seen_self_identity = true;
            continue;
        }
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if fixed_subject.is_none()
            && acc.subject.is_none()
            && acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_zone_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return Ok(None);
    }
    if !acc.predicate.any_of.is_empty() && acc.subject.is_some() {
        return Ok(None);
    }
    if seen_self_identity
        && acc.subject != Some(SubjectRelation::Source)
        && fixed_subject != Some(SubjectRelation::Source)
    {
        return Ok(None);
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

fn step_relation_clauses(schema_version: u16, clauses: &[&Value]) -> Option<(StepPlayer, Step)> {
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
            } else if schema_version >= 6 && step_name == "end" {
                direct_step = Some(Step::End);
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
            } else if schema_version >= 6
                && let Some(val) = is_atom(clause, "active_player", "eq")
                && val.as_str() == Some("$source.controller")
            {
                relation = Some(StepPlayer::Controller(PlayerRelation::Controller));
            } else if schema_version >= 6
                && let Some(val) = is_atom(clause, "active_player", "ne")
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

fn step_relation(schema_version: u16, condition: Option<&Value>) -> Option<(StepPlayer, Step)> {
    let clauses = conjuncts(condition);
    step_relation_clauses(schema_version, &clauses)
}

fn parse_battlefield_count_intervening(
    schema_version: u16,
    raw: &Map<String, Value>,
) -> LoweringResult<Option<InterveningCondition>> {
    let kind = raw.get("kind").and_then(Value::as_str);
    if !matches!(kind, Some("query_count_at_most" | "query_count_at_least"))
        || exact_i32_value(&raw["schema_version"]) != Some(2)
        || !raw["predicate"].is_null()
    {
        return Ok(None);
    }
    let Some(bound) = exact_nonneg_i32_value(&raw["amount"]) else {
        return Ok(None);
    };
    let quantity = lower_public_query(&raw["quantity"], schema_version)?;
    if quantity.domain != QueryDomain::Battlefield {
        return Ok(None);
    }
    Ok(Some(if kind == Some("query_count_at_most") {
        InterveningCondition::BattlefieldCountAtMost {
            quantity,
            maximum: bound,
        }
    } else {
        InterveningCondition::BattlefieldCountAtLeast {
            quantity,
            minimum: bound,
        }
    }))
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
        let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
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
        if let Some(raw_shape) = fixed_source_counter_shape(clauses[semantic_idx])
            && let Some(kind) = raw_shape.get("kind").and_then(Value::as_str)
            && UNSUPPORTED_UPKEEP_GAME_WIN_KINDS.contains(&kind)
        {
            return Err(LoweringError::native(format!(
                "upkeep intervening condition `{kind}` requires a new events::InterveningCondition variant"
            )));
        }
        return Ok(None);
    };
    let Some(stage) = step_relation_clauses(schema_version, &step_clauses) else {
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
    if let Some(guard) = parse_battlefield_count_intervening(schema_version, raw)? {
        return Ok(Some((stage, guard)));
    }
    if matches!(kind, Some("query_count_at_most" | "query_count_at_least"))
        && exact_i32_value(&raw["schema_version"]) == Some(2)
        && raw["predicate"].is_null()
        && exact_nonneg_i32_value(&raw["amount"]).is_some()
    {
        return Ok(None);
    }
    let guard = lower_creature_power_exists(raw, schema_version, false)?;
    Ok(guard.map(|g| (stage, g)))
}

fn lower_step_or_draw_subscription(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let schema_version = ctx.schema_version;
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
        let (stage, intervening) = match step_relation(schema_version, condition) {
            Some(stage) => (stage, None),
            None => match intervening_step(schema_version, condition)? {
                Some((stage, guard)) => (stage, Some(guard)),
                None => {
                    if schema_version >= 6
                        && let super::w8_trig_step_begin::StepBeginClassification::Lowered(kind) =
                            super::w8_trig_step_begin::classify_step_begin_w8(ctx, ability)
                    {
                        return Ok(Some(kind));
                    }
                    return Ok(None);
                }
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

fn lower_zone_any_of_clause(
    node: &Value,
    fields: &PredicateFields<'_>,
    schema_version: u16,
) -> Option<Vec<ObjectPredicate>> {
    if schema_version < 6 {
        return None;
    }
    if lower_union(node, &[fields.types, fields.subtypes], schema_version).is_some() {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let list = map.get("any")?.as_array()?;
    if list.is_empty() || list.len() > MAX_ANY_OF_BRANCHES {
        return None;
    }
    let branch_fields = PredicateFields {
        controller_fields: fields.controller_fields,
        types: fields.types,
        subtypes: fields.subtypes,
        colors: fields.colors,
        keywords: fields.keywords,
        supertypes: fields.supertypes,
        power: fields.power,
        token: fields.token,
        // Fail closed on mana_value inside zone any_of branches (no per-branch lookback).
        mana_value: None,
        card_subject: fields.card_subject,
        from_battlefield_noop: fields.from_battlefield_noop,
        // Branch mode stores `token` on `predicate.token` and `card eq/ne $source.ref`
        // on `predicate.is_source` / `predicate.exclude_source`.
        zone_mode: None,
    };
    let mut branches = Vec::with_capacity(list.len());
    for branch_node in list {
        let mut branch_clauses = Vec::new();
        if !flatten_conjuncts(branch_node, 8, &mut branch_clauses) || branch_clauses.is_empty() {
            return None;
        }
        let mut acc = PredicateAccumulator::new_any_of_branch(vec![Zone::Battlefield]);
        for clause in branch_clauses {
            if !acc.apply_clause(clause, &branch_fields, schema_version) {
                return None;
            }
        }
        if acc.predicate.validate().is_err() {
            return None;
        }
        branches.push(acc.predicate);
    }
    Some(branches)
}

fn lower_spell_cast_any_of_clause(
    node: &Value,
    fields: &PredicateFields<'_>,
    schema_version: u16,
) -> Option<Vec<ObjectPredicate>> {
    if schema_version < 6 {
        return None;
    }
    if lower_union(node, &[fields.types, fields.subtypes], schema_version).is_some() {
        return None;
    }
    let map = node.as_object()?;
    if map.len() != 1 {
        return None;
    }
    let list = map.get("any")?.as_array()?;
    if list.is_empty() || list.len() > MAX_ANY_OF_BRANCHES {
        return None;
    }
    let mut branches = Vec::with_capacity(list.len());
    for branch_node in list {
        let mut branch_clauses = Vec::new();
        if !flatten_conjuncts(branch_node, 8, &mut branch_clauses) || branch_clauses.is_empty() {
            return None;
        }
        let mut acc = PredicateAccumulator::new(vec![Zone::Stack], None);
        for clause in branch_clauses {
            if !acc.apply_clause(clause, fields, schema_version) || acc.seen_token {
                return None;
            }
        }
        if acc.predicate.validate().is_err() {
            return None;
        }
        branches.push(acc.predicate);
    }
    Some(branches)
}

fn lower_spell_cast_clauses(clauses: &[&Value], schema_version: u16) -> Option<ObjectPredicate> {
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
    for &clause in clauses {
        if acc.apply_clause(clause, &fields, schema_version) {
            continue;
        }
        if acc.predicate.any_of.is_empty()
            && let Some(branches) = lower_spell_cast_any_of_clause(clause, &fields, schema_version)
        {
            acc.predicate.any_of = branches;
            continue;
        }
        return None;
    }
    acc.predicate.validate().ok()?;
    Some(acc.predicate)
}

fn lower_spell_cast_predicate(
    schema_version: u16,
    condition: Option<&Value>,
) -> Option<ObjectPredicate> {
    let clauses = conjuncts(condition);
    if condition.is_some() && clauses.is_empty() {
        return None;
    }
    lower_spell_cast_clauses(&clauses, schema_version)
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
                "permanent.enter.self"
                    | "creature.attacks"
                    | "creature.attacks.self"
                    | "spell.cast"
                    | "land.enter"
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
    if (ability.event == "creature.attacks"
        && condition.is_some_and(|c| json_exact_eq(c, &source_object_clause())))
        || (ability.event == "creature.attacks.self"
            && (condition.is_none()
                || condition.is_some_and(|c| json_exact_eq(c, &source_object_clause()))))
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
            if extended
                && condition.is_none()
                && ability.template_id() == Some("fixed-typed-effect-public-attack-trigger-v1")
                && ability.has_coverage("fixed-typed-event-effect-trigger")
                && ability.has_coverage("trigger-event-normalized-public-action")
            {
                return Ok(Some(AbilityKind::Triggered {
                    event: TriggerEvent::Attacked {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                    },
                }));
            }
            let Some(clauses) = controller_conjuncts(condition) else {
                // Allow opponent / any controller with qualified attacker characteristics.
                let all_clauses = conjuncts(condition);
                return Ok(lower_attack_predicate(&all_clauses, schema_version)
                    .or_else(|| lower_bare_attack_predicate(&all_clauses, schema_version))
                    .map(|predicate| AbilityKind::Triggered {
                        event: TriggerEvent::Attacked { predicate },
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
            Ok(lower_attack_predicate(&all_clauses, schema_version)
                .or_else(|| lower_bare_attack_predicate(&all_clauses, schema_version))
                .map(|predicate| AbilityKind::Triggered {
                    event: TriggerEvent::Attacked { predicate },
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
        assert!(run_lower(6, &self_or_ench).unwrap().is_some());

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
        assert!(run_lower(6, &player_or_battle).unwrap().is_some());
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

        let saga_record = CardRecord {
            type_line: "Enchantment — Saga".to_string(),
            ..CardRecord::default()
        };
        let saga_program = CardProgram::default();
        let saga_ctx = LoweringContext::new(&saga_record, &saga_program, 6);
        assert_eq!(
            lower_trigger(
                &saga_ctx,
                &make_ability("saga.chapter.1", "battlefield", None, &[])
            )
            .unwrap()
            .unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SagaChapter { chapter: 1 },
            }
        );
        let saga_ctx_v5 = LoweringContext::new(&saga_record, &saga_program, 5);
        assert!(
            lower_trigger(
                &saga_ctx_v5,
                &make_ability("saga.chapter.1", "battlefield", None, &[])
            )
            .is_err()
        );
        assert!(
            lower_trigger(
                &saga_ctx,
                &make_ability("saga.chapter.1_2", "battlefield", None, &[])
            )
            .is_err()
        );
        assert!(
            lower_trigger(
                &saga_ctx,
                &make_ability("saga.chapter.0", "battlefield", None, &[])
            )
            .is_err()
        );
        assert!(run_lower(6, &make_ability("saga.chapter.1", "battlefield", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("card.cycled", "battlefield", None, &[])).is_err());
        assert_eq!(
            run_lower(6, &make_ability("card.discarded.self", "exile", None, &[]))
                .unwrap()
                .unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfCardDiscarded,
            }
        );
        assert!(run_lower(6, &make_ability("card.discarded.self", "hand", None, &[])).is_err());
        assert!(run_lower(5, &make_ability("card.discarded.self", "exile", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("card.discarded.batch", "battlefield", None, &[])).is_err());
        assert!(run_lower(6, &make_ability("permanent.exiled", "battlefield", None, &[])).is_err());
    }

    #[test]
    fn targeted_multi_event_and_equipped_triggers_lower_on_v5() {
        let mut inferno_titan = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "creature.attacks", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_MULTI_EVENT],
        );
        inferno_titan.target_schema = Some(json!({"kind": "any"}));
        assert!(matches!(
            run_lower(5, &inferno_titan).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(ref subs)
            } if subs.len() == 2
        ));

        let equip_rec = CardRecord {
            type_line: "Artifact — Equipment".to_string(),
            ..CardRecord::default()
        };
        let equip_prog = CardProgram::default();
        let equip_ctx = LoweringContext::new(&equip_rec, &equip_prog, 5);

        let mut ultima_weapon = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "field": "source_attachment_target_ref",
                "op": "eq",
                "value": "$context.card",
            })),
            &[],
        );
        ultima_weapon.target_schema = Some(json!({"kind": "creature"}));
        assert_eq!(
            lower_trigger(&equip_ctx, &ultima_weapon).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::EquippedCreature,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let mut sword_hit = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                ]
            })),
            &[],
        );
        sword_hit.target_schema = Some(json!({"kind": "card"}));
        assert_eq!(
            lower_trigger(&equip_ctx, &sword_hit).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::EquippedCombatDamageToPlayer,
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Adjacent rejection: Echo still refuses targeted envelopes.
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
    fn spell_cast_any_of_and_excluded_subtypes_colors_lower_on_v6() {
        let historic = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"field": "subtypes", "op": "contains_any", "value": ["saga"]},
                        {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
                        {"field": "types", "op": "contains_any", "value": ["artifact"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        let lowered = run_lower(6, &historic).unwrap().expect("historic spell lowers on v6");
        assert_eq!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        controller: ControllerRelation::ContextController,
                        any_of: vec![
                            ObjectPredicate {
                                zones: vec![Zone::Stack],
                                subtypes_any: vec!["saga".to_string()],
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Stack],
                                legendary: Some(true),
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Stack],
                                types_all: vec![CardType::Artifact],
                                ..ObjectPredicate::default()
                            },
                        ],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(5, &historic).unwrap().is_none());

        let mut sarah_jane = historic.clone();
        sarah_jane.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert!(matches!(
            run_lower(6, &sarah_jane).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::SpellCast { subject: SubjectRelation::Any, ref predicate },
                    limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
                    ..
                })
            } if predicate.any_of.len() == 3
        ));

        let noncreature_or_dragon = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
                        {"field": "subtypes", "op": "contains_any", "value": ["dragon"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &noncreature_or_dragon).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast { ref predicate }
            } if predicate.any_of.len() == 2
                && predicate.any_of[0].types_none == [CardType::Creature]
                && predicate.any_of[1].subtypes_any == ["dragon".to_string()]
        ));

        // Adjacent rejection: token inside any_of branch is not on CharacteristicFacts.
        let bad_any_token = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "types", "op": "contains_any", "value": ["artifact"]},
                    {"field": "token", "op": "eq", "value": true},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &bad_any_token).unwrap().is_none());

        // Excluded color and excluded subtype (v6+).
        let nonblack_spell = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"not": {"field": "colors", "op": "contains_any", "value": ["B"]}})),
            &[],
        );
        assert_eq!(
            run_lower(6, &nonblack_spell).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCast {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Stack],
                        colors_none: vec![ManaColor::Black],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(5, &nonblack_spell).unwrap().is_none());

        let nonblack_colorless_rejected = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"not": {"field": "colors", "op": "contains_any", "value": ["C"]}})),
            &[],
        );
        assert!(run_lower(6, &nonblack_colorless_rejected).unwrap().is_none());

        let non_spirit_dies = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"not": {"field": "subtypes", "op": "contains_any", "value": ["spirit"]}},
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]
            })),
            &[],
        );
        assert!(matches!(
            run_lower(6, &non_spirit_dies).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Other,
                        ref predicate,
                        ..
                    },
                    ..
                })
            } if predicate.subtypes_none == ["spirit".to_string()]
        ));
        assert!(run_lower(5, &non_spirit_dies).unwrap().is_none());
    }

    #[test]
    fn non_counter_step_condition_does_not_misreport_source_counter_error() {
        let felidar = make_ability(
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
                            "amount": 40,
                            "counter_name": null,
                            "kind": "controller_life_at_least",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        let err = run_lower(6, &felidar).unwrap_err();
        assert!(
            err.message.contains("controller_life_at_least"),
            "unexpected error message: {}",
            err.message
        );

        let herbie = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "beginning_combat"},
                    ]},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "kind": "controller_noncreature_spell_cast_count_at_least",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &herbie).unwrap().is_none());
    }

    #[test]
    fn permanent_graveyard_self_covers_plain_persist_and_undying() {
        let plain = make_ability("permanent.graveyard.self", "battlefield", None, &[COVERAGE_FRAGMENT]);
        assert_eq!(
            run_lower(6, &plain).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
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
        assert!(run_lower(5, &plain).is_err());

        let persist = make_ability(
            "permanent.graveyard.self",
            "battlefield",
            Some(json!({
                "counter": "-1/-1",
                "field": "death_return_departed_without_counter",
                "op": "truthy",
            })),
            &[COVERAGE_GRANTED],
        );
        assert_eq!(
            run_lower(6, &persist).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAbsent {
                        counter: "-1/-1".to_string(),
                    }),
                }),
            }
        );

        let undying = make_ability(
            "permanent.graveyard.self",
            "battlefield",
            Some(json!({
                "counter": "+1/+1",
                "field": "death_return_departed_without_counter",
                "op": "truthy",
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &undying).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    intervening: Some(InterveningCondition::SourceCounterAbsent { ref counter }),
                    ..
                }),
            } if counter == "+1/+1"
        ));

        let bad_cond = make_ability(
            "permanent.graveyard.self",
            "battlefield",
            Some(json!({"field": "unknown", "op": "truthy"})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_cond).is_err());
        assert!(run_lower(6, &make_ability("permanent.graveyard.self", "battlefield", None, &[])).is_err());
    }

    #[test]
    fn prowess_storm_and_cascade_keyword_triggers_match_exact_envelopes() {
        let mut prowess = make_ability(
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
        prowess.effects = vec![json!({
            "card": "$source.zone_object",
            "op": "modify_stats_until_end_of_turn",
            "power": 1,
            "toughness": 1,
        })];
        prowess.handlers = vec![json!({
            "event": "spell.cast",
            "handler_id": "ability.trigger.prowess.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "spell_cast_keyword_trigger",
                "value": {"amount": 1, "kind": "prowess", "schema_version": 1},
            },
        })];
        assert_eq!(
            run_lower(6, &prowess).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Prowess,
            }
        );
        assert!(run_lower(5, &prowess).is_err());

        let mut bad_prowess = prowess.clone();
        bad_prowess.handlers[0]["fragment"]["value"]["amount"] = json!(2);
        assert!(run_lower(6, &bad_prowess).is_err());

        let mut storm = make_ability("spell.cast", "stack", None, &[]);
        storm.effects.clear();
        storm.handlers = vec![json!({
            "event": "spell.cast",
            "handler_id": "ability.trigger.storm.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "spell_cast_keyword_trigger",
                "value": {"amount": 1, "kind": "storm", "schema_version": 1},
            },
        })];
        assert_eq!(lower_stack_keyword_trigger(6, &storm).unwrap(), Some(Keyword::Storm));
        assert!(lower_stack_keyword_trigger(5, &storm).is_err());
        assert!(run_lower(6, &storm).unwrap().is_none());

        let mut cascade = make_ability("spell.cast", "stack", None, &[]);
        cascade.effects.clear();
        cascade.handlers = vec![json!({
            "event": "spell.cast",
            "handler_id": "ability.trigger.cascade.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "spell_cast_keyword_trigger",
                "value": {"amount": 1, "kind": "cascade", "schema_version": 1},
            },
        })];
        assert_eq!(
            lower_stack_keyword_trigger(6, &cascade).unwrap(),
            Some(Keyword::Cascade)
        );
        assert!(lower_stack_keyword_trigger(5, &cascade).is_err());
    }

    #[test]
    fn madness_handler_and_life_payment_rejection() {
        let mut ordinary = make_ability("card.discarded.self", "exile", None, &[]);
        ordinary.handlers = vec![json!({
            "event": "card.discarded.self",
            "handler_id": "casting.madness.fixed-mana-trigger.v1",
            "schema_version": 1,
            "requires_complete_card_program": true,
            "madness": {
                "kind": "madness",
                "mana_cost": {"B": 1, "GENERIC": 0},
                "schema_version": 1,
            },
        })];
        assert_eq!(
            run_lower(6, &ordinary).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfCardDiscarded,
            }
        );

        let mut life_paid = ordinary;
        life_paid.handlers[0]["madness"]["additional_costs"] = json!([{"kind": "pay_life", "amount": 8}]);
        assert!(run_lower(6, &life_paid).is_err());
    }

    #[test]
    fn creature_blocks_v6_subjects_and_pairs() {
        let any_blocker = make_ability("creature.blocks", "battlefield", None, &[]);
        assert_eq!(
            run_lower(6, &any_blocker).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::Any,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &any_blocker).unwrap().is_none());

        let controlled = make_ability(
            "creature.blocks",
            "battlefield",
            Some(controller_clause()),
            &[],
        );
        assert!(matches!(
            run_lower(6, &controlled).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Block { subject: BlockSubject::Controlled },
                    ..
                }),
            }
        ));

        let attached = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"})),
            &[],
        );
        assert!(matches!(
            run_lower(6, &attached).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Block { subject: BlockSubject::AttachedCreature },
                    ..
                }),
            }
        ));

        // Perimeter Captain keyword filter has no field on BlockSubject::Controlled yet.
        let defender = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "all": [
                    controller_clause(),
                    {"field": "keywords", "op": "contains_any", "value": ["defender"]},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &defender).unwrap().is_none());

        let pair_flying = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "blocked_attacker_keywords", "op": "contains_any", "value": ["flying"]},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &pair_flying).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::BlockPair {
                        attacker: Some(ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            keywords_all: vec![Keyword::Flying],
                            ..ObjectPredicate::default()
                        }),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let pair_query = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "blocked_attacker", "op": "truthy", "value": true},
                    {
                        "field": "block_counterpart_matches",
                        "op": "eq",
                        "value": true,
                        "query": {
                            "types_all": ["creature"],
                            "colors_none": ["B"],
                            "zones": ["battlefield"],
                        },
                    },
                ]
            })),
            &[],
        );
        assert!(matches!(
            run_lower(6, &pair_query).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::BlockPair { attacker: Some(ref pred) },
                    ..
                }),
            } if pred.types_all == [CardType::Creature] && pred.colors_none == [ManaColor::Black]
        ));

        // Unknown query key fails closed.
        let bad_pair_query = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "block_counterpart_matches",
                        "op": "eq",
                        "value": true,
                        "query": {"zones": ["battlefield"], "bogus_key": true},
                    },
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &bad_pair_query).is_err());
    }

    #[test]
    fn wave4_face_up_sacrificed_leave_gy_magecraft_and_evolve() {
        let face_up = make_ability(
            "permanent.turned_face_up",
            "battlefield",
            Some(json!({"field": "turn_face_up_actor", "op": "eq", "value": "$source.controller"})),
            &[],
        );
        assert_eq!(
            run_lower(6, &face_up).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::TurnedFaceUp {
                        subject: SubjectRelation::Any,
                        predicate: battlefield_predicate(),
                        actor: PlayerRelation::Controller,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(
            run_lower(
                6,
                &make_ability(
                    "permanent.turned_face_up",
                    "graveyard",
                    Some(json!({"field": "controller", "op": "eq", "value": "$source.owner"})),
                    &[],
                ),
            )
            .unwrap()
            .is_none()
        );

        let sac = make_ability(
            "permanent.sacrificed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "token", "op": "eq", "value": false},
                    {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &sac).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Sacrificed {
                        subject: SubjectRelation::Other,
                        predicate: battlefield_predicate(),
                        previous_controller: PlayerRelation::Controller,
                        token: Some(false),
                        during_own_turn: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let leave_gy = make_ability(
            "card.leave_graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
                    {"field": "source_controller_is_active_player", "op": "eq", "value": true},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &leave_gy).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::LeaveGraveyard {
                        owner: PlayerRelation::Controller,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Artifact, CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        active_player_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let magecraft = make_ability(
            "spell.cast_or_copy",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &magecraft).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SpellCastOrCopy {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Stack],
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Instant, CardType::Sorcery],
                            ..ObjectPredicate::default()
                        },
                        copies_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let kalamax = make_ability(
            "spell.cast_or_copy",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["instant"]},
                    {"field": "copied_from_stack", "op": "truthy", "value": true},
                ]
            })),
            &[],
        );
        assert!(matches!(
            run_lower(6, &kalamax).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::SpellCastOrCopy { copies_only: true, .. },
                    ..
                }),
            }
        ));

        let evolve = make_ability(
            "creature.enter",
            "battlefield",
            Some(json!({"field": "evolve_entered_creature_is_larger", "op": "truthy"})),
            &[COVERAGE_GRANTED],
        );
        assert_eq!(
            run_lower(6, &evolve).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::EvolveEntrantLarger),
                }),
            }
        );
        assert!(run_lower(5, &evolve).unwrap().is_none());
    }

    #[test]
    fn multi_event_fragment_and_unfiltered_public_attack_lower_faithfully() {
        let enter_or_attack = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "creature.attacks", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &enter_or_attack).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(ref subs)
            } if subs.len() == 2
        ));

        let attack_or_block = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "creature.attacks", "condition": source_object_clause()},
                    {"event": "creature.blocks", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &attack_or_block).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(ref subs)
            } if subs.len() == 2
        ));

        let untagged_multi = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "creature.attacks", "condition": source_object_clause()},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &untagged_multi).unwrap().is_none());

        let mut any_attack = make_ability(
            "creature.attacks",
            "battlefield",
            None,
            &[
                COVERAGE_FRAGMENT,
                "fixed-typed-event-effect-trigger",
                "trigger-event-normalized-public-action",
            ],
        );
        any_attack.provenance = json!({"template_id": "fixed-typed-effect-public-attack-trigger-v1"});
        assert_eq!(
            run_lower(6, &any_attack).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Attacked {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );

        let mut hidden_cond_attack = make_ability("creature.attacks", "battlefield", None, &[COVERAGE_FRAGMENT]);
        hidden_cond_attack.provenance = json!({"template_id": "p2-b6-14-brazen-blademaster-v1"});
        assert!(run_lower(6, &hidden_cond_attack).unwrap().is_none());
    }

    #[test]
    fn wave8_triggers_blitz_shapes_lower_faithfully() {
        // 1. creature.attacks.self (with or without card == $source.ref)
        let self_attack_ev = make_ability(
            "creature.attacks.self",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &self_attack_ev).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            }
        );
        let self_attack_no_cond =
            make_ability("creature.attacks.self", "battlefield", None, &[COVERAGE_FRAGMENT]);
        assert_eq!(
            run_lower(5, &self_attack_no_cond).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            }
        );
        let self_attack_extra_cond = make_ability(
            "creature.attacks.self",
            "battlefield",
            Some(json!({"field": "attacking_alone", "op": "truthy", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &self_attack_extra_cond).unwrap().is_none());

        // 2. permanent.leave.self / creature.dies.self with redundant source ref & identity & token
        let leave_self = make_ability(
            "permanent.leave.self",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &leave_self).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Leave,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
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

        let dies_self_identity = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &dies_self_identity).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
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

        let dies_self_nontoken = make_ability(
            "creature.dies.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "token", "op": "eq", "value": false},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &dies_self_nontoken).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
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

        // Fail closed when card_object_identity is paired with card != $source.ref.
        let bad_dies_identity = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_dies_identity).unwrap().is_none());

        // 3. creature.blocks + creature.becomes_blocked multi-event -> SourceBlocksOrBecomesBlocked
        let blocks_or_becomes = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "creature.blocks", "condition": source_object_clause()},
                    {"event": "creature.becomes_blocked", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(
            run_lower(6, &blocks_or_becomes).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBlocksOrBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &blocks_or_becomes).unwrap().is_none());

        // Attached variant must NOT collapse onto SourceBlocksOrBecomesBlocked.
        let attached_blocks_or_becomes = make_ability(
            "creature.blocks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "creature.blocks",
                        "condition": {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                    },
                    {
                        "event": "creature.becomes_blocked",
                        "condition": {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &attached_blocks_or_becomes).unwrap().is_none());

        // 4. ControlledCombatDamageToPlayer without redundant source_zone == "battlefield"
        let ctrl_combat_no_zone = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert_eq!(
            run_lower(6, &ctrl_combat_no_zone).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ControlledCombatDamageToPlayer {
                        excluded_subtype: None,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Additional artifact type constraint must fail closed.
        let ctrl_artifact_combat = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["artifact"]},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(run_lower(6, &ctrl_artifact_combat).unwrap().is_none());

        // 5. SelfCombatDamage with redundant source_zone/source_types (combat=true only)
        let self_combat_opp_redundant = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    {"field": "source_zone", "op": "eq", "value": "battlefield"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "combat", "op": "eq", "value": true},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "target", "op": "ne", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &self_combat_opp_redundant).unwrap().unwrap(),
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

        let noncombat_source_types = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source", "op": "eq", "value": "$source.ref"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &noncombat_source_types).unwrap().is_some());

        // 6. SelfCombatDamage with BattlefieldCountAtLeast / BattlefieldCountAtMost intervening
        let self_combat_island_guard = make_ability(
            "damage.dealt.self",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "target_kind", "op": "eq", "value": "player"},
                        {"field": "combat", "op": "truthy", "value": true},
                        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                    ]},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "kind": "query_count_at_least",
                            "predicate": null,
                            "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "query": {
                                    "colors_all": [],
                                    "colors_any": [],
                                    "controller": null,
                                    "exclude_ref": null,
                                    "excluded_types": [],
                                    "include_phased_out": false,
                                    "keywords_all": [],
                                    "known_to_actor": null,
                                    "owner": null,
                                    "subtypes_all": ["island"],
                                    "supertypes_all": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_all": ["land"],
                                    "types_any": [],
                                    "zones": ["battlefield"],
                                },
                                "schema_version": 1,
                                "scope": "controller_zone",
                            },
                            "schema_version": 2,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert!(matches!(
            run_lower(6, &self_combat_island_guard).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        opponents_only: false,
                    },
                    intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                        minimum: 1,
                        ..
                    }),
                    ..
                }),
            }
        ));

        // 7. source_counter_at_most: 0 -> SourceCounterAbsent
        let upkeep_no_charge = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({
                "all": [
                    {"all": [
                        {"field": "player", "op": "eq", "value": "$source.controller"},
                        {"field": "step", "op": "eq", "value": "upkeep"},
                    ]},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 0,
                            "counter_name": "charge",
                            "kind": "source_counter_at_most",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert_eq!(
            run_lower(6, &upkeep_no_charge).unwrap().unwrap(),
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
                        counter: "charge".to_string(),
                    }),
                }),
            }
        );

        let upkeep_charge_at_most_one = make_ability(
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
                            "amount": 1,
                            "counter_name": "charge",
                            "kind": "source_counter_at_most",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert!(run_lower(6, &upkeep_charge_at_most_one).unwrap().is_none());

        // 8. Modal bodies accepted in combat & v6 event subscriptions
        let mut modal_self_dmg = make_ability("damage.dealt.self", "battlefield", None, &[COVERAGE_FRAGMENT]);
        modal_self_dmg.effects.clear();
        modal_self_dmg.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
        assert_eq!(
            run_lower(6, &modal_self_dmg).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfDamageDealt {
                        recipient: DamageRecipientKind::Any,
                        combat: None,
                        opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let mut modal_discard = make_ability(
            "card.discarded",
            "battlefield",
            Some(json!({"field": "previous_controller", "op": "eq", "value": "$source.controller"})),
            &[COVERAGE_FRAGMENT],
        );
        modal_discard.effects.clear();
        modal_discard.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
        assert_eq!(
            run_lower(6, &modal_discard).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Discard {
                        player: PlayerRelation::Controller,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        let mut modal_turn_up = make_ability(
            "permanent.turned_face_up",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        modal_turn_up.effects.clear();
        modal_turn_up.target_schema = Some(json!({"modes": [{"id": "m1"}, {"id": "m2"}]}));
        assert_eq!(
            run_lower(6, &modal_turn_up).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::TurnedFaceUp {
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        actor: PlayerRelation::Any,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
    }

    #[test]
    fn wave7_triggers_blitz_shapes_lower_faithfully_and_fail_closed() {
        // 1. creature.becomes_blocked: self -> SourceBecomesBlocked; controlled/attached/null fail closed
        let becomes_blocked_self = make_ability(
            "creature.becomes_blocked",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &becomes_blocked_self).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Block {
                        subject: BlockSubject::SourceBecomesBlocked,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(
            6,
            &make_ability(
                "creature.becomes_blocked",
                "battlefield",
                Some(controller_clause()),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none());
        assert!(run_lower(
            6,
            &make_ability(
                "creature.becomes_blocked",
                "battlefield",
                Some(json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"})),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none());

        // 2. creature.attacks: OneOrMore Controlled batch lowers; filtered batch fails closed
        let attack_batch = make_ability(
            "creature.attacks",
            "battlefield",
            Some(controller_clause()),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert_eq!(
            run_lower(6, &attack_batch).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Controlled,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        let filtered_attack_batch = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    controller_clause(),
                    {"field": "qualified_attack_match_count", "op": "gte", "value": 1},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(run_lower(6, &filtered_attack_batch).unwrap().is_none());

        // 3. permanent.graveyard: PutIntoGraveyard with previous_controller, types_any, event_incarnation limit
        let mut perm_gy = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "types", "op": "contains_any", "value": ["creature", "artifact"]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        perm_gy.trigger_limit = Some(json!({
            "kind": "once_per_turn",
            "schema_version": 2,
            "source_scope": "event_incarnation",
        }));
        assert_eq!(
            run_lower(6, &perm_gy).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_any: vec![CardType::Artifact, CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: Some(UsageLimit::OncePerTurnEventIncarnation),
                    intervening: None,
                }),
            }
        );
        // Must not lower under schema < 6
        assert!(run_lower(5, &perm_gy).unwrap().is_none());
        // Owner != $source.controller lowers via w8_trig_dies_combat on v6 (Kothophed shape)
        let owner_ne_gy = make_ability(
            "permanent.graveyard",
            "battlefield",
            Some(json!({"field": "owner", "op": "ne", "value": "$source.controller"})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(5, &owner_ne_gy).unwrap().is_none());
        assert_eq!(
            run_lower(6, &owner_ne_gy).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            owner: Some(crate::game::artifacts::object_predicate::SeatRelation::Opponent),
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

        // 4. permanent.tap: predicate-filtered taps lower; limits / extra state flags fail closed
        let tap_dwarf = make_ability(
            "permanent.tap",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "subtypes", "op": "contains_any", "value": ["dwarf"]},
                    controller_clause(),
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &tap_dwarf).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Tap {
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            subtypes_any: vec!["dwarf".to_string()],
                            ..ObjectPredicate::default()
                        },
                        becomes_tapped: true,
                        mana_scope: TapManaScope::AnyTap,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        let mut tap_limited = make_ability(
            "permanent.tap",
            "battlefield",
            Some(source_object_clause()),
            &[COVERAGE_FRAGMENT],
        );
        tap_limited.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        assert!(run_lower(6, &tap_limited).unwrap().is_none());
        assert!(run_lower(
            6,
            &make_ability(
                "permanent.tap",
                "battlefield",
                Some(json!({
                    "all": [
                        source_object_clause(),
                        {"field": "power_cost_kind", "op": "eq", "value": "crew"},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none());

        // 5. counter.put: amount >= 1 accepted cleanly; placing_player / amount >= 2 fail closed
        let counter_put = make_ability(
            "counter.put",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "counter", "op": "eq", "value": "+1/+1"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        controller_clause(),
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                    {"field": "amount", "op": "gte", "value": 1},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &counter_put).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterPlaced {
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        counter: Some("+1/+1".to_string()),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(
            6,
            &make_ability(
                "counter.put",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "counter", "op": "eq", "value": "+1/+1"},
                        {"field": "placing_player", "op": "eq", "value": "$source.controller"},
                        {"field": "amount", "op": "gte", "value": 1},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none());
        assert!(run_lower(
            6,
            &make_ability(
                "counter.put",
                "battlefield",
                Some(json!({
                    "all": [
                        {"field": "counter", "op": "eq", "value": "+1/+1"},
                        source_object_clause(),
                        {"field": "amount", "op": "gte", "value": 2},
                    ]
                })),
                &[COVERAGE_FRAGMENT],
            )
        )
        .unwrap()
        .is_none());
    }

    #[test]
    fn dies_observer_filtered_lowers_k1a_and_k5a_as_v6_fallback() {
        use crate::game::effects::w9_dies_observer::{
            DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter,
        };

        // K1a: Demonic Vigor (battlefield, attached creature dies)
        let demonic_vigor = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "field": "attachments",
                "op": "contains_any",
                "value": ["$source.ref"]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &demonic_vigor).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Battlefield,
                    filter: DiesObserverFilter {
                        subject: DiesSubjectFilter::AttachedToSource,
                        ..DiesObserverFilter::default()
                    },
                },
            }
        );
        // Gated to schema_version >= 6.
        assert!(run_lower(5, &demonic_vigor).unwrap().is_none());

        // K5a: Grim Harvest (graveyard, owner == $source.owner)
        let grim_harvest = make_ability(
            "creature.dies",
            "graveyard",
            Some(json!({"field": "owner", "op": "eq", "value": "$source.owner"})),
            &[],
        );
        assert_eq!(
            run_lower(6, &grim_harvest).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Graveyard,
                    filter: DiesObserverFilter {
                        owner: DiesOwnerRelation::SourceOwner,
                        ..DiesObserverFilter::default()
                    },
                },
            }
        );

        // Batch / intervening / unclosed graveyard+attached fail closed.
        let batched = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "field": "attachments",
                "op": "contains_any",
                "value": ["$source.ref"]
            })),
            &[COVERAGE_BATCH],
        );
        assert!(run_lower(6, &batched).unwrap().is_none());

        let intervening = make_ability(
            "creature.dies",
            "graveyard",
            Some(json!({"field": "owner", "op": "eq", "value": "$source.owner"})),
            &[COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &intervening).unwrap().is_none());

        let unclosed_gy_attached = make_ability(
            "creature.dies",
            "graveyard",
            Some(json!({
                "field": "attachments",
                "op": "contains_any",
                "value": ["$source.ref"]
            })),
            &[],
        );
        assert!(run_lower(6, &unclosed_gy_attached).unwrap().is_none());

        // Existing narrow matcher (self dies) is not shadowed.
        let self_dies = make_ability(
            "creature.dies",
            "battlefield",
            Some(source_object_clause()),
            &[],
        );
        assert!(matches!(
            run_lower(6, &self_dies).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(_),
            }
        ));
    }

    #[test]
    fn wave7b_attack_intervening_and_multi_event_shapes() {
        // 1a. creature.attacks + battlefield query_count_at_least (Stone Haven Pilgrim)
        let stone_haven = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 1,
                            "counter_name": null,
                            "kind": "query_count_at_least",
                            "predicate": null,
                            "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "query": {
                                    "colors_all": [],
                                    "colors_any": [],
                                    "controller": null,
                                    "exclude_ref": null,
                                    "excluded_types": [],
                                    "include_phased_out": false,
                                    "keywords_all": [],
                                    "known_to_actor": null,
                                    "owner": null,
                                    "subtypes_all": [],
                                    "supertypes_all": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_all": [],
                                    "types_any": ["artifact", "enchantment"],
                                    "zones": ["battlefield"],
                                },
                                "schema_version": 1,
                                "scope": "controller_zone",
                            },
                            "schema_version": 2,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        let lowered = run_lower(6, &stone_haven).unwrap().unwrap();
        assert!(matches!(
            lowered,
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                        minimum: 1,
                        ..
                    }),
                }),
            }
        ));
        assert!(run_lower(5, &stone_haven).unwrap().is_none());

        // 1b. creature.attacks + battlefield query_count_at_most (Keldon Berserker)
        let keldon = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 0,
                            "counter_name": null,
                            "kind": "query_count_at_most",
                            "predicate": null,
                            "quantity": {
                                "counter_name": null,
                                "exclude_attached_object": false,
                                "exclude_source": false,
                                "query": {
                                    "colorless": null,
                                    "colors_all": [],
                                    "colors_any": [],
                                    "controller": null,
                                    "exclude_ref": null,
                                    "excluded_subtypes": [],
                                    "excluded_types": [],
                                    "include_phased_out": false,
                                    "keywords_all": [],
                                    "known_to_actor": null,
                                    "owner": null,
                                    "state_predicate": {
                                        "counter_name": null,
                                        "entered_this_turn": false,
                                        "minimum_counter_count": null,
                                        "tapped": false,
                                    },
                                    "subtypes_all": [],
                                    "subtypes_any": [],
                                    "supertypes_all": [],
                                    "tapped": null,
                                    "token": null,
                                    "types_all": ["land"],
                                    "types_any": [],
                                    "zones": ["battlefield"],
                                },
                                "schema_version": 1,
                                "scope": "controller_zone",
                            },
                            "schema_version": 2,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert!(matches!(
            run_lower(6, &keldon).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                        maximum: 0,
                        ..
                    }),
                    ..
                }),
            }
        ));

        // 1c. creature.attacks + controller_creature_numeric_exists (Ruby / Heir of the Wilds)
        let ferocious = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": null,
                            "counter_name": null,
                            "kind": "controller_creature_numeric_exists",
                            "predicate": {
                                "colorless": null,
                                "colors_all": [],
                                "colors_any": [],
                                "commander": null,
                                "controller": null,
                                "exclude_ref": null,
                                "excluded_controllers": [],
                                "excluded_subtypes": [],
                                "excluded_types": [],
                                "include_phased_out": false,
                                "keywords_all": [],
                                "keywords_none": [],
                                "known_to_actor": null,
                                "minimum_color_count": null,
                                "numeric_characteristic": {
                                    "characteristic": "power",
                                    "comparison": "at_least",
                                    "value": 4,
                                },
                                "owner": null,
                                "state_predicate": null,
                                "subtypes_all": [],
                                "subtypes_any": [],
                                "supertypes_all": [],
                                "tapped": null,
                                "token": null,
                                "types_all": ["creature"],
                                "types_any": [],
                                "zones": ["battlefield"],
                            },
                            "quantity": null,
                            "schema_version": 5,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &ferocious).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Attack {
                        subject: AttackSubject::Source,
                    },
                    intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                        minimum: 1,
                        ..
                    }),
                    ..
                }),
            }
        ));

        // 1d. Unrepresented public_fact_at_least on creature.attacks fails closed (Ok(None))
        let delirium_attack = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "fixed_public_state_condition",
                        "op": "truthy",
                        "value": true,
                        "condition": {
                            "amount": 4,
                            "counter_name": null,
                            "fact": "controller_graveyard_distinct_card_types",
                            "fact_parameter": null,
                            "kind": "public_fact_at_least",
                            "predicate": null,
                            "quantity": null,
                            "schema_version": 4,
                        },
                    },
                ]
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        assert!(run_lower(6, &delirium_attack).unwrap().is_none());

        // 2. creature.attacks most life (Undercover Butler) vs opponents-only / extra clause
        let most_life = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "source_currently_attacks_player_with_most_life",
                        "op": "truthy",
                        "value": true,
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &most_life).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Attack {
                        subject: AttackSubject::SourceAttackingMostLife,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &most_life).unwrap().is_none());
        let opponents_max_life = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {
                        "field": "attacked_player_life_is_maximum",
                        "op": "truthy",
                        "value": true,
                    },
                ]
            })),
            &[COVERAGE_GRANTED, COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &opponents_max_life).unwrap().is_none());
        let scourge = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "all": [
                    source_object_clause(),
                    {"field": "first_source_declared_attack_this_turn", "op": "eq", "value": true},
                    {
                        "field": "source_currently_attacks_player_with_most_life",
                        "op": "truthy",
                        "value": true,
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &scourge).unwrap().is_none());

        // 3a. Multi-event permanent.enter + permanent.graveyard (Mephitic Draught)
        let mephitic = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "permanent.graveyard", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(
            run_lower(6, &mephitic).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(vec![
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            predicate: battlefield_predicate(),
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::PutIntoGraveyard,
                            subject: SubjectRelation::Source,
                            predicate: battlefield_predicate(),
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                ]),
            }
        );
        assert!(run_lower(5, &mephitic).unwrap().is_none());

        // 3b. Multi-event attached creature.attacks + creature.blocks (Contaminated Bond)
        let attached_clause = json!({
            "field": "source_attachment_target_ref",
            "op": "eq",
            "value": "$context.card",
        });
        let contaminated = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "creature.attacks", "condition": attached_clause},
                    {"event": "creature.blocks", "condition": attached_clause},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(
            run_lower(6, &contaminated).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(vec![
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::AttachedCreature,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Block {
                            subject: BlockSubject::AttachedCreature,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                ]),
            }
        );
        assert!(run_lower(5, &contaminated).unwrap().is_none());

        // 3c. Duplicate-stage event_subscriptions stays rejected (Ok(None))
        let dup_stage = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": source_object_clause()},
                    {"event": "permanent.enter", "condition": source_object_clause()},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &dup_stage).unwrap().is_none());
    }

    #[test]
    fn spell_cast_observed_lowers_heroic_and_caster_spell_number_as_v6_fallback() {
        // Heroic (Akroan Line Breaker)
        let heroic = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "targets", "op": "contains_any", "value": ["$source.ref"]},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &heroic).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Controller,
                    targets_source: true,
                    spell_number: None,
                    off_turn: false,
                },
            }
        );
        // Gated to schema_version >= 6.
        assert!(run_lower(5, &heroic).unwrap().is_none());

        // Xho Cai: controller's Nth spell (any turn)
        let xho_cai = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 2},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &xho_cai).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Controller,
                    targets_source: false,
                    spell_number: Some(2),
                    off_turn: false,
                },
            }
        );

        // Alela, Cunning Conqueror: controller's first spell on an opponent's turn
        let alela = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 1},
                    {"field": "active_player", "op": "ne", "value": "$source.controller"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &alela).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Controller,
                    targets_source: false,
                    spell_number: Some(1),
                    off_turn: true,
                },
            }
        );

        // Lotho, Corrupt Shirriff: any player's second spell
        let lotho = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
            &[],
        );
        assert_eq!(
            run_lower(6, &lotho).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Any,
                    targets_source: false,
                    spell_number: Some(2),
                    off_turn: false,
                },
            }
        );

        // Kraum, Ludevic's Opus: opponent's second spell
        let kraum = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 2},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &kraum).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Opponent,
                    targets_source: false,
                    spell_number: Some(2),
                    off_turn: false,
                },
            }
        );

        // Off-turn also allowed on Any and Opponent.
        let opp_off_turn = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "ne", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 2},
                    {"field": "active_player", "op": "ne", "value": "$source.controller"},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &opp_off_turn).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Opponent,
                    targets_source: false,
                    spell_number: Some(2),
                    off_turn: true,
                },
            }
        );

        // spell_number: 0 and non-integer values fail closed.
        let zero = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 0})),
            &[],
        );
        assert!(run_lower(6, &zero).unwrap().is_none());

        let float_num = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2.0})),
            &[],
        );
        assert!(run_lower(6, &float_num).unwrap().is_none());

        // Extra unknown clause fails closed.
        let extra_clause = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "caster_spell_number", "op": "eq", "value": 2},
                    {"field": "types", "op": "contains_any", "value": ["instant"]},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &extra_clause).unwrap().is_none());

        // Batch / intervening / non-battlefield / trigger_limit fail closed.
        let batched = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
            &[COVERAGE_BATCH],
        );
        assert!(run_lower(6, &batched).unwrap().is_none());

        let intervening = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
            &[COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &intervening).unwrap().is_none());

        let graveyard = make_ability(
            "spell.cast",
            "graveyard",
            Some(json!({"field": "caster_spell_number", "op": "eq", "value": 2})),
            &[],
        );
        assert!(run_lower(6, &graveyard).unwrap().is_none());

        let mut limited = lotho.clone();
        limited.trigger_limit = Some(json!({"kind": "once_per_turn"}));
        assert!(run_lower(6, &limited).unwrap().is_none());
    }

    #[test]
    fn wave7o_tapped_self_enter_targeted_intervening_counter_removed_and_damage_received() {
        // 1. Mystic Sanctuary cycle: permanent.enter.self with tapped falsy (targeted and untargeted).
        let mut sanctuary = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "tapped", "op": "falsy", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        sanctuary.target_schema = Some(json!({"kind": "card"}));
        assert_eq!(
            run_lower(6, &sanctuary).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            tapped: Some(false),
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
        assert!(run_lower(5, &sanctuary).unwrap().is_none());

        // 2. Targeted permanent.enter.self + COVERAGE_PUBLIC_STATE_INTERVENING (Lumengrid Drake).
        let mut drake = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({
                "field": "fixed_public_state_condition",
                "op": "truthy",
                "value": true,
                "condition": {
                    "amount": 3,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": [],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": ["artifact"],
                            "types_any": [],
                            "zones": ["battlefield"],
                        },
                        "schema_version": 1,
                        "scope": "controller_zone",
                    },
                    "schema_version": 2,
                },
            })),
            &[
                COVERAGE_FRAGMENT,
                COVERAGE_INTERVENING,
                COVERAGE_PUBLIC_STATE_INTERVENING,
            ],
        );
        drake.target_schema = Some(json!({"kind": "creature"}));
        assert!(matches!(
            run_lower(6, &drake).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    },
                    intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                        minimum: 3,
                        ..
                    }),
                    ..
                }),
            }
        ));

        // 3. Vanishing counter.removed (Soultether Golem): last_only = true.
        let vanishing = make_ability(
            "counter.removed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "counter", "op": "eq", "value": "time"},
                    {"field": "counter_before", "op": "gt", "value": 0},
                    {"field": "counter_after", "op": "eq", "value": 0},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &vanishing).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        counter: Some("time".to_string()),
                        last_only: true,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &vanishing).unwrap().is_none());

        // Non-last counter.removed (Regenerations Restored): amount > 0 -> last_only = false.
        let regen = make_ability(
            "counter.removed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "counter", "op": "eq", "value": "time"},
                    {"field": "amount", "op": "gt", "value": 0},
                ]
            })),
            &[],
        );
        assert_eq!(
            run_lower(6, &regen).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::CounterRemoved {
                        subject: SubjectRelation::Source,
                        predicate: battlefield_predicate(),
                        counter: Some("time".to_string()),
                        last_only: false,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Partial last-only pair and exile-zone counter.removed fail closed.
        let partial_last = make_ability(
            "counter.removed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "counter", "op": "eq", "value": "time"},
                    {"field": "counter_after", "op": "eq", "value": 0},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &partial_last).unwrap().is_none());

        let exile_suspend = make_ability(
            "counter.removed",
            "exile",
            Some(json!({
                "all": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"field": "zone", "op": "eq", "value": "exile"},
                    {"field": "counter", "op": "eq", "value": "time"},
                ]
            })),
            &[],
        );
        assert!(run_lower(6, &exile_suspend).unwrap().is_none());

        // 4. damage.received and combat.damage.received wiring via w9_damage_filter.
        let rite = make_ability(
            "damage.received",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "target_controller", "op": "eq", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &rite).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered { .. },
            }
        ));
        assert!(run_lower(5, &rite).unwrap().is_none());

        // Batched damage.received must NOT collapse onto non-batched DamageDealtFiltered.
        let rite_batch = make_ability(
            "damage.received",
            "battlefield",
            rite.event_condition.clone(),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(run_lower(6, &rite_batch).unwrap().is_none());

        // combat.damage.received (Swarmborn Giant) sets combat_only = Some(true).
        let swarmborn = make_ability(
            "combat.damage.received",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "target", "op": "eq", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &swarmborn).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::DamageDealtFiltered { ref filter },
            } if filter.combat_only == Some(true)
        ));

        // 5. Batched damage.dealt with redundant amount >= 1 (Descendants' Fury).
        let descendants_fury = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_zone", "op": "eq", "value": "battlefield"},
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "amount", "op": "gte", "value": 1},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert_eq!(
            run_lower(6, &descendants_fury).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::ControlledCombatDamageToPlayer {
                        excluded_subtype: None,
                    },
                    cardinality: Cardinality::OneOrMore,
                    limit: None,
                    intervening: None,
                }),
            }
        );

        // Non-trivial batch damage.dealt (Faerie Bladecrafter) must NOT lose batch semantics.
        let faerie = make_ability(
            "damage.dealt",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "source_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "source_zone", "op": "eq", "value": "battlefield"},
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {"field": "combat", "op": "truthy", "value": true},
                    {"field": "source_subtypes", "op": "contains_any", "value": ["faerie"]},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_BATCH],
        );
        assert!(run_lower(6, &faerie).unwrap().is_none());
    }

    #[test]
    fn wave7m_off_turn_spell_cast_graft_and_is_source_any_of_lower_and_fail_closed() {
        // 1. Dream Spoilers: off-turn spell.cast without spell_number lowers on v6.
        let dream_spoilers = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "active_player", "op": "ne", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &dream_spoilers).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::SpellCastObserved {
                    caster: PlayerRelation::Controller,
                    targets_source: false,
                    spell_number: None,
                    off_turn: true,
                },
            }
        );
        assert!(run_lower(5, &dream_spoilers).unwrap().is_none());

        // Adjacent reject: heroic + off_turn is not accepted on SpellCastObserved.
        let heroic_off_turn = make_ability(
            "spell.cast",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "targets", "op": "contains_any", "value": ["$source.ref"]},
                    {"field": "active_player", "op": "ne", "value": "$source.controller"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &heroic_off_turn).unwrap().is_none());

        // 2. Cytoplast Manipulator (Graft): permanent.enter + other + source_counter_at_least (op: "eq").
        let graft = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "eq",
                        "value": true,
                        "condition": {
                            "amount": 1,
                            "counter_name": "+1/+1",
                            "kind": "source_counter_at_least",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert_eq!(
            run_lower(6, &graft).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Other,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: Some(InterveningCondition::SourceCounterAtLeast {
                        counter: "+1/+1".to_string(),
                        minimum: 1,
                    }),
                }),
            }
        );

        // Adjacent reject: SourceCounterAbsent is forbidden on SubjectRelation::Other.
        let graft_absent = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "eq",
                        "value": true,
                        "condition": {
                            "amount": 0,
                            "counter_name": "+1/+1",
                            "kind": "source_counter_absent",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &graft_absent).unwrap().is_none());

        // Adjacent reject: integer 1 must never satisfy strict bool `value: true`.
        let graft_int_bool = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {
                        "field": "fixed_public_state_condition",
                        "op": "eq",
                        "value": 1,
                        "condition": {
                            "amount": 1,
                            "counter_name": "+1/+1",
                            "kind": "source_counter_at_least",
                            "schema_version": 1,
                        },
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_INTERVENING],
        );
        assert!(run_lower(6, &graft_int_bool).unwrap().is_none());

        // 3. Salvation Swan (Ally / self-or-other subtype under shared controller).
        let salvation_swan = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"field": "subtypes", "op": "contains_any", "value": ["bird"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &salvation_swan).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::ContextController,
                            any_of: vec![
                                ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    is_source: true,
                                    ..ObjectPredicate::default()
                                },
                                ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    subtypes_any: vec!["bird".to_string()],
                                    ..ObjectPredicate::default()
                                },
                            ],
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
        assert!(run_lower(5, &salvation_swan).unwrap().is_none());

        // 4. Skybind (Constellation: self OR enchantment you control).
        let skybind = make_ability(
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
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &skybind).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate,
                        ..
                    },
                    ..
                }),
            } if predicate.controller == ControllerRelation::Any
                && predicate.any_of.len() == 2
                && predicate.any_of[0].is_source
                && predicate.any_of[1].controller == ControllerRelation::ContextController
                && predicate.any_of[1].types_all == [CardType::Enchantment]
        ));

        // 5. Sethron, Hurloon General (nested `all` with exclude_source + token: false).
        let sethron = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"all": [
                            {"field": "subtypes", "op": "contains_any", "value": ["minotaur"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                        ]},
                        {"field": "token", "op": "eq", "value": false},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &sethron).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate,
                        ..
                    },
                    ..
                }),
            } if predicate.any_of.len() == 2
                && predicate.any_of[0].is_source
                && predicate.any_of[1].exclude_source
                && predicate.any_of[1].token == Some(false)
                && predicate.any_of[1].subtypes_any == ["minotaur".to_string()]
        ));

        // 6. Azlask (creature.dies with `colors eq []` -> colorless: Some(true)).
        let azlask = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "colors", "op": "eq", "value": []},
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "card", "op": "ne", "value": "$source.ref"},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &azlask).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Zone {
                        transition: ZoneTiming::Dies,
                        subject: SubjectRelation::Any,
                        predicate,
                        ..
                    },
                    ..
                }),
            } if predicate.any_of.len() == 2
                && predicate.any_of[0].is_source
                && predicate.any_of[1].exclude_source
                && predicate.any_of[1].colorless == Some(true)
        ));

        // 7. Kingpin, Wilson Fisk (permanent.sacrificed with any_of + is_source).
        let kingpin = make_ability(
            "permanent.sacrificed",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"any": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(matches!(
            run_lower(6, &kingpin).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Sacrificed {
                        subject: SubjectRelation::Any,
                        previous_controller: PlayerRelation::Controller,
                        predicate,
                        ..
                    },
                    ..
                }),
            } if predicate.any_of.len() == 2
                && predicate.any_of[0].is_source
                && predicate.any_of[1].types_all == [CardType::Creature]
        ));

        // Adjacent rejects for zone any_of:
        // (a) mana_value inside any_of branch fails closed.
        let bad_mv = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "mana_value", "op": "lte", "value": 3},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_mv).unwrap().is_none());

        // (b) Top-level subject (`card ne $source.ref`) combined with any_of fails closed.
        let bad_mixed_subject = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                    {"any": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"field": "subtypes", "op": "contains_any", "value": ["bird"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_mixed_subject).unwrap().is_none());

        // (c) `colors eq ["R"]` is not accepted as colorless.
        let bad_colors_eq = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({
                "any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "types", "op": "contains_any", "value": ["creature"]},
                        {"field": "colors", "op": "eq", "value": ["R"]},
                    ]},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_colors_eq).unwrap().is_none());
    }

    #[test]
    fn wave8_modal_self_enter_untapped_multi_zone_tapped_enter_step_active_player_and_bare_attack() {
        // 1. Modal self-entry untapped land (Q Continuum / Ni'Var Science Academy / Quark's Bar).
        let mut modal_land = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "tapped", "op": "falsy", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        modal_land.effects.clear();
        modal_land.target_schema = Some(json!({
            "min_modes": 1,
            "max_modes": 1,
            "mode_count": 2,
            "modes": [],
        }));
        assert_eq!(
            run_lower(6, &modal_land).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            tapped: Some(false),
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
        assert!(run_lower(5, &modal_land).unwrap().is_none());
        // Adjacent reject: empty effects without modal target_schema stays rejected.
        let mut empty_nonmodal = make_ability(
            "permanent.enter.self",
            "battlefield",
            Some(json!({"field": "tapped", "op": "falsy", "value": true})),
            &[COVERAGE_FRAGMENT],
        );
        empty_nonmodal.effects.clear();
        empty_nonmodal.target_schema = Some(json!({"kind": "card"}));
        assert!(run_lower(6, &empty_nonmodal).unwrap().is_none());

        // 2. Qualified multi-event zone pair: Daxos (enter + dies), Exuberant Fuseling (self enter + other graveyard), Sludge Strider (enter + leave).
        let daxos = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "permanent.enter",
                        "condition": {"all": [
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                        ]},
                    },
                    {
                        "event": "creature.dies",
                        "condition": {"all": [
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                        ]},
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(
            run_lower(6, &daxos).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(vec![
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Other,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Dies,
                            subject: SubjectRelation::Other,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                ]),
            }
        );
        assert!(run_lower(5, &daxos).unwrap().is_none());

        let fuseling = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "permanent.enter",
                        "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                    },
                    {
                        "event": "permanent.graveyard",
                        "condition": {"all": [
                            {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                            {"field": "types", "op": "contains_any", "value": ["creature", "artifact"]},
                            {"field": "card", "op": "ne", "value": "$source.ref"},
                        ]},
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert_eq!(
            run_lower(6, &fuseling).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscriptions(vec![
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            predicate: battlefield_predicate(),
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                    Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Zone {
                            transition: ZoneTiming::PutIntoGraveyard,
                            subject: SubjectRelation::Other,
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::ContextController,
                                types_any: vec![CardType::Artifact, CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                            token: None,
                            mana_value_at_most: None,
                            equipped: None,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    },
                ]),
            }
        );
        assert!(run_lower(5, &fuseling).unwrap().is_none());

        // Adjacent reject: permanent.leave with `to: "graveyard"` stays closed (U.S.S. Enterprise-C).
        let bad_leave_dest = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {"event": "permanent.enter", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
                    {"event": "permanent.leave", "condition": {"all": [
                        {"field": "card", "op": "eq", "value": "$source.ref"},
                        {"field": "to", "op": "eq", "value": "graveyard"},
                    ]}},
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &bad_leave_dest).unwrap().is_none());

        // 3. Qualified permanent.enter with `tapped` state (Charismatic Conqueror).
        let conqueror = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "tapped", "op": "eq", "value": false},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &conqueror).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: ControllerRelation::Opponent,
                            types_any: vec![CardType::Artifact, CardType::Creature],
                            tapped: Some(false),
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
        assert!(run_lower(5, &conqueror).unwrap().is_none());
        // Adjacent rejects: `tapped` on departure and non-bool `tapped`.
        let bad_dies_tapped = make_ability(
            "creature.dies",
            "battlefield",
            Some(json!({"all": [
                {"field": "controller", "op": "ne", "value": "$source.controller"},
                {"field": "tapped", "op": "eq", "value": false},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_dies_tapped).unwrap().is_none());
        let bad_int_tapped = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "tapped", "op": "eq", "value": 0},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_int_tapped).unwrap().is_none());

        // 4. step.begin with `active_player eq/ne $source.controller` and `"end"` step alias (Indulgent Tormentor / Great Unclean One).
        let tormentor = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "active_player", "op": "eq", "value": "$source.controller"},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &tormentor).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::Upkeep,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &tormentor).unwrap().is_none());

        let great_unclean = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({"all": [
                {"field": "step", "op": "eq", "value": "end"},
                {"field": "active_player", "op": "eq", "value": "$source.controller"},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &great_unclean).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Step {
                        step: Step::End,
                        player: StepPlayer::Controller(PlayerRelation::Controller),
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
        assert!(run_lower(5, &great_unclean).unwrap().is_none());
        // Adjacent rejects: `active_player eq $source.owner` and `later_than_second_main_phase`.
        let bad_active_owner = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({"all": [
                {"field": "step", "op": "eq", "value": "upkeep"},
                {"field": "active_player", "op": "eq", "value": "$source.owner"},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_active_owner).unwrap().is_none());
        let bad_second_main = make_ability(
            "step.begin",
            "battlefield",
            Some(json!({"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "step", "op": "eq", "value": "main"},
                {"field": "phase", "op": "eq", "value": "postcombat_main"},
                {"field": "later_than_second_main_phase", "op": "ne", "value": true},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_second_main).unwrap().is_none());

        // 5. Bare keyword predicate on creature.attacks (Gravity Well / Windreader Sphinx).
        let flying_attack = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({"field": "keywords", "op": "contains_any", "value": ["flying"]})),
            &[COVERAGE_FRAGMENT],
        );
        assert_eq!(
            run_lower(6, &flying_attack).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Attacked {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        keywords_all: vec![Keyword::Flying],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(run_lower(5, &flying_attack).unwrap().is_none());
        // Adjacent rejects: multi-keyword union and self-source mixed with bare keyword.
        let bad_multi_kw = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({"field": "keywords", "op": "contains_any", "value": ["flying", "reach"]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_multi_kw).unwrap().is_none());
        let bad_self_kw = make_ability(
            "creature.attacks",
            "battlefield",
            Some(json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "keywords", "op": "contains_any", "value": ["flying"]},
            ]})),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &bad_self_kw).unwrap().is_none());
    }

    #[test]
    fn wave8j_permanent_enter_fallback_rejects_unclosed_and_lossy_shapes() {
        // 1. Unclosed multi-event Subscriptions (TurnedFaceUp is not allowed in TriggerEvent::Subscriptions).
        let unclosed_multi = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "permanent.enter",
                        "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                    },
                    {
                        "event": "permanent.turned_face_up",
                        "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &unclosed_multi).unwrap().is_none());

        // 2. Lossy `controller == $source.owner` must not be rewritten to `owner == $source.owner`.
        let lossy_ctrl_owner = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "controller", "op": "eq", "value": "$source.owner"},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &lossy_ctrl_owner).unwrap().is_none());

        // 3. Multiple `mana_value` bounds must not silently overwrite `predicate.mana_value`.
        let lossy_mv_pair = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "types", "op": "contains_any", "value": ["creature"]},
                    {"field": "mana_value", "op": "gte", "value": 2},
                    {"field": "mana_value", "op": "lte", "value": 4},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(6, &lossy_mv_pair).unwrap().is_none());

        // 4. `event_subscriptions` `creature.attacks` branch with `types` must not drop `types`.
        let lossy_attack_types = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "event_subscriptions": [
                    {
                        "event": "permanent.enter",
                        "condition": {"field": "card", "op": "eq", "value": "$source.ref"},
                    },
                    {
                        "event": "creature.attacks",
                        "condition": {"all": [
                            {"field": "controller", "op": "eq", "value": "$source.controller"},
                            {"field": "types", "op": "contains_any", "value": ["creature"]},
                        ]},
                    },
                ]
            })),
            &[COVERAGE_FRAGMENT, COVERAGE_MULTI_EVENT],
        );
        assert!(run_lower(6, &lossy_attack_types).unwrap().is_none());

        // 5. Lossless single-event `permanent.enter` with `owner eq $source.owner` and one `mana_value` bound still lowers on v6+ only.
        let valid_owner_mv = make_ability(
            "permanent.enter",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "owner", "op": "eq", "value": "$source.owner"},
                    {"field": "mana_value", "op": "lte", "value": 3},
                ]
            })),
            &[COVERAGE_FRAGMENT],
        );
        assert!(run_lower(5, &valid_owner_mv).unwrap().is_none());
        assert_eq!(
            run_lower(6, &valid_owner_mv).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Any,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            owner: Some(crate::game::artifacts::object_predicate::SeatRelation::SourceOwner),
                            mana_value: Some(ManaValueFilter::AtMost(3)),
                            ..ObjectPredicate::default()
                        },
                        token: None,
                        mana_value_at_most: Some(3),
                        equipped: None,
                    },
                    cardinality: Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            }
        );
    }
}
