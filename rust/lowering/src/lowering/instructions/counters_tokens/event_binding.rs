//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile submodule for schema-v6 `place_counters` event-object,
//! target-group, and missing-frame source/target bindings.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_counter_event_obj;
//!    ```
//!
//! 2. Hook site in `rust/rules-runtime/src/game/lowering/instructions.rs`
//!    (`lower_place_counters`, after `lower_place_counters_base` and
//!    `w7_inst_counters::lower_place_counters_w8` return `Err`):
//!    ```ignore
//!    if ctx.schema_version >= 6 {
//!        if let Some(ab) = ctx.current_ability {
//!            let outcome = crate::lowering::w8_counter_event_obj::lower_counter_event_obj(
//!                map,
//!                ab.event.as_str(),
//!                ab.active_zone.as_str(),
//!                ctx.schema_version,
//!            )?;
//!            match outcome {
//!                crate::lowering::w8_counter_event_obj::CounterPlacementLoweringOutcome::Direct(op) => {
//!                    return Ok(op);
//!                }
//!                crate::lowering::w8_counter_event_obj::CounterPlacementLoweringOutcome::NeedsRuntimeVariant(spec) => {
//!                    // Wire `spec` into the new additive `Operation` variant once added to
//!                    // `_np_rules_native::game::artifacts::instruction::Operation`.
//!                    let _ = spec;
//!                }
//!            }
//!        }
//!    }
//!    ```
//!
//! 3. Mined corpus breakdown from `np_project_v6_wave7_final/results.jsonl` +
//!    `corpus_enriched_jsonl` (exact reason:
//!    `place_counters lacks an admitted source/target binding or event frame`):
//!    - 67 cards total (66 commander-legal; 1 non-commander: *Where We're Going...*)
//!    - 72 `place_counters` instructions, all with exact keys
//!      `["op", "card", "counter", "amount", "source"]`, `source == "$source"`,
//!      and strictly positive integer `amount`:
//!      * `$event.counter_object` (26 ops):
//!        - `creature.attacks` / `battlefield` (14, e.g. *Black Panther, Claws of Bast*,
//!          *Gleam of Battle*, *Miriam, Herd Whisperer*, *Pip-Boy 3000*)
//!        - `damage.dealt` / `battlefield` (8, e.g. *Rakish Heir*, *Shaman of the Great Hunt*,
//!          *White Widow, Yelena Belova*, *Duchess, Wayward Tavernkeep*)
//!        - `permanent.turned_face_up` / `battlefield` (2: *Salt Road Ambushers*, *Growing Dread*)
//!        - `permanent.untap` / `battlefield` (1: *Pheres-Band Tromper*)
//!        - `damage.received` / `battlefield` (1: *Rite of Passage*)
//!      * `$event.entry_object` (8 ops):
//!        - `creature.enter` / `battlefield` (7, e.g. *Juniper Order Ranger*,
//!          *Good-Fortune Unicorn*, *Olivia, Mobilized for War*, *Serra Redeemer*,
//!          *The Great Henge*, *Durable Handicraft*, *Surrak and Goreclaw*)
//!        - `permanent.enter` / `battlefield` (1: *Securitron Squadron*)
//!      * `$event.damaged_permanent` (1 op):
//!        - `damage.dealt` / `battlefield` (1: *Obelisk Spider*, `-1/-1`)
//!      * `$target_group.<group>.<index>` (4 ops, 2 cards):
//!        - `card.second_draw` / `battlefield` (2: *Jean-Luc Picard, Luminary*,
//!          `$target_group.target_0.0` `+1/+1` x1 and `$target_group.target_1.0` `charge` x2)
//!        - `resolve` / `stack` (2: *Common Bond*,
//!          `$target_group.clause_0.0` `+1/+1` x1 and `$target_group.clause_1.0` `+1/+1` x1)
//!      * `$source.zone_object` (25 ops):
//!        - `permanent.graveyard` / `battlefield` (12)
//!        - `activate` / `battlefield` (7)
//!        - `permanent.tap` / `battlefield` (2)
//!        - `counter.put` / `battlefield` (2)
//!        - `creature.enter` / `battlefield` (1: *Juniper Order Ranger* second op)
//!        - `spell.cast` / `battlefield` (1)
//!      * `$target.0` (12 ops in Phase 2):
//!        - `resolve` / `stack` (3)
//!        - `permanent.enter.self` / `battlefield` (2)
//!        - `permanent.enter` / `battlefield` (1)
//!        - `activate` / `battlefield` (1)
//!        - `activate` / `graveyard` (4: *Daring Fiendbonder*, *Alchemist's Assistant*,
//!          *Cryotheory Adept*, *Constrictor Sage*)
//!        - `land.enter` / `battlefield` (1)
//!    - Related findings outside `place_counters` (noted for follow-up, not lowered here):
//!      * `offer_optional_counter_placement` inner `card` `$event.counter_object` (1)
//!      * `offer_optional_counter_placement` inner `card` `$event.entry_object` (1)
//!
//! 4. Minimal additive runtime `Operation` variant needed to execute non-direct specs:
//!    - `Operation::AddEventBoundCounters { binding: CounterObjectBinding, kind: CounterKind, count: u32 }`
//!      (or split into event-object vs target-group variants in `artifacts/instruction.rs`).
//!
//! Zero card-name dispatch, zero silent fallbacks, zero modifications to existing files.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{LoweringError, LoweringResult, exact_str, exact_u32};
use crate::lowering::quantities::lower_counter_kind;
use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation};

