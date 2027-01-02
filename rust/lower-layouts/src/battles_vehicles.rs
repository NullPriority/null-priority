//! Closed V6 lowering helpers for `Battle — Siege` (CR 310) and `Artifact — Vehicle`
//! (CR 301.7b/c, CR 702.122).
//!
//! ## Scope & existing runtime alignment
//! - **Battles (`Battle — Siege`):**
//!   - Joins missing multi-face front `defense` and `mana_cost` fields from `CardRecord.faces`
//!     when `CardProgram.faces` omits them (Wave 2 Gap B1).
//!   - Parses printed defense integers into canonical
//!     `EntryRule::IntrinsicCounter { counter: CounterKind::Defense, amount, required_type: Some(IntrinsicCounterType::Battle) }`
//!     (CR 310.4b).
//!   - Lowers canonical CR 310.11a Siege entry mode choice into existing
//!     `EntryRule::ChooseSiegeMode` and CR 310.11b last-defense trigger timing into existing
//!     `TriggerEvent::CounterRemoved { kind: Some(CounterKind::Defense), predicate: None, last_only: true }`.
//!   - Validates closed CR 310.11b Siege defeat trigger envelopes (last defense counter removed
//!     -> exile -> optional cast transformed back face without paying its mana cost).
//!     Actual native trigger emission remains fail-closed until `Operation` exposes an
//!     exile-and-may-cast-transformed-free variant and multi-face transform back faces are
//!     lowered (Gap B2).
//! - **Vehicles (`Artifact — Vehicle`):**
//!   - Full v6 combat-keyword allowlist matching the spec (`Flying`, `Vigilance`, `Menace`,
//!     `Trample`, `Reach`, `Haste`, `FirstStrike`, `DoubleStrike`, `Lifelink`, `Deathtouch`,
//!     `Defender`, `Skulk`, `Shadow`, `Horsemanship`, `Infect`, `Wither`, `Toxic`).
//!   - Strict printed P/T helper for schema-v6 `Artifact — Vehicle` (CR 301.7b) that rejects
//!     missing/half-present P/T, non-Vehicle noncreatures, and unlowered `*` CDA stats.
//!   - Crew threshold & ability header verification aligned with `lowering::activations`
//!     (`ability.activated.crew.v1`, CR 702.122).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
pub mod siege;
use std::collections::BTreeSet;

use serde_json::Value;

use np_lowering_input::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_i32, exact_str,
    exact_str_list, exact_u32, has_exact_keys,
};
use np_lowering_input::input::{AbilityIR, CardRecord, FaceIR};
use np_card_program::artifacts::entry::{EntryRule, IntrinsicCounterType};
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::{AbilityKind, CardType, Keyword, Operation, TriggerEvent};

/// Canonical handler id for Crew activated abilities (`lowering::activations`).
pub const CREW_HANDLER_ID: &str = "ability.activated.crew.v1";
/// Canonical capability for fixed-power Crew activation (`lowering::activations`).
pub const CREW_CAPABILITY: &str = "activation.crew.fixed_power";
/// Canonical handler id reserved for CR 310.11b Siege defeat trigger lowering.
pub const SIEGE_DEFEAT_HANDLER_ID: &str = "trigger.battle.siege-defeat.v1";
/// Canonical capability reserved for CR 310.11b Siege defeat exile-and-cast-transformed.
pub const SIEGE_DEFEAT_CAPABILITY: &str = "battle.siege.defeat_cast_transformed";
/// Canonical handler id for Station activated abilities (`Operation::Station` exists;
/// `ActivationCost` still lacks the `k: "station"` tap-another-creature cost).
pub const STATION_HANDLER_ID: &str = "ability.activated.station.v1";
/// Canonical handler id for Station threshold symbol grants (currently unrepresented in continuous effects).
pub const STATION_SYMBOLS_HANDLER_ID: &str = "continuous.characteristics.station-symbols.v1";
/// Canonical capability for Station counter producer abilities.
pub const STATION_CAPABILITY: &str = "counter.producer.station";

const SIEGE_DEFEAT_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "rule_id",
    "back_face_id",
    "optional_cast",
    "without_paying_mana_cost",
];

const ADD_TYPES_UNTIL_EOT_KEYS: &[&str] = &["op", "card", "types"];
const STATION_OP_KEYS: &[&str] = &["amount", "card", "op", "source"];
const STATION_SYMBOLS_HANDLER_KEYS: &[&str] = &["event", "handler_id", "schema_version", "symbols"];
const STATION_SYMBOL_ENTRY_KEYS: &[&str] =
    &["keywords", "minimum", "power", "semantic_keys", "toughness"];

// ---------------------------------------------------------------------------
// Battle — Siege (CR 310)
// ---------------------------------------------------------------------------

/// Resolved primary-face metadata after joining `program.faces` with `record.faces`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ResolvedPrimaryFaceMeta<'a> {
    pub face_id: &'a str,
    pub type_line: &'a str,
    pub mana_cost: Option<&'a str>,
    pub power: Option<&'a str>,
    pub toughness: Option<&'a str>,
    pub loyalty: Option<&'a str>,
    pub defense: Option<&'a str>,
}

/// True when the parsed card types include `CardType::Battle`.
pub fn is_battle_types(card_types: &[CardType]) -> bool {
    card_types.contains(&CardType::Battle)
}

/// True when the parsed types/subtypes denote a `Battle — Siege` (CR 310.11).
pub fn is_siege_battle(card_types: &[CardType], subtypes: &[String]) -> bool {
    is_battle_types(card_types) && subtypes.iter().any(|s| s.eq_ignore_ascii_case("siege"))
}

/// Resolve primary-face header fields for a multi-face card, falling back to the matching
/// printed face on `record.faces` whenever `program.faces` omits `defense`, `mana_cost`,
/// `loyalty`, `power`, or `toughness` (Wave 2 Gap B1).
pub fn join_primary_face_meta<'a>(
    record: &'a CardRecord,
    primary_program_face: &'a FaceIR,
) -> ResolvedPrimaryFaceMeta<'a> {
    let printed_face = record
        .faces
        .iter()
        .find(|face| {
            face.face_id.trim() == primary_program_face.face_id.trim()
                && face.name.trim() == primary_program_face.name.trim()
        })
        .or_else(|| {
            // `corpus_enriched_jsonl` printed faces omit `face_id` (deserialized as `""`) while
            // `program.faces` sets `face_id` to the face name (37/37 MF Battles, 20/20 MF Vehicles).
            record.faces.iter().find(|face| {
                face.face_id.trim().is_empty()
                    && !primary_program_face.name.trim().is_empty()
                    && face.name.trim() == primary_program_face.name.trim()
            })
        });

    let non_empty = |opt: Option<&'a str>| opt.map(str::trim).filter(|s| !s.is_empty());

    let mana_cost = non_empty(primary_program_face.mana_cost.as_deref())
        .or_else(|| printed_face.and_then(|f| non_empty(f.mana_cost.as_deref())));
    let power = non_empty(primary_program_face.power.as_deref())
        .or_else(|| printed_face.and_then(|f| non_empty(f.power.as_deref())));
    let toughness = non_empty(primary_program_face.toughness.as_deref())
        .or_else(|| printed_face.and_then(|f| non_empty(f.toughness.as_deref())));
    let loyalty = non_empty(primary_program_face.loyalty.as_deref())
        .or_else(|| printed_face.and_then(|f| non_empty(f.loyalty.as_deref())));
    let defense = non_empty(primary_program_face.defense.as_deref())
        .or_else(|| printed_face.and_then(|f| non_empty(f.defense.as_deref())));

    ResolvedPrimaryFaceMeta {
        face_id: primary_program_face.face_id.as_str(),
        type_line: primary_program_face.type_line.as_str(),
        mana_cost,
        power,
        toughness,
        loyalty,
        defense,
    }
}

