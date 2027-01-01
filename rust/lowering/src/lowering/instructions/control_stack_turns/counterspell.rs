//! Extended `counter_stack_target` lowering helpers for non-base stack sources,
//! conditional spell counters, and ability-counter activation locks.
//!
//! Admitted forms share the runtime's exact stack target and counter transaction.
//! Conditional forms lacking an authenticated operand or mutation fail closed.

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
pub(crate) const TARGET_ZERO_CONTROLLER_BINDING: &str = "$target.current_controller.0";
pub(crate) const TARGET_GROUP_CLAUSE_PREFIX: &str = "$target_group.clause_";
pub(crate) const TARGET_GROUP_CLAUSE_0_BINDING: &str = "$target_group.clause_0.0";
pub(crate) const TARGET_GROUP_CLAUSE_0_CONTROLLER_BINDING: &str =
    "$target_group.clause_0.current_controller.0";

const COUNTER_UNLESS_PAY_KEYS: &[&str] = &["op", "cost", "player", "schema_version", "stack"];

/// Classified dynamic generic mana cost shape for `counter_unless_pay` (schema_version 3).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum DynamicCounterUnlessGeneric {
    PublicQueryEffectAmount,
    ScalarPublicCharacteristicAggregate,
    TargetManaValue,
    OnePlusParty,
}

impl DynamicCounterUnlessGeneric {
    pub(crate) fn missing_runtime_note(self) -> &'static str {
        match self {
            Self::PublicQueryEffectAmount => {
                "Operation::CounterUnlessPaidAmount (AmountExpr::PublicQuery)"
            }
            Self::ScalarPublicCharacteristicAggregate => {
                "Operation::CounterUnlessPaidAmount (public_characteristic_aggregate)"
            }
            Self::TargetManaValue => {
                "Operation::CounterUnlessPaidAmount (target spell mana value)"
            }
            Self::OnePlusParty => "Operation::CounterUnlessPaidAmount (1 + party count)",
        }
    }
}

fn classify_counter_unless_pay_dynamic_cost(
    map: &Map<String, Value>,
) -> LoweringResult<(DynamicCounterUnlessGeneric, &Value)> {
    check_map_exact_keys(map, COUNTER_UNLESS_PAY_KEYS, "counter_unless_pay")?;
    if exact_str(&map["op"], "counter_unless_pay.op")? != "counter_unless_pay" {
        return Err(err("expected op `counter_unless_pay`"));
    }
    if map["schema_version"].as_u64() != Some(3) {
        return Err(err(
            "dynamic counter_unless_pay requires schema_version 3",
        ));
    }
    let player = exact_str(&map["player"], "counter_unless_pay.player")?;
    let stack = exact_str(&map["stack"], "counter_unless_pay.stack")?;
    let binding_ok = (stack == TARGET_ZERO_BINDING && player == TARGET_ZERO_CONTROLLER_BINDING)
        || (stack == TARGET_GROUP_CLAUSE_0_BINDING
            && player == TARGET_GROUP_CLAUSE_0_CONTROLLER_BINDING);
    if !binding_ok {
        return Err(err(
            "counter_unless_pay must quote targeted spell's controller",
        ));
    }
    let cost = map["cost"]
        .as_object()
        .ok_or_else(|| err("counter_unless_pay cost must be an object"))?;
    for color in ["W", "U", "B", "R", "G", "C"] {
        if cost.get(color).and_then(Value::as_u64).unwrap_or(0) != 0 {
            return Err(err(
                "dynamic counter_unless_pay does not support colored mana pips",
            ));
        }
    }
    let generic_value = cost
        .get("GENERIC")
        .ok_or_else(|| err("dynamic counter_unless_pay requires object `cost.GENERIC`"))?;
    let generic = generic_value
        .as_object()
        .ok_or_else(|| err("dynamic counter_unless_pay requires object `cost.GENERIC`"))?;
    let shape = match generic.get("kind").and_then(Value::as_str) {
        Some("public_query_effect_amount") => {
            if generic.get("schema_version").and_then(Value::as_u64) != Some(1) {
                return Err(err(
                    "counter_unless_pay public_query_effect_amount requires schema_version 1",
                ));
            }
            DynamicCounterUnlessGeneric::PublicQueryEffectAmount
        }
        Some("scalar_effect_amount") => {
            if generic.get("origin").and_then(Value::as_str)
                != Some("public_characteristic_aggregate")
            {
                return Err(err(
                    "unsupported counter_unless_pay scalar_effect_amount origin",
                ));
            }
            DynamicCounterUnlessGeneric::ScalarPublicCharacteristicAggregate
        }
        Some("counter_payment_target_mana_value") => {
            if generic.get("schema_version").and_then(Value::as_u64) != Some(1) {
                return Err(err(
                    "counter_payment_target_mana_value requires schema_version 1",
                ));
            }
            DynamicCounterUnlessGeneric::TargetManaValue
        }
        Some("counter_payment_one_plus_party") => {
            if generic.get("schema_version").and_then(Value::as_u64) != Some(1) {
                return Err(err(
                    "counter_payment_one_plus_party requires schema_version 1",
                ));
            }
            DynamicCounterUnlessGeneric::OnePlusParty
        }
        other => {
            return Err(err(format!(
                "unsupported dynamic counter_unless_pay GENERIC kind {other:?}"
            )));
        }
    };
    if shape != DynamicCounterUnlessGeneric::PublicQueryEffectAmount {
        check_map_exact_keys(cost, &["W", "U", "B", "R", "G", "C", "GENERIC"], "dynamic counter cost")?;
        if ["W", "U", "B", "R", "G", "C"].iter().any(|color| cost.get(*color).and_then(Value::as_u64) != Some(0)) {
            return Err(err("dynamic counter generic price requires exactly zero colored pips"));
        }
    }
    Ok((shape, generic_value))
}