/// Exact required keys for every `place_counters` instruction in this wave.
const PLACE_COUNTERS_KEYS: &[&str] = &["op", "card", "counter", "amount", "source"];

/// Binding names admitted by this module.
pub(crate) const SOURCE_BINDING: &str = "$source";
pub(crate) const SOURCE_ZONE_OBJECT_BINDING: &str = "$source.zone_object";
pub(crate) const EVENT_COUNTER_OBJECT_BINDING: &str = "$event.counter_object";
pub(crate) const EVENT_ENTRY_OBJECT_BINDING: &str = "$event.entry_object";
pub(crate) const EVENT_DAMAGED_PERMANENT_BINDING: &str = "$event.damaged_permanent";
pub(crate) const TARGET_ZERO_BINDING: &str = "$target.0";

/// Exact `$source` binding required on all mined `place_counters` instructions.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CounterPlacementSource {
    Source,
}

/// Target group namespace inside `$target_group.<group>.<index>`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetGroupKind {
    Target(u8),
    Clause(u8),
}

/// Typed representation of the `card` operand on `place_counters`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CounterObjectBinding {
    /// `"$source.zone_object"` or `"$source"` (lowers directly to `Operation::AddSourceCounters`).
    SourceZoneObject,
    /// `"$event.counter_object"` (trigger event's designated counter recipient object).
    EventCounterObject,
    /// `"$event.entry_object"` (entering permanent/creature object from the trigger event).
    EventEntryObject,
    /// `"$event.damaged_permanent"` (permanent that received damage in the trigger event).
    EventDamagedPermanent,
    /// `"$target.0"` (lowers directly to `Operation::AddCounters { target: 0, .. }`).
    TargetIndex { index: u8 },
    /// `"$target_group.<target|clause>_<group>.<index>"` (multi-group target binding).
    TargetGroup { group: TargetGroupKind, index: u8 },
}

/// Admitted `(event, active_zone)` frames observed for this wave.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum CounterEventFrame {
    CreatureAttacks,
    DamageDealt,
    DamageReceived,
    PermanentTurnedFaceUp,
    PermanentUntap,
    PermanentTap,
    PermanentConnives,
    PermanentTransforms,
    ObjectBecameTarget,
    CreatureEnter,
    PermanentEnter,
    PermanentEnterSelf,
    PermanentGraveyard,
    LandEnter,
    LandPlayed,
    CounterPut,
    SpellCast,
    CardSecondDraw,
    TokenCreated,
    TokensCreated,
    Activate,
    ActivateGraveyard,
    Resolve,
}