/// Strictly parse a printed Battle defense value (positive integer, CR 310.4b).
pub fn parse_battle_defense(raw: &str) -> LoweringResult<u32> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || !trimmed.bytes().all(|b| b.is_ascii_digit()) {
        return Err(LoweringError::native(format!(
            "battle defense value must be a positive integer, got {raw:?}"
        )));
    }
    let value = trimmed.parse::<u32>().map_err(|_| {
        LoweringError::native(format!("battle defense value overflows u32: {raw:?}"))
    })?;
    if value == 0 || value > i32::MAX as u32 {
        return Err(LoweringError::native(format!(
            "battle defense value out of native range (1..={}): {value}",
            i32::MAX
        )));
    }
    Ok(value)
}

/// Build the canonical CR 310.4b Battle defense intrinsic entry rule.
///
/// Requires `schema_version >= 6` and `CardType::Battle`.
pub fn battle_defense_entry_rule(
    card_types: &[CardType],
    raw_defense: Option<&str>,
    schema_version: u16,
) -> LoweringResult<Option<AbilityKind>> {
    let is_battle = is_battle_types(card_types);
    match raw_defense.map(str::trim).filter(|s| !s.is_empty()) {
        None => Ok(None),
        Some(raw) => {
            if schema_version < 6 || !is_battle {
                return Err(LoweringError::native(
                    "defense value requires a schema-v6 battle card form",
                ));
            }
            let amount = parse_battle_defense(raw)?;
            Ok(Some(AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense,
                    amount,
                    required_type: Some(IntrinsicCounterType::Battle),
                },
            }))
        }
    }
}

/// Build the canonical CR 310.11a Siege protector-choice entry rule using the existing
/// `EntryRule::ChooseSiegeMode` artifact variant.
///
/// Returns `Ok(None)` for non-Siege cards and rejects schema versions below 6 for Siege Battles.
pub fn siege_entry_mode_rule(
    card_types: &[CardType],
    subtypes: &[String],
    schema_version: u16,
) -> LoweringResult<Option<AbilityKind>> {
    if !is_siege_battle(card_types, subtypes) {
        return Ok(None);
    }
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Siege entry mode choice requires schema-v6",
        ));
    }
    Ok(Some(AbilityKind::Entry {
        rule: EntryRule::ChooseSiegeMode,
    }))
}

/// Build the canonical CR 310.11b Siege defeat trigger timing using the existing
/// `TriggerEvent::CounterRemoved` artifact variant (`kind: Defense`, `last_only: true`).
///
/// Note: emitting the full Siege defeat trigger remains gated on an exile-and-may-cast-transformed
/// `Operation` variant and multi-face transform back-face lowering.
pub fn siege_defeat_trigger_event(
    card_types: &[CardType],
    subtypes: &[String],
    schema_version: u16,
) -> LoweringResult<TriggerEvent> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Siege defeat trigger requires schema-v6",
        ));
    }
    if !is_siege_battle(card_types, subtypes) {
        return Err(LoweringError::native(
            "Siege defeat trigger requires a Battle — Siege card",
        ));
    }
    Ok(TriggerEvent::CounterRemoved {
        kind: Some(CounterKind::Defense),
        predicate: None,
        last_only: true,
    })
}

/// Parsed, validated CR 310.11b Siege defeat trigger specification.
///
/// Trigger timing maps to `TriggerEvent::CounterRemoved { kind: Some(CounterKind::Defense),
/// predicate: None, last_only: true }`, while runtime lowering stays gated until `Operation`
/// gains an exile-and-may-cast-transformed-free variant and transform back faces are lowered.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SiegeDefeatTriggerSpec {
    pub back_face_id: String,
    pub optional_cast: bool,
    pub without_paying_mana_cost: bool,
}

/// Validate a CR 310.11b Siege defeat trigger envelope on a `Battle — Siege` card.
///
/// Checks:
/// 1. `schema_version >= 6` and card is `Battle — Siege`.
/// 2. `active_zone == "battlefield"`, `event == "battle.last_defense_removed"`, and
///    capability `battle.siege.defeat_cast_transformed` is declared.
/// 3. Exact handler descriptor keys and CR 310.11b invariants (`rule_id == "310.11b"`,
///    `optional_cast == true`, `without_paying_mana_cost == true`, non-empty `back_face_id`
///    matching a non-front face on `record.faces`).
pub fn validate_siege_defeat_trigger_spec(
    record: &CardRecord,
    card_types: &[CardType],
    subtypes: &[String],
    ability: &AbilityIR,
    schema_version: u16,
) -> LoweringResult<SiegeDefeatTriggerSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Siege defeat trigger requires schema-v6",
        ));
    }
    if !is_siege_battle(card_types, subtypes) {
        return Err(LoweringError::native(
            "Siege defeat trigger requires a Battle — Siege card",
        ));
    }
    if record.layout != "transform" {
        return Err(LoweringError::native(format!(
            "Siege defeat trigger requires layout \"transform\", got {:?}",
            record.layout
        )));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "Siege defeat trigger must be active on the battlefield",
        ));
    }
    if ability.event != "battle.last_defense_removed" {
        return Err(LoweringError::native(format!(
            "unsupported Siege defeat trigger event {:?}",
            ability.event
        )));
    }
    if !ability.has_capability(SIEGE_DEFEAT_CAPABILITY) {
        return Err(LoweringError::native(format!(
            "Siege defeat trigger requires capability {SIEGE_DEFEAT_CAPABILITY:?}"
        )));
    }
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(
            "Siege defeat trigger requires exactly one closed handler descriptor",
        ));
    }

    let map = has_exact_keys(
        &ability.handlers[0],
        SIEGE_DEFEAT_KEYS,
        "Siege defeat trigger handler",
    )?;
    if exact_str(&map["handler_id"], "Siege defeat handler_id")? != SIEGE_DEFEAT_HANDLER_ID {
        return Err(LoweringError::native(
            "Siege defeat trigger handler_id mismatch",
        ));
    }
    if exact_u32(&map["schema_version"], "Siege defeat schema_version")? != 1 {
        return Err(LoweringError::native(
            "Siege defeat trigger schema_version must be 1",
        ));
    }
    if exact_str(&map["event"], "Siege defeat event")? != "battle.last_defense_removed" {
        return Err(LoweringError::native(
            "Siege defeat trigger handler event mismatch",
        ));
    }
    if exact_str(&map["rule_id"], "Siege defeat rule_id")? != "310.11b" {
        return Err(LoweringError::native(
            "Siege defeat trigger rule_id must be \"310.11b\"",
        ));
    }
    let optional_cast = exact_bool(&map["optional_cast"], "Siege defeat optional_cast")?;
    let without_paying_mana_cost = exact_bool(
        &map["without_paying_mana_cost"],
        "Siege defeat without_paying_mana_cost",
    )?;
    if !optional_cast || !without_paying_mana_cost {
        return Err(LoweringError::native(
            "Siege defeat trigger (CR 310.11b) must offer an optional cast without paying mana cost",
        ));
    }

    let back_face_id = exact_str(&map["back_face_id"], "Siege defeat back_face_id")?
        .trim()
        .to_string();
    if back_face_id.is_empty() || back_face_id == "front" {
        return Err(LoweringError::native(
            "Siege defeat trigger back_face_id must name a non-front face",
        ));
    }
    if !record
        .faces
        .iter()
        .any(|face| face.face_id.trim() == back_face_id)
    {
        return Err(LoweringError::native(format!(
            "Siege defeat trigger back_face_id {back_face_id:?} not found on card record faces"
        )));
    }

    Ok(SiegeDefeatTriggerSpec {
        back_face_id,
        optional_cast,
        without_paying_mana_cost,
    })
}

