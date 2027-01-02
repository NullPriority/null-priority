//! Phase-out permanent instruction lowerer split verbatim from `w7_inst_exile_phase.rs`.

use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, require_v6, str_field};


fn require_allowed_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}


fn is_battlefield_permanent_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => true,
        TargetRequirement::Object { predicate } => predicate.zones == [Zone::Battlefield],
        TargetRequirement::ObjectAlternatives { predicates } => {
            !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
        }
        _ => false,
    }
}


fn is_resolving_ability(ctx: &LoweringContext<'_>) -> bool {
    let Some(ability) = ctx.current_ability else {
        return false;
    };
    let event = ability.event.as_str();
    event.starts_with("saga.chapter.")
        || matches!(
            event,
            "resolve"
                | "activate"
                | "permanent.enter"
                | "permanent.enter.self"
                | "permanent.leave"
                | "permanent.leave.self"
                | "permanent.die.self"
                | "permanent.graveyard.self"
                | "permanent.turned_face_up"
                | "permanent.attack.self"
                | "permanent.tap.self"
                | "artifact.enter"
                | "creature.enter"
                | "creature.dies"
                | "creature.dies.self"
                | "creature.attacks"
                | "creature.blocks"
                | "land.enter"
                | "spell.cast"
                | "spell.cast.self"
                | "combat.damage.player"
                | "combat.damage.self"
                | "damage.dealt"
                | "damage.dealt.self"
                | "step.begin"
                | "step.upkeep"
                | "step.end"
                | "card.cycled.self"
                | "card.drawn"
                | "card.second_draw"
                | "card.discarded"
                | "card.leave_graveyard"
                | "life.gained"
                | "object.became_target"
        )
}


/// Strict schema-v6 lowerer for `phase_out_permanent`.
///
/// Lowers single-target battlefield permanent `$target.0` to
/// [`Operation::PhaseOutPermanent`], and `subject: "source"` /
/// `"$source.zone_object"` (e.g. *Blink Dog*, dist=17) to
/// [`Operation::PhaseOutSource`] (schema v6 gated, admitted in
/// `effects/admission.rs`).
pub(crate) fn lower_phase_out_permanent_v6(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_v6(ctx, "phase_out_permanent")?;
    if !is_resolving_ability(ctx) {
        return Err(err(
            "phase_out_permanent requires a resolving ability frame",
        ));
    }
    require_allowed_keys(
        map,
        &["op", "schema_version", "subject", "card"],
        "phase_out_permanent",
    )?;
    let subject = str_field(map, "subject")
        .or_else(|| str_field(map, "card"))
        .ok_or_else(|| err("phase_out_permanent missing required `subject` or `card` field"))?;
    if subject == "source" || subject == "$source.zone_object" {
        if !targets.is_empty() {
            return Err(err(
                "phase_out_permanent on source does not accept targets",
            ));
        }
        let op = Operation::PhaseOutSource;
        op.validate()
            .map_err(|e| err(format!("invalid PhaseOutSource operation: {}", e.detail)))?;
        return Ok(op);
    }
    if subject != "$target.0" || targets.len() != 1 || !is_battlefield_permanent_target(&targets[0])
    {
        return Err(err(
            "phase_out_permanent lowering requires `$target.0` targeting one battlefield permanent",
        ));
    }
    Ok(Operation::PhaseOutPermanent { target: 0 })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx(
        schema_version: u16,
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        effects: Vec<Value>,
        mode: Option<u8>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card:{event}:front:n0"),
            ability_id: format!("card:{event}:front:n0"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let _ = (schema_version, mode);
        (record, program)
    }

    #[test]
    fn phase_out_accepts_target0_and_rejects_source() {
        let target_node =
            json!({ "op": "phase_out_permanent", "subject": "$target.0", "schema_version": 1 });
        let source_node =
            json!({ "op": "phase_out_permanent", "subject": "source", "schema_version": 1 });
        let (r, p) = make_ctx(
            6,
            "activate",
            "battlefield",
            vec![],
            vec![target_node.clone()],
            None,
        );
        let base = LoweringContext::new(&r, &p, 6);
        let ctx = base
            .for_ability(&p.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut d = Vec::new();
        assert_eq!(
            lower_phase_out_permanent_v6(
                &ctx,
                target_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .unwrap(),
            Operation::PhaseOutPermanent { target: 0 }
        );
        assert_eq!(
            lower_phase_out_permanent_v6(&ctx, source_node.as_object().unwrap(), &[], &mut d)
                .unwrap(),
            Operation::PhaseOutSource
        );
        assert!(
            lower_phase_out_permanent_v6(
                &ctx,
                source_node.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut d
            )
            .is_err()
        );
    }
}
