//! Standalone Wave 9 V6 lowering module for counter-set, player-counter, bolster,
//! adapt, counter-batch, target-counter, and counter-manipulation opcodes.
//!
//! Mined from `np_project_v6_wave5/results.jsonl` and `corpus_enriched_jsonl` (77 blocks):
//!
//! | Opcode (corpus alias) | Nodes | Solo | Representable on existing `Operation` |
//! |---|---:|---:|---|
//! | `place_counters_on_set` | 202 | 122 | Yes (184/202): `Operation::PlaceCountersOnSet` (+ paired planeswalker loyalty `Sequence`) |
//! | `place_player_counters` | 166 | 45 | Yes (~140/166): `Operation::PlacePlayerCounters` |
//! | `fixed_self_counter_keyword_action` (`action: "adapt"`) | 24 | — | Yes (24/24): `Operation::Conditional` (`SourceCounterAtLeast`) + `AddSourceCounters` |
//! | `fixed_bolster` / `bolster` | 21 | 13 | Yes (20/21): `Operation::Bolster` |
//! | `place_counter_batch` | 24 | 16 | Yes (8/24 fixed list): `Operation::Sequence` of `AddCounters` / `AddSourceCounters` |
//! | `place_counters_on_targets` | 129 | 51 | Strict exact `count: 1` only; 0 corpus exact (40/40 `max=1` use `up_to: 1`) |
//! | `amass` | 56 | 29 | Yes (55/56): `Operation::Amass { amount, subtype }` (fails closed on `cast_amass_version`) |
//! | `remove_counters` | 39 | 25 | No — needs `Operation::RemoveCounters { target, kind, count }` |
//! | `move_fixed_counter` / `move_counters` | 12 | 4 | No — needs `Operation::MoveCounters { .. }` |
//! | `double_counters_on_targets` / `double_counters` | 9 | 6 | No — needs `Operation::DoubleCounters { .. }` |
//! | `support` | 0 | 0 | No — corpus emits `place_counters_on_targets` with `support_source_context` |
//!
//! Note on `fixed_self_counter_keyword_action` (140 total nodes, 73 solo):
//! - `action == "adapt"` (24): lowered faithfully via CR 701.43a condition check.
//! - `monstrosity` (29), `vanishing_upkeep` (25), `vanishing_sacrifice` (25),
//!   `renown` (20), `fading` (17): fail closed pending designation/upkeep artifact variants.
//!
//! Every public handler matches `super::instructions::Handler`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```
//!
//! Zero card-name dispatch, zero fake lowering, zero silent fallbacks.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use crate::game::artifacts::instruction_path::EffectCondition;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::quantity::{AmountExpr, PublicCondition};
use crate::game::artifacts::{CardType, TokenDefinition};
use crate::game::state::{PlayerCounterName, Zone};

use super::context::{LoweringContext, LoweringError, LoweringResult};
use super::input::AbilityIR;
use super::predicates::lower_object_predicate_ext;
use super::quantities::{lower_amount, lower_counter_kind};
use super::targets::is_permanent_target_list;

// ============================================================================
// Event / zone allow-lists
// ============================================================================

const SOURCE_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
];

const BATCH_TARGET_COUNTER_EVENTS: &[(&str, &str)] = &[
    ("activate", "battlefield"),
    ("activate", "graveyard"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("permanent.tap", "battlefield"),
    ("permanent.sacrificed", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("creature.blocks", "battlefield"),
    ("combat.damage.received", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    ("card.discarded", "battlefield"),
    ("life.gained", "battlefield"),
    ("life.lost", "battlefield"),
    ("life.change", "battlefield"),
    ("life.first_gain", "battlefield"),
    ("counter.placed", "battlefield"),
    ("counter.added", "battlefield"),
    ("resolve", "stack"),
];

// ============================================================================
// 1. place_counters_on_set -> Operation::PlaceCountersOnSet
// ============================================================================

/// Lower `place_counters_on_set` into [`Operation::PlaceCountersOnSet`].
///
/// Supports the 180/202 corpus nodes with exact keys
/// `["op", "source", "set", "counter", "amount"]`, fixed positive integer `amount`,
/// `controller_relation` in `{"actor", "any", "opponents"}`, `target_controller: null`,
/// boolean `exclude_source`, battlefield `query`, and any `CounterKind` admitted by
/// `lower_counter_kind`.
///
/// Fails closed with exact minimal artifact additions needed:
/// - Non-integer `amount` (10 nodes: `existing_named_counter_count`,
///   `scalar_effect_amount`, `cast_x_effect_amount`, `controller_hand_count_after_draw`):
///   widen `Operation::PlaceCountersOnSet { count: AmountExpr }`.
/// - `controller_relation == "target_player"` / non-null `target_controller` (4 nodes):
///   add `target_player: Option<u8>` to `Operation::PlaceCountersOnSet` (matching
///   `SetPublicTapState`) or `ControllerRelation::TargetPlayer(u8)`.
/// - `paired_other_planeswalker_loyalty_version` (4/4 nodes):
///   lowers faithfully to `Operation::Sequence` of two `Operation::PlaceCountersOnSet`
///   (`version == 1` => "each other planeswalker", `exclude_source: true`;
///   `version == 2` => "each planeswalker", `exclude_source: false`).
/// - `declared_attack_counter_members` (1 node),
///   `source_death_named_counters` (1 node),
///   `source_and_controlled_subtype_counter_version` (1 node):
///   require dedicated `Operation` variants or paired sequence lowering.
/// - Unrepresented counter names (`rejection`, `slime`, `hone`, `fuse`, `impostor`):
///   add matching `CounterKind` variants.
pub fn lower_place_counters_on_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counters_on_set")?;
    let _ = require_ability(ctx)?;

    // Diagnose known specialized extensions before exact-key check for actionable errors.
    for (field, needed) in [
        (
            "declared_attack_counter_members",
            "declared-attack-group counter placement variant on Operation",
        ),
        (
            "source_death_named_counters",
            "source-death LKI power + same-name creature set counter operation",
        ),
        (
            "source_and_controlled_subtype_counter_version",
            "paired source + controlled-subtype counter placement operation",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counters_on_set field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    let paired_pw_version = if let Some(val) = map.get("paired_other_planeswalker_loyalty_version") {
        let ver = as_u16(val).ok_or_else(|| {
            err("place_counters_on_set `paired_other_planeswalker_loyalty_version` must be 1 or 2")
        })?;
        if !matches!(ver, 1 | 2) {
            return Err(err(format!(
                "place_counters_on_set `paired_other_planeswalker_loyalty_version` {ver} is unsupported (expected 1 or 2)"
            )));
        }
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "set",
                "counter",
                "amount",
                "paired_other_planeswalker_loyalty_version",
            ],
        )?;
        Some(ver)
    } else {
        require_exact_keys(map, &["op", "source", "set", "counter", "amount"])?;
        None
    };
    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_set requires `$source` binding"));
    }

    let amount_val = req_field(map, "amount")?;
    if amount_val.is_object() {
        let kind = amount_val
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(err(format!(
            "place_counters_on_set dynamic amount `{kind}` is unrepresented; \
             minimal artifact addition: change `Operation::PlaceCountersOnSet::count` from `u32` to `AmountExpr`"
        )));
    }
    let count = as_positive_u32(amount_val)
        .ok_or_else(|| err("place_counters_on_set `amount` must be a positive integer"))?;

    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;
    let set = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("place_counters_on_set `set` must be an object"))?;

    if set.contains_key("kind") && !set.contains_key("query") {
        let set_kind = set.get("kind").and_then(Value::as_str).unwrap_or("<unknown>");
        return Err(err(format!(
            "place_counters_on_set symbolic set `{set_kind}` is unrepresented on `ObjectPredicate`"
        )));
    }

    require_exact_keys(
        set,
        &[
            "controller_relation",
            "exclude_source",
            "query",
            "target_controller",
        ],
    )?;
    if !set["target_controller"].is_null() {
        return Err(err(
            "place_counters_on_set non-null `target_controller` is unrepresented; \
             minimal artifact addition: add `target_player: Option<u8>` to `Operation::PlaceCountersOnSet`",
        ));
    }

    let controller = match req_str(set, "controller_relation")? {
        "actor" => ControllerRelation::ContextController,
        "any" => ControllerRelation::Any,
        "opponents" => ControllerRelation::Opponent,
        "target_player" => {
            return Err(err(
                "place_counters_on_set controller_relation `target_player` is unrepresented; \
                 minimal artifact addition: add `target_player: Option<u8>` to `Operation::PlaceCountersOnSet`",
            ));
        }
        other => {
            return Err(err(format!(
                "place_counters_on_set has unsupported controller_relation `{other}`"
            )));
        }
    };

    let exclude_source = set
        .get("exclude_source")
        .and_then(Value::as_bool)
        .ok_or_else(|| err("place_counters_on_set `set.exclude_source` must be a boolean"))?;

    let predicate = lower_object_predicate_ext(
        req_field(set, "query")?,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        false,
    )?;

    let primary = Operation::PlaceCountersOnSet {
        predicate,
        kind,
        count,
    };
    if let Some(ver) = paired_pw_version {
        let pw_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Planeswalker],
            exclude_source: ver == 1,
            ..ObjectPredicate::default()
        };
        Ok(Operation::Sequence {
            body: vec![
                primary,
                Operation::PlaceCountersOnSet {
                    predicate: pw_predicate,
                    kind: CounterKind::Loyalty,
                    count,
                },
            ],
        })
    } else {
        Ok(primary)
    }
}