impl CounterEventFrame {
    /// Canonical `(event, active_zone)` pair as emitted by the IR corpus.
    pub(crate) const fn as_event_zone(self) -> (&'static str, &'static str) {
        match self {
            Self::CreatureAttacks => ("creature.attacks", "battlefield"),
            Self::DamageDealt => ("damage.dealt", "battlefield"),
            Self::DamageReceived => ("damage.received", "battlefield"),
            Self::PermanentTurnedFaceUp => ("permanent.turned_face_up", "battlefield"),
            Self::PermanentUntap => ("permanent.untap", "battlefield"),
            Self::PermanentTap => ("permanent.tap", "battlefield"),
            Self::PermanentConnives => ("permanent.connives", "battlefield"),
            Self::PermanentTransforms => ("permanent.transforms", "battlefield"),
            Self::ObjectBecameTarget => ("object.became_target", "battlefield"),
            Self::CreatureEnter => ("creature.enter", "battlefield"),
            Self::PermanentEnter => ("permanent.enter", "battlefield"),
            Self::PermanentEnterSelf => ("permanent.enter.self", "battlefield"),
            Self::PermanentGraveyard => ("permanent.graveyard", "battlefield"),
            Self::LandEnter => ("land.enter", "battlefield"),
            Self::LandPlayed => ("land.played", "battlefield"),
            Self::CounterPut => ("counter.put", "battlefield"),
            Self::SpellCast => ("spell.cast", "battlefield"),
            Self::CardSecondDraw => ("card.second_draw", "battlefield"),
            Self::TokenCreated => ("token.created", "battlefield"),
            Self::TokensCreated => ("tokens.created", "battlefield"),
            Self::Activate => ("activate", "battlefield"),
            Self::ActivateGraveyard => ("activate", "graveyard"),
            Self::Resolve => ("resolve", "stack"),
        }
    }
}

/// Strictly validated `place_counters` specification.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub(crate) struct CounterPlacementSpec {
    pub(crate) binding: CounterObjectBinding,
    pub(crate) event_frame: CounterEventFrame,
    pub(crate) source: CounterPlacementSource,
    pub(crate) counter: CounterKind,
    pub(crate) amount: u32,
}

/// Outcome of lowering a `place_counters` instruction through this submodule.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum CounterPlacementLoweringOutcome {
    /// Directly representable with existing `Operation::AddSourceCounters` / `Operation::AddCounters`.
    Direct(Operation),
    /// Strictly validated spec awaiting a dedicated event-object / target-group `Operation` variant.
    NeedsRuntimeVariant(CounterPlacementSpec),
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema version 6+ (got {schema_version})"
        )));
    }
    Ok(())
}

fn has_exact_keys_map(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn parse_canonical_u8(raw: &str, label: &str) -> LoweringResult<u8> {
    if raw.is_empty() || !raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err(LoweringError::native(format!(
            "invalid {label} `{raw}`: expected non-negative ASCII digits"
        )));
    }
    if raw.len() > 1 && raw.starts_with('0') {
        return Err(LoweringError::native(format!(
            "invalid {label} `{raw}`: leading zeros are not allowed"
        )));
    }
    raw.parse::<u8>()
        .map_err(|_| LoweringError::native(format!("invalid {label} `{raw}`: out of u8 range")))
}

