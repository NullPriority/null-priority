//! W8_HOOKLIST:
//! Additive Wave 8G zero-compile submodule for extended counter-stack resolution,
//! LKI `expected_zone_change_counter` bindings, `ability_fragment` protection grants,
//! and target-schema `damage_history` filters.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_counter_spell_ext;
//!    ```
//!
//! 2. Hook site 1 — `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_counter_stack_target`, line ~5723, before returning
//!    `"counter_stack_target requires a resolving spell and non-self stack target"`):
//!    ```ignore
//!    if ctx.schema_version >= 6 {
//!        if let Some(ab) = ctx.current_ability {
//!            let spec = super::w8_counter_spell_ext::lower_counter_stack_ext(
//!                ctx.schema_version,
//!                map,
//!                ab.kind.as_str(),
//!                ab.active_zone.as_str(),
//!                ab.event.as_str(),
//!            )?;
//!            // Wire `spec` into additive Operation::CounterStackTargetExt once added.
//!            let _ = spec;
//!        }
//!    }
//!    ```
//!
//! 3. Hook site 2 — `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_return_graveyard_to_hand`, line ~1946, when base and W9 return `Err`):
//!    ```ignore
//!    if ctx.schema_version >= 6 && map.contains_key("expected_zone_change_counter") {
//!        let spec = super::w8_counter_spell_ext::lower_expected_zone_change_counter_ext(
//!            ctx.schema_version,
//!            map,
//!        )?;
//!        // Wire `spec` into additive LKI-bound ReturnToHand / Reanimate op once added.
//!        let _ = spec;
//!    }
//!    ```
//!
//! 4. Hook site 3 — `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_target_or_source_modifier`, line ~3236, for `op == "grant_keyword_until_end_of_turn"`
//!    when `map.contains_key("ability_fragment")`):
//!    ```ignore
//!    if ctx.schema_version >= 6
//!        && str_field(map, "op") == Some("grant_keyword_until_end_of_turn")
//!        && map.contains_key("ability_fragment")
//!    {
//!        let spec = super::w8_counter_spell_ext::lower_grant_protection_fragment_ext(
//!            ctx.schema_version,
//!            map,
//!        )?;
//!        // Wire `spec` into additive protection-grant modifier primitive once added.
//!        let _ = spec;
//!    }
//!    ```
//!
//! 5. Hook site 4 — `rust/rules-runtime/src/game/lowering/targets.rs`
//!    (object-target key allowlist / parser, line ~1643, before returning
//!    `"unsupported target schema field `{key}`"` for `key == "damage_history"`):
//!    ```ignore
//!    if version >= 6 && map.contains_key("damage_history") {
//!        let spec = super::w8_counter_spell_ext::lower_damage_history_target_ext(
//!            version,
//!            map,
//!        )?;
//!        // Wire `spec` into ObjectPredicate::damage_history once added.
//!        let _ = spec;
//!    }
//!    ```
//!
//! 6. Mined corpus breakdown from `np_project_v6_wave7_final/results.jsonl` +
//!    `corpus_enriched_jsonl` (117 unique cards total, 116 commander-legal):
//!    - Bucket 1: `counter_stack_target requires a resolving spell and non-self stack target`
//!      (35 cards / 34 commander-legal; 1 non-commander: *Wisedrafter's Will*):
//!      * `activated` / `battlefield` / `$target.0` (19 abilities)
//!      * `spell` / `stack` / `$target_group.clause_0.0` (5 abilities)
//!      * `triggered` / `battlefield` / `permanent.enter.self` / `$target.0` (4 abilities)
//!      * `triggered` / `battlefield` / `spell.cast` / `$context.stack` (3 abilities)
//!      * `triggered` / `battlefield` / `permanent.turned_face_up` / `$target.0` (2 abilities)
//!      * `spell` / `stack` / `$target.0` (2 abilities)
//!      * `triggered` / `hand` / `card.cycled.self` / `$target.0` (1 ability)
//!    - Bucket 2: `unexpected instruction fields: got {"card", "expected_zone_change_counter"...}`
//!      (28 cards / 28 commander-legal; 29 instruction sites):
//!      * `return_graveyard_card_to_owner_hand` `schema_version: 2`,
//!        `card: "$context.card"`, `expected_zone_change_counter: "$context.card_zone_change_counter"` (28)
//!      * `reanimate` `schema_version: 2`, exact keys
//!        `["op", "schema_version", "card", "expected_zone_change_counter", "controller", "entry_counter", "source", "tapped"]` (1)
//!    - Bucket 3: `unexpected instruction fields: got {"ability_fragment", "card", "keyword", "op"}`
//!      (27 cards / 27 commander-legal; 107 instruction sites):
//!      * `grant_keyword_until_end_of_turn` with `card: "$target.0"`, `keyword: "Protection"`,
//!        `ability_fragment: { kind: "protection", value: { schema_version: 1, quality_kind, quality } }`:
//!        - `quality_kind: "color"` (`W`=22, `B`=22, `R`=21, `G`=20, `U`=20)
//!        - `quality_kind: "card_type"` (`artifact`=2)
//!    - Bucket 4: `unsupported target schema field `damage_history``
//!      (27 cards / 27 commander-legal; 39 target sites):
//!      * `damage_history: { kind: "was_dealt_damage" }` (29)
//!      * `damage_history: { kind: "dealt_damage_to_actor" }` (7)
//!      * `damage_history: { kind: "dealt_damage" }` (3)
//!
//! 7. Minimal additive runtime primitives needed downstream for full execution:
//!    - `Operation::CounterStackTargetExt` supporting activated/triggered/target-group/`$context.stack`.
//!    - Context-card LKI (`expected_zone_change_counter`) binding on `ReturnToHand` / `Reanimate`.
//!    - Parameterized protection modifier on `ModifyTarget` (`ProtectionQuality`).
//!    - `DamageHistoryKind` predicate field on `ObjectPredicate` backed by per-turn damage ledger.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero `todo!`/`unimplemented!`, zero existing file edits.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use super::context::{
    LoweringResult, exact_bool, exact_str, exact_str_list, exact_u64,
    has_exact_keys, require_version_one,
    err,
};
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CounterTargetDestination, Operation};