// ============================================================================
// 2. place_player_counters -> Operation::PlacePlayerCounters
// ============================================================================

/// Lower `place_player_counters` into [`Operation::PlacePlayerCounters`].
///
/// Supports fixed positive integer `amount`, `source == "$source"`, player counter
/// kinds matching `PlayerCounterName` constructors (`poison`, `energy`, `experience`,
/// `rad`, `ticket`, `acorn`, `velocity`), optional `rad_producer_version: 1` when
/// `counter == "rad"`, and `subjects` in `{"controller", "each-opponent",
/// "each-player", "target"}` (where `"target"` binds `$target.0` to a single
/// `TargetRequirement::Player` or `TargetRequirement::OpponentPlayer`).
///
/// Fails closed with exact minimal artifact additions needed:
/// - `faction_result` (1 node, Struggle for Project Purity):
///   add faction-designation attack rad operation.
/// - `controlled_deathtouch_combat_poison_version` (1 node, Fynn):
///   add controlled-deathtouch combat damage trigger event/recipient binding.
/// - `source_death_power_rad` (1 node, Feral Ghoul):
///   add LKI death-power `AmountExpr` + widen `PlacePlayerCounters::amount`.
/// - `zero_is_noop` (4 nodes) / dynamic `amount` objects (10 nodes):
///   widen `Operation::PlacePlayerCounters::amount` from `u32` to `AmountExpr`
///   and allow zero-valued dynamic evaluation as a no-op.
/// - `$context.*` / `target_controller_information` / `occurrence_controller_information`
///   (14 nodes): add matching event-context `RecipientRef` variants.
pub fn lower_place_player_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_player_counters")?;
    let _ = require_ability(ctx)?;

    for (field, needed) in [
        (
            "faction_result",
            "faction-designation attack rad operation/variant",
        ),
        (
            "controlled_deathtouch_combat_poison_version",
            "controlled-deathtouch combat poison trigger/recipient variant",
        ),
        (
            "source_death_power_rad",
            "source-death LKI power `AmountExpr` on `Operation::PlacePlayerCounters`",
        ),
        (
            "zero_is_noop",
            "`AmountExpr` support with zero-result no-op semantics on `Operation::PlacePlayerCounters`",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_player_counters field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_player_counters requires `$source` binding"));
    }

    let counter = match req_str(map, "counter")? {
        "poison" => PlayerCounterName::poison(),
        "energy" => PlayerCounterName::energy(),
        "experience" => PlayerCounterName::experience(),
        "rad" => PlayerCounterName::rad(),
        "ticket" => PlayerCounterName::ticket(),
        "acorn" => PlayerCounterName::acorn(),
        "velocity" => PlayerCounterName::velocity(),
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported counter `{other}`"
            )));
        }
    };

    let has_rad_version = map.contains_key("rad_producer_version");
    if has_rad_version {
        if counter.as_str() != "rad" {
            return Err(err(
                "place_player_counters `rad_producer_version` is only valid for `rad` counters",
            ));
        }
        if as_u16(&map["rad_producer_version"]) != Some(1) {
            return Err(err(
                "place_player_counters `rad_producer_version` must be 1",
            ));
        }
    }

    let amount_val = req_field(map, "amount")?;
    if amount_val.is_object() {
        let kind = amount_val
            .get("kind")
            .and_then(Value::as_str)
            .unwrap_or("<unknown>");
        return Err(err(format!(
            "place_player_counters dynamic amount `{kind}` is unrepresented; \
             minimal artifact addition: change `Operation::PlacePlayerCounters::amount` from `u32` to `AmountExpr`"
        )));
    }
    let amount = as_positive_u32(amount_val)
        .ok_or_else(|| err("place_player_counters `amount` must be a positive integer"))?;

    let recipient = match req_str(map, "subjects")? {
        "controller" => {
            check_player_counter_keys(map, false, has_rad_version)?;
            RecipientRef::Controller
        }
        "each-opponent" => {
            check_player_counter_keys(map, false, has_rad_version)?;
            RecipientRef::Opponents
        }
        "each-player" => {
            check_player_counter_keys(map, false, has_rad_version)?;
            RecipientRef::AllPlayers
        }
        "target" => {
            check_player_counter_keys(map, true, has_rad_version)?;
            let target_val = req_field(map, "target")?;
            if let Some(target_str) = target_val.as_str() {
                if target_str != "$target.0" {
                    return Err(err(format!(
                        "place_player_counters target `{target_str}` is unrepresented; \
                         minimal artifact addition: add event-context player `RecipientRef` variant"
                    )));
                }
            } else {
                let kind = target_val
                    .get("kind")
                    .and_then(Value::as_str)
                    .unwrap_or("<unknown>");
                return Err(err(format!(
                    "place_player_counters target expression `{kind}` is unrepresented; \
                     minimal artifact addition: add controller-information `RecipientRef` variant"
                )));
            }
            if !matches!(
                targets,
                [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
            ) {
                return Err(err(
                    "place_player_counters `$target.0` requires a single `Player` or `OpponentPlayer` target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        other => {
            return Err(err(format!(
                "place_player_counters has unsupported subjects `{other}`"
            )));
        }
    };

    Ok(Operation::PlacePlayerCounters {
        recipient,
        counter,
        amount,
    })
}

fn check_player_counter_keys(
    map: &Map<String, Value>,
    with_target: bool,
    with_rad_version: bool,
) -> LoweringResult<()> {
    match (with_target, with_rad_version) {
        (false, false) => require_exact_keys(map, &["op", "source", "subjects", "counter", "amount"]),
        (false, true) => require_exact_keys(
            map,
            &[
                "op",
                "source",
                "subjects",
                "counter",
                "amount",
                "rad_producer_version",
            ],
        ),
        (true, false) => require_exact_keys(
            map,
            &["op", "source", "subjects", "counter", "amount", "target"],
        ),
        (true, true) => require_exact_keys(
            map,
            &[
                "op",
                "source",
                "subjects",
                "counter",
                "amount",
                "target",
                "rad_producer_version",
            ],
        ),
    }
}

// ============================================================================
// 3. fixed_bolster / bolster -> Operation::Bolster
// ============================================================================

/// Lower `fixed_bolster` (and alias `bolster`) into [`Operation::Bolster`].
///
/// Covers 20/21 corpus nodes with exact keys `["op", "player", "amount"]`,
/// `player == "$controller"`, and positive integer `amount`.
///
/// `Operation::Bolster { amount }` is untargeted and does not consume any target
/// slots, so sibling target slots belonging to other instructions on the same
/// spell/ability (e.g., `Enduring Victory`, `Pinion Feast`, `Abzan Advantage`)
/// are permitted.
///
/// Note for wiring: `effects/admission.rs` enforces `amount > 0` via
/// `operation.validate()?` in its explicit match list.
///
/// Fails closed on dynamic `amount` (e.g. `"differently_named_artifact_tokens"`, 1 node):
/// minimal artifact addition is changing `Operation::Bolster { amount: AmountExpr }`.
pub fn lower_bolster(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "bolster")?;
    let _ = require_ability(ctx)?;
    require_exact_keys(map, &["op", "player", "amount"])?;

    let op = req_str(map, "op")?;
    if !matches!(op, "fixed_bolster" | "bolster") {
        return Err(err(format!("unexpected bolster opcode `{op}`")));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err("bolster requires `player: \"$controller\"`"));
    }

    let amount_val = req_field(map, "amount")?;
    if !amount_val.is_u64() {
        return Err(err(format!(
            "bolster dynamic amount `{amount_val}` is unrepresented; \
             minimal artifact addition: change `Operation::Bolster::amount` from `u32` to `AmountExpr`"
        )));
    }
    let amount = as_positive_u32(amount_val)
        .ok_or_else(|| err("bolster `amount` must be a positive integer"))?;

    Ok(Operation::Bolster { amount })
}

// ============================================================================
// 4. adapt / fixed_self_counter_keyword_action -> Conditional(SourceCounterAtLeast)
// ============================================================================

/// Lower `adapt` (and `fixed_self_counter_keyword_action` with `action == "adapt"`)
/// faithfully onto existing [`Operation::Conditional`],
/// [`EffectCondition::PublicCondition`], [`PublicCondition::SourceCounterAtLeast`],
/// and [`Operation::AddSourceCounters`].
///
/// CR 701.43a: "If this permanent has no +1/+1 counters on it, put N +1/+1 counters on it."
///
/// Covers all **24/24** corpus `adapt` nodes (zero fake lowering):
/// - If source has `>= 1` `+1/+1` counter → `then_body: []` (no-op).
/// - Otherwise → `else_body: [AddSourceCounters { kind: PlusOnePlusOne, count }]`.
///
/// Verified against `effects/admission.rs` (`public_condition_root` allows empty
/// `then_body` when `else_body` is non-empty, `is_resolving_kind` admits battlefield
/// activated/triggered abilities, and `AddSourceCounters` is admitted in schema v5+
/// stack activations and triggers) and `effects/path.rs` (evaluates
/// `PublicCondition::SourceCounterAtLeast` live at resolution).
///
/// Fails closed on all non-`adapt` `fixed_self_counter_keyword_action` actions.
/// All 96 non-`adapt`, non-`renown` corpus nodes use exact keys
/// `["action", "amount", "op", "source"]`, and **0** are faithfully representable
/// on existing `Operation` variants (`RemoveSourceCounter` only exists on cost enums,
/// and `Operation::RemoveAllCounters` removes *all* matching counters):
/// - `monstrosity` (29 nodes / 29 distinct cards: 28 fixed ints + 1 dynamic `Maester Seymour`):
///   needs persistent `monstrous: bool` designation + `Operation::Monstrosity { amount: AmountExpr }`
///   (removing `+1/+1` counters does not un-monstrous a creature per CR 701.31a).
/// - `renown` (20 nodes / 20 distinct cards):
///   needs renowned permanent designation + `Operation::Renown { amount }`.
/// - `vanishing_upkeep` (25 nodes / 25 distinct cards, all `amount: 1`) and
///   `vanishing_sacrifice` (25 nodes / 25 distinct cards, all `amount: 1`):
///   need `Operation::RemoveCounters { target: Option<u8>, kind: CounterKind, count: u32 }`
///   (time) + sacrifice-on-zero-time-counter semantics (CR 702.63a).
/// - `fading` (17 nodes / 17 distinct cards, all `amount: 1`):
///   needs `Operation::RemoveCounters` (fade) + sacrifice-when-unable semantics (CR 702.32a).
pub fn lower_adapt(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "adapt")?;
    let ab = require_ability(ctx)?;

    let op = req_str(map, "op")?;
    match op {
        "fixed_self_counter_keyword_action" => {
            require_exact_keys(map, &["op", "source", "action", "amount"])?;
            let action = req_str(map, "action")?;
            if action != "adapt" {
                let needed = match action {
                    "monstrosity" => {
                        return super::w8_inst_emblems_choice::lower_monstrosity(
                            ctx,
                            map,
                            targets,
                            derivatives,
                        );
                    }
                    "renown" => "renowned permanent designation + `Operation::Renown { amount }`",
                    "vanishing_upkeep" | "vanishing_sacrifice" | "fading" => {
                        return super::w8_s01_remaining::lower_fixed_self_counter_remaining(
                            ctx, map, targets,
                        );
                    }
                    _ => "dedicated self-counter keyword action `Operation` variant",
                };
                return Err(err(format!(
                    "fixed_self_counter_keyword_action `{action}` is unrepresented; requires {needed}"
                )));
            }
        }
        "adapt" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
        }
        other => {
            return Err(err(format!("unexpected adapt opcode `{other}`")));
        }
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("adapt requires `source: \"$source\"`"));
    }
    if !targets.is_empty() {
        return Err(err("adapt does not accept target slots"));
    }
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if !SOURCE_COUNTER_EVENTS.contains(&event_zone) {
        return Err(err(format!(
            "adapt requires an admitted battlefield event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }

    let count = as_positive_u32(req_field(map, "amount")?)
        .ok_or_else(|| err("adapt `amount` must be a positive integer"))?;

    Ok(Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 1,
        }),
        then_body: Vec::new(),
        else_body: vec![Operation::AddSourceCounters {
            kind: CounterKind::PlusOnePlusOne,
            count,
        }],
    })
}

