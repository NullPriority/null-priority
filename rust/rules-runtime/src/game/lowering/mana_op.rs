//! Lower `op: "mana"` effect instructions into `Operation::AddMana`.
//!
//! Strictly validates the closed JSON envelope, WUBRGC color symbols, positive fixed
//! or supported `AmountExpr` dynamic amounts, expiration boundaries (`end_of_step`,
//! `end_of_combat`, `end_of_turn`), and spend restrictions without card-name dispatch
//! or silent fallbacks.
//!
//! Fail-closed boundaries matching the current artifact contract:
//! - `Operation::AddMana` carries no player/recipient field, so `player: "$context.player"`
//!   fails closed until a recipient field is added.
//! - Unsupported dynamic amount descriptors fail closed via
//!   `quantities::lower_amount_with_bindings`.

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{ManaRetention, Operation};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{CardType, ManaColor, ManaSpendRestriction, TokenDefinition};

use super::context::{LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str};
use super::quantities::lower_amount_with_bindings;

const ALLOWED_KEYS: &[&str] = &[
    "op",
    "player",
    "color",
    "amount",
    "source",
    "retain_until",
    "spend_restriction",
    "_runtime_source",
];

const REQUIRED_KEYS: &[&str] = &["op", "player", "color", "amount"];

/// Lower a single `op: "mana"` effect instruction into `Operation::AddMana`.
pub(super) fn lower_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "`mana` instruction requires schema version 6+",
        ));
    }
    if !targets.is_empty() {
        return Err(LoweringError::native(
            "`mana` instruction does not accept targets",
        ));
    }

    validate_keys(map)?;

    let op = exact_str(&map["op"], "mana.op")?;
    if op != "mana" {
        return Err(LoweringError::native(format!(
            "expected op `mana`, got `{op}`"
        )));
    }

    validate_player(&map["player"])?;
    validate_source(map.get("source"))?;

    let color = parse_mana_color(&map["color"])?;
    let amount = lower_mana_amount(ctx, &map["amount"])?;
    let retain_until = parse_retention(map.get("retain_until"))?;
    let spend_restriction = parse_spend_restriction(map.get("spend_restriction"))?;

    let operation = Operation::AddMana {
        color,
        amount,
        retain_until,
        spend_restriction,
        recipient: None,
    };
    operation
        .validate()
        .map_err(|error| LoweringError::native(format!("invalid mana operation: {error}")))?;
    Ok(operation)
}

fn validate_keys(map: &Map<String, Value>) -> LoweringResult<()> {
    for key in REQUIRED_KEYS {
        if !map.contains_key(*key) {
            return Err(LoweringError::native(format!(
                "`mana` instruction is missing required field `{key}`"
            )));
        }
    }
    for key in map.keys() {
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "`mana` instruction contains unknown field `{key}`"
            )));
        }
    }
    Ok(())
}

fn validate_player(raw: &Value) -> LoweringResult<()> {
    match exact_str(raw, "mana.player")? {
        "$controller" => Ok(()),
        "$context.player" => Err(LoweringError::native(
            "`mana` instruction player `$context.player` requires a recipient field on Operation::AddMana",
        )),
        other => Err(LoweringError::native(format!(
            "unsupported `mana` instruction player `{other}`"
        ))),
    }
}

fn validate_source(raw: Option<&Value>) -> LoweringResult<()> {
    match raw {
        None | Some(Value::Null) => Ok(()),
        Some(value) => match exact_str(value, "mana.source")? {
            "$source" => Ok(()),
            other => Err(LoweringError::native(format!(
                "unsupported `mana` instruction source `{other}`"
            ))),
        },
    }
}

fn parse_mana_color(raw: &Value) -> LoweringResult<ManaColor> {
    match exact_str(raw, "mana.color")? {
        "W" => Ok(ManaColor::White),
        "U" => Ok(ManaColor::Blue),
        "B" => Ok(ManaColor::Black),
        "R" => Ok(ManaColor::Red),
        "G" => Ok(ManaColor::Green),
        "C" => Ok(ManaColor::Colorless),
        other => Err(LoweringError::native(format!(
            "unsupported `mana` instruction color `{other}` (expected one of W, U, B, R, G, C)"
        ))),
    }
}

