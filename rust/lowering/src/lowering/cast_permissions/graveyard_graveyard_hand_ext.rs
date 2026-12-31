//! Graveyard casting permission strict specs and validators.
//!
//! Extracted verbatim from `w8_graveyard_hand_ext.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_nonempty_str, exact_str, exact_u32, exact_u64,
};
use crate::lowering::instructions::zone_moves::graveyard_return_graveyard_hand_ext::{
    require_exact_map_keys, require_exact_op, require_true, require_version_u16,
};

// ---------------------------------------------------------------------------
// Opcode constants
// ---------------------------------------------------------------------------

pub(crate) const OP_CAST_TARGETED_GY_SPELL: &str = "cast_targeted_graveyard_spell";
pub(crate) const OP_GRANT_OWNED_GY_TURN_PLAY: &str = "grant_owned_graveyard_turn_play";

// ===========================================================================
// 4. cast_targeted_graveyard_spell
// ===========================================================================

const CAST_GY_ALLOWED_MODIFIERS: &[&str] = &[
    "owned_trigger_cast_scope",
    "mana_value_maximum",
    "paid_attack_graveyard_cast_version",
    "any_type_paid_cast_version",
    "owned_entry_instant_cast_version",
    "own_graveyard_play_subtype",
    "first_paid_cast_version",
    "per_opponent_cast",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum CastOwnerRelation {
    You,
    Opponent,
    Any,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum OwnedTriggerCastScope {
    InstantSorcery,
    InstantSorceryMv3,
    InstantSorceryMv4,
    ArtifactInstantSorceryMv4,
    ArtifactInstantSorceryExileNonpermanent,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum CastTargetedGraveyardModifier {
    None,
    OwnedTriggerScope(OwnedTriggerCastScope),
    ManaValueMaximum(u32),
    PaidAttackVersion1,
    AnyTypePaidCastVersion1,
    OwnedEntryInstantVersion1,
    OwnGraveyardPlaySubtype(String),
    FirstPaidCastVersion1,
    PerOpponentCast,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct CastTargetedGraveyardSpellSpec {
    pub(crate) has_target_card: bool,
    pub(crate) exile_on_graveyard: bool,
    pub(crate) owner_relation: CastOwnerRelation,
    pub(crate) modifier: CastTargetedGraveyardModifier,
}

pub(crate) fn parse_cast_targeted_graveyard_spell(
    map: &Map<String, Value>,
) -> LoweringResult<CastTargetedGraveyardSpellSpec> {
    require_exact_op(map, OP_CAST_TARGETED_GY_SPELL)?;

    for key in map.keys() {
        let k = key.as_str();
        let allowed = matches!(
            k,
            "op" | "player" | "owner_relation" | "exile_on_graveyard" | "card"
        ) || CAST_GY_ALLOWED_MODIFIERS.contains(&k);
        if !allowed {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` has unexpected key {k:?}"
            )));
        }
    }

    let player = exact_str(
        map.get("player").ok_or_else(|| {
            LoweringError::native(format!("`{OP_CAST_TARGETED_GY_SPELL}` missing player"))
        })?,
        "`cast_targeted_graveyard_spell`.player",
    )?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_CAST_TARGETED_GY_SPELL}` requires player=\"$controller\", got {player:?}"
        )));
    }

    let owner_relation = match exact_str(
        map.get("owner_relation").ok_or_else(|| {
            LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` missing owner_relation"
            ))
        })?,
        "`cast_targeted_graveyard_spell`.owner_relation",
    )? {
        "you" => CastOwnerRelation::You,
        "opponent" => CastOwnerRelation::Opponent,
        "any" => CastOwnerRelation::Any,
        other => {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` has unsupported owner_relation {other:?}"
            )));
        }
    };

    let exile_on_graveyard = exact_bool(
        map.get("exile_on_graveyard").ok_or_else(|| {
            LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` missing exile_on_graveyard"
            ))
        })?,
        "`cast_targeted_graveyard_spell`.exile_on_graveyard",
    )?;

    let has_target_card = if let Some(card_val) = map.get("card") {
        let card = exact_str(card_val, "`cast_targeted_graveyard_spell`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` requires card=\"$target.0\" when present, got {card:?}"
            )));
        }
        true
    } else {
        false
    };

    let present_mods: Vec<&str> = CAST_GY_ALLOWED_MODIFIERS
        .iter()
        .copied()
        .filter(|k| map.contains_key(*k))
        .collect();
    if present_mods.len() > 1 {
        return Err(LoweringError::native(format!(
            "`{OP_CAST_TARGETED_GY_SPELL}` accepts at most one modifier key, got {present_mods:?}"
        )));
    }

    let modifier = match present_mods.first().copied() {
        None => CastTargetedGraveyardModifier::None,
        Some("owned_trigger_cast_scope") => {
            let scope = match exact_str(
                &map["owned_trigger_cast_scope"],
                "`cast_targeted_graveyard_spell`.owned_trigger_cast_scope",
            )? {
                "instant_sorcery" => OwnedTriggerCastScope::InstantSorcery,
                "instant_sorcery_mv3" => OwnedTriggerCastScope::InstantSorceryMv3,
                "instant_sorcery_mv4" => OwnedTriggerCastScope::InstantSorceryMv4,
                "artifact_instant_sorcery_mv4" => OwnedTriggerCastScope::ArtifactInstantSorceryMv4,
                "artifact_instant_sorcery_exile_nonpermanent" => {
                    OwnedTriggerCastScope::ArtifactInstantSorceryExileNonpermanent
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "`{OP_CAST_TARGETED_GY_SPELL}` has unsupported owned_trigger_cast_scope {other:?}"
                    )));
                }
            };
            CastTargetedGraveyardModifier::OwnedTriggerScope(scope)
        }
        Some("mana_value_maximum") => CastTargetedGraveyardModifier::ManaValueMaximum(exact_u32(
            &map["mana_value_maximum"],
            "`cast_targeted_graveyard_spell`.mana_value_maximum",
        )?),
        Some("paid_attack_graveyard_cast_version") => {
            require_version_u16(
                &map["paid_attack_graveyard_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.paid_attack_graveyard_cast_version",
            )?;
            CastTargetedGraveyardModifier::PaidAttackVersion1
        }
        Some("any_type_paid_cast_version") => {
            require_version_u16(
                &map["any_type_paid_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.any_type_paid_cast_version",
            )?;
            CastTargetedGraveyardModifier::AnyTypePaidCastVersion1
        }
        Some("owned_entry_instant_cast_version") => {
            require_version_u16(
                &map["owned_entry_instant_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.owned_entry_instant_cast_version",
            )?;
            CastTargetedGraveyardModifier::OwnedEntryInstantVersion1
        }
        Some("own_graveyard_play_subtype") => {
            CastTargetedGraveyardModifier::OwnGraveyardPlaySubtype(
                exact_nonempty_str(
                    &map["own_graveyard_play_subtype"],
                    "`cast_targeted_graveyard_spell`.own_graveyard_play_subtype",
                )?
                .to_string(),
            )
        }
        Some("first_paid_cast_version") => {
            require_version_u16(
                &map["first_paid_cast_version"],
                1,
                "`cast_targeted_graveyard_spell`.first_paid_cast_version",
            )?;
            CastTargetedGraveyardModifier::FirstPaidCastVersion1
        }
        Some("per_opponent_cast") => {
            require_true(
                &map["per_opponent_cast"],
                "`cast_targeted_graveyard_spell`.per_opponent_cast",
            )?;
            CastTargetedGraveyardModifier::PerOpponentCast
        }
        Some(other) => {
            return Err(LoweringError::native(format!(
                "`{OP_CAST_TARGETED_GY_SPELL}` unexpected modifier key {other:?}"
            )));
        }
    };

    Ok(CastTargetedGraveyardSpellSpec {
        has_target_card,
        exile_on_graveyard,
        owner_relation,
        modifier,
    })
}


// ===========================================================================
// 6. grant_owned_graveyard_turn_play
// ===========================================================================

const GRANT_TURN_PLAY_KEYS: &[&str] = &["op", "player", "schema_version"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct GrantOwnedGraveyardTurnPlaySpec {
    pub(crate) schema_version: u16,
}

pub(crate) fn parse_grant_owned_graveyard_turn_play(
    map: &Map<String, Value>,
) -> LoweringResult<GrantOwnedGraveyardTurnPlaySpec> {
    require_exact_op(map, OP_GRANT_OWNED_GY_TURN_PLAY)?;
    require_exact_map_keys(map, GRANT_TURN_PLAY_KEYS, OP_GRANT_OWNED_GY_TURN_PLAY)?;

    let player = exact_str(&map["player"], "`grant_owned_graveyard_turn_play`.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_GRANT_OWNED_GY_TURN_PLAY}` requires player=\"$controller\", got {player:?}"
        )));
    }
    let raw_sv = exact_u64(
        &map["schema_version"],
        "`grant_owned_graveyard_turn_play`.schema_version",
    )?;
    if !(1..=4).contains(&raw_sv) {
        return Err(LoweringError::native(format!(
            "`{OP_GRANT_OWNED_GY_TURN_PLAY}` schema_version must be in 1..=4, got {raw_sv}"
        )));
    }
    Ok(GrantOwnedGraveyardTurnPlaySpec {
        schema_version: raw_sv as u16,
    })
}


