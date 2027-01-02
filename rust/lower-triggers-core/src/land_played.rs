//! Lower committed `land.played` event triggers onto `Timing::LandPlayed`.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::trigger::{PlayerRelation, TriggerEvent};
use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
use np_game_types::object::Zone;
use serde_json::Value;

use crate::COVERAGE_BATCH;
use super::common::{
    condition_opt, conjuncts, eligible_shell, has_modal_body, is_atom, is_truthy_atom,
    non_null_opt, parse_live_limit, parse_player_relation,
};
use np_lowering_input::context::{LoweringError, LoweringResult};
use np_lowering_input::input::AbilityIR;
use np_lower_queries::predicates::parse_zone;

/// Parse a `land.played` event condition into a closed `Timing::LandPlayed`.
///
/// Supported clauses (all conjunctive, fail-closed on any unknown clause):
/// - `null` / absent: any player playing any land from any zone.
/// - `player` `eq`/`ne` `$source.controller`: controller / opponent filter.
/// - `physical_card` `eq` `true`: accepted (all committed `EventKind::LandPlayed`
///   occurrences are physical cards; CR 111.7).
/// - `played_land_reference` truthy and `played_land_reference` `ne` `$source.ref`:
///   sets `exclude_self: true` (e.g. "When you play another land").
/// - `committed_legendary_land_play` `eq` `true`: sets `legendary_only: true`.
/// - `from` / `origin` `eq` `<zone>`: sets `from_zone`.
/// - `from` / `origin` `ne` `<zone>`: sets `exclude_from_zone`.
pub fn lower_land_played_timing(
    schema_version: u16,
    condition: Option<&Value>,
) -> Option<Timing> {
    if schema_version < 6 {
        return None;
    }
    let Some(condition) = condition.filter(|value| !value.is_null()) else {
        return Some(Timing::LandPlayed {
            player: PlayerRelation::Any,
            exclude_self: false,
            legendary_only: false,
            from_zone: None,
            exclude_from_zone: None,
        });
    };
    let clauses = conjuncts(Some(condition));
    if clauses.is_empty() {
        return None;
    }

    let mut player: Option<PlayerRelation> = None;
    let mut exclude_self = false;
    let mut legendary_only = false;
    let mut from_zone: Option<Zone> = None;
    let mut exclude_from_zone: Option<Zone> = None;

    for clause in clauses {
        if player.is_none()
            && let Some(rel) = parse_player_relation(clause, "player")
        {
            player = Some(rel);
            continue;
        }
        if is_truthy_atom(clause, "physical_card", true) {
            continue;
        }
        if is_truthy_atom(clause, "played_land_reference", true) {
            continue;
        }
        if let Some(value) = is_atom(clause, "played_land_reference", "ne")
            && value.as_str() == Some("$source.ref")
        {
            if exclude_self {
                return None;
            }
            exclude_self = true;
            continue;
        }
        if is_truthy_atom(clause, "committed_legendary_land_play", true) {
            if legendary_only {
                return None;
            }
            legendary_only = true;
            continue;
        }
        if let Some(value) =
            is_atom(clause, "from", "eq").or_else(|| is_atom(clause, "origin", "eq"))
        {
            let zone = value.as_str().and_then(|s| parse_zone(s).ok())?;
            if from_zone.is_some() || matches!(zone, Zone::Battlefield | Zone::Outside) {
                return None;
            }
            from_zone = Some(zone);
            continue;
        }
        if let Some(value) =
            is_atom(clause, "from", "ne").or_else(|| is_atom(clause, "origin", "ne"))
        {
            let zone = value.as_str().and_then(|s| parse_zone(s).ok())?;
            if exclude_from_zone.is_some() || matches!(zone, Zone::Battlefield | Zone::Outside) {
                return None;
            }
            exclude_from_zone = Some(zone);
            continue;
        }
        return None;
    }

    if from_zone.zip(exclude_from_zone).is_some_and(|(a, b)| a == b) {
        return None;
    }

    Some(Timing::LandPlayed {
        player: player.unwrap_or(PlayerRelation::Any),
        exclude_self,
        legendary_only,
        from_zone,
        exclude_from_zone,
    })
}