fn lower_mana_amount(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<AmountExpr> {
    if raw.is_number() {
        let value = exact_i32(raw, "mana.amount")?;
        if value <= 0 {
            return Err(LoweringError::native(format!(
                "`mana` instruction amount must be positive, got {value}"
            )));
        }
        return Ok(AmountExpr::Fixed(value));
    }

    if !raw.is_object() {
        return Err(LoweringError::native(
            "`mana` instruction amount must be a positive integer or typed AmountExpr object",
        ));
    }

    let amount = lower_amount_with_bindings(raw, None, None, ctx.schema_version).map_err(|err| {
        LoweringError::native(format!(
            "unsupported dynamic `mana` instruction amount: {}",
            err.message
        ))
    })?;

    match &amount {
        AmountExpr::Fixed(value) if *value <= 0 => Err(LoweringError::native(format!(
            "`mana` instruction amount must be positive, got {value}"
        ))),
        AmountExpr::Captured(BoundAmountRef::AnnouncedX) => Err(LoweringError::native(
            "`mana` instruction does not support `cast_x_effect_amount`",
        )),
        AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => Err(LoweringError::native(
            "`mana` instruction does not support `CommittedCastManaValue`",
        )),
        _ => Ok(amount),
    }
}

fn parse_retention(raw: Option<&Value>) -> LoweringResult<ManaRetention> {
    match raw {
        None | Some(Value::Null) => Ok(ManaRetention::EndOfStep),
        Some(value) => match exact_str(value, "mana.retain_until")? {
            "end_of_step" => Ok(ManaRetention::EndOfStep),
            "end_of_combat" => Ok(ManaRetention::EndOfCombat),
            "end_of_turn" => Ok(ManaRetention::EndOfTurn),
            other => Err(LoweringError::native(format!(
                "unsupported `mana` instruction retain_until `{other}`"
            ))),
        },
    }
}

fn parse_spend_restriction(raw: Option<&Value>) -> LoweringResult<Option<ManaSpendRestriction>> {
    match raw {
        None | Some(Value::Null) => Ok(None),
        Some(value) => {
            let text = exact_str(value, "mana.spend_restriction")?;
            match text {
                "nonartifact_spell_prohibited" => {
                    Ok(Some(ManaSpendRestriction::NonartifactSpellProhibited))
                }
                "creature_spell_only" => Ok(Some(ManaSpendRestriction::CreatureSpellOnly)),
                other if other.starts_with("mana-restriction-v1|") => {
                    parse_v1_spend_restriction(other).map(Some)
                }
                other => Err(LoweringError::native(format!(
                    "unsupported `mana` instruction spend_restriction `{other}`"
                ))),
            }
        }
    }
}

fn parse_v1_spend_restriction(text: &str) -> LoweringResult<ManaSpendRestriction> {
    let clause = text.strip_prefix("mana-restriction-v1|").ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported `mana` instruction spend_restriction `{text}`"
        ))
    })?;
    let Some(raw_types) = clause.strip_prefix("spell.types_any=") else {
        return Err(LoweringError::native(format!(
            "unsupported `mana` instruction spend_restriction clause `{clause}`"
        )));
    };
    if raw_types.is_empty() {
        return Err(LoweringError::native(
            "`mana` instruction spend_restriction `spell.types_any` requires at least one card type",
        ));
    }
    let mut types = Vec::new();
    for raw_type in raw_types.split(',') {
        let card_type = match raw_type {
            "land" => CardType::Land,
            "creature" => CardType::Creature,
            "artifact" => CardType::Artifact,
            "enchantment" => CardType::Enchantment,
            "instant" => CardType::Instant,
            "sorcery" => CardType::Sorcery,
            "planeswalker" => CardType::Planeswalker,
            "battle" => CardType::Battle,
            "kindred" => CardType::Kindred,
            other => {
                return Err(LoweringError::native(format!(
                    "invalid card type `{other}` in `mana` instruction spend_restriction `{text}`"
                )));
            }
        };
        types.push(card_type);
    }
    Ok(ManaSpendRestriction::SpellTypesAny(types))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effect: Value,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![effect],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Creature"
            }
            .to_string(),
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

    fn run_lower(
        event: &str,
        zone: &str,
        schema_version: u16,
        effect: Value,
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![], effect.clone());
        let ctx = LoweringContext::new(&record, &program, schema_version)
            .for_ability(&program.abilities[0])
            .expect("for_ability should succeed");
        let map = effect.as_object().expect("effect must be object");
        let mut derivatives = Vec::new();
        lower_mana(&ctx, map, &[], &mut derivatives)
    }

    #[test]
    fn lowers_dark_ritual_fixed_black_mana() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": 3,
            "source": "$source",
        });
        let op = run_lower("resolve", "stack", 6, effect).expect("Dark Ritual should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Black,
                amount: AmountExpr::Fixed(3),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }
        );
    }

    #[test]
    fn lowers_firebending_end_of_combat_retention() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 2,
            "source": "$source",
            "retain_until": "end_of_combat",
        });
        let op =
            run_lower("creature.attacks", "battlefield", 6, effect).expect("Firebending should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfCombat,
                spend_restriction: None,
                recipient: None,
            }
        );
    }

    #[test]
    fn lowers_end_of_turn_retention_and_nonartifact_restriction() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "C",
            "amount": 1,
            "source": "$source",
            "retain_until": "end_of_turn",
            "spend_restriction": "nonartifact_spell_prohibited",
        });
        let op = run_lower("resolve", "stack", 6, effect)
            .expect("End-of-turn restricted colorless mana should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Colorless,
                amount: AmountExpr::Fixed(1),
                retain_until: ManaRetention::EndOfTurn,
                spend_restriction: Some(ManaSpendRestriction::NonartifactSpellProhibited),
                recipient: None,
            }
        );
    }

    #[test]
    fn lowers_all_wubrgc_colors() {
        let expected = [
            ("W", ManaColor::White),
            ("U", ManaColor::Blue),
            ("B", ManaColor::Black),
            ("R", ManaColor::Red),
            ("G", ManaColor::Green),
            ("C", ManaColor::Colorless),
        ];
        for (symbol, color) in expected {
            let effect = json!({
                "op": "mana",
                "player": "$controller",
                "color": symbol,
                "amount": 1,
                "source": "$source",
            });
            let op = run_lower("resolve", "stack", 6, effect).expect("WUBRGC symbol should lower");
            assert!(matches!(op, Operation::AddMana { color: got, .. } if got == color));
        }
    }

    #[test]
    fn lowers_geosurge_spell_types_any_restriction() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 7,
            "source": "$source",
            "spend_restriction": "mana-restriction-v1|spell.types_any=artifact,creature",
        });
        let op =
            run_lower("resolve", "stack", 6, effect).expect("Geosurge restriction should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(7),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: Some(ManaSpendRestriction::SpellTypesAny(vec![
                    CardType::Artifact,
                    CardType::Creature,
                ])),
                recipient: None,
            }
        );

        let unknown_clause = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 1,
            "source": "$source",
            "spend_restriction": "mana-restriction-v1|spell.colors_any=red",
        });
        assert!(run_lower("resolve", "stack", 6, unknown_clause).is_err());

        let invalid_type = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 1,
            "source": "$source",
            "spend_restriction": "mana-restriction-v1|spell.types_any=artifact,contraption",
        });
        assert!(run_lower("resolve", "stack", 6, invalid_type).is_err());
    }

    #[test]
    fn rejects_context_player_until_recipient_field_exists() {
        let effect = json!({
            "op": "mana",
            "player": "$context.player",
            "color": "G",
            "amount": 1,
            "source": "$source",
        });
        let err = run_lower("step.begin", "battlefield", 6, effect)
            .expect_err("$context.player must fail closed without recipient field");
        assert!(
            err.message.contains("$context.player"),
            "unexpected error: {}",
            err.message
        );
    }

    #[test]
    fn rejects_unknown_spend_restriction() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "U",
            "amount": 1,
            "source": "$source",
            "spend_restriction": "enchantments_only_invalid",
        });
        let err = run_lower("resolve", "stack", 6, effect)
            .expect_err("unknown spend_restriction must be rejected");
        assert!(
            err.message.contains("spend_restriction"),
            "unexpected error: {}",
            err.message
        );
    }

    #[test]
    fn rejects_unknown_fields_and_unsupported_dynamic_amounts() {
        let unknown_field = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 1,
            "source": "$source",
            "extra_flag": true,
        });
        let err = run_lower("resolve", "stack", 6, unknown_field)
            .expect_err("unknown field must be rejected");
        assert!(err.message.contains("extra_flag"));

        let unsupported_amount = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": {
                "kind": "postcombat_opponent_life_loss_mana_amount",
                "schema_version": 1,
            },
            "source": "$source",
        });
        let err = run_lower("step.begin", "battlefield", 6, unsupported_amount)
            .expect_err("unsupported dynamic amount must be rejected");
        assert!(err.message.contains("unsupported dynamic"));
    }

    #[test]
    fn rejects_schema_v5_and_non_positive_amount() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": 3,
            "source": "$source",
        });
        assert!(run_lower("resolve", "stack", 5, effect).is_err());

        let zero_amount = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": 0,
            "source": "$source",
        });
        assert!(run_lower("resolve", "stack", 6, zero_amount).is_err());
    }
}
