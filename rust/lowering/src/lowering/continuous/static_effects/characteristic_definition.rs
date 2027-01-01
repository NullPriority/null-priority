//! Static characteristic-defining abilities (all-colors, fixed creature subtypes)
//! and ward fixed-mana-and-life static rule lowering.
//!
//! Partitioned from `w8_static_rules.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str_list, exact_u32, exact_u64, has_exact_keys,
    require_version_one,
};
use crate::lowering::input::AbilityIR;

use super::trigger_participation::{
    require_capabilities, require_continuous_handler, require_static_shell_in, require_v6,
    validate_lowercase_token,
};

pub(crate) const HANDLER_ALL_COLORS_CDA_V1: &str =
    "ability.static.all-colors-characteristic-definition.v1";
pub(crate) const HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1: &str =
    "ability.static.fixed-creature-subtypes-definition.v1";
pub(crate) const HANDLER_WARD_MANA_AND_LIFE_V1: &str = "ability.trigger.ward.fixed-mana-and-life.v1";


pub(crate) const CAP_ALL_COLORS_CDA: &str = "continuous.characteristics.all_colors_definition";
pub(crate) const CAP_FIXED_CREATURE_SUBTYPES_CDA: &str =
    "continuous.characteristics.fixed_creature_subtypes_definition";
pub(crate) const CAP_WARD_MANA_AND_LIFE: &str = "trigger.keyword.ward.fixed_mana_and_life";


const ALL_COLORS_CDA_KEYS: &[&str] = &["schema_version"];
const FIXED_SUBTYPES_CDA_KEYS: &[&str] = &["schema_version", "subtypes"];
const WARD_V5_KEYS: &[&str] = &["generic_cost", "life_payment", "schema_version"];


/// Typed spec for `ability.static.all-colors-characteristic-definition.v1` (CR 604.3).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct AllColorsCdaSpec {}

impl AllColorsCdaSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        Ok(())
    }
}

/// Typed spec for `ability.static.fixed-creature-subtypes-definition.v1` (CR 604.3, e.g. Party).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FixedCreatureSubtypesCdaSpec {
    pub(crate) subtypes: Vec<String>,
}

impl FixedCreatureSubtypesCdaSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.subtypes.is_empty() {
            return Err(LoweringError::native(
                "fixed-creature-subtypes-definition requires at least one subtype",
            ));
        }
        for subtype in &self.subtypes {
            validate_lowercase_token(subtype, "fixed_creature_subtypes_definition.subtypes")?;
        }
        if self.subtypes.windows(2).any(|w| w[0] >= w[1]) {
            return Err(LoweringError::native(
                "fixed-creature-subtypes-definition subtypes must be strictly sorted and unique",
            ));
        }
        Ok(())
    }
}

/// Typed spec for `ability.trigger.ward.fixed-mana-and-life.v1` (ward fragment schema_version 5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct WardManaAndLifeSpec {
    pub(crate) generic_cost: u32,
    pub(crate) life_payment: u32,
}

impl WardManaAndLifeSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        if self.generic_cost == 0 || self.life_payment == 0 {
            return Err(LoweringError::native(
                "ward fixed-mana-and-life requires both generic_cost and life_payment to be positive",
            ));
        }
        Ok(())
    }
}

pub(crate) fn lower_all_colors_cda_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<AllColorsCdaSpec> {
    require_v6(ctx, HANDLER_ALL_COLORS_CDA_V1)?;
    require_static_shell_in(ability, "all", HANDLER_ALL_COLORS_CDA_V1)?;
    require_capabilities(ability, &[CAP_ALL_COLORS_CDA], HANDLER_ALL_COLORS_CDA_V1)?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_ALL_COLORS_CDA_V1,
        "all_colors_characteristic_definition",
    )?;
    let value = has_exact_keys(
        raw_value,
        ALL_COLORS_CDA_KEYS,
        "all-colors-characteristic-definition.v1 value",
    )?;
    require_version_one(&value["schema_version"], "all_colors_cda.schema_version")?;
    let spec = AllColorsCdaSpec {};
    spec.validate()?;
    Ok(spec)
}

