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
//!   - Validates closed CR 310.11b Siege defeat trigger envelopes (last defense counter removed
//!     -> exile -> optional cast transformed back face without paying its mana cost).
//!     Actual native trigger emission remains fail-closed until `TriggerEvent` / `Operation`
//!     expose battle-defeat & cast-transformed-free variants and multi-face transform back faces
//!     are lowered (Gap B2).
//! - **Vehicles (`Artifact — Vehicle`):**
//!   - Full v6 combat-keyword allowlist matching the spec (`Flying`, `Vigilance`, `Menace`,
//!     `Trample`, `Reach`, `Haste`, `FirstStrike`, `DoubleStrike`, `Lifelink`, `Deathtouch`,
//!     `Defender`, `Skulk`, `Shadow`, `Horsemanship`, `Infect`, `Wither`, `Toxic`).
//!   - Strict printed P/T helper for schema-v6 `Artifact — Vehicle` (CR 301.7b) that rejects
//!     missing/half-present P/T, non-Vehicle noncreatures, and unlowered `*` CDA stats.
//!   - Crew threshold & ability header verification aligned with `lowering::activations`
//!     (`ability.activated.crew.v1`, CR 702.122).

use serde_json::Value;

use super::context::{
    exact_bool, exact_str, exact_u32, has_exact_keys, LoweringError, LoweringResult,
};
use super::input::{AbilityIR, CardRecord, FaceIR};
use crate::game::artifacts::entry::{EntryRule, IntrinsicCounterType};
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::{AbilityKind, CardType, Keyword};

/// Canonical handler id for Crew activated abilities (`lowering::activations`).
pub const CREW_HANDLER_ID: &str = "ability.activated.crew.v1";
/// Canonical capability for fixed-power Crew activation (`lowering::activations`).
pub const CREW_CAPABILITY: &str = "activation.crew.fixed_power";
/// Canonical handler id reserved for CR 310.11b Siege defeat trigger lowering.
pub const SIEGE_DEFEAT_HANDLER_ID: &str = "trigger.battle.siege-defeat.v1";
/// Canonical capability reserved for CR 310.11b Siege defeat exile-and-cast-transformed.
pub const SIEGE_DEFEAT_CAPABILITY: &str = "battle.siege.defeat_cast_transformed";

const SIEGE_DEFEAT_KEYS: &[&str] = &[
    "handler_id",
    "schema_version",
    "event",
    "rule_id",
    "back_face_id",
    "optional_cast",
    "without_paying_mana_cost",
];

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
    is_battle_types(card_types)
        && subtypes.iter().any(|s| s.eq_ignore_ascii_case("siege"))
}

/// Resolve primary-face header fields for a multi-face card, falling back to the matching
/// printed face on `record.faces` whenever `program.faces` omits `defense`, `mana_cost`,
/// `loyalty`, `power`, or `toughness` (Wave 2 Gap B1).
pub fn join_primary_face_meta<'a>(
    record: &'a CardRecord,
    primary_program_face: &'a FaceIR,
) -> ResolvedPrimaryFaceMeta<'a> {
    let printed_face = record.faces.iter().find(|face| {
        face.face_id.trim() == primary_program_face.face_id.trim()
            && face.name.trim() == primary_program_face.name.trim()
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

/// Parsed, validated CR 310.11b Siege defeat trigger specification.
///
/// Runtime lowering stays gated until `TriggerEvent` / `Operation` gain battle-defeat and
/// cast-transformed-free variants and transform back faces are lowered.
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
/// missing runtime/artifact dependency until `TriggerEvent::BattleLastDefenseRemoved` /
/// `Operation::ExileAndMayCastTransformed` (and secondary-face transform lowering) land.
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
        "Siege defeat trigger for back face {:?} is validated (CR 310.11b) but blocked on missing runtime TriggerEvent/Operation and transform back-face lowering",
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
    trimmed.parse::<i32>().map_err(|_| {
        LoweringError::native(format!("Vehicle {label} overflows i32: {raw:?}"))
    })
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

/// True when `ability` is a synthetic Crew activated ability lowered by `lowering::activations`.
pub fn is_synthetic_crew_ability(kind: &AbilityKind, ability: &AbilityIR) -> bool {
    matches!(
        kind,
        AbilityKind::Activated { activation } if activation.cost.crew_power.is_some()
    ) && ability.effects.len() == 1
        && ability.effects[0].get("op").and_then(Value::as_str)
            == Some("add_types_until_end_of_turn")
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
    let threshold_value = descriptor
        .get("crew_threshold")
        .or_else(|| descriptor.get("threshold"))
        .ok_or_else(|| {
            LoweringError::native("Crew activation descriptor missing crew_threshold")
        })?;
    validate_crew_threshold(threshold_value)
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
        assert!(battle_defense_entry_rule(&[CardType::Battle], None, 6)
            .unwrap()
            .is_none());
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
        assert!(
            validate_siege_defeat_trigger_spec(&record, &types, &[], &ability, 6).is_err()
        );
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
            assert!(is_v6_vehicle_keyword_allowed(kw), "{kw:?} should be allowed");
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
}