/// Closed fail-closed entry point for CR 310.11b Siege defeat triggers.
///
/// Validates the descriptor completely, then returns an explicit native error identifying the
/// missing runtime/artifact dependency until `Operation` exposes an
/// exile-and-may-cast-transformed-without-paying-mana-cost variant (and secondary-face transform
/// lowering) lands.
pub fn check_siege_defeat_trigger_ready(
    record: &CardRecord,
    card_types: &[CardType],
    subtypes: &[String],
    ability: &AbilityIR,
    schema_version: u16,
) -> LoweringResult<SiegeDefeatTriggerSpec> {
    let spec =
        validate_siege_defeat_trigger_spec(record, card_types, subtypes, ability, schema_version)?;
    Err(LoweringError::native(format!(
        "Siege defeat trigger for back face {:?} is validated (CR 310.11b) but blocked on missing runtime exile-and-may-cast-transformed Operation and transform back-face lowering",
        spec.back_face_id
    )))
}

// ---------------------------------------------------------------------------
// Artifact — Vehicle (CR 301.7b/c, CR 702.122)
// ---------------------------------------------------------------------------

/// True when the parsed types/subtypes denote an `Artifact — Vehicle`.
pub fn is_vehicle_card(card_types: &[CardType], subtypes: &[String]) -> bool {
    card_types.contains(&CardType::Artifact)
        && subtypes.iter().any(|s| s.eq_ignore_ascii_case("vehicle"))
}

/// Narrow schema-v6 allowlist of combat/creature keywords printed on `Artifact — Vehicle`.
///
/// Kept wildcard-safe so unknown or newly added keywords default to rejected on non-creatures.
/// Must stay in exact parity with `artifacts::validation::is_v6_non_creature_keyword_allowed`.
pub fn is_v6_vehicle_keyword_allowed(keyword: Keyword) -> bool {
    matches!(
        keyword,
        Keyword::Flying
            | Keyword::Vigilance
            | Keyword::Menace
            | Keyword::Trample
            | Keyword::Reach
            | Keyword::Haste
            | Keyword::FirstStrike
            | Keyword::DoubleStrike
            | Keyword::Lifelink
            | Keyword::Deathtouch
            | Keyword::Defender
            | Keyword::Skulk
            | Keyword::Shadow
            | Keyword::Horsemanship
            | Keyword::Infect
            | Keyword::Wither
            | Keyword::Toxic
    )
}

/// CR 722: printed Spacecraft stats belong to the Station threshold.
pub fn is_spacecraft_card(card_types: &[CardType], subtypes: &[String]) -> bool {
    card_types.contains(&CardType::Artifact) && subtypes.iter().any(|subtype| subtype == "spacecraft")
}

/// True when printed power/toughness are allowed on a card header (CR 301.7b).
pub fn allows_printed_pt(
    is_creature: bool,
    card_types: &[CardType],
    subtypes: &[String],
    schema_version: u16,
) -> bool {
    is_creature || (schema_version >= 6 && is_vehicle_card(card_types, subtypes))
}

/// Parse a printed Vehicle power or toughness stat as a non-negative `i32`.
///
/// Rejects empty values, negative values, and unlowered `*` CDA expressions fail-closed.
pub fn parse_vehicle_stat_literal(raw: &str, label: &str) -> LoweringResult<i32> {
    let trimmed = raw.trim();
    if trimmed.is_empty() || !trimmed.bytes().all(|b| b.is_ascii_digit()) {
        return Err(LoweringError::native(format!(
            "unsupported printed Vehicle {label} {raw:?} (expected non-negative integer)"
        )));
    }
    trimmed
        .parse::<i32>()
        .map_err(|_| LoweringError::native(format!("Vehicle {label} overflows i32: {raw:?}")))
}

/// Parse and validate printed `(power, toughness)` for a schema-v6 `Artifact — Vehicle`
/// (CR 301.7b).
///
/// Vehicles must carry both printed power and toughness; non-Vehicle noncreatures are rejected.
/// Under CR 301.7c, these values apply only while the Vehicle is a creature (e.g. after Crew).
pub fn parse_vehicle_printed_pt(
    card_types: &[CardType],
    subtypes: &[String],
    power: Option<&str>,
    toughness: Option<&str>,
    schema_version: u16,
) -> LoweringResult<(i32, i32)> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "Vehicle printed power/toughness requires schema-v6",
        ));
    }
    if !is_vehicle_card(card_types, subtypes) {
        return Err(LoweringError::native(
            "noncreature card cannot carry printed power or toughness",
        ));
    }
    let raw_power = power.ok_or_else(|| {
        LoweringError::native("Artifact — Vehicle requires printed power (CR 301.7b)")
    })?;
    let raw_toughness = toughness.ok_or_else(|| {
        LoweringError::native("Artifact — Vehicle requires printed toughness (CR 301.7b)")
    })?;
    Ok((
        parse_vehicle_stat_literal(raw_power, "power")?,
        parse_vehicle_stat_literal(raw_toughness, "toughness")?,
    ))
}

/// Canonical Crew resolution operation (`Operation::AddSourceTypesUntilEndOfTurn`).
pub fn crew_operation() -> Operation {
    Operation::AddSourceTypesUntilEndOfTurn {
        types: vec![CardType::Artifact, CardType::Creature],
    }
}

/// True when `effect` is an `add_types_until_end_of_turn` instruction node.
pub fn is_add_types_until_end_of_turn_op(effect: &Value) -> bool {
    effect.get("op").and_then(Value::as_str) == Some("add_types_until_end_of_turn")
}