/// Strictly parse a `place_counters` `card` binding string.
pub(crate) fn parse_counter_object_binding(raw: &str) -> LoweringResult<CounterObjectBinding> {
    match raw {
        SOURCE_ZONE_OBJECT_BINDING | SOURCE_BINDING => Ok(CounterObjectBinding::SourceZoneObject),
        EVENT_COUNTER_OBJECT_BINDING => Ok(CounterObjectBinding::EventCounterObject),
        EVENT_ENTRY_OBJECT_BINDING => Ok(CounterObjectBinding::EventEntryObject),
        EVENT_DAMAGED_PERMANENT_BINDING => Ok(CounterObjectBinding::EventDamagedPermanent),
        TARGET_ZERO_BINDING => Ok(CounterObjectBinding::TargetIndex { index: 0 }),
        other => {
            if let Some(rest) = other.strip_prefix("$target_group.") {
                let (group_raw, index_raw) = rest.split_once('.').ok_or_else(|| {
                    LoweringError::native(format!(
                        "malformed `$target_group` binding `{other}`: expected `$target_group.<group>.<index>`"
                    ))
                })?;
                if index_raw.contains('.') {
                    return Err(LoweringError::native(format!(
                        "malformed `$target_group` binding `{other}`: unexpected extra segment"
                    )));
                }
                let index = parse_canonical_u8(index_raw, "target_group index")?;
                let group = if let Some(n) = group_raw.strip_prefix("target_") {
                    TargetGroupKind::Target(parse_canonical_u8(n, "target group number")?)
                } else if let Some(n) = group_raw.strip_prefix("clause_") {
                    TargetGroupKind::Clause(parse_canonical_u8(n, "clause group number")?)
                } else {
                    return Err(LoweringError::native(format!(
                        "unsupported `$target_group` namespace `{group_raw}` in `{other}`"
                    )));
                };
                Ok(CounterObjectBinding::TargetGroup { group, index })
            } else {
                Err(LoweringError::native(format!(
                    "unsupported `place_counters` card binding `{other}`"
                )))
            }
        }
    }
}

/// Strictly match an `(event, active_zone)` pair against the admitted Wave 8E frames.
pub(crate) fn parse_counter_event_frame(
    event: &str,
    active_zone: &str,
) -> LoweringResult<CounterEventFrame> {
    match (event, active_zone) {
        ("creature.attacks", "battlefield") => Ok(CounterEventFrame::CreatureAttacks),
        ("damage.dealt", "battlefield") => Ok(CounterEventFrame::DamageDealt),
        ("damage.received", "battlefield") => Ok(CounterEventFrame::DamageReceived),
        ("permanent.turned_face_up", "battlefield") => Ok(CounterEventFrame::PermanentTurnedFaceUp),
        ("permanent.untap", "battlefield") => Ok(CounterEventFrame::PermanentUntap),
        ("permanent.tap", "battlefield") => Ok(CounterEventFrame::PermanentTap),
        ("permanent.connives", "battlefield") => Ok(CounterEventFrame::PermanentConnives),
        ("permanent.transforms", "battlefield") => Ok(CounterEventFrame::PermanentTransforms),
        ("object.became_target", "battlefield") => Ok(CounterEventFrame::ObjectBecameTarget),
        ("creature.enter", "battlefield") => Ok(CounterEventFrame::CreatureEnter),
        ("permanent.enter", "battlefield") => Ok(CounterEventFrame::PermanentEnter),
        ("permanent.enter.self", "battlefield") => Ok(CounterEventFrame::PermanentEnterSelf),
        ("permanent.graveyard", "battlefield") => Ok(CounterEventFrame::PermanentGraveyard),
        ("land.enter", "battlefield") => Ok(CounterEventFrame::LandEnter),
        ("land.played", "battlefield") => Ok(CounterEventFrame::LandPlayed),
        ("counter.put", "battlefield") => Ok(CounterEventFrame::CounterPut),
        ("spell.cast", "battlefield") => Ok(CounterEventFrame::SpellCast),
        ("card.second_draw", "battlefield") => Ok(CounterEventFrame::CardSecondDraw),
        ("token.created", "battlefield") => Ok(CounterEventFrame::TokenCreated),
        ("tokens.created", "battlefield") => Ok(CounterEventFrame::TokensCreated),
        ("activate", "battlefield") => Ok(CounterEventFrame::Activate),
        ("activate", "graveyard") => Ok(CounterEventFrame::ActivateGraveyard),
        ("resolve", "stack") => Ok(CounterEventFrame::Resolve),
        _ => Err(LoweringError::native(format!(
            "unadmitted `place_counters` event frame `{event}:{active_zone}`"
        ))),
    }
}