// ============================================================================
// 5. place_counter_batch -> Sequence of AddCounters / AddSourceCounters
// ============================================================================

/// Lower fixed-list `place_counter_batch` into [`Operation::Sequence`] of
/// [`Operation::AddSourceCounters`] or [`Operation::AddCounters`] (unwrapping a
/// single placement to the bare operation).
///
/// Covers **10/24** fixed-list corpus nodes:
/// - `["op", "source", "card", "placements"]` (8 nodes):
///   - Self (`card == "$source.zone_object" | "$source"`, untargeted, battlefield event):
///     Captain Marvel, Earth's Protector; Quicksilver, Brash Blur.
///   - Single permanent target (`card == "$target.0"`, `is_permanent_target_list`,
///     battlefield/stack/graveyard activation): Sagu Pummeler, Champion of Dusan,
///     Gift of the Viper, Kheru Goldkeeper, Qarsi Revenant, Unexpected Fangs.
/// - `["op", "source", "card", "paired_source_card", "placements", "source_target_counter_batch_version"]`
///   with `source_target_counter_batch_version == 1` (1 node, Arwen, Mortal Queen):
///   places the fixed `placements` on `$target.0` and then the same `placements`
///   on `$source` via `Operation::Sequence` of `AddCounters` followed by
///   `AddSourceCounters`.
/// - `["op", "source", "card", "placements", "graveyard_exile_cost_counter_batch_version"]`
///   with `graveyard_exile_cost_counter_batch_version == 1` (1 node, Scavenged Brawler):
///   strictly requires `activate` in `graveyard` and `card == "$target.0"` with a single
///   permanent target slot. The exile cost is enforced by activation cost lowering
///   (currently gated separately on `exile_source` from graveyard).
///
/// Fails closed on all remaining specialized corpus extensions:
/// - `source_death_counter_placement` (9 nodes / 8 distinct cards; 7 in wave6 `results.jsonl`:
///   `Essence Channeler`, `Star Pupil`, `Spiteful Squad`, `Dockworker Drone`,
///   `Enduring Bondwarden` ×2, `Iron Apprentice`, `Parish-Blade Trainee`, `Graft Surgeon`):
///   all share exact JSON shape
///   `{"op": "place_counter_batch", "source": "$stack", "card": "$target.0", "placements": "$context.death_counter_placements", "source_death_counter_placement": 1}`.
///   Minimal LKI delta: add `Operation::TransferLkiDeathCounters { target: u8 }` reading the
///   source permanent's last-known-information counter multiset `(CounterKind, u32)` from the
///   `creature.dies.self` trigger snapshot on the stack's `EventContext` and placing the exact
///   same counts onto `target` at resolution. (`Enduring Bondwarden` also needs
///   `$source.zone_object` modifier support; `Iron Apprentice` needs `creature.dies.self`
///   envelope admission.)
/// - `source_death_counter_shuffle` (1 node): needs LKI death counter transfer + shuffle op.
/// - `departure_counter_copy_snapshot` (2 nodes, The Ozolith): needs LKI departure copy op.
/// - `copy_committed_counters` (1 node): needs event-committed counter copy op.
/// - `commander_entry_counter_riders` (1 node, Forge of Heroes): needs conditional rider op.
pub fn lower_place_counter_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counter_batch")?;
    let ab = require_ability(ctx)?;

    for (field, needed) in [
        (
            "source_death_counter_placement",
            "LKI source-death counter-transfer `Operation` variant",
        ),
        (
            "source_death_counter_shuffle",
            "LKI source-death counter-transfer + shuffle `Operation` variant",
        ),
        (
            "departure_counter_copy_snapshot",
            "departure LKI counter-copy `Operation` variant",
        ),
        (
            "copy_committed_counters",
            "event-committed counter-copy `Operation` variant",
        ),
        (
            "commander_entry_counter_riders",
            "commander-entry type-rider counter batch `Operation` variant",
        ),
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counter_batch field `{field}` is unrepresented; requires {needed}"
            )));
        }
    }

    let is_paired = map.contains_key("source_target_counter_batch_version")
        || map.contains_key("paired_source_card");
    let is_gy_exile_batch = map.contains_key("graveyard_exile_cost_counter_batch_version");
    if is_paired && is_gy_exile_batch {
        return Err(err(
            "place_counter_batch cannot combine `source_target_counter_batch_version` and `graveyard_exile_cost_counter_batch_version`",
        ));
    }
    if is_paired {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "card",
                "paired_source_card",
                "placements",
                "source_target_counter_batch_version",
            ],
        )?;
        if as_u16(&map["source_target_counter_batch_version"]) != Some(1) {
            return Err(err(
                "place_counter_batch `source_target_counter_batch_version` must be 1",
            ));
        }
        let paired_source = req_str(map, "paired_source_card")?;
        if !matches!(paired_source, "$source.zone_object" | "$source") {
            return Err(err(
                "place_counter_batch `paired_source_card` must be `$source.zone_object` or `$source`",
            ));
        }
    } else if is_gy_exile_batch {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "card",
                "placements",
                "graveyard_exile_cost_counter_batch_version",
            ],
        )?;
        if as_u16(&map["graveyard_exile_cost_counter_batch_version"]) != Some(1) {
            return Err(err(
                "place_counter_batch `graveyard_exile_cost_counter_batch_version` must be 1",
            ));
        }
        if ab.event != "activate" || ab.active_zone != "graveyard" {
            return Err(err(
                "place_counter_batch `graveyard_exile_cost_counter_batch_version` requires an `activate` ability in `graveyard`",
            ));
        }
    } else {
        require_exact_keys(map, &["op", "source", "card", "placements"])?;
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counter_batch requires `source: \"$source\"`"));
    }

    let placements = map
        .get("placements")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            err(
                "place_counter_batch `placements` must be a static JSON array; \
                 dynamic context counter snapshots require a dedicated `Operation` variant",
            )
        })?;
    if placements.is_empty() {
        return Err(err("place_counter_batch `placements` must be non-empty"));
    }

    let card = req_str(map, "card")?;
    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    let is_source = !is_paired
        && !is_gy_exile_batch
        && matches!(card, "$source.zone_object" | "$source")
        && targets.is_empty()
        && SOURCE_COUNTER_EVENTS.contains(&event_zone);
    let is_target_0 = card == "$target.0"
        && is_permanent_target_list(targets)
        && BATCH_TARGET_COUNTER_EVENTS.contains(&event_zone)
        && (!is_paired || SOURCE_COUNTER_EVENTS.contains(&event_zone));
    if !is_source && !is_target_0 {
        return Err(err(
            "place_counter_batch lacks an admitted source/target binding or event/zone frame",
        ));
    }

    let mut parsed = Vec::with_capacity(placements.len());
    for entry in placements {
        let entry_map = entry
            .as_object()
            .ok_or_else(|| err("place_counter_batch placement entry must be an object"))?;
        require_exact_keys(entry_map, &["counter", "amount"])?;
        let kind = lower_counter_kind(req_str(entry_map, "counter")?, ctx.schema_version)?;
        let count = as_positive_u32(req_field(entry_map, "amount")?)
            .ok_or_else(|| err("place_counter_batch placement `amount` must be a positive integer"))?;
        parsed.push((kind, count));
    }

    let mut body = Vec::with_capacity(if is_paired {
        parsed.len() * 2
    } else {
        parsed.len()
    });
    for &(kind, count) in &parsed {
        if is_source {
            body.push(Operation::AddSourceCounters { kind, count });
        } else {
            body.push(Operation::AddCounters {
                target: 0,
                kind,
                count,
            });
        }
    }
    if is_paired {
        for (kind, count) in parsed {
            body.push(Operation::AddSourceCounters { kind, count });
        }
    }

    if body.len() == 1 {
        Ok(body.pop().expect("len == 1"))
    } else {
        Ok(Operation::Sequence { body })
    }
}

