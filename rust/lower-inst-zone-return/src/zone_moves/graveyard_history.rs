//! Current-turn exact graveyard arrivals consumed by a controller's optional return.

use serde_json::{Map, Value, json};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_card_program::artifacts::{
    AbilityKind, Operation, RecipientRef, TargetRequirement, TokenDefinition,
    instruction::{CurrentTurnGraveyardReturn, PublicZoneSelection},
    recipient::OptionalControlled,
};
use np_card_program::event_spec::{
    Cardinality, SelfCombatDamageRecipient, SourceRoster, Timing,
};

pub fn lower_optional_creatures_to_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
    lower_trigger: fn(
        &LoweringContext<'_>,
        &np_lowering_input::input::AbilityIR,
    ) -> LoweringResult<Option<AbilityKind>>,
) -> LoweringResult<Operation> {
    let invalid =
        || err("graveyard history return requires the exact untargeted self-combat damage clause");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let expected = json!({
        "op":"turn_died_gy_batch_return","turn_died_gy_batch_return_version":1,
        "turn_died_gy_batch_return":{"card_types":["creature"],"controller":"$controller",
            "optional":true,"origin":"battlefield"},
    });
    if ctx.schema_version != 6
        || !targets.is_empty()
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || expected.as_object() != Some(map)
        || ability.effects != [expected]
        || !ability.has_capability("zone.return.own_graveyard_batch_died_this_turn")
        || !ability.has_capability("effect.choice.optional_fixed")
        || !matches!(lower_trigger(ctx, ability)?,
        Some(AbilityKind::Triggered { event })
            if matches!(event.subscriptions(), [sub]
                if sub.source == SourceRoster::Battlefield
                    && sub.cardinality == Cardinality::EachMember
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && sub.timing == (Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                    })))
    {
        return Err(invalid());
    }
    Ok(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::CurrentTurnGraveyard {
                    scope: CurrentTurnGraveyardReturn::OwnCreaturesToHand,
                },
            }],
        },
    })
}