/// Exact admission matrix pairing each binding family with its corpus-verified event frames.
pub(crate) const fn is_binding_admitted_for_frame(
    binding: CounterObjectBinding,
    frame: CounterEventFrame,
) -> bool {
    match binding {
        CounterObjectBinding::EventCounterObject => matches!(
            frame,
            CounterEventFrame::CreatureAttacks
                | CounterEventFrame::DamageDealt
                | CounterEventFrame::DamageReceived
                | CounterEventFrame::PermanentTurnedFaceUp
                | CounterEventFrame::PermanentUntap
                | CounterEventFrame::PermanentTap
                | CounterEventFrame::PermanentEnter
                | CounterEventFrame::PermanentConnives
                | CounterEventFrame::PermanentTransforms
                | CounterEventFrame::ObjectBecameTarget
        ),
        CounterObjectBinding::EventEntryObject => matches!(
            frame,
            CounterEventFrame::CreatureEnter | CounterEventFrame::PermanentEnter
        ),
        CounterObjectBinding::EventDamagedPermanent => {
            matches!(frame, CounterEventFrame::DamageDealt)
        }
        CounterObjectBinding::TargetGroup {
            group: TargetGroupKind::Target(_),
            index: 0,
        } => matches!(
            frame,
            CounterEventFrame::CardSecondDraw | CounterEventFrame::Resolve
        ),
        CounterObjectBinding::TargetGroup {
            group: TargetGroupKind::Clause(_),
            index: 0,
        } => matches!(
            frame,
            CounterEventFrame::Resolve | CounterEventFrame::Activate
        ),
        CounterObjectBinding::TargetGroup { .. } => false,
        CounterObjectBinding::SourceZoneObject => matches!(
            frame,
            CounterEventFrame::PermanentGraveyard
                | CounterEventFrame::Activate
                | CounterEventFrame::PermanentTap
                | CounterEventFrame::CounterPut
                | CounterEventFrame::CreatureEnter
                | CounterEventFrame::PermanentEnter
                | CounterEventFrame::SpellCast
                | CounterEventFrame::LandPlayed
                | CounterEventFrame::TokensCreated
        ),
        CounterObjectBinding::TargetIndex { index: 0 } => matches!(
            frame,
            CounterEventFrame::Resolve
                | CounterEventFrame::PermanentEnterSelf
                | CounterEventFrame::PermanentEnter
                | CounterEventFrame::Activate
                | CounterEventFrame::ActivateGraveyard
                | CounterEventFrame::LandEnter
                | CounterEventFrame::TokenCreated
        ),
        CounterObjectBinding::TargetIndex { .. } => false,
    }
}

/// Validate a constructed [`CounterPlacementSpec`] invariant-by-invariant.
pub(crate) fn validate_counter_placement_spec(spec: &CounterPlacementSpec) -> LoweringResult<()> {
    if spec.amount == 0 {
        return Err(LoweringError::native(
            "place_counters `amount` must be a positive integer (>= 1)",
        ));
    }
    if !is_binding_admitted_for_frame(spec.binding, spec.event_frame) {
        let (event, zone) = spec.event_frame.as_event_zone();
        return Err(LoweringError::native(format!(
            "place_counters binding {:?} is not admitted for event frame `{event}:{zone}`",
            spec.binding
        )));
    }
    Ok(())
}

