//! Validate the paired as-drawn reveal and linked cast descriptors (CR 702.94).

use np_card_program::artifacts::ManaCost;
use serde_json::{Value, json};

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, has_exact_keys};
use np_lower_costs::costs::{checked_mana_vector, parse_printed_mana_cost};
use np_lowering_input::input::AbilityIR;

pub const REVEAL: &str = "draw.miracle_reveal";
pub const CAST: &str = "card.draw.miracle_revealed.self";

const CAPABILITIES: &[&str] = &[
    "casting.miracle.fixed_mana",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
    "zone.draw.reveal_as_drawn",
];

#[derive(Debug, Eq, PartialEq)]
pub enum MiraclePrice {
    Intrinsic { mana: ManaCost, x_units: u8 },
    HandEnchantmentDiscount { generic: u16 },
}

fn descriptor(ability: &AbilityIR) -> LoweringResult<&Value> {
    let reject = || LoweringError::native("malformed Miracle source descriptor");
    let [handler] = ability.handlers.as_slice() else {
        return Err(reject());
    };
    let map = has_exact_keys(
        handler,
        &[
            "event",
            "handler_id",
            "schema_version",
            "requires_complete_card_program",
            "cost",
        ],
        "Miracle handler",
    )?;
    let expected_id = match ability.event.as_str() {
        REVEAL if ability.effects.is_empty() => "action.draw.miracle-reveal.v1",
        CAST if ability.effects == [json!({"op":"miracle_cast_choice","cost":&map["cost"]})] => {
            "casting.miracle.trigger.v1"
        }
        _ => return Err(reject()),
    };
    if map["event"].as_str() != Some(ability.event.as_str())
        || map["handler_id"].as_str() != Some(expected_id)
        || map["schema_version"].as_u64() != Some(1)
        || map["requires_complete_card_program"].as_bool() != Some(true)
        || ability.trust_level != "trusted"
        || ability.requires_arbiter
        || ability.destination.is_some()
        || !ability.modes.is_empty()
        || [
            &ability.target_schema,
            &ability.cost_schema,
            &ability.event_condition,
            &ability.trigger_limit,
        ]
        .into_iter()
        .any(|value| value.as_ref().is_some_and(|value| !value.is_null()))
        || !CAPABILITIES
            .iter()
            .all(|capability| ability.has_capability(capability))
    {
        return Err(reject());
    }
    Ok(&map["cost"])
}