/// Lower a closed `add_types_until_end_of_turn` instruction node onto the existing
/// `Operation::AddSourceTypesUntilEndOfTurn` variant.
///
/// - Admits `"$source.zone_object"` unconditionally.
/// - Admits `"$event.entry_object"` only when `allow_self_entry_object` is `true`
///   (caller has verified a self-ETB trigger such as Fleetwheel Cruiser / Gastal Thrillroller,
///   never non-self entry triggers like Kolodin, Triumph Caster).
/// - Rejects `"$target.N"` and all other bindings fail-closed because `Operation` has no
///   target-object add-types-until-end-of-turn variant.
/// - Enforces exact keys `["op", "card", "types"]`, non-empty unique recognized `CardType`s.
pub fn lower_add_source_types_until_end_of_turn(
    effect: &Value,
    allow_self_entry_object: bool,
) -> LoweringResult<Operation> {
    let map = has_exact_keys(
        effect,
        ADD_TYPES_UNTIL_EOT_KEYS,
        "add_types_until_end_of_turn",
    )?;
    if exact_str(&map["op"], "add_types_until_end_of_turn.op")? != "add_types_until_end_of_turn" {
        return Err(LoweringError::native(
            "expected opcode `add_types_until_end_of_turn`",
        ));
    }
    let card = exact_str(&map["card"], "add_types_until_end_of_turn.card")?;
    match card {
        "$source.zone_object" => {}
        "$event.entry_object" if allow_self_entry_object => {}
        other => {
            return Err(LoweringError::native(format!(
                "add_types_until_end_of_turn card binding {other:?} requires a non-source Operation variant"
            )));
        }
    }
    let raw_types = exact_str_list(&map["types"], "add_types_until_end_of_turn.types")?;
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "add_types_until_end_of_turn requires at least one card type",
        ));
    }
    let mut types = Vec::with_capacity(raw_types.len());
    let mut seen = BTreeSet::new();
    for raw in raw_types {
        let card_type = card_type_from_name(raw).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported card type {raw:?} in add_types_until_end_of_turn"
            ))
        })?;
        if !seen.insert(card_type) {
            return Err(LoweringError::native(format!(
                "duplicate card type {raw:?} in add_types_until_end_of_turn"
            )));
        }
        types.push(card_type);
    }
    Ok(Operation::AddSourceTypesUntilEndOfTurn { types })
}

pub fn lower_target_vehicle_animation(
    ctx: &np_lowering_input::context::LoweringContext<'_>,
    effect: &Value,
    targets: &[np_card_program::artifacts::TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
    use np_game_types::object::Zone;
    let fail = || LoweringError::native("vehicle animation needs its activated ability and one exact Vehicle target");
    if ctx.schema_version < 6
        || !["continuous.resolution.fixed_characteristics_until_end_of_turn",
            "continuous.resolution.target_vehicle_animation",
            "target.permanent.characteristic_predicate", "target.revalidate_resolution"]
            .iter().all(|cap| ctx.has_capability(cap))
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "activate" && ability.active_zone == "battlefield"
                && ability.effects.as_slice() == std::slice::from_ref(effect)
                && ability.modes.is_empty()
        })
        || effect != &serde_json::json!({
            "op":"add_types_until_end_of_turn","card":"$target.0","types":["Artifact","Creature"]
        })
    {
        return Err(fail());
    }
    let [TargetRequirement::Object { predicate }] = targets else { return Err(fail()) };
    let unqualified = ObjectPredicate {
        zones: vec![Zone::Battlefield], subtypes_any: vec!["vehicle".into()],
        ..ObjectPredicate::default()
    };
    let controlled_other = ObjectPredicate {
        controller: ControllerRelation::ContextController, exclude_source: true, ..unqualified.clone()
    };
    if predicate != &unqualified && predicate != &controlled_other {
        return Err(fail());
    }
    Ok(Operation::ModifyTargetCharacteristics {
        target: 0, until_controller_next_turn: false, derived_base: None, persistent: false,
        base_power: None, base_toughness: None,
        card_types: Some(vec![CardType::Artifact, CardType::Creature]),
        colors: None, subtypes: None, keywords: vec![], retain_types: true,
        retain_creature_subtypes: false, remove_all_abilities: false,
    })
}

/// True when `ability` is a synthetic Crew activated ability lowered by `lowering::activations`.
pub fn is_synthetic_crew_ability(kind: &AbilityKind, ability: &AbilityIR) -> bool {
    matches!(
        kind,
        AbilityKind::Activated { activation } if activation.cost.crew_power.is_some()
    ) && ability.effects.len() == 1
        && is_add_types_until_end_of_turn_op(&ability.effects[0])
}

/// Validate a Crew threshold integer (positive, bounded to `i32::MAX`, CR 702.122a).
pub fn validate_crew_threshold(raw: &Value) -> LoweringResult<u32> {
    let threshold = exact_u32(raw, "Crew threshold")?;
    if threshold == 0 || threshold > i32::MAX as u32 {
        return Err(LoweringError::native(format!(
            "Crew threshold must be in 1..={}, got {threshold}",
            i32::MAX
        )));
    }
    Ok(threshold)
}

/// Extract a validated Crew threshold from a standalone `ability.activated.crew.v1` descriptor.
pub fn parse_crew_ability_threshold(
    ability: &AbilityIR,
    schema_version: u16,
) -> LoweringResult<u32> {
    if schema_version < 6 {
        return Err(LoweringError::native("Crew activation requires schema-v6"));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(
            "Crew activation requires battlefield active_zone",
        ));
    }
    if !ability.has_capability(CREW_CAPABILITY) {
        return Err(LoweringError::native(format!(
            "Crew activation requires capability {CREW_CAPABILITY:?}"
        )));
    }
    let descriptor = ability
        .handlers
        .iter()
        .find(|h| h.get("handler_id").and_then(Value::as_str) == Some(CREW_HANDLER_ID))
        .ok_or_else(|| {
            LoweringError::native(format!(
                "Crew activation missing handler {CREW_HANDLER_ID:?}"
            ))
        })?;
    if let Some(sv) = descriptor.get("schema_version") {
        if exact_u32(sv, "Crew handler schema_version")? != 1 {
            return Err(LoweringError::native(
                "Crew activation handler schema_version must be 1",
            ));
        }
    }
    let top_threshold = descriptor
        .get("crew_threshold")
        .or_else(|| descriptor.get("threshold"));
    let nested_threshold = descriptor.get("ability").and_then(|a| a.get("threshold"));
    let threshold_value = match (top_threshold, nested_threshold) {
        (Some(top), Some(nested)) => {
            let top_v = validate_crew_threshold(top)?;
            let nested_v = validate_crew_threshold(nested)?;
            if top_v != nested_v {
                return Err(LoweringError::native(format!(
                    "Crew activation descriptor has conflicting thresholds: top-level {top_v} vs ability.threshold {nested_v}"
                )));
            }
            top
        }
        (Some(top), None) => top,
        (None, Some(nested)) => nested,
        (None, None) => {
            return Err(LoweringError::native(
                "Crew activation descriptor missing crew_threshold",
            ));
        }
    };
    validate_crew_threshold(threshold_value)
}

