//! Wave 8K: `w8_mana_tap_free` schema-v6 integration bridge
//! (split from `w7_inst_mana.rs`).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::{
    ActivationAccess, ActivationCost, ActivationRequirements, ActivationResult, ActivationSpec,
    ActivationTiming, ManaOutput,
};

use crate::mana::non_tap_mana_tap_free::{
    MIN_W8_SCHEMA_VERSION, TapFreeManaOutput, TapFreeManaSpec, parse_tap_free_mana_ability,
};
use np_lowering_input::context::{LoweringResult, err};

/// Losslessly convert a validated `TapFreeManaOutput` into `artifacts::ManaOutput`.
///
/// Fails closed for `MultipleOfOneColor` (no matching variant on `ManaOutput`
/// in `artifacts/activation.rs`) and for any `OneFrom` domain rejected by
/// `ManaOutput::validate()` (e.g. fewer than 2 colors in `FixedColors`).
pub fn lower_tap_free_mana_output(output: &TapFreeManaOutput) -> LoweringResult<ManaOutput> {
    output.validate()?;
    let converted = output.to_mana_output().ok_or_else(|| {
        err(
            "tap-free mana output `multiple_of_one_color` requires adding \
             `ManaOutput::MultipleOfOneColor { amount, domain }` in artifacts/activation.rs",
        )
    })?;
    converted.validate().map_err(err)?;
    Ok(converted)
}