pub fn validate_pair(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<MiraclePrice> {
    let reject =
        || LoweringError::native("Miracle must pair reveal and cast on the same printed clause");
    let face = ctx.face.ok_or_else(reject)?;
    let source_line = ability
        .source_line()
        .filter(|line| *line > 0)
        .ok_or_else(reject)?;
    let span = ability.provenance.get("source_span").ok_or_else(reject)?;
    if ctx.schema_version < 6 || ability.resolved_face_id() != Some(face.face_id.as_str()) {
        return Err(reject());
    }
    let other_event = if ability.event == REVEAL {
        CAST
    } else {
        REVEAL
    };
    let mut siblings = ctx.program.abilities.iter().filter(|candidate| {
        candidate.event == other_event
            && candidate.resolved_face_id() == ability.resolved_face_id()
            && candidate.provenance.get("source_span") == Some(span)
    });
    let sibling = siblings.next().ok_or_else(reject)?;
    if siblings.next().is_some() || sibling.key == ability.key {
        return Err(reject());
    }
    let raw = descriptor(ability)?;
    if descriptor(sibling)? != raw {
        return Err(reject());
    }
    let (reveal, cast) = if ability.event == REVEAL {
        (ability, sibling)
    } else {
        (sibling, ability)
    };
    let printed = face
        .oracle_text
        .lines()
        .nth(source_line as usize - 1)
        .ok_or_else(reject)?
        .trim();
    if cast.active_zone != "hand" {
        return Err(reject());
    }
    if raw == &json!({"enchantment_in_hand_discount":4}) {
        let Some(remainder) = printed.strip_prefix(
            "Each enchantment card in your hand has miracle. Its miracle cost is equal to its mana cost reduced by {4}.",
        ) else { return Err(reject()) };
        if reveal.active_zone != "battlefield"
            || !matches!(
                remainder,
                "" | " (You may cast a card for its miracle cost when you draw it if it's the first card you drew this turn.)"
            )
        {
            return Err(reject());
        }
        return Ok(MiraclePrice::HandEnchantmentDiscount { generic: 4 });
    }
    if reveal.active_zone != "all"
        || face.face_id != "front"
        || !same_role(ctx, reveal, "static", source_line)
        || !same_role(ctx, cast, "trigger", source_line)
    {
        return Err(reject());
    }
    let cost = has_exact_keys(
        raw,
        &["schema_version", "cost_text", "mana_cost"],
        "Miracle price",
    )?;
    let text = cost["cost_text"].as_str().ok_or_else(reject)?;
    let Some(remainder) = printed
        .strip_prefix("Miracle ")
        .and_then(|line| line.strip_prefix(text))
    else {
        return Err(reject());
    };
    if !matches!(
        remainder,
        "" | " (You may cast this card for its miracle cost when you draw it if it's the first card you drew this turn.)"
    ) {
        return Err(reject());
    }
    let (mana, symbolic) = parse_printed_mana_cost(Some(text))?;
    if mana != checked_mana_vector(&cost["mana_cost"], false, "Miracle price")? {
        return Err(reject());
    }
    let x_units = match (cost["schema_version"].as_u64(), symbolic.as_slice()) {
        (Some(1), []) => 0,
        (Some(2), [symbol])
            if symbol == "X"
                && ability.has_capability("quantity_expression.declared_effect_amount")
                && sibling.has_capability("quantity_expression.declared_effect_amount") =>
        {
            1
        }
        _ => return Err(reject()),
    };
    Ok(MiraclePrice::Intrinsic { mana, x_units })
}

pub fn reveal_source_slot(
    card: &np_card_program::artifacts::CardDefinition,
    reveal: &np_lowering_input::context::AbilityFinding,
    findings: &[np_lowering_input::context::AbilityFinding],
    version: u16,
) -> Result<np_card_program::artifacts::projection::ProjectionSourceSlot, String> {
    use np_lowering_input::context::CardStatus;
    use np_card_program::artifacts::{AbilityKind, CastPermission, projection};

    let invalid = || {
        format!(
            "{}: Miracle reveal {} lacks its checked same-face cast route",
            card.id, reveal.key
        )
    };
    let face = reveal.face_id.as_deref().ok_or_else(invalid)?;
    let line = reveal.line.ok_or_else(invalid)?;
    let (trigger, spell) =
        projection::miracle_source_members(card, &reveal.key, face, line, version)
            .ok_or_else(invalid)?;
    let AbilityKind::CastPermission {
        permission: CastPermission::Miracle { x_units, .. },
    } = trigger.kind
    else {
        return Err(invalid());
    };
    let mut capabilities = CAPABILITIES.to_vec();
    if x_units != 0 {
        capabilities.push("quantity_expression.declared_effect_amount");
        capabilities.sort_unstable();
    }
    let template = if x_units == 0 {
        "miracle-fixed-mana-reveal-v1"
    } else {
        "miracle-announced-x-reveal-v1"
    };
    let key = format!("static:{face}:n{line}");
    if reveal.status != CardStatus::Lowered
        || reveal.ability_id != key
        || reveal.event != REVEAL
        || reveal.active_zone != "all"
        || reveal.template_id.as_deref() != Some(template)
        || reveal.capabilities != capabilities
        || reveal.handler_ids != ["action.draw.miracle-reveal.v1"]
        || reveal.native_kind.is_some()
        || !reveal.native_ops.is_empty()
        || !reveal.effect_ops.is_empty()
        || !reveal.keywords.is_empty()
        || !reveal.qualified_keyword_tags.is_empty()
    {
        return Err(invalid());
    }
    let mut matching = findings.iter().filter(|finding| finding.key == trigger.id);
    let cast = matching.next().ok_or_else(invalid)?;
    if matching.next().is_some()
        || cast.status != CardStatus::Lowered
        || cast.ability_id != format!("trigger:{face}:n{line}")
        || cast.face_id != reveal.face_id
        || cast.line != Some(line)
        || cast.event != CAST
        || cast.active_zone != "hand"
        || cast.template_id.as_deref() != Some("miracle-linked-cast-trigger-v1")
        || cast.capabilities != capabilities
        || cast.handler_ids != ["casting.miracle.trigger.v1"]
        || cast.native_kind.as_deref() != Some("cast_permission")
        || !cast.native_ops.is_empty()
        || cast.effect_ops != ["miracle_cast_choice"]
        || !cast.keywords.is_empty()
        || !cast.qualified_keyword_tags.is_empty()
    {
        return Err(invalid());
    }
    let digest = |program: &np_card_program::artifacts::AbilityDefinition| {
        let raw = serde_json::to_value(program).map_err(|_| invalid())?;
        projection::canonical_json_sha256(&raw, "").map_err(|_| invalid())
    };
    Ok(projection::ProjectionSourceSlot {
        key: reveal.key.clone(),
        face_id: face.into(),
        source_line: Some(line),
        representation: projection::ProjectionSlotRepresentation::MiracleAsDrawnReveal {
            trigger: trigger.id.clone(),
            trigger_wire_sha256: digest(trigger)?,
            spell_wire_sha256: digest(spell)?,
        },
    })
}

fn same_role(ctx: &LoweringContext<'_>, ability: &AbilityIR, role: &str, line: u32) -> bool {
    let local = format!("{role}:front:n{line}");
    ability.ability_id == local && ability.key == format!("{}:{local}", ctx.record.oracle_id)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    fn fixture() -> (CardRecord, CardProgram) {
        let price = json!({"schema_version":2, "cost_text":"{X}{W}{W}",
            "mana_cost":{"W":2,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":0}});
        let oracle_id = "3deaae29-c134-4115-89e8-381d1c02ac56";
        let ability = |event: &str, id: &str, zone: &str, effects| {
            let role = if event == REVEAL { "static" } else { "trigger" };
            let ability_id = format!("{role}:front:n2");
            AbilityIR {
                key: format!("{oracle_id}:{ability_id}"),
                ability_id,
                event: event.into(),
                active_zone: zone.into(),
                trust_level: "trusted".into(),
                face_id: Some("front".into()),
                capability_dependencies: CAPABILITIES
                    .iter()
                    .copied()
                    .chain(["quantity_expression.declared_effect_amount"])
                    .map(str::to_owned)
                    .collect(),
                handlers: vec![json!({"event":event,"handler_id":id,"schema_version":1,
                "cost":price,"requires_complete_card_program":true})],
                effects,
                provenance: json!({"source_span":{"line":2,"start":10,"end":40}}),
                ..AbilityIR::default()
            }
        };
        let record = CardRecord {
            oracle_id: oracle_id.into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text: "Effect.\nMiracle {X}{W}{W}".into(),
                ..FaceIR::default()
            }],
            abilities: vec![
                ability(REVEAL, "action.draw.miracle-reveal.v1", "all", vec![]),
                ability(
                    CAST,
                    "casting.miracle.trigger.v1",
                    "hand",
                    vec![json!({"op":"miracle_cast_choice","cost":price})],
                ),
            ],
            ..CardProgram::default()
        };
        (record, program)
    }

    #[test]
    fn miracle_pair_pins_face_clause_price_and_x() {
        let (record, mut program) = fixture();
        let validate = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6);
            validate_pair(&ctx, &program.abilities[0])
        };
        assert_eq!(
            validate(&program).unwrap(),
            MiraclePrice::Intrinsic {
                mana: ManaCost {
                    generic: 0,
                    colored: [2, 0, 0, 0, 0, 0]
                },
                x_units: 1,
            }
        );
        program.abilities[1].handlers[0]["cost"]["mana_cost"]["W"] = json!(1);
        assert!(validate(&program).is_err());
        let (_, mut program) = fixture();
        program.abilities[1].provenance["source_span"]["line"] = json!(1);
        assert!(validate(&program).is_err());
        let (_, mut program) = fixture();
        program.abilities[1].key = program.abilities[1].key.replace(":trigger:", ":static:");
        assert!(validate(&program).is_err());
        let (_, mut program) = fixture();
        program.abilities[1].face_id = Some("back".into());
        assert!(validate(&program).is_err());
    }
}
