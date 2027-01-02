//! Exact token quantities bound to authenticated damaged-player receipts.

use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_tokens::tokens::register_token;
use np_lower_triggers::combat::damage::lower_damage_dealt_filter;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::Operation;
use np_card_program::artifacts::{
    DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, TokenDefinition,
};
use serde_json::{Map, Value, json};

pub fn lower_artifact_treasures(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    hooks: &crate::CountersTokensHooks,
) -> LoweringResult<Operation> {
    let invalid =
        || err("artifact-count treasure requires its exact source combat damage to a player");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ability.event != "damage.dealt.self"
        || ability.active_zone != "battlefield"
        || ability.target_schema.is_some()
        || ability.trigger_limit.is_some()
        || ability.effects.as_slice() != [Value::Object(map.clone())]
        || ![
            "resolution.event_player.current_or_last_artifact_treasures",
            "resolution.event_player.fixed_result",
            "token.creation.fixed_definition",
            "trigger.event.normalized_damage",
            "mana.activated.fixed_output",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
        || lower_damage_dealt_filter(ctx, ability)?
            != Some(DamageDealtFilter {
                combat_only: Some(true),
                source_relation: DamageSourceRelation::Source,
                recipient: DamageRecipientFilter::Player,
                ..DamageDealtFilter::default()
            })
        || map.get("quantity")
            != Some(&json!({"kind":"damaged_player_artifact_treasures","schema_version":1}))
    {
        return Err(invalid());
    }
    let mut raw = map.clone();
    raw.insert("quantity".into(), json!(1));
    let token = hooks.lower_fixed_token(ctx, &Value::Object(raw))?;
    if token.card_types != [np_card_program::artifacts::CardType::Artifact]
        || !matches!(token.subtypes.as_slice(), [kind] if kind.eq_ignore_ascii_case("treasure"))
    {
        return Err(invalid());
    }
    Ok(Operation::CreateTreasureForDamagedPlayersArtifacts {
        token: register_token(derivatives, token),
    })
}
