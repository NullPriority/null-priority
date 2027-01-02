//! Lower `op: "mana"` effect instructions into `Operation::AddMana`.
//!
//! Strictly validates the closed JSON envelope, WUBRGC color symbols, positive fixed
//! or supported `AmountExpr` dynamic amounts, expiration boundaries (`end_of_step`,
//! `end_of_combat`, `end_of_turn`), and spend restrictions without card-name dispatch
//! or silent fallbacks.
//!
//! Also lowers closed mana-specific dynamic amount descriptors representable on
//! existing V6 `AmountExpr::Query` domains:
//! - `first_main_source_counter_mana_amount` (`QueryDomain::SourceCounter`)
//! - `postcombat_opponent_life_loss_mana_amount`
//!   (`QueryDomain::TurnHistory(TurnMetric::LifeLost { scope: ZoneScope::Opponent })`)
//!
//! `Operation::AddMana` carries no target slot, so ability-level targets passed down
//! to multi-op sequences (e.g. `destroy` + `mana`, `mana` + `damage`) are ignored.
//!
//! Fail-closed boundaries matching the current artifact contract:
//! - Unsupported dynamic amount descriptors fail closed via
//!   `quantities::lower_amount_with_bindings`.
//! - Unsupported `spend_restriction` values fail closed (only
//!   `nonartifact_spell_prohibited`, `creature_spell_only`, and
//!   `mana-restriction-v1|spell.types_any=...` exist on `ManaSpendRestriction`).
//!
//! `player: "$controller"` lowers to `recipient: None`, and
//! `player: "$context.player"` lowers to `recipient: Some(RecipientRef::ContextPlayer)`
//! (admitted by `Operation::AddMana::validate()`).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{ManaRetention, Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::quantity::{
    AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use np_card_program::artifacts::{
    CardType, ManaColor, ManaSpendRestriction, TokenDefinition,
};