/// Validate a `counter_unless_pay` instruction carrying a dynamic `cost.GENERIC` object
/// (`schema_version == 3`) and return a structured fail-closed diagnostic naming the
/// missing runtime primitive rather than misreporting the payer binding.
pub(crate) fn validate_counter_unless_pay_dynamic_cost(
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    let (shape, _) = classify_counter_unless_pay_dynamic_cost(map)?;
    Err(err(format!(
        "dynamic counter_unless_pay requires runtime {}",
        shape.missing_runtime_note()
    )))
}

/// Lower a `counter_unless_pay` instruction with dynamic `cost.GENERIC` (`schema_version == 3`).
/// The supported current board queries share `Operation::CounterUnlessPaidAmount`.
/// Stack mana value needs a stack-characteristics operand with copied X.
pub(crate) fn lower_counter_unless_pay_dynamic_cost(
    schema_version: u16,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let (shape, generic_value) = classify_counter_unless_pay_dynamic_cost(map)?;
    use _np_rules_native::game::artifacts::{
        CardType, ControllerRelation, ObjectPredicate,
        quantity::{AmountArithmetic, AmountExpr, EffectiveStat, ObjectRead, QueryDomain, QueryQuantity, QueryReduction},
    };
    use _np_rules_native::game::state::Zone;
    require_schema_v6(u32::from(schema_version), "dynamic counter payment")?;
    let amount = match shape {
        DynamicCounterUnlessGeneric::PublicQueryEffectAmount =>
            crate::lowering::quantities::lower_amount(generic_value, schema_version)?,
        DynamicCounterUnlessGeneric::OnePlusParty => {
            check_map_exact_keys(generic_value.as_object().expect("classified generic price"),
                &["kind", "schema_version"], "party counter price")?;
            AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::PartySize,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                }),
                arithmetic: AmountArithmetic { offset: 1, ..AmountArithmetic::default() },
            }
        }
        DynamicCounterUnlessGeneric::ScalarPublicCharacteristicAggregate => {
            let expected = serde_json::json!({
                "aggregate": {
                    "characteristic": "power", "controller_relation": "source_controller",
                    "query": {
                        "colors_all": [], "colors_any": [], "controller": null,
                        "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                        "keywords_all": [], "known_to_actor": null, "owner": null,
                        "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null,
                        "types_all": ["creature"], "types_any": [], "zones": ["battlefield"],
                    },
                    "reduction": "maximum", "schema_version": 1,
                },
                "binding_id": null, "characteristic": null, "coefficient": 1,
                "history_fact": null, "kind": "scalar_effect_amount",
                "origin": "public_characteristic_aggregate", "schema_version": 3,
            });
            if generic_value != &expected {
                return Err(err("dynamic counter maximum requires the exact current controlled creature power query"));
            }
            AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController,
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Maximum(EffectiveStat::Power),
                },
                read: ObjectRead::Current,
            }
        }
        DynamicCounterUnlessGeneric::TargetManaValue => {
            check_map_exact_keys(generic_value.as_object().expect("classified target mana value"),
                &["kind", "schema_version"], "counter target mana value")?;
            if map["stack"].as_str() != Some(TARGET_ZERO_BINDING)
                || map["player"].as_str() != Some(TARGET_ZERO_CONTROLLER_BINDING)
            {
                return Err(err("mana-value counter payment requires one announced stack spell"));
            }
            AmountExpr::Captured(_np_rules_native::game::artifacts::quantity::BoundAmountRef::CounterTargetManaValue)
        }

    };
    amount.validate().map_err(|error| err(error.to_string()))?;
    Ok(Operation::CounterUnlessPaidAmount { target: 0, amount, result: None })
}

