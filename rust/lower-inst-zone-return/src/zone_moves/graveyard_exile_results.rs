//! Closed graveyard selection and commit-dependent result clauses.

use np_lowering_input::{
    context::{LoweringContext, LoweringResult, err},
    input::AbilityIR,
};
use np_card_program::artifacts::{
    Operation, TargetGroup, TargetRequirement, instruction::{GraveyardExileCopies, GraveyardExileLife},
};
use serde_json::{Value, json};

#[derive(Clone, Copy)]
pub enum Outcome {
    Life(GraveyardExileLife),
    Clue,
}

impl Outcome {
    fn group(self) -> TargetGroup {
        match self {
            Self::Life(outcome) => outcome.target_group(),
            Self::Clue => TargetGroup::graveyard_cards_up_to(1),
        }
    }

    fn extra_caps(self) -> &'static [&'static str] {
        match self {
            Self::Life(_) => &["life.change.effect"],
            Self::Clue => &["token.creation.fixed_definition", "zone.draw.library_to_hand",
                "trigger.subscription.fixed_multi_event"],
        }
    }
}

pub fn outcome(ability: &AbilityIR) -> Option<Outcome> {
    let [effect] = ability.effects.as_slice() else { return None };
    if effect["op"] != "exile_public_graveyard_targets" || ability.active_zone != "battlefield" {
        return None;
    }
    match (ability.event.as_str(), effect.pointer("/followup/scope")?.as_str()?,
        effect.pointer("/followup/outcome")?.as_str()?) {
        ("permanent.enter.self", "up_to_one", "drain_two_once") => Some(Outcome::Life(GraveyardExileLife::DrainTwoIfCreature)),
        ("activate" | "saga.chapter.2", "up_to_two", "gain_one_per_creature") => Some(Outcome::Life(GraveyardExileLife::GainOnePerCreature)),
        ("permanent.enter", "up_to_one", "create_one_clue") => Some(Outcome::Clue),
        _ => None,
    }
}

pub fn target_group(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, schema: &Value,
) -> LoweringResult<TargetGroup> {
    let outcome = outcome(ability).ok_or_else(|| err("graveyard exile lacks its exact life clause"))?;
    let group = outcome.group();
    if ctx.schema_version < 6 || schema != &json!({
        "categories":["card"],"owner_relation":"any","up_to":group.count.fixed_maximum(),"zones":["graveyard"]
    }) || !ability.modes.is_empty() || ![
        "card.exile.public_graveyard", "card.exile.public_graveyard_targeted_outcomes",
        "resolution.effect.fixed_homogeneous_target_set", "target.revalidate_resolution",
    ].into_iter().chain(outcome.extra_caps().iter().copied()).all(|capability| ability.has_capability(capability))
    {
        return Err(err("graveyard exile result requires its exact public target group"));
    }
    Ok(group)
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    flat: &[TargetRequirement],
    groups: &[TargetGroup],
    derivatives: &mut Vec<np_card_program::artifacts::TokenDefinition>,
    lower_fixed_token: fn(
        &LoweringContext<'_>,
        &Value,
    ) -> LoweringResult<np_card_program::artifacts::TokenDefinition>,
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("graveyard exile result lacks its source"))?;
    let outcome = outcome(ability).ok_or_else(|| err("graveyard exile lacks its exact life clause"))?;
    let (scope, rider, maximum) = match outcome {
        Outcome::Life(GraveyardExileLife::DrainTwoIfCreature) => ("up_to_one", "drain_two_once", 1),
        Outcome::Life(GraveyardExileLife::GainOnePerCreature) => ("up_to_two", "gain_one_per_creature", 2),
        Outcome::Clue => ("up_to_one", "create_one_clue", 1),
        Outcome::Life(GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource) =>
            return Err(err("optional graveyard exile requires an announced target")),
    };
    let expected = json!({
        "op":"exile_public_graveyard_targets", "cards":"$targets", "maximum_targets":maximum,
        "followup":{"outcome":rider,"schema_version":1,"scope":scope}
    });
    let schema = ability.target_schema.as_ref().ok_or_else(|| err("graveyard exile result lacks targets"))?;
    let group = target_group(ctx, ability, schema)?;
    if ctx.current_mode.is_some() || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || ability.effects.as_slice() != std::slice::from_ref(&expected) || effect != &expected
        || !flat.is_empty() || groups != [group]
    {
        return Err(err("graveyard exile result differs from its source or group"));
    }
    match outcome {
        Outcome::Life(outcome) => Ok(Operation::ExileGraveyardGroupWithLife { outcome }),
        Outcome::Clue => {
            let token = json!({
                "op":"create_token","controller":"$controller","quantity":1,"name":"Clue Token",
                "characteristics":{"activated_ability_profile":"two_sac_draw_card_v1",
                    "display_text":"{2}, Sacrifice this token: Draw a card.",
                    "literal_token_name_version":1,"type_line":"Token Artifact — Clue"}
            });
            let definition = lower_fixed_token(ctx, &token)?;
            let token = np_lower_tokens::tokens::register_token(derivatives, definition);
            Ok(Operation::ExileGraveyardGroupForClue { token })
        }
    }
}

