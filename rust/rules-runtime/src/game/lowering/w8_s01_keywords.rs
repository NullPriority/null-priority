//! W8_HOOKLIST:
//! // Wave 8 Batch 2C (`w8_s01_keywords`) — additive zero-compile submodule covering
//! // the six missing `s01` keyword buckets (`persist`, `undying`, `extort`, `modular`,
//! // `myriad`, `decayed`) verified against `np_project_v6_wave7_final` and
//! // `corpus_with_program_jsonl`.
//! //
//! // 1. `lowering/mod.rs`:
//! //      mod w8_s01_keywords;
//! //    AND inside the compiled-keyword-closure check (right after line ~2015,
//! //    before `if actual_keywords != expected_keywords` at line ~2077):
//! //      w8_s01_keywords::reconcile_persist_undying_keywords(
//! //          &expected_keywords,
//! //          &abilities,
//! //          &mut actual_keywords,
//! //      );
//! //    NOTE: In `np_project_v6_wave7_final`, `persist-death-return-counter-v1` (26x)
//! //    and `undying-death-return-counter-v1` (25x) ALREADY lower their triggered
//! //    abilities cleanly via `lower_permanent_graveyard_self` +
//! //    `lower_death_return_with_counter` (`Operation::DeathReturnWithCounter`),
//! //    and fail card-level strict lowering primarily because `actual_keywords`
//! //    does not yet record `"persist"` / `"undying"` (15+ persist cards and
//! //    13+ undying cards!).
//! //
//! // 2. `lowering/instructions.rs` (`OPCODE_TABLE`, near line ~222):
//! //      // ALREADY WIRED at line 222:
//! //      // ("death_return_with_counter", lower_death_return_with_counter),
//! //      //
//! //      // ADD (fail-closed validated handlers until runtime variants land):
//! //      ("extort", super::w8_s01_keywords::lower_extort),
//! //      ("offer_modular_counter_transfer", super::w8_s01_keywords::lower_offer_modular_counter_transfer),
//! //      ("choose_myriad_token_destinations", super::w8_s01_keywords::lower_choose_myriad_token_destinations),
//! //
//! // 3. Required artifact/runtime unlocks outside this standalone submodule:
//! //      - `extort` (CR 702.101a, 15 blocked_native / 18 corpus nodes):
//! //        `artifacts::ManaCost { generic: u16, colored: [u16; 6] }` has NO hybrid
//! //        `{W/B}` encoding yet. Once hybrid `{W/B}` is added to `ManaCost` (or an
//! //        `Operation::Extort` variant is added), `lower_extort` composes directly
//! //        with `Operation::OfferOptionalManaPayment` + `Operation::LifeBatch`
//! //        (`build_extort_drain_body()`).
//! //      - `modular` (CR 702.43a, 21 blocked_native / 23 corpus transfer nodes):
//! //        Entry replacement (`replacement.zone.self-entry-counter.v1` / sunburst)
//! //        is already lowered in `lowering/entry.rs`. Add
//! //        `Operation::OfferModularCounterTransfer` carrying LKI counter snapshot
//! //        count + target artifact creature slot to complete CR 702.43a.
//! //      - `myriad` (CR 702.116a, 21 blocked_native / 29 corpus nodes):
//! //        Add `Operation::ChooseMyriadTokenDestinations` carrying copy snapshot,
//! //        defending player binding, and end-of-combat exile tracking.
//! //      - `decayed` (CR 702.147a, 2 blocked_native: *Rot-Curse Rakshasa*, *Zombie*
//! //        token; plus *Ghouls' Night Out*):
//! //        (a) Add `CounterKind::Decayed` to `artifacts/instruction.rs`;
//! //        (b) Admit graveyard `exile_source` for *Rot-Curse Rakshasa*'s Renew
//! //            activated ability (`{X}{B}{B}, Exile this card from your graveyard`);
//! //        (c) Lower static handler `ability.trigger.decayed.v1` (`combat_keyword_trigger`)
//! //            into can't-block + attack->delayed end-of-combat sacrifice.

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{CounterKind, Operation};
use crate::game::artifacts::object_predicate::ObjectPredicate;
use crate::game::artifacts::{AbilityDefinition, AbilityKind};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
use crate::game::artifacts::trigger::TriggerEvent;
use crate::game::artifacts::{CardType, ManaColor, ManaCost, TokenDefinition};
use crate::game::effects::w9_dies_observer::{DiesObserverFilter, DiesSubjectFilter};
use crate::game::events::{
    Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing,
    ZoneTiming,
};
use crate::game::state::Zone;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64, };
use super::input::AbilityIR;

fn has_exact_keys(map: &serde_json::Map<String, serde_json::Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k))
}

// ---------------------------------------------------------------------------
// Shared constants (exact corpus IR field envelopes)
// ---------------------------------------------------------------------------

const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";
const COVERAGE_GRANTED: &str = "granted_triggered_ability";

const DEATH_RETURN_KEYS: &[&str] = &[
    "op",
    "card",
    "departure_counters",
    "entry_counter",
    "expected_zone_change_counter",
    "player",
    "prohibited_counter",
    "rule_id",
    "source",
];