/// Lower a single-event `land.played` trigger ability onto `Timing::LandPlayed`.
pub fn lower_land_played_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if schema_version < 6
        || ability.event != "land.played"
        || ability.has_coverage(COVERAGE_BATCH)
    {
        return Ok(None);
    }
    let allow_modal = has_modal_body(ability, schema_version);
    if !eligible_shell(
        ability,
        &["battlefield"],
        !allow_modal,
        true,
        true,
        true,
        true,
        false,
    ) {
        return Ok(None);
    }
    let Some(limit) = parse_live_limit(non_null_opt(&ability.trigger_limit)) else {
        return Ok(None);
    };
    let Some(timing) = lower_land_played_timing(schema_version, condition_opt(ability)) else {
        return Ok(None);
    };
    let subscription = Subscription {
        source: SourceRoster::Battlefield,
        timing,
        cardinality: Cardinality::EachMember,
        limit,
        intervening: None,
    };
    subscription
        .validate()
        .map_err(|err| LoweringError::native(err.to_string()))?;
    let event = TriggerEvent::Subscription(subscription);
    if !event.is_closed() {
        return Err(LoweringError::native(
            "land.played subscription failed closed validation",
        ));
    }
    Ok(Some(AbilityKind::Triggered { event }))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn any_player_land_played_lowers_unfiltered() {
        let timing = lower_land_played_timing(6, None).expect("null condition should lower");
        assert_eq!(
            timing,
            Timing::LandPlayed {
                player: PlayerRelation::Any,
                exclude_self: false,
                legendary_only: false,
                from_zone: None,
                exclude_from_zone: None,
            }
        );
    }

    #[test]
    fn opponent_land_played_lowers_player_relation() {
        let cond = json!({"field": "player", "op": "ne", "value": "$source.controller"});
        let timing = lower_land_played_timing(6, Some(&cond)).expect("opponent condition");
        assert_eq!(
            timing,
            Timing::LandPlayed {
                player: PlayerRelation::Opponent,
                exclude_self: false,
                legendary_only: false,
                from_zone: None,
                exclude_from_zone: None,
            }
        );
    }

    #[test]
    fn other_land_played_sets_exclude_self() {
        let cond = json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "physical_card", "op": "eq", "value": true},
                {"field": "played_land_reference", "op": "truthy", "value": true},
                {"field": "played_land_reference", "op": "ne", "value": "$source.ref"}
            ]
        });
        let timing = lower_land_played_timing(6, Some(&cond)).expect("other land condition");
        assert_eq!(
            timing,
            Timing::LandPlayed {
                player: PlayerRelation::Controller,
                exclude_self: true,
                legendary_only: false,
                from_zone: None,
                exclude_from_zone: None,
            }
        );
    }

    #[test]
    fn from_exile_and_not_from_hand_lower_zone_filters() {
        let exile = json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "physical_card", "op": "eq", "value": true},
                {"field": "from", "op": "eq", "value": "exile"}
            ]
        });
        assert_eq!(
            lower_land_played_timing(6, Some(&exile)),
            Some(Timing::LandPlayed {
                player: PlayerRelation::Controller,
                exclude_self: false,
                legendary_only: false,
                from_zone: Some(Zone::Exile),
                exclude_from_zone: None,
            })
        );

        let non_hand = json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "from", "op": "ne", "value": "hand"}
            ]
        });
        assert_eq!(
            lower_land_played_timing(6, Some(&non_hand)),
            Some(Timing::LandPlayed {
                player: PlayerRelation::Controller,
                exclude_self: false,
                legendary_only: false,
                from_zone: None,
                exclude_from_zone: Some(Zone::Hand),
            })
        );
    }

    #[test]
    fn legendary_land_played_sets_legendary_only() {
        let cond = json!({
            "all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "committed_legendary_land_play", "op": "eq", "value": true}
            ]
        });
        assert_eq!(
            lower_land_played_timing(6, Some(&cond)),
            Some(Timing::LandPlayed {
                player: PlayerRelation::Controller,
                exclude_self: false,
                legendary_only: true,
                from_zone: None,
                exclude_from_zone: None,
            })
        );
    }

    #[test]
    fn land_played_fails_closed_on_unknown_and_contradictory_conditions() {
        assert!(lower_land_played_timing(5, None).is_none());
        let unknown = json!({"field": "mystery", "op": "eq", "value": true});
        assert!(lower_land_played_timing(6, Some(&unknown)).is_none());
        let contradictory = json!({
            "all": [
                {"field": "from", "op": "eq", "value": "exile"},
                {"field": "from", "op": "ne", "value": "exile"}
            ]
        });
        assert!(lower_land_played_timing(6, Some(&contradictory)).is_none());
        let bad_zone = json!({"field": "from", "op": "eq", "value": "battlefield"});
        assert!(lower_land_played_timing(6, Some(&bad_zone)).is_none());
    }
}
