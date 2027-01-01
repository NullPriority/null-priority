//! Optional results referring to the attacker that became blocked.

use serde_json::{Map, Value, json};

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::triggers::combat::becomes_blocked::classify_becomes_blocked;
use _np_rules_native::game::artifacts::recipient::OptionalControlled;
use _np_rules_native::game::artifacts::{Operation, RecipientRef, TargetRequirement};
use _np_rules_native::game::events::{BecomesBlockedSubject, Timing};
use _np_rules_native::game::state::Zone;

pub(super) fn lower_optional_blocked_attacker(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let Some(ability) = ctx.current_ability else {
        return Ok(None);
    };
    if ability.event != "creature.becomes_blocked"
        || !matches!(map.get("effects").and_then(Value::as_array).map(Vec::as_slice),
            Some([child]) if child == &json!({"card": "$event.permanent_object", "op": "bounce"}))
    {
        return Ok(None);
    }
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || ability.active_zone != "battlefield"
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || map
            != json!({
                "op": "offer_optional_effect", "player": "$controller", "schema_version": 5,
                "effects": [{"card": "$event.permanent_object", "op": "bounce"}]
            })
            .as_object()
            .unwrap()
        || !matches!(
            classify_becomes_blocked(ctx.schema_version, ability),
            Some(Timing::BecomesBlocked {
                subject: BecomesBlockedSubject::Controlled
            })
        )
        || ![
            "effect.choice.optional_fixed",
            "permanent.return.owner_hand",
            "resolution.event_object.fixed_result",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(err(
            "optional blocked attacker return requires its exact occurrence and controller",
        ));
    }
    Ok(Some(Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }],
        },
    }))
}
