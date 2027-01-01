//! Paid Aura effects with a non-targeted, source-bound enchanted recipient.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
    DamageRedirectionDestination, DamageRedirectionScope,
};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::{ManaColor, Operation, TargetRequirement};
use serde_json::{Map, Value, json};

pub(super) fn lower_counter_shield(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let exact = json!({
        "op":"create_damage_prevention_shield","source":"$source","mode":"amount",
        "amount":1,"duration":"until_end_of_turn","subject_binding_version":1,
        "subject":{"kind":"source_attachment","relation":"enchanted_object",
            "required_card_type":"creature","schema_version":2},
    });
    if !targets.is_empty()
        || exact.as_object() != Some(map)
        || !bound_aura_activation(
            ctx,
            &exact,
            &[
                "activation.source_counter_removal.fixed",
                "damage.prevention.attached_recipient",
                "damage.prevention.persistent_amount",
                "object.reference.source_attachment_information",
            ],
        )
        || !ctx
            .current_ability
            .and_then(|ability| ability.cost_schema.as_ref())
            .and_then(|price| price.get("source_counter_removal_cost"))
            .is_some_and(|price| {
                *price == json!({"counter_name":"healing","amount":1,"schema_version":1})
            })
    {
        return Ok(None);
    }
    Ok(Some(Operation::CreateDamagePreventionShield {
        subject: DamagePreventionSubject::EnchantedCreature,
        mode: DamagePreventionMode::Amount {
            amount: AmountExpr::Fixed(1),
        },
        damage_kind: DamagePreventionKind::Any,
        application_group: None,
        scope: None,
        aftermath: None,
    }))
}

pub(super) fn lower_next_point_redirection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let exact = json!({"op":"create_damage_redirection","source":"$source","subject":"$attached",
        "maximum_damage":1,"destination":"$target.0"});
    let price = ctx
        .current_ability
        .and_then(|ability| ability.cost_schema.as_ref())
        .and_then(|cost| cost.get("mana"));
    let mana = price
        .map(|price| {
            crate::lowering::costs::checked_mana_vector(price, true, "Aura redirection price")
        })
        .transpose()?;
    if targets != [TargetRequirement::AnyTarget]
        || exact.as_object() != Some(map)
        || !bound_aura_activation(
            ctx,
            &exact,
            &[
                "damage.redirection.next_point_paid",
                "target.revalidate_resolution",
            ],
        )
        || !mana.is_some_and(|mana| {
            mana.generic == 1
                && mana.colored[ManaColor::White.index()] == 1
                && mana.colored.into_iter().map(u32::from).sum::<u32>() == 1
        })
    {
        return Err(err(
            "attached redirection needs the exact Aura price and one announced damage target",
        ));
    }
    Ok(Operation::CreateDamageRedirection {
        scope: DamageRedirectionScope::Subject {
            subject: DamagePreventionSubject::EnchantedCreature,
        },
        destination: DamageRedirectionDestination::Target { slot: 0 },
        maximum_damage: Some(1),
        consume_on_application: true,
    })
}

fn bound_aura_activation(ctx: &LoweringContext<'_>, expected: &Value, caps: &[&str]) -> bool {
    ctx.schema_version >= 6
        && ctx.current_mode.is_none()
        && ctx.current_instruction_index == Some(0)
        && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ab| {
            ab.active_zone == "battlefield"
                && ab.event == "activate"
                && !ab.requires_arbiter
                && ab.trust_level == "trusted"
                && ab.effects.as_slice() == [expected.clone()]
                && caps.iter().all(|cap| ab.has_capability(cap))
        })
        && {
            let typeline = ctx
                .face
                .map(|face| face.type_line.as_str())
                .filter(|text| !text.is_empty())
                .unwrap_or(&ctx.record.type_line);
            let (_, types, subtypes) = crate::lowering::input::parse_type_line(typeline);
            types.iter().any(|name| name == "enchantment")
                && subtypes.iter().any(|name| name == "aura")
        }
}