pub fn copies(ability: &AbilityIR) -> Option<GraveyardExileCopies> {
    let [effect] = ability.effects.as_slice() else { return None };
    if effect["op"] != "exile_public_graveyard_card_for_token" {
        return None;
    }
    match (ability.event.as_str(), ability.active_zone.as_str(), effect.pointer("/result/schema_version")?.as_u64()?) {
        ("activate", "battlefield", 2) => Some(GraveyardExileCopies::OneZombie),
        ("step.begin", "battlefield", 3) => Some(GraveyardExileCopies::OptionalDemon),
        ("resolve", "stack", 4) => Some(GraveyardExileCopies::AnnouncedZombies),
        _ => None,
    }
}

pub fn copy_group(
    ctx: &LoweringContext<'_>, ability: &AbilityIR, schema: &Value,
) -> LoweringResult<TargetGroup> {
    let copies = copies(ability).ok_or_else(|| err("exile copies require an exact public graveyard source"))?;
    let mut expected = json!({
        "categories": ["card"], "owner_relation": "any", "types_any": ["creature"], "zones": ["graveyard"]
    });
    match copies {
        GraveyardExileCopies::OneZombie => expected["count"] = json!(1),
        GraveyardExileCopies::OptionalDemon => expected["up_to"] = json!(1),
        GraveyardExileCopies::AnnouncedZombies => {
            expected["owner_relation"] = json!("you");
            expected["count_parameter"] = json!({"parameter":"x","schema_version":1,"selection":"exact"});
        }
    }
    if ctx.schema_version < 6 || schema != &expected || !ability.modes.is_empty()
        || !["card.exile.public_graveyard", "card.exile.public_graveyard_fixed_creature_token",
            "target.revalidate_resolution", "token.creation.fixed_copy"]
        .into_iter().all(|capability| ability.has_capability(capability))
        || match copies {
            GraveyardExileCopies::OneZombie | GraveyardExileCopies::OptionalDemon =>
                !ability.has_capability("card.exile.public_graveyard_token_copy"),
            GraveyardExileCopies::AnnouncedZombies =>
                !ability.has_capability("card.exile.announced_own_graveyard_zombie_copy_set")
                || !ability.has_capability("target.cardinality.mana_announced_x")
                || !ability.has_capability("token.creation.quantity_replacement"),
        }
    {
        return Err(err("exile copy requires its exact creature target scope and provenance"));
    }
    Ok(copies.target_group())
}

