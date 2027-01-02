//! Lowering for `cast_targeted_graveyard_spell` onto `Operation::CastTargetedGraveyardSpell`.
//!
//! Reuses `graveyard_graveyard_hand_ext::parse_cast_targeted_graveyard_spell` for strict
//! schema validation and lowers all 14 solo_native Commander-legal shapes:
//! - Impulsivity, Memory Plunder, Arcane Heist, Chancellor of the Spires, Dreadhorde Arcanist
//! - Victor Timely, Scholar of the Lost Trove, Seifer Almasy, The Dawning Archaic,
//!   Goblin Dark-Dwellers, Daring Waverider, Efreet Flamepainter
//! - Torrential Gearhulk
//! - Horde of Notions
//! - Sword of Once and Future (untargeted after `surveil 2`)
//! - Quistis Trepe (paid, mana of any type)
//! - Conduit of Worlds (paid, first spell this turn + cast lock)
//!
//! Deferred non-solo shapes (`paid_attack_graveyard_cast_version` / Bilbo,
//! `per_opponent_cast` / Diluvian Primordial) fail closed cleanly.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::CardType;
use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    GraveyardSpellExile, GraveyardSpellOwner, GraveyardSpellPayment, GraveyardSpellSource,
    Operation,
};

use crate::cast_permissions::graveyard_graveyard_hand_ext::{
    CastOwnerRelation, CastTargetedGraveyardModifier, OwnedTriggerCastScope,
    parse_cast_targeted_graveyard_spell,
};
use np_lowering_input::context::{LoweringContext, LoweringResult, err};

fn lower_owner_relation(owner: CastOwnerRelation) -> GraveyardSpellOwner {
    match owner {
        CastOwnerRelation::You => GraveyardSpellOwner::You,
        CastOwnerRelation::Opponent => GraveyardSpellOwner::Opponent,
        CastOwnerRelation::Any => GraveyardSpellOwner::Any,
    }
}

fn lower_exile_policy(exile_on_graveyard: bool) -> GraveyardSpellExile {
    if exile_on_graveyard {
        GraveyardSpellExile::SpellToGraveyard
    } else {
        GraveyardSpellExile::None
    }
}

fn instant_sorcery() -> Vec<CardType> {
    vec![CardType::Instant, CardType::Sorcery]
}

fn artifact_instant_sorcery() -> Vec<CardType> {
    vec![CardType::Artifact, CardType::Instant, CardType::Sorcery]
}

