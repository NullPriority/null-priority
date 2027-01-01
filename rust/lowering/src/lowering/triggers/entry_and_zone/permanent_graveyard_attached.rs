//! Lossless lowering for `permanent.graveyard` attached-permanent observer triggers.
//!
//! Covers Wave 6C `fixed-typed-effect-public-zone-trigger-v1` Aura triggers whose
//! `event_condition` binds `attachments contains_any ["$source.ref"]` and an
//! optional card-type filter (`types contains_any ["land"]` or `["artifact"]`),
//! e.g. the Zendikon cycle (*Vastwood Zendikon*, *Nissa's Zendikon*,
//! *Corrupted Zendikon*, *Crusher Zendikon*, *Guardian Zendikon*, *Wind Zendikon*),
//! *Tezzeret's Touch*, and *Viridian Harvest*.
//!
//! Lowers onto `TriggerEvent::DiesObserverFiltered` with `require_creature: false`,
//! `subject: DiesSubjectFilter::AttachedToSource`, and `types_any` populated from
//! the parsed `ZoneGraveyardObserverFilter`. Any predicate not losslessly
//! represented on `DiesObserverFilter` fails closed (`Ok(None)`).

use _np_rules_native::game::artifacts::TriggerEvent;
use _np_rules_native::game::events::death_observers::{
    DiesObserverFilter, DiesOwnerRelation, DiesSubjectFilter, ToughnessBound,
};
use _np_rules_native::game::events::SourceRoster;

use crate::lowering::context::LoweringResult;
use crate::lowering::input::AbilityIR;

use super::death::{
    DiesCounterFilter, GraveyardTriggerEvent, IntBound, ZoneOwnerRelation, ZoneSubjectFilter,
    lower_zone_graveyard_observer,
};