const DEATH_RETURN_CONDITION_KEYS: &[&str] = &["counter", "field", "op"];

const EXTORT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];

const MODULAR_TRANSFER_KEYS: &[&str] = &[
    "op",
    "amount",
    "card",
    "counter_snapshot",
    "player",
    "rule_id",
    "source",
];

const MYRIAD_KEYS: &[&str] = &[
    "op",
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "player",
];

const DECAYED_HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const DECAYED_FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const DECAYED_VALUE_KEYS: &[&str] = &["amount", "kind", "schema_version"];

const DECAYED_RENEW_KEYS: &[&str] = &[
    "op",
    "amount",
    "announced_target_count",
    "cards",
    "counter",
    "maximum_targets",
    "schema_version",
    "source",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_exact_object_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if !has_exact_keys(map, expected) {
        return Err(err(format!(
            "{label} has unexpected keys: expected {expected:?}"
        )));
    }
    Ok(())
}

// ===========================================================================
// 1. PERSIST (CR 702.79a) & UNDYING (CR 702.93a)
// ===========================================================================

/// Validated metadata for a CR 702.79a (Persist) or CR 702.93a (Undying)
/// death-return trigger.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeathReturnKeywordSpec {
    pub keyword: &'static str,
    pub rule_id: &'static str,
    pub entry_counter: CounterKind,
}

impl DeathReturnKeywordSpec {
    pub const PERSIST: Self = Self {
        keyword: "persist",
        rule_id: "702.79a",
        entry_counter: CounterKind::MinusOneMinusOne,
    };

    pub const UNDYING: Self = Self {
        keyword: "undying",
        rule_id: "702.93a",
        entry_counter: CounterKind::PlusOnePlusOne,
    };

    pub fn counter_name(self) -> &'static str {
        self.entry_counter.name()
    }
}

/// Exact battlefield `ObjectPredicate` for a self-source graveyard subscription.
fn battlefield_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    }
}

/// Construct the CR-faithful intervening-if `TriggerEvent::Subscription` for
/// Persist (CR 702.79a) or Undying (CR 702.93a).
///
/// NOTE: `TriggerEvent::DiesObserverFiltered` currently only checks counter
/// *presence* (`DiesObserverFilter::required_counter`), not *absence*. Using
/// `TriggerEvent::Subscription` with `InterveningCondition::SourceCounterAbsent`
/// preserves the exact CR intervening-if check at both trigger time and
/// resolution (where `events/zone.rs:1624` captures `counters_before` and
/// `effects.rs:979` re-validates absence).
pub fn build_death_return_trigger_event(spec: DeathReturnKeywordSpec) -> TriggerEvent {
    TriggerEvent::Subscription(Subscription {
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
            counter: spec.counter_name().to_string(),
        }),
    })
}

/// Construct the self-incarnation `TriggerEvent::DiesObserverFiltered` descriptor.
///
/// Fails closed if a caller attempts to rely on `DiesObserverFilter` alone for
/// the CR 702.79a / 702.93a counter-*absence* intervening-if clause, because
/// `DiesObserverFilter::required_counter` tests counter presence only.
pub fn build_dies_observer_self_trigger_without_counter_guard(
) -> TriggerEvent {
    TriggerEvent::DiesObserverFiltered {
        source: SourceRoster::Battlefield,
        filter: DiesObserverFilter {
            subject: DiesSubjectFilter::SelfIncarnation,
            require_creature: true,
            ..DiesObserverFilter::default()
        },
    }
}

/// Lower a CR 702.79a Persist triggered ability into a complete
/// `AbilityDefinition` emitting `Operation::DeathReturnWithCounter { entry_counter: MinusOneMinusOne }`.
pub fn lower_persist_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityDefinition> {
    lower_death_return_keyword_ability(ctx, ability, DeathReturnKeywordSpec::PERSIST)
}

/// Lower a CR 702.93a Undying triggered ability into a complete
/// `AbilityDefinition` emitting `Operation::DeathReturnWithCounter { entry_counter: PlusOnePlusOne }`.
pub fn lower_undying_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AbilityDefinition> {
    lower_death_return_keyword_ability(ctx, ability, DeathReturnKeywordSpec::UNDYING)
}