pub fn lower_copies(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    flat: &[TargetRequirement],
    groups: &[TargetGroup],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("exile copy lacks its source"))?;
    let copies = copies(ability).ok_or_else(|| err("unrepresented exile copy"))?;
    let (version, size, subtype) = match copies {
        GraveyardExileCopies::OneZombie => (2, 4, "zombie"),
        GraveyardExileCopies::OptionalDemon => (3, 5, "demon"),
        GraveyardExileCopies::AnnouncedZombies => (4, 4, "zombie"),
    };
    let mut expected = json!({
        "op": "exile_public_graveyard_card_for_token",
        "result": {
            "schema_version": version,
            "copy_spec": {
                "cleanup": "none", "keyword_duration": "zone_object", "origin": "event_object",
                "schema_version": 1, "temporary_keywords": [],
                "exception": {
                    "schema_version": 1, "add_ability_fragments": [], "add_card_types": [],
                    "add_keywords": [], "add_subtypes": [], "colors": ["B"],
                    "creature_subtypes": [subtype], "power": size, "toughness": size,
                    "remove_legendary": false
                }
            }
        }
    });
    if copies == GraveyardExileCopies::AnnouncedZombies {
        expected["cards"] = json!("$targets");
        expected["result"]["copy_membership"] = json!("committed_exiles");
    } else {
        expected["card"] = json!("$target.0");
    }
    if ctx.current_mode.is_some() || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        || effect != &expected || !flat.is_empty()
        || groups != [copy_group(ctx, ability, ability.target_schema.as_ref()
            .ok_or_else(|| err("exile copy missing its target declaration"))?)?]
    {
        return Err(err("exile copy changed its committed target set or printed exception"));
    }
    Ok(Operation::ExileGraveyardGroupForCopies { copies })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

    #[test]
    fn graveyard_exile_results_keep_the_printed_group_and_result_bounds() {
        for (event, scope, rider, maximum, expected) in [
            ("permanent.enter.self", "up_to_one", "drain_two_once", 1, Some(GraveyardExileLife::DrainTwoIfCreature)),
            ("activate", "up_to_two", "gain_one_per_creature", 2, Some(GraveyardExileLife::GainOnePerCreature)),
            ("saga.chapter.2", "up_to_two", "gain_one_per_creature", 2, Some(GraveyardExileLife::GainOnePerCreature)),
            ("permanent.enter", "up_to_one", "create_one_clue", 1, None),
        ] {
            let effect = json!({
                "op":"exile_public_graveyard_targets","cards":"$targets","maximum_targets":maximum,
                "followup":{"schema_version":1,"scope":scope,"outcome":rider}
            });
            let ability = AbilityIR {
                key: format!("test:{event}"), ability_id: format!("test:{event}"),
                face_id: Some("front".into()), event: event.into(), active_zone: "battlefield".into(),
                target_schema: Some(json!({"categories":["card"],"owner_relation":"any",
                    "up_to":maximum,"zones":["graveyard"]})),
                effects: vec![effect.clone()],
                capability_dependencies: [
                    "card.exile.public_graveyard", "card.exile.public_graveyard_targeted_outcomes",
                    "life.change.effect", "resolution.effect.fixed_homogeneous_target_set",
                    "target.revalidate_resolution", "token.creation.fixed_definition",
                    "zone.draw.library_to_hand", "trigger.subscription.fixed_multi_event",
                ].map(str::to_owned).to_vec(),
                ..Default::default()
            };
            let program = CardProgram {
                oracle_id: "test".into(), faces: vec![FaceIR { face_id: "front".into(), ..Default::default() }],
                abilities: vec![ability], ..Default::default()
            };
            let record = CardRecord { oracle_id: "test".into(), ..Default::default() };
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            let groups = [TargetGroup::graveyard_cards_up_to(maximum)];
            let mut derivatives = Vec::new();
            let lower_clue_token = |ctx: &LoweringContext<'_>, _raw: &Value| {
                Ok(np_card_program::artifacts::TokenDefinition {
                    id: format!("{}:clue", ctx.record.oracle_id),
                    parent_card: ctx.record.oracle_id.clone(),
                    parent_ability: ctx.current_ability.map(|a| a.ability_id.clone()).unwrap_or_default(),
                    instruction_path: None,
                    definition_sha256: "0".repeat(64),
                    name: "Clue Token".into(),
                    card_types: vec![np_card_program::artifacts::CardType::Artifact],
                    legendary: false,
                    subtypes: vec!["clue".into()],
                    colors: Vec::new(),
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    abilities: Vec::new(),
                })
            };
            let lowered = lower(&ctx, &effect, &[], &groups, &mut derivatives, lower_clue_token).unwrap();
            match expected {
                Some(outcome) => assert_eq!(lowered, Operation::ExileGraveyardGroupWithLife { outcome }),
                None => {
                    let [token] = derivatives.as_slice() else { panic!("expected exactly one Clue"); };
                    assert_eq!(token.subtypes, ["clue"]);
                    assert_eq!(lowered, Operation::ExileGraveyardGroupForClue { token: token.id.clone() });
                }
            }
            let mut wrong_owner = groups[0].clone();
            wrong_owner.same_owner = true;
            assert!(lower(&ctx, &effect, &[], &[wrong_owner], &mut Vec::new(), lower_clue_token).is_err());
        }
    }
}