// ===========================================================================
// Focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn cast_targeted_gy_spell_validates_modifiers_and_rejects_multiple() {
        let victor = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "op": "cast_targeted_graveyard_spell",
            "owned_trigger_cast_scope": "artifact_instant_sorcery_mv4",
            "owner_relation": "you",
            "player": "$controller"
        });
        assert_eq!(
            parse_cast_targeted_graveyard_spell(as_map(&victor)).unwrap(),
            CastTargetedGraveyardSpellSpec {
                has_target_card: true,
                exile_on_graveyard: true,
                owner_relation: CastOwnerRelation::You,
                modifier: CastTargetedGraveyardModifier::OwnedTriggerScope(
                    OwnedTriggerCastScope::ArtifactInstantSorceryMv4
                ),
            }
        );

        let sword = json!({
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "player": "$controller"
        });
        assert!(
            !parse_cast_targeted_graveyard_spell(as_map(&sword))
                .unwrap()
                .has_target_card
        );

        let conflict = json!({
            "card": "$target.0",
            "exile_on_graveyard": true,
            "mana_value_maximum": 2,
            "op": "cast_targeted_graveyard_spell",
            "owner_relation": "you",
            "per_opponent_cast": true,
            "player": "$controller"
        });
        assert!(parse_cast_targeted_graveyard_spell(as_map(&conflict)).is_err());
    }
}