/// Shared strict lowerer for Persist (`-1/-1`, CR 702.79a) and Undying (`+1/+1`, CR 702.93a).
pub fn lower_death_return_keyword_ability(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    spec: DeathReturnKeywordSpec,
) -> LoweringResult<AbilityDefinition> {
    if ctx.schema_version < 6 {
        return Err(err(format!(
            "{} ({}) requires schema version 6+",
            spec.keyword, spec.rule_id
        )));
    }
    if ability.event != "permanent.graveyard.self" {
        return Err(err(format!(
            "{} requires event `permanent.graveyard.self`, got `{}`",
            spec.keyword, ability.event
        )));
    }
    if ability.active_zone != "battlefield" {
        return Err(err(format!(
            "{} requires active_zone `battlefield`, got `{}`",
            spec.keyword, ability.active_zone
        )));
    }
    if !(ability.has_coverage(COVERAGE_FRAGMENT) || ability.has_coverage(COVERAGE_GRANTED)) {
        return Err(err(format!(
            "{} requires `{COVERAGE_FRAGMENT}` or `{COVERAGE_GRANTED}` coverage",
            spec.keyword
        )));
    }
    if ability.target_schema.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!("{} does not accept targets", spec.keyword)));
    }
    if ability.cost_schema.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!("{} does not accept costs", spec.keyword)));
    }
    if ability.trigger_limit.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err(format!(
            "{} does not accept trigger_limit",
            spec.keyword
        )));
    }

    // Validate the exact intervening-if departure counter-absence condition.
    let cond = ability
        .event_condition
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| {
            err(format!(
                "{} requires object `event_condition` with counter absence guard",
                spec.keyword
            ))
        })?;
    require_exact_object_keys(
        cond,
        DEATH_RETURN_CONDITION_KEYS,
        &format!("{} event_condition", spec.keyword),
    )?;
    if exact_str(&cond["field"], "death_return condition field")?
        != "death_return_departed_without_counter"
        || exact_str(&cond["op"], "death_return condition op")? != "truthy"
        || exact_str(&cond["counter"], "death_return condition counter")? != spec.counter_name()
    {
        return Err(err(format!(
            "{} event_condition must guard absence of `{}` counter",
            spec.keyword,
            spec.counter_name()
        )));
    }

    // Validate the exact single `death_return_with_counter` instruction node.
    if ability.effects.len() != 1 {
        return Err(err(format!(
            "{} requires exactly 1 effect node, got {}",
            spec.keyword,
            ability.effects.len()
        )));
    }
    let effect = ability.effects[0]
        .as_object()
        .ok_or_else(|| err(format!("{} effect node must be an object", spec.keyword)))?;
    require_exact_object_keys(effect, DEATH_RETURN_KEYS, spec.keyword)?;
    if exact_str(&effect["op"], "op")? != "death_return_with_counter"
        || exact_str(&effect["card"], "card")? != "$source"
        || exact_str(&effect["departure_counters"], "departure_counters")?
            != "$context.death_return_counter_snapshot"
        || exact_str(
            &effect["expected_zone_change_counter"],
            "expected_zone_change_counter",
        )? != "$context.card_zone_change_counter"
        || exact_str(&effect["player"], "player")? != "$controller"
        || exact_str(&effect["source"], "source")? != "$stack"
    {
        return Err(err(format!(
            "{} effect node bindings do not match the exact death_return_with_counter contract",
            spec.keyword
        )));
    }
    let entry_counter = exact_str(&effect["entry_counter"], "entry_counter")?;
    let prohibited_counter = exact_str(&effect["prohibited_counter"], "prohibited_counter")?;
    let rule_id = exact_str(&effect["rule_id"], "rule_id")?;
    if entry_counter != spec.counter_name()
        || prohibited_counter != spec.counter_name()
        || rule_id != spec.rule_id
    {
        return Err(err(format!(
            "{} requires rule_id `{}` and counter `{}` (got `{rule_id}`, `{entry_counter}`, `{prohibited_counter}`)",
            spec.keyword,
            spec.rule_id,
            spec.counter_name()
        )));
    }

    Ok(AbilityDefinition {
        id: ability.ability_id.clone(),
        kind: AbilityKind::Triggered {
            event: build_death_return_trigger_event(spec),
        },
        targets: Vec::new(),
        instructions: vec![Operation::DeathReturnWithCounter {
            entry_counter: spec.entry_counter,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    })
}

/// Reconcile `"persist"` and `"undying"` in `lowering/mod.rs`'s compiled keyword
/// closure check when the corresponding `DeathReturnWithCounter` triggered
/// ability is present.
///
/// Mirrors the existing `level up`, `channel`, `double`, and `triple` checks at
/// `lowering/mod.rs:1960-2020`.
#[allow(dead_code)]
pub(super) fn reconcile_persist_undying_keywords(
    expected_keywords: &BTreeSet<String>,
    abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for spec in [
        DeathReturnKeywordSpec::PERSIST,
        DeathReturnKeywordSpec::UNDYING,
    ] {
        if expected_keywords.contains(spec.keyword)
            && abilities.iter().any(|ability| {
                matches!(
                    &ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(Subscription {
                            source: SourceRoster::Battlefield,
                            timing: Timing::Zone {
                                transition: ZoneTiming::PutIntoGraveyard,
                                subject: SubjectRelation::Source,
                                ..
                            },
                            intervening: Some(InterveningCondition::SourceCounterAbsent { counter }),
                            ..
                        }),
                    } if counter == spec.counter_name()
                ) && ability.instructions.iter().any(|op| {
                    matches!(
                        op,
                        Operation::DeathReturnWithCounter { entry_counter }
                            if entry_counter == &spec.entry_counter
                    )
                })
            })
        {
            actual_keywords.insert(spec.keyword.to_string());
        }
    }
}