pub const CONTEXT_CARD_BINDING: &str = "$context.card";
pub const CONTEXT_CARD_ZCC_BINDING: &str = "$context.card_zone_change_counter";
pub const CONTEXT_STACK_BINDING: &str = "$context.stack";
pub const TARGET_ZERO_BINDING: &str = "$target.0";
pub const TARGET_GROUP_CLAUSE_PREFIX: &str = "$target_group.clause_";

const COUNTER_KEYS_BASE: &[&str] = &["op", "stack"];
const COUNTER_KEYS_WITH_DEST: &[&str] = &["op", "stack", "counter_destination"];
const RETURN_GY_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
];
const REANIMATE_LKI_KEYS: &[&str] = &[
    "op",
    "schema_version",
    "card",
    "expected_zone_change_counter",
    "controller",
    "entry_counter",
    "source",
    "tapped",
];
const GRANT_PROTECTION_KEYS: &[&str] = &["op", "card", "keyword", "ability_fragment"];
const ABILITY_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const PROTECTION_VALUE_KEYS: &[&str] = &["schema_version", "quality_kind", "quality"];
const DAMAGE_HISTORY_KEYS: &[&str] = &["kind"];

const ALLOWED_TARGET_KEYS_BASE: &[&str] = &[
    "categories",
    "count",
    "damage_history",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_CONTROLLER: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "damage_history",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_ID: &[&str] = &[
    "categories",
    "count",
    "damage_history",
    "id",
    "types_any",
    "zones",
];
const ALLOWED_TARGET_KEYS_WITH_CONTROLLER_AND_ID: &[&str] = &[
    "categories",
    "controller_relation",
    "count",
    "damage_history",
    "id",
    "types_any",
    "zones",
];

fn require_schema_v6(schema_version: u32, feature: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!("{feature} requires schema_version >= 6")));
    }
    Ok(())
}

fn check_map_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() != expected.len() || !expected.iter().all(|k| map.contains_key(*k)) {
        return Err(err(format!(
            "{label}: unexpected fields; expected {expected:?}"
        )));
    }
    Ok(())
}

/// Unified outcome wrapper for the four Wave 8G extension primitives.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum W8CounterSpellExtSpec {
    CounterStack(CounterStackExtSpec),
    ZoneChangeCounter(ZoneChangeCounterSpec),
    GrantProtection(GrantProtectionUntilEotSpec),
    DamageHistoryTarget(DamageHistoryTargetSpec),
}

// ---------------------------------------------------------------------------
// 1. counter_stack_target extended source/binding specs
// ---------------------------------------------------------------------------

/// Admitted stack target binding for `counter_stack_target`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CounterStackBinding {
    Target { slot: u8 },
    TargetGroupClause { clause_index: u8, item_index: u8 },
    ContextStack,
}

/// Admitted ability envelope for non-base `counter_stack_target`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterStackSourceKind {
    SpellStack,
    ActivatedBattlefield,
    TriggeredBattlefieldEnterSelf,
    TriggeredBattlefieldTurnedFaceUp,
    TriggeredBattlefieldSpellCast,
    TriggeredBattlefieldBecameTarget,
    TriggeredHandCycledSelf,
}

/// Strictly typed specification for extended `counter_stack_target` lowering.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CounterStackExtSpec {
    pub source_kind: CounterStackSourceKind,
    pub binding: CounterStackBinding,
    pub destination: CounterTargetDestination,
}

fn parse_counter_destination(raw: &str) -> LoweringResult<CounterTargetDestination> {
    match raw {
        "graveyard" => Ok(CounterTargetDestination::Graveyard),
        "exile" => Ok(CounterTargetDestination::Exile),
        "owner_hand" => Ok(CounterTargetDestination::OwnerHand),
        "library_top" => Ok(CounterTargetDestination::OwnerLibraryTop),
        "library_bottom" => Ok(CounterTargetDestination::OwnerLibraryBottom),
        other => Err(err(format!("unsupported counter_destination `{other}`"))),
    }
}

