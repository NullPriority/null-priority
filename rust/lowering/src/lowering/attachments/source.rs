//! Wave 8 `card: { kind: "source_attachment", ... }` descriptor (64 cards).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{LoweringContext, LoweringResult, as_u16, err, str_field};

fn require_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected field `{key}`")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required field `{key}`")));
        }
    }
    Ok(())
}

/// Real, Ring of Valkas, Ring of Xathrid, Vivien's Talent, Nettling Curse).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AttachmentRelation {
    EnchantedObject,
    EquippedObject,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum AttachmentRequiredCardType {
    Creature,
    Permanent,
    Planeswalker,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct SourceAttachmentRef {
    pub(crate) relation: AttachmentRelation,
    pub(crate) required_card_type: AttachmentRequiredCardType,
    pub(crate) required_color: Option<u8>,
    pub(crate) schema_version: u16,
}

fn parse_mana_color_byte(raw: &str) -> Option<u8> {
    match raw {
        "W" => Some(b'W'),
        "U" => Some(b'U'),
        "B" => Some(b'B'),
        "R" => Some(b'R'),
        "G" => Some(b'G'),
        _ => None,
    }
}

/// Strictly validates a `{ "kind": "source_attachment", ... }` descriptor
/// matching the Wave 8 corpus envelope (`schema_version` 1, 2, or 3).
pub(crate) fn parse_source_attachment_ref(val: &Value) -> LoweringResult<SourceAttachmentRef> {
    let map = val
        .as_object()
        .ok_or_else(|| err("source_attachment `card` must be an object"))?;
    if str_field(map, "kind") != Some("source_attachment") {
        return Err(err(
            "structured `card` descriptor requires `kind: \"source_attachment\"`",
        ));
    }
    let sv = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("source_attachment requires integer `schema_version`"))?;
    match sv {
        1 | 2 => {
            require_exact_keys(
                map,
                &["kind", "relation", "required_card_type", "schema_version"],
            )?;
        }
        3 => {
            require_exact_keys(
                map,
                &[
                    "kind",
                    "relation",
                    "required_card_type",
                    "required_color",
                    "schema_version",
                ],
            )?;
        }
        other => {
            return Err(err(format!(
                "source_attachment has unsupported `schema_version` {other} (expected 1, 2, or 3)"
            )));
        }
    }

    let relation = match str_field(map, "relation") {
        Some("enchanted_object") => AttachmentRelation::EnchantedObject,
        Some("equipped_object") => AttachmentRelation::EquippedObject,
        Some(other) => {
            return Err(err(format!(
                "source_attachment has unsupported `relation` `{other}`"
            )));
        }
        None => {
            return Err(err("source_attachment requires string `relation`"));
        }
    };

    let required_card_type = match str_field(map, "required_card_type") {
        Some("creature") => AttachmentRequiredCardType::Creature,
        Some("permanent") => AttachmentRequiredCardType::Permanent,
        Some("planeswalker") => AttachmentRequiredCardType::Planeswalker,
        Some(other) => {
            return Err(err(format!(
                "source_attachment has unsupported `required_card_type` `{other}`"
            )));
        }
        None => {
            return Err(err(
                "source_attachment requires string `required_card_type`",
            ));
        }
    };

    let required_color = if sv == 3 {
        let color_str = str_field(map, "required_color")
            .ok_or_else(|| err("source_attachment v3 requires string `required_color`"))?;
        let byte = parse_mana_color_byte(color_str).ok_or_else(|| {
            err(format!(
                "source_attachment has invalid `required_color` `{color_str}`"
            ))
        })?;
        Some(byte)
    } else {
        None
    };

    Ok(SourceAttachmentRef {
        relation,
        required_card_type,
        required_color,
        schema_version: sv,
    })
}