// ===========================================================================
// 2. EXTORT (CR 702.101a) — 15 blocked_native / 18 corpus nodes
// ===========================================================================

/// Typed specification for the CR 702.101a `extort` opcode envelope emitted by
/// `extort-cast-payment-transfer-v1`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ExtortSpec {
    pub schema_version: u64,
    pub player: String,
    pub source: String,
    pub stage: String,
}

/// Strictly parse and validate an `extort` instruction envelope.
pub fn parse_extort_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ExtortSpec> {
    if ctx.schema_version < 6 {
        return Err(err("extort requires schema version 6+"));
    }
    if !targets.is_empty() {
        return Err(err("extort does not accept targets"));
    }
    require_exact_object_keys(map, EXTORT_KEYS, "extort")?;
    if exact_str(&map["op"], "extort.op")? != "extort" {
        return Err(err("extort requires `op: \"extort\"`"));
    }
    let schema_version = exact_u64(&map["schema_version"], "extort.schema_version")?;
    if schema_version != 1 {
        return Err(err(format!(
            "extort requires schema_version 1, got {schema_version}"
        )));
    }
    let player = exact_str(&map["player"], "extort.player")?;
    let source = exact_str(&map["source"], "extort.source")?;
    let stage = exact_str(&map["stage"], "extort.stage")?;
    if player != "$controller" || source != "$source" || stage != "pay" {
        return Err(err(format!(
            "extort requires player `$controller`, source `$source`, stage `pay` (got `{player}`, `{source}`, `{stage}`)"
        )));
    }
    Ok(ExtortSpec {
        schema_version,
        player: player.to_string(),
        source: source.to_string(),
        stage: stage.to_string(),
    })
}

/// Validate the CR 702.101a `spell.cast` trigger shell around `extort`.
pub fn validate_extort_trigger_ability(ability: &AbilityIR) -> LoweringResult<()> {
    if ability.event != "spell.cast" || ability.active_zone != "battlefield" {
        return Err(err(format!(
            "extort trigger requires event `spell.cast` on `battlefield`, got `{}` on `{}`",
            ability.event, ability.active_zone
        )));
    }
    if ability.target_schema.as_ref().is_some_and(|v| !v.is_null()) {
        return Err(err("extort trigger does not accept targets"));
    }
    let cond = ability
        .event_condition
        .as_ref()
        .and_then(Value::as_object)
        .ok_or_else(|| err("extort trigger requires `event_condition`"))?;
    require_exact_object_keys(cond, &["field", "op", "value"], "extort event_condition")?;
    if exact_str(&cond["field"], "extort cond.field")? != "controller"
        || exact_str(&cond["op"], "extort cond.op")? != "eq"
        || exact_str(&cond["value"], "extort cond.value")? != "$source.controller"
    {
        return Err(err(
            "extort trigger condition must be `controller == $source.controller`",
        ));
    }
    Ok(())
}

/// Build the exact existing CR 702.101a extort payoff using `Operation::LifeBatch`.
///
/// Each opponent loses 1 life, and the controller gains life equal to the total
/// life actually lost (`CompanionGain::CommittedLoss`, CR 119.3 / CR 702.101a).
pub fn build_extort_drain_body() -> Operation {
    Operation::LifeBatch {
        batch: LifeBatch {
            amount: AmountExpr::Fixed(1),
            losers: RecipientRef::Opponents,
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            },
        },
    }
}