// ============================================================================
// 6. place_counters_on_targets -> AddCounters (exact count=1 only; fail closed on up_to/multi)
// ============================================================================

/// Lower exact single-target `place_counters_on_targets` into [`Operation::AddCounters`].
///
/// Strict zero-fake-lowering gate:
/// - In `corpus_enriched_jsonl` (128 `place_counters_on_targets` nodes inspected):
///   - `(max=1, up_to=1, support=None)`: **41** nodes (optional "up to one target")
///   - `(max=2, up_to=2, support=None)`: **39** nodes
///   - `(max=2, up_to=None, support=None)`: **9** nodes
///   - `(max=2, up_to=2, support="permanent")`: **8** nodes (CR 701.35 *support 2*, e.g.
///     `Expedition Raptor`, `Aerie Auxiliary`; also set `targets.source_exclusion: true`)
///   - `(max=1, up_to=None, support=None)`: **5** nodes (exact single target)
///   - `(max=3, up_to=3, support=None)`: **5** nodes (includes `Protection Magic`:
///     `{"op": "place_counters_on_targets", "source": "$source", "cards": "$targets", "counter": "shield", "amount": 1, "maximum_targets": 3}`
///     with `targets: {"categories": ["permanent"], "types_any": ["creature"], "up_to": 3, "zones": ["battlefield"]}`)
///   - `(max=selected_target_count, ...)`: **6** nodes, `(max=3, up_to=None)`: **4** nodes,
///     `(max=None)`: **3** nodes, `(max=6, up_to=6, support="permanent")`: **2** nodes,
///     `(max=2, up_to=2, support="spell")`: **2** nodes.
/// - This handler admits `maximum_targets == 1` **only** when `target_schema` has no
///   `up_to`, `count_parameter`, or `support_source_context` fields and `targets` is
///   a single permanent target (`is_permanent_target_list`).
///
///   - `target_counter_allocation` (5 cards audited in Wave 7AA — all fail closed, zero dropped clauses):
///     - `announced_three_counter_target_allocation` (4 cards: *Ajani, Mentor of Heroes*,
///       *Armament Dragon*, *Jade Seedstones // Jadeheart Attendant*, *Revival of the Ancestors*):
///       `targets` already lowers in `lowering/targets.rs` to `TargetGroup` with
///       `division_spec: Some(TargetDivision::fixed_counters(3))` (`TargetDivisionKind::Counters`),
///       but `artifacts/instruction.rs` has no `Operation` variant referencing a `TargetGroupId`
///       for divided counter placement (only single-target `Operation::AddCounters { target: u8, kind, count: u32 }`).
///     - `life_gained_counter_shares` (1 card: *Lathiel, the Bounteous Dawn*,
///       `target_counter_allocation: { schema_version: 3, total: null, up_to: true }`,
///       `maximum_targets: 0`): additionally needs `TargetDivision { up_to: bool }` +
///       `TargetDivisionTotal::LifeGainedThisTurn` (currently only `Fixed(u32)` and `AnnouncedX`)
///       and unbounded `TargetCount` for "any number of other target creatures".
///
/// Minimal artifact addition needed for full corpus coverage (do not fake multi/optional
/// targeting as mandatory single-target `AddCounters`):
/// ```ignore
/// // Reuse existing TargetGroup.division_spec (TargetDivisionKind::Counters):
/// Operation::DistributeCounters {
///     group: TargetGroupId,
///     kind: CounterKind,
/// }
/// // For Lathiel, also extend TargetDivision / TargetDivisionTotal:
/// //   TargetDivision { ..., up_to: bool }
/// //   TargetDivisionTotal::LifeGainedThisTurn
/// //
/// // And for non-divided multi/optional target sets (e.g. up_to: N, support N):
/// Operation::AddCountersToTargets {
///     /// Target slots on the enclosing spell/ability (`0..=max_targets-1`).
///     /// For `up_to: N` / `support N`, slots are optional (`min_targets: 0, max_targets: N`);
///     /// for `support_source_context: "permanent"`, each slot carries `exclude_source: true`.
///     targets: Vec<u8>,
///     kind: CounterKind,
///     count: AmountExpr,
/// }
/// ```
/// (Plus `TargetGroupId` / `selected_target_count` support and matching validation /
/// admission / execution arms in `artifacts/instruction.rs` and `effects/`.)
pub fn lower_place_counters_on_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "place_counters_on_targets")?;
    let ab = require_ability(ctx)?;

    for field in [
        "end_combat_block_counterparts",
        "multikicker_target_spell_version",
        "combat_d20_reflexive_counters",
        "announced_target_count",
    ] {
        if map.contains_key(field) {
            return Err(err(format!(
                "place_counters_on_targets field `{field}` is unrepresented; \
                 minimal artifact addition: dedicated `Operation::AddCountersToTargets` (or reflexive/combat op)"
            )));
        }
    }

    if map.contains_key("schema_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "cards",
                "counter",
                "amount",
                "maximum_targets",
                "schema_version",
            ],
        )?;
        if as_u16(&map["schema_version"]) != Some(2) {
            return Err(err(
                "place_counters_on_targets `schema_version` must be 2 when present",
            ));
        }
    } else {
        require_exact_keys(
            map,
            &["op", "source", "cards", "counter", "amount", "maximum_targets"],
        )?;
    }

    if str_field(map, "source") != Some("$source") {
        return Err(err("place_counters_on_targets requires `source: \"$source\"`"));
    }
    if str_field(map, "cards") != Some("$targets") {
        return Err(err(
            "place_counters_on_targets requires `cards: \"$targets\"` (target_group bindings require `Operation::AddCountersToTargets`)",
        ));
    }

    if let Some(amount_kind) = req_field(map, "amount")?
        .as_object()
        .and_then(|obj| obj.get("kind"))
        .and_then(Value::as_str)
    {
        match amount_kind {
            "announced_three_counter_target_allocation" => {
                return Err(err(
                    "place_counters_on_targets `announced_three_counter_target_allocation` is unrepresented: \
                     `TargetDivisionKind::Counters` exists on `TargetGroup`, but `Operation` lacks \
                     `DistributeCounters { group: TargetGroupId, kind: CounterKind }`",
                ));
            }
            "life_gained_counter_shares" => {
                return Err(err(
                    "place_counters_on_targets `life_gained_counter_shares` is unrepresented: \
                     requires `Operation::DistributeCounters { group: TargetGroupId, kind: CounterKind }`, \
                     `TargetDivision::up_to`, `TargetDivisionTotal::LifeGainedThisTurn`, and unbounded `TargetCount`",
                ));
            }
            _ => {}
        }
    }

    let max_targets_val = req_field(map, "maximum_targets")?;
    if max_targets_val.as_u64() == Some(0) {
        return Err(err(
            "place_counters_on_targets with maximum_targets=0 (any number) is unrepresented; \
             minimal artifact addition: `Operation::DistributeCounters` / `AddCountersToTargets` with unbounded `TargetCount`",
        ));
    }
    let max_targets = as_positive_u32(max_targets_val).ok_or_else(|| {
        err(
            "place_counters_on_targets dynamic `maximum_targets` is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets`",
        )
    })?;
    if max_targets != 1 {
        if max_targets == 2 {
            let target_schema = ab.target_schema.as_ref().and_then(Value::as_object);
            let spec = super::w8_counters_multi_ext::validate_multi_target_counters(
                map,
                target_schema,
                ctx.schema_version,
            )?;
            return Err(err(format!(
                "place_counters_on_targets with maximum_targets=2 \
                 (kind={:?}, amount={:?}, up_to={:?}, support_source_context={}) is unrepresented; \
                 minimal artifact addition: `Operation::AddCountersToTargets {{ group, kind, count }}`",
                spec.kind, spec.amount, spec.up_to, spec.support_source_context
            )));
        }
        return Err(err(format!(
            "place_counters_on_targets with maximum_targets={max_targets} is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets {{ group, kind, count }}`"
        )));
    }

    let count = as_positive_u32(req_field(map, "amount")?).ok_or_else(|| {
        err(
            "place_counters_on_targets dynamic `amount` is unrepresented; \
             minimal artifact addition: `Operation::AddCountersToTargets` with `AmountExpr`",
        )
    })?;
    let kind = lower_counter_kind(req_str(map, "counter")?, ctx.schema_version)?;

    if !is_permanent_target_list(targets) {
        return Err(err(
            "place_counters_on_targets exact single-target form requires a single permanent target slot",
        ));
    }
    if let Some(schema) = ab.target_schema.as_ref().and_then(Value::as_object) {
        for opt_field in ["up_to", "count_parameter", "support_source_context"] {
            if schema.contains_key(opt_field) {
                if opt_field == "up_to" {
                    let spec =
                        super::w8_counters_multi_ext::validate_up_to_single_target_counters(
                            map,
                            schema,
                            ctx.schema_version,
                        )?;
                    return Err(err(format!(
                        "place_counters_on_targets with target `up_to` \
                         (kind={:?}, count={}, up_to={}) cannot be lowered to mandatory `Operation::AddCounters`; \
                         minimal artifact addition: optional/multi-target `Operation::AddCountersToTargets`",
                        spec.kind, spec.count, spec.up_to
                    )));
                }
                return Err(err(format!(
                    "place_counters_on_targets with target `{opt_field}` cannot be lowered to mandatory `Operation::AddCounters`; \
                     minimal artifact addition: optional/multi-target `Operation::AddCountersToTargets`"
                )));
            }
        }
    }

    let event_zone = (ab.event.as_str(), ab.active_zone.as_str());
    if !BATCH_TARGET_COUNTER_EVENTS.contains(&event_zone) {
        return Err(err(format!(
            "place_counters_on_targets lacks an admitted event/zone frame (got ({:?}, {:?}))",
            ab.event, ab.active_zone
        )));
    }

    Ok(Operation::AddCounters {
        target: 0,
        kind,
        count,
    })
}

