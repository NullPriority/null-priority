#![allow(dead_code)]

use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::trigger::PlayerRelation;
#[cfg(test)]
use np_card_program::artifacts::trigger::TriggerEvent;
use np_card_program::event_spec::{SourceRoster, Timing, UsageLimit};
use serde_json::Value;

use super::common::{
    build_subscription, condition_opt, conjuncts, is_atom, non_null_opt, parse_live_limit,
    parse_player_relation,
};
use super::{COVERAGE_BATCH, COVERAGE_INTERVENING};
use np_lowering_input::context::{LoweringError, LoweringResult, err};
use np_lowering_input::input::AbilityIR;

/// Typed classification of a cycling trigger envelope before runtime lowering.
/// Kept separate from `Timing::Discard` so ordinary discards never fire cycling
/// triggers and cycling never double-triggers with discard observers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CycledTriggerSpec {
    /// `card.cycled.self` in `hand`: the cycled card observing its own
    /// committed `ActivationAccess::CyclingHand` departure from graveyard.
    SelfCycled,
    /// `card.cycled` in `battlefield`: a permanent observing a committed
    /// `EventKind::Cycled` activation by a matching player, optionally excluding
    /// itself (`card != $source.ref`).
    PublicCycled {
        player: PlayerRelation,
        exclude_self: bool,
        limit: Option<UsageLimit>,
    },
}

/// Fail-closed validation hook for `card.cycled.self` triggers (`schema_version >= 6`).
/// Ensures callers validate envelope shape while refusing to alias onto `Timing::Discard`.
pub fn validate_cycled_self_trigger_envelope(
    schema_version: u32,
    ability_kind: &str,
    active_zone: &str,
    event: &str,
    require_schema_v6: impl Fn(u32, &str) -> LoweringResult<()>,
) -> LoweringResult<()> {
    require_schema_v6(schema_version, "card.cycled.self trigger")?;
    if ability_kind != "triggered" || active_zone != "hand" || event != "card.cycled.self" {
        return Err(err(format!(
            "unsupported cycling trigger envelope ({ability_kind}, {active_zone}, {event})"
        )));
    }
    Err(err(
        "card.cycled.self trigger requires a dedicated Timing::Cycled event (separate from Timing::Discard to avoid double-triggering)",
    ))
}

/// Classify a `card.cycled` or `card.cycled.self` trigger envelope into a typed
/// [`CycledTriggerSpec`], returning `Ok(None)` for unrelated events (including
/// `card.discarded` / `card.discarded.self`).
pub fn parse_cycling_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<CycledTriggerSpec>> {
    match ability.event.as_str() {
        "card.cycled.self" => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "card.cycled.self trigger requires schema-v6",
                ));
            }
            if ability.active_zone != "hand"
                || condition_opt(ability).is_some()
                || non_null_opt(&ability.trigger_limit).is_some()
            {
                return Err(LoweringError::native(format!(
                    "card.cycled.self trigger requires active_zone=\"hand\" and no condition/limit (got active_zone={:?})",
                    ability.active_zone
                )));
            }
            Ok(Some(CycledTriggerSpec::SelfCycled))
        }
        "card.cycled" => {
            if schema_version < 6 {
                return Err(LoweringError::native(
                    "card.cycled trigger requires schema-v6",
                ));
            }
            if ability.active_zone != "battlefield" {
                return Err(LoweringError::native(format!(
                    "unsupported card.cycled trigger envelope (active_zone={:?})",
                    ability.active_zone
                )));
            }
            if !ability.handlers.is_empty()
                || non_null_opt(&ability.cost_schema).is_some()
                || ability.destination.is_some()
                || ability.has_coverage(COVERAGE_BATCH)
                || ability.has_coverage(COVERAGE_INTERVENING)
            {
                return Err(LoweringError::native(
                    "unsupported card.cycled trigger envelope",
                ));
            }
            let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
                return Err(LoweringError::native(
                    "unsupported card.cycled trigger_limit",
                ));
            };
            let condition = condition_opt(ability);
            let clauses = conjuncts(condition);
            if condition.is_some() && clauses.is_empty() {
                return Err(LoweringError::native(
                    "unsupported card.cycled event_condition",
                ));
            }
            let mut player: Option<PlayerRelation> = None;
            let mut exclude_self = false;
            for clause in clauses {
                if let Some(rel) = parse_player_relation(clause, "player") {
                    if player.is_some() {
                        return Err(LoweringError::native(
                            "duplicate player predicate in card.cycled event_condition",
                        ));
                    }
                    player = Some(rel);
                } else if is_atom(clause, "card", "ne").and_then(Value::as_str)
                    == Some("$source.ref")
                {
                    if exclude_self {
                        return Err(LoweringError::native(
                            "duplicate card exclusion predicate in card.cycled event_condition",
                        ));
                    }
                    exclude_self = true;
                } else {
                    return Err(LoweringError::native(
                        "unsupported card.cycled event_condition clause",
                    ));
                }
            }
            Ok(Some(CycledTriggerSpec::PublicCycled {
                player: player.unwrap_or(PlayerRelation::Any),
                exclude_self,
                limit,
            }))
        }
        _ => Ok(None),
    }
}