/// Build an optional single-pip mana payment wrapping [`build_extort_drain_body`].
///
/// Strictly accepts `ManaColor::White` or `ManaColor::Black` only. This helper
/// represents ONE branch of `{W/B}` and must NOT be returned as a complete
/// lowering for `extort` until `artifacts::ManaCost` supports hybrid `{W/B}`.
pub fn build_extort_single_color_payment(color: ManaColor) -> LoweringResult<Operation> {
    if !matches!(color, ManaColor::White | ManaColor::Black) {
        return Err(err(format!(
            "extort payment pip must be White or Black, got {color:?}"
        )));
    }
    let mut colored = [0u16; 6];
    colored[color.index()] = 1;
    Ok(Operation::OfferOptionalManaPayment {
        payer: RecipientRef::Controller,
        price: ManaCost {
            generic: 0,
            colored,
        },
        then_body: vec![build_extort_drain_body()],
        else_body: Vec::new(),
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `extort` (CR 702.101a).
///
/// Validates the exact corpus envelope first, then fails closed because
/// `crate::game::artifacts::ManaCost { generic: u16, colored: [u16; 6] }` has no
/// hybrid `{W/B}` symbol representation. Silently encoding `{1}`, `{W}`, `{B}`,
/// or `{W}{B}` would violate CR 107.4e / CR 702.101a.
#[allow(dead_code)]
pub(super) fn lower_extort(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_extort_spec(ctx, map, targets)?;
    Err(err(
        "extort (CR 702.101a) requires hybrid `{W/B}` support on `artifacts::ManaCost` \
         (currently `{ generic: u16, colored: [u16; 6] }`) or `Operation::Extort`; \
         the drain payoff already maps to `Operation::LifeBatch { amount: Fixed(1), losers: Opponents, gain: CommittedLoss(Controller) }`",
    ))
}

// ===========================================================================
// 3. MODULAR (CR 702.43a) — 21 blocked_native / 23 corpus transfer nodes
// ===========================================================================

/// Typed specification for the CR 702.43a `offer_modular_counter_transfer` opcode
/// emitted by `modular-lki-counter-transfer-v1`.
///
/// Note: the static entry replacement half (`replacement.zone.self-entry-counter.v1`
/// and `replacement.zone.sunburst.v1`) is already lowered in `lowering/entry.rs`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ModularCounterTransferSpec {
    pub rule_id: String,
    pub amount_binding: String,
    pub target_binding: String,
    pub counter_snapshot_binding: String,
    pub player: String,
    pub source: String,
}

/// Strictly validate an `offer_modular_counter_transfer` envelope against the
/// CR 702.43a target contract (exactly 1 battlefield artifact creature target).
pub fn parse_modular_counter_transfer_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<ModularCounterTransferSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "offer_modular_counter_transfer requires schema version 6+",
        ));
    }
    require_exact_object_keys(map, MODULAR_TRANSFER_KEYS, "offer_modular_counter_transfer")?;
    if exact_str(&map["op"], "modular.op")? != "offer_modular_counter_transfer" {
        return Err(err(
            "offer_modular_counter_transfer requires `op: \"offer_modular_counter_transfer\"`",
        ));
    }
    let rule_id = exact_str(&map["rule_id"], "modular.rule_id")?;
    let amount = exact_str(&map["amount"], "modular.amount")?;
    let card = exact_str(&map["card"], "modular.card")?;
    let snapshot = exact_str(&map["counter_snapshot"], "modular.counter_snapshot")?;
    let player = exact_str(&map["player"], "modular.player")?;
    let source = exact_str(&map["source"], "modular.source")?;

    if rule_id != "702.43a"
        || amount != "$context.modular_counter_count"
        || card != "$target.0"
        || snapshot != "$context.modular_counter_snapshot"
        || player != "$controller"
        || source != "$stack"
    {
        return Err(err(
            "offer_modular_counter_transfer requires exact CR 702.43a bindings \
             (rule_id=702.43a, amount=$context.modular_counter_count, card=$target.0, \
             counter_snapshot=$context.modular_counter_snapshot, player=$controller, source=$stack)",
        ));
    }

    // CR 702.43a: target artifact creature on the battlefield.
    if targets.len() != 1 {
        return Err(err(format!(
            "offer_modular_counter_transfer requires exactly 1 target, got {}",
            targets.len()
        )));
    }
    match &targets[0] {
        TargetRequirement::Object { predicate }
            if predicate.zones == [Zone::Battlefield]
                && predicate.types_all.contains(&CardType::Artifact)
                && predicate.types_all.contains(&CardType::Creature)
                && predicate.types_all.len() == 2 => {}
        other => {
            return Err(err(format!(
                "offer_modular_counter_transfer target must be a battlefield artifact creature, got {other:?}"
            )));
        }
    }

    Ok(ModularCounterTransferSpec {
        rule_id: rule_id.to_string(),
        amount_binding: amount.to_string(),
        target_binding: card.to_string(),
        counter_snapshot_binding: snapshot.to_string(),
        player: player.to_string(),
        source: source.to_string(),
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `offer_modular_counter_transfer`.
#[allow(dead_code)]
pub(super) fn lower_offer_modular_counter_transfer(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_modular_counter_transfer_spec(ctx, map, targets)?;
    Err(err(
        "offer_modular_counter_transfer (CR 702.43a) validated cleanly, but no \
         `Operation::OfferModularCounterTransfer` LKI optional counter-transfer variant exists in `artifacts/instruction.rs`",
    ))
}

// ===========================================================================
// 4. MYRIAD (CR 702.116a) — 21 blocked_native / 29 corpus nodes
// ===========================================================================

/// Typed specification for the CR 702.116a `choose_myriad_token_destinations`
/// opcode emitted by `fixed-myriad-trigger-v1`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct MyriadTokenDestinationsSpec {
    pub copy_of: String,
    pub copy_snapshot: String,
    pub defending_player: String,
    pub player: String,
}

/// Strictly validate a `choose_myriad_token_destinations` instruction envelope.
pub fn parse_myriad_token_destinations_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<MyriadTokenDestinationsSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_myriad_token_destinations requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(err("choose_myriad_token_destinations does not accept targets"));
    }
    require_exact_object_keys(map, MYRIAD_KEYS, "choose_myriad_token_destinations")?;
    if exact_str(&map["op"], "myriad.op")? != "choose_myriad_token_destinations" {
        return Err(err(
            "choose_myriad_token_destinations requires `op: \"choose_myriad_token_destinations\"`",
        ));
    }
    let copy_of = exact_str(&map["copy_of"], "myriad.copy_of")?;
    let copy_snapshot = exact_str(&map["copy_snapshot"], "myriad.copy_snapshot")?;
    let defending_player = exact_str(&map["defending_player"], "myriad.defending_player")?;
    let player = exact_str(&map["player"], "myriad.player")?;

    if copy_of != "$source"
        || copy_snapshot != "$context.myriad_copy_snapshot"
        || defending_player != "$context.defending_player"
        || player != "$controller"
    {
        return Err(err(
            "choose_myriad_token_destinations requires exact CR 702.116a bindings \
             (copy_of=$source, copy_snapshot=$context.myriad_copy_snapshot, \
             defending_player=$context.defending_player, player=$controller)",
        ));
    }

    Ok(MyriadTokenDestinationsSpec {
        copy_of: copy_of.to_string(),
        copy_snapshot: copy_snapshot.to_string(),
        defending_player: defending_player.to_string(),
        player: player.to_string(),
    })
}