/// Strictly parse and validate a `place_counters` instruction map under schema version 6+.
pub(crate) fn lower_counter_event_obj(
    map: &Map<String, Value>,
    event: &str,
    active_zone: &str,
    schema_version: u16,
) -> LoweringResult<CounterPlacementLoweringOutcome> {
    require_v6(schema_version, "place_counters event-object lowering")?;

    if !has_exact_keys_map(map, PLACE_COUNTERS_KEYS) {
        return Err(LoweringError::native(format!(
            "place_counters expects exact keys {:?}, got {:?}",
            PLACE_COUNTERS_KEYS,
            map.keys().collect::<Vec<_>>()
        )));
    }

    let op = exact_str(&map["op"], "place_counters.op")?;
    if op != "place_counters" {
        return Err(LoweringError::native(format!(
            "expected opcode `place_counters`, got `{op}`"
        )));
    }

    let source_raw = exact_str(&map["source"], "place_counters.source")?;
    if source_raw != SOURCE_BINDING {
        return Err(LoweringError::native(format!(
            "place_counters requires `source == \"$source\"`, got `{source_raw}`"
        )));
    }

    let amount = exact_u32(&map["amount"], "place_counters.amount")?;
    if amount == 0 {
        return Err(LoweringError::native(
            "place_counters `amount` must be a positive integer (>= 1)",
        ));
    }

    let counter_name = exact_str(&map["counter"], "place_counters.counter")?;
    let counter = lower_counter_kind(counter_name, schema_version)?;

    let card_raw = exact_str(&map["card"], "place_counters.card")?;
    let binding = parse_counter_object_binding(card_raw)?;
    let event_frame = parse_counter_event_frame(event, active_zone)?;

    let spec = CounterPlacementSpec {
        binding,
        event_frame,
        source: CounterPlacementSource::Source,
        counter,
        amount,
    };
    validate_counter_placement_spec(&spec)?;

    match binding {
        CounterObjectBinding::SourceZoneObject => Ok(CounterPlacementLoweringOutcome::Direct(
            Operation::AddSourceCounters {
                kind: counter,
                count: amount,
            },
        )),
        CounterObjectBinding::TargetIndex { index: 0 } => Ok(
            CounterPlacementLoweringOutcome::Direct(Operation::AddCounters {
                target: 0,
                kind: counter,
                count: amount,
            }),
        ),
        CounterObjectBinding::EventCounterObject
        | CounterObjectBinding::EventEntryObject
        | CounterObjectBinding::EventDamagedPermanent
        | CounterObjectBinding::TargetGroup { .. } => {
            Ok(CounterPlacementLoweringOutcome::NeedsRuntimeVariant(spec))
        }
        CounterObjectBinding::TargetIndex { .. } => Err(LoweringError::native(
            "place_counters only supports `$target.0` for direct target lowering",
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            other => panic!("expected JSON object, got {other}"),
        }
    }

    #[test]
    fn event_counter_object_and_entry_object_parse_v6() {
        // Black Panther, Claws of Bast: $event.counter_object on creature.attacks
        let black_panther = as_map(json!({
            "op": "place_counters",
            "card": "$event.counter_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        let out = lower_counter_event_obj(&black_panther, "creature.attacks", "battlefield", 6)
            .expect("black panther spec should parse");
        assert_eq!(
            out,
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                binding: CounterObjectBinding::EventCounterObject,
                event_frame: CounterEventFrame::CreatureAttacks,
                source: CounterPlacementSource::Source,
                counter: CounterKind::PlusOnePlusOne,
                amount: 1,
            })
        );

        // Juniper Order Ranger: $event.entry_object on creature.enter
        let juniper_entry = as_map(json!({
            "op": "place_counters",
            "card": "$event.entry_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        let out = lower_counter_event_obj(&juniper_entry, "creature.enter", "battlefield", 6)
            .expect("juniper entry spec should parse");
        assert_eq!(
            out,
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                binding: CounterObjectBinding::EventEntryObject,
                event_frame: CounterEventFrame::CreatureEnter,
                source: CounterPlacementSource::Source,
                counter: CounterKind::PlusOnePlusOne,
                amount: 1,
            })
        );

        // Securitron Squadron: $event.entry_object on permanent.enter
        let securitron = as_map(json!({
            "op": "place_counters",
            "card": "$event.entry_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        let out = lower_counter_event_obj(&securitron, "permanent.enter", "battlefield", 6)
            .expect("securitron spec should parse");
        assert_eq!(
            out,
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                binding: CounterObjectBinding::EventEntryObject,
                event_frame: CounterEventFrame::PermanentEnter,
                source: CounterPlacementSource::Source,
                counter: CounterKind::PlusOnePlusOne,
                amount: 1,
            })
        );
    }

    #[test]
    fn damaged_permanent_and_target_group_parse_v6() {
        // Obelisk Spider: $event.damaged_permanent (-1/-1) on damage.dealt
        let obelisk = as_map(json!({
            "op": "place_counters",
            "card": "$event.damaged_permanent",
            "counter": "-1/-1",
            "amount": 1,
            "source": "$source"
        }));
        let out = lower_counter_event_obj(&obelisk, "damage.dealt", "battlefield", 6)
            .expect("obelisk spider spec should parse");
        assert_eq!(
            out,
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                binding: CounterObjectBinding::EventDamagedPermanent,
                event_frame: CounterEventFrame::DamageDealt,
                source: CounterPlacementSource::Source,
                counter: CounterKind::MinusOneMinusOne,
                amount: 1,
            })
        );

        // Common Bond: $target_group.clause_0.0 / clause_1.0 on resolve/stack
        for (card, grp) in [
            ("$target_group.clause_0.0", TargetGroupKind::Clause(0)),
            ("$target_group.clause_1.0", TargetGroupKind::Clause(1)),
        ] {
            let common_bond = as_map(json!({
                "op": "place_counters",
                "card": card,
                "counter": "+1/+1",
                "amount": 1,
                "source": "$source"
            }));
            let out = lower_counter_event_obj(&common_bond, "resolve", "stack", 6)
                .expect("common bond clause should parse");
            assert_eq!(
                out,
                CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                    binding: CounterObjectBinding::TargetGroup {
                        group: grp,
                        index: 0,
                    },
                    event_frame: CounterEventFrame::Resolve,
                    source: CounterPlacementSource::Source,
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 1,
                })
            );
        }

        // Jean-Luc Picard, Luminary: $target_group.target_1.0 (charge x2) on card.second_draw
        let picard = as_map(json!({
            "op": "place_counters",
            "card": "$target_group.target_1.0",
            "counter": "charge",
            "amount": 2,
            "source": "$source"
        }));
        let out = lower_counter_event_obj(&picard, "card.second_draw", "battlefield", 6)
            .expect("picard target group should parse");
        assert_eq!(
            out,
            CounterPlacementLoweringOutcome::NeedsRuntimeVariant(CounterPlacementSpec {
                binding: CounterObjectBinding::TargetGroup {
                    group: TargetGroupKind::Target(1),
                    index: 0,
                },
                event_frame: CounterEventFrame::CardSecondDraw,
                source: CounterPlacementSource::Source,
                counter: CounterKind::Charge,
                amount: 2,
            })
        );
    }

    #[test]
    fn source_and_target_bindings_lower_directly() {
        // Juniper Order Ranger second op: $source.zone_object on creature.enter
        let src = as_map(json!({
            "op": "place_counters",
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        assert_eq!(
            lower_counter_event_obj(&src, "creature.enter", "battlefield", 6)
                .expect("source binding should lower directly"),
            CounterPlacementLoweringOutcome::Direct(Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            })
        );

        // $target.0 on permanent.enter.self
        let tgt = as_map(json!({
            "op": "place_counters",
            "card": "$target.0",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        assert_eq!(
            lower_counter_event_obj(&tgt, "permanent.enter.self", "battlefield", 6)
                .expect("target binding should lower directly"),
            CounterPlacementLoweringOutcome::Direct(Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            })
        );
    }

    #[test]
    fn graveyard_activated_target_lowers_directly_and_rejects_non_target_bindings() {
        use _np_rules_native::game::artifacts::instruction::CounterKeyword;

        for (counter_name, expected_kind) in [
            (
                "indestructible",
                CounterKind::Keyword(CounterKeyword::Indestructible),
            ),
            ("lifelink", CounterKind::Keyword(CounterKeyword::Lifelink)),
            ("stun", CounterKind::Stun),
        ] {
            let map = as_map(json!({
                "op": "place_counters",
                "card": "$target.0",
                "counter": counter_name,
                "amount": 1,
                "source": "$source"
            }));
            assert_eq!(
                lower_counter_event_obj(&map, "activate", "graveyard", 6)
                    .expect("activate:graveyard $target.0 should lower directly"),
                CounterPlacementLoweringOutcome::Direct(Operation::AddCounters {
                    target: 0,
                    kind: expected_kind,
                    count: 1,
                })
            );
        }

        // Non-target bindings fail closed on activate:graveyard.
        for bad_card in ["$source.zone_object", "$event.counter_object", "$event.entry_object"] {
            let map = as_map(json!({
                "op": "place_counters",
                "card": bad_card,
                "counter": "stun",
                "amount": 1,
                "source": "$source"
            }));
            assert!(lower_counter_event_obj(&map, "activate", "graveyard", 6).is_err());
        }
    }

    #[test]
    fn schema_version_below_v6_is_rejected() {
        let map = as_map(json!({
            "op": "place_counters",
            "card": "$event.counter_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        for sv in [0_u16, 1, 5] {
            assert!(
                lower_counter_event_obj(&map, "creature.attacks", "battlefield", sv).is_err(),
                "schema_version={sv} must be rejected"
            );
        }
    }

    #[test]
    fn malformed_bindings_amounts_and_mismatched_frames_fail_closed() {
        // Extra key
        let extra = as_map(json!({
            "op": "place_counters",
            "card": "$event.counter_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source",
            "extra": true
        }));
        assert!(lower_counter_event_obj(&extra, "creature.attacks", "battlefield", 6).is_err());

        // Wrong source binding
        let bad_src = as_map(json!({
            "op": "place_counters",
            "card": "$event.counter_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$target.0"
        }));
        assert!(lower_counter_event_obj(&bad_src, "creature.attacks", "battlefield", 6).is_err());

        // Zero, negative, and boolean amount
        for bad_amt in [json!(0), json!(-1), json!(true)] {
            let map = as_map(json!({
                "op": "place_counters",
                "card": "$event.counter_object",
                "counter": "+1/+1",
                "amount": bad_amt,
                "source": "$source"
            }));
            assert!(lower_counter_event_obj(&map, "creature.attacks", "battlefield", 6).is_err());
        }

        // Unknown $event.* and malformed $target_group.*
        for bad_card in [
            "$event.unknown_object",
            "$target_group.target_0",
            "$target_group.other_0.0",
            "$target_group.clause_00.0",
            "$target_group.clause_0.0.1",
        ] {
            assert!(
                parse_counter_object_binding(bad_card).is_err(),
                "card={bad_card}"
            );
        }

        // Mismatched (binding, frame) pairs
        let entry_on_attacks = as_map(json!({
            "op": "place_counters",
            "card": "$event.entry_object",
            "counter": "+1/+1",
            "amount": 1,
            "source": "$source"
        }));
        assert!(
            lower_counter_event_obj(&entry_on_attacks, "creature.attacks", "battlefield", 6)
                .is_err()
        );

        let damaged_on_enter = as_map(json!({
            "op": "place_counters",
            "card": "$event.damaged_permanent",
            "counter": "-1/-1",
            "amount": 1,
            "source": "$source"
        }));
        assert!(
            lower_counter_event_obj(&damaged_on_enter, "creature.enter", "battlefield", 6).is_err()
        );

        // validate_counter_placement_spec rejects zero amount directly
        assert!(
            validate_counter_placement_spec(&CounterPlacementSpec {
                binding: CounterObjectBinding::EventCounterObject,
                event_frame: CounterEventFrame::CreatureAttacks,
                source: CounterPlacementSource::Source,
                counter: CounterKind::PlusOnePlusOne,
                amount: 0,
            })
            .is_err()
        );
    }
}

#[cfg(test)]
mod land_play_tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn committed_land_play_places_counters_only_on_the_bound_source() {
        let mut effect = json!({
            "amount": 1,
            "card": "$source.zone_object",
            "counter": "+1/+1",
            "op": "place_counters",
            "source": "$source"
        });
        let node = effect.as_object().unwrap();
        assert!(matches!(
            lower_counter_event_obj(node, "land.played", "battlefield", 6).unwrap(),
            CounterPlacementLoweringOutcome::Direct(Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            })
        ));
        assert!(lower_counter_event_obj(node, "land.played", "graveyard", 6).is_err());
        effect["card"] = json!("$event.counter_object");
        assert!(lower_counter_event_obj(
            effect.as_object().unwrap(),
            "land.played",
            "battlefield",
            6
        ).is_err());
    }
}
