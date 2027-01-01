//! Lowering for `combat.player_attacked` triggered abilities (CR 508.2 / CR 508.3b).
//!
//! Covers the 5 corpus condition shapes used across the 13 Commander-legal
//! `solo_native` `combat.player_attacked` cards:
//! - Enchanted player attacked (`source_attached_player == $context.defender`) —
//!   Curse of Bounty, Curse of Chaos, Curse of Disturbance, Curse of Inertia,
//!   Curse of Opulence, Curse of Shallow Graves, Curse of Verbosity.
//! - Source opponent attacked (`defender_is_source_opponent == true`) —
//!   Ellie, Brick Master (`per_player: true`), Jolene, the Plunder Queen
//!   (`one_or_more_event_batch` => `per_player: false`).
//! - Source controller attacked (`defender == $source.controller`) —
//!   Lulu, Stern Guardian.
//! - Source controller attacked with >= N creatures
//!   (`all: [defender == $source.controller, attacker_count >= N]`) —
//!   Everett K. Ross, Hapless Attaché.
//! - Source controller attacks a player (`player == $source.controller`) —
//!   Horizon Explorer, Soaring Lightbringer.
//!
//! All existing-file edits (subscriptions, re-export, occurrences, combat mod
//! declaration, and events dispatch) are emitted as exact-context `.patch`
//! fragments under `wave_patches/W6B-PlayerAttacked/`.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::{
    AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender, SourceRoster, Timing,
};
use serde_json::Value;

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_keys, exact_str, exact_u32,
};
use crate::lowering::input::AbilityIR;

use super::super::COVERAGE_BATCH;
use super::super::common::{build_subscription, condition_opt, non_null_opt};

/// Typed parsed representation of a `combat.player_attacked` trigger condition.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PlayerAttackedSpec {
    pub attacker: PlayerAttackedAttacker,
    pub defender: PlayerAttackedDefender,
    pub min_attackers: u32,
    /// When `true` (CR 508.3b default), fires once per distinct defending player
    /// attacked per combat declaration. When `false` (`one_or_more_event_batch`),
    /// fires once per combat declaration if any matching player is attacked.
    pub per_player: bool,
}

impl PlayerAttackedSpec {
    /// Convert this spec into the native `AbilityKind::Triggered` subscription.
    pub(crate) fn into_ability_kind(self) -> LoweringResult<AbilityKind> {
        let timing = Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                attacker: self.attacker,
                defender: self.defender,
                min_attackers: self.min_attackers,
                per_player: self.per_player,
            },
        };
        build_subscription(
            SourceRoster::Battlefield,
            timing,
            !self.per_player,
            None,
            None,
        )
    }
}

/// Strictly parse the `event_condition` JSON for a `combat.player_attacked` trigger.
pub(crate) fn parse_player_attacked_spec(
    condition: &Value,
    has_batch_coverage: bool,
) -> LoweringResult<PlayerAttackedSpec> {
    let obj = condition.as_object().ok_or_else(|| {
        LoweringError::native("combat.player_attacked event_condition must be an object")
    })?;

    if exact_keys(obj, &["all"]) {
        return parse_conjunct_condition(&obj["all"], has_batch_coverage);
    }

    if !exact_keys(obj, &["field", "op", "value"]) {
        return Err(LoweringError::native(
            "combat.player_attacked event_condition has unexpected keys",
        ));
    }

    let field = exact_str(&obj["field"], "combat.player_attacked.event_condition.field")?;
    let op = exact_str(&obj["op"], "combat.player_attacked.event_condition.op")?;
    let value = &obj["value"];

    if op != "eq" {
        return Err(LoweringError::native(format!(
            "combat.player_attacked unsupported comparison op `{op}` for field `{field}`"
        )));
    }

    match field {
        "source_attached_player" => {
            let target = exact_str(value, "combat.player_attacked.source_attached_player")?;
            if target != "$context.defender" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked source_attached_player expected `$context.defender`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked source_attached_player does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::AttachedPlayer,
                min_attackers: 1,
                per_player: true,
            })
        }
        "defender_is_source_opponent" => {
            let expected = exact_bool(value, "combat.player_attacked.defender_is_source_opponent")?;
            if !expected {
                return Err(LoweringError::native(
                    "combat.player_attacked defender_is_source_opponent must be strictly `true`",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::Opponent,
                min_attackers: 1,
                per_player: !has_batch_coverage,
            })
        }
        "defender" => {
            let target = exact_str(value, "combat.player_attacked.defender")?;
            if target != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked defender expected `$source.controller`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked defender does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Opponent,
                defender: PlayerAttackedDefender::Controller,
                min_attackers: 1,
                per_player: true,
            })
        }
        "player" => {
            let target = exact_str(value, "combat.player_attacked.player")?;
            if target != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked player expected `$source.controller`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked player does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Controller,
                defender: PlayerAttackedDefender::AnyPlayer,
                min_attackers: 1,
                per_player: true,
            })
        }
        other => Err(LoweringError::native(format!(
            "combat.player_attacked unsupported event_condition field `{other}`"
        ))),
    }
}