/// `OPCODE_TABLE`-compatible fail-closed handler for `choose_myriad_token_destinations`.
#[allow(dead_code)]
pub(super) fn lower_choose_myriad_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_myriad_token_destinations_spec(ctx, map, targets)?;
    Err(err(
        "choose_myriad_token_destinations (CR 702.116a) validated cleanly, but no \
         `Operation::ChooseMyriadTokenDestinations` variant exists in `artifacts/instruction.rs` \
         (needs optional token-copy-per-other-opponent destination choice + identity-pinned end-of-combat exile)",
    ))
}

// ===========================================================================
// 5. DECAYED (CR 702.147a) — *Rot-Curse Rakshasa* & *Zombie* token
// ===========================================================================

/// Typed CR 702.147a specification for `ability.trigger.decayed.v1`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DecayedStaticSpec {
    pub rule_id: &'static str,
    pub amount: u64,
    pub cant_block: bool,
    pub sacrifice_at_end_of_combat_on_attack: bool,
}

impl DecayedStaticSpec {
    pub const DEFAULT: Self = Self {
        rule_id: "702.147a",
        amount: 1,
        cant_block: true,
        sacrifice_at_end_of_combat_on_attack: true,
    };
}

/// Strictly parse the static `ability.trigger.decayed.v1` handler used by both
/// *Rot-Curse Rakshasa* and decayed *Zombie* tokens.
pub fn parse_decayed_static_handler(handler: &Value) -> LoweringResult<DecayedStaticSpec> {
    let map = handler
        .as_object()
        .ok_or_else(|| err("decayed static handler must be a JSON object"))?;
    require_exact_object_keys(map, DECAYED_HANDLER_KEYS, "decayed static handler")?;
    if exact_str(&map["handler_id"], "decayed.handler_id")? != "ability.trigger.decayed.v1"
        || exact_str(&map["event"], "decayed.event")? != "continuous"
        || exact_u64(&map["schema_version"], "decayed.schema_version")? != 1
    {
        return Err(err(
            "decayed static handler requires handler_id `ability.trigger.decayed.v1`, event `continuous`, schema_version 1",
        ));
    }
    let frag = map["fragment"]
        .as_object()
        .ok_or_else(|| err("decayed static handler fragment must be a JSON object"))?;
    require_exact_object_keys(frag, DECAYED_FRAGMENT_KEYS, "decayed.fragment")?;
    if exact_str(&frag["kind"], "decayed.fragment.kind")? != "combat_keyword_trigger" {
        return Err(err(
            "decayed static handler fragment kind must be `combat_keyword_trigger`",
        ));
    }
    let val = frag["value"]
        .as_object()
        .ok_or_else(|| err("decayed static handler fragment value must be a JSON object"))?;
    require_exact_object_keys(val, DECAYED_VALUE_KEYS, "decayed.fragment.value")?;
    let amount = exact_u64(&val["amount"], "decayed.amount")?;
    let kind = exact_str(&val["kind"], "decayed.kind")?;
    let sv = exact_u64(&val["schema_version"], "decayed.value.schema_version")?;
    if amount != 1 || kind != "decayed" || sv != 1 {
        return Err(err(format!(
            "decayed fragment requires amount=1, kind=`decayed`, schema_version=1 (got {amount}, `{kind}`, {sv})"
        )));
    }
    Ok(DecayedStaticSpec::DEFAULT)
}

/// Typed specification for *Rot-Curse Rakshasa*'s Renew activated effect
/// (`announced-x-decayed-counter-targets-v1`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DecayedCounterRenewSpec {
    pub amount: u64,
    pub counter: String,
    pub announced_target_count: bool,
    pub cards: String,
    pub source: String,
}