fn parse_counter_stack_binding(raw: &str) -> LoweringResult<CounterStackBinding> {
    if raw == TARGET_ZERO_BINDING {
        return Ok(CounterStackBinding::Target { slot: 0 });
    }
    if raw == CONTEXT_STACK_BINDING {
        return Ok(CounterStackBinding::ContextStack);
    }
    if let Some(rest) = raw.strip_prefix(TARGET_GROUP_CLAUSE_PREFIX) {
        let mut parts = rest.split('.');
        let clause_str = parts
            .next()
            .ok_or_else(|| err("invalid target_group clause binding"))?;
        let item_str = parts
            .next()
            .ok_or_else(|| err("invalid target_group item index"))?;
        if parts.next().is_some() {
            return Err(err("target_group clause binding has extra segments"));
        }
        let clause_index = clause_str
            .parse::<u8>()
            .map_err(|_| err("invalid target_group clause index"))?;
        let item_index = item_str
            .parse::<u8>()
            .map_err(|_| err("invalid target_group item index"))?;
        return Ok(CounterStackBinding::TargetGroupClause {
            clause_index,
            item_index,
        });
    }
    Err(err(format!(
        "unsupported counter_stack_target binding `{raw}`"
    )))
}

fn classify_counter_source_kind(
    ability_kind: &str,
    active_zone: &str,
    event: &str,
) -> LoweringResult<CounterStackSourceKind> {
    match (ability_kind, active_zone, event) {
        ("spell", "stack", "" | "resolve") => Ok(CounterStackSourceKind::SpellStack),
        ("activated", "battlefield", "" | "activate") => {
            Ok(CounterStackSourceKind::ActivatedBattlefield)
        }
        ("triggered", "battlefield", "permanent.enter.self") => {
            Ok(CounterStackSourceKind::TriggeredBattlefieldEnterSelf)
        }
        ("triggered", "battlefield", "permanent.turned_face_up") => {
            Ok(CounterStackSourceKind::TriggeredBattlefieldTurnedFaceUp)
        }
        ("triggered", "battlefield", "spell.cast") => {
            Ok(CounterStackSourceKind::TriggeredBattlefieldSpellCast)
        }
        ("triggered", "battlefield", "object.became_target") => {
            Ok(CounterStackSourceKind::TriggeredBattlefieldBecameTarget)
        }
        ("triggered", "hand", "card.cycled.self") => {
            Ok(CounterStackSourceKind::TriggeredHandCycledSelf)
        }
        _ => Err(err(format!(
            "unsupported counter_stack_target envelope ({ability_kind}, {active_zone}, {event})"
        ))),
    }
}

/// Validates and lowers extended `counter_stack_target` instructions (`schema_version >= 6`).
pub fn lower_counter_stack_ext(
    schema_version: u32,
    map: &Map<String, Value>,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
) -> LoweringResult<CounterStackExtSpec> {
    require_schema_v6(schema_version, "counter_stack_target extension")?;
    let has_dest = map.contains_key("counter_destination");
    if has_dest {
        check_map_exact_keys(map, COUNTER_KEYS_WITH_DEST, "counter_stack_target")?;
    } else {
        check_map_exact_keys(map, COUNTER_KEYS_BASE, "counter_stack_target")?;
    }
    let op = exact_str(&map["op"], "counter_stack_target.op")?;
    if op != "counter_stack_target" {
        return Err(err(format!(
            "expected op `counter_stack_target`, got `{op}`"
        )));
    }
    let stack = exact_str(&map["stack"], "counter_stack_target.stack")?;
    let binding = parse_counter_stack_binding(stack)?;
    let destination = if has_dest {
        parse_counter_destination(exact_str(
            &map["counter_destination"],
            "counter_stack_target.counter_destination",
        )?)?
    } else {
        CounterTargetDestination::Graveyard
    };
    let source_kind = classify_counter_source_kind(ability_kind, active_zone, event)?;
    let is_context_stack_trigger = matches!(
        source_kind,
        CounterStackSourceKind::TriggeredBattlefieldSpellCast
            | CounterStackSourceKind::TriggeredBattlefieldBecameTarget
    );
    if is_context_stack_trigger && binding != CounterStackBinding::ContextStack {
        return Err(err(format!(
            "{event} triggered counter_stack_target requires `$context.stack` binding"
        )));
    }
    if binding == CounterStackBinding::ContextStack && !is_context_stack_trigger {
        return Err(err(
            "`$context.stack` binding is only valid on battlefield spell.cast or object.became_target triggers",
        ));
    }
    Ok(CounterStackExtSpec {
        source_kind,
        binding,
        destination,
    })
}

fn is_admitted_stack_target_for_counter(
    source_kind: CounterStackSourceKind,
    req: &TargetRequirement,
) -> LoweringResult<()> {
    match req {
        TargetRequirement::StackSpell { exclude_self, .. } => {
            if source_kind == CounterStackSourceKind::SpellStack && !*exclude_self {
                return Err(err(
                    "spell counter_stack_target requires exclude_self: true",
                ));
            }
            Ok(())
        }
        TargetRequirement::StackAbility { .. } => Ok(()),
        TargetRequirement::StackSpellOrAbility { exclude_self, .. } => {
            if source_kind == CounterStackSourceKind::SpellStack && !*exclude_self {
                return Err(err(
                    "spell counter_stack_target requires exclude_self: true",
                ));
            }
            Ok(())
        }
        other => Err(err(format!(
            "counter_stack_target requires a stack target, got {other:?}"
        ))),
    }
}