fn parse_conjunct_condition(
    all_val: &Value,
    has_batch_coverage: bool,
) -> LoweringResult<PlayerAttackedSpec> {
    if has_batch_coverage {
        return Err(LoweringError::native(
            "combat.player_attacked conjunct condition does not accept batch coverage",
        ));
    }
    let items = all_val.as_array().ok_or_else(|| {
        LoweringError::native("combat.player_attacked event_condition.all must be an array")
    })?;
    if items.len() != 2 {
        return Err(LoweringError::native(format!(
            "combat.player_attacked event_condition.all expects 2 clauses, got {}",
            items.len()
        )));
    }

    let mut defender_seen = false;
    let mut min_attackers: Option<u32> = None;

    for clause in items {
        let obj = clause.as_object().ok_or_else(|| {
            LoweringError::native("combat.player_attacked conjunct clause must be an object")
        })?;
        if !exact_keys(obj, &["field", "op", "value"]) {
            return Err(LoweringError::native(
                "combat.player_attacked conjunct clause has unexpected keys",
            ));
        }
        let field = exact_str(&obj["field"], "combat.player_attacked.all.field")?;
        let op = exact_str(&obj["op"], "combat.player_attacked.all.op")?;
        let value = &obj["value"];

        match field {
            "defender" if op == "eq" => {
                if defender_seen {
                    return Err(LoweringError::native(
                        "combat.player_attacked duplicate defender clause in `all`",
                    ));
                }
                let target = exact_str(value, "combat.player_attacked.all.defender")?;
                if target != "$source.controller" {
                    return Err(LoweringError::native(format!(
                        "combat.player_attacked all.defender expected `$source.controller`, got `{target}`"
                    )));
                }
                defender_seen = true;
            }
            "attacker_count" if op == "gte" => {
                if min_attackers.is_some() {
                    return Err(LoweringError::native(
                        "combat.player_attacked duplicate attacker_count clause in `all`",
                    ));
                }
                let count = exact_u32(value, "combat.player_attacked.all.attacker_count")?;
                if count == 0 {
                    return Err(LoweringError::native(
                        "combat.player_attacked attacker_count minimum must be >= 1",
                    ));
                }
                min_attackers = Some(count);
            }
            other => {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked unsupported conjunct clause `{other}` with op `{op}`"
                )));
            }
        }
    }

    if !defender_seen {
        return Err(LoweringError::native(
            "combat.player_attacked conjunct condition missing defender clause",
        ));
    }
    let min_attackers = min_attackers.ok_or_else(|| {
        LoweringError::native(
            "combat.player_attacked conjunct condition missing attacker_count clause",
        )
    })?;

    Ok(PlayerAttackedSpec {
        attacker: PlayerAttackedAttacker::Opponent,
        defender: PlayerAttackedDefender::Controller,
        min_attackers,
        per_player: true,
    })
}