// ============================================================================
// 7–11. Fail-closed handlers documenting exact minimal artifact additions
// ============================================================================

/// Fail-closed handler for `remove_counters` (39 corpus nodes, 25 solo).
///
/// Existing `Operation::RemoveAllCounters` removes *all* counters matching a predicate,
/// NOT a bounded fixed `amount` (all 39 corpus nodes have `amount: 1`, 34 on
/// `$source.zone_object`, 3 on `$target.0`, 2 `suspended_time_removal`).
///
/// **Minimal artifact addition:**
/// - `Operation::RemoveCounters { target: Option<u8>, kind: CounterKind, count: u32 }`
///   (plus `CounterKind::Depletion` and `CounterKind::Point` / `-2/-2` for the 7
///   corpus nodes using those counter names, and a suspended-exile trigger envelope
///   for the 2 `suspended_time_removal` nodes).
pub fn lower_remove_counters(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let counter = map
        .get("counter")
        .and_then(Value::as_str)
        .unwrap_or("<unknown>");
    Err(err(format!(
        "remove_counters (counter=`{counter}`) is unrepresented: existing `Operation::RemoveAllCounters` \
         removes all matching counters, not a fixed count; minimal artifact addition: \
         `Operation::RemoveCounters {{ target: Option<u8>, kind: CounterKind, count: u32 }}`"
    )))
}

/// Fail-closed handler for `move_counters` / `move_fixed_counter` (12 corpus nodes, 4 solo).
///
/// Corpus uses `move_fixed_counter` across 11 `form`s (`source_one_to_creature`,
/// `optional_all_source_to_creature`, `two_distinct_targets`, etc.) with `from_ref`
/// and `to_ref` bindings. No existing `Operation` transfers counters between objects.
///
/// **Minimal artifact addition:**
/// - `Operation::MoveCounters { from: Option<u8>, to: Option<u8>, kind: Option<CounterKind>, count: Option<u32>, optional: bool }`
///   (or dedicated `MoveCounterForm` enum matching the 11 corpus forms).
pub fn lower_move_counters(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let form = map
        .get("form")
        .and_then(Value::as_str)
        .unwrap_or("<unspecified>");
    Err(err(format!(
        "move_counters/move_fixed_counter (form=`{form}`) is unrepresented; \
         minimal artifact addition: `Operation::MoveCounters {{ from, to, kind, count, optional }}`"
    )))
}

/// Fail-closed handler for `double_counters` / `double_counters_on_targets` (9 corpus nodes, 6 solo).
///
/// Corpus uses `double_counters_on_targets` (`cards: "$targets"`, `maximum_targets: 1 | 2 | selected_target_count`).
/// No existing `Operation` reads and doubles every counter kind currently on target permanent(s).
///
/// **Minimal artifact addition:**
/// - `Operation::DoubleCountersOnTargets { targets: Vec<u8>, kind: Option<CounterKind> }`
///   (plus `TargetGroupId` / `any_number` support for Deepglow Skate).
pub fn lower_double_counters(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let max_targets = map
        .get("maximum_targets")
        .map(Value::to_string)
        .unwrap_or_else(|| "<unspecified>".to_string());
    Err(err(format!(
        "double_counters/double_counters_on_targets (maximum_targets={max_targets}) is unrepresented; \
         minimal artifact addition: `Operation::DoubleCountersOnTargets {{ targets, kind: Option<CounterKind> }}`"
    )))
}

