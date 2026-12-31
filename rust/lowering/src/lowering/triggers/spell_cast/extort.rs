#![allow(dead_code)]

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
use _np_rules_native::game::artifacts::{ManaColor, ManaCost, TokenDefinition};

use crate::lowering::context::{
    LoweringContext, LoweringResult, err, exact_keys as has_exact_keys, exact_str, exact_u64,
};
use crate::lowering::input::AbilityIR;

const EXTORT_KEYS: &[&str] = &["op", "player", "schema_version", "source", "stage"];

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
// 2. EXTORT (CR 702.101a) — 15 blocked_native / 18 corpus nodes
// ===========================================================================

/// Typed specification for the CR 702.101a `extort` opcode envelope emitted by
/// `extort-cast-payment-transfer-v1`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct ExtortSpec {
    pub(crate) schema_version: u64,
    pub(crate) player: String,
    pub(crate) source: String,
    pub(crate) stage: String,
}

/// Strictly parse and validate an `extort` instruction envelope.
pub(crate) fn parse_extort_spec(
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
pub(crate) fn validate_extort_trigger_ability(ability: &AbilityIR) -> LoweringResult<()> {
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
pub(crate) fn build_extort_drain_body() -> Operation {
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
pub(crate) fn build_extort_single_color_payment(color: ManaColor) -> LoweringResult<Operation> {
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

/// `OPCODE_TABLE`-compatible handler for `extort` (CR 702.101a).
///
/// Validates the exact closed corpus envelope (schema v6+, untargeted) and
/// lowers to `Operation::Extort`.
#[allow(dead_code)]
pub(crate) fn lower_extort(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let _spec = parse_extort_spec(ctx, map, targets)?;
    Ok(Operation::Extort)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    const COVERAGE_FRAGMENT: &str = "current_ability_fragment_required";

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
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);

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
        assert!(
            build_extort_single_color_payment(ManaColor::White)
                .unwrap()
                .validate()
                .is_ok()
        );
        assert!(
            build_extort_single_color_payment(ManaColor::Black)
                .unwrap()
                .validate()
                .is_ok()
        );
        assert!(build_extort_single_color_payment(ManaColor::Blue).is_err());

        // Full extort lowering emits Operation::Extort after closed envelope validation.
        let mut derivs = Vec::new();
        assert_eq!(
            lower_extort(&ctx, as_map(&payload), &[], &mut derivs).unwrap(),
            Operation::Extort
        );
        assert!(parse_extort_spec(&ctx, as_map(&payload), &[TargetRequirement::Player]).is_err());
    }
}
