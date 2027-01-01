//! Same-face binding of static Convoke, Improvise, and Delve grants.
use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::{
    AbilityKind, static_payment::StaticCastPaymentGrant as Grant,
};
use serde_json::json;

pub(crate) fn lower(ctx: &LoweringContext<'_>, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    let bad =
        || err("static spell payment grant differs from its pinned printed face, scope, or origin");
    let face = ctx.face.ok_or_else(bad)?;
    let (start, end, line) = super::source_span(ability).ok_or_else(bad)?;
    let text = if ctx.record.layout == "transform" && ctx.is_current_face(ability) {
        let mut matching = ctx.record.faces.iter().filter(|printed| printed.face_id == face.face_id);
        let printed = matching.next().ok_or_else(bad)?;
        let text = printed.oracle_text.as_str();
        let hash = ring::digest::digest(&ring::digest::SHA256, text.as_bytes());
        let actual = hash.as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        if matching.next().is_some() || text.is_empty() || printed.name != face.name
            || (!face.oracle_text.is_empty() && face.oracle_text != text)
            || face.oracle_text_hash.as_deref() != Some(actual.as_str())
        {
            return Err(bad());
        }
        text
    } else {
        super::verified_front_text(ctx, ability, "Static spell payment grant")?
    };
    let slice = super::char_slice(text, start, end).ok_or_else(bad)?;
    if ctx.schema_version != 6
        || !ctx.is_current_face(ability)
        || line == 0
        || ability.ability_id != format!("static:{}:n{line}", face.face_id)
        || ability.key != format!("{}:{}", ctx.record.oracle_id, ability.ability_id)
        || text.lines()
            .nth(line as usize - 1)
            .map(str::trim)
            != Some(slice.trim())
        || ability.event != "cast.payment.grant"
        || ability.active_zone != "battlefield"
        || ability.requires_arbiter
        || ability.trust_level != "trusted"
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(bad());
    }
    let [handler] = ability.handlers.as_slice() else {
        return Err(bad());
    };
    let printed = super::without_parenthetical_reminder(slice);
    let (grant, kind, origin, required, excluded) = match printed.trim() {
        "Artifact spells you cast have convoke." => (
            Grant::ConvokeArtifact,
            "convoke",
            None,
            Some("artifact"),
            None,
        ),
        "Creature spells you cast have convoke." => (
            Grant::ConvokeCreature,
            "convoke",
            None,
            Some("creature"),
            None,
        ),
        "Noncreature spells you cast have convoke." => (
            Grant::ConvokeNoncreature,
            "convoke",
            None,
            None,
            Some("creature"),
        ),
        "Spells you cast from exile have convoke." => (
            Grant::ConvokeFromExile,
            "convoke",
            Some("exile"),
            None,
            None,
        ),
        "Noncreature spells you cast from exile have convoke." => (
            Grant::ConvokeNoncreatureFromExile,
            "convoke",
            Some("exile"),
            None,
            Some("creature"),
        ),
        "Nonartifact spells you cast have improvise." => (
            Grant::ImproviseNonartifact,
            "improvise",
            None,
            None,
            Some("artifact"),
        ),
        "Noncreature spells you cast have improvise." => (
            Grant::ImproviseNoncreature,
            "improvise",
            None,
            None,
            Some("creature"),
        ),
        "Spells you cast have delve." => (Grant::Delve, "delve", None, None, None),
        _ => return Err(bad()),
    };
    let capability = format!("casting.payment.{kind}");
    let mut expected = json!({
        "handler_id":format!("casting.payment.grant.{kind}.v1"),"event":"cast.payment.grant",
        "schema_version":1,"requires_complete_card_program":true,
        "grant":{"kind":kind,"origin":origin,"predicate":{
            "zones":[],"controller":null,"exclude_ref":null,"include_phased_out":false,
            "owner":null,"known_to_actor":null,"token":null,"tapped":null,"types_all":required.into_iter().collect::<Vec<_>>(),
            "types_any":[],"excluded_types":excluded.into_iter().collect::<Vec<_>>(),"subtypes_all":[],
            "subtypes_any":[],"supertypes_all":[],"colors_all":[],"colors_any":[],"keywords_all":[]
        }}
    });
    // The captured compact predicate omits its neutral subtype disjunction.
    let exact_handler = handler == &expected || {
        expected["grant"]["predicate"].as_object_mut().unwrap().remove("subtypes_any");
        handler == &expected
    };
    if !exact_handler
        || !super::require_exact_capability_set(
            ability,
            &[
                capability.as_str(),
                "continuous.ability.spell_payment_grant",
            ],
        )
    {
        return Err(bad());
    }
    if ctx.record.layout == "transform" && kind != "convoke" {
        return Err(bad());
    }
    Ok(AbilityKind::StaticCastPaymentGrant { grant })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn printed_improvise_grant_binds_the_same_face_predicate_and_capabilities() {
        let text = "Nonartifact spells you cast have improvise. (Your artifacts can help cast those spells. Each artifact you tap after you're done activating mana abilities pays for {1}.)";
        let digest = ring::digest::digest(&ring::digest::SHA256, text.as_bytes());
        let pin = digest.as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        let mut record = CardRecord {
            oracle_id: "grant-fixture".into(),
            layout: "normal".into(),
            oracle_text: text.into(),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id: record.oracle_id.clone(),
            oracle_source_hash: pin.clone(),
            faces: vec![FaceIR {
                face_id: "front".into(),
                oracle_text_hash: Some(pin),
                ..Default::default()
            }],
            abilities: vec![AbilityIR {
                ability_id: "static:front:n1".into(),
                key: "grant-fixture:static:front:n1".into(),
                face_id: Some("front".into()),
                event: "cast.payment.grant".into(),
                active_zone: "battlefield".into(),
                trust_level: "trusted".into(),
                provenance: json!({"source_span":{"line":1,"start":0,"end":text.len()}}),
                capability_dependencies: vec![
                    "casting.payment.improvise".into(),
                    "continuous.ability.spell_payment_grant".into(),
                ],
                handlers: vec![json!({
                    "handler_id":"casting.payment.grant.improvise.v1","event":"cast.payment.grant",
                    "schema_version":1,"requires_complete_card_program":true,
                    "grant":{"kind":"improvise","origin":null,"predicate":{
                        "zones":[],"controller":null,"exclude_ref":null,"include_phased_out":false,
                        "owner":null,"known_to_actor":null,"token":null,"tapped":null,"types_all":[],
                        "types_any":[],"excluded_types":["artifact"],"subtypes_all":[],"subtypes_any":[],
                        "supertypes_all":[],"colors_all":[],"colors_any":[],"keywords_all":[]
                    }}
                })],
                ..Default::default()
            }],
            ..Default::default()
        };
        let check = |record: &CardRecord, program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(record, program, 6)
                .for_ability(ability)
                .unwrap();
            lower(&ctx, ability)
        };
        assert_eq!(
            check(&record, &program).unwrap(),
            AbilityKind::StaticCastPaymentGrant {
                grant: Grant::ImproviseNonartifact
            }
        );
        let mut bad = program.clone();
        bad.abilities[0].handlers[0]["grant"]["predicate"]["excluded_types"] = json!(["creature"]);
        assert!(check(&record, &bad).is_err());
        let mut bad = program.clone();
        bad.abilities[0].capability_dependencies.pop();
        assert!(check(&record, &bad).is_err());
        let mut bad = program.clone();
        bad.oracle_source_hash = "0".repeat(64);
        assert!(check(&record, &bad).is_err());
        let mut bad = program.clone();
        bad.faces[0].oracle_text_hash = Some("0".repeat(64));
        assert!(check(&record, &bad).is_err());
        program.abilities[0].handlers[0]["grant"]["origin"] = json!("hand");
        assert!(check(&record, &program).is_err());
        program.abilities[0].handlers[0]["grant"]["origin"] = serde_json::Value::Null;
        record.oracle_text.push(' ');
        assert!(check(&record, &program).is_err());
    }
}
