//! Closed lowering helpers for static `deck.construction` rules.
//!
//! Lowers `event == "deck.construction"` ability envelopes carrying:
//! - `deck.construction.copy-limit.v1`
//! - `deck.construction.designated.v1`
//! directly into [`DeckConstructionRule`].

use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_keys, exact_str, is_version_one,
};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{ConstructionGrant, DeckConstructionRule};

/// Canonical ability event for static deck-construction rules.
pub(crate) const DECK_CONSTRUCTION_EVENT: &str = "deck.construction";

pub(crate) const HANDLER_COPY_LIMIT: &str = "deck.construction.copy-limit.v1";
pub(crate) const HANDLER_DESIGNATED: &str = "deck.construction.designated.v1";

const HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
const FRAGMENT_KEYS: &[&str] = &["kind", "value"];
const COPY_LIMIT_VALUE_KEYS: &[&str] = &["card_name", "maximum"];
const DESIGNATED_VALUE_KEYS: &[&str] = &["grant"];

fn parse_maximum(value: &Value) -> LoweringResult<Option<u32>> {
    match value {
        Value::Null => Ok(None),
        Value::Number(num) => {
            let raw = num.as_u64().ok_or_else(|| {
                LoweringError::native(
                    "deck.construction maximum must be a positive integer or null",
                )
            })?;
            let max = u32::try_from(raw).map_err(|_| {
                LoweringError::native(format!(
                    "deck.construction maximum exceeds u32 range ({raw})"
                ))
            })?;
            if max == 0 {
                return Err(LoweringError::native(
                    "deck.construction maximum must be at least 1",
                ));
            }
            Ok(Some(max))
        }
        _ => Err(LoweringError::native(
            "deck.construction maximum must be a positive integer or null",
        )),
    }
}

fn parse_grant(value: &Value) -> LoweringResult<ConstructionGrant> {
    match exact_str(value, "deck.construction grant")? {
        "unbounded_maximum" => Ok(ConstructionGrant::UnboundedMaximum),
        "land" => Ok(ConstructionGrant::Land),
        "angel" => Ok(ConstructionGrant::Angel),
        "phyrexian" => Ok(ConstructionGrant::Phyrexian),
        "aura" => Ok(ConstructionGrant::Aura),
        "artifact_creature_or_equipment" => Ok(ConstructionGrant::ArtifactCreatureOrEquipment),
        "large_creature" => Ok(ConstructionGrant::LargeCreature),
        "shared_spell_color" => Ok(ConstructionGrant::SharedSpellColor),
        other => Err(LoweringError::native(format!(
            "unsupported deck.construction grant {other:?}"
        ))),
    }
}

fn lower_handler(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<DeckConstructionRule> {
    if !exact_keys(map, HANDLER_KEYS) {
        return Err(LoweringError::native(
            "deck.construction handler has unexpected or missing keys",
        ));
    }
    if !is_version_one(&map["schema_version"]) {
        return Err(LoweringError::native(
            "deck.construction handler requires schema_version 1",
        ));
    }
    if exact_str(&map["event"], "deck.construction event")? != DECK_CONSTRUCTION_EVENT {
        return Err(LoweringError::native(
            "deck.construction handler event mismatch",
        ));
    }
    let handler_id = exact_str(&map["handler_id"], "deck.construction handler_id")?;
    let fragment = map["fragment"].as_object().ok_or_else(|| {
        LoweringError::native("deck.construction fragment must be a JSON object")
    })?;
    if !exact_keys(fragment, FRAGMENT_KEYS) {
        return Err(LoweringError::native(
            "deck.construction fragment has unexpected or missing keys",
        ));
    }
    let fragment_kind = exact_str(&fragment["kind"], "deck.construction fragment.kind")?;
    let value = fragment["value"].as_object().ok_or_else(|| {
        LoweringError::native("deck.construction fragment.value must be a JSON object")
    })?;

    let rule = match handler_id {
        HANDLER_COPY_LIMIT => {
            if fragment_kind != "deck_copy_limit" {
                return Err(LoweringError::native(format!(
                    "deck.construction.copy-limit.v1 fragment.kind mismatch: {fragment_kind:?}"
                )));
            }
            if !exact_keys(value, COPY_LIMIT_VALUE_KEYS) {
                return Err(LoweringError::native(
                    "deck.construction copy-limit value has unexpected or missing keys",
                ));
            }
            let card_name = exact_str(&value["card_name"], "deck.construction card_name")?;
            if card_name != ctx.record.name {
                return Err(LoweringError::native(format!(
                    "deck.construction card_name {card_name:?} does not match card {:?}",
                    ctx.record.name
                )));
            }
            let maximum = parse_maximum(&value["maximum"])?;
            DeckConstructionRule::copy_limit(card_name.to_owned(), maximum)
        }
        HANDLER_DESIGNATED => {
            if fragment_kind != "designated_construction" {
                return Err(LoweringError::native(format!(
                    "deck.construction.designated.v1 fragment.kind mismatch: {fragment_kind:?}"
                )));
            }
            if !exact_keys(value, DESIGNATED_VALUE_KEYS) {
                return Err(LoweringError::native(
                    "deck.construction designated value has unexpected or missing keys",
                ));
            }
            let grant = parse_grant(&value["grant"])?;
            DeckConstructionRule::designated(grant)
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported deck.construction handler_id {other:?}"
            )));
        }
    };

    rule.validate().map_err(LoweringError::native)?;
    Ok(rule)
}