const COUNTER_KEYS_BASE: &[&str] = &["op", "stack"];
const COUNTER_KEYS_WITH_DEST: &[&str] = &["op", "stack", "counter_destination"];

const CONDITIONAL_COUNTER_FIELDS: &[(&str, &str)] = &[
    (
        "counter_if_controller_poisoned_version",
        "target spell controller poisoned check (not equivalent to OpponentPoisonAtLeast)",
    ),
    (
        "counter_if_controller_creature_count_greater_version",
        "controller vs target spell controller creature-count comparison",
    ),
    (
        "counter_if_mana_value_le_greatest_permanent_version",
        "target spell mana value <= greatest permanent mana value check",
    ),
    (
        "counter_if_shares_color_with_controlled_creature_version",
        "target spell shares color with controlled creature check",
    ),
    (
        "counter_if_no_mana_spent_version",
        "target spell no-mana-spent check",
    ),
    (
        "counter_if_mana_value_equals_announced_x",
        "target spell mana value == announced X check",
    ),
];
const COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD: &str = "countered_ability_activation_lock_v1";

fn classify_conditional_or_lock_counter_field(
    map: &Map<String, Value>,
) -> LoweringResult<()> {
    for &(field, missing_runtime) in CONDITIONAL_COUNTER_FIELDS {
        if map.contains_key(field) {
            check_map_exact_keys(
                map,
                &["op", "stack", field],
                "conditional counter_stack_target",
            )?;
            let op = exact_str(&map["op"], "counter_stack_target.op")?;
            if op != "counter_stack_target" {
                return Err(err(format!(
                    "expected op `counter_stack_target`, got `{op}`"
                )));
            }
            let stack = exact_str(&map["stack"], "counter_stack_target.stack")?;
            if stack != TARGET_ZERO_BINDING {
                return Err(err(format!(
                    "conditional counter_stack_target requires `$target.0`, got `{stack}`"
                )));
            }
            if map[field].as_u64() != Some(1) {
                return Err(err(format!(
                    "conditional counter_stack_target `{field}` requires version 1"
                )));
            }
            return Err(err(format!(
                "conditional counter_stack_target `{field}` requires runtime {missing_runtime}"
            )));
        }
    }
    if map.contains_key(COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD) {
        check_map_exact_keys(
            map,
            &["op", "stack", COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD],
            "counter_stack_target activation lock",
        )?;
        let op = exact_str(&map["op"], "counter_stack_target.op")?;
        if op != "counter_stack_target" {
            return Err(err(format!(
                "expected op `counter_stack_target`, got `{op}`"
            )));
        }
        let stack = exact_str(&map["stack"], "counter_stack_target.stack")?;
        if stack != TARGET_ZERO_BINDING {
            return Err(err(format!(
                "counter_stack_target activation lock requires `$target.0`, got `{stack}`"
            )));
        }
        let mode = exact_str(
            &map[COUNTERED_ABILITY_ACTIVATION_LOCK_FIELD],
            "counter_stack_target.countered_ability_activation_lock_v1",
        )?;
        if !matches!(mode, "counter_success" | "counter_attempt") {
            return Err(err(format!(
                "unsupported countered_ability_activation_lock_v1 mode `{mode}`"
            )));
        }
        return Err(err(format!(
            "counter_stack_target activation lock ({mode}) requires runtime single-permanent activation-prohibition lock until end of turn"
        )));
    }
    Ok(())
}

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
    TriggeredBattlefieldSelfExploited,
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
        ("triggered", "battlefield", "creature.exploits.self") => {
            Ok(CounterStackSourceKind::TriggeredBattlefieldSelfExploited)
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
    classify_conditional_or_lock_counter_field(map)?;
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
/// A `card.cycled.self` effect binds its announced counter target after `Timing::Cycled`.
pub(crate) fn lower_counter_stack_target_native_ext(
    schema_version: u32,
    map: &Map<String, Value>,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    if map.contains_key("countered_ability_source_destroy_version") {
        require_schema_v6(schema_version, "countered ability source destruction")?;
        check_map_exact_keys(
            map, &["op", "stack", "countered_ability_source_destroy_version"], "counter_stack_target",
        )?;
        if map["op"].as_str() != Some("counter_stack_target")
            || map["stack"].as_str() != Some("$target.0")
            || map["countered_ability_source_destroy_version"].as_u64() != Some(1)
            || classify_counter_source_kind(ability_kind, active_zone, event)?
                != CounterStackSourceKind::TriggeredBattlefieldEnterSelf
            || !matches!(targets, [target] if target.is_artifact_or_enchantment_ability())
        {
            return Err(err("countered-source destruction requires its entry trigger and ability target"));
        }
        return Ok(Operation::CounterAbilityAndDestroySource);
    }
    if map.contains_key("resolution_target_color") {
        require_schema_v6(schema_version, "resolution target color")?;
        if classify_counter_source_kind(ability_kind, active_zone, event)?
            != CounterStackSourceKind::SpellStack
            || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
        {
            return Err(err("resolution color counter requires one non-self spell target"));
        }
        return Ok(Operation::CounterSpellIfColor {
            target: 0,
            color: resolution_target_color(map, "counter_stack_target", "stack")?,
        });
    }
    use _np_rules_native::game::artifacts::instruction::CounterSpellCondition;
    for (field, condition) in [
        ("counter_if_mana_value_le_greatest_permanent_version",
            CounterSpellCondition::AtMostGreatestControlledPermanentManaValue),
        ("counter_if_controller_poisoned_version", CounterSpellCondition::ControllerPoisoned),
        ("counter_if_controller_creature_count_greater_version", CounterSpellCondition::ControlMoreCreatures),
        ("counter_if_shares_color_with_controlled_creature_version", CounterSpellCondition::SharesColorWithControlledCreature),
        ("counter_if_no_mana_spent_version", CounterSpellCondition::NoManaSpent),
    ] {
        if map.contains_key(field) {
            require_schema_v6(schema_version, "conditional counter")?;
            check_map_exact_keys(map, &["op", "stack", field], "conditional counter_stack_target")?;
            if map["op"].as_str() != Some("counter_stack_target")
                || map["stack"].as_str() != Some(TARGET_ZERO_BINDING)
                || map[field].as_u64() != Some(1)
                || classify_counter_source_kind(ability_kind, active_zone, event)?
                    != CounterStackSourceKind::SpellStack
                || !matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
            {
                return Err(err("conditional counter requires its exact version and one other spell target"));
            }
            return Ok(Operation::CounterSpellIf { target: 0, condition });
        }
    }
    let spec = lower_counter_stack_ext(schema_version, map, ability_kind, active_zone, event)?;
    if spec.source_kind == CounterStackSourceKind::TriggeredBattlefieldSelfExploited
        && (spec.binding != (CounterStackBinding::Target { slot: 0 })
            || spec.destination != CounterTargetDestination::Graveyard
            || map.len() != 2)
    {
        return Err(err("self-exploit counter requires an announced stack target and ordinary counter destination"));
    }
    let target_slot: u8 = match (spec.source_kind, &spec.binding) {
        (CounterStackSourceKind::TriggeredHandCycledSelf, CounterStackBinding::Target { slot: 0 }) => {
            if spec.destination != CounterTargetDestination::Graveyard || !matches!(targets,
                [TargetRequirement::StackAbility { .. }]
                    | [TargetRequirement::StackSpell { exclude_self: true, .. }])
            {
                return Err(err("cycling counter requires one ordinary spell or ability target"));
            }
            0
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

/// Color is a resolution guard, never an announcement restriction.
pub(crate) fn resolution_target_color(
    map: &Map<String, Value>,
    operation: &str,
    operand: &str,
) -> LoweringResult<_np_rules_native::game::artifacts::ManaColor> {
    check_map_exact_keys(map, &["op", operand, "resolution_target_color"], operation)?;
    if map["op"].as_str() != Some(operation) || map[operand].as_str() != Some("$target.0") {
        return Err(err("resolution color requires the original single target"));
    }
    let guard = map["resolution_target_color"].as_object()
        .ok_or_else(|| err("resolution target color must be an object"))?;
    check_map_exact_keys(guard, &["schema_version", "color"], "resolution_target_color")?;
    let code = exact_str(&guard["color"], "resolution_target_color.color")?;
    if guard["schema_version"].as_u64() != Some(1)
        || !matches!(code, "W" | "U" | "B" | "R" | "G")
    {
        return Err(err("invalid resolution target color or version"));
    }
    crate::lowering::predicates::parse_color(code)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::triggers::cycling::validate_cycled_self_trigger_envelope;
    use serde_json::json;

    #[test]
    fn counter_source_destruction_requires_an_exact_ability_target_and_entry_trigger() {
        use _np_rules_native::game::artifacts::{CardType, ObjectPredicate, StackAbilityKind};
        use _np_rules_native::game::state::Zone;
        let targets = [TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Stack],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                exclude_source: true, ..Default::default()
            }),
        }];
        let mut body = json!({"op": "counter_stack_target", "stack": "$target.0",
            "countered_ability_source_destroy_version": 1});
        let lower = |value: &Value, event: &str, req: &[TargetRequirement]| {
            lower_counter_stack_target_native_ext(
                6, value.as_object().unwrap(), "triggered", "battlefield", event, req,
            )
        };
        assert_eq!(lower(&body, "permanent.enter.self", &targets).unwrap(),
            Operation::CounterAbilityAndDestroySource);
        assert!(lower(&body, "spell.cast", &targets).is_err());
        assert!(lower(&body, "permanent.enter.self", &[TargetRequirement::StackAbility {
            kind: StackAbilityKind::Any, source_predicate: None,
        }]).is_err());
        body["countered_ability_source_destroy_version"] = json!(true);
        assert!(lower(&body, "permanent.enter.self", &targets).is_err());
    }

    #[test]
    fn counter_target_color_is_a_resolution_guard_only() {
        use _np_rules_native::game::artifacts::ManaColor;
        let targets = [TargetRequirement::StackSpell { exclude_self: true, predicate: None }];
        let lower = |map: &Value, version| lower_counter_stack_target_native_ext(
            version, map.as_object().unwrap(), "spell", "stack", "resolve", &targets,
        );
        let mut value = json!({
            "op": "counter_stack_target", "stack": "$target.0",
            "resolution_target_color": {"color": "R", "schema_version": 1}
        });
        assert_eq!(lower(&value, 6).unwrap(), Operation::CounterSpellIfColor {
            target: 0, color: ManaColor::Red,
        });
        assert!(lower(&value, 5).is_err());
        for guard in [
            json!({"color": "C", "schema_version": 1}),
            json!({"color": "U", "schema_version": true}),
            json!({"color": "U", "schema_version": 1, "extra": false}),
        ] {
            let mut malformed = value.clone();
            malformed["resolution_target_color"] = guard;
            assert!(lower(&malformed, 6).is_err());
        }
        value["stack"] = json!("$target.1");
        assert!(lower(&value, 6).is_err());
    }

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
    fn cycling_counter_keeps_the_announced_opposing_ability_target() {
        use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
        use _np_rules_native::game::artifacts::action_targets::StackAbilityKind;
        let raw = json!({"op":"counter_stack_target","stack":"$target.0"});
        let target = [TargetRequirement::StackAbility { kind: StackAbilityKind::Any,
            source_predicate: Some(ObjectPredicate {
                zones: vec![_np_rules_native::game::state::Zone::Stack],
                controller: ControllerRelation::Opponent, exclude_source: true, ..Default::default()
            }),
        }];
        let lower = |zone, raw: &Value, targets: &[TargetRequirement]| {
            lower_counter_stack_target_native_ext(6, raw.as_object().unwrap(), "triggered", zone,
                "card.cycled.self", targets)
        };
        assert!(matches!(lower("hand", &raw, &target), Ok(Operation::CounterStackTarget {
            target: 0, destination: CounterTargetDestination::Graveyard,
        })));
        assert!(lower("battlefield", &raw, &target).is_err());
        assert!(lower("hand", &raw, &[TargetRequirement::Player]).is_err());
        let mut invalid = raw;
        invalid["counter_destination"] = json!("exile");
        assert!(lower("hand", &invalid, &target).is_err());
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
    fn self_exploit_counter_preserves_the_announced_stack_target() {
        let base = json!({"op":"counter_stack_target","stack":"$target.0"});
        let sea = [TargetRequirement::StackSpellOrAbility { exclude_self: false, predicate: None }];
        let lower = |value: &Value, zone, event, targets: &[TargetRequirement]| {
            lower_counter_stack_target_native_ext(6, value.as_object().unwrap(), "triggered", zone, event, targets)
        };
        assert_eq!(lower(&base, "battlefield", "creature.exploits.self", &sea).unwrap(),
            Operation::CounterStackTarget { target: 0, destination: CounterTargetDestination::Graveyard });
        assert!(lower(&base, "graveyard", "creature.exploits.self", &sea).is_err());
        assert!(lower(&base, "battlefield", "creature.exploits.self", &[]).is_err());
        let bad = json!({"op":"counter_stack_target","stack":"$context.stack"});
        assert!(lower(&bad, "battlefield", "creature.exploits.self", &sea).is_err());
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

    #[test]
    fn test_conditional_counters_and_activation_lock_validate_exact_bindings() {
        let spell_tgt = vec![TargetRequirement::StackSpell {
            exclude_self: true,
            predicate: None,
        }];
        let poisoned = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "counter_if_controller_poisoned_version": 1
        });
        let err_poisoned = lower_counter_stack_target_native_ext(
            6,
            poisoned.as_object().unwrap(),
            "spell",
            "stack",
            "resolve",
            &spell_tgt,
        )
        .unwrap();
        assert_eq!(err_poisoned, Operation::CounterSpellIf {
            target: 0,
            condition: _np_rules_native::game::artifacts::instruction::CounterSpellCondition::ControllerPoisoned,
        });

        let unified = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "counter_if_controller_creature_count_greater_version": 1
        });
        let err_unified = lower_counter_stack_target_native_ext(
            6,
            unified.as_object().unwrap(),
            "spell",
            "stack",
            "resolve",
            &spell_tgt,
        )
        .unwrap();
        assert_eq!(err_unified, Operation::CounterSpellIf {
            target: 0,
            condition: _np_rules_native::game::artifacts::instruction::CounterSpellCondition::ControlMoreCreatures,
        });
        assert!(lower_counter_stack_target_native_ext(
            6, unified.as_object().unwrap(), "triggered", "battlefield", "spell.cast", &spell_tgt,
        ).is_err());
        assert!(lower_counter_stack_target_native_ext(
            6, poisoned.as_object().unwrap(), "spell", "stack", "resolve", &[TargetRequirement::Player],
        ).is_err());

        let lock_ok = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "countered_ability_activation_lock_v1": "counter_success"
        });
        let err_lock = lower_counter_stack_target_native_ext(
            6,
            lock_ok.as_object().unwrap(),
            "spell",
            "stack",
            "resolve",
            &spell_tgt,
        )
        .unwrap_err()
        .to_string();
        assert!(err_lock.contains("activation-prohibition lock"));
        assert!(!err_lock.contains("unexpected fields"));

        // Negative: invalid mode and extra keys still fail closed.
        let bad_mode = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "countered_ability_activation_lock_v1": "bogus"
        });
        let err_bad_mode = lower_counter_stack_ext(
            6,
            bad_mode.as_object().unwrap(),
            "spell",
            "stack",
            "resolve",
        )
        .unwrap_err()
        .to_string();
        assert!(err_bad_mode.contains("unsupported countered_ability_activation_lock_v1 mode"));

        let bad_ver = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "counter_if_controller_poisoned_version": 2
        });
        assert!(
            lower_counter_stack_ext(
                6,
                bad_ver.as_object().unwrap(),
                "spell",
                "stack",
                "resolve"
            )
            .unwrap_err()
            .to_string()
            .contains("requires version 1")
        );

        let extra_key = json!({
            "op": "counter_stack_target",
            "stack": "$target.0",
            "counter_if_controller_poisoned_version": 1,
            "extra": true
        });
        assert!(
            lower_counter_stack_ext(
                6,
                extra_key.as_object().unwrap(),
                "spell",
                "stack",
                "resolve"
            )
            .unwrap_err()
            .to_string()
            .contains("unexpected fields")
        );
    }

    #[test]
    fn test_dynamic_counter_unless_pay_classifies_all_four_shapes_and_rejects_bad_envelopes() {
        let base_cases = [
            (
                json!({
                    "kind": "public_query_effect_amount",
                    "schema_version": 1,
                    "coefficient": 1,
                    "quantity": {}
                }),
                "AmountExpr::PublicQuery",
            ),
            (
                json!({
                    "kind": "scalar_effect_amount",
                    "origin": "public_characteristic_aggregate",
                    "schema_version": 3
                }),
                "public_characteristic_aggregate",
            ),
            (
                json!({
                    "kind": "counter_payment_target_mana_value",
                    "schema_version": 1
                }),
                "target spell mana value",
            ),
            (
                json!({
                    "kind": "counter_payment_one_plus_party",
                    "schema_version": 1
                }),
                "1 + party count",
            ),
        ];
        for (generic, expected) in base_cases {
            let op = json!({
                "op": "counter_unless_pay",
                "schema_version": 3,
                "player": "$target.current_controller.0",
                "stack": "$target.0",
                "cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": generic}
            });
            let msg = validate_counter_unless_pay_dynamic_cost(op.as_object().unwrap())
                .unwrap_err()
                .to_string();
            assert!(
                msg.contains("Operation::CounterUnlessPaidAmount") && msg.contains(expected),
                "unexpected error: {msg}"
            );
        }

        // Wrong payer rejected before shape classification
        let wrong_payer = json!({
            "op": "counter_unless_pay",
            "schema_version": 3,
            "player": "$controller",
            "stack": "$target.0",
            "cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": {"kind": "counter_payment_target_mana_value", "schema_version": 1}}
        });
        assert!(
            validate_counter_unless_pay_dynamic_cost(wrong_payer.as_object().unwrap())
                .unwrap_err()
                .to_string()
                .contains("targeted spell's controller")
        );

        // Colored pips rejected
        let colored = json!({
            "op": "counter_unless_pay",
            "schema_version": 3,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": {"kind": "counter_payment_target_mana_value", "schema_version": 1}}
        });
        assert!(
            validate_counter_unless_pay_dynamic_cost(colored.as_object().unwrap())
                .unwrap_err()
                .to_string()
                .contains("colored mana pips")
        );

        // Unknown GENERIC kind rejected
        let bogus = json!({
            "op": "counter_unless_pay",
            "schema_version": 3,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": {"kind": "unknown_kind", "schema_version": 1}}
        });
        assert!(
            validate_counter_unless_pay_dynamic_cost(bogus.as_object().unwrap())
                .unwrap_err()
                .to_string()
                .contains("unsupported dynamic counter_unless_pay GENERIC kind")
        );
    }

    #[test]
    fn dynamic_party_counter_keeps_offset_and_rejects_unknown_price_fields() {
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, QueryDomain};
        let mut op = json!({
            "op": "counter_unless_pay", "schema_version": 3,
            "player": "$target.current_controller.0", "stack": "$target.0",
            "cost": {
                "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                "GENERIC": {"kind": "counter_payment_one_plus_party", "schema_version": 1}
            }
        });
        let Operation::CounterUnlessPaidAmount { amount: AmountExpr::Adjusted { expr, arithmetic }, .. } =
            lower_counter_unless_pay_dynamic_cost(6, op.as_object().unwrap()).unwrap()
        else { panic!("expected adjusted party size"); };
        assert_eq!(arithmetic.offset, 1);
        assert!(matches!(*expr, AmountExpr::PublicQuery { quantity, .. } if quantity.domain == QueryDomain::PartySize));
        op["cost"]["GENERIC"]["offset"] = json!(2);
        assert!(lower_counter_unless_pay_dynamic_cost(6, op.as_object().unwrap()).is_err());
        op["cost"]["GENERIC"].as_object_mut().unwrap().remove("offset");
        op["cost"]["C"] = json!("0");
        assert!(lower_counter_unless_pay_dynamic_cost(6, op.as_object().unwrap()).is_err());
    }

    #[test]
    fn test_lower_counter_unless_pay_dynamic_public_query() {
        let op = json!({
            "op": "counter_unless_pay",
            "schema_version": 3,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {
                "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                "GENERIC": {
                    "schema_version": 1,
                    "kind": "public_query_effect_amount",
                    "coefficient": 1,
                    "quantity": {
                        "schema_version": 1,
                        "scope": "controller",
                        "counter_name": null,
                        "exclude_source": false,
                        "exclude_attached_object": false,
                        "reduction": "object_count",
                        "multiplier": 1,
                        "offset": 0,
                        "divide_round_down": null,
                        "query": { "zones": ["graveyard"] }
                    }
                }
            }
        });
        let lowered = lower_counter_unless_pay_dynamic_cost(6, op.as_object().unwrap()).unwrap();
        assert!(matches!(
            lowered,
            Operation::CounterUnlessPaidAmount {
                target: 0,
                result: None,
                amount: _np_rules_native::game::artifacts::quantity::AmountExpr::PublicQuery { .. }
            }
        ));

        // The target's committed spell mana value is a distinct payment operand.
        use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
        let mut mv_op = json!({
            "op": "counter_unless_pay",
            "schema_version": 3,
            "player": "$target.current_controller.0",
            "stack": "$target.0",
            "cost": {
                "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0,
                "GENERIC": { "kind": "counter_payment_target_mana_value", "schema_version": 1 }
            }
        });
        assert_eq!(
            lower_counter_unless_pay_dynamic_cost(6, mv_op.as_object().unwrap()).unwrap(),
            Operation::CounterUnlessPaidAmount {
                target: 0,
                amount: AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue),
                result: None,
            }
        );
        assert!(lower_counter_unless_pay_dynamic_cost(5, mv_op.as_object().unwrap()).is_err());

        mv_op["cost"]["GENERIC"]["schema_version"] = json!(2);
        assert!(
            lower_counter_unless_pay_dynamic_cost(6, mv_op.as_object().unwrap())
                .unwrap_err()
                .to_string()
                .contains("counter_payment_target_mana_value requires schema_version 1")
        );
        mv_op["cost"]["GENERIC"]["schema_version"] = json!(1);
        mv_op["player"] = json!("$controller");
        assert!(
            lower_counter_unless_pay_dynamic_cost(6, mv_op.as_object().unwrap())
                .unwrap_err()
                .to_string()
                .contains("targeted spell's controller")
        );
    }
}
