//! The controller's exact party is sampled for simultaneous opposing loss and controller gain.

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use _np_rules_native::game::artifacts::quantity::{
    AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
};
use _np_rules_native::game::artifacts::recipient::{CompanionGain, LifeBatch};
use _np_rules_native::game::artifacts::{
    ObjectPredicate, Operation, RecipientRef, TargetRequirement, TokenDefinition,
};
use serde_json::{Map, Value, json};

pub(crate) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let expected = json!({"op":"etb_each_opponent_party_drain","etb_each_opponent_effect_version":1,
        "etb_each_opponent_effect":{"controller":"$controller","metric":"party_size"}});
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || expected.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "permanent.enter.self"
                && ability.active_zone == "battlefield"
                && ability.effects.as_slice() == [expected]
                && ability.has_coverage("etb-each-opponent-party-drain")
                && ability.has_capability("life.change.effect")
        })
    {
        return Err(err(
            "party drain requires the controller's exact untargeted source entry",
        ));
    }
    let amount = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::PartySize,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        },
        read: ObjectRead::Current,
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            losers: RecipientRef::Opponents,
            amount: amount.clone(),
            gain: CompanionGain::Simultaneous {
                amount,
                recipient: RecipientRef::Controller,
            },
        },
    })
}