/// Lowers already-representable `counter_stack_target` shapes directly into
/// `Operation::CounterStackTarget` or `Operation::CounterContextStack` (`schema_version >= 6`).
///
/// Covers:
/// - `activated` / `battlefield` (`""` | `"activate"`), `$target.0`, `StackSpell`, `StackAbility`, or `StackSpellOrAbility`
/// - `spell` / `stack` (`""` | `"resolve"`), `$target.0`, `StackAbility` (or `StackSpell` / `StackSpellOrAbility` w/ `exclude_self: true`)
/// - `triggered` / `battlefield` / `permanent.enter.self`, `$target.0`, `StackSpell`, `StackAbility`, or `StackSpellOrAbility`
/// - `triggered` / `battlefield` / `permanent.turned_face_up`, `$target.0`, `StackSpell`, `StackAbility`, or `StackSpellOrAbility`
/// - `triggered` / `battlefield` / `spell.cast`, `$context.stack` (untargeted) -> `Operation::CounterContextStack`
/// - `triggered` / `battlefield` / `object.became_target`, `$context.stack` (untargeted) -> `Operation::CounterContextStack`
/// - `spell` / `stack` (`""` | `"resolve"`), `$target_group.clause_0.0`, slot 0 stack target
///
/// Fails closed on shapes requiring engine additions (`card.cycled.self` dedicated `Timing::Cycled`).
pub fn lower_counter_stack_target_native_ext(
    schema_version: u32,
    map: &Map<String, Value>,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let spec = lower_counter_stack_ext(schema_version, map, ability_kind, active_zone, event)?;
    let target_slot: u8 = match (spec.source_kind, &spec.binding) {
        (CounterStackSourceKind::TriggeredHandCycledSelf, _) => {
            return Err(err(
                "card.cycled.self counter_stack_target requires dedicated Timing::Cycled (separate from Timing::Discard)",
            ));
        }
        (
            CounterStackSourceKind::TriggeredBattlefieldSpellCast
            | CounterStackSourceKind::TriggeredBattlefieldBecameTarget,
            CounterStackBinding::ContextStack,
        ) => {
            if !targets.is_empty() {
                return Err(err(
                    "`$context.stack` counter_stack_target does not accept targets",
                ));
            }
            return Ok(Operation::CounterContextStack {
                destination: spec.destination,
            });
        }
        (_, CounterStackBinding::Target { slot: 0 }) => {
            if targets.len() != 1 {
                return Err(err(
                    "counter_stack_target `$target.0` requires exactly one target slot",
                ));
            }
            0
        }
        (
            CounterStackSourceKind::SpellStack,
            CounterStackBinding::TargetGroupClause {
                clause_index: 0,
                item_index: 0,
            },
        ) => {
            if targets.is_empty() {
                return Err(err(
                    "counter_stack_target `$target_group.clause_0.0` requires at least one target slot",
                ));
            }
            0
        }
        _ => {
            return Err(err(format!(
                "unsupported native counter_stack_target binding {:?} for {:?}",
                spec.binding, spec.source_kind
            )));
        }
    };
    is_admitted_stack_target_for_counter(spec.source_kind, &targets[target_slot as usize])?;
    Ok(Operation::CounterStackTarget {
        target: target_slot,
        destination: spec.destination,
    })
}

/// Fail-closed validation hook for `card.cycled.self` triggers (`schema_version >= 6`).
/// Ensures callers validate envelope shape while refusing to alias onto `Timing::Discard`.
pub fn validate_cycled_self_trigger_envelope(
    schema_version: u32,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
) -> LoweringResult<()> {
    require_schema_v6(schema_version, "card.cycled.self trigger")?;
    if ability_kind != "triggered" || active_zone != "hand" || event != "card.cycled.self" {
        return Err(err(format!(
            "unsupported cycling trigger envelope ({ability_kind}, {active_zone}, {event})"
        )));
    }
    Err(err(
        "card.cycled.self trigger requires a dedicated Timing::Cycled event (separate from Timing::Discard to avoid double-triggering)",
    ))
}

// ---------------------------------------------------------------------------
// 2. expected_zone_change_counter LKI bindings
// ---------------------------------------------------------------------------

/// Opcode carrying `expected_zone_change_counter` LKI verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneChangeCounterOp {
    ReturnGraveyardCardToOwnerHand,
    Reanimate,
}

/// Strictly typed specification for context-card LKI zone-change-counter instructions.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneChangeCounterSpec {
    pub op: ZoneChangeCounterOp,
    pub inner_schema_version: u64,
    pub card_binding: String,
    pub expected_zcc_binding: String,
    pub controller: Option<String>,
    pub source: Option<String>,
    pub tapped: Option<bool>,
}