/// Return the pinned printed line on this physical face, not a matching line on a sibling.
fn characteristic_line<'a>(ctx: &'a LoweringContext<'_>, ability: &AbilityIR) -> Option<(&'a str, &'a str)> {
    let (name, text) = if ctx.record.faces.is_empty() {
        (ctx.record.name.as_str(), ctx.record.oracle_text.as_str())
    } else {
        let face = ctx.face?;
        if ability.resolved_face_id() != Some(face.face_id.as_str()) {
            return None;
        }
        let mut matches = ctx.record.faces.iter().filter(|printed| printed.face_id == face.face_id);
        let printed = matches.next()?;
        if matches.next().is_some() {
            return None;
        }
        (printed.name.as_str(), printed.oracle_text.as_str())
    };
    let line = usize::try_from(ability.source_line()?.checked_sub(1)?).ok()?;
    let start = text.split_inclusive('\n').take(line).map(|line| line.chars().count()).sum::<usize>();
    let printed = text.lines().nth(line)?;
    let span = &ability.provenance["source_span"];
    if span["start"].as_u64() != Some(start as u64)
        || span["end"].as_u64() != Some((start + printed.chars().count()) as u64)
    {
        return None;
    }
    Some((name, printed))
}

/// The instant/sorcery producer currently uses a battlefield-shaped carrier.
/// Require the printed unconditional self CDA before assigning all-zone authority.
pub(super) fn lower_colorless_spell(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    map: &serde_json::Map<String,serde_json::Value>,
    target: &serde_json::Map<String,serde_json::Value>,
    is_v2: bool,
) -> LoweringResult<_np_rules_native::game::artifacts::AbilityKind> {
    use _np_rules_native::game::artifacts::{AbilityKind, CharacteristicDefinition, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;
    let reject = || LoweringError::native(
        "battlefield fixed public setting on instant/sorcery requires an all-zones characteristic-defining ability"
    );
    if !is_v2 || !map["source_condition"].is_null()
        || !ability.has_capability("continuous.characteristics.fixed_public_state")
        || !characteristic_line(ctx, ability).is_some_and(|(name, line)| line == format!("{name} is colorless."))
        || target["predicate"].get("zones") != Some(&json!(["battlefield"]))
        || map["modifier"] != json!({
            "add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],
            "base_power":null,"base_toughness":null,
            "color_operations":[{"op":"remove_all_colors"}],
            "power":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,
            "remove_abilities":[],"remove_all_abilities":false,"toughness":0,"type_operations":[]
        })
    { return Err(reject()); }
    let predicate=crate::lowering::predicates::lower_object_predicate_ext(
        &target["predicate"],Some(&[Zone::Battlefield]),None,None,ctx.schema_version,true,true,true,
    )?;
    if predicate != (ObjectPredicate { zones:vec![Zone::Battlefield], ..ObjectPredicate::default() }) {
        return Err(reject());
    }
    Ok(AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::Colorless })
}

pub(crate) fn lower_battlefield_chosen_type(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    handler: &serde_json::Value,
) -> LoweringResult<_np_rules_native::game::artifacts::AbilityKind> {
    use _np_rules_native::game::artifacts::continuous::{AttachedFormChange, CrossZoneTypeAddition, RecipientBinding};
    use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::state::Zone;
    use super::super::common::{ContinuousQualifiers, build_envelope, empty_modifier};
    let id = "continuous.characteristics.controlled-chosen-subtype.v1";
    require_v6(ctx, id)?;
    require_capabilities(ability,
        &["continuous.characteristics.controlled_chosen_creature_subtype", "zone.entry.public_designation"],id)?;
    if *handler != serde_json::json!({
        "handler_id": id, "schema_version":1, "event":"characteristics.evaluate",
        "requires_complete_card_program":true
    }) {
        return Err(LoweringError::native("controlled chosen subtype needs its exact entry designation carrier"));
    }
    build_envelope(
        ctx,
        RecipientBinding::Battlefield { predicate:ObjectPredicate {
            zones:vec![Zone::Battlefield], controller:ControllerRelation::ContextController, ..Default::default()
        }},
        empty_modifier(),
        ContinuousQualifiers {
            form_changes:vec![AttachedFormChange::CrossZoneType {
                addition:CrossZoneTypeAddition::ChosenTypeOnBattlefieldCreatures,
            }],
            ..Default::default()
        },
    )
}