/// Fail-closed handler for `support` (0 standalone corpus nodes).
///
/// Corpus encodes CR 701.35 *support N* as `place_counters_on_targets` with
/// `target_schema.support_source_context: "permanent"` and `up_to: N`.
///
/// **Minimal artifact addition:**
/// - `Operation::AddCountersToTargets` with optional `up_to` target cardinality
///   (and source-exclusion support).
pub fn lower_support(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "support is unrepresented (corpus emits `place_counters_on_targets` with \
         `support_source_context` and `up_to: N`); minimal artifact addition: \
         optional/multi-target `Operation::AddCountersToTargets`",
    ))
}

/// Lower `amass` (CR 701.44, 56 corpus nodes / 55 distinct cards) into [`Operation::Amass`].
///
/// Supports the 55/56 corpus nodes with exact keys `["op", "amount", "subtype"]`:
/// - `subtype`: non-empty trimmed creature subtype string (corpus: `"Orc"` 23,
///   `"Zombie"` 22, `"Goblin"` 10, `"Sliver"` 1).
/// - `amount`: positive integer (`1..=4`+, lowered to [`AmountExpr::Fixed`]) or a
///   closed scalar/query descriptor admitted by `super::quantities::lower_amount`.
///
/// Fails closed on schema versions below 6, `cast_amass_version` (*Saruman, the White Hand*),
/// unexpected fields, empty/untrimmed subtypes, or unsupported amount descriptors.
pub fn lower_amass(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "amass")?;
    if map.contains_key("cast_amass_version") {
        return Err(err(
            "amass field `cast_amass_version` is unrepresented (fails closed)",
        ));
    }
    require_exact_keys(map, &["op", "amount", "subtype"])?;

    let subtype = map
        .get("subtype")
        .and_then(Value::as_str)
        .ok_or_else(|| err("amass `subtype` must be a string"))?;
    if subtype.is_empty() || subtype.trim() != subtype {
        return Err(err(
            "amass `subtype` must be a non-empty trimmed creature subtype",
        ));
    }

    let raw_amount = map
        .get("amount")
        .ok_or_else(|| err("missing required instruction field `amount`"))?;
    let amount = if raw_amount.is_number() {
        let value = raw_amount
            .as_i64()
            .filter(|n| *n > 0 && *n <= i64::from(i32::MAX))
            .ok_or_else(|| err("amass integer `amount` must be a positive i32"))?;
        AmountExpr::Fixed(value as i32)
    } else if raw_amount.is_object() {
        let lowered = lower_amount(raw_amount, ctx.schema_version)?;
        lowered
            .validate()
            .map_err(|e| err(format!("invalid amass `amount`: {e}")))?;
        lowered
    } else {
        return Err(err(
            "amass `amount` must be a positive integer or supported amount descriptor",
        ));
    };

    Ok(Operation::Amass {
        amount,
        subtype: subtype.to_string(),
    })
}

// ============================================================================
// Local strict helpers
// ============================================================================

fn err(message: impl Into<String>) -> LoweringError {
    LoweringError::native(message)
}

fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(err(format!("{label} requires schema version 6+")));
    }
    Ok(())
}

fn require_ability<'a>(ctx: &'a LoweringContext<'_>) -> LoweringResult<&'a AbilityIR> {
    ctx.current_ability
        .ok_or_else(|| err("instruction lowering requires an active ability context"))
}

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected instruction field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required instruction field `{key}`")));
        }
    }
    Ok(())
}

fn req_field<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| err(format!("missing required instruction field `{key}`")))
}

fn str_field<'a>(map: &'a Map<String, Value>, key: &str) -> Option<&'a str> {
    map.get(key).and_then(Value::as_str)
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("field `{key}` must be a string")))
}

fn as_u16(value: &Value) -> Option<u16> {
    value.as_u64().and_then(|v| u16::try_from(v).ok())
}