/// Lowers a single `event == "deck.construction"` ability envelope into a
/// validated [`DeckConstructionRule`]. Returns `Ok(None)` when the ability is not
/// a supported closed static deck-construction rule.
pub(crate) fn lower_deck_construction_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<DeckConstructionRule>> {
    if ability.event != DECK_CONSTRUCTION_EVENT {
        return Ok(None);
    }
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "deck.construction rule requires schema-v6",
        ));
    }
    if ability.active_zone != "deck" {
        return Ok(None);
    }
    if !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Ok(None);
    }
    if ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler) = ability.handlers[0].as_object() else {
        return Err(LoweringError::native(
            "deck.construction handler must be a JSON object",
        ));
    };
    lower_handler(ctx, handler).map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn make_ability(handler: Value) -> AbilityIR {
        AbilityIR {
            key: "static:front:n1".to_owned(),
            ability_id: "static:front:n1".to_owned(),
            event: DECK_CONSTRUCTION_EVENT.to_owned(),
            active_zone: "deck".to_owned(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_unlimited_and_finite_copy_limits() {
        let program = CardProgram::default();
        for (name, maximum) in [
            ("Persistent Petitioners", None),
            ("Relentless Rats", None),
            ("Hare Apparent", None),
            ("Tempest Hawk", None),
            ("Cid, Timeless Artificer", None),
            ("Rat Colony", None),
            ("Seven Dwarves", Some(7)),
            ("Nazgûl", Some(9)),
        ] {
            let record = CardRecord {
                name: name.to_owned(),
                ..CardRecord::default()
            };
            let ctx = LoweringContext::new(&record, &program, 6);
            let ab = make_ability(json!({
                "event": "deck.construction",
                "handler_id": "deck.construction.copy-limit.v1",
                "schema_version": 1,
                "fragment": {
                    "kind": "deck_copy_limit",
                    "value": {
                        "card_name": name,
                        "maximum": maximum,
                    }
                }
            }));
            let rule = lower_deck_construction_rule(&ctx, &ab)
                .expect("lowering ok")
                .expect("some rule");
            assert_eq!(rule, DeckConstructionRule::copy_limit(name.to_owned(), maximum));
        }
    }

    #[test]
    fn lowers_all_designated_construction_grants() {
        let program = CardProgram::default();
        let record = CardRecord {
            name: "Seluma, Light of Aysen".to_owned(),
            ..CardRecord::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        for (raw, expected) in [
            ("unbounded_maximum", ConstructionGrant::UnboundedMaximum),
            ("land", ConstructionGrant::Land),
            ("angel", ConstructionGrant::Angel),
            ("phyrexian", ConstructionGrant::Phyrexian),
            ("aura", ConstructionGrant::Aura),
            ("artifact_creature_or_equipment", ConstructionGrant::ArtifactCreatureOrEquipment),
            ("large_creature", ConstructionGrant::LargeCreature),
            ("shared_spell_color", ConstructionGrant::SharedSpellColor),
        ] {
            let ab = make_ability(json!({
                "event": "deck.construction",
                "handler_id": "deck.construction.designated.v1",
                "schema_version": 1,
                "fragment": {
                    "kind": "designated_construction",
                    "value": { "grant": raw }
                }
            }));
            let rule = lower_deck_construction_rule(&ctx, &ab)
                .expect("lowering ok")
                .expect("some rule");
            assert_eq!(rule, DeckConstructionRule::designated(expected));
        }
    }

    #[test]
    fn rejects_invalid_deck_construction_envelopes() {
        let program = CardProgram::default();
        let record = CardRecord {
            name: "Seven Dwarves".to_owned(),
            ..CardRecord::default()
        };
        let v5 = LoweringContext::new(&record, &program, 5);
        let ab = make_ability(json!({
            "event": "deck.construction",
            "handler_id": "deck.construction.copy-limit.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "deck_copy_limit",
                "value": { "card_name": "Seven Dwarves", "maximum": 7 }
            }
        }));
        assert!(lower_deck_construction_rule(&v5, &ab).is_err());

        let v6 = LoweringContext::new(&record, &program, 6);
        for bad_max in [json!(0), json!(-1), json!(7.0), json!("7"), json!(true)] {
            let bad = make_ability(json!({
                "event": "deck.construction",
                "handler_id": "deck.construction.copy-limit.v1",
                "schema_version": 1,
                "fragment": {
                    "kind": "deck_copy_limit",
                    "value": { "card_name": "Seven Dwarves", "maximum": bad_max }
                }
            }));
            assert!(lower_deck_construction_rule(&v6, &bad).is_err());
        }

        let mismatch = make_ability(json!({
            "event": "deck.construction",
            "handler_id": "deck.construction.copy-limit.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "deck_copy_limit",
                "value": { "card_name": "Nazgûl", "maximum": 9 }
            }
        }));
        assert!(lower_deck_construction_rule(&v6, &mismatch).is_err());

        let mut wrong_zone = ab.clone();
        wrong_zone.active_zone = "battlefield".to_owned();
        assert_eq!(lower_deck_construction_rule(&v6, &wrong_zone).unwrap(), None);

        let unknown_grant = make_ability(json!({
            "event": "deck.construction",
            "handler_id": "deck.construction.designated.v1",
            "schema_version": 1,
            "fragment": {
                "kind": "designated_construction",
                "value": { "grant": "planeswalker" }
            }
        }));
        assert!(lower_deck_construction_rule(&v6, &unknown_grant).is_err());
    }
}