// ---------------------------------------------------------------------------
// Station / Spacecraft (`Operation::Station` wired; ability-level fail-closed)
// ---------------------------------------------------------------------------

/// True when `handler_id` denotes a Station activated or symbol-grant handler.
pub fn is_station_handler_id(handler_id: &str) -> bool {
    matches!(handler_id, STATION_HANDLER_ID | STATION_SYMBOLS_HANDLER_ID)
}

/// True when `effect` is a `station` instruction node.
pub fn is_station_op(effect: &Value) -> bool {
    effect.get("op").and_then(Value::as_str) == Some("station")
}

/// Corpus-verified `continuous.characteristics.station-symbols.v1` threshold entry.
///
/// Kept strictly fail-closed until `artifacts/` exposes a charge-counter-threshold
/// continuous-effect/static-component-scope variant.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StationSymbolThreshold {
    pub minimum: u32,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<String>,
    pub semantic_keys: Vec<String>,
}

/// Validate the exact closed corpus shape of a `station` effect node:
/// `{"op": "station", "amount": "$station.power", "card": "$source.zone_object", "source": "$source"}`.
///
/// Use [`lower_station_op`] to emit [`Operation::Station`]. Full Station ability
/// lowering remains fail-closed via [`reject_station_ability`] until `ActivationCost`
/// exposes the `k: "station"` tap-another-creature cost and `artifacts/` exposes a
/// charge-counter-threshold static/continuous-effect variant.
pub fn validate_station_op(effect: &Value) -> LoweringResult<()> {
    let map = has_exact_keys(effect, STATION_OP_KEYS, "station")?;
    if exact_str(&map["op"], "station.op")? != "station" {
        return Err(LoweringError::native("expected opcode `station`"));
    }
    if exact_str(&map["amount"], "station.amount")? != "$station.power" {
        return Err(LoweringError::native(
            "station.amount must be \"$station.power\"",
        ));
    }
    if exact_str(&map["card"], "station.card")? != "$source.zone_object" {
        return Err(LoweringError::native(
            "station.card must be \"$source.zone_object\"",
        ));
    }
    if exact_str(&map["source"], "station.source")? != "$source" {
        return Err(LoweringError::native("station.source must be \"$source\""));
    }
    Ok(())
}

/// Lower a corpus `station` effect node into the native [`Operation::Station`] instruction.
///
/// Strictly validates the closed corpus shape via [`validate_station_op`] before emitting
/// [`Operation::Station`] (`70/70` Station cards in `corpus_enriched_jsonl` share this exact
/// shape). Full ability emission remains gated by [`reject_station_ability`] until
/// `ActivationCost` (`k: "station"`) and `continuous.characteristics.station-symbols.v1`
/// threshold grants are represented in `artifacts/`.
pub fn lower_station_op(effect: &Value) -> LoweringResult<Operation> {
    validate_station_op(effect)?;
    Ok(Operation::Station)
}

/// Validate the exact closed corpus shape of a `continuous.characteristics.station-symbols.v1`
/// handler descriptor (`event == "characteristics.evaluate"`, `schema_version == 1`, non-empty
/// `symbols` array).
///
/// Validation only: actual lowering remains fail-closed via [`reject_station_ability`]
/// until `artifacts/` exposes a charge-counter-threshold static-component-scope variant.
pub fn validate_station_symbols_handler(
    handler: &Value,
) -> LoweringResult<Vec<StationSymbolThreshold>> {
    let map = has_exact_keys(
        handler,
        STATION_SYMBOLS_HANDLER_KEYS,
        "station-symbols handler",
    )?;
    if exact_str(&map["handler_id"], "station-symbols.handler_id")? != STATION_SYMBOLS_HANDLER_ID {
        return Err(LoweringError::native("station-symbols handler_id mismatch"));
    }
    if exact_u32(&map["schema_version"], "station-symbols.schema_version")? != 1 {
        return Err(LoweringError::native(
            "station-symbols handler schema_version must be 1",
        ));
    }
    if exact_str(&map["event"], "station-symbols.event")? != "characteristics.evaluate" {
        return Err(LoweringError::native(
            "station-symbols handler event must be \"characteristics.evaluate\"",
        ));
    }
    let raw_symbols = map["symbols"].as_array().ok_or_else(|| {
        LoweringError::native("station-symbols handler `symbols` must be an array")
    })?;
    if raw_symbols.is_empty() {
        return Err(LoweringError::native(
            "station-symbols handler `symbols` must be non-empty",
        ));
    }
    let mut parsed = Vec::with_capacity(raw_symbols.len());
    for entry in raw_symbols {
        let emap = has_exact_keys(entry, STATION_SYMBOL_ENTRY_KEYS, "station symbol entry")?;
        let minimum = exact_u32(&emap["minimum"], "station symbol.minimum")?;
        if minimum == 0 || minimum > i32::MAX as u32 {
            return Err(LoweringError::native(format!(
                "station symbol.minimum must be in 1..={}, got {minimum}",
                i32::MAX
            )));
        }
        let power = match &emap["power"] {
            Value::Null => None,
            val => Some(exact_i32(val, "station symbol.power")?),
        };
        let toughness = match &emap["toughness"] {
            Value::Null => None,
            val => Some(exact_i32(val, "station symbol.toughness")?),
        };
        if power.is_some() != toughness.is_some() {
            return Err(LoweringError::native(
                "station symbol power and toughness must both be present or both be null",
            ));
        }
        let keywords = exact_str_list(&emap["keywords"], "station symbol.keywords")?
            .into_iter()
            .map(str::to_string)
            .collect();
        let semantic_keys: Vec<String> =
            exact_str_list(&emap["semantic_keys"], "station symbol.semantic_keys")?
                .into_iter()
                .map(str::to_string)
                .collect();
        if semantic_keys.is_empty() || semantic_keys.iter().any(|k| k.trim().is_empty()) {
            return Err(LoweringError::native(
                "station symbol.semantic_keys must be non-empty strings",
            ));
        }
        parsed.push(StationSymbolThreshold {
            minimum,
            power,
            toughness,
            keywords,
            semantic_keys,
        });
    }
    Ok(parsed)
}