/// Validates and lowers `return_graveyard_card_to_owner_hand` or `reanimate` instructions
/// carrying `expected_zone_change_counter` (`schema_version >= 6`).
pub fn lower_expected_zone_change_counter_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<ZoneChangeCounterSpec> {
    require_schema_v6(schema_version, "expected_zone_change_counter instruction")?;
    let op_str = map
        .get("op")
        .ok_or_else(|| err("missing `op` on LKI instruction"))?;
    let op_str = exact_str(op_str, "lki.op")?;
    match op_str {
        "return_graveyard_card_to_owner_hand" => {
            check_map_exact_keys(map, RETURN_GY_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "lki.schema_version")?;
            if inner_sv != 2 {
                return Err(err(format!(
                    "{op_str} with expected_zone_change_counter requires inner schema_version == 2"
                )));
            }
            let card = exact_str(&map["card"], "lki.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "lki.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI return_graveyard_card_to_owner_hand requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: None,
                source: None,
                tapped: None,
            })
        }
        "reanimate" => {
            check_map_exact_keys(map, REANIMATE_LKI_KEYS, op_str)?;
            let inner_sv = exact_u64(&map["schema_version"], "reanimate.schema_version")?;
            if inner_sv != 2 {
                return Err(err(
                    "reanimate with expected_zone_change_counter requires inner schema_version == 2",
                ));
            }
            let card = exact_str(&map["card"], "reanimate.card")?;
            let zcc = exact_str(
                &map["expected_zone_change_counter"],
                "reanimate.expected_zone_change_counter",
            )?;
            if card != CONTEXT_CARD_BINDING || zcc != CONTEXT_CARD_ZCC_BINDING {
                return Err(err(
                    "LKI reanimate requires `$context.card` and `$context.card_zone_change_counter`",
                ));
            }
            if !map["entry_counter"].is_null() {
                return Err(err(
                    "LKI reanimate currently admits only null entry_counter",
                ));
            }
            let controller = exact_str(&map["controller"], "reanimate.controller")?;
            let source = exact_str(&map["source"], "reanimate.source")?;
            let tapped = exact_bool(&map["tapped"], "reanimate.tapped")?;
            Ok(ZoneChangeCounterSpec {
                op: ZoneChangeCounterOp::Reanimate,
                inner_schema_version: inner_sv,
                card_binding: card.to_string(),
                expected_zcc_binding: zcc.to_string(),
                controller: Some(controller.to_string()),
                source: Some(source.to_string()),
                tapped: Some(tapped),
            })
        }
        other => Err(err(format!(
            "unsupported expected_zone_change_counter op `{other}`"
        ))),
    }
}

// ---------------------------------------------------------------------------
// 3. grant_keyword_until_end_of_turn with ability_fragment (Protection)
// ---------------------------------------------------------------------------

/// Admitted protection colors in mined corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub enum ProtectionColor {
    W,
    U,
    B,
    R,
    G,
}

/// Admitted protection card types in mined corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProtectionCardType {
    Artifact,
}

/// Typed protection quality inside `ability_fragment.value`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "quality_kind", content = "quality", rename_all = "snake_case")]
pub enum ProtectionQuality {
    Color(ProtectionColor),
    CardType(ProtectionCardType),
}

/// Typed `ability_fragment` payload for parameterized Protection grants.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionAbilityFragmentSpec {
    pub schema_version: u64,
    pub quality: ProtectionQuality,
}

/// Strictly typed specification for `grant_keyword_until_end_of_turn` with `ability_fragment`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GrantProtectionUntilEotSpec {
    pub card_binding: String,
    pub fragment: ProtectionAbilityFragmentSpec,
}

/// Validates and lowers `grant_keyword_until_end_of_turn` carrying `ability_fragment`
/// (`schema_version >= 6`).
pub fn lower_grant_protection_fragment_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<GrantProtectionUntilEotSpec> {
    require_schema_v6(
        schema_version,
        "grant_keyword_until_end_of_turn.ability_fragment",
    )?;
    check_map_exact_keys(
        map,
        GRANT_PROTECTION_KEYS,
        "grant_keyword_until_end_of_turn",
    )?;
    let op = exact_str(&map["op"], "grant_protection.op")?;
    if op != "grant_keyword_until_end_of_turn" {
        return Err(err(format!(
            "expected op `grant_keyword_until_end_of_turn`, got `{op}`"
        )));
    }
    let card = exact_str(&map["card"], "grant_protection.card")?;
    if card != TARGET_ZERO_BINDING {
        return Err(err("grant_protection requires `$target.0` card binding"));
    }
    let keyword = exact_str(&map["keyword"], "grant_protection.keyword")?;
    if keyword != "Protection" {
        return Err(err(format!(
            "ability_fragment only supports keyword `Protection`, got `{keyword}`"
        )));
    }
    let frag = has_exact_keys(
        &map["ability_fragment"],
        ABILITY_FRAGMENT_KEYS,
        "ability_fragment",
    )?;
    let kind = exact_str(&frag["kind"], "ability_fragment.kind")?;
    if kind != "protection" {
        return Err(err(format!("unsupported ability_fragment.kind `{kind}`")));
    }
    let val = has_exact_keys(
        &frag["value"],
        PROTECTION_VALUE_KEYS,
        "ability_fragment.value",
    )?;
    require_version_one(
        &val["schema_version"],
        "ability_fragment.value.schema_version",
    )?;
    let quality_kind = exact_str(&val["quality_kind"], "ability_fragment.value.quality_kind")?;
    let quality_str = exact_str(&val["quality"], "ability_fragment.value.quality")?;
    let quality = match (quality_kind, quality_str) {
        ("color", "W") => ProtectionQuality::Color(ProtectionColor::W),
        ("color", "U") => ProtectionQuality::Color(ProtectionColor::U),
        ("color", "B") => ProtectionQuality::Color(ProtectionColor::B),
        ("color", "R") => ProtectionQuality::Color(ProtectionColor::R),
        ("color", "G") => ProtectionQuality::Color(ProtectionColor::G),
        ("card_type", "artifact") => ProtectionQuality::CardType(ProtectionCardType::Artifact),
        _ => {
            return Err(err(format!(
                "unsupported protection quality ({quality_kind}, {quality_str})"
            )));
        }
    };
    Ok(GrantProtectionUntilEotSpec {
        card_binding: card.to_string(),
        fragment: ProtectionAbilityFragmentSpec {
            schema_version: 1,
            quality,
        },
    })
}