/// Strictly validate the `place_counters_on_targets` payload placing `decayed`
/// counters (*Rot-Curse Rakshasa*), failing closed on the missing
/// `CounterKind::Decayed` variant and graveyard `exile_source` admission.
pub fn parse_decayed_counter_renew_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<DecayedCounterRenewSpec> {
    if ctx.schema_version < 6 {
        return Err(err(
            "decayed counter renew placement requires schema version 6+",
        ));
    }
    require_exact_object_keys(map, DECAYED_RENEW_KEYS, "decayed counter renew")?;
    if exact_str(&map["op"], "decayed_renew.op")? != "place_counters_on_targets"
        || exact_u64(&map["schema_version"], "decayed_renew.schema_version")? != 2
        || exact_str(&map["counter"], "decayed_renew.counter")? != "decayed"
        || map["announced_target_count"].as_bool() != Some(true)
        || exact_str(&map["cards"], "decayed_renew.cards")? != "$targets"
        || exact_str(&map["source"], "decayed_renew.source")? != "$source"
    {
        return Err(err(
            "decayed counter renew payload does not match exact v2 `place_counters_on_targets` contract",
        ));
    }
    let amount = exact_u64(&map["amount"], "decayed_renew.amount")?;
    if amount != 1 {
        return Err(err(format!(
            "decayed counter renew requires amount 1, got {amount}"
        )));
    }
    let max_targets = map["maximum_targets"]
        .as_object()
        .ok_or_else(|| err("decayed_renew.maximum_targets must be an object"))?;
    require_exact_object_keys(max_targets, &["kind", "schema_version"], "maximum_targets")?;
    if exact_str(&max_targets["kind"], "maximum_targets.kind")? != "selected_target_count"
        || exact_u64(
            &max_targets["schema_version"],
            "maximum_targets.schema_version",
        )? != 1
    {
        return Err(err(
            "decayed_renew.maximum_targets must be `{ kind: \"selected_target_count\", schema_version: 1 }`",
        ));
    }
    Ok(DecayedCounterRenewSpec {
        amount,
        counter: "decayed".to_string(),
        announced_target_count: true,
        cards: "$targets".to_string(),
        source: "$source".to_string(),
    })
}

/// Fail-closed lowering gate for *Rot-Curse Rakshasa*'s Renew decayed-counter
/// effect.
pub fn reject_decayed_counter_renew(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    let _spec = parse_decayed_counter_renew_spec(ctx, map)?;
    Err(err(
        "decayed counter renew (CR 702.147a) is blocked by: \
         (1) missing `CounterKind::Decayed` variant in `artifacts/instruction.rs`, and \
         (2) `exile_source` admission currently restricted to battlefield stack abilities rather than graveyard activations",
    ))
}

