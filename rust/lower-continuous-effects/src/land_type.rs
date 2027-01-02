//! Lowering for `continuous.basic_land_type.fixed-setting.v1` (CR 305.7).
//!
//! Handles global, subtype-scoped, and attachment-scoped static abilities that
//! set a land's (or enchanted permanent's) subtype to one or more basic land
//! types:
//! - `nonbasic_lands` (e.g. Blood Moon, Magus of the Moon, Harbinger of the Seas)
//! - `all_mountains` (e.g. Conversion, Glaciers)
//! - `attached_land` (e.g. Evil Presence, Sea's Claim, Lush Growth, Lingering Mirage,
//!   Spreading Seas, Tainted Well)
//! - `attached_colorless_forest_permanent` (e.g. Song of the Dryads)

use serde_json::Value;

use np_lowering_input::context::{LoweringContext, LoweringError, LoweringResult, exact_str};
use np_lowering_input::input::AbilityIR;
use super::EVENT_EVALUATE;
use super::common::{
    ContinuousQualifiers, build_envelope, empty_modifier, has_exact_keys, is_attached_source,
    require_capabilities,
};

use np_card_program::artifacts::continuous::{AttachedFormChange, RecipientBinding};
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::object_predicate::ObjectPredicate;
use np_card_program::artifacts::{AbilityKind, CardType};
use np_game_types::object::Zone;

pub const HANDLER_BASIC_LAND_TYPE_SETTING: &str =
    "continuous.basic_land_type.fixed-setting.v1";
pub const CAP_BASIC_LAND_TYPE_SETTING: &str = "continuous.basic_land_type.fixed_setting";

fn parse_basic_land_types(raw_types: &Value) -> LoweringResult<Vec<BasicLandType>> {
    let entries = raw_types.as_array().ok_or_else(|| {
        LoweringError::native("basic_land_type.setting.basic_types must be an array")
    })?;
    if entries.is_empty() {
        return Err(LoweringError::native(
            "basic_land_type.setting.basic_types cannot be empty",
        ));
    }
    let mut basic_types = Vec::with_capacity(entries.len());
    for entry in entries {
        let name = exact_str(entry, "basic_land_type.setting.basic_types[]")?;
        let parsed = BasicLandType::parse(name).ok_or_else(|| {
            LoweringError::native(format!("unsupported basic land type {name:?}"))
        })?;
        if basic_types.contains(&parsed) {
            return Err(LoweringError::native(format!(
                "duplicate basic land type {name:?}"
            )));
        }
        basic_types.push(parsed);
    }
    Ok(basic_types)
}