// ---------------------------------------------------------------------------
// 4. target schema `damage_history` filter
// ---------------------------------------------------------------------------

/// Admitted `damage_history.kind` predicates mined from the corpus.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageHistoryKind {
    WasDealtDamage,
    DealtDamageToActor,
    DealtDamage,
}

/// Strictly typed `damage_history` filter object.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageHistoryTargetFilter {
    pub kind: DamageHistoryKind,
}

/// Strictly typed target schema wrapper for `damage_history` permanent targets.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DamageHistoryTargetSpec {
    pub id: Option<String>,
    pub count: u64,
    pub controller_relation: Option<String>,
    pub types_any: Vec<String>,
    pub damage_history: DamageHistoryTargetFilter,
}

/// Validates and lowers a target schema containing `damage_history` (`schema_version >= 6`).
pub fn lower_damage_history_target_ext(
    schema_version: u32,
    map: &Map<String, Value>,
) -> LoweringResult<DamageHistoryTargetSpec> {
    require_schema_v6(schema_version, "target.damage_history")?;
    let has_ctrl = map.contains_key("controller_relation");
    let has_id = map.contains_key("id");
    let expected = match (has_ctrl, has_id) {
        (false, false) => ALLOWED_TARGET_KEYS_BASE,
        (true, false) => ALLOWED_TARGET_KEYS_WITH_CONTROLLER,
        (false, true) => ALLOWED_TARGET_KEYS_WITH_ID,
        (true, true) => ALLOWED_TARGET_KEYS_WITH_CONTROLLER_AND_ID,
    };
    check_map_exact_keys(map, expected, "damage_history target schema")?;
    let cats = exact_str_list(&map["categories"], "target.categories")?;
    if cats != ["permanent"] {
        return Err(err(
            "damage_history target requires categories == [\"permanent\"]",
        ));
    }
    let zones = exact_str_list(&map["zones"], "target.zones")?;
    if zones != ["battlefield"] {
        return Err(err(
            "damage_history target requires zones == [\"battlefield\"]",
        ));
    }
    let count = exact_u64(&map["count"], "target.count")?;
    if count != 1 {
        return Err(err("damage_history target currently requires count == 1"));
    }
    let types_any_raw = exact_str_list(&map["types_any"], "target.types_any")?;
    if types_any_raw.is_empty() {
        return Err(err("damage_history target requires non-empty types_any"));
    }
    for ty in &types_any_raw {
        if !matches!(*ty, "creature" | "planeswalker") {
            return Err(err(format!(
                "unsupported damage_history target type `{ty}`"
            )));
        }
    }
    let controller_relation = if has_ctrl {
        let rel = exact_str(&map["controller_relation"], "target.controller_relation")?;
        if rel != "opponent" {
            return Err(err(format!(
                "unsupported damage_history controller_relation `{rel}`"
            )));
        }
        Some(rel.to_string())
    } else {
        None
    };
    let id = if has_id {
        Some(exact_str(&map["id"], "target.id")?.to_string())
    } else {
        None
    };
    let dh_obj = has_exact_keys(
        &map["damage_history"],
        DAMAGE_HISTORY_KEYS,
        "target.damage_history",
    )?;
    let kind = match exact_str(&dh_obj["kind"], "target.damage_history.kind")? {
        "was_dealt_damage" => DamageHistoryKind::WasDealtDamage,
        "dealt_damage_to_actor" => DamageHistoryKind::DealtDamageToActor,
        "dealt_damage" => DamageHistoryKind::DealtDamage,
        other => {
            return Err(err(format!("unsupported damage_history.kind `{other}`")));
        }
    };
    Ok(DamageHistoryTargetSpec {
        id,
        count,
        controller_relation,
        types_any: types_any_raw.into_iter().map(str::to_string).collect(),
        damage_history: DamageHistoryTargetFilter { kind },
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn test_counter_stack_ext_accepts_non_spell_and_rejects_bad_schema_or_keys() {
        let val = json!({"op": "counter_stack_target", "stack": "$target.0"});
        let map = val.as_object().unwrap();
        let spec = lower_counter_stack_ext(6, map, "activated", "battlefield", "activate").unwrap();
        assert_eq!(
            spec.source_kind,
            CounterStackSourceKind::ActivatedBattlefield
        );
        assert_eq!(spec.binding, CounterStackBinding::Target { slot: 0 });
        assert_eq!(spec.destination, CounterTargetDestination::Graveyard);

        assert!(lower_counter_stack_ext(5, map, "activated", "battlefield", "activate").is_err());

        let extra = json!({"op": "counter_stack_target", "stack": "$target.0", "extra": true});
        assert!(
            lower_counter_stack_ext(
                6,
                extra.as_object().unwrap(),
                "activated",
                "battlefield",
                "activate"
            )
            .is_err()
        );
    }

    #[test]
    fn test_counter_stack_ext_accepts_clause_group_and_context_stack() {
        let clause = json!({"op": "counter_stack_target", "stack": "$target_group.clause_0.0"});
        let spec1 =
            lower_counter_stack_ext(6, clause.as_object().unwrap(), "spell", "stack", "resolve")
                .unwrap();
        assert_eq!(
            spec1.binding,
            CounterStackBinding::TargetGroupClause {
                clause_index: 0,
                item_index: 0
            }
        );

        let ctx = json!({"op": "counter_stack_target", "stack": "$context.stack"});
        let spec2 = lower_counter_stack_ext(
            6,
            ctx.as_object().unwrap(),
            "triggered",
            "battlefield",
            "spell.cast",
        )
        .unwrap();
        assert_eq!(spec2.binding, CounterStackBinding::ContextStack);
        let spec3 = lower_counter_stack_ext(
            6,
            ctx.as_object().unwrap(),
            "triggered",
            "battlefield",
            "object.became_target",
        )
        .unwrap();
        assert_eq!(
            spec3.source_kind,
            CounterStackSourceKind::TriggeredBattlefieldBecameTarget
        );
        assert_eq!(spec3.binding, CounterStackBinding::ContextStack);
        let tgt0 = json!({"op": "counter_stack_target", "stack": "$target.0"});
        assert!(
            lower_counter_stack_ext(
                6,
                tgt0.as_object().unwrap(),
                "triggered",
                "battlefield",
                "object.became_target"
            )
            .is_err()
        );
        assert!(
            lower_counter_stack_ext(
                6,
                ctx.as_object().unwrap(),
                "activated",
                "battlefield",
                "activate"
            )
            .is_err()
        );
    }

    #[test]
    fn test_expected_zone_change_counter_return_and_reanimate() {
        let ret = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter"
        });
        let spec = lower_expected_zone_change_counter_ext(6, ret.as_object().unwrap()).unwrap();
        assert_eq!(spec.op, ZoneChangeCounterOp::ReturnGraveyardCardToOwnerHand);
        assert_eq!(spec.inner_schema_version, 2);

        let rean = json!({
            "op": "reanimate",
            "schema_version": 2,
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "controller": "$controller",
            "entry_counter": null,
            "source": "$stack",
            "tapped": false
        });
        let rspec = lower_expected_zone_change_counter_ext(6, rean.as_object().unwrap()).unwrap();
        assert_eq!(rspec.op, ZoneChangeCounterOp::Reanimate);
        assert_eq!(rspec.tapped, Some(false));
        assert!(lower_expected_zone_change_counter_ext(5, ret.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_grant_protection_fragment_color_and_card_type() {
        let color = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$target.0",
            "keyword": "Protection",
            "ability_fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "color", "quality": "W" }
            }
        });
        let s1 = lower_grant_protection_fragment_ext(6, color.as_object().unwrap()).unwrap();
        assert_eq!(
            s1.fragment.quality,
            ProtectionQuality::Color(ProtectionColor::W)
        );

        let art = json!({
            "op": "grant_keyword_until_end_of_turn",
            "card": "$target.0",
            "keyword": "Protection",
            "ability_fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "artifact" }
            }
        });
        let s2 = lower_grant_protection_fragment_ext(6, art.as_object().unwrap()).unwrap();
        assert_eq!(
            s2.fragment.quality,
            ProtectionQuality::CardType(ProtectionCardType::Artifact)
        );
        assert!(lower_grant_protection_fragment_ext(5, art.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_damage_history_target_filter_variants_and_rejections() {
        let t1 = json!({
            "categories": ["permanent"],
            "controller_relation": "opponent",
            "count": 1,
            "damage_history": { "kind": "was_dealt_damage" },
            "types_any": ["creature", "planeswalker"],
            "zones": ["battlefield"]
        });
        let s1 = lower_damage_history_target_ext(6, t1.as_object().unwrap()).unwrap();
        assert_eq!(s1.damage_history.kind, DamageHistoryKind::WasDealtDamage);
        assert_eq!(s1.controller_relation.as_deref(), Some("opponent"));

        let t2 = json!({
            "categories": ["permanent"],
            "count": 1,
            "damage_history": { "kind": "dealt_damage_to_actor" },
            "id": "mode_2_target_1",
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        let s2 = lower_damage_history_target_ext(6, t2.as_object().unwrap()).unwrap();
        assert_eq!(
            s2.damage_history.kind,
            DamageHistoryKind::DealtDamageToActor
        );
        assert_eq!(s2.id.as_deref(), Some("mode_2_target_1"));

        let bad = json!({
            "categories": ["permanent"],
            "count": 1,
            "damage_history": { "kind": "unknown_kind" },
            "types_any": ["creature"],
            "zones": ["battlefield"]
        });
        assert!(lower_damage_history_target_ext(6, bad.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_counter_stack_target_native_ext_admits_existing_engine_shapes() {
        use _np_rules_native::game::artifacts::action_targets::StackAbilityKind;

        let base = json!({"op": "counter_stack_target", "stack": "$target.0"});
        let base_map = base.as_object().unwrap();

        let spell_tgt = vec![TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let spell_self_tgt = vec![TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        }];
        let abil_tgt = vec![TargetRequirement::StackAbility {
            kind: StackAbilityKind::Activated,
            source_predicate: None,
        }];

        // Activated / battlefield: spell (incl. exclude_self: false) and ability
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "activated",
                "battlefield",
                "activate",
                &spell_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "activated",
                "battlefield",
                "activate",
                &spell_self_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "activated",
                "battlefield",
                "activate",
                &abil_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );

        // Spell / stack: StackAbility (Bind/Squelch/Rust/Stifle) + exile dest (Defabricate mode)
        let exile = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "counter_destination": "exile"
        });
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                exile.as_object().unwrap(),
                "spell",
                "stack",
                "resolve",
                &abil_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Exile
            }
        );

        // Spell / stack: target_group clause_0.0 with 2 target slots (Essence Capture)
        let group = json!({"op": "counter_stack_target", "stack": "$target_group.clause_0.0"});
        let two_targets = vec![
            TargetRequirement::StackSpell {
                exclude_self: true,
                predicate: None,
            },
            TargetRequirement::Creature,
        ];
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                group.as_object().unwrap(),
                "spell",
                "stack",
                "resolve",
                &two_targets
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );

        // Spell / stack: StackSpellOrAbility with exclude_self: true (Disallow, Voidslime)
        let both_tgt = vec![TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: None,
        }];
        let both_self_tgt = vec![TargetRequirement::StackSpellOrAbility {
            exclude_self: false,
            predicate: None,
        }];
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "spell",
                "stack",
                "resolve",
                &both_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                exile.as_object().unwrap(),
                "spell",
                "stack",
                "resolve",
                &both_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Exile
            }
        );
        // Activated / battlefield & ETB triggered admit StackSpellOrAbility (incl. exclude_self: false)
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "activated",
                "battlefield",
                "activate",
                &both_self_tgt
            )
            .unwrap(),
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard
            }
        );
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "triggered",
                "battlefield",
                "permanent.enter.self",
                &both_self_tgt
            )
            .is_ok()
        );
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "triggered",
                "battlefield",
                "permanent.turned_face_up",
                &both_self_tgt
            )
            .is_ok()
        );

        // Triggered ETB & TurnedFaceUp
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "triggered",
                "battlefield",
                "permanent.enter.self",
                &spell_tgt
            )
            .is_ok()
        );
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "triggered",
                "battlefield",
                "permanent.turned_face_up",
                &spell_tgt
            )
            .is_ok()
        );

        // Triggered spell.cast & object.became_target with untargeted $context.stack
        let ctx = json!({"op": "counter_stack_target", "stack": "$context.stack"});
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                ctx.as_object().unwrap(),
                "triggered",
                "battlefield",
                "spell.cast",
                &[]
            )
            .unwrap(),
            Operation::CounterContextStack {
                destination: CounterTargetDestination::Graveyard
            }
        );
        let ctx_exile = json!({
            "op": "counter_stack_target",
            "stack": "$context.stack",
            "counter_destination": "exile"
        });
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                ctx_exile.as_object().unwrap(),
                "triggered",
                "battlefield",
                "spell.cast",
                &[]
            )
            .unwrap(),
            Operation::CounterContextStack {
                destination: CounterTargetDestination::Exile
            }
        );
        assert_eq!(
            lower_counter_stack_target_native_ext(
                6,
                ctx.as_object().unwrap(),
                "triggered",
                "battlefield",
                "object.became_target",
                &[]
            )
            .unwrap(),
            Operation::CounterContextStack {
                destination: CounterTargetDestination::Graveyard
            }
        );
    }

    #[test]
    fn test_counter_stack_target_native_ext_rejects_missing_engine_shapes() {
        let base = json!({"op": "counter_stack_target", "stack": "$target.0"});
        let base_map = base.as_object().unwrap();

        // Spell cannot allow exclude_self: false
        let spell_self_tgt = vec![TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        }];
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "spell",
                "stack",
                "resolve",
                &spell_self_tgt
            )
            .is_err()
        );

        // Spell cannot allow exclude_self: false on StackSpellOrAbility
        let both_self_tgt = vec![TargetRequirement::StackSpellOrAbility {
            exclude_self: false,
            predicate: None,
        }];
        let err_msg = lower_counter_stack_target_native_ext(
            6,
            base_map,
            "spell",
            "stack",
            "resolve",
            &both_self_tgt,
        )
        .unwrap_err()
        .to_string();
        assert!(err_msg.contains("exclude_self: true"));

        // $context.stack with unexpected targets rejected
        let ctx = json!({"op": "counter_stack_target", "stack": "$context.stack"});
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                ctx.as_object().unwrap(),
                "triggered",
                "battlefield",
                "spell.cast",
                &spell_self_tgt
            )
            .is_err()
        );
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                ctx.as_object().unwrap(),
                "triggered",
                "battlefield",
                "object.became_target",
                &spell_self_tgt
            )
            .is_err()
        );
        // object.became_target with $target.0 rejected
        assert!(
            lower_counter_stack_target_native_ext(
                6,
                base_map,
                "triggered",
                "battlefield",
                "object.became_target",
                &spell_self_tgt
            )
            .is_err()
        );

        // card.cycled.self rejected
        assert!(
            validate_cycled_self_trigger_envelope(6, "triggered", "hand", "card.cycled.self")
                .is_err()
        );
        assert!(
            validate_cycled_self_trigger_envelope(5, "triggered", "hand", "card.cycled.self")
                .is_err()
        );
    }
}