/// Strictly fail closed on Station abilities until native Station tap-cost
/// (`ActivationCost` support for `k: "station"`) and charge-counter-threshold
/// continuous-effect (`continuous.characteristics.station-symbols.v1`) variants exist.
///
/// Note: [`Operation::Station`] itself exists and is lowered via [`lower_station_op`].
pub fn reject_station_ability(ability: &AbilityIR) -> LoweringResult<()> {
    let has_station_handler = ability.handlers.iter().any(|h| {
        h.get("handler_id")
            .and_then(Value::as_str)
            .is_some_and(is_station_handler_id)
    });
    let has_station_op = ability.effects.iter().any(is_station_op);
    if ability.has_capability(STATION_CAPABILITY) || has_station_handler || has_station_op {
        return Err(LoweringError::native(
            "Station ability is unsupported: native cost (k: \"station\") and threshold-symbol continuous-effect variants are not represented (Operation::Station is wired via lower_station_op)",
        ));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn siege_record(back_face_id: &str) -> CardRecord {
        CardRecord {
            oracle_id: "siege-test".to_string(),
            name: "Invasion of Zendikar // Awakened Skyclave".to_string(),
            layout: "transform".to_string(),
            faces: vec![
                FaceIR {
                    face_id: "front".to_string(),
                    name: "Invasion of Zendikar".to_string(),
                    type_line: "Battle — Siege".to_string(),
                    mana_cost: Some("{3}{G}".to_string()),
                    defense: Some("3".to_string()),
                    ..FaceIR::default()
                },
                FaceIR {
                    face_id: back_face_id.to_string(),
                    name: "Awakened Skyclave".to_string(),
                    type_line: "Creature — Elemental".to_string(),
                    power: Some("4".to_string()),
                    toughness: Some("4".to_string()),
                    ..FaceIR::default()
                },
            ],
            ..CardRecord::default()
        }
    }

    fn siege_defeat_ability(back_face_id: &str) -> AbilityIR {
        AbilityIR {
            key: "intrinsic:siege_defeat".to_string(),
            event: "battle.last_defense_removed".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![SIEGE_DEFEAT_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": SIEGE_DEFEAT_HANDLER_ID,
                "schema_version": 1,
                "event": "battle.last_defense_removed",
                "rule_id": "310.11b",
                "back_face_id": back_face_id,
                "optional_cast": true,
                "without_paying_mana_cost": true
            })],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn join_primary_face_meta_falls_back_to_record_faces_for_defense_and_mana_cost() {
        let record = siege_record("back");
        let program_front = FaceIR {
            face_id: "front".to_string(),
            name: "Invasion of Zendikar".to_string(),
            type_line: "Battle — Siege".to_string(),
            mana_cost: None,
            defense: None,
            ..FaceIR::default()
        };

        let meta = join_primary_face_meta(&record, &program_front);
        assert_eq!(meta.mana_cost, Some("{3}{G}"));
        assert_eq!(meta.defense, Some("3"));
    }

    #[test]
    fn join_primary_face_meta_prefers_non_empty_program_values() {
        let record = siege_record("back");
        let program_front = FaceIR {
            face_id: "front".to_string(),
            name: "Invasion of Zendikar".to_string(),
            type_line: "Battle — Siege".to_string(),
            mana_cost: Some("{2}{G}".to_string()),
            defense: Some("5".to_string()),
            ..FaceIR::default()
        };

        let meta = join_primary_face_meta(&record, &program_front);
        assert_eq!(meta.mana_cost, Some("{2}{G}"));
        assert_eq!(meta.defense, Some("5"));
    }

    #[test]
    fn battle_defense_entry_rule_emits_intrinsic_counter_in_v6_and_gates_v5() {
        let rule = battle_defense_entry_rule(&[CardType::Battle], Some("4"), 6)
            .expect("v6 battle defense should succeed")
            .expect("non-empty defense should emit entry rule");
        assert_eq!(
            rule,
            AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Defense,
                    amount: 4,
                    required_type: Some(IntrinsicCounterType::Battle),
                }
            }
        );

        assert!(battle_defense_entry_rule(&[CardType::Battle], Some("4"), 5).is_err());
        assert!(battle_defense_entry_rule(&[CardType::Artifact], Some("4"), 6).is_err());
        assert!(battle_defense_entry_rule(&[CardType::Battle], Some("0"), 6).is_err());
        assert!(battle_defense_entry_rule(&[CardType::Battle], Some("*"), 6).is_err());
        assert!(
            battle_defense_entry_rule(&[CardType::Battle], None, 6)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn siege_defeat_trigger_validates_envelope_and_fails_closed_until_runtime_ready() {
        let record = siege_record("back");
        let ability = siege_defeat_ability("back");
        let types = [CardType::Battle];
        let subtypes = ["siege".to_string()];

        let spec = validate_siege_defeat_trigger_spec(&record, &types, &subtypes, &ability, 6)
            .expect("valid Siege defeat envelope should pass validation");
        assert_eq!(spec.back_face_id, "back");
        assert!(spec.optional_cast);
        assert!(spec.without_paying_mana_cost);

        let readiness = check_siege_defeat_trigger_ready(&record, &types, &subtypes, &ability, 6);
        assert!(readiness.is_err());
        assert!(
            readiness.unwrap_err().message.contains("missing runtime"),
            "readiness error should identify missing runtime support"
        );

        // Reject missing back face, non-Siege Battle, and schema v5.
        assert!(validate_siege_defeat_trigger_spec(&record, &types, &[], &ability, 6).is_err());
        assert!(
            validate_siege_defeat_trigger_spec(&record, &types, &subtypes, &ability, 5).is_err()
        );
        let bad_face = siege_defeat_ability("missing");
        assert!(
            validate_siege_defeat_trigger_spec(&record, &types, &subtypes, &bad_face, 6).is_err()
        );
    }

    #[test]
    fn vehicle_keywords_and_pt_rules_match_cr_301_7b() {
        for kw in [
            Keyword::Flying,
            Keyword::Vigilance,
            Keyword::Menace,
            Keyword::Trample,
            Keyword::Reach,
            Keyword::Haste,
            Keyword::FirstStrike,
            Keyword::DoubleStrike,
            Keyword::Lifelink,
            Keyword::Deathtouch,
            Keyword::Defender,
            Keyword::Skulk,
            Keyword::Shadow,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Wither,
            Keyword::Toxic,
        ] {
            assert!(
                is_v6_vehicle_keyword_allowed(kw),
                "{kw:?} should be allowed"
            );
        }
        assert!(!is_v6_vehicle_keyword_allowed(Keyword::Annihilator));
        assert!(!is_v6_vehicle_keyword_allowed(Keyword::Flanking));

        let vehicle = [CardType::Artifact];
        let vehicle_sub = ["vehicle".to_string()];
        assert!(allows_printed_pt(false, &vehicle, &vehicle_sub, 6));
        assert!(!allows_printed_pt(false, &vehicle, &vehicle_sub, 5));
        assert!(!allows_printed_pt(false, &vehicle, &[], 6));

        assert_eq!(
            parse_vehicle_printed_pt(&vehicle, &vehicle_sub, Some("3"), Some("3"), 6).unwrap(),
            (3, 3)
        );
        assert!(parse_vehicle_printed_pt(&vehicle, &vehicle_sub, Some("3"), Some("3"), 5).is_err());
        assert!(parse_vehicle_printed_pt(&vehicle, &[], Some("3"), Some("3"), 6).is_err());
        assert!(parse_vehicle_printed_pt(&vehicle, &vehicle_sub, Some("3"), None, 6).is_err());
        assert!(parse_vehicle_printed_pt(&vehicle, &vehicle_sub, Some("*"), Some("4"), 6).is_err());
    }

    #[test]
    fn crew_threshold_validation_enforces_positive_bounded_v6() {
        let ability = AbilityIR {
            key: "oracle:crew".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CREW_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "crew_threshold": 3
            })],
            ..AbilityIR::default()
        };

        assert_eq!(parse_crew_ability_threshold(&ability, 6).unwrap(), 3);
        assert!(parse_crew_ability_threshold(&ability, 5).is_err());
        assert!(validate_crew_threshold(&json!(0)).is_err());
        assert!(validate_crew_threshold(&json!(1)).is_ok());
    }

    #[test]
    fn join_primary_face_meta_matches_empty_printed_face_id_by_name() {
        let mut record = siege_record("back");
        record.faces[0].face_id = String::new();
        let program_front = FaceIR {
            face_id: "Invasion of Zendikar".to_string(),
            name: "Invasion of Zendikar".to_string(),
            type_line: "Battle — Siege".to_string(),
            mana_cost: None,
            defense: None,
            ..FaceIR::default()
        };

        let meta = join_primary_face_meta(&record, &program_front);
        assert_eq!(meta.mana_cost, Some("{3}{G}"));
        assert_eq!(meta.defense, Some("3"));
    }

    #[test]
    fn siege_entry_mode_and_defeat_trigger_event_reuse_existing_v6_variants() {
        let types = [CardType::Battle];
        let subtypes = ["siege".to_string()];

        assert_eq!(
            siege_entry_mode_rule(&types, &subtypes, 6).unwrap(),
            Some(AbilityKind::Entry {
                rule: EntryRule::ChooseSiegeMode,
            })
        );
        assert_eq!(siege_entry_mode_rule(&types, &[], 6).unwrap(), None);
        assert!(siege_entry_mode_rule(&types, &subtypes, 5).is_err());

        assert_eq!(
            siege_defeat_trigger_event(&types, &subtypes, 6).unwrap(),
            TriggerEvent::CounterRemoved {
                kind: Some(CounterKind::Defense),
                predicate: None,
                last_only: true,
            }
        );
        assert!(siege_defeat_trigger_event(&types, &[], 6).is_err());
        assert!(siege_defeat_trigger_event(&types, &subtypes, 5).is_err());
    }

    #[test]
    fn vehicle_animation_uses_the_announced_vehicle_without_overwriting_other_types() {
        use np_lowering_input::context::LoweringContext;
        use np_lowering_input::input::CardProgram;
        use np_card_program::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
        use np_game_types::object::Zone;
        let effect = json!({"op":"add_types_until_end_of_turn","card":"$target.0","types":["Artifact","Creature"]});
        let ability = AbilityIR {
            event: "activate".into(), active_zone: "battlefield".into(), effects: vec![effect.clone()],
            capability_dependencies: [
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "continuous.resolution.target_vehicle_animation",
                "target.permanent.characteristic_predicate", "target.revalidate_resolution",
            ].into_iter().map(String::from).collect(),
            ..AbilityIR::default()
        };
        let record = CardRecord::default();
        let program = CardProgram::default();
        let mut context = LoweringContext::new(&record, &program, 6);
        context.current_ability = Some(&ability);
        let vehicle = ObjectPredicate { zones: vec![Zone::Battlefield],
            subtypes_any: vec!["vehicle".into()], ..Default::default() };
        let controlled = ObjectPredicate {
            controller: ControllerRelation::ContextController, exclude_source: true, ..vehicle.clone()
        };
        for predicate in [vehicle, controlled] {
            let op = lower_target_vehicle_animation(&context, &effect, &[TargetRequirement::Object { predicate }]).unwrap();
            assert!(matches!(op, Operation::ModifyTargetCharacteristics {
                target: 0, retain_types: true, persistent: false, base_power: None,
                base_toughness: None, card_types: Some(types), ..
            } if types == [CardType::Artifact, CardType::Creature]));
        }
        assert!(lower_target_vehicle_animation(&context, &effect, &[TargetRequirement::Creature]).is_err());
    }

    #[test]
    fn lower_add_source_types_until_end_of_turn_matches_existing_operation() {
        assert_eq!(
            crew_operation(),
            Operation::AddSourceTypesUntilEndOfTurn {
                types: vec![CardType::Artifact, CardType::Creature],
            }
        );

        let self_anim = json!({
            "op": "add_types_until_end_of_turn",
            "card": "$source.zone_object",
            "types": ["Artifact", "Creature"]
        });
        assert!(is_add_types_until_end_of_turn_op(&self_anim));
        assert_eq!(
            lower_add_source_types_until_end_of_turn(&self_anim, false).unwrap(),
            crew_operation()
        );

        let entry_anim = json!({
            "op": "add_types_until_end_of_turn",
            "card": "$event.entry_object",
            "types": ["Artifact", "Creature"]
        });
        assert!(lower_add_source_types_until_end_of_turn(&entry_anim, false).is_err());
        assert_eq!(
            lower_add_source_types_until_end_of_turn(&entry_anim, true).unwrap(),
            crew_operation()
        );

        let target_anim = json!({
            "op": "add_types_until_end_of_turn",
            "card": "$target.0",
            "types": ["Artifact", "Creature"]
        });
        assert!(lower_add_source_types_until_end_of_turn(&target_anim, true).is_err());

        let dup_types = json!({
            "op": "add_types_until_end_of_turn",
            "card": "$source.zone_object",
            "types": ["Artifact", "artifact"]
        });
        assert!(lower_add_source_types_until_end_of_turn(&dup_types, false).is_err());

        let empty_types = json!({
            "op": "add_types_until_end_of_turn",
            "card": "$source.zone_object",
            "types": []
        });
        assert!(lower_add_source_types_until_end_of_turn(&empty_types, false).is_err());
    }

    #[test]
    fn parse_crew_ability_threshold_accepts_corpus_nested_threshold_and_rejects_adjacent() {
        let corpus_crew = AbilityIR {
            key: "oracle:crew".to_string(),
            active_zone: "battlefield".to_string(),
            capability_dependencies: vec![CREW_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "event": "activate",
                "ability": {
                    "ability_id": "ab3",
                    "line_index": 2,
                    "oracle_line": "Crew 2",
                    "threshold": 2
                }
            })],
            ..AbilityIR::default()
        };
        assert_eq!(parse_crew_ability_threshold(&corpus_crew, 6).unwrap(), 2);

        let missing_threshold = AbilityIR {
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "ability": {}
            })],
            ..corpus_crew.clone()
        };
        assert!(parse_crew_ability_threshold(&missing_threshold, 6).is_err());

        let zero_nested = AbilityIR {
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "ability": { "threshold": 0 }
            })],
            ..corpus_crew.clone()
        };
        assert!(parse_crew_ability_threshold(&zero_nested, 6).is_err());

        let conflicting = AbilityIR {
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "crew_threshold": 3,
                "ability": { "threshold": 2 }
            })],
            ..corpus_crew.clone()
        };
        assert!(parse_crew_ability_threshold(&conflicting, 6).is_err());

        let bad_schema = AbilityIR {
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 2,
                "ability": { "threshold": 2 }
            })],
            ..corpus_crew
        };
        assert!(parse_crew_ability_threshold(&bad_schema, 6).is_err());
    }

    #[test]
    fn station_abilities_fail_closed_without_native_variants() {
        assert!(is_station_handler_id(STATION_HANDLER_ID));
        assert!(is_station_handler_id(STATION_SYMBOLS_HANDLER_ID));
        assert!(!is_station_handler_id(CREW_HANDLER_ID));

        let station_op = json!({
            "op": "station",
            "amount": "$station.power",
            "card": "$source.zone_object",
            "source": "$source"
        });
        assert!(is_station_op(&station_op));
        assert!(!is_station_op(
            &json!({ "op": "add_types_until_end_of_turn" })
        ));

        let by_cap = AbilityIR {
            capability_dependencies: vec![STATION_CAPABILITY.to_string()],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&by_cap).is_err());

        let by_handler = AbilityIR {
            handlers: vec![json!({
                "handler_id": STATION_HANDLER_ID,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&by_handler).is_err());

        let by_symbols = AbilityIR {
            handlers: vec![json!({
                "handler_id": STATION_SYMBOLS_HANDLER_ID,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&by_symbols).is_err());

        let by_op = AbilityIR {
            effects: vec![station_op],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&by_op).is_err());

        let crew_ability = AbilityIR {
            capability_dependencies: vec![CREW_CAPABILITY.to_string()],
            handlers: vec![json!({
                "handler_id": CREW_HANDLER_ID,
                "schema_version": 1,
                "ability": { "threshold": 1 }
            })],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&crew_ability).is_ok());
    }

    #[test]
    fn station_specs_validate_corpus_shapes_while_staying_fail_closed() {
        let valid_op = json!({
            "op": "station",
            "amount": "$station.power",
            "card": "$source.zone_object",
            "source": "$source"
        });
        assert!(validate_station_op(&valid_op).is_ok());
        assert!(
            validate_station_op(&json!({
                "op": "station",
                "amount": 1,
                "card": "$source.zone_object",
                "source": "$source"
            }))
            .is_err()
        );
        assert!(
            validate_station_op(&json!({
                "op": "station",
                "amount": "$station.power",
                "card": "$target.0",
                "source": "$source"
            }))
            .is_err()
        );

        let spacecraft_symbols = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": ["first strike", "flying"],
                "minimum": 9,
                "power": 3,
                "semantic_keys": ["03259ab0-caa8-4620-b070-127e2c712252:static:front:n3"],
                "toughness": 4
            }]
        });
        let parsed = validate_station_symbols_handler(&spacecraft_symbols).unwrap();
        assert_eq!(parsed.len(), 1);
        assert_eq!(parsed[0].minimum, 9);
        assert_eq!(parsed[0].power, Some(3));
        assert_eq!(parsed[0].toughness, Some(4));
        assert_eq!(parsed[0].keywords, vec!["first strike", "flying"]);

        let rescue_skiff_symbols = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": ["flying"],
                "minimum": 10,
                "power": 5,
                "semantic_keys": ["112aaaf0-3301-4f79-9640-d36c75a0fb30:static:front:n3"],
                "toughness": 6
            }]
        });
        let parsed_skiff = validate_station_symbols_handler(&rescue_skiff_symbols).unwrap();
        assert_eq!(parsed_skiff.len(), 1);
        assert_eq!(parsed_skiff[0].minimum, 10);
        assert_eq!(parsed_skiff[0].power, Some(5));
        assert_eq!(parsed_skiff[0].toughness, Some(6));
        assert_eq!(parsed_skiff[0].keywords, vec!["flying"]);

        let unlock_symbols = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": [],
                "minimum": 20,
                "power": null,
                "semantic_keys": ["11323af4-b8b8-4ca9-932f-377c7fd77dea:ability:ab3"],
                "toughness": null
            }]
        });
        let parsed_unlock = validate_station_symbols_handler(&unlock_symbols).unwrap();
        assert_eq!(parsed_unlock[0].minimum, 20);
        assert_eq!(parsed_unlock[0].power, None);
        assert_eq!(parsed_unlock[0].toughness, None);

        // Reject half-present P/T, zero minimum, empty semantic_keys.
        let half_pt = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": [],
                "minimum": 9,
                "power": 3,
                "semantic_keys": ["k1"],
                "toughness": null
            }]
        });
        assert!(validate_station_symbols_handler(&half_pt).is_err());

        let zero_min = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": [],
                "minimum": 0,
                "power": null,
                "semantic_keys": ["k1"],
                "toughness": null
            }]
        });
        assert!(validate_station_symbols_handler(&zero_min).is_err());

        let empty_keys = json!({
            "event": "characteristics.evaluate",
            "handler_id": STATION_SYMBOLS_HANDLER_ID,
            "schema_version": 1,
            "symbols": [{
                "keywords": [],
                "minimum": 9,
                "power": null,
                "semantic_keys": [],
                "toughness": null
            }]
        });
        assert!(validate_station_symbols_handler(&empty_keys).is_err());

        // Still strictly fail-closed on validated Station descriptors.
        let validated_ability = AbilityIR {
            capability_dependencies: vec![STATION_CAPABILITY.to_string()],
            effects: vec![valid_op],
            handlers: vec![spacecraft_symbols],
            ..AbilityIR::default()
        };
        assert!(reject_station_ability(&validated_ability).is_err());
    }

    #[test]
    fn lower_station_op_emits_operation_station_and_rejects_malformed_shapes() {
        let valid_op = json!({
            "op": "station",
            "amount": "$station.power",
            "card": "$source.zone_object",
            "source": "$source"
        });
        let lowered = lower_station_op(&valid_op).expect("valid corpus station op");
        assert_eq!(lowered, Operation::Station);
        assert!(lowered.validate().is_ok());

        // Reject wrong opcode, amount, card, source, missing key, and extra key.
        assert!(
            lower_station_op(&json!({
                "op": "add_counters",
                "amount": "$station.power",
                "card": "$source.zone_object",
                "source": "$source"
            }))
            .is_err()
        );
        assert!(
            lower_station_op(&json!({
                "op": "station",
                "amount": 2,
                "card": "$source.zone_object",
                "source": "$source"
            }))
            .is_err()
        );
        assert!(
            lower_station_op(&json!({
                "op": "station",
                "amount": "$station.power",
                "card": "$target.0",
                "source": "$source"
            }))
            .is_err()
        );
        assert!(
            lower_station_op(&json!({
                "op": "station",
                "amount": "$station.power",
                "card": "$source.zone_object",
                "source": "$controller"
            }))
            .is_err()
        );
        assert!(
            lower_station_op(&json!({
                "op": "station",
                "amount": "$station.power",
                "card": "$source.zone_object"
            }))
            .is_err()
        );
        assert!(
            lower_station_op(&json!({
                "op": "station",
                "amount": "$station.power",
                "card": "$source.zone_object",
                "source": "$source",
                "extra": true
            }))
            .is_err()
        );
    }
}