pub(crate) fn lower_fixed_creature_subtypes_cda_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<FixedCreatureSubtypesCdaSpec> {
    require_v6(ctx, HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1)?;
    require_static_shell_in(ability, "all", HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1)?;
    require_capabilities(
        ability,
        &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
        "fixed_creature_subtypes_definition",
    )?;
    let value = has_exact_keys(
        raw_value,
        FIXED_SUBTYPES_CDA_KEYS,
        "fixed-creature-subtypes-definition.v1 value",
    )?;
    require_version_one(
        &value["schema_version"],
        "fixed_creature_subtypes_definition.schema_version",
    )?;
    let subtypes = exact_str_list(
        &value["subtypes"],
        "fixed_creature_subtypes_definition.subtypes",
    )?
    .into_iter()
    .map(str::to_string)
    .collect();
    let spec = FixedCreatureSubtypesCdaSpec { subtypes };
    spec.validate()?;
    Ok(spec)
}

/// Existing checked CDA fragments become typed native source definitions.
pub(crate) fn lower_source_characteristic_definition(
    ctx: &LoweringContext<'_>, ability: &AbilityIR,
) -> LoweringResult<Option<_np_rules_native::game::artifacts::AbilityKind>> {
    use _np_rules_native::game::artifacts::{AbilityKind, CharacteristicDefinition};

    const NONBASIC: &str = "ability.static.all-nonbasic-land-types-definition.v1";
    let [handler] = ability.handlers.as_slice() else { return Ok(None) };
    let definition = match handler["handler_id"].as_str() {
        Some(HANDLER_ALL_COLORS_CDA_V1) => {
            lower_all_colors_cda_v1(ctx, ability)?;
            CharacteristicDefinition::AllColors
        }
        Some(HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1) => {
            let spec = lower_fixed_creature_subtypes_cda_v1(ctx, ability)?;
            if spec.subtypes != ["cleric", "rogue", "warrior", "wizard"] {
                return Err(LoweringError::native("unsupported fixed CDA creature subtypes"));
            }
            CharacteristicDefinition::AdditionalPartyTypes
        }
        Some(NONBASIC) => {
            require_v6(ctx, NONBASIC)?;
            require_static_shell_in(ability, "all", NONBASIC)?;
            require_capabilities(ability, &["continuous.characteristics.all_nonbasic_land_types"], NONBASIC)?;
            let value = require_continuous_handler(ability, NONBASIC, "all_nonbasic_land_types_definition")?;
            let value = has_exact_keys(value, &["schema_version"], NONBASIC)?;
            require_version_one(&value["schema_version"], NONBASIC)?;
            CharacteristicDefinition::AllNonbasicLandTypes
        }
        _ => return Ok(None),
    };
    let printed = characteristic_line(ctx, ability).is_some_and(|(name, line)| match definition {
        CharacteristicDefinition::AllColors => line == format!("{name} is all colors."),
        CharacteristicDefinition::AdditionalPartyTypes =>
            line == format!("{name} is also a Cleric, Rogue, Warrior, and Wizard."),
        CharacteristicDefinition::AllNonbasicLandTypes => line == "This land is every nonbasic land type."
            || (line.starts_with("This land is every nonbasic land type. (") && line.ends_with(')')),
        CharacteristicDefinition::Colorless => false,
    });
    let type_definition = matches!(definition,
        CharacteristicDefinition::AdditionalPartyTypes | CharacteristicDefinition::AllNonbasicLandTypes);
    if !printed || (type_definition && (ctx.record.layout != "normal" || !ctx.record.faces.is_empty())) {
        return Err(LoweringError::native("CDA lacks its exact printed source clause"));
    }
    Ok(Some(AbilityKind::CharacteristicDefinition { definition }))
}