pub fn lower_basic_land_type_setting(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &Value,
    is_attached_source_fn: crate::IsAttachedSourceFn<'_>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "basic land type setting requires schema-v6",
        ));
    }
    let env = has_exact_keys(
        handler,
        &["event", "handler_id", "schema_version", "setting"],
        "unsupported basic land type setting handler envelope",
    )?;
    if exact_str(&env["handler_id"], "handler.handler_id")? != HANDLER_BASIC_LAND_TYPE_SETTING
        || exact_str(&env["event"], "handler.event")? != EVENT_EVALUATE
    {
        return Err(LoweringError::native(
            "unsupported basic land type setting handler envelope",
        ));
    }
    require_capabilities(ability, &[CAP_BASIC_LAND_TYPE_SETTING])?;
    let setting = has_exact_keys(
        &env["setting"],
        &["basic_types", "scope"],
        "unsupported basic land type setting payload",
    )?;
    let scope = exact_str(&setting["scope"], "basic_land_type.setting.scope")?;
    let basic_types = parse_basic_land_types(&setting["basic_types"])?;

    let (recipients, form_changes) = match scope {
        "nonbasic_lands" => (
            RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    supertypes_none: vec!["basic".to_owned()],
                    ..ObjectPredicate::default()
                },
            },
            vec![AttachedFormChange::SetBasicLandTypes { basic_types }],
        ),
        "all_mountains" => (
            RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    subtypes_all: vec!["mountain".to_owned()],
                    ..ObjectPredicate::default()
                },
            },
            vec![AttachedFormChange::SetBasicLandTypes { basic_types }],
        ),
        "attached_land" => {
            if !is_attached_source(ctx, is_attached_source_fn)? {
                return Err(LoweringError::native(
                    "attached_land basic land type setting requires an admitted attachment source",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
                vec![AttachedFormChange::SetBasicLandTypes { basic_types }],
            )
        }
        "attached_colorless_forest_permanent" => {
            if !is_attached_source(ctx, is_attached_source_fn)? {
                return Err(LoweringError::native(
                    "attached_colorless_forest_permanent requires an admitted attachment source",
                ));
            }
            if basic_types.as_slice() != [BasicLandType::Forest] {
                return Err(LoweringError::native(
                    "attached_colorless_forest_permanent requires basic_types == [\"forest\"]",
                ));
            }
            (
                RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                vec![
                    AttachedFormChange::SetCardTypes {
                        card_types: vec![CardType::Land],
                    },
                    AttachedFormChange::SetBasicLandTypes { basic_types },
                    AttachedFormChange::SetColors { colors: Vec::new() },
                ],
            )
        }
        other => {
            return Err(LoweringError::native(format!(
                "unsupported basic land type setting scope {other:?}"
            )));
        }
    };

    build_envelope(
        ctx,
        recipients,
        empty_modifier(),
        ContinuousQualifiers {
            form_changes,
            ..ContinuousQualifiers::default()
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn test_ctx(type_line: &str, oracle_text: &str) -> (CardRecord, CardProgram, AbilityIR) {
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_owned(),
            name: "Test Card".to_owned(),
            type_line: type_line.to_owned(),
            oracle_text: oracle_text.to_owned(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_owned(),
            faces: vec![FaceIR {
                face_id: "front".to_owned(),
                name: "Test Card".to_owned(),
                type_line: type_line.to_owned(),
                oracle_text: oracle_text.to_owned(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let target = AbilityIR {
            ability_id: "static:front:n2".to_owned(),
            event: EVENT_EVALUATE.to_owned(),
            active_zone: "battlefield".to_owned(),
            capability_dependencies: vec![CAP_BASIC_LAND_TYPE_SETTING.to_owned()],
            ..AbilityIR::default()
        };
        (record, program, target)
    }

    fn setting_handler(scope: &str, basic_types: Value) -> Value {
        json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_BASIC_LAND_TYPE_SETTING,
            "schema_version": 1,
            "setting": {
                "basic_types": basic_types,
                "scope": scope,
            }
        })
    }

    #[test]
    fn lowers_nonbasic_lands_and_all_mountains() {
        let (record, program, ability) = test_ctx("Enchantment", "Nonbasic lands are Mountains.");
        let ctx = LoweringContext::new(&record, &program, 6);

        let nonbasic = lower_basic_land_type_setting(
            &ctx,
            &ability,
            &setting_handler("nonbasic_lands", json!(["mountain"])), &crate::common::test_is_attached_source)
        .expect("nonbasic_lands should lower");
        let AbilityKind::QualifiedContinuous { modifier } = nonbasic else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(
            modifier.base.recipients,
            RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    supertypes_none: vec!["basic".to_owned()],
                    ..ObjectPredicate::default()
                },
            }
        );
        assert_eq!(
            modifier.form_changes,
            vec![AttachedFormChange::SetBasicLandTypes {
                basic_types: vec![BasicLandType::Mountain],
            }]
        );

        let mountains = lower_basic_land_type_setting(
            &ctx,
            &ability,
            &setting_handler("all_mountains", json!(["plains"])), &crate::common::test_is_attached_source)
        .expect("all_mountains should lower");
        let AbilityKind::QualifiedContinuous { modifier } = mountains else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(
            modifier.base.recipients,
            RecipientBinding::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    subtypes_all: vec!["mountain".to_owned()],
                    ..ObjectPredicate::default()
                },
            }
        );
        assert_eq!(
            modifier.form_changes,
            vec![AttachedFormChange::SetBasicLandTypes {
                basic_types: vec![BasicLandType::Plains],
            }]
        );
    }

    #[test]
    fn lowers_attached_land_single_and_multi_type() {
        let (record, program, ability) = test_ctx(
            "Enchantment — Aura",
            "Enchant land\nEnchanted land is a Mountain, Forest, and Plains.",
        );
        let ctx = LoweringContext::new(&record, &program, 6);

        let multi = lower_basic_land_type_setting(
            &ctx,
            &ability,
            &setting_handler("attached_land", json!(["forest", "mountain", "plains"])), &crate::common::test_is_attached_source)
        .expect("attached_land multi-type should lower");
        let AbilityKind::QualifiedContinuous { modifier } = multi else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(
            modifier.base.recipients,
            RecipientBinding::AttachedObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
            }
        );
        assert_eq!(
            modifier.form_changes,
            vec![AttachedFormChange::SetBasicLandTypes {
                basic_types: vec![
                    BasicLandType::Forest,
                    BasicLandType::Mountain,
                    BasicLandType::Plains,
                ],
            }]
        );
    }

    #[test]
    fn lowers_attached_colorless_forest_permanent() {
        let (record, program, ability) = test_ctx(
            "Enchantment — Aura",
            "Enchant permanent\nEnchanted permanent is a colorless Forest land.",
        );
        let ctx = LoweringContext::new(&record, &program, 6);

        let dryads = lower_basic_land_type_setting(
            &ctx,
            &ability,
            &setting_handler("attached_colorless_forest_permanent", json!(["forest"])), &crate::common::test_is_attached_source)
        .expect("attached_colorless_forest_permanent should lower");
        let AbilityKind::QualifiedContinuous { modifier } = dryads else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(
            modifier.base.recipients,
            RecipientBinding::AttachedObject {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            }
        );
        assert_eq!(
            modifier.form_changes,
            vec![
                AttachedFormChange::SetCardTypes {
                    card_types: vec![CardType::Land],
                },
                AttachedFormChange::SetBasicLandTypes {
                    basic_types: vec![BasicLandType::Forest],
                },
                AttachedFormChange::SetColors { colors: Vec::new() },
            ]
        );
    }

    #[test]
    fn rejects_invalid_shapes_and_preconditions() {
        let (v5_record, v5_program, v5_ability) =
            test_ctx("Enchantment", "Nonbasic lands are Mountains.");
        let v5_ctx = LoweringContext::new(&v5_record, &v5_program, 5);
        assert!(
            lower_basic_land_type_setting(
                &v5_ctx,
                &v5_ability,
                &setting_handler("nonbasic_lands", json!(["mountain"])), &crate::common::test_is_attached_source)
            .is_err()
        );

        let (record, program, ability) = test_ctx("Enchantment", "Nonbasic lands are Mountains.");
        let ctx = LoweringContext::new(&record, &program, 6);
        assert!(
            lower_basic_land_type_setting(
                &ctx,
                &ability,
                &setting_handler("attached_land", json!(["island"])), &crate::common::test_is_attached_source)
            .is_err()
        );
        assert!(
            lower_basic_land_type_setting(
                &ctx,
                &ability,
                &setting_handler("nonbasic_lands", json!([])), &crate::common::test_is_attached_source)
            .is_err()
        );
        assert!(
            lower_basic_land_type_setting(
                &ctx,
                &ability,
                &setting_handler("nonbasic_lands", json!(["island", "island"])), &crate::common::test_is_attached_source)
            .is_err()
        );
        assert!(
            lower_basic_land_type_setting(
                &ctx,
                &ability,
                &setting_handler("unknown_scope", json!(["swamp"])), &crate::common::test_is_attached_source)
            .is_err()
        );

        let (aura_record, aura_program, aura_ability) = test_ctx(
            "Enchantment — Aura",
            "Enchant permanent\nEnchanted permanent is a colorless Forest land.",
        );
        let aura_ctx = LoweringContext::new(&aura_record, &aura_program, 6);
        assert!(
            lower_basic_land_type_setting(
                &aura_ctx,
                &aura_ability,
                &setting_handler("attached_colorless_forest_permanent", json!(["island"])), &crate::common::test_is_attached_source)
            .is_err()
        );
    }
}
