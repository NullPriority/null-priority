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

use crate::lowering::context::{LoweringResult, exact_str, err};
use crate::lowering::continuous::grants::protection::GrantProtectionUntilEotSpec;
use crate::lowering::triggers::combat::damage_counter_spell_ext::DamageHistoryTargetSpec;
use crate::lowering::triggers::entry_and_zone::counters::ZoneChangeCounterSpec;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CounterTargetDestination, Operation};

pub(crate) const CONTEXT_CARD_BINDING: &str = "$context.card";
pub(crate) const CONTEXT_CARD_ZCC_BINDING: &str = "$context.card_zone_change_counter";
pub(crate) const CONTEXT_STACK_BINDING: &str = "$context.stack";
pub(crate) const TARGET_ZERO_BINDING: &str = "$target.0";
pub(crate) const TARGET_GROUP_CLAUSE_PREFIX: &str = "$target_group.clause_";

const COUNTER_KEYS_BASE: &[&str] = &["op", "stack"];
const COUNTER_KEYS_WITH_DEST: &[&str] = &["op", "stack", "counter_destination"];

pub(crate) fn require_schema_v6(schema_version: u32, feature: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(err(format!("{feature} requires schema_version >= 6")));
    }
    Ok(())
}

pub(crate) fn check_map_exact_keys(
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
pub(crate) enum W8CounterSpellExtSpec {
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
pub(crate) enum CounterStackBinding {
    Target { slot: u8 },
    TargetGroupClause { clause_index: u8, item_index: u8 },
    ContextStack,
}

/// Admitted ability envelope for non-base `counter_stack_target`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CounterStackSourceKind {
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
pub(crate) struct CounterStackExtSpec {
    pub(crate) source_kind: CounterStackSourceKind,
    pub(crate) binding: CounterStackBinding,
    pub(crate) destination: CounterTargetDestination,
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
pub(crate) fn lower_counter_stack_ext(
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
pub(crate) fn lower_counter_stack_target_native_ext(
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::triggers::cycling::validate_cycled_self_trigger_envelope;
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