/// Lower a `combat.player_attacked` trigger ability envelope into a native
/// `AbilityKind::Triggered` subscription.
///
/// Returns `Ok(None)` when the ability is not a `combat.player_attacked`
/// battlefield trigger or when `schema_version < 6`.
pub(crate) fn lower_player_attacked_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "combat.player_attacked" {
        return Ok(None);
    }
    if schema_version < 6 || ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "combat.player_attacked trigger_limit is not yet supported",
        ));
    }
    let condition = condition_opt(ability).ok_or_else(|| {
        LoweringError::native("combat.player_attacked requires an explicit event_condition")
    })?;
    let spec = parse_player_attacked_spec(condition, ability.has_coverage(COVERAGE_BATCH))?;
    spec.into_ability_kind().map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::Cardinality;
    use serde_json::json;

    fn make_ability(condition: Option<Value>, coverage: &[&str]) -> AbilityIR {
        AbilityIR {
            event: "combat.player_attacked".to_owned(),
            active_zone: "battlefield".to_owned(),
            event_condition: condition,
            coverage: coverage.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_curse_attached_player_condition() {
        let ab = make_ability(
            Some(json!({
                "field": "source_attached_player",
                "op": "eq",
                "value": "$context.defender"
            })),
            &[],
        );
        let kind = lower_player_attacked_subscription(6, &ab)
            .expect("curse condition should lower")
            .expect("should match");
        match kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Battlefield);
                assert_eq!(sub.cardinality, Cardinality::EachMember);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::AttachedPlayer,
                            min_attackers: 1,
                            per_player: true,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_opponent_attacked_per_player_and_batch() {
        let ellie = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": true
            })),
            &[],
        );
        let ellie_kind = lower_player_attacked_subscription(6, &ellie)
            .expect("ellie condition should lower")
            .expect("should match");
        match ellie_kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::EachMember);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::Opponent,
                            min_attackers: 1,
                            per_player: true,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let jolene = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": true
            })),
            &[COVERAGE_BATCH],
        );
        let jolene_kind = lower_player_attacked_subscription(6, &jolene)
            .expect("jolene condition should lower")
            .expect("should match");
        match jolene_kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::OneOrMore);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::Opponent,
                            min_attackers: 1,
                            per_player: false,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_controller_attacked_and_min_attackers() {
        let lulu = make_ability(
            Some(json!({
                "field": "defender",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &lulu).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Opponent,
                    defender: PlayerAttackedDefender::Controller,
                    min_attackers: 1,
                    per_player: true,
                }
            }
        ));

        let everett = make_ability(
            Some(json!({
                "all": [
                    { "field": "defender", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 2 }
                ]
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &everett).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Opponent,
                    defender: PlayerAttackedDefender::Controller,
                    min_attackers: 2,
                    per_player: true,
                }
            }
        ));
    }

    #[test]
    fn lowers_you_attack_a_player() {
        let ab = make_ability(
            Some(json!({
                "field": "player",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &ab).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Controller,
                    defender: PlayerAttackedDefender::AnyPlayer,
                    min_attackers: 1,
                    per_player: true,
                }
            }
        ));
    }

    #[test]
    fn rejects_invalid_envelopes_fail_closed() {
        // schema_version < 6 returns Ok(None)
        let valid = make_ability(
            Some(json!({
                "field": "player",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(5, &valid).unwrap().is_none());

        // Missing event_condition
        assert!(lower_player_attacked_subscription(6, &make_ability(None, &[])).is_err());

        // Int 1 is NOT bool true
        let int_bool = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": 1
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &int_bool).is_err());

        // attacker_count >= 0 rejected
        let zero_count = make_ability(
            Some(json!({
                "all": [
                    { "field": "defender", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 0 }
                ]
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &zero_count).is_err());

        // Unknown field rejected
        let unknown_field = make_ability(
            Some(json!({
                "field": "defender_is_planeswalker",
                "op": "eq",
                "value": true
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &unknown_field).is_err());

        // Wrong op rejected
        let wrong_op = make_ability(
            Some(json!({
                "field": "defender",
                "op": "ne",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &wrong_op).is_err());
    }
}
