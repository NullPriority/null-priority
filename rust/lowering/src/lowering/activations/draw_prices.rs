//! Printed fixed draw activations with a separately declared payment scope.

use super::catalog::{ActivationFlags, SourceMeta};
use crate::lowering::context::{LoweringContext, LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation_requirements::ActivationSourcePayment;
use _np_rules_native::game::artifacts::{ActivationRequirements, ManaCost};
use serde_json::{Map, Value, json};

pub(super) fn bind(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
    raw: &Map<String, Value>,
    meta: &SourceMeta,
    flags: ActivationFlags,
    mana: ManaCost,
    requirements: &mut ActivationRequirements,
    has_other_price: bool,
) -> LoweringResult<Option<&'static str>> {
    let Some(costs) = ability.cost_schema.as_ref() else {
        return Ok(None);
    };
    let chosen = costs.get("chosen_color_draw_payment");
    let life = costs.get("commander_identity_life_payment");
    if chosen.is_none() && life.is_none() {
        return Ok(None);
    }
    let invalid = || {
        LoweringError::native(
            "draw activation payment differs from its exact cost or printed scope",
        )
    };
    if ctx.schema_version != 6
        || ability.event != "activate"
        || ability.active_zone != "battlefield"
        || ability.handlers.len() != 1
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || flags.mana_ability
        || flags.sorcery_speed
        || !flags.tap_source
        || flags.sacrifice_source
        || has_other_price
        || !requirements.is_empty()
        || mana
            != (ManaCost {
                generic: 3,
                colored: [0; 6],
            })
        || !ability.has_capability("zone.draw.library_to_hand")
    {
        return Err(invalid());
    }
    let (field, cost_text, effect_text, amount, capability) = match (chosen, life) {
        (Some(marker), None) if marker.as_u64() == Some(1) => (
            "chosen_color_draw_payment",
            "{3}, {T}",
            "Draw two cards. Spend only mana of the chosen color to activate this ability.",
            2,
            "activation.cost.chosen_color_draw",
        ),
        (None, Some(marker)) if marker.as_u64() == Some(1) => (
            "commander_identity_life_payment",
            "{3}, {T}, Pay life equal to the number of colors in your commanders' color identity",
            "Draw a card.",
            1,
            "activation.cost.commander_identity_life",
        ),
        _ => return Err(invalid()),
    };
    let oracle = ctx.face.map_or(ctx.record.oracle_text.as_str(), |face| {
        face.oracle_text.as_str()
    });
    if raw.contains_key(field)
        || meta.cost_text != cost_text
        || meta.effect_text != effect_text
        || meta.oracle_line != format!("{cost_text}: {effect_text}")
        || oracle.lines().nth(meta.line_index as usize).map(str::trim)
            != Some(meta.oracle_line.as_str())
        || !ability.has_capability(capability)
        || ability.effects
            != [json!({"op":"draw","count":amount,"player":"$controller","private":true})]
    {
        return Err(invalid());
    }
    if chosen.is_some() {
        requirements.pay_mana_of_source_chosen_color = true;
    } else {
        requirements.source_payment = Some(ActivationSourcePayment::CommanderIdentityLife);
    }
    Ok(Some(field))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};

    #[test]
    fn draw_price_binds_paid_color_or_commander_union_to_exact_printed_clause() {
        for (field, cost, effect, capability, count) in [
            (
                "chosen_color_draw_payment",
                "{3}, {T}",
                "Draw two cards. Spend only mana of the chosen color to activate this ability.",
                "activation.cost.chosen_color_draw",
                2,
            ),
            (
                "commander_identity_life_payment",
                "{3}, {T}, Pay life equal to the number of colors in your commanders' color identity",
                "Draw a card.",
                "activation.cost.commander_identity_life",
                1,
            ),
        ] {
            let record = CardRecord {
                oracle_text: format!("{cost}: {effect}"),
                ..Default::default()
            };
            let program = CardProgram::default();
            let ctx = LoweringContext::new(&record, &program, 6);
            let mut ab = AbilityIR {
                event: "activate".into(),
                active_zone: "battlefield".into(),
                handlers: vec![json!({"handler_id":"activation.catalog.pinned.v1"})],
                capability_dependencies: vec![
                    capability.into(),
                    "zone.draw.library_to_hand".into(),
                ],
                cost_schema: Some(json!({(field):1})),
                effects: vec![
                    json!({"op":"draw","count":count,"player":"$controller","private":true}),
                ],
                ..Default::default()
            };
            let mut meta = SourceMeta {
                ability_id: "ab1".into(),
                line_index: 0,
                oracle_line: record.oracle_text.clone(),
                cost_text: cost.into(),
                effect_text: effect.into(),
            };
            let flags = ActivationFlags {
                tap_source: true,
                sacrifice_source: false,
                mana_ability: false,
                sorcery_speed: false,
            };
            let mana = ManaCost {
                generic: 3,
                colored: [0; 6],
            };
            let lower =
                |ab: &AbilityIR, meta: &SourceMeta, requirements: &mut ActivationRequirements| {
                    bind(
                        &ctx,
                        ab,
                        &Map::new(),
                        meta,
                        flags,
                        mana,
                        requirements,
                        false,
                    )
                };
            let mut requirements = ActivationRequirements::default();
            assert_eq!(lower(&ab, &meta, &mut requirements).unwrap(), Some(field));
            assert_eq!(requirements.pay_mana_of_source_chosen_color, count == 2);
            assert_eq!(
                requirements.source_payment,
                (count == 1).then_some(ActivationSourcePayment::CommanderIdentityLife)
            );
            ab.effects[0]["count"] = json!(count + 1);
            assert!(lower(&ab, &meta, &mut ActivationRequirements::default()).is_err());
            ab.effects[0]["count"] = json!(count);
            meta.oracle_line = "different clause".into();
            assert!(lower(&ab, &meta, &mut ActivationRequirements::default()).is_err());
        }
    }
}