pub(crate) fn lower_ward_mana_and_life_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<WardManaAndLifeSpec> {
    require_v6(ctx, HANDLER_WARD_MANA_AND_LIFE_V1)?;
    require_static_shell_in(ability, "battlefield", HANDLER_WARD_MANA_AND_LIFE_V1)?;
    require_capabilities(
        ability,
        &[CAP_WARD_MANA_AND_LIFE],
        HANDLER_WARD_MANA_AND_LIFE_V1,
    )?;
    let raw_value = require_continuous_handler(ability, HANDLER_WARD_MANA_AND_LIFE_V1, "ward")?;
    let value = has_exact_keys(raw_value, WARD_V5_KEYS, "ward fixed-mana-and-life v5 value")?;
    if exact_u64(&value["schema_version"], "ward.schema_version")? != 5 {
        return Err(LoweringError::native(
            "ward fixed-mana-and-life requires value.schema_version == 5",
        ));
    }
    let generic_cost = exact_u32(&value["generic_cost"], "ward.generic_cost")?;
    let life_payment = exact_u32(&value["life_payment"], "ward.life_payment")?;
    let spec = WardManaAndLifeSpec {
        generic_cost,
        life_payment,
    };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use crate::lowering::input::CardRecord;
    use super::*;
    use super::super::trigger_participation::tests::{make_ability, sample_program};
    use serde_json::json;

    #[test]
    fn source_cda_emits_native_all_colors_only_on_its_pinned_clause() {
        use _np_rules_native::game::artifacts::{AbilityKind, CharacteristicDefinition};

        let mut record = CardRecord {
            layout: "normal".into(), name: "Transguild Courier".into(),
            oracle_text: "Transguild Courier is all colors.".into(), ..Default::default()
        };
        let program = sample_program();
        let mut source = make_ability(
            "all", &[CAP_ALL_COLORS_CDA], HANDLER_ALL_COLORS_CDA_V1,
            "all_colors_characteristic_definition", json!({"schema_version":1}),
        );
        source.provenance["source_span"] = json!({"line":1,"start":0,"end":33});
        assert_eq!(lower_source_characteristic_definition(
            &LoweringContext::new(&record, &program, 6), &source,
        ).unwrap(), Some(AbilityKind::CharacteristicDefinition {
            definition: CharacteristicDefinition::AllColors,
        }));
        record.oracle_text = "Transguild Courier is colorless.".into();
        assert!(lower_source_characteristic_definition(
            &LoweringContext::new(&record, &program, 6), &source,
        ).is_err());
    }

    #[test]
    fn colorless_spell_definition_requires_printed_unconditional_self_scope() {
        use _np_rules_native::game::artifacts::{AbilityKind, CharacteristicDefinition};
        let record = CardRecord {
            name: "Test Spell".into(), oracle_text: "Test Spell is colorless.\nDraw a card.".into(),
            ..Default::default()
        };
        let program = crate::lowering::input::CardProgram::default();
        let ctx = LoweringContext::new(&record,&program,6);
        let mut ability = AbilityIR {
            capability_dependencies: vec!["continuous.characteristics.fixed_public_state".into()],
            provenance: json!({"source_span":{"line":1,"start":0,
                "end":"Test Spell is colorless.".chars().count()}}),
            ..Default::default()
        };
        let mut target = json!({"predicate":{"zones":["battlefield"]}});
        let mut map = json!({"source_condition":null,"modifier":{
            "add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],
            "base_power":null,"base_toughness":null,"color_operations":[{"op":"remove_all_colors"}],
            "power":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,
            "remove_abilities":[],"remove_all_abilities":false,"toughness":0,"type_operations":[]
        }});
        let lower=|map:&serde_json::Value,target:&serde_json::Value| {
            lower_colorless_spell(&ctx,&ability,map.as_object().unwrap(),target.as_object().unwrap(),true)
        };
        assert_eq!(lower(&map,&target).unwrap(), AbilityKind::CharacteristicDefinition { definition: CharacteristicDefinition::Colorless });
        target["predicate"]["tapped"]=json!(true);
        assert!(lower(&map,&target).is_err());
        target= json!({"predicate":{"zones":["battlefield"]}});
        map["source_condition"]=json!({"kind":"controller_turn"});
        assert!(lower(&map,&target).is_err());
        map["source_condition"] = serde_json::Value::Null;
        ability.provenance["source_span"]["line"] = json!(2);
        assert!(lower_colorless_spell(
            &ctx, &ability, map.as_object().unwrap(), target.as_object().unwrap(), true,
        ).is_err());
    }

    #[test]
    fn cdas_and_ward_v5_accept_corpus_shapes_and_reject_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Sphinx of the Guildpact / Transguild Courier
        let all_colors = make_ability(
            "all",
            &[CAP_ALL_COLORS_CDA],
            HANDLER_ALL_COLORS_CDA_V1,
            "all_colors_characteristic_definition",
            json!({"schema_version": 1}),
        );
        assert!(lower_all_colors_cda_v1(&ctx_v6, &all_colors).is_ok());
        assert!(lower_all_colors_cda_v1(&ctx_v5, &all_colors).is_err());
        let bad_colors_zone = make_ability(
            "battlefield",
            &[CAP_ALL_COLORS_CDA],
            HANDLER_ALL_COLORS_CDA_V1,
            "all_colors_characteristic_definition",
            json!({"schema_version": 1}),
        );
        assert!(lower_all_colors_cda_v1(&ctx_v6, &bad_colors_zone).is_err());

        // Veteran Adventurer
        let party = make_ability(
            "all",
            &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
            HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
            "fixed_creature_subtypes_definition",
            json!({"schema_version": 1, "subtypes": ["cleric", "rogue", "warrior", "wizard"]}),
        );
        let party_spec = lower_fixed_creature_subtypes_cda_v1(&ctx_v6, &party).expect("Party CDA");
        assert_eq!(party_spec.subtypes.len(), 4);
        assert!(lower_fixed_creature_subtypes_cda_v1(&ctx_v5, &party).is_err());
        let unsorted_party = make_ability(
            "all",
            &[CAP_FIXED_CREATURE_SUBTYPES_CDA],
            HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1,
            "fixed_creature_subtypes_definition",
            json!({"schema_version": 1, "subtypes": ["wizard", "cleric"]}),
        );
        assert!(lower_fixed_creature_subtypes_cda_v1(&ctx_v6, &unsorted_party).is_err());

        // Gisa, the Hellraiser / Ovika, Enigma Goliath
        let gisa_ward = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 2, "life_payment": 2, "schema_version": 5}),
        );
        assert_eq!(
            lower_ward_mana_and_life_v1(&ctx_v6, &gisa_ward).expect("Gisa ward"),
            WardManaAndLifeSpec {
                generic_cost: 2,
                life_payment: 2
            }
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v5, &gisa_ward).is_err());

        let zero_ward = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 0, "life_payment": 2, "schema_version": 5}),
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v6, &zero_ward).is_err());

        let wrong_ver = make_ability(
            "battlefield",
            &[CAP_WARD_MANA_AND_LIFE],
            HANDLER_WARD_MANA_AND_LIFE_V1,
            "ward",
            json!({"generic_cost": 3, "life_payment": 3, "schema_version": 2}),
        );
        assert!(lower_ward_mana_and_life_v1(&ctx_v6, &wrong_ver).is_err());
    }
}