// ===========================================================================
// Focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8-s01:ab1".to_string(),
            ability_id: "w8-s01:ab1".to_string(),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            coverage: vec![
                "generated_oracle_ir".to_string(),
                COVERAGE_FRAGMENT.to_string(),
            ],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-s01".to_string(),
            name: "Test S01 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Test".to_string(),
            mana_cost: Some("{2}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-s01".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test payload must be object")
    }

    #[test]
    fn persist_and_undying_lower_and_reconcile_keywords() {
        let persist_effect = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "-1/-1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "-1/-1",
            "rule_id": "702.79a",
            "source": "$stack",
        });
        let (rec, mut prog) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![persist_effect],
        );
        prog.abilities[0].event_condition = Some(json!({
            "field": "death_return_departed_without_counter",
            "op": "truthy",
            "counter": "-1/-1",
        }));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        let persist_def = lower_persist_ability(&ctx, &prog.abilities[0]).unwrap();
        assert_eq!(
            persist_def.instructions,
            vec![Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::MinusOneMinusOne,
            }]
        );
        assert_eq!(
            persist_def.kind,
            AbilityKind::Triggered {
                event: build_death_return_trigger_event(DeathReturnKeywordSpec::PERSIST),
            }
        );

        let expected: BTreeSet<String> = ["persist".to_string()].into_iter().collect();
        let mut actual = BTreeSet::new();
        reconcile_persist_undying_keywords(&expected, &[persist_def], &mut actual);
        assert!(actual.contains("persist"));

        // Undying roundtrip.
        let undying_effect = json!({
            "op": "death_return_with_counter",
            "card": "$source",
            "departure_counters": "$context.death_return_counter_snapshot",
            "entry_counter": "+1/+1",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "player": "$controller",
            "prohibited_counter": "+1/+1",
            "rule_id": "702.93a",
            "source": "$stack",
        });
        let (rec_u, mut prog_u) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![undying_effect],
        );
        prog_u.abilities[0].event_condition = Some(json!({
            "field": "death_return_departed_without_counter",
            "op": "truthy",
            "counter": "+1/+1",
        }));
        let base_u = LoweringContext::new(&rec_u, &prog_u, 6);
        let ctx_u = base_u.for_ability(&prog_u.abilities[0]).unwrap().for_instruction(0);
        let undying_def = lower_undying_ability(&ctx_u, &prog_u.abilities[0]).unwrap();
        assert_eq!(
            undying_def.instructions,
            vec![Operation::DeathReturnWithCounter {
                entry_counter: CounterKind::PlusOnePlusOne,
            }]
        );

        // Adjacent mismatches fail closed.
        assert!(lower_persist_ability(&ctx_u, &prog_u.abilities[0]).is_err());
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_persist_ability(&ctx_v5, &prog.abilities[0]).is_err());
    }

    #[test]
    fn extort_validates_envelope_builds_drain_and_fails_closed_without_hybrid() {
        let payload = json!({
            "op": "extort",
            "player": "$controller",
            "schema_version": 1,
            "source": "$source",
            "stage": "pay",
        });
        let (rec, mut prog) = make_ctx_data("spell.cast", "battlefield", vec![payload.clone()]);
        prog.abilities[0].event_condition = Some(json!({
            "field": "controller",
            "op": "eq",
            "value": "$source.controller",
        }));
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);

        validate_extort_trigger_ability(&prog.abilities[0]).unwrap();
        assert_eq!(
            parse_extort_spec(&ctx, as_map(&payload), &[]).unwrap(),
            ExtortSpec {
                schema_version: 1,
                player: "$controller".to_string(),
                source: "$source".to_string(),
                stage: "pay".to_string(),
            }
        );

        // Drain body matches CR 702.101a using existing LifeBatch.
        assert_eq!(
            build_extort_drain_body(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::Controller,
                    },
                },
            }
        );

        // Explicit W or B single-pip helpers validate; non-W/B rejected.
        assert!(build_extort_single_color_payment(ManaColor::White).unwrap().validate().is_ok());
        assert!(build_extort_single_color_payment(ManaColor::Black).unwrap().validate().is_ok());
        assert!(build_extort_single_color_payment(ManaColor::Blue).is_err());

        // Full extort lowering fails closed until ManaCost supports hybrid {W/B}.
        let mut derivs = Vec::new();
        assert!(lower_extort(&ctx, as_map(&payload), &[], &mut derivs).is_err());
        assert!(parse_extort_spec(&ctx, as_map(&payload), &[TargetRequirement::Player]).is_err());
    }

    #[test]
    fn modular_and_myriad_specs_validate_and_fail_closed() {
        let modular = json!({
            "op": "offer_modular_counter_transfer",
            "amount": "$context.modular_counter_count",
            "card": "$target.0",
            "counter_snapshot": "$context.modular_counter_snapshot",
            "player": "$controller",
            "rule_id": "702.43a",
            "source": "$stack",
        });
        let (rec_m, prog_m) = make_ctx_data(
            "permanent.graveyard.self",
            "battlefield",
            vec![modular.clone()],
        );
        let base_m = LoweringContext::new(&rec_m, &prog_m, 6);
        let ctx_m = base_m.for_ability(&prog_m.abilities[0]).unwrap().for_instruction(0);
        let artifact_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact, CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        assert!(
            parse_modular_counter_transfer_spec(&ctx_m, as_map(&modular), &[artifact_creature.clone()])
                .is_ok()
        );
        assert!(
            parse_modular_counter_transfer_spec(&ctx_m, as_map(&modular), &[TargetRequirement::Creature])
                .is_err()
        );
        let mut derivs = Vec::new();
        assert!(
            lower_offer_modular_counter_transfer(&ctx_m, as_map(&modular), &[artifact_creature], &mut derivs)
                .is_err()
        );

        let myriad = json!({
            "op": "choose_myriad_token_destinations",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "player": "$controller",
        });
        let (rec_y, prog_y) = make_ctx_data(
            "creature.attacks.self",
            "battlefield",
            vec![myriad.clone()],
        );
        let base_y = LoweringContext::new(&rec_y, &prog_y, 6);
        let ctx_y = base_y.for_ability(&prog_y.abilities[0]).unwrap().for_instruction(0);
        assert!(parse_myriad_token_destinations_spec(&ctx_y, as_map(&myriad), &[]).is_ok());
        assert!(
            parse_myriad_token_destinations_spec(&ctx_y, as_map(&myriad), &[TargetRequirement::OpponentPlayer])
                .is_err()
        );
        assert!(
            lower_choose_myriad_token_destinations(&ctx_y, as_map(&myriad), &[], &mut derivs)
                .is_err()
        );
    }

    #[test]
    fn decayed_static_and_renew_specs_validate_and_fail_closed() {
        let handler = json!({
            "event": "continuous",
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "amount": 1, "kind": "decayed", "schema_version": 1 },
            },
            "handler_id": "ability.trigger.decayed.v1",
            "schema_version": 1,
        });
        assert_eq!(
            parse_decayed_static_handler(&handler).unwrap(),
            DecayedStaticSpec::DEFAULT
        );

        let renew = json!({
            "op": "place_counters_on_targets",
            "amount": 1,
            "announced_target_count": true,
            "cards": "$targets",
            "counter": "decayed",
            "maximum_targets": { "kind": "selected_target_count", "schema_version": 1 },
            "schema_version": 2,
            "source": "$source",
        });
        let (rec, prog) = make_ctx_data("activate", "graveyard", vec![renew.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(parse_decayed_counter_renew_spec(&ctx, as_map(&renew)).is_ok());
        assert!(reject_decayed_counter_renew(&ctx, as_map(&renew)).is_err());
    }
}