fn as_positive_u32(value: &Value) -> Option<u32> {
    let raw = value.as_u64()?;
    let n = u32::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

// ============================================================================
// Unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        target_schema: Option<Value>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            target_schema,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Counter Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be a JSON object")
    }

    fn creature_query() -> Value {
        json!({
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
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn place_counters_on_set_lowers_fixed_and_fails_closed_on_extensions() {
        let ok_payload = json!({
            "op": "place_counters_on_set",
            "source": "$source",
            "counter": "+1/+1",
            "amount": 1,
            "set": {
                "controller_relation": "actor",
                "exclude_source": false,
                "target_controller": null,
                "query": creature_query()
            }
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![ok_payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        match lower_place_counters_on_set(&ctx, as_map(&ok_payload), &[], &mut derivs).unwrap() {
            Operation::PlaceCountersOnSet {
                predicate,
                kind,
                count,
            } => {
                assert_eq!(kind, CounterKind::PlusOnePlusOne);
                assert_eq!(count, 1);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
                assert!(!predicate.exclude_source);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Dynamic amount fails closed with AmountExpr diagnostic.
        let mut dyn_amt = ok_payload.clone();
        dyn_amt["amount"] = json!({ "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 });
        let err = lower_place_counters_on_set(&ctx, as_map(&dyn_amt), &[], &mut derivs).unwrap_err();
        assert!(err.message.contains("AmountExpr"), "got: {}", err.message);

        // target_player controller_relation fails closed.
        let mut tp_rel = ok_payload.clone();
        tp_rel["set"]["controller_relation"] = json!("target_player");
        tp_rel["set"]["target_controller"] = json!("$target.0");
        assert!(lower_place_counters_on_set(&ctx, as_map(&tp_rel), &[], &mut derivs).is_err());

        // Paired planeswalker loyalty extension lowers faithfully:
        // version 1 => "each other planeswalker" (exclude_source: true),
        // version 2 => "each planeswalker" (exclude_source: false).
        for (ver, expect_exclude) in [(1, true), (2, false)] {
            let mut paired = ok_payload.clone();
            paired["paired_other_planeswalker_loyalty_version"] = json!(ver);
            match lower_place_counters_on_set(&ctx, as_map(&paired), &[], &mut derivs).unwrap() {
                Operation::Sequence { body } => {
                    assert_eq!(body.len(), 2);
                    assert!(matches!(
                        &body[0],
                        Operation::PlaceCountersOnSet {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                            ..
                        }
                    ));
                    match &body[1] {
                        Operation::PlaceCountersOnSet {
                            predicate,
                            kind,
                            count,
                        } => {
                            assert_eq!(*kind, CounterKind::Loyalty);
                            assert_eq!(*count, 1);
                            assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                            assert_eq!(predicate.controller, ControllerRelation::ContextController);
                            assert_eq!(predicate.types_all, vec![CardType::Planeswalker]);
                            assert_eq!(predicate.exclude_source, expect_exclude);
                        }
                        other => panic!("unexpected second op: {other:?}"),
                    }
                }
                other => panic!("unexpected op for version {ver}: {other:?}"),
            }
        }
        // Unknown paired version fails closed.
        let mut bad_paired = ok_payload.clone();
        bad_paired["paired_other_planeswalker_loyalty_version"] = json!(3);
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_paired), &[], &mut derivs).is_err());

        // Unrepresented counter kind fails closed.
        let mut bad_counter = ok_payload.clone();
        bad_counter["counter"] = json!("impostor");
        assert!(lower_place_counters_on_set(&ctx, as_map(&bad_counter), &[], &mut derivs).is_err());

        // Schema v5 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_place_counters_on_set(&ctx_v5, as_map(&ok_payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn place_player_counters_lowers_all_recipients_and_rejects_unrepresented() {
        let ctrl = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "controller",
            "counter": "energy",
            "amount": 2
        });
        let each_opp = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "each-opponent",
            "counter": "poison",
            "amount": 1
        });
        let rad_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": "$target.0",
            "counter": "rad",
            "amount": 2,
            "rad_producer_version": 1
        });
        let (rec, prog) = make_ctx_data("permanent.enter.self", "battlefield", None, vec![ctrl.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_place_player_counters(&ctx, as_map(&ctrl), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::Controller,
                counter: PlayerCounterName::energy(),
                amount: 2,
            }
        );
        assert_eq!(
            lower_place_player_counters(&ctx, as_map(&each_opp), &[], &mut derivs).unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::Opponents,
                counter: PlayerCounterName::poison(),
                amount: 1,
            }
        );
        assert_eq!(
            lower_place_player_counters(
                &ctx,
                as_map(&rad_target),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .unwrap(),
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::rad(),
                amount: 2,
            }
        );

        // rad_producer_version on non-rad rejected.
        let mut bad_rad = ctrl.clone();
        bad_rad["rad_producer_version"] = json!(1);
        assert!(lower_place_player_counters(&ctx, as_map(&bad_rad), &[], &mut derivs).is_err());

        // $context.previous_controller rejected.
        let ctx_target = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "target",
            "target": "$context.previous_controller",
            "counter": "poison",
            "amount": 2
        });
        assert!(
            lower_place_player_counters(&ctx, as_map(&ctx_target), &[], &mut derivs).is_err()
        );

        // Dynamic amount / zero_is_noop / faction_result rejected.
        let zero_noop = json!({
            "op": "place_player_counters",
            "source": "$source",
            "subjects": "controller",
            "counter": "energy",
            "amount": 2,
            "zero_is_noop": true
        });
        assert!(lower_place_player_counters(&ctx, as_map(&zero_noop), &[], &mut derivs).is_err());
        let faction = json!({
            "op": "place_player_counters",
            "faction_result": "attack_rad",
            "schema_version": 1
        });
        assert!(lower_place_player_counters(&ctx, as_map(&faction), &[], &mut derivs).is_err());
    }

    #[test]
    fn bolster_lowers_fixed_and_rejects_dynamic_amount() {
        let ok = json!({
            "op": "fixed_bolster",
            "player": "$controller",
            "amount": 3
        });
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![ok.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_bolster(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::Bolster { amount: 3 }
        );

        // Sibling target slots on the same spell (e.g. Enduring Victory, Pinion Feast,
        // Abzan Advantage) do not block untargeted bolster.
        assert_eq!(
            lower_bolster(&ctx, as_map(&ok), &[TargetRequirement::Creature], &mut derivs).unwrap(),
            Operation::Bolster { amount: 3 }
        );
        assert_eq!(
            lower_bolster(&ctx, as_map(&ok), &[TargetRequirement::Player], &mut derivs).unwrap(),
            Operation::Bolster { amount: 3 }
        );

        let dyn_bolster = json!({
            "op": "fixed_bolster",
            "player": "$controller",
            "amount": "differently_named_artifact_tokens"
        });
        assert!(lower_bolster(&ctx, as_map(&dyn_bolster), &[], &mut derivs).is_err());

        let zero = json!({ "op": "fixed_bolster", "player": "$controller", "amount": 0 });
        assert!(lower_bolster(&ctx, as_map(&zero), &[], &mut derivs).is_err());
    }

    #[test]
    fn adapt_lowers_faithfully_to_source_counter_conditional_and_rejects_other_actions() {
        let ok = json!({
            "op": "fixed_self_counter_keyword_action",
            "source": "$source",
            "action": "adapt",
            "amount": 4
        });
        let (rec, prog) = make_ctx_data("activate", "battlefield", None, vec![ok.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_adapt(&ctx, as_map(&ok), &[], &mut derivs).unwrap(),
            Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::SourceCounterAtLeast {
                        counter: CounterKind::PlusOnePlusOne,
                        minimum: 1,
                    }
                ),
                then_body: Vec::new(),
                else_body: vec![Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 4,
                }],
            }
        );

        // Other actions under fixed_self_counter_keyword_action fail closed.
        for action in ["monstrosity", "renown", "vanishing_upkeep", "vanishing_sacrifice", "fading"] {
            let payload = json!({
                "op": "fixed_self_counter_keyword_action",
                "source": "$source",
                "action": action,
                "amount": 2
            });
            assert!(
                lower_adapt(&ctx, as_map(&payload), &[], &mut derivs).is_err(),
                "expected {action} to fail closed"
            );
        }
    }

    #[test]
    fn place_counter_batch_lowers_fixed_self_and_graveyard_target_batches() {
        // Target batch from graveyard activation (Sagu Pummeler / Renew shape).
        let target_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "placements": [
                { "counter": "+1/+1", "amount": 2 },
                { "counter": "reach", "amount": 1 }
            ]
        });
        let (rec_t, prog_t) =
            make_ctx_data("activate", "graveyard", None, vec![target_batch.clone()]);
        let base_t = LoweringContext::new(&rec_t, &prog_t, 6);
        let ctx_t = base_t
            .for_ability(&prog_t.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&target_batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Reach
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Self batch on battlefield activation (Captain Marvel shape).
        let self_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$source.zone_object",
            "placements": [
                { "counter": "+1/+1", "amount": 1 },
                { "counter": "indestructible", "amount": 1 }
            ]
        });
        let (rec_s, prog_s) =
            make_ctx_data("activate", "battlefield", None, vec![self_batch.clone()]);
        let base_s = LoweringContext::new(&rec_s, &prog_s, 6);
        let ctx_s = base_s
            .for_ability(&prog_s.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert_eq!(
            lower_place_counter_batch(&ctx_s, as_map(&self_batch), &[], &mut derivs).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Indestructible
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Paired source+target counter batch (Arwen, Mortal Queen shape).
        let arwen_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "paired_source_card": "$source.zone_object",
            "source_target_counter_batch_version": 1,
            "placements": [
                { "counter": "+1/+1", "amount": 1 },
                { "counter": "lifelink", "amount": 1 }
            ]
        });
        assert_eq!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&arwen_batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 1,
                    },
                    Operation::AddSourceCounters {
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Paired batch fails closed when version != 1 or target slot missing.
        let mut bad_arwen = arwen_batch.clone();
        bad_arwen["source_target_counter_batch_version"] = json!(2);
        assert!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&bad_arwen),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        assert!(lower_place_counter_batch(&ctx_s, as_map(&arwen_batch), &[], &mut derivs).is_err());

        // Graveyard exile-cost batch (Scavenged Brawler shape).
        let brawler_batch = json!({
            "op": "place_counter_batch",
            "source": "$source",
            "card": "$target.0",
            "graveyard_exile_cost_counter_batch_version": 1,
            "placements": [
                { "counter": "+1/+1", "amount": 4 },
                { "counter": "flying", "amount": 1 },
                { "counter": "vigilance", "amount": 1 },
                { "counter": "trample", "amount": 1 },
                { "counter": "lifelink", "amount": 1 }
            ]
        });
        assert_eq!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&brawler_batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::PlusOnePlusOne,
                        count: 4,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Flying
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Vigilance
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Trample
                        ),
                        count: 1,
                    },
                    Operation::AddCounters {
                        target: 0,
                        kind: CounterKind::Keyword(
                            crate::game::artifacts::instruction::CounterKeyword::Lifelink
                        ),
                        count: 1,
                    },
                ],
            }
        );

        // Adjacent rejects for graveyard_exile_cost_counter_batch_version.
        let mut bad_brawler_ver = brawler_batch.clone();
        bad_brawler_ver["graveyard_exile_cost_counter_batch_version"] = json!(2);
        assert!(
            lower_place_counter_batch(
                &ctx_t,
                as_map(&bad_brawler_ver),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        // Wrong active_zone (battlefield instead of graveyard).
        assert!(
            lower_place_counter_batch(
                &ctx_s,
                as_map(&brawler_batch),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
        // Self card instead of $target.0.
        let mut bad_brawler_self = brawler_batch.clone();
        bad_brawler_self["card"] = json!("$source.zone_object");
        assert!(
            lower_place_counter_batch(&ctx_t, as_map(&bad_brawler_self), &[], &mut derivs)
                .is_err()
        );
        // Missing target slot.
        assert!(
            lower_place_counter_batch(&ctx_t, as_map(&brawler_batch), &[], &mut derivs).is_err()
        );

        // Specialized extensions fail closed.
        let ozolith = json!({
            "op": "place_counter_batch",
            "card": "$source",
            "departure_counter_copy_snapshot": "$context.departure_counter_copy_snapshot"
        });
        assert!(lower_place_counter_batch(&ctx_s, as_map(&ozolith), &[], &mut derivs).is_err());
    }

    #[test]
    fn place_counters_on_targets_accepts_exact_one_and_rejects_up_to_or_multi() {
        let one_exact = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": 2,
            "maximum_targets": 1,
            "schema_version": 2
        });
        let exact_schema = Some(json!({ "categories": ["permanent"], "count": 1, "types_any": ["creature"], "zones": ["battlefield"] }));
        let (rec_ok, prog_ok) =
            make_ctx_data("resolve", "stack", exact_schema, vec![one_exact.clone()]);
        let base_ok = LoweringContext::new(&rec_ok, &prog_ok, 6);
        let ctx_ok = base_ok
            .for_ability(&prog_ok.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        assert_eq!(
            lower_place_counters_on_targets(
                &ctx_ok,
                as_map(&one_exact),
                &[TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    }
                }],
                &mut derivs
            )
            .unwrap(),
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 2,
            }
        );

        // up_to: 1 must fail closed (cannot fake optional targeting as mandatory).
        let up_to_schema = Some(json!({ "categories": ["permanent"], "up_to": 1, "types_any": ["creature"], "zones": ["battlefield"] }));
        let (rec_up, prog_up) =
            make_ctx_data("resolve", "stack", up_to_schema, vec![one_exact.clone()]);
        let base_up = LoweringContext::new(&rec_up, &prog_up, 6);
        let ctx_up = base_up
            .for_ability(&prog_up.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_place_counters_on_targets(
                &ctx_up,
                as_map(&one_exact),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );

        // maximum_targets: 2 must fail closed.
        let mut two = one_exact.clone();
        two["maximum_targets"] = json!(2);
        assert!(
            lower_place_counters_on_targets(
                &ctx_ok,
                as_map(&two),
                &[TargetRequirement::Creature],
                &mut derivs
            )
            .is_err()
        );
    }

    #[test]
    fn place_counters_on_targets_fails_closed_for_target_counter_allocation_cards() {
        let mut derivs = Vec::new();
        let alloc_three = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "announced_three_counter_target_allocation", "schema_version": 1 },
            "maximum_targets": 3,
            "schema_version": 2
        });
        let alloc_three_schema = Some(json!({
            "groups": [{
                "categories": ["permanent"],
                "controller_relation": "you",
                "max": 3,
                "min": 1,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            }],
            "target_counter_allocation": { "schema_version": 1, "total": 3 }
        }));
        // Ajani (activate/battlefield), Armament Dragon & Jade Seedstones (permanent.enter.self),
        // Revival of the Ancestors (saga.chapter.2).
        for (event, zone) in [
            ("activate", "battlefield"),
            ("permanent.enter.self", "battlefield"),
            ("saga.chapter.2", "battlefield"),
        ] {
            let (rec, prog) = make_ctx_data(
                event,
                zone,
                alloc_three_schema.clone(),
                vec![alloc_three.clone()],
            );
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
            let err = lower_place_counters_on_targets(
                &ctx,
                as_map(&alloc_three),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap_err();
            assert!(
                err.message.contains("DistributeCounters"),
                "event={event} got: {}",
                err.message
            );
        }

        // Lathiel, the Bounteous Dawn (step.begin/battlefield, life_gained_counter_shares, up_to: true).
        let lathiel = json!({
            "op": "place_counters_on_targets",
            "source": "$source",
            "cards": "$targets",
            "counter": "+1/+1",
            "amount": { "kind": "life_gained_counter_shares", "schema_version": 1 },
            "maximum_targets": 0,
            "schema_version": 2
        });
        let lathiel_schema = Some(json!({
            "groups": [{
                "categories": ["permanent"],
                "exclude_source_incarnation": true,
                "max": 0,
                "min": 0,
                "types_any": ["creature"],
                "zones": ["battlefield"]
            }],
            "target_counter_allocation": { "schema_version": 3, "total": null, "up_to": true }
        }));
        let (rec_l, prog_l) =
            make_ctx_data("step.begin", "battlefield", lathiel_schema, vec![lathiel.clone()]);
        let base_l = LoweringContext::new(&rec_l, &prog_l, 6);
        let ctx_l = base_l
            .for_ability(&prog_l.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_l = lower_place_counters_on_targets(
            &ctx_l,
            as_map(&lathiel),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap_err();
        assert!(
            err_l.message.contains("LifeGainedThisTurn"),
            "got: {}",
            err_l.message
        );
    }

    #[test]
    fn fail_closed_handlers_report_exact_artifact_additions() {
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        let mut derivs = Vec::new();

        let rem = json!({ "op": "remove_counters", "card": "$source.zone_object", "counter": "-1/-1", "amount": 1, "source": "$source" });
        assert!(lower_remove_counters(&ctx, as_map(&rem), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("RemoveCounters"));

        let mov = json!({ "op": "move_fixed_counter", "form": "source_one_to_creature", "from_ref": "$source", "to_ref": "$target.0", "player": "$controller", "schema_version": 7 });
        assert!(lower_move_counters(&ctx, as_map(&mov), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("MoveCounters"));

        let dbl = json!({ "op": "double_counters_on_targets", "cards": "$targets", "maximum_targets": 1, "schema_version": 1, "source": "$source" });
        assert!(lower_double_counters(&ctx, as_map(&dbl), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("DoubleCountersOnTargets"));

        let sup = json!({ "op": "support", "amount": 2 });
        assert!(lower_support(&ctx, as_map(&sup), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("AddCountersToTargets"));
    }

    #[test]
    fn amass_lowers_fixed_and_rejects_invalid_forms() {
        let (rec, prog) = make_ctx_data("resolve", "stack", None, vec![]);
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        for (subtype, n) in [("Orc", 2), ("Zombie", 1), ("Goblin", 3)] {
            let ir = json!({ "op": "amass", "subtype": subtype, "amount": n });
            assert_eq!(
                lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).unwrap(),
                Operation::Amass {
                    amount: AmountExpr::Fixed(n),
                    subtype: subtype.to_string(),
                }
            );
        }

        // v5 rejection
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let orc = json!({ "op": "amass", "subtype": "Orc", "amount": 2 });
        assert!(lower_amass(&ctx_v5, as_map(&orc), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("schema version 6+"));

        // Invalid subtypes
        for bad_subtype in [json!(""), json!(" Orc "), json!(1)] {
            let ir = json!({ "op": "amass", "subtype": bad_subtype, "amount": 1 });
            assert!(lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).is_err());
        }

        // Invalid fixed amounts
        for bad_amount in [json!(0), json!(-1), json!(1.5), json!("two")] {
            let ir = json!({ "op": "amass", "subtype": "Orc", "amount": bad_amount });
            assert!(lower_amass(&ctx_v6, as_map(&ir), &[], &mut derivs).is_err());
        }

        // cast_amass_version (Saruman, the White Hand) fails closed
        let saruman = json!({
            "op": "amass",
            "subtype": "Orc",
            "amount": 2,
            "cast_amass_version": 1
        });
        assert!(lower_amass(&ctx_v6, as_map(&saruman), &[], &mut derivs)
            .unwrap_err()
            .message
            .contains("cast_amass_version"));

        // Unexpected key fails closed
        let extra = json!({ "op": "amass", "subtype": "Orc", "amount": 1, "extra": true });
        assert!(lower_amass(&ctx_v6, as_map(&extra), &[], &mut derivs).is_err());

        // Dynamic AmountExpr forms verified across the 5 non-Saruman dynamic corpus cards:
        // 1. scalar_effect_amount (source_characteristic v1, Rhovanion Rampager)
        let rampager = json!({
            "op": "amass",
            "subtype": "Goblin",
            "amount": {
                "binding_id": "front:front:n2:scalar:x:ce80c5b87d6b69b35ec589c8",
                "characteristic": "power",
                "coefficient": 1,
                "history_fact": null,
                "kind": "scalar_effect_amount",
                "origin": "source_characteristic",
                "schema_version": 1
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&rampager), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::SourceStat { .. },
                subtype
            } if subtype == "Goblin"
        ));

        // 2. cast_x_effect_amount (v1, Barad-dûr / Assault on Osgiliath)
        let cast_x = json!({
            "op": "amass",
            "subtype": "Orc",
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&cast_x), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::Captured(
                    crate::game::artifacts::quantity::BoundAmountRef::AnnouncedX
                ),
                subtype
            } if subtype == "Orc"
        ));

        // 3. public_query_effect_amount (v2, Invade the City / Commence the Endgame)
        let invade = json!({
            "op": "amass",
            "subtype": "Zombie",
            "amount": {
                "binding_id": "front:front:n1:x:b2955666a4dbb7bfd2acc58b",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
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
                        "types_any": ["instant", "sorcery"],
                        "zones": ["graveyard"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            }
        });
        assert!(matches!(
            lower_amass(&ctx_v6, as_map(&invade), &[], &mut derivs).unwrap(),
            Operation::Amass {
                amount: AmountExpr::PublicQuery { .. },
                subtype
            } if subtype == "Zombie"
        ));
    }
}