/// Lower one `cast_targeted_graveyard_spell` instruction node onto
/// `Operation::CastTargetedGraveyardSpell`.
pub fn lower_cast_targeted_graveyard_spell(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_cast_targeted_graveyard_spell(map)?;
    let owner = lower_owner_relation(spec.owner_relation);

    if spec.has_target_card && targets.len() != 1 {
        return Err(err(format!(
            "`cast_targeted_graveyard_spell` with card=\"$target.0\" requires exactly 1 target, got {}",
            targets.len()
        )));
    }
    if !spec.has_target_card && !targets.is_empty() {
        return Err(err(format!(
            "`cast_targeted_graveyard_spell` without `card` must be untargeted, got {} targets",
            targets.len()
        )));
    }

    let mut payment = GraveyardSpellPayment::WithoutManaCost;
    let mut exile_on_graveyard = lower_exile_policy(spec.exile_on_graveyard);
    let mut mana_value_max = None;
    let mut types_any = Vec::new();
    let mut subtype = None;
    let mut allow_land_play = false;

    let source = match spec.modifier {
        CastTargetedGraveyardModifier::None => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` without a modifier requires card=\"$target.0\"",
                ));
            }
            types_any = instant_sorcery();
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::OwnedTriggerScope(scope) => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with owned_trigger_cast_scope requires card=\"$target.0\"",
                ));
            }
            match scope {
                OwnedTriggerCastScope::InstantSorcery => {
                    types_any = instant_sorcery();
                }
                OwnedTriggerCastScope::InstantSorceryMv3 => {
                    types_any = instant_sorcery();
                    mana_value_max = Some(3);
                }
                OwnedTriggerCastScope::InstantSorceryMv4 => {
                    types_any = instant_sorcery();
                    mana_value_max = Some(4);
                }
                OwnedTriggerCastScope::ArtifactInstantSorceryMv4 => {
                    types_any = artifact_instant_sorcery();
                    mana_value_max = Some(4);
                }
                OwnedTriggerCastScope::ArtifactInstantSorceryExileNonpermanent => {
                    types_any = artifact_instant_sorcery();
                    exile_on_graveyard = if spec.exile_on_graveyard {
                        GraveyardSpellExile::NonpermanentSpellToGraveyard
                    } else {
                        GraveyardSpellExile::None
                    };
                }
            }
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::ManaValueMaximum(max_mv) => {
            if spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with mana_value_maximum must be untargeted",
                ));
            }
            types_any = instant_sorcery();
            mana_value_max = Some(max_mv);
            GraveyardSpellSource::ChooseFromGraveyard {
                types_any: instant_sorcery(),
                mana_value_max: Some(max_mv),
            }
        }
        CastTargetedGraveyardModifier::OwnedEntryInstantVersion1 => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with owned_entry_instant_cast_version requires card=\"$target.0\"",
                ));
            }
            types_any = vec![CardType::Instant];
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::OwnGraveyardPlaySubtype(sub) => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with own_graveyard_play_subtype requires card=\"$target.0\"",
                ));
            }
            subtype = Some(sub.to_ascii_lowercase());
            allow_land_play = true;
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::AnyTypePaidCastVersion1 => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with any_type_paid_cast_version requires card=\"$target.0\"",
                ));
            }
            payment = GraveyardSpellPayment::PaidAnyManaType;
            types_any = instant_sorcery();
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::FirstPaidCastVersion1 => {
            if !spec.has_target_card {
                return Err(err(
                    "`cast_targeted_graveyard_spell` with first_paid_cast_version requires card=\"$target.0\"",
                ));
            }
            payment = GraveyardSpellPayment::FirstSpellThisTurnPaid;
            types_any = vec![
                CardType::Artifact,
                CardType::Battle,
                CardType::Creature,
                CardType::Enchantment,
                CardType::Planeswalker,
            ];
            GraveyardSpellSource::Target { slot: 0 }
        }
        CastTargetedGraveyardModifier::PaidAttackVersion1 => {
            return Err(err(
                "`cast_targeted_graveyard_spell` paid_attack_graveyard_cast_version=1 (Bilbo) is deferred outside w7_038",
            ));
        }
        CastTargetedGraveyardModifier::PerOpponentCast => {
            return Err(err(
                "`cast_targeted_graveyard_spell` per_opponent_cast (Diluvian Primordial) requires grouped multi-opponent targets",
            ));
        }
    };

    let op = Operation::CastTargetedGraveyardSpell {
        source,
        owner,
        payment,
        exile_on_graveyard,
        mana_value_max,
        types_any,
        subtype,
        allow_land_play,
    };
    op.validate()
        .map_err(|error| err(format!("invalid CastTargetedGraveyardSpell: {error}")))?;
    Ok(op)
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::ObjectPredicate;
    use np_game_types::object::Zone;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test JSON must be an object")
    }

    fn gy_target() -> TargetRequirement {
        TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Instant, CardType::Sorcery],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }
    }

    fn make_ctx() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:trigger:front:n1".to_string(),
            ability_id: "card-1:trigger:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "permanent.enter.self".to_string(),
            active_zone: "battlefield".to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            capability_dependencies: vec![],
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: vec![],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature".to_string(),
            mana_cost: Some("{3}{R}".to_string()),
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
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn lowers_impulsivity_and_memory_plunder() {
        let (rec, prog) = make_ctx();
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let impulsivity = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "any",
            "player": "$controller"
        });
        assert_eq!(
            lower_cast_targeted_graveyard_spell(&ctx, as_map(&impulsivity), &[gy_target()], &mut derivs)
                .unwrap(),
            Operation::CastTargetedGraveyardSpell {
                source: GraveyardSpellSource::Target { slot: 0 },
                owner: GraveyardSpellOwner::Any,
                payment: GraveyardSpellPayment::WithoutManaCost,
                exile_on_graveyard: GraveyardSpellExile::SpellToGraveyard,
                mana_value_max: None,
                types_any: vec![CardType::Instant, CardType::Sorcery],
                subtype: None,
                allow_land_play: false,
            }
        );

        let memory_plunder = json!({
            "card": "$target.0",
            "exile_on_graveyard": false,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "opponent",
            "player": "$controller"
        });
        assert_eq!(
            lower_cast_targeted_graveyard_spell(
                &ctx,
                as_map(&memory_plunder),
                &[gy_target()],
                &mut derivs
            )
            .unwrap(),
            Operation::CastTargetedGraveyardSpell {
                source: GraveyardSpellSource::Target { slot: 0 },
                owner: GraveyardSpellOwner::Opponent,
                payment: GraveyardSpellPayment::WithoutManaCost,
                exile_on_graveyard: GraveyardSpellExile::None,
                mana_value_max: None,
                types_any: vec![CardType::Instant, CardType::Sorcery],
                subtype: None,
                allow_land_play: false,
            }
        );
    }

    #[test]
    fn lowers_owned_trigger_scopes_and_scholar_nonpermanent_exile() {
        let (rec, prog) = make_ctx();
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let victor = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_trigger_cast_scope": "artifact_instant_sorcery_mv4",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&victor), &[gy_target()], &mut derivs)
            .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                owner: GraveyardSpellOwner::You,
                exile_on_graveyard: GraveyardSpellExile::SpellToGraveyard,
                mana_value_max: Some(4),
                types_any,
                ..
            } => assert_eq!(
                types_any,
                vec![CardType::Artifact, CardType::Instant, CardType::Sorcery]
            ),
            other => panic!("unexpected op: {other:?}"),
        }

        let scholar = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_trigger_cast_scope": "artifact_instant_sorcery_exile_nonpermanent",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&scholar), &[gy_target()], &mut derivs)
            .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                exile_on_graveyard: GraveyardSpellExile::NonpermanentSpellToGraveyard,
                mana_value_max: None,
                ..
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        let dark_dwellers = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_trigger_cast_scope": "instant_sorcery_mv3",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(
            &ctx,
            as_map(&dark_dwellers),
            &[gy_target()],
            &mut derivs,
        )
        .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                mana_value_max: Some(3),
                types_any,
                ..
            } => assert_eq!(types_any, vec![CardType::Instant, CardType::Sorcery]),
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn lowers_sword_quistis_conduit_torrential_and_horde() {
        let (rec, prog) = make_ctx();
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let sword = json!({
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&sword), &[], &mut derivs).unwrap() {
            Operation::CastTargetedGraveyardSpell {
                source: GraveyardSpellSource::ChooseFromGraveyard { mana_value_max: Some(2), .. },
                exile_on_graveyard: GraveyardSpellExile::SpellToGraveyard,
                ..
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        let quistis = json!({
            "any_type_paid_cast_version": 1,
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "any",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&quistis), &[gy_target()], &mut derivs)
            .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                payment: GraveyardSpellPayment::PaidAnyManaType,
                exile_on_graveyard: GraveyardSpellExile::SpellToGraveyard,
                ..
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        let conduit = json!({
            "card": "$target.0",
            "exile_on_graveyard": false,
            "first_paid_cast_version": 1,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&conduit), &[gy_target()], &mut derivs)
            .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                payment: GraveyardSpellPayment::FirstSpellThisTurnPaid,
                exile_on_graveyard: GraveyardSpellExile::None,
                ..
            } => {}
            other => panic!("unexpected op: {other:?}"),
        }

        let torrential = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_entry_instant_cast_version": 1,
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(
            &ctx,
            as_map(&torrential),
            &[gy_target()],
            &mut derivs,
        )
        .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                types_any,
                exile_on_graveyard: GraveyardSpellExile::SpellToGraveyard,
                ..
            } => assert_eq!(types_any, vec![CardType::Instant]),
            other => panic!("unexpected op: {other:?}"),
        }

        let horde = json!({
            "card": "$target.0",
            "exile_on_graveyard": false,
            "op": "cast_targeted_graveyard_spell",
            "own_graveyard_play_subtype": "elemental",
            "owner_relation": "you",
            "player": "$controller"
        });
        match lower_cast_targeted_graveyard_spell(&ctx, as_map(&horde), &[gy_target()], &mut derivs)
            .unwrap()
        {
            Operation::CastTargetedGraveyardSpell {
                subtype: Some(sub),
                allow_land_play: true,
                exile_on_graveyard: GraveyardSpellExile::None,
                ..
            } => assert_eq!(sub, "elemental"),
            other => panic!("unexpected op: {other:?}"),
        }
    }

    #[test]
    fn rejects_deferred_variants_and_target_mismatches() {
        let (rec, prog) = make_ctx();
        let ctx = LoweringContext::new(&rec, &prog, 6)
            .for_ability(&prog.abilities[0])
            .unwrap();
        let mut derivs = Vec::new();
        let bilbo = json!({
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "paid_attack_graveyard_cast_version": 1,
            "player": "$controller"
        });
        assert!(lower_cast_targeted_graveyard_spell(&ctx, as_map(&bilbo), &[], &mut derivs).is_err());

        let diluvian = json!({
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "opponent",
            "per_opponent_cast": true,
            "player": "$controller"
        });
        assert!(lower_cast_targeted_graveyard_spell(&ctx, as_map(&diluvian), &[], &mut derivs).is_err());

        let missing_target = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "any",
            "player": "$controller"
        });
        assert!(
            lower_cast_targeted_graveyard_spell(&ctx, as_map(&missing_target), &[], &mut derivs)
                .is_err()
        );
    }
}