/// Lower a battlefield-active `permanent.graveyard` attached-permanent observer
/// trigger onto a closed [`TriggerEvent::DiesObserverFiltered`] descriptor.
///
/// Fails closed (`Ok(None)`) for:
/// - non-`permanent.graveyard` events or non-`battlefield` active zones,
/// - any subject other than `ZoneSubjectFilter::AttachedToSource`,
/// - any filter clause not losslessly representable on [`DiesObserverFilter`]
///   (`previous_controller`, `types_all`, `outer_types_any`, `power`,
///   `power_or_toughness`, `mana_value`, `color`, `permanent_state_*`,
///   `source_controller_is_active_player`, or `DiesCounterFilter::CountAtLeast`).
pub(crate) fn lower_attached_permanent_graveyard_observer(
    ability: &AbilityIR,
) -> LoweringResult<Option<TriggerEvent>> {
    if ability.event != "permanent.graveyard" || ability.active_zone != "battlefield" {
        return Ok(None);
    }
    let Some(lowered) = lower_zone_graveyard_observer(ability)? else {
        return Ok(None);
    };
    if lowered.event != GraveyardTriggerEvent::PermanentToGraveyard
        || lowered.source != SourceRoster::Battlefield
        || lowered.filter.subject != ZoneSubjectFilter::AttachedToSource
    {
        return Ok(None);
    }

    let filter = lowered.filter;
    if filter.previous_controller != _np_rules_native::game::events::death_observers::DiesControllerRelation::Any
        || !filter.types_all.is_empty()
        || !filter.outer_types_any.is_empty()
        || filter.power.is_some()
        || filter.power_or_toughness.is_some()
        || filter.mana_value.is_some()
        || filter.color.is_some()
        || filter.permanent_state_version.is_some()
        || filter.permanent_state_attacking
        || filter.permanent_state_modified
        || filter.source_controller_is_active_player
    {
        return Ok(None);
    }

    let owner = match filter.owner {
        ZoneOwnerRelation::Any => DiesOwnerRelation::Any,
        ZoneOwnerRelation::SourceOwner => DiesOwnerRelation::SourceOwner,
        ZoneOwnerRelation::NotSourceOwner => DiesOwnerRelation::NotSourceOwner,
        ZoneOwnerRelation::SourceController => DiesOwnerRelation::SourceController,
        ZoneOwnerRelation::NotSourceController => DiesOwnerRelation::NotSourceController,
    };
    let toughness = match filter.toughness {
        None => None,
        Some(IntBound::AtLeast(n)) => Some(ToughnessBound::AtLeast(n)),
        Some(IntBound::AtMost(n)) => Some(ToughnessBound::AtMost(n)),
    };
    let required_counter = match filter.counter {
        None => None,
        Some(DiesCounterFilter::HasKind(kind)) => Some(kind),
        Some(DiesCounterFilter::CountAtLeast(_)) => return Ok(None),
    };

    let event = TriggerEvent::DiesObserverFiltered {
        source: SourceRoster::Battlefield,
        filter: DiesObserverFilter {
            subject: DiesSubjectFilter::AttachedToSource,
            require_creature: false,
            controller: filter.controller,
            owner,
            non_token_only: filter.non_token_only,
            types_any: filter.types_any,
            subtypes_any: filter.subtypes_any,
            keywords_any: filter.keywords_any,
            excluded_keywords_any: filter.excluded_keywords_any,
            toughness,
            required_counter,
            source_dealt_damage_this_turn: false,
            ..DiesObserverFilter::default()
        },
        intervening: None,
    };
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(event))
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::{Value, json};

    fn make_ability(event: &str, active_zone: &str, event_condition: Value) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            effects: vec![json!({"op": "life", "delta": 6, "player": "$controller"})],
            event_condition: Some(event_condition),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_attached_land_and_artifact_permanent_graveyard_triggers() {
        let land_cond = json!({
            "all": [
                {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                {"field": "types", "op": "contains_any", "value": ["land"]}
            ]
        });
        let land_ab = make_ability("permanent.graveyard", "battlefield", land_cond);
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&land_ab).unwrap(),
            Some(TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield,
                filter: DiesObserverFilter {
                    subject: DiesSubjectFilter::AttachedToSource,
                    require_creature: false,
                    types_any: vec![CardType::Land],
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            })
        );

        let artifact_cond = json!({
            "all": [
                {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                {"field": "types", "op": "contains_any", "value": ["artifact"]}
            ]
        });
        let artifact_ab = make_ability("permanent.graveyard", "battlefield", artifact_cond);
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&artifact_ab).unwrap(),
            Some(TriggerEvent::DiesObserverFiltered {
                source: SourceRoster::Battlefield,
                filter: DiesObserverFilter {
                    subject: DiesSubjectFilter::AttachedToSource,
                    require_creature: false,
                    types_any: vec![CardType::Artifact],
                    ..DiesObserverFilter::default()
                },
                intervening: None,
            })
        );
    }

    #[test]
    fn fails_closed_for_non_attached_graveyard_and_unsupported_predicates() {
        let attacking_cond = json!({
            "all": [
                {
                    "all": [
                        {"field": "subtypes", "op": "contains_any", "value": ["elf", "kithkin"]},
                        {"field": "permanent_state_version", "op": "eq", "value": 1},
                        {"field": "permanent_state_attacking", "op": "eq", "value": true}
                    ]
                },
                {"field": "owner", "op": "eq", "value": "$source.controller"}
            ]
        });
        let attacking_ab = make_ability("permanent.graveyard", "battlefield", attacking_cond);
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&attacking_ab).unwrap(),
            None
        );

        let gy_zone = make_ability(
            "permanent.graveyard",
            "graveyard",
            json!({"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}),
        );
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&gy_zone).unwrap(),
            None
        );

        let wrong_event = make_ability(
            "creature.dies",
            "battlefield",
            json!({"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}),
        );
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&wrong_event).unwrap(),
            None
        );

        let with_prev_ctrl = make_ability(
            "permanent.graveyard",
            "battlefield",
            json!({
                "all": [
                    {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]},
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"}
                ]
            }),
        );
        assert_eq!(
            lower_attached_permanent_graveyard_observer(&with_prev_ctrl).unwrap(),
            None
        );
    }
}