/// Strictly lower a schema-v6 tap-free activated mana source parsed by
/// `w8_mana_tap_free::parse_tap_free_mana_ability`.
///
/// Losslessly admitted paths (verified against `ActivationSpec::validate(None)`
/// and `artifacts/cost.rs::validate_priced_mana_input`):
/// - `TapFreeManaSpec::Sacrifice` with `FixedBundle` (54 cards) or five-color
///   WUBRG `OneFrom` (1 card, *Wild Cantor*).
///   Runtime note: `events/mana_production.rs::prepare_mana_production`
///   additionally enforces `ObjectKind::Card`, non-Land Artifact/Creature types,
///   and empty requirements for `is_v6_non_token_sacrifice`.
/// - `TapFreeManaSpec::Filter` (12 cards): `!tap_source && !sacrifice_source`
///   with nonzero mana cost (admitted by `artifacts/cost.rs:1057-1065`).
/// - `TapFreeManaSpec::LifePaid` (2 cards): `!tap_source && !sacrifice_source`
///   with nonzero `life_payment` (admitted by `artifacts/cost.rs:1057-1065`).
///
/// Fail-closed paths:
/// - `TapFreeManaSpec::LimitEotSacrifice` (2 cards): no turn-threshold delayed
///   sacrifice rider exists on `ActivationSpec` or `ActivationRequirements`.
pub fn lower_tap_free_mana_activation(
    schema_version: u16,
    pinned: &Map<String, Value>,
    effect_nodes: &[Value],
) -> LoweringResult<ActivationSpec> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "tap-free mana activation lowering requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    let parsed = parse_tap_free_mana_ability(schema_version, pinned, effect_nodes)?;
    match parsed {
        TapFreeManaSpec::Sacrifice(spec) => {
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: true,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free sacrifice mana activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
        }
        TapFreeManaSpec::Filter(spec) => {
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free mana filter activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
        }
        TapFreeManaSpec::LifePaid(spec) => {
            let output = lower_tap_free_mana_output(&spec.output)?;
            let activation = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: spec.mana_cost,
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: spec.life_payment,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(output),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            activation.validate(None).map_err(|reason| {
                err(format!(
                    "tap-free life-paid mana activation rejected by ActivationSpec::validate: {reason}"
                ))
            })?;
            Ok(activation)
        }
        TapFreeManaSpec::LimitEotSacrifice(spec) => Err(err(format!(
            "tap-free mana `mana_activation_limit_eot_sacrifice` (threshold={}) requires \
             a turn-threshold delayed sacrifice rider on ActivationSpec / ActivationRequirements",
            spec.eot_sacrifice_threshold
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_card_program::artifacts::{ManaColor, ManaColorDomain};
    use serde_json::json;

    fn base_tap_free_pinned(
        mana: Value,
        cost_text: &str,
        sacrifice_source: bool,
        life_payment: u32,
        fixed_mana_outputs: Value,
    ) -> Map<String, Value> {
        json!({
            "ability_id": "ab1",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": "00000000-0000-0000-0000-000000000000:ability:ab1",
            "choices": [],
            "color_set_mana_output": null,
            "complex_symbols": [],
            "cost_text": cost_text,
            "crew_threshold": null,
            "discard_source": false,
            "dynamic_mana_output": null,
            "effect_text": "test",
            "energy_payment": 0,
            "exile_source": false,
            "fixed_mana_outputs": fixed_mana_outputs,
            "generic_reduction_per_legendary_creature": 0,
            "library_search_types": [],
            "life_payment": life_payment,
            "line_index": 0,
            "loyalty_delta": null,
            "mana": mana,
            "mana_ability": true,
            "mana_spend_restriction": null,
            "oracle_line": "test",
            "sacrifice_source": sacrifice_source,
            "schema_version": 1,
            "sorcery_speed": false,
            "tap_source": false,
            "target_schema": null,
            "uncompiled_costs": [],
            "untap_source": false,
            "zones": ["battlefield"]
        })
        .as_object()
        .expect("object")
        .clone()
    }

    fn zero_mana_json() -> Value {
        json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 })
    }

    fn any_color_outputs_json(amount: u32) -> Value {
        json!([
            { "bundle": { "W": amount, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": amount, "B": 0, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": amount, "R": 0, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": amount, "G": 0, "C": 0 } },
            { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": amount, "C": 0 } }
        ])
    }

    #[test]
    fn tap_free_sacrifice_fixed_bundle_lowers_and_validates() {
        let pinned = base_tap_free_pinned(
            zero_mana_json(),
            "Sacrifice this creature",
            true,
            0,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0 } }]),
        );
        let spec = lower_tap_free_mana_activation(6, &pinned, &[])
            .expect("sac-only FixedBundle should lower losslessly");
        assert!(spec.cost.sacrifice_source);
        assert!(!spec.cost.tap_source);
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 1, 0, 0, 0]))
        );
        assert!(spec.validate(None).is_ok());

        // Pre-v6 must fail closed.
        assert!(lower_tap_free_mana_activation(5, &pinned, &[]).is_err());
    }

    #[test]
    fn tap_free_sacrifice_five_color_wild_cantor_lowers_and_validates() {
        use np_card_program::artifacts::{ManaColor, ManaColorDomain};
        let pinned = base_tap_free_pinned(
            zero_mana_json(),
            "Sacrifice this creature",
            true,
            0,
            any_color_outputs_json(1),
        );
        let spec = lower_tap_free_mana_activation(6, &pinned, &[])
            .expect("Wild Cantor 5-color sacrifice should lower losslessly");
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            )))
        );
        assert!(spec.validate(None).is_ok());
    }

    #[test]
    fn tap_free_sacrifice_multiple_of_one_color_fails_closed() {
        let verdant = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 0 }),
            "{G}, Sacrifice this creature",
            true,
            0,
            any_color_outputs_json(3),
        );
        let spec = lower_tap_free_mana_activation(6, &verdant, &[])
            .expect("Verdant Eidolon triple-color output should lower via ManaOutput::MultipleOfOneColor");
        assert!(!spec.cost.tap_source);
        assert!(spec.cost.sacrifice_source);
        assert_eq!(spec.cost.mana.generic, 0);
        assert_eq!(spec.cost.mana.colored, [0, 0, 0, 0, 1, 0]);
        assert_eq!(
            spec.result,
            ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
                amount: 3,
                domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
            })
        );
        assert!(spec.validate(None).is_ok());
    }

    #[test]
    fn tap_free_filter_and_life_paid_lower_and_limit_eot_fails_closed() {
        let nomadic = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 1, "C": 0, "GENERIC": 1 }),
            "{1}{G}",
            false,
            0,
            any_color_outputs_json(1),
        );
        let filter_spec = lower_tap_free_mana_activation(6, &nomadic, &[])
            .expect("Filter mana should lower and pass validate_priced_mana_input");
        assert!(!filter_spec.cost.tap_source);
        assert!(!filter_spec.cost.sacrifice_source);
        assert_eq!(filter_spec.cost.mana.generic, 1);
        assert_eq!(filter_spec.cost.mana.colored, [0, 0, 0, 0, 1, 0]);
        assert_eq!(filter_spec.cost.life_payment, 0);
        assert!(filter_spec.validate(None).is_ok());
        assert!(lower_tap_free_mana_activation(5, &nomadic, &[]).is_err());

        let ogre = base_tap_free_pinned(
            zero_mana_json(),
            "Pay 3 life",
            false,
            3,
            json!([{ "bundle": { "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0 } }]),
        );
        let life_spec = lower_tap_free_mana_activation(6, &ogre, &[])
            .expect("Life-paid mana should lower and pass validate_priced_mana_input");
        assert!(!life_spec.cost.tap_source);
        assert!(!life_spec.cost.sacrifice_source);
        assert_eq!(life_spec.cost.life_payment, 3);
        assert_eq!(
            life_spec.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]))
        );
        assert!(life_spec.validate(None).is_ok());

        let initiates = base_tap_free_pinned(
            json!({ "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1 }),
            "{1}",
            false,
            0,
            json!([]),
        );
        let eot_effect = vec![json!({
            "cost_text": "{1}",
            "mana_activation_limit_eot_sacrifice_version": 1,
            "mana_color": "B",
            "op": "mana_activation_limit_eot_sacrifice",
            "threshold": 4
        })];
        let err = lower_tap_free_mana_activation(6, &initiates, &eot_effect)
            .expect_err("limit_eot_sacrifice must fail closed");
        assert!(err.message.contains("mana_activation_limit_eot_sacrifice"));
    }
}