/// Lower a cycling trigger through `triggers/mod.rs::lower_trigger`.
///
/// - `card.cycled.self` lowers directly onto the closed
///   `Timing::Cycled` self-observer subscription (`SourceRoster::Graveyard`).
/// - `card.cycled` lowers directly onto the closed
///   `Timing::CardCycled` battlefield observer subscription
///   (`SourceRoster::Battlefield`), kept separate from `Timing::Discard` so
///   ordinary discards never fire cycling triggers.
pub fn lower_cycling_trigger(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    let Some(spec) = parse_cycling_trigger(schema_version, ability)? else {
        return Ok(None);
    };
    match spec {
        CycledTriggerSpec::SelfCycled => {
            let kind = build_subscription(
                SourceRoster::Graveyard,
                Timing::Cycled,
                false,
                None,
                None,
            )?;
            let AbilityKind::Triggered { ref event } = kind else {
                return Err(LoweringError::native(
                    "card.cycled.self subscription did not lower to Triggered",
                ));
            };
            if !event.is_closed() {
                return Err(LoweringError::native(
                    "card.cycled.self subscription is not closed",
                ));
            }
            Ok(Some(kind))
        }
        CycledTriggerSpec::PublicCycled {
            player,
            exclude_self,
            limit,
        } => {
            let kind = build_subscription(
                SourceRoster::Battlefield,
                Timing::CardCycled {
                    player,
                    exclude_self,
                },
                false,
                limit,
                None,
            )?;
            let AbilityKind::Triggered { ref event } = kind else {
                return Err(LoweringError::native(
                    "card.cycled subscription did not lower to Triggered",
                ));
            };
            if !event.is_closed() {
                return Err(LoweringError::native(
                    "card.cycled subscription is not closed",
                ));
            }
            Ok(Some(kind))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_card_program::event_spec::Cardinality;
    use serde_json::json;

    fn make_cycling_ability(
        event: &str,
        active_zone: &str,
        event_condition: Option<Value>,
        trigger_limit: Option<Value>,
        coverage: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            key: format!("test:{event}"),
            ability_id: format!("test:{event}"),
            face_id: None,
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: None,
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
            capability_dependencies: Vec::new(),
            effects: Vec::new(),
            modes: Vec::new(),
            handlers: Vec::new(),
            target_schema: None,
            cost_schema: None,
            event_condition,
            trigger_limit,
            provenance: json!({}),
        }
    }

    #[test]
    fn self_cycled_lowers_to_dedicated_timing_cycled_not_discard() {
        let ability = make_cycling_ability("card.cycled.self", "hand", None, None, &[]);
        let lowered = lower_cycling_trigger(6, &ability)
            .expect("card.cycled.self v6 hand should lower")
            .expect("card.cycled.self should match");
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        } = lowered
        else {
            panic!("expected TriggerEvent::Subscription");
        };
        assert_eq!(sub.source, SourceRoster::Graveyard);
        assert_eq!(sub.timing, Timing::Cycled);
        assert_eq!(sub.cardinality, Cardinality::EachMember);
        assert_eq!(sub.limit, None);
        assert_eq!(sub.intervening, None);
        assert!(!matches!(sub.timing, Timing::Discard { .. }));
        assert!(TriggerEvent::Subscription(sub).is_closed());
    }

    #[test]
    fn self_cycled_rejects_wrong_schema_zone_condition_and_limit() {
        let ok_base = make_cycling_ability("card.cycled.self", "hand", None, None, &[]);
        assert!(lower_cycling_trigger(5, &ok_base).is_err());

        let wrong_zone = make_cycling_ability("card.cycled.self", "battlefield", None, None, &[]);
        assert!(lower_cycling_trigger(6, &wrong_zone).is_err());

        let with_cond = make_cycling_ability(
            "card.cycled.self",
            "hand",
            Some(json!({"field": "player", "op": "eq", "value": "$source.controller"})),
            None,
            &[],
        );
        assert!(lower_cycling_trigger(6, &with_cond).is_err());

        let with_limit = make_cycling_ability(
            "card.cycled.self",
            "hand",
            None,
            Some(json!({"kind": "once_per_turn", "schema_version": 1})),
            &[],
        );
        assert!(lower_cycling_trigger(6, &with_limit).is_err());
    }

    #[test]
    fn public_cycled_parses_all_three_corpus_shapes() {
        // Shape 1: Whenever a player cycles a card (Warped Researcher, Lightning Rift, ...)
        let any_player = make_cycling_ability("card.cycled", "battlefield", None, None, &[]);
        assert_eq!(
            parse_cycling_trigger(6, &any_player).unwrap(),
            Some(CycledTriggerSpec::PublicCycled {
                player: PlayerRelation::Any,
                exclude_self: false,
                limit: None,
            })
        );

        // Shape 2: Whenever you cycle a card (Prickly Marmoset, Jo Grant, ...)
        let you_cycle = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({"field": "player", "op": "eq", "value": "$source.controller"})),
            None,
            &[],
        );
        assert_eq!(
            parse_cycling_trigger(6, &you_cycle).unwrap(),
            Some(CycledTriggerSpec::PublicCycled {
                player: PlayerRelation::Controller,
                exclude_self: false,
                limit: None,
            })
        );

        // Shape 3: Whenever you cycle another card (Drannith Healer, Flourishing Fox, ...)
        let you_another = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
            None,
            &[],
        );
        assert_eq!(
            parse_cycling_trigger(6, &you_another).unwrap(),
            Some(CycledTriggerSpec::PublicCycled {
                player: PlayerRelation::Controller,
                exclude_self: true,
                limit: None,
            })
        );

        // Public cycling lowers to dedicated Timing::CardCycled on Battlefield (never Timing::Discard).
        for (ability, expected_player, expected_exclude_self) in [
            (any_player, PlayerRelation::Any, false),
            (you_cycle, PlayerRelation::Controller, false),
            (you_another, PlayerRelation::Controller, true),
        ] {
            let lowered = lower_cycling_trigger(6, &ability)
                .expect("card.cycled v6 battlefield should lower")
                .expect("card.cycled should match");
            let AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } = lowered
            else {
                panic!("expected TriggerEvent::Subscription");
            };
            assert_eq!(sub.source, SourceRoster::Battlefield);
            assert_eq!(
                sub.timing,
                Timing::CardCycled {
                    player: expected_player,
                    exclude_self: expected_exclude_self,
                }
            );
            assert_eq!(sub.cardinality, Cardinality::EachMember);
            assert_eq!(sub.limit, None);
            assert_eq!(sub.intervening, None);
            assert!(!matches!(sub.timing, Timing::Discard { .. }));
            assert!(!matches!(sub.timing, Timing::Cycled));
            assert!(TriggerEvent::Subscription(sub).is_closed());
        }
    }

    #[test]
    fn public_cycled_supports_opponent_and_once_per_turn_limit() {
        let ability = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "ne", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"}
                ]
            })),
            Some(json!({"kind": "once_per_turn", "schema_version": 1})),
            &[],
        );
        assert_eq!(
            parse_cycling_trigger(6, &ability).unwrap(),
            Some(CycledTriggerSpec::PublicCycled {
                player: PlayerRelation::Opponent,
                exclude_self: true,
                limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            })
        );
        let lowered = lower_cycling_trigger(6, &ability)
            .expect("opponent once-per-turn card.cycled should lower")
            .expect("card.cycled should match");
        let AbilityKind::Triggered {
            event: TriggerEvent::Subscription(sub),
        } = lowered
        else {
            panic!("expected TriggerEvent::Subscription");
        };
        assert_eq!(sub.source, SourceRoster::Battlefield);
        assert_eq!(
            sub.timing,
            Timing::CardCycled {
                player: PlayerRelation::Opponent,
                exclude_self: true,
            }
        );
        assert_eq!(sub.limit, Some(UsageLimit::OncePerTurnLiveIncarnation));
        assert!(TriggerEvent::Subscription(sub).is_closed());
    }

    #[test]
    fn public_cycled_fails_closed_on_invalid_shapes() {
        let v5 = make_cycling_ability("card.cycled", "battlefield", None, None, &[]);
        assert!(parse_cycling_trigger(5, &v5).is_err());

        let wrong_zone = make_cycling_ability("card.cycled", "hand", None, None, &[]);
        assert!(parse_cycling_trigger(6, &wrong_zone).is_err());

        let self_eq = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({"field": "card", "op": "eq", "value": "$source.ref"})),
            None,
            &[],
        );
        assert!(parse_cycling_trigger(6, &self_eq).is_err());

        let dup_player = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({
                "all": [
                    {"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "player", "op": "ne", "value": "$source.controller"}
                ]
            })),
            None,
            &[],
        );
        assert!(parse_cycling_trigger(6, &dup_player).is_err());

        let unknown_field = make_cycling_ability(
            "card.cycled",
            "battlefield",
            Some(json!({"field": "types", "op": "contains_any", "value": ["land"]})),
            None,
            &[],
        );
        assert!(parse_cycling_trigger(6, &unknown_field).is_err());

        let batch = make_cycling_ability(
            "card.cycled",
            "battlefield",
            None,
            None,
            &[COVERAGE_BATCH],
        );
        assert!(parse_cycling_trigger(6, &batch).is_err());

        let intervening = make_cycling_ability(
            "card.cycled",
            "battlefield",
            None,
            None,
            &[COVERAGE_INTERVENING],
        );
        assert!(parse_cycling_trigger(6, &intervening).is_err());
    }

    #[test]
    fn unrelated_discards_never_match_cycling_trigger_lowering() {
        let discard = make_cycling_ability("card.discarded", "battlefield", None, None, &[]);
        let discard_self = make_cycling_ability("card.discarded.self", "exile", None, None, &[]);
        let discard_batch =
            make_cycling_ability("card.discarded.batch", "battlefield", None, None, &[]);
        assert_eq!(parse_cycling_trigger(6, &discard).unwrap(), None);
        assert_eq!(parse_cycling_trigger(6, &discard_self).unwrap(), None);
        assert_eq!(parse_cycling_trigger(6, &discard_batch).unwrap(), None);
        assert_eq!(lower_cycling_trigger(6, &discard).unwrap(), None);
        assert_eq!(lower_cycling_trigger(6, &discard_self).unwrap(), None);
    }

    #[test]
    fn legacy_cycled_self_envelope_hook_remains_fail_closed() {
        let req_v6 = |sv: u32, feat: &str| {
            if sv < 6 { Err(err(format!("{feat} requires schema_version >= 6"))) } else { Ok(()) }
        };
        assert!(validate_cycled_self_trigger_envelope(5, "triggered", "hand", "card.cycled.self", req_v6).is_err());
        assert!(validate_cycled_self_trigger_envelope(6, "triggered", "battlefield", "card.cycled.self", req_v6).is_err());
        assert!(validate_cycled_self_trigger_envelope(6, "triggered", "hand", "card.cycled.self", req_v6).is_err());
    }
}
