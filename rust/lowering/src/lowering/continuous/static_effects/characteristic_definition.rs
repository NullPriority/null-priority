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