/// Fail-closed Wave 8 handler for instructions whose `card` field is a
/// validated `source_attachment` object (64 commander-legal cards).
///
/// `artifacts/instruction.rs` currently encodes `ModifyTarget`, `AddCounters`,
/// `Regenerate`, `UntapTarget`, and `GrantDeclarationRestriction` strictly
/// with an announced `target: u8` slot and has no `SourceAttachment` target
/// reference variant (nor attached-object operation variants). Rather than
/// silently dropping the attachment filter or forging a target slot, this
/// validates the descriptor and returns the exact missing-variant diagnostic.
pub(crate) fn lower_source_attachment_card_gap_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "source_attachment `card` instruction requires schema_version >= 6",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "source_attachment `card` instruction cannot bind additional announced targets",
        ));
    }
    let op = str_field(map, "op").ok_or_else(|| err("instruction requires string `op`"))?;
    let card = map
        .get("card")
        .ok_or_else(|| err("source_attachment handler requires field `card`"))?;
    let attachment = parse_source_attachment_ref(card)?;

    let missing_variant = match op {
        "modify_stats_until_end_of_turn" => {
            "Operation::ModifyAttached (e.g. Adventuring Gear, Keldon Mantle)"
        }
        "place_counters" => {
            "Operation::AddCountersToAttached (e.g. Shape of the Wiitigo, Ring of Valkas, Vivien's Talent)"
        }
        "regenerate" => "Operation::RegenerateAttached (e.g. Keldon Mantle, Ring of Xathrid)",
        "untap" => "Operation::UntapAttached (e.g. Freed from the Real, Silken Strength, Sting)",
        "grant_declaration_restriction_until_end_of_turn" => {
            "Operation::GrantAttachedDeclarationRestriction (e.g. Nettling Curse)"
        }
        other => {
            return Err(err(format!(
                "source_attachment `card` is not supported on opcode `{other}`"
            )));
        }
    };

    Err(err(format!(
        "opcode `{op}` with `card.kind = source_attachment` (relation={:?}, required_card_type={:?}, required_color={:?}, sv={}) requires new {missing_variant} variant in `artifacts/instruction.rs`",
        attachment.relation,
        attachment.required_card_type,
        attachment.required_color,
        attachment.schema_version,
    )))
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn wave8_source_attachment_validates_all_shapes_and_rejects_malformed() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("activate", "battlefield", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Adventuring Gear (equipped_object, permanent, sv=2)
        let adventuring_gear = parse_obj(json!({
            "op": "modify_stats_until_end_of_turn",
            "power": 2,
            "toughness": 2,
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "permanent",
                "schema_version": 2
            }
        }));
        let err_ag = lower_source_attachment_card_gap_w8(&ctx, &adventuring_gear, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_ag.contains("Operation::ModifyAttached"));

        // Keldon Mantle (enchanted_object, creature, sv=1, regenerate)
        let keldon_regen = parse_obj(json!({
            "op": "regenerate",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        let err_km = lower_source_attachment_card_gap_w8(&ctx, &keldon_regen, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_km.contains("Operation::RegenerateAttached"));

        // Ring of Valkas (equipped_object, creature, required_color: "R", sv=3)
        let ring = parse_obj(json!({
            "op": "place_counters",
            "amount": 1,
            "counter": "+1/+1",
            "source": "$source",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "required_color": "R",
                "schema_version": 3
            }
        }));
        let err_rv = lower_source_attachment_card_gap_w8(&ctx, &ring, &[], &mut derivs)
            .unwrap_err()
            .message;
        assert!(err_rv.contains("Operation::AddCountersToAttached"));
        assert!(err_rv.contains("Some(82)"));

        // Vivien's Talent (planeswalker)
        let vivien = json!({
            "kind": "source_attachment",
            "relation": "enchanted_object",
            "required_card_type": "planeswalker",
            "schema_version": 1
        });
        assert_eq!(
            parse_source_attachment_ref(&vivien)
                .unwrap()
                .required_card_type,
            AttachmentRequiredCardType::Planeswalker
        );

        // Adjacent rejects: v3 missing required_color, v1 extra key, bad relation, bad card type, v5 ctx
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 3
            }))
            .is_err()
        );
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
                "extra": true
            }))
            .is_err()
        );
        assert!(
            parse_source_attachment_ref(&json!({
                "kind": "source_attachment",
                "relation": "fortified_object",
                "required_card_type": "land",
                "schema_version": 1
            }))
            .is_err()
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(
            lower_source_attachment_card_gap_w8(&ctx_v5, &keldon_regen, &[], &mut derivs).is_err()
        );
    }
}