use np_lowering_input::context::{
    LoweringContext, LoweringError, LoweringResult, exact_i32, exact_str, is_version_one,
};
use np_lower_queries::quantities::{lower_amount_with_bindings, lower_counter_kind};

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
pub fn lower_mana(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    lower_trigger: crate::LowerTriggerFn<'_>,
    paid_sacrifice_mana_value: crate::PaidSacrificeManaValueFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "`mana` instruction requires schema version 6+",
        ));
    }

    validate_keys(map)?;

    let op = exact_str(&map["op"], "mana.op")?;
    if op != "mana" {
        return Err(LoweringError::native(format!(
            "expected op `mana`, got `{op}`"
        )));
    }

    let recipient = parse_player(&map["player"])?;
    validate_source(map.get("source"))?;

    let color = parse_mana_color(&map["color"])?;
    if map["amount"].get("landfall_subtype_mana").is_some() {
        let ability=ctx.current_ability.ok_or_else(|| LoweringError::native("landfall mana needs the enclosing trigger"))?;
        let valid=serde_json::json!({"op":"mana","player":"$controller","source":"$source","color":"R",
            "amount":{"landfall_subtype_mana":{"schema_version":1,"subtype":"mountain"}}});
        let condition=serde_json::json!({"field":"controller","op":"eq","value":"$source.controller"});
        if valid.as_object()!=Some(map) || !_targets.is_empty()
            || ability.event!="land.enter" || ability.active_zone!="battlefield" || ability.target_schema.is_some()
            || ability.event_condition.as_ref()!=Some(&condition)
            || !matches!(ability.effects.as_slice(),[damage,mana]
                if damage==&serde_json::json!({"op":"damage_each_opponent","source":"$source","amount":1})
                    && mana.as_object()==Some(map))
            || !ability.has_capability("trigger.result.landfall_damage_then_subtype_mana")
            || !ability.has_capability("mana.production.fixed_resolution")
        {
            return Err(LoweringError::native("landfall subtype mana requires its exact original controlled land entry"));
        }
        return Ok(Operation::AddManaForEntryLandSubtype {color,subtype:"mountain".into()});
    }
    let amount = if map["amount"].as_str() == Some("original_attacker_power") {
        use np_card_program::artifacts::quantity::{ObjectRead, PaidObjectCharacteristic};
        use np_card_program::artifacts::{AbilityKind, TriggerEvent};
        use np_card_program::event_spec::{AttackSubject, Subscription, Timing};

        let invalid = || LoweringError::native("retained attacker mana requires a bound attacking source or host");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        if !_targets.is_empty() || map.len() != 6
            || map["player"].as_str() != Some("$controller")
            || map.get("source").and_then(Value::as_str) != Some("$source")
            || map.get("retain_until").and_then(Value::as_str) != Some("end_of_turn")
            || !ability.has_capability("mana.production.retained_attacker_power")
            || !ability.has_capability("mana.production.fixed_resolution")
            || !matches!(lower_trigger(ctx, ability)?,
                Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                    timing: Timing::Attack { subject: AttackSubject::SourceOrAttachedCreature }, ..
                }) }))
        {
            return Err(invalid());
        }
        AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
            characteristic: PaidObjectCharacteristic::Power,
            read: ObjectRead::CurrentOrDeparture,
        })
    } else if map["amount"].get("origin").and_then(Value::as_str) == Some("paid_sacrifice_mana_value") {
        let invalid = || LoweringError::native("paid sacrifice mana requires its own untargeted resolving spell");
        if !_targets.is_empty()
            || !np_lowering_input::context::is_spell_source(ctx)
            || ctx.has_instruction_children()
            || ctx.current_mode.is_some()
            || map.len() != 5
            || recipient.is_some()
            || map.get("source").and_then(Value::as_str) != Some("$source")
            || !ctx.current_ability.is_some_and(|ability| {
                ability.has_capability("mana.production.fixed_resolution")
                    && matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
            })
        {
            return Err(invalid());
        }
        paid_sacrifice_mana_value(ctx, &map["amount"])?.ok_or_else(invalid)?
    } else {
        lower_mana_amount(ctx, &map["amount"])?
    };
    let retain_until = parse_retention(map.get("retain_until"))?;
    let spend_restriction = if map.get("spend_restriction").and_then(Value::as_str)
        == Some("mana-spend-rule-v2|noncast_payment")
    {
        let invalid = || LoweringError::native("noncast mana requires its exact optional upkeep source");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let condition = serde_json::json!({"all":[
            {"field":"player","op":"eq","value":"$source.controller"},
            {"field":"step","op":"eq","value":"upkeep"}
        ]});
        let parent = serde_json::json!({"op":"offer_optional_effect","player":"$controller",
            "effects":[Value::Object(map.clone())]});
        if ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.target_schema.is_some() || !_targets.is_empty()
            || ability.event_condition.as_ref() != Some(&condition)
            || !ability.has_capability("mana.spend.noncast_payment")
            || !ability.has_capability("mana.production.fixed_resolution")
            || !ability.has_capability("effect.choice.optional_fixed")
            || ability.effects.as_slice() != [parent]
            || color != ManaColor::Colorless || amount != AmountExpr::Fixed(2)
            || retain_until != ManaRetention::EndOfStep || recipient.is_some()
            || map.get("source").and_then(Value::as_str) != Some("$source")
        {
            return Err(invalid());
        }
        Some(ManaSpendRestriction::NoncastPayment)
    } else {
        parse_spend_restriction(map.get("spend_restriction"))?
    };

    let operation = Operation::AddMana {
        color,
        amount,
        retain_until,
        spend_restriction,
        recipient,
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

fn parse_player(raw: &Value) -> LoweringResult<Option<RecipientRef>> {
    match exact_str(raw, "mana.player")? {
        "$controller" => Ok(None),
        "$context.player" => Ok(Some(RecipientRef::ContextPlayer)),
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

    let Some(obj) = raw.as_object() else {
        return Err(LoweringError::native(
            "`mana` instruction amount must be a positive integer or typed AmountExpr object",
        ));
    };

    if let Some(amount) = lower_special_mana_amount(ctx, obj)? {
        return Ok(amount);
    }

    let amount =
        lower_amount_with_bindings(raw, None, None, ctx.schema_version).map_err(|err| {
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

fn lower_special_mana_amount(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Option<AmountExpr>> {
    let Some(kind_value) = map.get("kind") else {
        return Ok(None);
    };
    let Some(kind) = kind_value.as_str() else {
        return Ok(None);
    };
    match kind {
        "first_main_source_counter_mana_amount" => {
            if map.len() != 3 || !map.contains_key("schema_version") || !map.contains_key("counter")
            {
                return Err(LoweringError::native(
                    "`first_main_source_counter_mana_amount` requires exact fields `kind`, `schema_version`, `counter`",
                ));
            }
            if !is_version_one(&map["schema_version"]) {
                return Err(LoweringError::native(
                    "`first_main_source_counter_mana_amount` requires `schema_version: 1`",
                ));
            }
            let counter_name = exact_str(&map["counter"], "mana.amount.counter")?;
            let counter = lower_counter_kind(counter_name, ctx.schema_version)?;
            Ok(Some(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::SourceCounter { counter },
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }))
        }
        "postcombat_opponent_life_loss_mana_amount" => {
            if map.len() != 2 || !map.contains_key("schema_version") {
                return Err(LoweringError::native(
                    "`postcombat_opponent_life_loss_mana_amount` requires exact fields `kind`, `schema_version`",
                ));
            }
            if !is_version_one(&map["schema_version"]) {
                return Err(LoweringError::native(
                    "`postcombat_opponent_life_loss_mana_amount` requires `schema_version: 1`",
                ));
            }
            Ok(Some(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                        scope: ZoneScope::Opponent,
                    }),
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }))
        }
        _ => Ok(None),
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
    const NO_TRIGGER: crate::LowerTriggerFn<'_> = &|_ctx, _ab| Ok(None);
    const NO_PAID_MV: crate::PaidSacrificeManaValueFn<'_> = &|_ctx, _v| Ok(None);

    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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

    #[test]
    #[ignore = "requires np-lowering paid_sacrifice_mana_value callback; verify in np-lowering"]
    fn fixed_color_mana_binds_one_declared_sacrifice_receipt() {
        use np_card_program::artifacts::cost::CostSlotId;
        use np_card_program::artifacts::quantity::PaidObjectCharacteristic;
        let node = json!({"op":"mana", "player":"$controller", "source":"$source", "color":"B",
            "amount":{"binding_id":null, "characteristic":"mana_value", "coefficient":1,
                "history_fact":null, "kind":"scalar_effect_amount", "origin":"paid_sacrifice_mana_value",
                "schema_version":12}});
        let (record, mut program) = make_ctx_data("resolve", "stack", vec![
            "casting.additional_cost.fixed_sacrifice", "mana.production.fixed_resolution",
            "quantity_expression.paid_sacrifice_mana_value", "quantity_expression.scalar_effect_amount",
        ], node);
        program.faces[0].mana_cost = Some("{B}".into());
        let lower = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ability).unwrap()
                .for_instruction(0);
            lower_mana(&ctx, ability.effects[0].as_object().unwrap(), &[], &mut vec![], NO_TRIGGER, NO_PAID_MV)
        };
        assert!(lower(&program).is_err());
        program.abilities[0].cost_schema = Some(json!({"additional_costs":[{
            "schema_version":1, "kind":"sacrifice", "count":1, "choice_field":"sacrifice_cards",
            "predicate":{"zones":["battlefield"], "controller":"$actor",
                "known_to_actor":true, "types_any":["creature"]}
        }]}));
        assert!(matches!(lower(&program), Ok(Operation::AddMana {
            color: ManaColor::Black,
            amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::ManaValue,
            }), .. })));
        program.abilities[0].cost_schema.as_mut().unwrap()["additional_costs"][0]["count"] = json!(2);
        assert!(lower(&program).is_err());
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
        lower_mana(&ctx, map, &[], &mut derivatives, NO_TRIGGER, NO_PAID_MV)
    }

    #[test]
    #[ignore = "requires np-lowering lower_trigger callback; verify in np-lowering"]
    fn retained_attacker_mana_uses_combat_member_and_departure_power() {
        let effect = json!({
            "op": "mana", "player": "$controller", "source": "$source", "color": "G",
            "amount": "original_attacker_power", "retain_until": "end_of_turn",
        });
        let (record, mut program) = make_ctx_data(
            "creature.attacks", "battlefield",
            vec!["mana.production.retained_attacker_power", "mana.production.fixed_resolution"],
            effect.clone(),
        );
        let ability = &mut program.abilities[0];
        ability.coverage.push("current_ability_fragment_required".into());
        ability.event_condition = Some(json!({"any": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
        ]}));
        let ctx = LoweringContext::new(&record, &program, 6).for_ability(&program.abilities[0]).unwrap();
        let lower = |value: &Value| lower_mana(&ctx, value.as_object().unwrap(), &[], &mut vec![], NO_TRIGGER, NO_PAID_MV);
        assert!(matches!(lower(&effect).unwrap(), Operation::AddMana {
            amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                characteristic: np_card_program::artifacts::quantity::PaidObjectCharacteristic::Power,
                read: np_card_program::artifacts::quantity::ObjectRead::CurrentOrDeparture,
            }),
            retain_until: ManaRetention::EndOfTurn, ..
        }));
        let mut bad = effect.clone();
        bad["retain_until"] = json!("end_of_step");
        assert!(lower(&bad).is_err());
        assert!(run_lower("resolve", "stack", 6, effect).is_err());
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
        let op = run_lower("creature.attacks", "battlefield", 6, effect)
            .expect("Firebending should lower");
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
    fn lowers_context_player_recipient() {
        let effect = json!({
            "op": "mana",
            "player": "$context.player",
            "color": "G",
            "amount": 3,
            "source": "$source",
            "retain_until": "end_of_turn",
        });
        let op = run_lower("step.begin", "battlefield", 6, effect)
            .expect("$context.player mana should lower to RecipientRef::ContextPlayer");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Green,
                amount: AmountExpr::Fixed(3),
                retain_until: ManaRetention::EndOfTurn,
                spend_restriction: None,
                recipient: Some(RecipientRef::ContextPlayer),
            }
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
                "kind": "unsupported_dynamic_mana_amount",
                "schema_version": 1,
            },
            "source": "$source",
        });
        let err = run_lower("step.begin", "battlefield", 6, unsupported_amount)
            .expect_err("unsupported dynamic amount must be rejected");
        assert!(err.message.contains("unsupported dynamic"));
    }

    #[test]
    fn lowers_mana_in_targeted_multi_op_ability() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": 2,
            "source": "$source",
        });
        let (record, program) = make_ctx_data("resolve", "stack", vec![], effect.clone());
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .expect("for_ability should succeed");
        let map = effect.as_object().expect("effect must be object");
        let mut derivatives = Vec::new();
        let targets = [TargetRequirement::Player];
        let op = lower_mana(&ctx, map, &targets, &mut derivatives, NO_TRIGGER, NO_PAID_MV)
            .expect("mana in targeted multi-op ability should ignore ability targets");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }
        );
    }

    #[test]
    fn lowers_first_main_source_counter_mana_amount() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": {
                "kind": "first_main_source_counter_mana_amount",
                "schema_version": 1,
                "counter": "charge",
            },
            "source": "$source",
        });
        let op = run_lower("step.begin", "battlefield", 6, effect)
            .expect("Black Market / Altar of Shadows mana amount should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Black,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::SourceCounter {
                            counter:
                                np_card_program::artifacts::instruction::CounterKind::Charge,
                        },
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }
        );

        let bad_version = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": {
                "kind": "first_main_source_counter_mana_amount",
                "schema_version": 2,
                "counter": "charge",
            },
            "source": "$source",
        });
        assert!(run_lower("step.begin", "battlefield", 6, bad_version).is_err());

        let extra_key = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": {
                "kind": "first_main_source_counter_mana_amount",
                "schema_version": 1,
                "counter": "charge",
                "extra": true,
            },
            "source": "$source",
        });
        assert!(run_lower("step.begin", "battlefield", 6, extra_key).is_err());

        let bad_counter = json!({
            "op": "mana",
            "player": "$controller",
            "color": "B",
            "amount": {
                "kind": "first_main_source_counter_mana_amount",
                "schema_version": 1,
                "counter": "nonexistent_counter_xyz",
            },
            "source": "$source",
        });
        assert!(run_lower("step.begin", "battlefield", 6, bad_counter).is_err());
    }

    #[test]
    fn lowers_postcombat_opponent_life_loss_mana_amount() {
        let effect = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": {
                "kind": "postcombat_opponent_life_loss_mana_amount",
                "schema_version": 1,
            },
            "source": "$source",
        });
        let op = run_lower("step.begin", "battlefield", 6, effect)
            .expect("Neheb, the Eternal mana amount should lower");
        assert_eq!(
            op,
            Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeLost {
                            scope: ZoneScope::Opponent,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }
        );

        let bad_version = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": {
                "kind": "postcombat_opponent_life_loss_mana_amount",
                "schema_version": 2,
            },
            "source": "$source",
        });
        assert!(run_lower("step.begin", "battlefield", 6, bad_version).is_err());

        let extra_key = json!({
            "op": "mana",
            "player": "$controller",
            "color": "R",
            "amount": {
                "kind": "postcombat_opponent_life_loss_mana_amount",
                "schema_version": 1,
                "extra": true,
            },
            "source": "$source",
        });
        assert!(run_lower("step.begin", "battlefield", 6, extra_key).is_err());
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
